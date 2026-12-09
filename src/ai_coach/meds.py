"""Курсы витаминов и безрецептурных средств для MCP: без служебных полей и компактно.
Ничего не пишет в базу."""

import sqlite3
from datetime import date, timedelta
from typing import Any

from ai_coach.sport_nutrition import has_training, without_service
from ai_coach.store.intake import list_intake
from ai_coach.store.meds import list_meds, meds_on

SHORT_FIELDS = (
    "id",
    "name",
    "kind",
    "dose",
    "unit",
    "schedule",
    "slot",
    "time_note",
    "end_date",
    "pvt_after_min",
    "taken",
)


def meds_for_day(conn: sqlite3.Connection, day: str) -> list[dict[str, Any]]:
    """Курсы дня: daily всегда, training_day/before/after - только в день тренировки; taken - есть
    хоть один живой приём курса за день."""
    training = has_training(conn, day)
    taken = {row["item_id"] for row in list_intake(conn, day, day, "med")}
    return [
        m | {"taken": m["id"] in taken}
        for m in meds_on(conn, day)
        if training or m["schedule"] == "daily"
    ]


def meds_adherence(
    conn: sqlite3.Connection, date_from: str, date_to: str, today: str
) -> list[dict[str, Any]]:
    """Курсы, положенные хоть в один день периода (до today, не включая: день не кончился), без
    служебных полей: planned_days - дней по графику (daily - каждый, прочие - день тренировки,
    в границах курса), taken_days - из них с приёмом, missed_days и missed_dates - без приёма."""
    first, last = date.fromisoformat(date_from), min(date.fromisoformat(date_to), _yesterday(today))
    taken = {(r["item_id"], r["date"]) for r in list_intake(conn, date_from, date_to, "med")}
    planned: dict[int, list[str]] = {}
    courses: dict[int, dict[str, Any]] = {}
    day = first
    while day <= last:
        iso = day.isoformat()
        for course in meds_for_day(conn, iso):
            courses[course["id"]] = course
            planned.setdefault(course["id"], []).append(iso)
        day += timedelta(days=1)
    result: list[dict[str, Any]] = []
    for med_id, days in planned.items():
        missed = [d for d in days if (med_id, d) not in taken]
        row = without_service({k: v for k, v in courses[med_id].items() if k != "taken"})
        row |= {"planned_days": len(days), "taken_days": len(days) - len(missed)}
        result.append(row | {"missed_days": len(missed), "missed_dates": missed})
    return sorted(result, key=lambda r: (r["name"], r["id"]))


def _yesterday(today: str) -> date:
    return date.fromisoformat(today) - timedelta(days=1)


def public_meds(conn: sqlite3.Connection, day: str | None) -> list[dict[str, Any]]:
    """Курсы дня (YYYY-MM-DD; тренировочные - при тренировке) или все живые (day None),
    без служебных полей."""
    rows = list_meds(conn) if day is None else meds_for_day(conn, day)
    return [without_service(row) for row in rows]


def short_meds(conn: sqlite3.Connection, day: str) -> list[dict[str, Any]]:
    """Курсы на день для сводки: без заметки и дат начала."""
    return [{k: row[k] for k in SHORT_FIELDS} for row in meds_for_day(conn, day)]
