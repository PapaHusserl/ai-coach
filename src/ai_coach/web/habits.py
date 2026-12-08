"""Блок «Привычки» на вкладке «План»: отметка дня и черновики тренера (шаг Н56)."""

import sqlite3
from datetime import date, datetime
from typing import Any

from ai_coach.decisions import settle
from ai_coach.store.db import fetch_all
from ai_coach.store.habits import get_habit, habits_on, mark_habit, settle_draft, unmark_habit
from ai_coach.web.errors import MarkError

DAY_ACTIONS = ("mark", "unmark")
DRAFT_ACTIONS = {"accept": "yes", "reject": "no"}


def habits_view(conn: sqlite3.Connection, day: str) -> dict[str, Any]:
    """active - живые привычки с отметкой дня (как habits_on); drafts - черновики тренера
    (id, name, unit) на любом дне."""
    sql = (
        "SELECT id, name, unit FROM habit WHERE deleted_at IS NULL AND status = 'draft' "
        "ORDER BY name, id"
    )
    return {"active": habits_on(conn, day), "drafts": fetch_all(conn, sql, ())}


def _day(payload: dict[str, Any], now: datetime) -> str:
    try:
        value = date.fromisoformat(payload["date"])
    except (KeyError, TypeError, ValueError):
        raise MarkError("Дата должна быть YYYY-MM-DD.") from None
    if value > now.date():
        raise MarkError("Привычка отмечается за сегодня и прошлые дни.")
    return value.isoformat()


def _amount(payload: dict[str, Any], habit: dict[str, Any], done: int) -> float | None:
    amount = payload.get("amount")
    if amount is None:
        return None
    if type(amount) not in (int, float):
        raise MarkError("amount: число.")
    if not done or not habit["unit"]:
        raise MarkError("Число - только к «да» у привычки с единицей.")
    return float(amount)


def save_habit(conn: sqlite3.Connection, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    """POST /api/habit {habit_id, action, date?, done?, amount?}: mark / unmark - за день живой
    привычки (не позже сегодня); accept / reject - черновик тренера и его пункт очереди."""
    habit_id, action = payload.get("habit_id"), payload.get("action")
    if type(habit_id) is not int:
        raise MarkError("Такой привычки нет.")
    if action in DRAFT_ACTIONS:
        try:
            settle_draft(conn, habit_id, action == "accept", now.isoformat(" ", "seconds"))
        except ValueError as error:
            raise MarkError(str(error)) from None
        settle(conn, "habit", habit_id, DRAFT_ACTIONS[action])
        return {"action": action}
    if action not in DAY_ACTIONS:
        raise MarkError("action: mark, unmark, accept или reject.")
    day = _day(payload, now)
    habit = get_habit(conn, habit_id)
    if habit is None:
        raise MarkError("Такой привычки нет.")
    if action == "unmark":
        unmark_habit(conn, habit_id, day)
        return {"action": action}
    done = payload.get("done")
    if type(done) is not int or done not in (0, 1):
        raise MarkError("done: 1 или 0.")
    amount = _amount(payload, habit, done)
    mark_habit(conn, habit_id, day, done, amount, now.isoformat(" ", "seconds"))
    return {"action": action}
