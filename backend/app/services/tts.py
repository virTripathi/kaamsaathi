"""Lightweight multi-arch server TTS fallback when browser speechSynthesis lacks Indian voices."""

from io import BytesIO
import shutil
import subprocess
from typing import Optional
from app.models import LanguageUsed


def synthesize_fallback_audio(text: str, language: LanguageUsed) -> Optional[tuple[bytes, str]]:
    """Return (audio_bytes, media_type) using gTTS or espeak-ng fallback, or None if unavailable."""
    # 1. Try pure-Python gTTS (natural Indian Hindi/English voice, works cleanly on arm64 & amd64)
    try:
        from gtts import gTTS

        buf = BytesIO()
        lang_code = "en" if language == "en" else "hi"
        tts = gTTS(text=text, lang=lang_code, tld="co.in", slow=False)
        tts.write_to_fp(buf)
        data = buf.getvalue()
        if data:
            return data, "audio/mpeg"
    except Exception:
        pass

    # 2. Offline fallback via system espeak-ng binary if installed
    espeak_bin = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak_bin:
        try:
            voice = "en-in" if language == "en" else "hi"
            proc = subprocess.run(
                [espeak_bin, "-v", voice, "--stdout", text],
                check=True,
                capture_output=True,
                timeout=8,
            )
            if proc.stdout:
                return proc.stdout, "audio/wav"
        except Exception:
            pass

    return None
