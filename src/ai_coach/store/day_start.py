"""Старт дня: время первого за день синка Garmin (день YYYY-MM-DD, время ISO), строка на день."""

import sqlite3


def get_day_start(conn: sqlite3.Connection, day: str) -> str | None:
    row = conn.execute("SELECT started_at FROM day_start WHERE date = ?", (day,)).fetchone()
    return None if row is None else str(row[0])


def set_day_start(conn: sqlite3.Connection, day: str, at: str) -> bool:
    """Записать старт дня; True - записан впервые, False - старт этого дня уже был."""
    cursor = conn.execute(
        "INSERT OR IGNORE INTO day_start (date, started_at) VALUES (?, ?)", (day, at)
    )
    return cursor.rowcount > 0
