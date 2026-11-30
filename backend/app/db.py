"""SQLite persistence layer, schema initialization, and realistic trade seed data."""

from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from typing import Iterator
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now_ist() -> datetime:
    """Return current timezone-aware datetime in IST."""
    return datetime.now(IST)


@contextmanager
def get_conn(db_path: str) -> Iterator[sqlite3.Connection]:
    """Yield a configured SQLite connection with WAL mode and Row factory."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str) -> None:
    """Create tables if needed and seed initial demo data when empty."""
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                phone TEXT NOT NULL DEFAULT '',
                area TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
                customer_name TEXT NOT NULL,
                scheduled_date TEXT NOT NULL,
                scheduled_time TEXT NOT NULL,
                task_note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled', 'completed', 'cancelled')),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
                customer_name TEXT NOT NULL,
                amount REAL NOT NULL,
                type TEXT NOT NULL CHECK(type IN ('earned', 'pending')),
                note TEXT NOT NULL DEFAULT '',
                settled_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS dialogue_sessions (
                session_id TEXT PRIMARY KEY,
                pending_action_json TEXT,
                partial_intent_json TEXT,
                history_json TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL
            );
            """
        )
    seed_demo_data(db_path, force=False)


def seed_demo_data(db_path: str, force: bool = False) -> None:
    """Populate realistic electrician/plumber trade data for first-run experience."""
    with get_conn(db_path) as conn:
        if force:
            conn.executescript(
                """
                DELETE FROM appointments;
                DELETE FROM transactions;
                DELETE FROM customers;
                DELETE FROM dialogue_sessions;
                """
            )
        else:
            existing = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
            if existing > 0:
                return

        now = now_ist()
        today = now.date()
        tomorrow = today + timedelta(days=1)
        month_start = today.replace(day=1)
        iso_now = now.isoformat()

        # Keep monthly earned entries strictly inside current calendar month regardless of date.
        day_a = min(today, month_start + timedelta(days=1))
        day_b = min(today, month_start + timedelta(days=4))
        day_c = min(today, month_start + timedelta(days=8))
        day_d = min(today, month_start + timedelta(days=12))

        customers = [
            ("Ramesh Sharma", "9811011223", "Sector 14", iso_now),
            ("Suresh Verma", "9820044556", "Indira Nagar", iso_now),
            ("Anita Madam", "9876512340", "Gomti Nagar", iso_now),
            ("Vikram Motor", "9910234567", "Transport Nagar", iso_now),
            ("Mohan Kirana", "9711456789", "Main Market", iso_now),
        ]
        conn.executemany(
            "INSERT INTO customers (name, phone, area, created_at) VALUES (?, ?, ?, ?)",
            customers,
        )

        cust_ids = {
            row["name"]: row["id"]
            for row in conn.execute("SELECT id, name FROM customers").fetchall()
        }

        # Monthly earnings sum cleanly to ₹32,500 (₹1,500 earned today).
        transactions = [
            (
                cust_ids["Anita Madam"],
                "Anita Madam",
                12000.0,
                "earned",
                "House full MCB & earthing rewiring",
                f"{day_a.isoformat()}T18:30:00+05:30",
                f"{day_a.isoformat()}T18:30:00+05:30",
            ),
            (
                cust_ids["Vikram Motor"],
                "Vikram Motor",
                8500.0,
                "earned",
                "Submersible pump panel repair",
                f"{day_b.isoformat()}T17:15:00+05:30",
                f"{day_b.isoformat()}T17:15:00+05:30",
            ),
            (
                cust_ids["Mohan Kirana"],
                "Mohan Kirana",
                6200.0,
                "earned",
                "Inverter & shop LED fitting",
                f"{day_c.isoformat()}T16:00:00+05:30",
                f"{day_c.isoformat()}T16:00:00+05:30",
            ),
            (
                cust_ids["Ramesh Sharma"],
                "Ramesh Sharma",
                4300.0,
                "earned",
                "Bathroom geyser & mixer fitting",
                f"{day_d.isoformat()}T14:20:00+05:30",
                f"{day_d.isoformat()}T14:20:00+05:30",
            ),
            (
                cust_ids["Suresh Verma"],
                "Suresh Verma",
                1500.0,
                "earned",
                "Morning AC socket replacement",
                f"{today.isoformat()}T10:45:00+05:30",
                f"{today.isoformat()}T10:45:00+05:30",
            ),
            # Pending dues (Udhaar / Baaki) total ₹3,700 (Ramesh starts at ₹0 pending for clean demo).
            (
                cust_ids["Suresh Verma"],
                "Suresh Verma",
                1200.0,
                "pending",
                "Hall switchboard & fan capacitor",
                None,
                f"{day_c.isoformat()}T19:00:00+05:30",
            ),
            (
                cust_ids["Vikram Motor"],
                "Vikram Motor",
                2500.0,
                "pending",
                "3-phase starter winding check",
                None,
                f"{day_d.isoformat()}T18:10:00+05:30",
            ),
        ]
        conn.executemany(
            """
            INSERT INTO transactions (customer_id, customer_name, amount, type, note, settled_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            transactions,
        )

        # Leave tomorrow morning 10:00 AM open for clean demo booking of "Ramesh kal subah 10 baje".
        appointments = [
            (
                cust_ids["Anita Madam"],
                "Anita Madam",
                today.isoformat(),
                "11:30",
                "Kitchen sink tap leak check",
                "scheduled",
                iso_now,
            ),
            (
                cust_ids["Mohan Kirana"],
                "Mohan Kirana",
                today.isoformat(),
                "16:30",
                "Shop inverter MCB check",
                "scheduled",
                iso_now,
            ),
            (
                cust_ids["Suresh Verma"],
                "Suresh Verma",
                tomorrow.isoformat(),
                "15:00",
                "Bedroom ceiling fan regulator change",
                "scheduled",
                iso_now,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO appointments (customer_id, customer_name, scheduled_date, scheduled_time, task_note, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            appointments,
        )
