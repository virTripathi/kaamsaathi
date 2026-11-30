"""Comprehensive automated evals for Hinglish/Hindi NLU, guardrails, dialogue, and REST API."""

from datetime import timedelta
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.db import init_db, now_ist
from app.main import create_app
from app.services import actions, hinglish_nlu


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_kaamsaathi.db"
    settings = Settings(
        voice_provider="local_whisper",
        gemini_api_key="",
        whisper_model_size="base",
        database_path=str(db_file),
        frontend_dist_dir=str(tmp_path / "missing_dist"),
        rate_limit_per_minute=50,
    )
    init_db(str(db_file))
    app = create_app(settings)
    with TestClient(app) as tc:
        yield tc


@pytest.mark.parametrize(
    ("utterance", "expected_intent", "expected_customer", "expected_amount"),
    [
        ("Ramesh se kal subah 10 baje milna hai.", "CREATE_APPOINTMENT", "Ramesh Sharma", None),
        ("रमेश से कल सुबह 10 बजे मिलना है", "CREATE_APPOINTMENT", "Ramesh Sharma", None),
        ("Book appointment with Anita tomorrow at 4 pm", "CREATE_APPOINTMENT", "Anita Madam", None),
        ("Ramesh se 800 rupaye lene baaki hain.", "RECORD_PENDING_PAYMENT", "Ramesh Sharma", 800.0),
        ("रमेश से 800 रुपये लेने बाकी हैं", "RECORD_PENDING_PAYMENT", "Ramesh Sharma", 800.0),
        ("Suresh se aath sau rupaye baaki hain", "RECORD_PENDING_PAYMENT", "Suresh Verma", 800.0),
        ("Vikram se dedh hazaar lene hain", "RECORD_PENDING_PAYMENT", "Vikram Motor", 1500.0),
        ("Ramesh ne 800 rupaye de diye.", "RECORD_PAYMENT_RECEIVED", "Ramesh Sharma", 800.0),
        ("Deepak paid 1,250 rupees", "RECORD_PAYMENT_RECEIVED", "Deepak", 1250.0),
        ("Is mahine kitni kamai hui?", "QUERY_EARNINGS", None, None),
        ("इस महीने कितनी कमाई हुई?", "QUERY_EARNINGS", None, None),
        ("Kin customers se paise lene baaki hain?", "QUERY_PENDING_PAYMENTS", None, None),
        ("What payments are pending?", "QUERY_PENDING_PAYMENTS", None, None),
        ("Kal mujhe kya kya kaam karna hai?", "QUERY_SCHEDULE", None, None),
        ("What are my commitments tomorrow?", "QUERY_SCHEDULE", None, None),
        ("Pichla entry delete karo", "DELETE_LAST", None, None),
    ],
)
def test_golden_hinglish_hindi_english_evals(
    utterance: str,
    expected_intent: str,
    expected_customer: str | None,
    expected_amount: float | None,
) -> None:
    known = ["Ramesh Sharma", "Suresh Verma", "Anita Madam", "Vikram Motor", "Mohan Kirana"]
    ext = hinglish_nlu.parse_utterance(utterance, known_customers=known)
    assert ext.intent == expected_intent
    if expected_customer is not None:
        assert ext.slots.customer_name == expected_customer
    if expected_amount is not None:
        assert ext.slots.amount == expected_amount


def test_fuzzy_customer_matching_for_whisper_typos() -> None:
    known = ["Ramesh Sharma", "Suresh Verma", "Anita Madam"]
    # Minor Whisper spelling drift "Rames" -> resolved cleanly on actions lookup
    ext = hinglish_nlu.parse_utterance("Rames se 500 rupaye lene baaki hain", known)
    assert ext.intent == "RECORD_PENDING_PAYMENT"
    assert ext.slots.amount == 500.0


def test_noise_and_whisper_hallucination_rejected() -> None:
    for junk in ["", " ", "...", "Thank you", "Thanks for watching!", "you"]:
        ext = hinglish_nlu.parse_utterance(junk, known_customers=["Ramesh Sharma"])
        assert ext.intent == "CLARIFY"
        assert ext.confidence < 0.4


