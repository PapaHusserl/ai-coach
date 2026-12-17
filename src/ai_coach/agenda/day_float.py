"""Плавающий план дня (Н55): старт дня - первый за день синк Garmin; блоки тренера до ужина
съезжают очередью от старта, обтекая жёсткое время. Черновики - в базе, записанные - в
календаре и базе одним писателем.

Подвижные - события тренера сегодняшнего дня (draft, written) без checkin, тренировки, «Душ»
за ней и повторяющихся, начатые до «Готовки» ужина (нет ужина - до конца суток). Жёсткие -
календари (кроме своих записанных), прочие события тренера. «Готовка» с едой и «Перед
фокусом» с фокусом едут одним отрезком. Не влезшее - на месте, списком (Р4, Р9 plan-n55.md).
"""

import sqlite3
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Any

from ai_coach.agenda.day_layout import PREP_TITLE, SHOWER_TITLE
from ai_coach.agenda.draft import AgendaError
from ai_coach.agenda.float_queue import at, float_queue
from ai_coach.agenda.service import EventWriter, agenda_rows, move_draft, move_event
from ai_coach.agenda.slots import ceil_step
from ai_coach.store.agenda import ACTIVE, list_events, own_uids, running_into
from ai_coach.store.day_start import get_day_start, set_day_start
from ai_coach.store.workload import list_calendar_events
from ai_coach.workload.calendar_eventkit import CalendarError
from ai_coach.workload.config import WorkloadConfigError
from ai_coach.workload.service import (
    Span,
    _clip,  # pyright: ignore[reportPrivateUsage]
    _counted,  # pyright: ignore[reportPrivateUsage]
)

COOK_TITLE = "Готовка"
DINNER_TITLE = "Ужин"
GLUE_TITLES = (COOK_TITLE, PREP_TITLE)  # едут одним отрезком со следующим вплотную блоком
PLAN_KINDS = ("focus", "meal")
DAY_FROM = time(5, 0)  # синк раньше первого блока до этого часа - ночной, старт не пишет


def _until(rows: list[dict[str, Any]], day: date) -> datetime:
    """Начало «Готовки» ужина (вплотную перед ним), иначе начало ужина; нет ужина - полночь."""
    for index, row in enumerate(rows):
        if row["kind"] == "meal" and row["title"] == DINNER_TITLE:
            cook = rows[index - 1] if index else None
            if (
                cook is not None
                and cook["title"] == COOK_TITLE
                and cook["end_at"] == row["start_at"]
            ):
                return at(cook["start_at"])
            return at(row["start_at"])
    return datetime.combine(day + timedelta(days=1), time.min)


def _fixed_ids(rows: list[dict[str, Any]]) -> set[int]:
    """Тренировки и «Душ» вплотную за ними."""
    ends = {row["end_at"] for row in rows if row["kind"] == "training"}
    return {
        row["id"]
        for row in rows
        if row["kind"] == "training" or (row["title"] == SHOWER_TITLE and row["start_at"] in ends)
    }


def _plain(row: dict[str, Any]) -> bool:
    """Разовое событие с временем: не повторяющееся и не на весь день."""
    return row["repeat"] is None and not row["all_day"]


def _movable(rows: list[dict[str, Any]], until: datetime) -> list[dict[str, Any]]:
    fixed = _fixed_ids(rows)
    floating = [row for row in rows if row["id"] not in fixed and row["kind"] != "checkin"]
    chosen = [row for row in floating if _plain(row) and at(row["start_at"]) < until]
    for block in chosen:
        block["glue"] = None
    for block, after in zip(chosen, chosen[1:], strict=False):
        if block["title"] in GLUE_TITLES and after["start_at"] == block["end_at"]:
            block["glue"] = after["id"]
    return chosen


def _hard(conn: sqlite3.Connection, day: date, movable_ids: set[int]) -> list[Span]:
    midnight = datetime.combine(day, time.min)
    next_midnight = midnight + timedelta(days=1)
    own = own_uids(conn)
    iso = day.isoformat()
    found = [
        e
        for e in list_calendar_events(conn, iso, iso)
        if _counted(e) and not e["all_day"] and e["uid"] not in own
    ]
    found += [
        e
        for e in running_into(conn, iso) + agenda_rows(conn, iso, iso)
        if e["kind"] != "checkin" and not e["all_day"] and e["id"] not in movable_ids
    ]
    return [span for e in found if (span := _clip(e, midnight, next_midnight))]


