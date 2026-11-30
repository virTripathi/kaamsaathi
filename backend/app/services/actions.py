"""Parameterized SQLite queries, fuzzy customer matching, duplicate guards, and analytics."""

from datetime import datetime, timedelta
from difflib import SequenceMatcher
from typing import Optional
from app.db import get_conn, now_ist
from app.models import (
    AppointmentOut,
    CustomerSummaryOut,
    DashboardSnapshot,
    TransactionOut,
)


def format_rupees(amount: float) -> str:
    """Format INR integer cleanly without trailing .0 when whole."""
    rounded = round(amount, 2)
    if rounded.is_integer():
        return f"{int(rounded):,}"
    return f"{rounded:,.2f}"


def list_customer_names(db_path: str) -> list[str]:
    """Return all customer names currently stored in SQLite."""
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT name FROM customers ORDER BY id ASC").fetchall()
    return [row["name"] for row in rows]


def resolve_customer(db_path: str, spoken_name: str, create_if_missing: bool = True) -> tuple[Optional[int], str]:
    """Match spoken customer name fuzzily against DB, or create a clean record."""
    cleaned = " ".join(spoken_name.strip().split())
    if not cleaned:
        return None, ""

    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT id, name FROM customers").fetchall()
        lowered = cleaned.lower()

        # Exact or first-name prefix match first
        for row in rows:
            db_name = row["name"]
            if db_name.lower() == lowered:
                return row["id"], db_name
            first_token = db_name.split()[0].lower()
            if first_token == lowered:
                return row["id"], db_name

        # Fuzzy match for minor Whisper spelling drift (e.g., "Rames" -> "Ramesh Sharma")
        best_score = 0.0
        best_row = None
        for row in rows:
            db_name = row["name"]
            candidates = [db_name.lower(), db_name.split()[0].lower()]
            score = max(SequenceMatcher(None, lowered, cand).ratio() for cand in candidates)
            if score > best_score:
                best_score = score
                best_row = row

        if best_row is not None and best_score >= 0.78:
            return best_row["id"], best_row["name"]

        if not create_if_missing:
            return None, cleaned.title()

        display_name = cleaned.title()
        cur = conn.execute(
            "INSERT INTO customers (name, phone, area, created_at) VALUES (?, '', '', ?)",
            (display_name, now_ist().isoformat()),
        )
        return cur.lastrowid, display_name


def has_duplicate_appointment(
    db_path: str,
    customer_name: str,
    scheduled_date: str,
    scheduled_time: str,
) -> bool:
    """Return True if an active appointment exists for same customer and date within 30 mins."""
    _, resolved = resolve_customer(db_path, customer_name, create_if_missing=False)
    target_dt = datetime.strptime(f"{scheduled_date} {scheduled_time}", "%Y-%m-%d %H:%M")

    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT scheduled_time FROM appointments
            WHERE lower(customer_name) = lower(?)
              AND scheduled_date = ?
              AND status = 'scheduled'
            """,
            (resolved, scheduled_date),
        ).fetchall()

    for row in rows:
        existing_dt = datetime.strptime(f"{scheduled_date} {row['scheduled_time']}", "%Y-%m-%d %H:%M")
        if abs((target_dt - existing_dt).total_seconds()) <= 1800:
            return True
    return False


def has_duplicate_transaction(
    db_path: str,
    customer_name: str,
    amount: float,
    tx_type: str,
    window_minutes: int = 10,
) -> bool:
    """Return True if an identical payment entry was saved very recently."""
    _, resolved = resolve_customer(db_path, customer_name, create_if_missing=False)
    cutoff = (now_ist() - timedelta(minutes=window_minutes)).isoformat()

    with get_conn(db_path) as conn:
        row = conn.execute(
            """
            SELECT id FROM transactions
            WHERE lower(customer_name) = lower(?)
              AND ABS(amount - ?) < 0.01
              AND type = ?
              AND created_at >= ?
            LIMIT 1
            """,
            (resolved, amount, tx_type, cutoff),
        ).fetchone()
    return row is not None


def create_appointment(
    db_path: str,
    customer_name: str,
    scheduled_date: str,
    scheduled_time: str,
    task_note: str = "",
) -> AppointmentOut:
    """Insert a scheduled appointment into SQLite."""
    cust_id, resolved_name = resolve_customer(db_path, customer_name, create_if_missing=True)
    iso_now = now_ist().isoformat()
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO appointments (customer_id, customer_name, scheduled_date, scheduled_time, task_note, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'scheduled', ?)
            """,
            (cust_id, resolved_name, scheduled_date, scheduled_time, task_note.strip() or "Service visit", iso_now),
        )
        row = conn.execute("SELECT * FROM appointments WHERE id = ?", (cur.lastrowid,)).fetchone()
    return AppointmentOut(**dict(row))


