"""Отпуск: периоды day_off (даты YYYY-MM-DD включительно), не пересекаются."""

import sqlite3
from typing import Any

from ai_coach.store.db import fetch_all, insert


def overlapping(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Периоды, задевающие [start, end], по началу."""
    return fetch_all(
        conn,
        "SELECT * FROM day_off WHERE start_date <= ? AND end_date >= ? ORDER BY start_date, id",
        (end, start),
    )


def add_day_off(conn: sqlite3.Connection, start: str, end: str, created_at: str) -> int:
    """Новый период; проверку пересечения делает вызывающий (overlapping)."""
    return insert(conn, "day_off", {"start_date": start, "end_date": end, "created_at": created_at})


def list_days_off(conn: sqlite3.Connection, since: str | None = None) -> list[dict[str, Any]]:
    """Периоды по началу; since - только кончающиеся не раньше since."""
    if since is None:
        return fetch_all(conn, "SELECT * FROM day_off ORDER BY start_date, id", ())
    return fetch_all(
        conn, "SELECT * FROM day_off WHERE end_date >= ? ORDER BY start_date, id", (since,)
    )


def drop_day_off(conn: sqlite3.Connection, day_off_id: int) -> bool:
    """Удалить период; нет такого - False."""
    return conn.execute("DELETE FROM day_off WHERE id = ?", (day_off_id,)).rowcount > 0


def is_day_off(conn: sqlite3.Connection, day: str) -> bool:
    return bool(overlapping(conn, day, day))
