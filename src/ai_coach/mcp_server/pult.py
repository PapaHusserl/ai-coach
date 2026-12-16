"""Инструмент MCP: день пульта одним ответом (отдельно от tools.py из-за размера).

Только чтение: пункты с красными (due) считает тот же код, что рисует пульт."""

import sqlite3
from typing import Any

from ai_coach.mcp_server import forms, tools
from ai_coach.meds import short_meds
from ai_coach.store.habits import habits_on
from ai_coach.store.journal import EVENING_CUTOFF
from ai_coach.store.wake import get_wake

ITEM_FIELDS = ("id", "kind", "title", "start_at", "end_at", "survey", "due")
HABIT_FIELDS = ("name", "unit", "practice_id", "practice", "done", "amount")


def _done(item: dict[str, Any]) -> int | None:
    """1 - сделал, 0 - пропустил, None - не отмечено."""
    mark = item["marks"]["done"]
    return None if mark is None else mark["done"]


def _morning_wake(conn: sqlite3.Connection, date: str) -> str | None:
    """Подъём дня из `coach wake`; ночной (до EVENING_CUTOFF) - None: напоминаний о PVT по нему
    нет (pvt_remind)."""
    woke = get_wake(conn, date)
    if woke is None or woke[11:16] < EVENING_CUTOFF.strftime("%H:%M"):
        return None
    return woke


def pult_day(conn: sqlite3.Connection, date: str) -> dict[str, Any]:
    """День пульта (date - YYYY-MM-DD): items - пункты тренера (id, kind, title, start_at,
    end_at, survey, due - красный: конец прошёл, а отметки или ответа нет, done - 1 сделал, 0
    пропустил, null не отмечено); журналы дня как у своих инструментов: forms, focus, slips, pvt,
    food, wellbeing, supplements, meds_taken; habits (done null - не отмечена) и meds (taken);
    wake - подъём дня из `coach wake` (YYYY-MM-DD HH:MM:SS) или None (нет или ночной, до 04:00).
    Только чтение."""
    # web.training импортирует mcp_server (его __init__ тянет server и pult): наверху - цикл
    from ai_coach.web.day import day_view

    day = tools.parse_day(date)
    view = day_view(conn, day, tools.now())
    items = [{k: i[k] for k in ITEM_FIELDS} | {"done": _done(i)} for i in view["items"]]
    habits = [{k: row[k] for k in HABIT_FIELDS} for row in habits_on(conn, date)]
    return {
        "date": date,
        "now": view["now"],
        "items": tools.cap(items),
        "forms": forms.form_log(conn, date, date),
        "focus": tools.focus_log(conn, date, date),
        "slips": tools.slip_log(conn, date, date),
        "pvt": tools.pvt_log(conn, date, date),
        "food": tools.food(conn, date, date),
        "wellbeing": tools.wellbeing(conn, date, date),
        "supplements": tools.supplement_log(conn, date, date),
        "meds_taken": tools.supplement_log(conn, date, date, "med"),
        "habits": tools.cap(habits),
        "meds": tools.cap(short_meds(conn, date)),
        "wake": _morning_wake(conn, date),
    }
