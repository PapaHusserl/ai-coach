"""Шаг Н55: agenda/day_float.py — float_queue (чистая), float_day (база и фейковый писатель),
float_lines. Времена, названия и числа выдуманные."""

import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from workload_fakes import FakeCalendarWriter, coach_event, stored_event

from ai_coach.agenda.day_plan import create_day_plan
from ai_coach.store.agenda import add_event, get_event, list_events
from ai_coach.store.day_start import get_day_start
from ai_coach.store.workload import replace_calendar_window
from ai_coach.workload.calendar_eventkit import CalendarError

DAY = date(2026, 6, 15)
ISO = DAY.isoformat()


def at(clock: str) -> datetime:
    return datetime.fromisoformat(f"{ISO}T{clock}")


def block(
    block_id: int, title: str, first: str, last: str, glue: int | None = None
) -> dict[str, Any]:
    return {
        "id": block_id,
        "title": title,
        "start_at": f"{ISO}T{first}:00",
        "end_at": f"{ISO}T{last}:00",
        "glue": glue,
    }


def times(rows: list[dict[str, Any]]) -> dict[int, tuple[datetime, datetime]]:
    return {
        r["id"]: (datetime.fromisoformat(r["start_at"]), datetime.fromisoformat(r["end_at"]))
        for r in rows
    }


# --- float_queue ---


def test_queue_shifts_all_blocks_by_delta_keeping_gaps() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [
        block(1, "Готовка", "10:30", "11:00", glue=2),
        block(2, "Завтрак", "11:00", "12:00"),
        block(3, "Инбокс", "12:15", "12:35"),
        block(4, "Перекус", "15:30", "15:45"),
    ]
    moved, left = float_queue(movable, [], at("11:50"), at("18:30"))
    assert left == []
    assert times(moved) == {
        1: (at("11:50"), at("12:20")),
        2: (at("12:20"), at("13:20")),
        3: (at("13:35"), at("13:55")),
        4: (at("16:50"), at("17:05")),
    }


def test_queue_start_before_first_block_moves_nothing() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [block(1, "Инбокс", "10:00", "10:20"), block(2, "Инбокс", "11:00", "11:20")]
    assert float_queue(movable, [], at("09:30"), at("18:30")) == ([], [])


def test_queue_start_equal_to_first_block_moves_nothing() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [block(1, "Инбокс", "10:00", "10:20")]
    assert float_queue(movable, [], at("10:00"), at("18:30")) == ([], [])


def test_queue_glued_pair_jumps_over_meeting_as_one_piece() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [
        block(1, "Инбокс", "10:00", "10:20"),
        block(2, "Перед фокусом", "11:00", "11:15", glue=3),
        block(3, "Фокус", "11:15", "12:15"),
        block(4, "Перекус", "12:30", "12:45"),
    ]
    meeting = (at("13:00"), at("14:00"))
    moved, left = float_queue(movable, [meeting], at("11:45"), at("18:30"))
    assert left == []
    assert times(moved) == {
        1: (at("11:45"), at("12:05")),
        2: (at("14:00"), at("14:15")),
        3: (at("14:15"), at("15:15")),
        4: (at("15:30"), at("15:45")),
    }


def test_queue_goes_around_training_with_shower() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [block(1, "Инбокс", "10:00", "10:20"), block(2, "Инбокс", "10:40", "11:00")]
    training_and_shower = (at("12:00"), at("13:45"))
    moved, left = float_queue(movable, [training_and_shower], at("11:10"), at("18:30"))
    assert left == []
    assert times(moved) == {
        1: (at("11:10"), at("11:30")),
        2: (at("13:45"), at("14:05")),
    }


def test_queue_block_past_until_stays_and_goes_to_left() -> None:
    from ai_coach.agenda.day_float import float_queue

    early = block(1, "Инбокс", "10:00", "10:20")
    late = block(2, "Фокус", "17:00", "18:00")
    moved, left = float_queue([early, late], [], at("12:00"), at("19:00"))
    assert times(moved) == {1: (at("12:00"), at("12:20"))}
    assert left == [late]


def test_queue_block_ending_exactly_at_until_fits() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [block(1, "Инбокс", "10:00", "10:20"), block(2, "Фокус", "17:00", "18:00")]
    moved, left = float_queue(movable, [], at("11:00"), at("19:00"))
    assert left == []
    assert times(moved)[2] == (at("18:00"), at("19:00"))


# --- float_day ---


def put(
    conn: sqlite3.Connection,
    kind: str,
    title: str,
    first: str,
    last: str,
    status: str = "draft",
    uid: str | None = None,
) -> int:
    values = coach_event(
        kind=kind,
        title=title,
        date=ISO,
        start_at=f"{ISO}T{first}:00",
        end_at=f"{ISO}T{last}:00",
        status=status,
        category={"task": "work", "rest": "personal"}.get(kind),
        calendar_uid=uid,
    )
    return add_event(conn, values)


