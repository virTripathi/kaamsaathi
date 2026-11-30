"""Centralized GDPR-compliant JSON logging with end-to-end request trace IDs."""

from contextvars import ContextVar, Token
from datetime import datetime, timezone
import hashlib
import json
import logging
import sys
from typing import Any

_trace_id_ctx: ContextVar[str] = ContextVar("trace_id", default="-")

# Defensive GDPR scrubber: never allow PII, speech content, customer fields, or secrets in logs.
_GDPR_BLOCKED_KEYS = frozenset(
    {
        "transcript",
        "text",
        "reply_text",
        "customer_name",
        "phone",
        "amount",
        "note",
        "prompt",
        "raw_audio",
        "api_key",
        "gemini_api_key",
        "authorization",
        "password",
        "client_ip",
        "ip",
        "session_id",
    }
)


def get_trace_id() -> str:
    """Return active request trace ID from context."""
    return _trace_id_ctx.get()


def set_trace_id(trace_id: str) -> Token[str]:
    """Bind trace ID to current execution context."""
    return _trace_id_ctx.set(trace_id)


def reset_trace_id(token: Token[str]) -> None:
    """Restore previous trace ID context token."""
    _trace_id_ctx.reset(token)


def pseudonymize(value: str, prefix: str = "") -> str:
    """Return a non-reversible truncated SHA-256 identifier for GDPR log minimization."""
    if not value:
        return "-"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}{digest}"


def sanitize_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Strip or redact any accidentally passed PII/secret keys."""
    clean: dict[str, Any] = {}
    for k, v in fields.items():
        if k.lower() in _GDPR_BLOCKED_KEYS:
            clean[k] = "[REDACTED_GDPR]"
        else:
            clean[k] = v
    return clean


class JsonTraceFormatter(logging.Formatter):
    """Emit structured single-line JSON logs tagged with the active trace_id."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "trace_id": getattr(record, "trace_id", get_trace_id()),
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict) and fields:
            payload.update(sanitize_fields(fields))
        if record.exc_info and record.exc_info[0] is not None:
            payload["error_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False, default=str)


class _TraceIdFilter(logging.Filter):
    """Stamp active trace_id onto every LogRecord at emission time."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "trace_id"):
            record.trace_id = get_trace_id()
        return True


def configure_logging(level: str = "INFO") -> None:
    """Configure centralized JSON stdout logging once across the application."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    if not any(isinstance(getattr(h, "formatter", None), JsonTraceFormatter) for h in root.handlers):
        root.handlers.clear()
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonTraceFormatter())
        handler.addFilter(_TraceIdFilter())
        root.addHandler(handler)

    # Prevent third-party HTTP clients from dumping raw URLs, headers, or query params.
    for noisy in ("httpx", "httpx2", "httpcore", "httpcore2", "urllib3", "google_genai", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return module logger."""
    return logging.getLogger(name)


def log_event(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    """Log a structured event with active trace_id and GDPR-sanitized metadata."""
    logger.log(
        level,
        event,
        extra={"event": event, "trace_id": get_trace_id(), "fields": fields},
    )
