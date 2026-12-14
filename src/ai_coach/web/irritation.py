"""Замер раздражения до и после практики из пульта: пункт «практика» и привычка (шаг Н57г)."""

import sqlite3
from typing import Any

from ai_coach.store.agenda import mark_done
from ai_coach.store.irritation import drop_irritation, list_irritation, save_irritation
from ai_coach.web.errors import MarkError


def score_pair(payload: dict[str, Any]) -> tuple[int, int] | None:
    """Замер раздражения before/after 0-10: оба или ни одного; иначе MarkError."""
    before, after = payload.get("before"), payload.get("after")
    if before is None and after is None:
        return None
    if before is None or after is None:
        raise MarkError("before и after - только вместе.")
    for name, value in (("before", before), ("after", after)):
        if type(value) is not int or not 0 <= value <= 10:
            raise MarkError(f"{name}: целое от 0 до 10.")
    return before, after


def save_item_pair(conn: sqlite3.Connection, payload: dict[str, Any], base: dict[str, Any]) -> int:
    """Отметка irritation пункта (base: event_id, date, logged_at, practice_id пункта): пара
    обязательна; повтор за день заменяет замер; пункт сам становится «Сделал» (Р9)."""
    pair = score_pair(payload)
    if pair is None:
        raise MarkError("before и after - только вместе.")
    mark_done(conn, base["event_id"], base["date"], 1, base["logged_at"])
    return save_irritation(conn, {**base, "before_score": pair[0], "after_score": pair[1]})


def drop_item_pair(conn: sqlite3.Connection, row: dict[str, Any], day: str, done: Any) -> None:
    """«Пропустил» или снятая отметка у пункта «практика» снимают его замер (как у привычки)."""
    if done != 1 and row["kind"] == "practice":
        drop_irritation(conn, date=day, event_id=row["id"])


def item_pairs(conn: sqlite3.Connection, day: str) -> dict[int, dict[str, Any]]:
    """Замеры пунктов за день: event_id -> before, after, logged_at."""
    return {
        r["event_id"]: {
            "before": r["before_score"],
            "after": r["after_score"],
            "logged_at": r["logged_at"],
        }
        for r in list_irritation(conn, day, day)
        if r["event_id"] is not None
    }
