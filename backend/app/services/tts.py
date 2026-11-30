"""Lightweight multi-arch server TTS fallback when browser speechSynthesis lacks Indian voices."""

from io import BytesIO
import logging
import shutil
import subprocess
import time
from typing import Optional
from app.logging_config import get_logger, log_event
from app.models import LanguageUsed

logger = get_logger(__name__)


def synthesize_fallback_audio(text: str, language: LanguageUsed) -> Optional[tuple[bytes, str]]:
    """Return (audio_bytes, media_type) using gTTS or espeak-ng fallback, or None if unavailable."""
    # 1. Try pure-Python gTTS (natural Indian Hindi/English voice, works cleanly on arm64 & amd64)
    t0 = time.perf_counter()
    log_event(
        logger,
        logging.INFO,
        "third_party_api_request",
        third_party="google_translate_tts",
        model="gTTS:co.in",
        operation="tts_synthesize",
        language=language,
        char_count=len(text),
    )
    try:
        from gtts import gTTS

        buf = BytesIO()
        lang_code = "en" if language == "en" else "hi"
        tts = gTTS(text=text, lang=lang_code, tld="co.in", slow=False)
        tts.write_to_fp(buf)
        data = buf.getvalue()
        if data:
            log_event(
                logger,
                logging.INFO,
                "third_party_api_response",
                third_party="google_translate_tts",
                model="gTTS:co.in",
                operation="tts_synthesize",
                status="ok",
                audio_bytes=len(data),
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
            return data, "audio/mpeg"
    except Exception as exc:
        log_event(
            logger,
            logging.WARNING,
            "third_party_api_error",
            third_party="google_translate_tts",
            model="gTTS:co.in",
            operation="tts_synthesize",
            error_type=type(exc).__name__,
            duration_ms=round((time.perf_counter() - t0) * 1000, 1),
        )

    # 2. Offline fallback via system espeak-ng binary if installed
    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak_bin:
        t1 = time.perf_counter()
        try:
            voice = "en-in" if language == "en" else "hi"
            proc = subprocess.run(
                [espeak_bin, "-v", voice, "--stdout", text],
                check=True,
                capture_output=True,
                timeout=8,
            )
            if proc.stdout:
                log_event(
                    logger,
                    logging.INFO,
                    "local_model_response",
                    third_party="none_local",
                    model="espeak-ng",
                    operation="tts_synthesize",
                    status="ok",
                    audio_bytes=len(proc.stdout),
                    duration_ms=round((time.perf_counter() - t1) * 1000, 1),
                )
                return proc.stdout, "audio/wav"
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "local_model_error",
                third_party="none_local",
                model="espeak-ng",
                operation="tts_synthesize",
                error_type=type(exc).__name__,
            )

    return None
