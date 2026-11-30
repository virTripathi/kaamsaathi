"""Unified VoiceProvider interface with env-switched Gemini 2.5 Flash and Local Whisper."""

from abc import ABC, abstractmethod
from datetime import timedelta
import json
import logging
import os
import tempfile
from threading import Lock
import time
from typing import Optional
from app.config import Settings
from app.db import now_ist
from app.logging_config import get_logger, log_event
from app.models import LanguageHint, NLUExtraction
from app.services import hinglish_nlu

logger = get_logger(__name__)

WHISPER_INITIAL_PROMPT = (
    "Ramesh Sharma se kal subah 10 baje milna hai. "
    "Suresh Verma se 800 rupaye lene baaki hain. "
    "Is mahine kitni kamai hui? Kal mujhe kya kya kaam karna hai? Haan, kar do."
)


class VoiceProvider(ABC):
    """Common contract shared across cloud Gemini and local faster-whisper modes."""

    name: str

    @abstractmethod
    def extract_from_audio(
        self,
        audio_bytes: bytes,
        mime_type: str,
        known_customers: list[str],
        language_hint: LanguageHint,
        has_pending_confirmation: bool,
        awaiting_slot: Optional[str],
    ) -> NLUExtraction:
        """Transcribe and extract structured NLUExtraction from microphone audio."""

    @abstractmethod
    def extract_from_text(
        self,
        text: str,
        known_customers: list[str],
        language_hint: LanguageHint,
        has_pending_confirmation: bool,
        awaiting_slot: Optional[str],
    ) -> NLUExtraction:
        """Extract structured NLUExtraction from text fallback input."""