def test_end_to_end_appointment_confirmation_and_schedule_readout(client: TestClient) -> None:
    # Step 1: Speak appointment -> must ask confirmation before saving
    r1 = client.post(
        "/api/voice/text",
        json={"session_id": "s1", "text": "Ramesh se kal subah 10 baje milna hai."},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["state"] == "awaiting_confirmation"
    assert d1["pending_action"]["action_type"] == "CREATE_APPOINTMENT"
    assert d1["pending_action"]["customer_name"] == "Ramesh Sharma"
    assert d1["pending_action"]["time_24h"] == "10:00"
    initial_tomorrow = d1["dashboard"]["tomorrow_appointments_count"]

    # Step 2: Voice confirmation -> writes to SQLite
    r2 = client.post("/api/voice/text", json={"session_id": "s1", "text": "Haan, kar do."})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["state"] == "saved"
    assert d2["pending_action"] is None
    assert d2["dashboard"]["tomorrow_appointments_count"] == initial_tomorrow + 1

    # Step 5: Query tomorrow schedule -> reads back chronologically
    r3 = client.post(
        "/api/voice/text",
        json={"session_id": "s1", "text": "Kal mujhe kya kya kaam karna hai?"},
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["state"] == "answered"
    assert "Ramesh Sharma" in d3["reply_text"]
    assert "subah 10 baje" in d3["reply_text"]


def test_pending_payment_vs_earnings_separation_and_settlement(client: TestClient) -> None:
    # Initial seeded monthly earnings = ₹32,500
    q1 = client.post("/api/voice/text", json={"session_id": "s2", "text": "Is mahine kitni kamai hui?"})
    assert "32,500" in q1.json()["reply_text"]

    # Record pending payment from Ramesh (₹800)
    p1 = client.post(
        "/api/voice/text",
        json={"session_id": "s2", "text": "Ramesh se 800 rupaye lene baaki hain."},
    )
    assert p1.json()["state"] == "awaiting_confirmation"
    p2 = client.post("/api/voice/text", json={"session_id": "s2", "text": "Haan"})
    assert p2.json()["state"] == "saved"
    snap = p2.json()["dashboard"]
    # Pending goes up by 800 (3700 -> 4500), monthly earnings MUST stay 32500!
    assert snap["pending_total"] == 4500.0
    assert snap["monthly_earnings"] == 32500.0

    # Now Ramesh pays ₹800 -> settles pending and adds to monthly earnings!
    r1 = client.post("/api/voice/text", json={"session_id": "s2", "text": "Ramesh ne 800 rupaye de diye."})
    assert r1.json()["state"] == "awaiting_confirmation"
    r2 = client.post("/api/voice/confirm", json={"session_id": "s2", "decision": "confirm"})
    snap2 = r2.json()["dashboard"]
    assert snap2["pending_total"] == 3700.0
    assert snap2["monthly_earnings"] == 33300.0


def test_multi_turn_slot_completion_never_guesses(client: TestClient) -> None:
    # Missing amount -> asks follow-up instead of guessing
    r1 = client.post(
        "/api/voice/text",
        json={"session_id": "slot1", "text": "Suresh se paise lene hain"},
    )
    d1 = r1.json()
    assert d1["state"] == "awaiting_slot"
    assert "kitne rupaye" in d1["reply_text"].lower()

    # Follow-up provides amount -> enters confirmation state
    r2 = client.post("/api/voice/text", json={"session_id": "slot1", "text": "500 rupaye"})
    d2 = r2.json()
    assert d2["state"] == "awaiting_confirmation"
    assert d2["pending_action"]["customer_name"] == "Suresh Verma"
    assert d2["pending_action"]["amount"] == 500.0


def test_duplicate_prevention_guardrail(client: TestClient) -> None:
    # Save appointment once
    client.post("/api/voice/text", json={"session_id": "dup", "text": "Ramesh se kal subah 10 baje milna hai"})
    client.post("/api/voice/text", json={"session_id": "dup", "text": "Haan"})

    # Attempt identical slot again -> is_duplicate flag warns user
    r2 = client.post(
        "/api/voice/text",
        json={"session_id": "dup", "text": "Ramesh se kal subah 10 baje milna hai"},
    )
    d2 = r2.json()
    assert d2["state"] == "awaiting_confirmation"
    assert d2["pending_action"]["is_duplicate"] is True
    assert "pehle se" in d2["reply_text"].lower()


def test_session_isolation_and_payload_guard(client: TestClient) -> None:
    # Session A starts pending action; Session B must not confirm Session A's pending action
    client.post("/api/voice/text", json={"session_id": "A", "text": "Ramesh se 400 rupaye lene baaki hain"})
    b_res = client.post("/api/voice/text", json={"session_id": "B", "text": "Haan"})
    assert b_res.json()["state"] == "idle"

    # Empty audio rejected with 400
    empty_res = client.post(
        "/api/voice/turn",
        data={"session_id": "A", "language": "auto"},
        files={"audio": ("clip.webm", b"", "audio/webm")},
    )
    assert empty_res.status_code == 400

    # Oversized >2MB audio rejected with 413
    big_res = client.post(
        "/api/voice/turn",
        data={"session_id": "A", "language": "auto"},
        files={"audio": ("clip.webm", b"0" * (2 * 1024 * 1024 + 10), "audio/webm")},
    )
    assert big_res.status_code == 413


def test_health_reports_zero_key_local_whisper_by_default(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["active_provider"] == "local_whisper:base"
    assert body["gemini_configured"] is False
