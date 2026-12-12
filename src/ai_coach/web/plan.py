"""Правка плана из пульта: перенос, длительность и новый пункт (шаг П4). Те же функции agenda,
что у `coach event move` и `coach event write`; календарь коуча - через писатель."""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ai_coach.agenda.calendar_write import CalendarWriter
from ai_coach.agenda.draft import AgendaError
from ai_coach.agenda.service import (
    EventWriter,
    create_draft,
    move_draft,
    move_event,
    note_event,
    survey_event,
    write_event,
)
from ai_coach.store.agenda import get_event
from ai_coach.web.errors import MarkError, NoEvent
from ai_coach.web.marks import COOKING
from ai_coach.workload import CalendarError, WorkloadConfigError, load_config

PULT_KINDS = ("task", "focus", "rest", "meal", "checkin")
MAX_ID = 2**63 - 1  # предел INTEGER sqlite
CREATE_FIELDS = ("kind", "title", "start_at", "end_at", "category", "survey", "note")


def default_writer() -> EventWriter:
    """Писатель календаря коуча из конфига; имя не задано - WorkloadConfigError."""
    name = load_config().coach_calendar
    if name is None:
        raise WorkloadConfigError(
            "Календарь коуча не задан: добавь [coach] calendar в workload.toml."
        )
    return CalendarWriter(name)


def _row(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    event_id = payload.get("id")
    if isinstance(event_id, bool) or not isinstance(event_id, int) or abs(event_id) > MAX_ID:
        raise MarkError("id: нужен номер события.")
    row = get_event(conn, event_id)
    if row is None:
        raise NoEvent(f"События {event_id} нет.")
    return row


def _note(
    conn: sqlite3.Connection,
    payload: dict[str, Any],
    writer_factory: Callable[[], EventWriter],
) -> dict[str, Any]:
    """Правка заметки пункта тренера - agenda.service.note_event."""
    row = _row(conn, payload)
    note = payload.get("note")
    if not isinstance(note, str):
        raise MarkError("note: нужна строка.")
    return {"id": row["id"], "note": note_event(conn, row["id"], note, writer_factory)}


def _survey_change(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    """Смена формы пункта тренера - agenda.service.survey_event (П16в)."""
    row = _row(conn, payload)
    if row["kind"] not in PULT_KINDS:
        raise MarkError("survey: форму меняют у задачи, фокуса, отдыха, еды или чек-ина.")
    survey = payload.get("survey")
    if survey is not None and not isinstance(survey, str):
        raise MarkError("survey: нужна строка или null.")
    if row["kind"] == "meal" and row["title"] == COOKING and (survey or "").strip():
        raise MarkError("survey: у «Готовки» формы нет — окна отметки у неё нет.")
    return {"id": row["id"], "survey": survey_event(conn, row["id"], survey)}


def _move(
    conn: sqlite3.Connection,
    payload: dict[str, Any],
    now: datetime,
    writer_factory: Callable[[], EventWriter],
    resize: bool,
) -> dict[str, Any]:
    row = _row(conn, payload)
    end_at = payload.get("end_at") if resize else None
    start_at = row["start_at"] if resize else payload.get("start_at", "")
    if resize and end_at is None:
        raise MarkError("end_at: нужно время конца.")
    if row["status"] == "written":
        return move_event(conn, row["id"], start_at, writer_factory(), now.date(), end_at=end_at)
    return move_draft(conn, row["id"], start_at, now.date(), end_at=end_at)


def _create(
    conn: sqlite3.Connection,
    payload: dict[str, Any],
    now: datetime,
    writer_factory: Callable[[], EventWriter],
) -> dict[str, Any]:
    if payload.get("kind") not in PULT_KINDS:
        raise MarkError("kind: задача, фокус, отдых, еда или чек-ин.")
    if not isinstance(payload.get("title", ""), str):
        raise MarkError("title: нужна строка.")
    if payload["kind"] == "checkin" and payload.get("survey") is None:
        raise MarkError("survey: у чек-ина нужен опросник.")
    values = {k: payload.get(k) for k in CREATE_FIELDS}
    event_id = create_draft(conn, values, now.date())
    conn.commit()
    try:
        write_event(conn, event_id, writer_factory())
    except (CalendarError, WorkloadConfigError) as error:
        return {"id": event_id, "status": "draft", "error": f"записан черновиком: {error}"}
    return {"id": event_id, "status": "written"}


def apply_event(
    conn: sqlite3.Connection,
    payload: dict[str, Any],
    now: datetime,
    writer_factory: Callable[[], EventWriter] = default_writer,
) -> dict[str, Any]:
    """POST /api/event: action move | resize | create | note | survey. Ошибки agenda и
    календаря - MarkError текстом, нет события - NoEvent. Сбой календаря при create оставляет
    черновик (в ответе)."""
    action = payload.get("action")
    try:
        if action == "create":
            return _create(conn, payload, now, writer_factory)
        if action == "note":
            return _note(conn, payload, writer_factory)
        if action == "survey":
            return _survey_change(conn, payload)
        if action in ("move", "resize"):
            return _move(conn, payload, now, writer_factory, action == "resize")
    except (AgendaError, CalendarError, WorkloadConfigError) as error:
        raise MarkError(str(error)) from error
    raise MarkError("action: move, resize, create, note или survey.")