def record_pending_payment(
    db_path: str,
    customer_name: str,
    amount: float,
    note: str = "",
) -> TransactionOut:
    """Insert a pending payment (udhaar / baaki) record."""
    cust_id, resolved_name = resolve_customer(db_path, customer_name, create_if_missing=True)
    iso_now = now_ist().isoformat()
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO transactions (customer_id, customer_name, amount, type, note, settled_at, created_at)
            VALUES (?, ?, ?, 'pending', ?, NULL, ?)
            """,
            (cust_id, resolved_name, round(amount, 2), note.strip() or "Kaam ka baaki payment", iso_now),
        )
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (cur.lastrowid,)).fetchone()
    return TransactionOut(**dict(row))


def record_payment_received(
    db_path: str,
    customer_name: str,
    amount: float,
    note: str = "",
) -> TransactionOut:
    """Settle matching pending payment or add a fresh earned payment record."""
    cust_id, resolved_name = resolve_customer(db_path, customer_name, create_if_missing=True)
    iso_now = now_ist().isoformat()
    with get_conn(db_path) as conn:
        pending_row = conn.execute(
            """
            SELECT id, amount, note FROM transactions
            WHERE lower(customer_name) = lower(?) AND type = 'pending'
            ORDER BY id ASC
            LIMIT 1
            """,
            (resolved_name,),
        ).fetchone()

        if pending_row is not None and abs(float(pending_row["amount"]) - amount) < 0.01:
            conn.execute(
                "UPDATE transactions SET type = 'earned', settled_at = ? WHERE id = ?",
                (iso_now, pending_row["id"]),
            )
            row = conn.execute("SELECT * FROM transactions WHERE id = ?", (pending_row["id"],)).fetchone()
            return TransactionOut(**dict(row))

        if pending_row is not None and amount < float(pending_row["amount"]):
            remaining = round(float(pending_row["amount"]) - amount, 2)
            conn.execute("UPDATE transactions SET amount = ? WHERE id = ?", (remaining, pending_row["id"]))

        cur = conn.execute(
            """
            INSERT INTO transactions (customer_id, customer_name, amount, type, note, settled_at, created_at)
            VALUES (?, ?, ?, 'earned', ?, ?, ?)
            """,
            (cust_id, resolved_name, round(amount, 2), note.strip() or "Payment received", iso_now, iso_now),
        )
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (cur.lastrowid,)).fetchone()
    return TransactionOut(**dict(row))


def delete_latest_entry(db_path: str) -> Optional[str]:
    """Delete the most recently created appointment or transaction."""
    with get_conn(db_path) as conn:
        appt = conn.execute(
            "SELECT id, customer_name, created_at FROM appointments ORDER BY id DESC LIMIT 1"
        ).fetchone()
        tx = conn.execute(
            "SELECT id, customer_name, amount, created_at FROM transactions ORDER BY id DESC LIMIT 1"
        ).fetchone()

        if appt is None and tx is None:
            return None

        if appt is not None and (tx is None or appt["created_at"] >= tx["created_at"]):
            conn.execute("DELETE FROM appointments WHERE id = ?", (appt["id"],))
            return f"{appt['customer_name']} ki latest appointment delete kar di gayi."

        assert tx is not None
        conn.execute("DELETE FROM transactions WHERE id = ?", (tx["id"],))
        return f"{tx['customer_name']} ki ₹{format_rupees(float(tx['amount']))} wali entry delete kar di gayi."


def query_earnings_summary(db_path: str, scope: Optional[str] = "month") -> str:
    """Compute spoken earnings answer strictly from earned transactions."""
    now = now_ist()
    today_prefix = now.date().isoformat()
    month_prefix = now.strftime("%Y-%m")

    with get_conn(db_path) as conn:
        if scope == "today":
            row = conn.execute(
                """
                SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
                WHERE type = 'earned' AND substr(COALESCE(settled_at, created_at), 1, 10) = ?
                """,
                (today_prefix,),
            ).fetchone()
            total = float(row["total"])
            return f"Aaj aapki total recorded kamai {format_rupees(total)} rupaye hai."

        row = conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
            WHERE type = 'earned' AND substr(COALESCE(settled_at, created_at), 1, 7) = ?
            """,
            (month_prefix,),
        ).fetchone()
        total = float(row["total"])
        return f"Is mahine aapki total recorded kamai {format_rupees(total)} rupaye hai."


