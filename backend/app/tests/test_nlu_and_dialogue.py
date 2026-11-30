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
    # Fresh DB starts empty (no hardcoded customers or appointments)
    dash_init = client.get("/api/dashboard").json()
    assert dash_init["customers"] == []
    assert dash_init["tomorrow_appointments_count"] == 0

    # Step 1: Speak appointment -> must ask confirmation before saving
    r1 = client.post(
        "/api/voice/text",
        json={"session_id": "s1", "text": "Ramesh se kal subah 10 baje milna hai."},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["state"] == "awaiting_confirmation"
    assert d1["pending_action"]["action_type"] == "CREATE_APPOINTMENT"
    assert d1["pending_action"]["customer_name"] == "Ramesh"
    assert d1["pending_action"]["time_24h"] == "10:00"

    # Step 2: Voice confirmation -> writes to SQLite
    r2 = client.post("/api/voice/text", json={"session_id": "s1", "text": "Haan, kar do."})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["state"] == "saved"
    assert d2["pending_action"] is None
    assert d2["dashboard"]["tomorrow_appointments_count"] == 1

    # Step 5: Query tomorrow schedule -> reads back chronologically
    r3 = client.post(
        "/api/voice/text",
        json={"session_id": "s1", "text": "Kal mujhe kya kya kaam karna hai?"},
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["state"] == "answered"
    assert "Ramesh" in d3["reply_text"]
    assert "subah 10 baje" in d3["reply_text"]


def test_pending_payment_vs_earnings_separation_and_settlement(client: TestClient) -> None:
    # Fresh DB starts at ₹0 monthly earnings and ₹0 pending
    q1 = client.post("/api/voice/text", json={"session_id": "s2", "text": "Is mahine kitni kamai hui?"})
    assert "0 rupaye" in q1.json()["reply_text"]

    # Record pending payment from Ramesh (₹800)
    p1 = client.post(
        "/api/voice/text",
        json={"session_id": "s2", "text": "Ramesh se 800 rupaye lene baaki hain."},
    )
    assert p1.json()["state"] == "awaiting_confirmation"
    p2 = client.post("/api/voice/text", json={"session_id": "s2", "text": "Haan"})
    assert p2.json()["state"] == "saved"
    snap = p2.json()["dashboard"]
    # Pending goes up by 800 (0 -> 800), monthly earnings MUST stay 0!
    assert snap["pending_total"] == 800.0
    assert snap["monthly_earnings"] == 0.0

    # Now Ramesh pays ₹800 -> settles pending and adds to monthly earnings!
    r1 = client.post("/api/voice/text", json={"session_id": "s2", "text": "Ramesh ne 800 rupaye de diye."})
    assert r1.json()["state"] == "awaiting_confirmation"
    r2 = client.post("/api/voice/confirm", json={"session_id": "s2", "decision": "confirm"})
    snap2 = r2.json()["dashboard"]
    assert snap2["pending_total"] == 0.0
    assert snap2["monthly_earnings"] == 800.0

    # Clear all data endpoint wipes DB cleanly back to empty
    cleared = client.post("/api/demo/reset").json()
    assert cleared["customers"] == []
    assert cleared["monthly_earnings"] == 0.0
    assert cleared["pending_total"] == 0.0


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
    assert d2["pending_action"]["customer_name"] == "Suresh"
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


def test_trace_id_generation_propagation_and_gdpr_logs(client: TestClient, caplog) -> None:
    import json as _json
    import logging
    from app.logging_config import JsonTraceFormatter

    fmt = JsonTraceFormatter()

    # 1. Auto-generated trace ID returned in header and JSON body
    r1 = client.post(
        "/api/voice/text",
        json={"session_id": "gdpr-secret-session-99", "text": "Ramesh Sharma se 800 rupaye lene baaki hain"},
    )
    assert r1.status_code == 200
    gen_trace = r1.headers.get("X-Trace-ID")
    assert gen_trace and len(gen_trace) >= 8
    assert r1.json()["trace_id"] == gen_trace

    # 2. Explicit X-Trace-ID propagated end-to-end across HTTP + model logs without PII
    caplog.clear()
    with caplog.at_level(logging.INFO):
        r2 = client.post(
            "/api/voice/text",
            headers={"X-Trace-ID": "trace-e2e-check-01"},
            json={"session_id": "gdpr-secret-session-99", "text": "Suresh Verma se 950 rupaye lene baaki hain"},
        )
    assert r2.status_code == 200
    assert r2.headers.get("X-Trace-ID") == "trace-e2e-check-01"
    assert r2.json()["trace_id"] == "trace-e2e-check-01"

    events = [_json.loads(fmt.format(rec)) for rec in caplog.records]
    traced_events = [e for e in events if e.get("trace_id") == "trace-e2e-check-01"]
    event_names = {e["event"] for e in traced_events}
    assert {
        "http_request_received",
        "local_model_request",
        "local_model_response",
        "voice_turn_outcome",
        "http_request_completed",
    } <= event_names

    # Strict GDPR check: raw speech text, customer names, amounts, and raw session_id never appear in logs
    raw_dump = _json.dumps(traced_events)
    for forbidden in ("Suresh", "Verma", "950", "lene baaki", "gdpr-secret-session-99", "testclient"):
        assert forbidden not in raw_dump


def test_gdpr_scrubber_blocks_accidental_pii() -> None:
    from app.logging_config import sanitize_fields

    scrubbed = sanitize_fields(
        {
            "model": "gemini-3.5-flash-lite",
            "transcript": "Ramesh se 800 rupaye",
            "customer_name": "Ramesh Sharma",
            "api_key": "AIza-secret",
            "client_ip": "1.2.3.4",
            "duration_ms": 120.5,
        }
    )
    assert scrubbed["model"] == "gemini-3.5-flash-lite"
    assert scrubbed["duration_ms"] == 120.5
    assert scrubbed["transcript"] == "[REDACTED_GDPR]"
    assert scrubbed["customer_name"] == "[REDACTED_GDPR]"
    assert scrubbed["api_key"] == "[REDACTED_GDPR]"
    assert scrubbed["client_ip"] == "[REDACTED_GDPR]"


def test_gemini_third_party_call_logs_model_and_trace_id(tmp_path: Path, monkeypatch, caplog) -> None:
    import json as _json
    import logging
    from types import SimpleNamespace
    from app.logging_config import JsonTraceFormatter
    from app.services.voice_engine import GeminiVoiceProvider

    fmt = JsonTraceFormatter()
    db_file = tmp_path / "gemini_trace.db"
    settings = Settings(
        voice_provider="gemini",
        gemini_api_key="dummy-key-for-mock",
        gemini_model="gemini-3.5-flash-lite",
        database_path=str(db_file),
        frontend_dist_dir=str(tmp_path / "missing_dist"),
    )
    init_db(str(db_file))

    class _FakeModels:
        def generate_content(self, **_kwargs):
            return SimpleNamespace(
                text='{"transcript":"Ramesh se kal subah 10 baje milna hai","intent":"CREATE_APPOINTMENT","slots":{"customer_name":"Ramesh Sharma","date_iso":"2026-12-01","time_24h":"10:00"},"language_used":"hinglish","confidence":0.94}',
                usage_metadata=SimpleNamespace(prompt_token_count=120, candidates_token_count=45),
            )

    monkeypatch.setattr(
        GeminiVoiceProvider,
        "_get_client",
        lambda self: SimpleNamespace(models=_FakeModels()),
    )

    app = create_app(settings)
    with TestClient(app) as tc:
        caplog.clear()
        with caplog.at_level(logging.INFO):
            res = tc.post(
                "/api/voice/turn",
                headers={"X-Trace-ID": "gem-trace-9988"},
                data={"session_id": "s-gem", "language": "auto"},
                files={"audio": ("clip.webm", b"fake-audio-bytes", "audio/webm")},
            )
        assert res.status_code == 200
        assert res.json()["provider"] == "gemini:gemini-3.5-flash-lite"
        assert res.json()["trace_id"] == "gem-trace-9988"

    logs = [_json.loads(fmt.format(rec)) for rec in caplog.records]
    tp_reqs = [e for e in logs if e.get("trace_id") == "gem-trace-9988" and e.get("event") == "third_party_api_request"]
    tp_resps = [e for e in logs if e.get("trace_id") == "gem-trace-9988" and e.get("event") == "third_party_api_response"]
    assert len(tp_reqs) == 1
    assert tp_reqs[0]["third_party"] == "google_gemini"
    assert tp_reqs[0]["model"] == "gemini-3.5-flash-lite"
    assert len(tp_resps) == 1
    assert tp_resps[0]["model"] == "gemini-3.5-flash-lite"
    assert tp_resps[0]["prompt_tokens"] == 120
    assert tp_resps[0]["output_tokens"] == 45
    assert "dummy-key-for-mock" not in _json.dumps(logs)
    assert "Ramesh" not in _json.dumps(logs)
