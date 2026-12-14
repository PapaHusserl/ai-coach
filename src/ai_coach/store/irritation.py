"""Раздражение 0-10 до и после практики: irritation_log (у привычки или у пункта календаря)."""

import sqlite3
from typing import Any

from ai_coach.store.db import fetch_all

SCORES = ("before_score", "after_score")


def _owner(habit_id: Any, event_id: Any) -> tuple[str, Any]:
    """Ровно одно из habit_id и event_id; иначе ValueError."""
    if (habit_id is None) == (event_id is None):
        raise ValueError("Нужно ровно одно: habit_id или event_id.")
    return ("habit_id", habit_id) if habit_id is not None else ("event_id", event_id)


def save_irritation(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """Записать замер (без commit); прежний за тот же день и ту же привычку или пункт
    заменяется. values: date, logged_at, before_score, after_score, habit_id или event_id,
    practice_id. Цифра вне 0-10 или не одно из habit_id/event_id - ValueError."""
    column, owner = _owner(values.get("habit_id"), values.get("event_id"))
    for score in SCORES:
        value = values.get(score)
        if type(value) is not int or not 0 <= value <= 10:
            raise ValueError(f"{score}: целое 0-10.")
    drop_irritation(conn, date=values["date"], **{column: owner})
    row = {
        "date": values["date"],
        "logged_at": values["logged_at"],
        "before_score": values["before_score"],
        "after_score": values["after_score"],
        column: owner,
        "practice_id": values.get("practice_id"),
    }
    names = ", ".join(row)
    marks = ", ".join(f":{k}" for k in row)
    cur = conn.execute(f"INSERT INTO irritation_log ({names}) VALUES ({marks})", row)
    return int(cur.lastrowid or 0)


def drop_irritation(
    conn: sqlite3.Connection, *, date: str, habit_id: int | None = None, event_id: int | None = None
) -> bool:
    """Снять замер дня у привычки или пункта; False - замера нет."""
    column, owner = _owner(habit_id, event_id)
    sql = f"DELETE FROM irritation_log WHERE date = ? AND {column} = ?"
    return conn.execute(sql, (date, owner)).rowcount > 0


def list_irritation(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Замеры с датой start..end включительно, по дате: id, date, logged_at, before_score,
    after_score, habit_id, event_id, practice_id."""
    sql = "SELECT * FROM irritation_log WHERE date BETWEEN ? AND ? ORDER BY date, id"
    return fetch_all(conn, sql, (start, end))