def query_pending_summary(db_path: str, customer_name: Optional[str] = None) -> str:
    """Compute spoken pending dues (udhaar/baaki) answer."""
    with get_conn(db_path) as conn:
        if customer_name:
            _, resolved = resolve_customer(db_path, customer_name, create_if_missing=False)
            row = conn.execute(
                """
                SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
                WHERE type = 'pending' AND lower(customer_name) = lower(?)
                """,
                (resolved,),
            ).fetchone()
            amt = float(row["total"])
            if amt <= 0:
                return f"{resolved} se abhi koi paisa lena baaki nahi hai."
            return f"{resolved} se {format_rupees(amt)} rupaye lene baaki hain."

        rows = conn.execute(
            """
            SELECT customer_name, SUM(amount) AS total
            FROM transactions
            WHERE type = 'pending'
            GROUP BY customer_name
            HAVING total > 0
            ORDER BY total DESC
            """
        ).fetchall()

    if not rows:
        return "Badhiya! Abhi kisi bhi customer se koi paisa lena baaki nahi hai."

    grand_total = sum(float(r["total"]) for r in rows)
    parts = [f"{r['customer_name']} se {format_rupees(float(r['total']))} rupaye" for r in rows[:5]]
    summary = ", ".join(parts)
    return (
        f"Aapke {len(rows)} customers se kul {format_rupees(grand_total)} rupaye lene baaki hain: "
        f"{summary}."
    )


