"""Application configuration loaded cleanly from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings with zero-key local defaults."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    voice_provider: Literal["auto", "gemini", "local_whisper"] = "auto"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    whisper_model_size: str = "base"
    whisper_compute_type: str = "int8"

    database_path: str = "./data/kaamsaathi.db"
    frontend_dist_dir: str = "../frontend/dist"

    max_audio_bytes: int = 2 * 1024 * 1024  # 2 MB safety ceiling
    rate_limit_per_minute: int = 30
    timezone: str = "Asia/Kolkata"

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.strip())

    @property
    def resolved_provider(self) -> Literal["gemini", "local_whisper"]:
        if self.voice_provider == "gemini":
            return "gemini"
        if self.voice_provider == "local_whisper":
            return "local_whisper"
        return "gemini" if self.has_gemini_key else "local_whisper"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