def put_dinner(conn: sqlite3.Connection) -> None:
    put(conn, "meal", "Готовка", "19:00", "19:30")
    put(conn, "meal", "Ужин", "19:30", "20:30")


def span_of(conn: sqlite3.Connection, event_id: int) -> tuple[datetime, datetime]:
    row = get_event(conn, event_id)
    assert row is not None
    return datetime.fromisoformat(row["start_at"]), datetime.fromisoformat(row["end_at"])


def writer_of(writer: FakeCalendarWriter) -> Any:
    return lambda: writer


def float_now(conn: sqlite3.Connection, clock: str, writer: Any = None) -> dict[str, Any] | None:
    from ai_coach.agenda.day_float import float_day

    return float_day(conn, at(clock), writer_of(writer or FakeCalendarWriter()))


def text_of(answer: dict[str, Any] | None) -> str:
    from ai_coach.agenda.day_float import float_lines

    assert answer is not None
    return "\n".join(float_lines(answer))


def test_day_floats_everything_before_dinner_and_leaves_dinner(conn: sqlite3.Connection) -> None:
    create_day_plan(conn, DAY, now=at("08:00"))
    before = {e["id"]: span_of(conn, e["id"]) for e in list_events(conn, ISO, ISO)}
    answer = float_now(conn, "11:20")  # первый блок плана - утренняя рутина в 10:15
    assert answer is not None
    assert answer["shift_min"] == 65
    delta = timedelta(minutes=65)
    for event_id in range(1, 12):
        first, last = before[event_id]
        assert span_of(conn, event_id) == (first + delta, last + delta)
    for event_id in (12, 13, 14):  # готовка и ужин, вечерняя рутина
        assert span_of(conn, event_id) == before[event_id]


def test_float_line_names_start_shift_and_block_count(conn: sqlite3.Connection) -> None:
    create_day_plan(conn, DAY, now=at("08:00"))
    answer = float_now(conn, "11:20")
    assert "Старт дня 11:20: план сдвинут на 65 мин, блоков 11" in text_of(answer)


def test_day_float_records_start_of_day(conn: sqlite3.Connection) -> None:
    create_day_plan(conn, DAY, now=at("08:00"))
    float_now(conn, "11:20")
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("11:20")


def test_second_sync_of_the_day_moves_nothing_and_keeps_start(conn: sqlite3.Connection) -> None:
    create_day_plan(conn, DAY, now=at("08:00"))
    float_now(conn, "11:20")
    after_first = {e["id"]: span_of(conn, e["id"]) for e in list_events(conn, ISO, ISO)}
    assert float_now(conn, "12:00") is None
    assert {e["id"]: span_of(conn, e["id"]) for e in list_events(conn, ISO, ISO)} == after_first
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("11:20")


def test_start_before_first_block_in_daytime_records_start_and_keeps_plan(
    conn: sqlite3.Connection,
) -> None:
    create_day_plan(conn, DAY, now=at("08:00"))
    before = {e["id"]: span_of(conn, e["id"]) for e in list_events(conn, ISO, ISO)}
    answer = float_now(conn, "07:00")  # первый блок плана - в 10:15
    assert answer is not None
    assert answer["shift_min"] == 0
    assert {e["id"]: span_of(conn, e["id"]) for e in list_events(conn, ISO, ISO)} == before
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("07:00")
    assert text_of(answer) == "Старт дня 07:00: план на месте."


def test_later_daytime_sync_after_early_start_moves_nothing_and_prints_nothing(
    conn: sqlite3.Connection,
) -> None:
    create_day_plan(conn, DAY, now=at("08:00"))
    float_now(conn, "07:00")
    after_first = {e["id"]: span_of(conn, e["id"]) for e in list_events(conn, ISO, ISO)}
    assert float_now(conn, "13:00") is None
    assert {e["id"]: span_of(conn, e["id"]) for e in list_events(conn, ISO, ISO)} == after_first
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("07:00")