def query_schedule_summary(
    db_path: str,
    date_iso: Optional[str] = None,
    date_label: Optional[str] = None,
) -> str:
    """Read back scheduled appointments in chronological order."""
    now = now_ist()
    target_date = date_iso or now.date().isoformat()
    if date_label == "tomorrow" or target_date == (now.date() + timedelta(days=1)).isoformat():
        spoken_day = "Kal"
    elif target_date == now.date().isoformat():
        spoken_day = "Aaj"
    else:
        spoken_day = target_date

    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT customer_name, scheduled_time, task_note
            FROM appointments
            WHERE scheduled_date = ? AND status = 'scheduled'
            ORDER BY scheduled_time ASC
            """,
            (target_date,),
        ).fetchall()

    if not rows:
        return f"{spoken_day} ke liye abhi koi appointment scheduled nahi hai."

    items = []
    for row in rows:
        time_txt = _format_time_spoken(row["scheduled_time"])
        note = row["task_note"]
        items.append(f"{time_txt} {row['customer_name']} ({note})")
    joined = ", aur ".join(items) if len(items) == 2 else ", ".join(items)
    return f"{spoken_day} aapki {len(rows)} appointments hain: {joined}."


def _format_time_spoken(time_24h: str) -> str:
    """Convert 24h HH:MM string into natural Indian spoken time."""
    hour_str, minute_str = time_24h.split(":")
    hour = int(hour_str)
    minute = int(minute_str)
    if hour < 12:
        period = "subah"
        display_hour = hour if hour > 0 else 12
    elif hour < 17:
        period = "dopahar"
        display_hour = hour - 12 if hour > 12 else 12
    else:
        period = "shaam"
        display_hour = hour - 12 if hour > 12 else 12

    if minute == 0:
        return f"{period} {display_hour} baje"
    return f"{period} {display_hour}:{minute:02d} baje"


def patch_appointment(
    db_path: str,
    appt_id: int,
    status: Optional[str] = None,
    scheduled_date: Optional[str] = None,
    scheduled_time: Optional[str] = None,
    task_note: Optional[str] = None,
) -> Optional[AppointmentOut]:
    """Update editable fields on an existing appointment."""
    updates: list[str] = []
    params: list[object] = []
    for col, val in (
        ("status", status),
        ("scheduled_date", scheduled_date),
        ("scheduled_time", scheduled_time),
        ("task_note", task_note),
    ):
        if val is not None:
            updates.append(f"{col} = ?")
            params.append(val)
    if not updates:
        return None
    params.append(appt_id)

    with get_conn(db_path) as conn:
        conn.execute(f"UPDATE appointments SET {', '.join(updates)} WHERE id = ?", params)
        row = conn.execute("SELECT * FROM appointments WHERE id = ?", (appt_id,)).fetchone()
    return AppointmentOut(**dict(row)) if row else None


def delete_appointment(db_path: str, appt_id: int) -> bool:
    """Delete an appointment by id."""
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM appointments WHERE id = ?", (appt_id,))
    return cur.rowcount > 0


def patch_transaction(
    db_path: str,
    tx_id: int,
    tx_type: Optional[str] = None,
    amount: Optional[float] = None,
    note: Optional[str] = None,
) -> Optional[TransactionOut]:
    """Mark pending payment as earned or update amount/note."""
    updates: list[str] = []
    params: list[object] = []
    if tx_type is not None:
        updates.append("type = ?")
        params.append(tx_type)
        if tx_type == "earned":
            updates.append("settled_at = ?")
            params.append(now_ist().isoformat())
        else:
            updates.append("settled_at = NULL")
    if amount is not None:
        updates.append("amount = ?")
        params.append(round(amount, 2))
    if note is not None:
        updates.append("note = ?")
        params.append(note.strip())
    if not updates:
        return None
    params.append(tx_id)

    with get_conn(db_path) as conn:
        conn.execute(f"UPDATE transactions SET {', '.join(updates)} WHERE id = ?", params)
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
    return TransactionOut(**dict(row)) if row else None


def delete_transaction(db_path: str, tx_id: int) -> bool:
    """Delete a transaction by id."""
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
    return cur.rowcount > 0


def get_dashboard_snapshot(db_path: str) -> DashboardSnapshot:
    """Aggregate live dashboard KPIs, appointments, transactions, and customer balances."""
    now = now_ist()
    today_iso = now.date().isoformat()
    tomorrow_iso = (now.date() + timedelta(days=1)).isoformat()
    month_prefix = now.strftime("%Y-%m")

    with get_conn(db_path) as conn:
        monthly_row = conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
            WHERE type = 'earned' AND substr(COALESCE(settled_at, created_at), 1, 7) = ?
            """,
            (month_prefix,),
        ).fetchone()
        today_row = conn.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS total FROM transactions
            WHERE type = 'earned' AND substr(COALESCE(settled_at, created_at), 1, 10) = ?
            """,
            (today_iso,),
        ).fetchone()
        pending_row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM transactions WHERE type = 'pending'"
        ).fetchone()

        appts = [
            AppointmentOut(**dict(r))
            for r in conn.execute(
                """
                SELECT * FROM appointments
                WHERE status != 'cancelled'
                ORDER BY scheduled_date ASC, scheduled_time ASC
                LIMIT 25
                """
            ).fetchall()
        ]
        txs = [
            TransactionOut(**dict(r))
            for r in conn.execute(
                "SELECT * FROM transactions ORDER BY id DESC LIMIT 25"
            ).fetchall()
        ]
        cust_rows = conn.execute(
            """
            SELECT
                c.id,
                c.name,
                c.area,
                COALESCE(SUM(CASE WHEN t.type = 'pending' THEN t.amount ELSE 0 END), 0) AS pending_amount,
                COALESCE(SUM(CASE WHEN t.type = 'earned' THEN t.amount ELSE 0 END), 0) AS total_earned
            FROM customers c
            LEFT JOIN transactions t ON t.customer_id = c.id
            GROUP BY c.id
            ORDER BY pending_amount DESC, total_earned DESC
            """
        ).fetchall()

    today_count = sum(1 for a in appts if a.scheduled_date == today_iso and a.status == "scheduled")
    tomorrow_count = sum(1 for a in appts if a.scheduled_date == tomorrow_iso and a.status == "scheduled")

    return DashboardSnapshot(
        monthly_earnings=round(float(monthly_row["total"]), 2),
        today_earnings=round(float(today_row["total"]), 2),
        pending_total=round(float(pending_row["total"]), 2),
        today_appointments_count=today_count,
        tomorrow_appointments_count=tomorrow_count,
        appointments=appts,
        transactions=txs,
        customers=[CustomerSummaryOut(**dict(r)) for r in cust_rows],
    )
