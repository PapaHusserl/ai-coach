"""Подъём: время, когда встал (день YYYY-MM-DD, время YYYY-MM-DD HH:MM:SS), строка на день."""

import sqlite3


def get_wake(conn: sqlite3.Connection, day: str) -> str | None:
    row = conn.execute("SELECT woke_at FROM wake_log WHERE date = ?", (day,)).fetchone()
    return None if row is None else str(row[0])


def set_wake(conn: sqlite3.Connection, day: str, at: str, now: str) -> None:
    """Записать или заменить подъём дня day."""
    conn.execute(
        "INSERT INTO wake_log (date, woke_at, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT (date) DO UPDATE SET woke_at = excluded.woke_at, "
        "updated_at = excluded.updated_at",
        (day, at, now),
    )
