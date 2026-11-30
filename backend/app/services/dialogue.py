"""Shared dialogue state machine, confirmation gate, slot filling, and duplicate guards."""

from datetime import timedelta
import json
from typing import Optional
from app.db import get_conn, now_ist
from app.models import (
    ConfirmTurnRequest,
    LanguageUsed,
    NLUExtraction,
    PendingActionCard,
    VoiceTurnResponse,
)
from app.services import actions

MAX_REASONABLE_AMOUNT = 1_000_000.0


def _load_session(db_path: str, session_id: str) -> tuple[Optional[dict], Optional[dict]]:
    """Return (pending_action_dict, partial_intent_dict) for the session."""
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT pending_action_json, partial_intent_json FROM dialogue_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    if row is None:
        return None, None
    pending = json.loads(row["pending_action_json"]) if row["pending_action_json"] else None
    partial = json.loads(row["partial_intent_json"]) if row["partial_intent_json"] else None
    return pending, partial


def _save_session(
    db_path: str,
    session_id: str,
    pending_action: Optional[dict],
    partial_intent: Optional[dict],
) -> None:
    """Persist pending confirmation or slot-filling context per session."""
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO dialogue_sessions (session_id, pending_action_json, partial_intent_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                pending_action_json = excluded.pending_action_json,
                partial_intent_json = excluded.partial_intent_json,
                updated_at = excluded.updated_at
            """,
            (
                session_id,
                json.dumps(pending_action) if pending_action else None,
                json.dumps(partial_intent) if partial_intent else None,
                now_ist().isoformat(),
            ),
        )


def get_session_flags(db_path: str, session_id: str) -> tuple[bool, Optional[str]]:
    """Return (has_pending_confirmation, awaiting_slot_name) for NLU context."""
    pending, partial = _load_session(db_path, session_id)
    awaiting_slot = partial.get("missing_slot") if partial else None
    return pending is not None, awaiting_slot


def _friendly_date_label(date_iso: str, language: LanguageUsed) -> str:
    today = now_ist().date()
    if date_iso == today.isoformat():
        return "today" if language == "en" else "aaj"
    if date_iso == (today + timedelta(days=1)).isoformat():
        return "tomorrow" if language == "en" else "kal"
    if date_iso == (today + timedelta(days=2)).isoformat():
        return "day after tomorrow" if language == "en" else "parso"
    return date_iso


def _execute_pending(db_path: str, pending: dict, language: LanguageUsed) -> str:
    """Commit a confirmed pending action to SQLite and return spoken confirmation."""
    action_type = pending["action_type"]
    if action_type == "CREATE_APPOINTMENT":
        appt = actions.create_appointment(
            db_path=db_path,
            customer_name=pending["customer_name"],
            scheduled_date=pending["date_iso"],
            scheduled_time=pending["time_24h"],
            task_note=pending.get("note") or "Service visit",
        )
        if language == "en":
            return f"Appointment saved with {appt.customer_name}."
        return f"Appointment save ho gayi. {appt.customer_name} ke saath visit schedule kar di hai."

    if action_type == "RECORD_PENDING_PAYMENT":
        tx = actions.record_pending_payment(
            db_path=db_path,
            customer_name=pending["customer_name"],
            amount=float(pending["amount"]),
            note=pending.get("note") or "",
        )
        amt = actions.format_rupees(tx.amount)
        if language == "en":
            return f"Added ₹{amt} pending payment for {tx.customer_name}."
        return f"{tx.customer_name} ke naam {amt} rupaye baaki add kar diye hain."

    if action_type == "RECORD_PAYMENT_RECEIVED":
        tx = actions.record_payment_received(
            db_path=db_path,
            customer_name=pending["customer_name"],
            amount=float(pending["amount"]),
            note=pending.get("note") or "",
        )
        amt = actions.format_rupees(tx.amount)
        if language == "en":
            return f"Recorded ₹{amt} received from {tx.customer_name}."
        return f"Badhiya! {tx.customer_name} ke {amt} rupaye kamai mein add ho gaye."

    if action_type == "DELETE_LAST":
        deleted_msg = actions.delete_latest_entry(db_path)
        return deleted_msg or "Delete karne ke liye koi recent entry nahi mili."

    return "Action save ho gaya."


def process_extraction(db_path: str, session_id: str, ext: NLUExtraction) -> VoiceTurnResponse:
    """Run guardrails, slot completion, confirmation state, or DB query for an extraction."""
    pending, partial = _load_session(db_path, session_id)
    lang = ext.language_used

    # 1. Low-confidence / noise guardrail (do NOT wipe valid pending confirmation)
    if ext.intent == "CLARIFY" or ext.confidence < 0.4:
        reply = ext.clarification_question or (
            "Aawaz saaf nahi aayi, please thoda paas bolkar dobara batayein."
        )
        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text=reply,
            language_used=lang,
            intent="CLARIFY",
            state="clarify",
            pending_action=PendingActionCard(**pending) if pending else None,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    # 2. Merge multi-turn partial slot filling if waiting on missing slot
    if partial is not None:
        if ext.intent == "CANCEL_NO":
            _save_session(db_path, session_id, None, None)
            return VoiceTurnResponse(
                session_id=session_id,
                transcript=ext.transcript,
                reply_text="Theek hai, cancel kar diya." if lang != "en" else "Okay, cancelled.",
                language_used=lang,
                intent="CANCEL_NO",
                state="idle",
                pending_action=None,
                confidence=ext.confidence,
                provider=ext.provider,
                dashboard=actions.get_dashboard_snapshot(db_path),
            )
        if partial.get("missing_slot") == "amount" and ext.slots.amount is not None:
            ext.intent = partial["intent"]
            ext.slots.customer_name = ext.slots.customer_name or partial.get("customer_name")
            ext.slots.note = ext.slots.note or partial.get("note")
            partial = None
        elif partial.get("missing_slot") == "customer_name" and ext.slots.customer_name:
            ext.intent = partial["intent"]
            ext.slots.amount = ext.slots.amount if ext.slots.amount is not None else partial.get("amount")
            ext.slots.date_iso = ext.slots.date_iso or partial.get("date_iso")
            ext.slots.time_24h = ext.slots.time_24h or partial.get("time_24h")
            partial = None

    # 3. Handle confirmation or cancellation when pending card exists
    if ext.intent == "CONFIRM_YES":
        if pending is None:
            return VoiceTurnResponse(
                session_id=session_id,
                transcript=ext.transcript,
                reply_text="Abhi save karne ke liye koi pending action nahi hai. Naya kaam ya payment bolein.",
                language_used=lang,
                intent="CONFIRM_YES",
                state="idle",
                pending_action=None,
                confidence=ext.confidence,
                provider=ext.provider,
                dashboard=actions.get_dashboard_snapshot(db_path),
            )
        reply = _execute_pending(db_path, pending, lang)
        _save_session(db_path, session_id, None, None)
        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text=reply,
            language_used=lang,
            intent="CONFIRM_YES",
            state="saved",
            pending_action=None,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    if ext.intent == "CANCEL_NO":
        _save_session(db_path, session_id, None, None)
        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text="Theek hai, cancel kar diya. Kuch save nahi kiya." if lang != "en" else "Cancelled. Nothing was saved.",
            language_used=lang,
            intent="CANCEL_NO",
            state="idle",
            pending_action=None,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    # 4. Read-only queries execute immediately (no confirmation friction)
    if ext.intent == "QUERY_EARNINGS":
        reply = actions.query_earnings_summary(db_path, ext.slots.query_scope)
        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text=reply,
            language_used=lang,
            intent="QUERY_EARNINGS",
            state="answered",
            pending_action=PendingActionCard(**pending) if pending else None,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    if ext.intent == "QUERY_PENDING_PAYMENTS":
        reply = actions.query_pending_summary(db_path, ext.slots.customer_name)
        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text=reply,
            language_used=lang,
            intent="QUERY_PENDING_PAYMENTS",
            state="answered",
            pending_action=PendingActionCard(**pending) if pending else None,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    if ext.intent == "QUERY_SCHEDULE":
        reply = actions.query_schedule_summary(db_path, ext.slots.date_iso, ext.slots.date_label)
        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text=reply,
            language_used=lang,
            intent="QUERY_SCHEDULE",
            state="answered",
            pending_action=PendingActionCard(**pending) if pending else None,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    # 5. Mutating intents always check missing slots, sanity bounds, duplicates, then confirm
    if ext.intent == "DELETE_LAST":
        card = PendingActionCard(
            action_type="DELETE_LAST",
            summary_text="Latest entry delete karein?",
        )
        _save_session(db_path, session_id, card.model_dump(), None)
        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text="Kya aap latest recorded entry delete karna chahte hain? Haan ya Nahi bolein.",
            language_used=lang,
            intent="DELETE_LAST",
            state="awaiting_confirmation",
            pending_action=card,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    if ext.intent == "CREATE_APPOINTMENT":
        if not ext.slots.customer_name:
            _save_session(
                db_path,
                session_id,
                None,
                {
                    "intent": "CREATE_APPOINTMENT",
                    "missing_slot": "customer_name",
                    "date_iso": ext.slots.date_iso,
                    "time_24h": ext.slots.time_24h,
                },
            )
            return VoiceTurnResponse(
                session_id=session_id,
                transcript=ext.transcript,
                reply_text="Kis customer ke saath appointment save karni hai?",
                language_used=lang,
                intent="CREATE_APPOINTMENT",
                state="awaiting_slot",
                pending_action=None,
                confidence=ext.confidence,
                provider=ext.provider,
                dashboard=actions.get_dashboard_snapshot(db_path),
            )

        date_iso = ext.slots.date_iso or (now_ist().date() + timedelta(days=1)).isoformat()
        time_24h = ext.slots.time_24h or "10:00"
        _, resolved_name = actions.resolve_customer(db_path, ext.slots.customer_name, create_if_missing=False)
        is_dup = actions.has_duplicate_appointment(db_path, resolved_name, date_iso, time_24h)
        day_txt = _friendly_date_label(date_iso, lang)
        time_spoken = actions._format_time_spoken(time_24h)
        card = PendingActionCard(
            action_type="CREATE_APPOINTMENT",
            summary_text=f"{resolved_name} · {day_txt} {time_spoken}",
            customer_name=resolved_name,
            date_iso=date_iso,
            time_24h=time_24h,
            note=ext.slots.note or "Service visit",
            is_duplicate=is_dup,
        )
        _save_session(db_path, session_id, card.model_dump(), None)
        if is_dup:
            reply = (
                f"Dhyan dein: {resolved_name} ke saath {day_txt} {time_spoken} ki appointment pehle se saved hai. "
                "Kya phir bhi save kar doon?"
            )
        elif lang == "en":
            reply = f"Got it! Save appointment with {resolved_name} for {day_txt} at {time_24h}?"
        else:
            reply = f"Theek hai! {resolved_name} ke saath {day_txt} {time_spoken} ki appointment save kar doon?"

        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text=reply,
            language_used=lang,
            intent="CREATE_APPOINTMENT",
            state="awaiting_confirmation",
            pending_action=card,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    if ext.intent in ("RECORD_PENDING_PAYMENT", "RECORD_PAYMENT_RECEIVED"):
        if ext.slots.amount is None:
            _save_session(
                db_path,
                session_id,
                None,
                {
                    "intent": ext.intent,
                    "missing_slot": "amount",
                    "customer_name": ext.slots.customer_name,
                    "note": ext.slots.note,
                },
            )
            who = ext.slots.customer_name or "Customer"
            return VoiceTurnResponse(
                session_id=session_id,
                transcript=ext.transcript,
                reply_text=f"{who} ke liye kitne rupaye record karne hain?",
                language_used=lang,
                intent=ext.intent,
                state="awaiting_slot",
                pending_action=None,
                confidence=ext.confidence,
                provider=ext.provider,
                dashboard=actions.get_dashboard_snapshot(db_path),
            )

        if ext.slots.amount <= 0 or ext.slots.amount > MAX_REASONABLE_AMOUNT:
            return VoiceTurnResponse(
                session_id=session_id,
                transcript=ext.transcript,
                reply_text="Amount sahi nahi lag raha. Please sahi rupaye dobara bolein.",
                language_used=lang,
                intent="CLARIFY",
                state="clarify",
                pending_action=None,
                confidence=ext.confidence,
                provider=ext.provider,
                dashboard=actions.get_dashboard_snapshot(db_path),
            )

        if not ext.slots.customer_name:
            _save_session(
                db_path,
                session_id,
                None,
                {
                    "intent": ext.intent,
                    "missing_slot": "customer_name",
                    "amount": ext.slots.amount,
                    "note": ext.slots.note,
                },
            )
            return VoiceTurnResponse(
                session_id=session_id,
                transcript=ext.transcript,
                reply_text=f"{actions.format_rupees(ext.slots.amount)} rupaye kis customer ke naam likhne hain?",
                language_used=lang,
                intent=ext.intent,
                state="awaiting_slot",
                pending_action=None,
                confidence=ext.confidence,
                provider=ext.provider,
                dashboard=actions.get_dashboard_snapshot(db_path),
            )

        _, resolved_name = actions.resolve_customer(db_path, ext.slots.customer_name, create_if_missing=False)
        tx_type = "pending" if ext.intent == "RECORD_PENDING_PAYMENT" else "earned"
        is_dup = actions.has_duplicate_transaction(db_path, resolved_name, ext.slots.amount, tx_type)
        amt_txt = actions.format_rupees(ext.slots.amount)
        label = "baaki (pending)" if tx_type == "pending" else "received (kamai)"
        card = PendingActionCard(
            action_type=ext.intent,
            summary_text=f"{resolved_name} · ₹{amt_txt} {label}",
            customer_name=resolved_name,
            amount=ext.slots.amount,
            note=ext.slots.note or ("Pending payment" if tx_type == "pending" else "Payment received"),
            is_duplicate=is_dup,
        )
        _save_session(db_path, session_id, card.model_dump(), None)
        if is_dup:
            reply = (
                f"Dhyan dein: {resolved_name} ki ₹{amt_txt} wali entry abhi save hui thi. "
                "Kya phir bhi dobara add karoon?"
            )
        elif tx_type == "pending":
            reply = (
                f"Save {amt_txt} rupees pending for {resolved_name}?"
                if lang == "en"
                else f"Theek hai! {resolved_name} ke naam {amt_txt} rupaye baaki save kar doon?"
            )
        else:
            reply = (
                f"Record {amt_txt} rupees received from {resolved_name}?"
                if lang == "en"
                else f"Theek hai! {resolved_name} se {amt_txt} rupaye mile, kamai mein save kar doon?"
            )

        return VoiceTurnResponse(
            session_id=session_id,
            transcript=ext.transcript,
            reply_text=reply,
            language_used=lang,
            intent=ext.intent,
            state="awaiting_confirmation",
            pending_action=card,
            confidence=ext.confidence,
            provider=ext.provider,
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    return VoiceTurnResponse(
        session_id=session_id,
        transcript=ext.transcript,
        reply_text="Please apna kaam, payment ya sawal dobara bolein.",
        language_used=lang,
        intent="CLARIFY",
        state="clarify",
        pending_action=None,
        confidence=ext.confidence,
        provider=ext.provider,
        dashboard=actions.get_dashboard_snapshot(db_path),
    )


def handle_tap_confirm(db_path: str, req: ConfirmTurnRequest) -> VoiceTurnResponse:
    """Confirm or cancel pending card via 1-tap UI button (with optional inline corrections)."""
    pending, _ = _load_session(db_path, req.session_id)
    if req.decision == "cancel" or pending is None:
        _save_session(db_path, req.session_id, None, None)
        return VoiceTurnResponse(
            session_id=req.session_id,
            transcript="[Tap Cancel]",
            reply_text="Theek hai, cancel kar diya. Kuch save nahi kiya.",
            language_used="hinglish",
            intent="CANCEL_NO",
            state="idle",
            pending_action=None,
            confidence=1.0,
            provider="ui_confirm",
            dashboard=actions.get_dashboard_snapshot(db_path),
        )

    if req.customer_name:
        pending["customer_name"] = req.customer_name.strip()
    if req.amount is not None and req.amount > 0:
        pending["amount"] = req.amount
    if req.date_iso:
        pending["date_iso"] = req.date_iso
    if req.time_24h:
        pending["time_24h"] = req.time_24h

    reply = _execute_pending(db_path, pending, "hinglish")
    _save_session(db_path, req.session_id, None, None)
    return VoiceTurnResponse(
        session_id=req.session_id,
        transcript="[Tap Confirm]",
        reply_text=reply,
        language_used="hinglish",
        intent="CONFIRM_YES",
        state="saved",
        pending_action=None,
        confidence=1.0,
        provider="ui_confirm",
        dashboard=actions.get_dashboard_snapshot(db_path),
    )
