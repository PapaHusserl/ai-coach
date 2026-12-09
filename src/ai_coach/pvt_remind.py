"""Напоминания о тесте реакции (П21е): после подъёма и после приёма курса с меткой
«замер реакции через N мин»; связь теста с приёмом. Время - YYYY-MM-DD HH:MM:SS.
Список отдаёт пульт (GET /api/reminders), push шлёт Джарвис."""

import sqlite3
from datetime import datetime, timedelta
from typing import Any

from ai_coach.store.db import fetch_all
from ai_coach.store.journal import EVENING_CUTOFF, wellbeing_day
from ai_coach.store.wake import get_wake

WAKE_FIRST_MIN = 30
WAKE_SECOND_MIN = 60
WAKE_END_MIN = 120
MED_WINDOW_MIN = 60
LINK_BEFORE_MIN = 60
LINK_AFTER_MIN = 10
PVT_MAX_MIN = 720  # верх метки курса: CHECK миграции 0052 (cli.meds - круговой импорт)
PATH = "/?pvt=1"
WAKE_WINDOWS = ((WAKE_FIRST_MIN, WAKE_SECOND_MIN), (WAKE_SECOND_MIN, WAKE_END_MIN))
WAKE_TEXTS = ("Пора пройти тест реакции.", "Тест реакции ещё не пройден.")
MED_TEXT = "Пора пройти тест реакции после приёма."
AFTER_TAIL = ", после приёма"

MARKED_INTAKES = (
    "SELECT l.id, l.date, l.taken_at, c.pvt_after_min FROM intake_log l "
    "JOIN med_course c ON c.id = l.item_id "
    "WHERE l.kind = 'med' AND l.deleted_at IS NULL AND c.deleted_at IS NULL "
    "AND c.pvt_after_min IS NOT NULL AND l.taken_at >= ? "
    "AND NOT EXISTS (SELECT 1 FROM pvt_log p WHERE p.intake_id = l.id) "
    "ORDER BY l.id"
)


def _at(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _same_day(row: dict[str, Any]) -> bool:
    """Приём отмечен в свой день: календарный день taken_at (пульт) или он же с отсечкой
    04:00 (терминал); другой день - отметка задним числом, не замер."""
    taken = _at(row["taken_at"])
    return row["date"] in (taken.date().isoformat(), wellbeing_day(taken))


def _marked(conn: sqlite3.Connection, earliest_due: datetime) -> list[dict[str, Any]]:
    """Приёмы курсов с меткой в свой день без связанного теста, у которых «приём + N» может
    быть не раньше earliest_due (N не больше PVT_MAX_MIN)."""
    since = earliest_due - timedelta(minutes=PVT_MAX_MIN)
    rows = fetch_all(conn, MARKED_INTAKES, (since.isoformat(sep=" ", timespec="seconds"),))
    return [r for r in rows if _same_day(r)]


def _due(row: dict[str, Any]) -> datetime:
    return _at(row["taken_at"]) + timedelta(minutes=row["pvt_after_min"])


def _wake_rows(conn: sqlite3.Connection, now: datetime) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for day in ((now - timedelta(days=1)).date(), now.date()):
        woke_text = get_wake(conn, day.isoformat())
        if woke_text is None:
            continue
        woke = _at(woke_text)
        # ночной подъём (утренний coach wake его заменит) и вне окон - без запроса тестов
        late = now >= woke + timedelta(minutes=WAKE_END_MIN)
        if woke.time() < EVENING_CUTOFF or late or _tested_since(conn, woke_text):
            continue
        for n, (start, end) in enumerate(WAKE_WINDOWS, 1):
            if woke + timedelta(minutes=start) <= now < woke + timedelta(minutes=end):
                rows.append({"key": f"wake-{day}-{n}", "text": WAKE_TEXTS[n - 1], "path": PATH})
    return rows


def _tested_since(conn: sqlite3.Connection, woke: str) -> bool:
    sql = "SELECT 1 FROM pvt_log WHERE started_at >= ? LIMIT 1"
    return conn.execute(sql, (woke,)).fetchone() is not None


def pending(conn: sqlite3.Connection, now: datetime) -> list[dict[str, str]]:
    """Напоминания на момент now: строки {key, text, path}; сначала подъём, затем приёмы по id.
    Просроченное окно не досылается."""
    rows = _wake_rows(conn, now)
    window = timedelta(minutes=MED_WINDOW_MIN)
    for row in _marked(conn, now - window):
        due = _due(row)
        if due <= now < due + window:
            rows.append({"key": f"med-{row['id']}", "text": MED_TEXT, "path": PATH})
    return rows


def link_intake(conn: sqlite3.Connection, started_at: str) -> int | None:
    """Приём курса с меткой, к которому относится тест с началом started_at: «приём + N» от
    LINK_BEFORE_MIN до теста до LINK_AFTER_MIN после, связи ещё нет; несколько - поздний."""
    started = _at(started_at)
    low = started - timedelta(minutes=LINK_BEFORE_MIN)
    high = started + timedelta(minutes=LINK_AFTER_MIN)
    fits = [r for r in _marked(conn, low) if low <= _due(r) <= high]
    if not fits:
        return None
    return int(max(fits, key=lambda r: (r["taken_at"], r["id"]))["id"])


def intake_tails(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> dict[int, str]:
    """Хвост строки `coach log pvt` по id теста: «, после приёма» при живом приёме, иначе пусто."""
    return {r["id"]: AFTER_TAIL if after_intake(conn, r["intake_id"]) else "" for r in rows}


def after_intake(conn: sqlite3.Connection, intake_id: int | None) -> bool:
    """Тест связан с живым приёмом (снятый приём связь не показывает)."""
    if intake_id is None:
        return False
    sql = "SELECT 1 FROM intake_log WHERE id = ? AND deleted_at IS NULL"
    return conn.execute(sql, (intake_id,)).fetchone() is not None


def reminders_view(conn: sqlite3.Connection, day: Any, now: datetime) -> dict[str, Any]:
    """GET /api/reminders: напоминания на сейчас (day не нужен)."""
    return {"reminders": pending(conn, now)}