class LocalWhisperProvider(VoiceProvider):
    """Zero-key local faster-whisper (int8 CTranslate2) + local Hinglish NLU engine."""

    name = "local_whisper"
    _model = None
    _model_size_loaded: Optional[str] = None
    _lock = Lock()

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.name = f"local_whisper:{settings.whisper_model_size}"

    def _get_model(self):
        with self._lock:
            if self._model is not None and self._model_size_loaded == self.settings.whisper_model_size:
                return self._model
            # Lazy import keeps Render Free (~512MB RAM) completely free of Whisper overhead.
            t0 = time.perf_counter()
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.settings.whisper_model_size,
                device="cpu",
                compute_type=self.settings.whisper_compute_type,
            )
            self._model_size_loaded = self.settings.whisper_model_size
            log_event(
                logger,
                logging.INFO,
                "local_model_loaded",
                third_party="none_local",
                model=self.name,
                compute_type=self.settings.whisper_compute_type,
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            return self._model

    def extract_from_audio(
        self,
        audio_bytes: bytes,
        mime_type: str,
        known_customers: list[str],
        language_hint: LanguageHint,
        has_pending_confirmation: bool,
        awaiting_slot: Optional[str],
    ) -> NLUExtraction:
        t0 = time.perf_counter()
        log_event(
            logger,
            logging.INFO,
            "local_model_request",
            third_party="none_local",
            model=self.name,
            nlu_engine="hinglish_nlu",
            operation="audio_transcribe",
            payload_bytes=len(audio_bytes),
            mime_type=mime_type,
            language_hint=language_hint,
        )
        suffix = ".webm"
        if "mp4" in mime_type or "m4a" in mime_type:
            suffix = ".m4a"
        elif "wav" in mime_type:
            suffix = ".wav"
        elif "ogg" in mime_type:
            suffix = ".ogg"

        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name

            model = self._get_model()
            lang_arg = None if language_hint in ("auto", "hinglish") else language_hint
            segments_iter, _info = model.transcribe(
                tmp_path,
                language=lang_arg,
                beam_size=1,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 350},
                initial_prompt=WHISPER_INITIAL_PROMPT,
            )
            segments = list(segments_iter)
            transcript = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()

            if not segments or not transcript:
                log_event(
                    logger,
                    logging.INFO,
                    "local_model_response",
                    third_party="none_local",
                    model=self.name,
                    nlu_engine="hinglish_nlu",
                    operation="audio_transcribe",
                    status="empty_audio",
                    segment_count=len(segments),
                    duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                )
                return NLUExtraction(
                    transcript="",
                    intent="CLARIFY",
                    language_used="hinglish",
                    confidence=0.15,
                    clarification_question="Aawaz sunai nahi di. Please mic dabaakar dobara bolein.",
                    provider=self.name,
                )

            avg_no_speech = sum(seg.no_speech_prob for seg in segments) / len(segments)
            avg_logprob = sum(seg.avg_logprob for seg in segments) / len(segments)
            if avg_no_speech > 0.72 or avg_logprob < -1.35:
                log_event(
                    logger,
                    logging.INFO,
                    "local_model_response",
                    third_party="none_local",
                    model=self.name,
                    nlu_engine="hinglish_nlu",
                    operation="audio_transcribe",
                    status="low_confidence_rejected",
                    segment_count=len(segments),
                    avg_no_speech_prob=round(avg_no_speech, 3),
                    avg_logprob=round(avg_logprob, 3),
                    duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                )
                return NLUExtraction(
                    transcript=transcript,
                    intent="CLARIFY",
                    language_used="hinglish",
                    confidence=0.25,
                    clarification_question="Background shor ki wajah se aawaz saaf nahi aayi. Please dobara bolein.",
                    provider=self.name,
                )

            ext = hinglish_nlu.parse_utterance(
                raw_text=transcript,
                known_customers=known_customers,
                language_hint=language_hint,
                has_pending_confirmation=has_pending_confirmation,
                awaiting_slot=awaiting_slot,
            )
            ext.provider = self.name
            log_event(
                logger,
                logging.INFO,
                "local_model_response",
                third_party="none_local",
                model=self.name,
                nlu_engine="hinglish_nlu",
                operation="audio_transcribe",
                status="ok",
                segment_count=len(segments),
                intent=ext.intent,
                confidence=ext.confidence,
                language_used=ext.language_used,
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            return ext
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

    def extract_from_text(
        self,
        text: str,
        known_customers: list[str],
        language_hint: LanguageHint,
        has_pending_confirmation: bool,
        awaiting_slot: Optional[str],
    ) -> NLUExtraction:
        t0 = time.perf_counter()
        log_event(
            logger,
            logging.INFO,
            "local_model_request",
            third_party="none_local",
            model="hinglish_nlu",
            operation="text_parse",
            char_count=len(text),
            language_hint=language_hint,
        )
        ext = hinglish_nlu.parse_utterance(
            raw_text=text,
            known_customers=known_customers,
            language_hint=language_hint,
            has_pending_confirmation=has_pending_confirmation,
            awaiting_slot=awaiting_slot,
        )
        ext.provider = self.name
        log_event(
            logger,
            logging.INFO,
            "local_model_response",
            third_party="none_local",
            model="hinglish_nlu",
            operation="text_parse",
            status="ok",
            intent=ext.intent,
            confidence=ext.confidence,
            language_used=ext.language_used,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )
        return ext


class GeminiVoiceProvider(VoiceProvider):
    """Gemini 2.5 Flash multimodal audio + structured NLU JSON provider."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.name = f"gemini:{settings.gemini_model}"
        self._client = None

    def _get_client(self):
        if not self.settings.has_gemini_key:
            raise ValueError("GEMINI_API_KEY not set")
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.settings.gemini_api_key.strip())
        return self._client

    def _build_prompt(
        self,
        known_customers: list[str],
        language_hint: LanguageHint,
        has_pending_confirmation: bool,
        awaiting_slot: Optional[str],
        user_text: Optional[str] = None,
    ) -> str:
        now = now_ist()
        today = now.date().isoformat()
        tomorrow = (now.date() + timedelta(days=1)).isoformat()
        day_after = (now.date() + timedelta(days=2)).isoformat()
        customers_txt = ", ".join(known_customers) if known_customers else "None yet"

        extra_text = f"\nUser text input: {user_text!r}" if user_text is not None else ""
        return (
            "You are the NLU engine for KaamSaathi, a voice-first assistant for Indian electricians, plumbers, "
            "carpenters, and mechanics speaking Hindi, Hinglish, and Indian English.\n"
            f"Today IST: {today}. Tomorrow: {tomorrow}. Day after tomorrow: {day_after}.\n"
            f"Known customers: [{customers_txt}].\n"
            f"Language hint: {language_hint}.\n"
            f"Session awaiting confirmation: {has_pending_confirmation}. Awaiting missing slot: {awaiting_slot}.\n"
            "Return ONLY valid JSON matching this schema:\n"
            "{\n"
            '  "transcript": "exact speech heard in Roman Hinglish, Hindi, or English",\n'
            '  "intent": "CREATE_APPOINTMENT | RECORD_PENDING_PAYMENT | RECORD_PAYMENT_RECEIVED | '
            'QUERY_EARNINGS | QUERY_PENDING_PAYMENTS | QUERY_SCHEDULE | CONFIRM_YES | CANCEL_NO | DELETE_LAST | CLARIFY",\n'
            '  "slots": {\n'
            '    "customer_name": string or null,\n'
            '    "amount": number or null,\n'
            '    "date_iso": "YYYY-MM-DD" or null,\n'
            '    "date_label": "today" | "tomorrow" | "day_after" | null,\n'
            '    "time_24h": "HH:MM" or null,\n'
            '    "time_label": string or null,\n'
            '    "note": string or null,\n'
            '    "query_scope": "today" | "tomorrow" | "month" | "all" | null\n'
            "  },\n"
            '  "language_used": "hinglish" | "hi" | "en",\n'
            '  "confidence": number between 0 and 1,\n'
            '  "clarification_question": string or null\n'
            "}\n"
            "Rules:\n"
            "- If audio is silent, noisy gibberish, or ambiguous, use intent CLARIFY and confidence <= 0.35.\n"
            "- Match fuzzy spoken names to Known customers when close (e.g., Rames -> Ramesh Sharma).\n"
            "- Pending dues / udhaar / lene baaki = RECORD_PENDING_PAYMENT. Money received / de diye = RECORD_PAYMENT_RECEIVED.\n"
            "- Never invent amounts, names, or times that were not spoken."
            f"{extra_text}"
        )

    def _parse_gemini_json(self, raw_text: str) -> NLUExtraction:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        data = json.loads(cleaned)
        data["provider"] = self.name
        return NLUExtraction.model_validate(data)

    def extract_from_audio(
        self,
        audio_bytes: bytes,
        mime_type: str,
        known_customers: list[str],
        language_hint: LanguageHint,
        has_pending_confirmation: bool,
        awaiting_slot: Optional[str],
    ) -> NLUExtraction:
        if not self.settings.has_gemini_key:
            log_event(
                logger,
                logging.WARNING,
                "third_party_api_skipped",
                third_party="google_gemini",
                model=self.settings.gemini_model,
                operation="audio_nlu",
                reason="missing_api_key",
            )
            return NLUExtraction(
                transcript="",
                intent="CLARIFY",
                language_used="hinglish",
                confidence=0.0,
                clarification_question="GEMINI_API_KEY not set. Set GEMINI_API_KEY or switch VOICE_PROVIDER=local_whisper in .env.",
                provider=self.name,
            )

        from google.genai import types

        clean_mime = (mime_type or "audio/webm").split(";")[0].strip().lower()
        if clean_mime == "audio/x-m4a":
            clean_mime = "audio/mp4"
        if not clean_mime.startswith("audio/"):
            clean_mime = "audio/webm"

        client = self._get_client()
        prompt = self._build_prompt(
            known_customers=known_customers,
            language_hint=language_hint,
            has_pending_confirmation=has_pending_confirmation,
            awaiting_slot=awaiting_slot,
        )
        t0 = time.perf_counter()
        log_event(
            logger,
            logging.INFO,
            "third_party_api_request",
            third_party="google_gemini",
            model=self.settings.gemini_model,
            provider=self.name,
            operation="audio_nlu",
            payload_bytes=len(audio_bytes),
            mime_type=clean_mime,
            language_hint=language_hint,
        )
        try:
            response = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=[
                    types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime),
                    prompt,
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            )
            ext = self._parse_gemini_json(response.text or "{}")
            usage = getattr(response, "usage_metadata", None)
            log_event(
                logger,
                logging.INFO,
                "third_party_api_response",
                third_party="google_gemini",
                model=self.settings.gemini_model,
                provider=self.name,
                operation="audio_nlu",
                status="ok",
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                intent=ext.intent,
                confidence=ext.confidence,
                language_used=ext.language_used,
                prompt_tokens=getattr(usage, "prompt_token_count", None),
                output_tokens=getattr(usage, "candidates_token_count", None),
            )
            return ext
        except Exception as exc:
            log_event(
                logger,
                logging.ERROR,
                "third_party_api_error",
                third_party="google_gemini",
                model=self.settings.gemini_model,
                provider=self.name,
                operation="audio_nlu",
                error_type=type(exc).__name__,
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            raise

    def extract_from_text(
        self,
        text: str,
        known_customers: list[str],
        language_hint: LanguageHint,
        has_pending_confirmation: bool,
        awaiting_slot: Optional[str],
    ) -> NLUExtraction:
        if not self.settings.has_gemini_key:
            log_event(
                logger,
                logging.WARNING,
                "third_party_api_skipped",
                third_party="google_gemini",
                model=self.settings.gemini_model,
                operation="text_nlu",
                reason="missing_api_key",
            )
            return NLUExtraction(
                transcript=text,
                intent="CLARIFY",
                language_used="hinglish",
                confidence=0.0,
                clarification_question="GEMINI_API_KEY not set. Set GEMINI_API_KEY or switch VOICE_PROVIDER=local_whisper in .env.",
                provider=self.name,
            )

        client = self._get_client()
        prompt = self._build_prompt(
            known_customers=known_customers,
            language_hint=language_hint,
            has_pending_confirmation=has_pending_confirmation,
            awaiting_slot=awaiting_slot,
            user_text=text,
        )
        t0 = time.perf_counter()
        log_event(
            logger,
            logging.INFO,
            "third_party_api_request",
            third_party="google_gemini",
            model=self.settings.gemini_model,
            provider=self.name,
            operation="text_nlu",
            char_count=len(text),
            language_hint=language_hint,
        )
        try:
            from google.genai import types

            response = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            )
            ext = self._parse_gemini_json(response.text or "{}")
            if not ext.transcript:
                ext.transcript = text
            usage = getattr(response, "usage_metadata", None)
            log_event(
                logger,
                logging.INFO,
                "third_party_api_response",
                third_party="google_gemini",
                model=self.settings.gemini_model,
                provider=self.name,
                operation="text_nlu",
                status="ok",
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                intent=ext.intent,
                confidence=ext.confidence,
                language_used=ext.language_used,
                prompt_tokens=getattr(usage, "prompt_token_count", None),
                output_tokens=getattr(usage, "candidates_token_count", None),
            )
            return ext
        except Exception as exc:
            log_event(
                logger,
                logging.ERROR,
                "third_party_api_error",
                third_party="google_gemini",
                model=self.settings.gemini_model,
                provider=self.name,
                operation="text_nlu",
                error_type=type(exc).__name__,
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            raise


def get_voice_provider(settings: Settings) -> VoiceProvider:
    """Resolve the active VoiceProvider strictly from environment settings."""
    if settings.resolved_provider == "gemini":
        return GeminiVoiceProvider(settings)
    return LocalWhisperProvider(settings)
