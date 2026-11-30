"""FastAPI application entrypoint, rate limiting, REST routes, and SPA static hosting."""

from collections import defaultdict, deque
from contextlib import asynccontextmanager
import logging
from pathlib import Path
import re
from threading import Lock
import time
from typing import Optional
import uuid

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, get_settings
from app.db import init_db, seed_demo_data
from app.logging_config import (
    configure_logging,
    get_logger,
    get_trace_id,
    log_event,
    pseudonymize,
    reset_trace_id,
    set_trace_id,
)
from app.models import (
    AppointmentPatchRequest,
    ConfirmTurnRequest,
    DashboardSnapshot,
    HealthResponse,
    LanguageHint,
    TextTurnRequest,
    TransactionPatchRequest,
    TTSRequest,
    VoiceTurnResponse,
)
from app.services import actions, dialogue
from app.services.tts import synthesize_fallback_audio
from app.services.voice_engine import get_voice_provider


class SlidingWindowLimiter:
    """Thread-safe per-IP sliding-window rate limiter to protect hosted API keys."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(now)
            return True


_VALID_TRACE_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
logger = get_logger(__name__)


def create_app(custom_settings: Optional[Settings] = None) -> FastAPI:
    """Create configured FastAPI app (supports injecting test settings cleanly)."""
    configure_logging()
    settings = custom_settings or get_settings()
    limiter = SlidingWindowLimiter(max_requests=settings.rate_limit_per_minute, window_seconds=60)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db(settings.database_path)
        provider = get_voice_provider(settings)
        log_event(
            logger,
            logging.INFO,
            "app_startup",
            active_provider=provider.name,
            gemini_configured=settings.has_gemini_key,
            whisper_model_size=settings.whisper_model_size,
        )
        yield

    app = FastAPI(
        title="KaamSaathi API",
        version="0.1.0",
        description="Voice-first AI business assistant for India's informal workforce",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def trace_logging_middleware(request: Request, call_next):
        incoming_id = request.headers.get("X-Trace-ID", "").strip()
        trace_id = incoming_id if _VALID_TRACE_RE.match(incoming_id) else uuid.uuid4().hex
        token = set_trace_id(trace_id)
        t0 = time.perf_counter()
        client_ip = request.client.host if request.client else ""
        client_ip_hash = pseudonymize(client_ip, prefix="ip_")

        log_event(
            logger,
            logging.INFO,
            "http_request_received",
            method=request.method,
            path=request.url.path,
            client_ip_hash=client_ip_hash,
        )
        try:
            response = await call_next(request)
        except Exception as exc:
            log_event(
                logger,
                logging.ERROR,
                "http_request_failed",
                method=request.method,
                path=request.url.path,
                client_ip_hash=client_ip_hash,
                error_type=type(exc).__name__,
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            reset_trace_id(token)
            raise

        response.headers["X-Trace-ID"] = trace_id
        log_event(
            logger,
            logging.INFO,
            "http_request_completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            client_ip_hash=client_ip_hash,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
        reset_trace_id(token)
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Trace-ID"],
    )

    def _enforce_rate_limit(request: Request) -> None:
        client_ip = request.client.host if request.client else "unknown"
        if not limiter.allow(client_ip):
            log_event(
                logger,
                logging.WARNING,
                "rate_limit_exceeded",
                path=request.url.path,
                client_ip_hash=pseudonymize(client_ip, prefix="ip_"),
            )
            raise HTTPException(
                status_code=429,
                detail="Bahut tez requests aa rahi hain. Kripya kuch second ruk kar try karein.",
            )

    def _finalize_voice_response(res: VoiceTurnResponse, session_id: str) -> VoiceTurnResponse:
        res.trace_id = get_trace_id()
        log_event(
            logger,
            logging.INFO,
            "voice_turn_outcome",
            session_hash=pseudonymize(session_id, prefix="sess_"),
            provider=res.provider,
            intent=res.intent,
            state=res.state,
            language_used=res.language_used,
            confidence=res.confidence,
            is_duplicate=bool(res.pending_action and res.pending_action.is_duplicate),
        )
        return res

    @app.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        provider = get_voice_provider(settings)
        return HealthResponse(
            status="ok",
            active_provider=provider.name,
            whisper_model_size=settings.whisper_model_size,
            gemini_configured=settings.has_gemini_key,
            db_ready=True,
        )

    @app.get("/api/dashboard", response_model=DashboardSnapshot)
    def get_dashboard() -> DashboardSnapshot:
        return actions.get_dashboard_snapshot(settings.database_path)

    @app.post("/api/voice/turn", response_model=VoiceTurnResponse)
    async def voice_turn(
        request: Request,
        audio: UploadFile = File(...),
        session_id: str = Form("default"),
        language: LanguageHint = Form("auto"),
    ) -> VoiceTurnResponse:
        _enforce_rate_limit(request)
        audio_bytes = await audio.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Empty audio clip received.")
        if len(audio_bytes) > settings.max_audio_bytes:
            log_event(
                logger,
                logging.WARNING,
                "audio_rejected_too_large",
                payload_bytes=len(audio_bytes),
                max_audio_bytes=settings.max_audio_bytes,
            )
            raise HTTPException(
                status_code=413,
                detail="Audio clip zyada lambi hai (max 2 MB / ~20 sec). Chhota sentence bolein.",
            )

        provider = get_voice_provider(settings)
        known = actions.list_customer_names(settings.database_path)
        has_pending, awaiting_slot = dialogue.get_session_flags(settings.database_path, session_id)

        try:
            extraction = provider.extract_from_audio(
                audio_bytes=audio_bytes,
                mime_type=audio.content_type or "audio/webm",
                known_customers=known,
                language_hint=language,
                has_pending_confirmation=has_pending,
                awaiting_slot=awaiting_slot,
            )
        except Exception as exc:
            log_event(
                logger,
                logging.ERROR,
                "voice_turn_provider_error",
                provider=provider.name,
                error_type=type(exc).__name__,
            )
            raise HTTPException(
                status_code=502,
                detail=f"Voice processing unavailable right now ({type(exc).__name__}). Please try again or use text input.",
            ) from exc

        res = dialogue.process_extraction(settings.database_path, session_id, extraction)
        return _finalize_voice_response(res, session_id)

    @app.post("/api/voice/text", response_model=VoiceTurnResponse)
    def voice_text(request: Request, body: TextTurnRequest) -> VoiceTurnResponse:
        _enforce_rate_limit(request)
        provider = get_voice_provider(settings)
        known = actions.list_customer_names(settings.database_path)
        has_pending, awaiting_slot = dialogue.get_session_flags(settings.database_path, body.session_id)

        try:
            extraction = provider.extract_from_text(
                text=body.text,
                known_customers=known,
                language_hint=body.language,
                has_pending_confirmation=has_pending,
                awaiting_slot=awaiting_slot,
            )
        except Exception as exc:
            log_event(
                logger,
                logging.ERROR,
                "voice_text_provider_error",
                provider=provider.name,
                error_type=type(exc).__name__,
            )
            raise HTTPException(
                status_code=502,
                detail=f"Text NLU failed ({type(exc).__name__}). Please try again.",
            ) from exc

        res = dialogue.process_extraction(settings.database_path, body.session_id, extraction)
        return _finalize_voice_response(res, body.session_id)

    @app.post("/api/voice/confirm", response_model=VoiceTurnResponse)
    def voice_confirm(body: ConfirmTurnRequest) -> VoiceTurnResponse:
        res = dialogue.handle_tap_confirm(settings.database_path, body)
        return _finalize_voice_response(res, body.session_id)

    @app.post("/api/tts")
    def tts_fallback(body: TTSRequest) -> Response:
        result = synthesize_fallback_audio(body.text, body.language)
        if result is None:
            return Response(status_code=204)
        audio_bytes, media_type = result
        return Response(content=audio_bytes, media_type=media_type)

    @app.patch("/api/appointments/{appt_id}")
    def update_appointment(appt_id: int, body: AppointmentPatchRequest):
        updated = actions.patch_appointment(
            settings.database_path,
            appt_id=appt_id,
            status=body.status,
            scheduled_date=body.scheduled_date,
            scheduled_time=body.scheduled_time,
            task_note=body.task_note,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Appointment not found.")
        return {"appointment": updated, "dashboard": actions.get_dashboard_snapshot(settings.database_path)}

    @app.delete("/api/appointments/{appt_id}")
    def remove_appointment(appt_id: int):
        if not actions.delete_appointment(settings.database_path, appt_id):
            raise HTTPException(status_code=404, detail="Appointment not found.")
        return {"deleted": True, "dashboard": actions.get_dashboard_snapshot(settings.database_path)}

    @app.patch("/api/transactions/{tx_id}")
    def update_transaction(tx_id: int, body: TransactionPatchRequest):
        updated = actions.patch_transaction(
            settings.database_path,
            tx_id=tx_id,
            tx_type=body.type,
            amount=body.amount,
            note=body.note,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Transaction not found.")
        return {"transaction": updated, "dashboard": actions.get_dashboard_snapshot(settings.database_path)}

    @app.delete("/api/transactions/{tx_id}")
    def remove_transaction(tx_id: int):
        if not actions.delete_transaction(settings.database_path, tx_id):
            raise HTTPException(status_code=404, detail="Transaction not found.")
        return {"deleted": True, "dashboard": actions.get_dashboard_snapshot(settings.database_path)}

    @app.post("/api/demo/reset", response_model=DashboardSnapshot)
    def reset_demo() -> DashboardSnapshot:
        seed_demo_data(settings.database_path, force=True)
        return actions.get_dashboard_snapshot(settings.database_path)

    # Serve compiled React SPA from frontend_dist_dir when built
    dist_dir = Path(settings.frontend_dist_dir)
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(dist_dir.resolve()):
                return FileResponse(str(candidate))
            index_file = dist_dir / "index.html"
            if index_file.is_file():
                return FileResponse(str(index_file))
            raise HTTPException(status_code=404, detail="Frontend bundle not found.")

    return app


app = create_app()