def _apply(
    conn: sqlite3.Connection,
    rows: dict[int, dict[str, Any]],
    moved: list[dict[str, Any]],
    today: date,
    writer_factory: Callable[[], EventWriter],
) -> list[str]:
    """Двигает с последнего блока к первому (один писатель на вызов): все сдвиги вперёд, так
    несдвинутый блок не перекрыт соседом. Первый сбой останавливает сдвиг - блоки до него стоят
    на месте. Ошибки - строками."""
    errors: list[str] = []
    writer: EventWriter | None = None
    order = list(reversed(moved))
    for index, move in enumerate(order):
        row = rows[move["id"]]
        try:
            if row["status"] == "draft":
                move_draft(conn, row["id"], move["start_at"], today, move["end_at"])
                conn.commit()
            else:
                writer = writer or writer_factory()
                move_event(conn, row["id"], move["start_at"], writer, today, move["end_at"])
        except (AgendaError, CalendarError, WorkloadConfigError, sqlite3.Error) as error:
            conn.rollback()
            errors.append(f"{row['title']} {row['start_at'][11:16]}: {error}")
            errors.extend(
                f"{rows[m['id']]['title']} {rows[m['id']]['start_at'][11:16]}: стоит на месте"
                for m in order[index + 1 :]
            )
            break
    return errors


def float_day(
    conn: sqlite3.Connection, now: datetime, writer_factory: Callable[[], EventWriter]
) -> dict[str, Any] | None:
    """Старт дня и сдвиг плана сегодня. None - старт уже был или ночной синк без сдвига. Старт
    пишется с DAY_FROM, когда сдвигать нечего (плана или подвижных блоков нет, синк раньше первого
    блока - план на месте), и в любое время, когда план сдвинулся хоть на блок; синк до DAY_FROM
    без сдвига и сдвиг, где сбой не дал сдвинуть ни блока, старт не пишут - следующий синк повторит.
    Ответ: start (HH:MM), shift_min (0 - сдвига нет), moved, left (title, start_at, end_at),
    errors; planned=False - плана нет."""
    day = now.date()
    iso = day.isoformat()
    start = now.replace(second=0, microsecond=0)
    if get_day_start(conn, iso) is not None:
        return None
    answer: dict[str, Any] = {
        "start": f"{start:%H:%M}",
        "shift_min": 0,
        "moved": 0,
        "left": [],
        "errors": [],
    }
    rows = list_events(conn, iso, iso, ACTIVE)
    planned = any(row["kind"] in PLAN_KINDS for row in rows)
    until = _until(rows, day)
    movable = _movable(rows, until) if planned else []
    begin = ceil_step(start)
    if not movable or begin <= at(movable[0]["start_at"]):
        if start.time() < DAY_FROM:  # ночной синк без сдвига - не старт, молча (Н70 Р1, Р3)
            return None
        set_day_start(conn, iso, start.isoformat(timespec="minutes"))
        conn.commit()
        return answer if planned else answer | {"planned": False}
    answer["shift_min"] = int((begin - at(movable[0]["start_at"])).total_seconds() // 60)
    hard = _hard(conn, day, {row["id"] for row in movable})
    moved, left = float_queue(movable, hard, begin, until)
    by_id = {row["id"]: row for row in rows}
    answer["errors"] = _apply(conn, by_id, moved, day, writer_factory)
    answer["moved"] = len(moved) - len(answer["errors"])  # строка на каждый несдвинутый
    if answer["moved"] > 0 or not answer["errors"]:  # ничего не сдвинулось из-за сбоя - повтор
        set_day_start(conn, iso, start.isoformat(timespec="minutes"))
        conn.commit()
    answer["left"] = [
        {"title": row["title"], "start_at": row["start_at"], "end_at": row["end_at"]}
        for row in left
    ]
    return answer


def float_lines(answer: dict[str, Any] | None) -> list[str]:
    """Строки вывода синка; None (старт уже был) - пусто."""
    if answer is None or answer.get("planned") is False:
        return []
    if answer["shift_min"] <= 0 and not answer["left"]:
        return [f"Старт дня {answer['start']}: план на месте."]
    if answer["moved"] == 0 and answer["errors"]:
        head = f"Старт дня {answer['start']}: план не сдвинут, следующий синк повторит."
    else:
        head = (
            f"Старт дня {answer['start']}: план сдвинут на {answer['shift_min']} мин, "
            f"блоков {answer['moved']}."
        )
    lines = [head]
    if answer["left"]:
        parts = [
            f"{b['title']} {b['start_at'][11:16]}–{b['end_at'][11:16]}" for b in answer["left"]
        ]
        lines.append("Не влезли до ужина: " + ", ".join(parts) + ".")
    lines.extend(f"Не сдвинут: {error}" for error in answer["errors"])
    return lines