def test_night_sync_before_first_block_records_nothing_and_prints_nothing(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.agenda.day_float import float_lines

    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    answer = float_now(conn, "03:00")
    assert answer is None
    assert float_lines(answer) == []
    assert get_day_start(conn, ISO) is None
    assert span_of(conn, inbox) == (at("10:00"), at("10:20"))


def test_night_sync_exactly_at_first_block_start_records_nothing_and_moves_nothing(
    conn: sqlite3.Connection,
) -> None:
    inbox = put(conn, "task", "Инбокс", "04:30", "04:50")
    put_dinner(conn)
    assert float_now(conn, "04:30") is None
    assert get_day_start(conn, ISO) is None
    assert span_of(conn, inbox) == (at("04:30"), at("04:50"))


def test_sync_after_night_one_records_start_at_five_or_later(conn: sqlite3.Connection) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    assert float_now(conn, "03:00") is None
    answer = float_now(conn, "07:00")
    assert answer is not None
    assert text_of(answer) == "Старт дня 07:00: план на месте."
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("07:00")


def test_sync_exactly_at_five_records_start(conn: sqlite3.Connection) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    answer = float_now(conn, "05:00")
    assert answer is not None
    assert text_of(answer) == "Старт дня 05:00: план на месте."
    assert get_day_start(conn, ISO) is not None


def test_sync_at_four_fifty_nine_records_nothing(conn: sqlite3.Connection) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    assert float_now(conn, "04:59") is None
    assert get_day_start(conn, ISO) is None


def test_night_sync_without_plan_records_nothing_and_answers_none(
    conn: sqlite3.Connection,
) -> None:
    assert float_now(conn, "03:00") is None
    assert get_day_start(conn, ISO) is None


def test_morning_sync_after_night_one_without_plan_records_start(
    conn: sqlite3.Connection,
) -> None:
    assert float_now(conn, "03:00") is None
    answer = float_now(conn, "07:00")
    assert answer is not None
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("07:00")


def test_night_sync_with_plan_but_no_movable_blocks_records_nothing(
    conn: sqlite3.Connection,
) -> None:
    put(conn, "training", "Силовая", "12:00", "13:15")
    put_dinner(conn)  # план есть (еда), подвижных блоков до готовки нет
    assert float_now(conn, "03:00") is None
    assert get_day_start(conn, ISO) is None


def test_morning_sync_after_night_one_with_no_movable_blocks_records_start(
    conn: sqlite3.Connection,
) -> None:
    put(conn, "training", "Силовая", "12:00", "13:15")
    put_dinner(conn)
    assert float_now(conn, "03:00") is None
    answer = float_now(conn, "07:00")
    assert answer is not None
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("07:00")


def test_morning_sync_after_early_one_still_shifts_plan(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    assert float_now(conn, "00:30") is None  # ночной синк раньше первого блока
    answer = float_now(conn, "11:20")
    assert answer is not None
    assert answer["shift_min"] == 80
    assert span_of(conn, inbox) == (at("11:20"), at("11:40"))
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("11:20")


def test_day_without_plan_records_start_and_prints_no_shift(conn: sqlite3.Connection) -> None:
    answer = float_now(conn, "11:20")
    assert answer is not None
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("11:20")
    assert "сдвинут" not in text_of(answer)


def test_day_with_only_checkin_and_task_has_no_plan(conn: sqlite3.Connection) -> None:
    put(conn, "checkin", "Вечерний чек-ин", "10:00", "10:15")
    put(conn, "task", "Письмо", "10:30", "11:00")
    answer = float_now(conn, "12:00")
    assert span_of(conn, 1) == (at("10:00"), at("10:15"))
    assert span_of(conn, 2) == (at("10:30"), at("11:00"))
    assert "сдвинут" not in text_of(answer)


def test_checkin_stays_while_plan_floats(conn: sqlite3.Connection) -> None:
    checkin = put(conn, "checkin", "Вечерний чек-ин", "10:00", "10:15")
    inbox = put(conn, "task", "Инбокс", "10:20", "10:40")
    put(conn, "meal", "Завтрак", "11:00", "12:00")
    put_dinner(conn)
    float_now(conn, "11:20")  # первый подвижный блок - Инбокс 10:20, сдвиг 60
    assert span_of(conn, checkin) == (at("10:00"), at("10:15"))
    assert span_of(conn, inbox) == (at("11:20"), at("11:40"))


def test_floated_block_jumps_over_calendar_meeting(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    prep = put(conn, "rest", "Перед фокусом", "11:00", "11:15")
    focus = put(conn, "focus", "Фокус", "11:15", "12:15")
    snack = put(conn, "meal", "Перекус", "12:30", "12:45")
    put_dinner(conn)
    meeting = stored_event(
        "work", start_at=f"{ISO}T13:00:00", end_at=f"{ISO}T14:00:00", title="Встреча"
    )
    replace_calendar_window(conn, ISO, ISO, [meeting])
    float_now(conn, "11:45")
    assert span_of(conn, inbox) == (at("11:45"), at("12:05"))
    assert span_of(conn, prep) == (at("14:00"), at("14:15"))
    assert span_of(conn, focus) == (at("14:15"), at("15:15"))
    assert span_of(conn, snack) == (at("15:30"), at("15:45"))


def test_training_and_shower_stay_and_queue_goes_around(conn: sqlite3.Connection) -> None:
    first = put(conn, "task", "Инбокс", "10:00", "10:20")
    second = put(conn, "task", "Инбокс", "10:40", "11:00")
    training = put(conn, "training", "Силовая", "12:00", "13:15")
    shower = put(conn, "rest", "Душ", "13:15", "13:45")
    put(conn, "meal", "Завтрак", "11:30", "11:45")
    put_dinner(conn)
    float_now(conn, "11:10")
    assert span_of(conn, training) == (at("12:00"), at("13:15"))
    assert span_of(conn, shower) == (at("13:15"), at("13:45"))
    assert span_of(conn, first) == (at("11:10"), at("11:30"))
    assert span_of(conn, second) == (at("13:45"), at("14:05"))


def test_block_pushed_past_dinner_cooking_stays_and_is_listed(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    focus = put(conn, "focus", "Фокус", "17:00", "18:00")
    put_dinner(conn)
    answer = float_now(conn, "12:00")  # сдвиг 120 мин: фокус кончался бы в 20:00
    assert answer is not None
    assert span_of(conn, focus) == (at("17:00"), at("18:00"))
    assert span_of(conn, inbox) == (at("12:00"), at("12:20"))
    assert [row["title"] for row in answer["left"]] == ["Фокус"]
    left_line = next(line for line in text_of(answer).splitlines() if "Не влезли" in line)
    assert "Фокус" in left_line
    assert "17:00" in left_line


def test_gap_between_blocks_is_kept_after_shift(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    breakfast = put(conn, "meal", "Завтрак", "10:30", "11:30")
    put_dinner(conn)
    float_now(conn, "10:30")
    assert span_of(conn, inbox) == (at("10:30"), at("10:50"))
    assert span_of(conn, breakfast) == (at("11:00"), at("12:00"))


def test_written_block_is_moved_in_calendar_and_database(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    focus = put(conn, "focus", "Фокус", "11:00", "12:00", status="written", uid="u-focus")
    snack = put(conn, "meal", "Перекус", "13:00", "13:15", status="written", uid="u-snack")
    put_dinner(conn)
    writer = FakeCalendarWriter()
    float_now(conn, "11:00", writer)
    assert [
        (uid, datetime.fromisoformat(a), datetime.fromisoformat(b)) for uid, a, b in writer.moved
    ] == [
        ("u-snack", at("14:00"), at("14:15")),  # с последнего блока к первому
        ("u-focus", at("12:00"), at("13:00")),
    ]
    assert span_of(conn, inbox) == (at("11:00"), at("11:20"))
    assert span_of(conn, focus) == (at("12:00"), at("13:00"))
    assert span_of(conn, snack) == (at("14:00"), at("14:15"))


class FailingOn(FakeCalendarWriter):
    """Писатель, у которого move по одному uid падает CalendarError."""

    def __init__(self, uid: str) -> None:
        super().__init__()
        self.uid = uid

    def move(self, uid: str, start_at: str, end_at: str) -> None:
        if uid == self.uid:
            raise CalendarError("календарь не перенёс событие")
        super().move(uid, start_at, end_at)


def test_calendar_failure_keeps_that_block_and_moves_the_rest(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    focus = put(conn, "focus", "Фокус", "11:00", "12:00", status="written", uid="u-focus")
    snack = put(conn, "meal", "Перекус", "13:00", "13:15", status="written", uid="u-snack")
    put_dinner(conn)
    writer = FailingOn("u-focus")
    answer = float_now(conn, "11:00", writer)
    assert answer is not None
    assert span_of(conn, focus) == (at("11:00"), at("12:00"))
    assert span_of(conn, inbox) == (at("10:00"), at("10:20"))
    assert span_of(conn, snack) == (at("14:00"), at("14:15"))
    assert [uid for uid, _, _ in writer.moved] == ["u-snack"]
    assert len(answer["errors"]) == 2
    assert answer["errors"][0].startswith("Фокус 11:00: ")
    assert "календарь не перенёс событие" in answer["errors"][0]
    assert answer["errors"][1] == "Инбокс 10:00: стоит на месте"
    assert answer["moved"] == 1


def test_cancelled_and_removed_blocks_are_not_floated(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    cancelled = put(conn, "focus", "Фокус", "11:00", "12:00", status="cancelled")
    removed = put(conn, "meal", "Перекус", "13:00", "13:15", status="removed")
    put_dinner(conn)
    answer = float_now(conn, "11:00")
    assert answer is not None
    assert (answer["moved"], answer["errors"]) == (1, [])
    assert span_of(conn, inbox) == (at("11:00"), at("11:20"))
    assert span_of(conn, cancelled) == (at("11:00"), at("12:00"))
    assert span_of(conn, removed) == (at("13:00"), at("13:15"))


def test_other_day_blocks_are_not_floated(conn: sqlite3.Connection) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    tomorrow = DAY + timedelta(days=1)
    other = add_event(
        conn,
        coach_event(
            kind="task",
            title="Инбокс",
            date=tomorrow.isoformat(),
            start_at=f"{tomorrow.isoformat()}T10:00:00",
            end_at=f"{tomorrow.isoformat()}T10:20:00",
            category=None,
        ),
    )
    float_now(conn, "11:00")
    row = get_event(conn, other)
    assert row is not None
    assert row["start_at"] == f"{tomorrow.isoformat()}T10:00:00"


# --- добивка по выжившим мутантам Н55 ---


def test_queue_hard_spans_in_any_order_are_all_avoided() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [block(1, "Инбокс", "10:00", "10:20")]
    later_first = [(at("13:30"), at("14:00")), (at("13:00"), at("13:30"))]
    moved, left = float_queue(movable, later_first, at("13:00"), at("18:30"))
    assert left == []
    assert times(moved) == {1: (at("14:00"), at("14:20"))}


def test_queue_block_ending_where_hard_starts_stays_before_it() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [block(1, "Инбокс", "10:00", "10:20"), block(2, "Инбокс", "10:40", "11:00")]
    moved, left = float_queue(movable, [(at("13:00"), at("13:10"))], at("12:00"), at("18:30"))
    assert left == []
    assert times(moved)[2] == (at("12:40"), at("13:00"))


def test_queue_everything_after_the_first_overflow_goes_to_left() -> None:
    from ai_coach.agenda.day_float import float_queue

    early = block(1, "Инбокс", "10:00", "10:20")
    late = block(2, "Фокус", "17:00", "18:00")
    later = block(3, "Перекус", "18:30", "18:45")
    moved, left = float_queue([early, late, later], [], at("12:00"), at("19:00"))
    assert list(times(moved)) == [1]
    assert left == [late, later]


def test_dinner_without_cooking_sets_the_limit_at_dinner_start(conn: sqlite3.Connection) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    focus = put(conn, "focus", "Фокус", "17:30", "18:30")
    put(conn, "meal", "Ужин", "19:30", "20:30")
    float_now(conn, "10:30")  # сдвиг 30: фокус 18:00-19:00 до ужина
    assert span_of(conn, focus) == (at("18:00"), at("19:00"))


def test_block_next_to_dinner_that_is_not_cooking_does_not_move_the_limit(
    conn: sqlite3.Connection,
) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    focus = put(conn, "focus", "Фокус", "17:30", "18:30")
    inbox = put(conn, "task", "Инбокс", "18:30", "19:30")
    put(conn, "meal", "Ужин", "19:30", "20:30")
    answer = float_now(conn, "10:30")
    assert answer is not None
    # Инбокс не влез и стоит; фокус на 18:00-19:00 лёг бы поверх него - тоже стоит
    assert span_of(conn, focus) == (at("17:30"), at("18:30"))
    assert span_of(conn, inbox) == (at("18:30"), at("19:30"))
    assert [row["title"] for row in answer["left"]] == ["Фокус", "Инбокс"]


def test_left_block_is_not_overlapped_by_floated_one(conn: sqlite3.Connection) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    first = put(conn, "task", "Письмо", "17:00", "18:00")
    second = put(conn, "task", "Отчёт", "18:00", "19:00")
    put(conn, "meal", "Готовка", "19:30", "20:00")
    put(conn, "meal", "Ужин", "20:00", "21:00")
    answer = float_now(conn, "11:20")  # сдвиг 80: Отчёт не влезает до 19:30
    assert answer is not None
    # Письмо лёг бы на 18:20-19:20 поверх стоящего Отчёта - тоже стоит
    assert [row["title"] for row in answer["left"]] == ["Письмо", "Отчёт"]
    assert span_of(conn, first) == (at("17:00"), at("18:00"))
    assert span_of(conn, second) == (at("18:00"), at("19:00"))


def test_database_error_on_move_rolls_back_and_stops_shift(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai_coach.agenda import day_float

    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    focus = put(conn, "focus", "Фокус", "11:00", "12:00")
    snack = put(conn, "meal", "Перекус", "13:00", "13:15")
    put_dinner(conn)
    real = day_float.move_draft

    def broken(connection: sqlite3.Connection, event_id: int, *args: Any) -> Any:
        if event_id == focus:
            raise sqlite3.OperationalError("база занята")
        return real(connection, event_id, *args)

    monkeypatch.setattr(day_float, "move_draft", broken)
    answer = float_now(conn, "11:00")
    assert answer is not None
    assert span_of(conn, snack) == (at("14:00"), at("14:15"))  # сдвинут до сбоя
    assert span_of(conn, focus) == (at("11:00"), at("12:00"))
    assert span_of(conn, inbox) == (at("10:00"), at("10:20"))
    assert answer["errors"][0].startswith("Фокус 11:00: ")
    assert "база занята" in answer["errors"][0]
    assert answer["errors"][1] == "Инбокс 10:00: стоит на месте"
    assert answer["moved"] == 1


def test_first_block_not_fitting_reports_real_shift_and_zero_blocks(
    conn: sqlite3.Connection,
) -> None:
    first = put(conn, "task", "Инбокс", "10:00", "10:20")
    put(conn, "meal", "Готовка", "11:00", "11:30")
    put(conn, "meal", "Ужин", "11:30", "12:30")
    answer = float_now(conn, "10:50")  # сдвиг 50, до готовки 10 минут - не влезает
    assert answer is not None
    assert answer["shift_min"] == 50
    assert answer["moved"] == 0
    assert span_of(conn, first) == (at("10:00"), at("10:20"))
    assert "сдвинут на 50 мин, блоков 0" in text_of(answer)


def test_without_dinner_limit_is_midnight_and_late_block_that_crosses_it_stays(
    conn: sqlite3.Connection,
) -> None:
    first = put(conn, "task", "Инбокс", "10:00", "10:20")
    put(conn, "meal", "Завтрак", "10:30", "11:30")
    late = put(conn, "task", "Поздняя", "23:00", "23:20")
    answer = float_now(conn, "12:00")  # сдвиг 120: поздняя ушла бы в 01:00 следующих суток
    assert answer is not None
    assert span_of(conn, first) == (at("12:00"), at("12:20"))
    assert span_of(conn, late) == (at("23:00"), at("23:20"))
    assert [row["title"] for row in answer["left"]] == ["Поздняя"]


def test_without_dinner_late_block_that_fits_before_midnight_moves(
    conn: sqlite3.Connection,
) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    put(conn, "meal", "Завтрак", "10:30", "11:30")
    late = put(conn, "task", "Поздняя", "21:00", "21:20")
    float_now(conn, "12:00")
    assert span_of(conn, late) == (at("23:00"), at("23:20"))


def test_block_starting_when_training_ends_is_not_treated_as_shower(
    conn: sqlite3.Connection,
) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    put(conn, "training", "Силовая", "12:00", "13:15")
    after = put(conn, "task", "Инбокс", "13:15", "13:35")
    put_dinner(conn)
    float_now(conn, "11:00")
    assert span_of(conn, after) == (at("14:15"), at("14:35"))


def test_all_day_event_of_coach_is_neither_floated_nor_sets_the_shift(
    conn: sqlite3.Connection,
) -> None:
    all_day = add_event(
        conn,
        coach_event(
            kind="task",
            title="Годовщина",
            date=ISO,
            start_at=f"{ISO}T00:00:00",
            end_at=f"{ISO}T23:59:00",
            all_day=1,
            category="work",
        ),
    )
    put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    answer = float_now(conn, "11:00")
    assert answer is not None
    assert answer["shift_min"] == 60
    assert span_of(conn, all_day) == (at("00:00"), at("23:59"))


def test_adjacent_plain_blocks_are_not_glued_and_split_around_hard(
    conn: sqlite3.Connection,
) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    first = put(conn, "task", "Инбокс", "10:40", "11:00")
    second = put(conn, "task", "Инбокс", "11:00", "11:20")
    put_dinner(conn)
    meeting = stored_event("work", start_at=f"{ISO}T13:00:00", end_at=f"{ISO}T13:10:00")
    replace_calendar_window(conn, ISO, ISO, [meeting])
    float_now(conn, "12:00")
    assert span_of(conn, first) == (at("12:40"), at("13:00"))
    assert span_of(conn, second) == (at("13:10"), at("13:30"))


def test_own_written_event_seen_in_calendar_does_not_block_its_own_move(
    conn: sqlite3.Connection,
) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put(conn, "focus", "Фокус", "11:00", "12:00", status="written", uid="u-focus")
    put_dinner(conn)
    own = stored_event("work", uid="u-focus", start_at=f"{ISO}T11:00:00", end_at=f"{ISO}T12:00:00")
    replace_calendar_window(conn, ISO, ISO, [own])
    float_now(conn, "11:00")
    assert span_of(conn, inbox) == (at("11:00"), at("11:20"))


def test_all_day_calendar_event_does_not_block_the_queue(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    tomorrow = (DAY + timedelta(days=1)).isoformat()
    holiday = stored_event(
        "work", uid="d", all_day=True, start_at=f"{ISO}T00:00:00", end_at=f"{tomorrow}T00:00:00"
    )
    replace_calendar_window(conn, ISO, ISO, [holiday])
    float_now(conn, "11:00")
    assert span_of(conn, inbox) == (at("11:00"), at("11:20"))


def test_declined_calendar_meeting_does_not_block_the_queue(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    declined = stored_event(
        "work", uid="m", my_status="declined", start_at=f"{ISO}T11:00:00", end_at=f"{ISO}T12:00:00"
    )
    replace_calendar_window(conn, ISO, ISO, [declined])
    float_now(conn, "11:00")
    assert span_of(conn, inbox) == (at("11:00"), at("11:20"))


def test_checkin_does_not_block_the_queue(conn: sqlite3.Connection) -> None:
    put(conn, "checkin", "Вечерний чек-ин", "11:30", "11:45")
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    float_now(conn, "11:20")
    assert span_of(conn, inbox) == (at("11:20"), at("11:40"))


def test_coach_event_started_yesterday_and_running_into_today_blocks_the_queue(
    conn: sqlite3.Connection,
) -> None:
    yesterday = DAY - timedelta(days=1)
    add_event(
        conn,
        coach_event(
            kind="rest",
            title="Ночной блок",
            date=yesterday.isoformat(),
            start_at=f"{yesterday.isoformat()}T23:00:00",
            end_at=f"{ISO}T11:30:00",
            category="personal",
        ),
    )
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    float_now(conn, "11:00")
    assert span_of(conn, inbox) == (at("11:30"), at("11:50"))


def test_coach_event_from_two_days_ago_running_into_today_blocks_the_queue(
    conn: sqlite3.Connection,
) -> None:
    before = DAY - timedelta(days=2)
    add_event(
        conn,
        coach_event(
            kind="rest",
            title="Давний блок",
            date=before.isoformat(),
            start_at=f"{before.isoformat()}T23:00:00",
            end_at=f"{ISO}T11:30:00",
            category="personal",
        ),
    )
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    float_now(conn, "11:00")
    assert span_of(conn, inbox) == (at("11:30"), at("11:50"))


def test_coach_event_that_ended_before_the_day_does_not_block_the_queue(
    conn: sqlite3.Connection,
) -> None:
    before = DAY - timedelta(days=2)
    add_event(
        conn,
        coach_event(
            kind="rest",
            title="Давний блок",
            date=before.isoformat(),
            start_at=f"{before.isoformat()}T23:00:00",
            end_at=f"{ISO}T00:00:00",
            category="personal",
        ),
    )
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    float_now(conn, "11:00")
    assert span_of(conn, inbox) == (at("11:00"), at("11:20"))


def test_seconds_of_the_sync_moment_are_dropped_before_rounding(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.day_float import float_day

    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    answer = float_day(conn, at("11:20").replace(second=40), lambda: FakeCalendarWriter())
    assert answer is not None
    assert answer["start"] == "11:20"
    assert span_of(conn, inbox) == (at("11:20"), at("11:40"))


def test_microseconds_of_the_sync_moment_are_dropped_before_rounding(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.agenda.day_float import float_day

    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    float_day(conn, at("11:20").replace(microsecond=500000), lambda: FakeCalendarWriter())
    assert span_of(conn, inbox) == (at("11:20"), at("11:40"))


def test_answer_without_plan_has_empty_shift_fields_and_no_lines(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.agenda.day_float import float_lines

    answer = float_now(conn, "11:20")
    assert answer is not None
    assert (answer["start"], answer["shift_min"], answer["moved"]) == ("11:20", 0, 0)
    assert (answer["left"], answer["errors"]) == ([], [])
    assert float_lines(answer) == []
    assert float_lines(None) == []


class Probe:
    """Жёсткий отрезок-страж: считает обходы и падает, если очередь зациклилась."""

    def __init__(self, first: datetime, last: datetime, limit: int = 100) -> None:
        self.span = (first, last)
        self.limit = limit
        self.passes = 0

    def __iter__(self) -> Any:
        self.passes += 1
        assert self.passes <= self.limit, "очередь зациклилась"
        return iter(self.span)


def test_queue_hard_that_ended_before_start_is_passed_in_one_look() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [block(1, "Инбокс", "10:00", "10:20")]
    hard: Any = [Probe(at("09:00"), at("09:30"))]
    moved, left = float_queue(movable, hard, at("12:00"), at("18:30"))
    assert left == []
    assert times(moved) == {1: (at("12:00"), at("12:20"))}


def test_queue_block_may_start_exactly_where_hard_ends() -> None:
    from ai_coach.agenda.day_float import float_queue

    movable = [block(1, "Инбокс", "10:00", "10:20")]
    hard: Any = [Probe(at("11:00"), at("12:00"))]
    moved, left = float_queue(movable, hard, at("12:00"), at("18:30"))
    assert left == []
    assert times(moved) == {1: (at("12:00"), at("12:20"))}


def test_queue_overflow_of_middle_block_ends_with_it_and_the_tail_in_left() -> None:
    from ai_coach.agenda.day_float import float_queue

    early = block(1, "Инбокс", "10:00", "10:20")
    late = block(2, "Фокус", "17:00", "18:00")
    later = block(3, "Перекус", "18:30", "18:45")
    hard: Any = [Probe(at("22:00"), at("22:30"))]
    moved, left = float_queue([early, late, later], hard, at("12:00"), at("19:00"))
    assert times(moved) == {1: (at("12:00"), at("12:20"))}
    assert left == [late, later]


def test_start_exactly_at_first_block_records_start(conn: sqlite3.Connection) -> None:
    inbox = put(conn, "task", "Инбокс", "10:00", "10:20")
    put_dinner(conn)
    answer = float_now(conn, "10:00")
    assert answer is not None
    assert get_day_start(conn, ISO) is not None
    assert span_of(conn, inbox) == (at("10:00"), at("10:20"))


def test_plan_without_movable_blocks_records_start_once(conn: sqlite3.Connection) -> None:
    put(conn, "training", "Силовая", "12:00", "13:15")
    put_dinner(conn)  # план есть (еда), подвижных блоков до готовки нет
    answer = float_now(conn, "11:00")
    assert answer is not None
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("11:00")
    assert float_now(conn, "11:30") is None


def test_calendar_failure_on_only_move_keeps_start_unwritten_and_next_sync_retries(
    conn: sqlite3.Connection,
) -> None:
    focus = put(conn, "focus", "Фокус", "10:00", "11:00", status="written", uid="u-focus")
    put_dinner(conn)
    conn.commit()  # как после настоящего синка: откат сбоя не трогает уже записанное
    answer = float_now(conn, "11:00", FailingOn("u-focus"))
    assert answer is not None
    assert answer["moved"] == 0
    assert get_day_start(conn, ISO) is None
    assert span_of(conn, focus) == (at("10:00"), at("11:00"))
    lines = text_of(answer).splitlines()
    assert lines[0] == "Старт дня 11:00: план не сдвинут, следующий синк повторит."
    retry = float_now(conn, "11:10", FakeCalendarWriter())
    assert retry is not None
    assert retry["moved"] == 1
    assert span_of(conn, focus) == (at("11:10"), at("12:10"))
    assert get_day_start(conn, ISO) is not None


def test_partial_calendar_failure_records_start_and_says_plan_shifted(
    conn: sqlite3.Connection,
) -> None:
    put(conn, "task", "Инбокс", "10:00", "10:20")
    put(conn, "focus", "Фокус", "11:00", "12:00", status="written", uid="u-focus")
    put(conn, "meal", "Перекус", "13:00", "13:15", status="written", uid="u-snack")
    put_dinner(conn)
    answer = float_now(conn, "11:00", FailingOn("u-focus"))  # Перекус сдвинут, Фокус - сбой
    assert answer is not None
    stored = get_day_start(conn, ISO)
    assert stored is not None
    assert datetime.fromisoformat(stored) == at("11:00")
    assert text_of(answer).splitlines()[0] == "Старт дня 11:00: план сдвинут на 60 мин, блоков 1."


def test_lines_show_one_minute_shift_as_shift() -> None:
    from ai_coach.agenda.day_float import float_lines

    answer = {"start": "10:05", "shift_min": 1, "moved": 1, "left": [], "errors": []}
    assert float_lines(answer) == ["Старт дня 10:05: план сдвинут на 1 мин, блоков 1."]


def test_lines_list_left_blocks_with_times_and_errors_after() -> None:
    from ai_coach.agenda.day_float import float_lines

    answer = {
        "start": "10:05",
        "shift_min": 60,
        "moved": 3,
        "left": [
            {"title": "Фокус", "start_at": f"{ISO}T17:00:00", "end_at": f"{ISO}T18:00:00"},
            {"title": "Инбокс", "start_at": f"{ISO}T18:10:00", "end_at": f"{ISO}T18:30:00"},
        ],
        "errors": ["Перекус 13:00: сбой"],
    }
    assert float_lines(answer) == [
        "Старт дня 10:05: план сдвинут на 60 мин, блоков 3.",
        "Не влезли до ужина: Фокус 17:00–18:00, Инбокс 18:10–18:30.",
        "Не сдвинут: Перекус 13:00: сбой",
    ]
