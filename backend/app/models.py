"""Pydantic schemas shared across voice providers, dialogue, and REST API."""

from typing import Literal, Optional
from pydantic import BaseModel, Field

IntentType = Literal[
    "CREATE_APPOINTMENT",
    "RECORD_PENDING_PAYMENT",
    "RECORD_PAYMENT_RECEIVED",
    "QUERY_EARNINGS",
    "QUERY_PENDING_PAYMENTS",
    "QUERY_SCHEDULE",
    "CONFIRM_YES",
    "CANCEL_NO",
    "DELETE_LAST",
    "CLARIFY",
]

LanguageHint = Literal["auto", "hinglish", "hi", "en"]
LanguageUsed = Literal["hinglish", "hi", "en"]


class ExtractedSlots(BaseModel):
    """Normalized slots extracted from user speech or text."""

    customer_name: Optional[str] = None
    amount: Optional[float] = None
    date_iso: Optional[str] = None
    date_label: Optional[str] = None
    time_24h: Optional[str] = None
    time_label: Optional[str] = None
    note: Optional[str] = None
    query_scope: Optional[Literal["today", "tomorrow", "month", "all"]] = None


class NLUExtraction(BaseModel):
    """Unified output contract required from every VoiceProvider."""

    transcript: str
    intent: IntentType
    slots: ExtractedSlots = Field(default_factory=ExtractedSlots)
    language_used: LanguageUsed = "hinglish"
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    clarification_question: Optional[str] = None
    provider: str = "local_whisper"


class AppointmentOut(BaseModel):
    id: int
    customer_id: Optional[int] = None
    customer_name: str
    scheduled_date: str
    scheduled_time: str
    task_note: str
    status: Literal["scheduled", "completed", "cancelled"]
    created_at: str


class TransactionOut(BaseModel):
    id: int
    customer_id: Optional[int] = None
    customer_name: str
    amount: float
    type: Literal["earned", "pending"]
    note: str
    settled_at: Optional[str] = None
    created_at: str


class CustomerSummaryOut(BaseModel):
    id: int
    name: str
    area: str
    pending_amount: float = 0.0
    total_earned: float = 0.0


class DashboardSnapshot(BaseModel):
    monthly_earnings: float
    today_earnings: float
    pending_total: float
    today_appointments_count: int
    tomorrow_appointments_count: int
    appointments: list[AppointmentOut]
    transactions: list[TransactionOut]
    customers: list[CustomerSummaryOut]


class PendingActionCard(BaseModel):
    action_type: Literal[
        "CREATE_APPOINTMENT",
        "RECORD_PENDING_PAYMENT",
        "RECORD_PAYMENT_RECEIVED",
        "DELETE_LAST",
    ]
    summary_text: str
    customer_name: Optional[str] = None
    amount: Optional[float] = None
    date_iso: Optional[str] = None
    time_24h: Optional[str] = None
    note: Optional[str] = None
    is_duplicate: bool = False


class VoiceTurnResponse(BaseModel):
    trace_id: str = ""
    session_id: str
    transcript: str
    reply_text: str
    language_used: LanguageUsed
    intent: IntentType
    state: Literal[
        "idle",
        "awaiting_confirmation",
        "awaiting_slot",
        "saved",
        "answered",
        "clarify",
        "error",
    ]
    pending_action: Optional[PendingActionCard] = None
    confidence: float
    provider: str
    dashboard: DashboardSnapshot


class TextTurnRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=100)
    text: str = Field(..., min_length=1, max_length=500)
    language: LanguageHint = "auto"


class ConfirmTurnRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=100)
    decision: Literal["confirm", "cancel"]
    amount: Optional[float] = None
    date_iso: Optional[str] = None
    time_24h: Optional[str] = None
    customer_name: Optional[str] = None


class AppointmentPatchRequest(BaseModel):
    status: Optional[Literal["scheduled", "completed", "cancelled"]] = None
    scheduled_date: Optional[str] = None
    scheduled_time: Optional[str] = None
    task_note: Optional[str] = None


class TransactionPatchRequest(BaseModel):
    type: Optional[Literal["earned", "pending"]] = None
    amount: Optional[float] = None
    note: Optional[str] = None


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=600)
    language: LanguageUsed = "hinglish"


class HealthResponse(BaseModel):
    status: str
    active_provider: str
    whisper_model_size: str
    gemini_configured: bool
    db_ready: bool
