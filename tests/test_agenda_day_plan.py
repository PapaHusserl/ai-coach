"""План дня (шаг Н13): busy_spans, free_slots, plan_day, create_day_plan."""

import random
import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from workload_fakes import coach_event, stored_event

from ai_coach.agenda import AgendaError
from ai_coach.agenda.day_layout import (
    COOK_MIN,
    FOCUS_MAX,
    FOCUS_MIN,
    FOCUS_UNTIL,
    REST_MIN,
    SNACK_MIN,
    WEEKDAY,
    WEEKEND,
    Task,
    Training,
    plan_day,
)
from ai_coach.agenda.day_plan import TRAINING_PAD_MIN, create_day_plan
from ai_coach.agenda.service import agenda_rows
from ai_coach.agenda.sleep_limits import sleep_limits
from ai_coach.agenda.slots import MIN_SLOT, STEP_MIN, busy_spans, free_slots
from ai_coach.store.agenda import add_event, get_event
from ai_coach.store.garmin_data import upsert_daily_metrics
from ai_coach.store.journal import add_who5
from ai_coach.store.plans import add_planned_workout
from ai_coach.store.workload import replace_calendar_window
from ai_coach.web.marks import COOKING

MON = date(2026, 11, 2)
SAT = date(2026, 11, 7)
SUN = date(2026, 11, 8)
NOW = datetime(2026, 11, 1, 12, 0)  # воскресенье накануне понедельника
MORNING_ROUTINE = "Утренняя рутина"
EVENING = "Вечерняя рутина"
SHOWER = "Душ"
PREP = "Перед фокусом"


def at(day: date, clock: str) -> datetime:
    """clock 'HH:MM'; '24:00' - полночь следующего дня."""
    if clock == "24:00":
        return datetime.combine(day + timedelta(days=1), datetime.min.time())
    return datetime.fromisoformat(f"{day.isoformat()}T{clock}")


def span(day: date, first: str, last: str) -> tuple[datetime, datetime]:
    return at(day, first), at(day, last)


def window(day: date, first: str = "10:00") -> tuple[datetime, datetime]:
    return at(day, first), at(day, "24:00")


# --- free_slots ---


def test_free_slots_empty_day_is_one_window() -> None:
    assert free_slots(window(MON), []) == [window(MON)]


def test_free_slots_busy_splits_window() -> None:
    busy = [span(MON, "12:00", "13:00"), span(MON, "15:30", "16:00")]
    assert free_slots(window(MON), busy) == [
        span(MON, "10:00", "12:00"),
        span(MON, "13:00", "15:30"),
        (at(MON, "16:00"), at(MON, "24:00")),
    ]


def test_free_slots_busy_started_before_window() -> None:
    busy = [span(MON, "09:00", "10:30")]
    assert free_slots(window(MON), busy) == [(at(MON, "10:30"), at(MON, "24:00"))]


def test_free_slots_busy_going_past_window_end() -> None:
    busy = [(at(MON, "23:00"), at(MON, "24:00") + timedelta(hours=1))]
    assert free_slots(window(MON), busy) == [span(MON, "10:00", "23:00")]


def test_free_slots_drops_gap_shorter_than_min_slot() -> None:
    gap = MIN_SLOT - 10
    busy = [
        span(MON, "10:00", "12:00"),
        (at(MON, "12:00") + timedelta(minutes=gap), at(MON, "24:00")),
    ]
    assert free_slots(window(MON), busy) == []


def test_free_slots_keeps_gap_of_exactly_min_slot() -> None:
    busy = [
        span(MON, "10:00", "12:00"),
        (at(MON, "12:00") + timedelta(minutes=MIN_SLOT), at(MON, "24:00")),
    ]
    assert free_slots(window(MON), busy) == [(at(MON, "12:00"), at(MON, "12:30"))]


def test_free_slots_merges_overlapping_busy() -> None:
    busy = [span(MON, "12:30", "14:00"), span(MON, "12:00", "13:00")]
    assert free_slots(window(MON), busy) == [
        span(MON, "10:00", "12:00"),
        (at(MON, "14:00"), at(MON, "24:00")),
    ]


def test_free_slots_start_is_rounded_up_to_step() -> None:
    busy = [span(MON, "10:00", "12:07")]
    first = free_slots(window(MON), busy)[0][0]
    assert first == at(MON, "12:10")
    assert STEP_MIN == 5


# --- busy_spans ---


def calendar(conn: sqlite3.Connection, day: date, *events: dict[str, Any]) -> None:
    replace_calendar_window(conn, day.isoformat(), day.isoformat(), list(events))


def meeting(day: date, first: str, last: str, **fields: Any) -> dict[str, Any]:
    return stored_event(
        "work",
        start_at=f"{day.isoformat()}T{first}:00",
        end_at=f"{day.isoformat()}T{last}:00",
        **fields,
    )


def coach(conn: sqlite3.Connection, day: date, first: str, last: str, **fields: Any) -> None:
    base = {
        "date": day.isoformat(),
        "start_at": f"{day.isoformat()}T{first}:00",
        "end_at": f"{day.isoformat()}T{last}:00",
        "status": "draft",
    }
    add_event(conn, coach_event(**(base | fields)))


def test_busy_spans_takes_calendar_event(conn: sqlite3.Connection) -> None:
    calendar(conn, MON, meeting(MON, "12:00", "13:00"))
    assert busy_spans(conn, MON) == [span(MON, "12:00", "13:00")]


@pytest.mark.parametrize("fields", [{"status": "cancelled"}, {"my_status": "declined"}])
def test_busy_spans_skips_cancelled_and_declined(
    conn: sqlite3.Connection, fields: dict[str, Any]
) -> None:
    calendar(conn, MON, meeting(MON, "12:00", "13:00", **fields))
    assert busy_spans(conn, MON) == []


def test_busy_spans_skips_all_day(conn: sqlite3.Connection) -> None:
    calendar(conn, MON, meeting(MON, "00:00", "23:59", all_day=True))
    assert busy_spans(conn, MON) == []


def test_busy_spans_unknown_category_is_busy(conn: sqlite3.Connection) -> None:
    event = stored_event("unknown", start_at=f"{MON}T14:00:00", end_at=f"{MON}T15:00:00", uid="u2")
    calendar(conn, MON, event)
    assert busy_spans(conn, MON) == [span(MON, "14:00", "15:00")]


def test_busy_spans_skips_checkin(conn: sqlite3.Connection) -> None:
    coach(conn, MON, "11:00", "11:05", kind="checkin", category=None)
    assert busy_spans(conn, MON) == []


@pytest.mark.parametrize("kind", ["task", "rest", "training"])
def test_busy_spans_takes_coach_events_of_other_kinds(conn: sqlite3.Connection, kind: str) -> None:
    category = {"task": "work", "rest": "rest", "training": None}[kind]
    coach(conn, MON, "16:00", "17:00", kind=kind, category=category)
    assert busy_spans(conn, MON) == [span(MON, "16:00", "17:00")]


def test_busy_spans_takes_written_coach_event(conn: sqlite3.Connection) -> None:
    coach(conn, MON, "16:00", "17:00", status="written", calendar_uid="x")
    assert busy_spans(conn, MON) == [span(MON, "16:00", "17:00")]


def test_busy_spans_skips_cancelled_coach_event(conn: sqlite3.Connection) -> None:
    coach(conn, MON, "16:00", "17:00", status="cancelled")
    assert busy_spans(conn, MON) == []


def test_busy_spans_clips_event_started_yesterday(conn: sqlite3.Connection) -> None:
    yesterday = MON - timedelta(days=1)
    event = stored_event(
        "work",
        start_at=f"{yesterday}T23:00:00",
        end_at=f"{MON}T01:00:00",
        date=yesterday.isoformat(),
    )
    replace_calendar_window(conn, yesterday.isoformat(), yesterday.isoformat(), [event])
    assert busy_spans(conn, MON) == [(at(MON, "00:00"), at(MON, "01:00"))]


def test_busy_spans_clips_coach_event_started_three_days_before(conn: sqlite3.Connection) -> None:
    first = MON - timedelta(days=3)
    coach(conn, first, "23:00", "23:30", start_at=f"{first}T23:00:00", end_at=f"{MON}T01:00:00")
    assert busy_spans(conn, MON) == [(at(MON, "00:00"), at(MON, "01:00"))]


def test_busy_spans_clips_coach_event_started_two_days_before(conn: sqlite3.Connection) -> None:
    first = MON - timedelta(days=2)
    coach(conn, first, "23:00", "23:30", start_at=f"{first}T23:00:00", end_at=f"{MON}T01:00:00")
    assert busy_spans(conn, MON) == [(at(MON, "00:00"), at(MON, "01:00"))]


def test_busy_spans_skips_coach_event_that_ended_before_the_day(conn: sqlite3.Connection) -> None:
    first = MON - timedelta(days=3)
    coach(
        conn,
        first,
        "23:00",
        "23:30",
        start_at=f"{first}T23:00:00",
        end_at=f"{MON - timedelta(days=1)}T01:00:00",
    )
    assert busy_spans(conn, MON) == []


def test_busy_spans_clips_event_going_past_midnight(conn: sqlite3.Connection) -> None:
    event = stored_event(
        "work",
        start_at=f"{MON}T23:00:00",
        end_at=f"{MON + timedelta(days=1)}T02:00:00",
        date=MON.isoformat(),
    )
    calendar(conn, MON, event)
    assert busy_spans(conn, MON) == [(at(MON, "23:00"), at(MON, "24:00"))]


def test_busy_spans_takes_event_started_two_days_ago_and_going_to_tomorrow(
    conn: sqlite3.Connection,
) -> None:
    long_ago = MON - timedelta(days=2)
    event = stored_event(
        "work",
        start_at=f"{long_ago}T12:00:00",
        end_at=f"{MON + timedelta(days=1)}T03:00:00",
        date=long_ago.isoformat(),
    )
    replace_calendar_window(conn, long_ago.isoformat(), long_ago.isoformat(), [event])
    assert busy_spans(conn, MON) == [span(MON, "00:00", "24:00")]


def test_busy_spans_skips_all_day_event_started_two_days_ago(conn: sqlite3.Connection) -> None:
    long_ago = MON - timedelta(days=2)
    event = stored_event(
        "work",
        start_at=f"{long_ago}T00:00:00",
        end_at=f"{MON + timedelta(days=1)}T00:00:00",
        date=long_ago.isoformat(),
        all_day=True,
    )
    replace_calendar_window(conn, long_ago.isoformat(), long_ago.isoformat(), [event])
    assert busy_spans(conn, MON) == []


# --- plan_day ---


def plan(
    day: date = MON,
    busy: list[tuple[datetime, datetime]] | None = None,
    tasks: list[Task] | None = None,
    training: Training | None = None,
    first: str = "10:00",
) -> tuple[list[dict[str, Any]], list[str]]:
    weekend = day.weekday() >= 5
    return plan_day(
        WEEKEND if weekend else WEEKDAY,
        window(day, first),
        busy or [],
        tasks or [],
        training,
        weekend,
    )


def shape(blocks: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    return [(b["kind"], b["start_at"][11:16], b["end_at"][11:16]) for b in blocks]


def named(blocks: list[dict[str, Any]], title: str) -> dict[str, Any]:
    found = [b for b in blocks if b["title"] == title]
    assert len(found) == 1, blocks
    return found[0]


def test_weekday_layout_without_busy_and_tasks() -> None:
    blocks, skipped = plan()
    assert shape(blocks) == [
        ("rest", "10:15", "10:30"),
        ("meal", "10:30", "11:00"),
        ("meal", "11:00", "12:00"),
        ("task", "12:00", "12:20"),
        ("rest", "12:20", "12:35"),
        ("focus", "12:35", "13:35"),
        ("meal", "15:30", "15:45"),
        ("rest", "15:45", "16:15"),
        ("task", "16:15", "16:35"),
        ("rest", "16:35", "16:50"),
        ("focus", "16:50", "17:50"),
        ("meal", "19:00", "19:30"),
        ("meal", "19:30", "20:30"),
        ("rest", "23:45", "00:00"),
    ]
    assert skipped == []


def test_weekday_titles_and_categories() -> None:
    blocks, _ = plan()
    assert [b["title"] for b in blocks if b["kind"] == "meal"] == [
        "Готовка",
        "Завтрак",
        "Перекус",
        "Готовка",
        "Ужин",
    ]
    assert named(blocks, "Прогулка / отдых")["category"] == "rest"
    assert {b["category"] for b in blocks if b["kind"] in ("focus", "meal")} == {None}


def test_weekday_has_focus_max_blocks_and_none_in_evening() -> None:
    blocks, _ = plan()
    focus = [b for b in blocks if b["kind"] == "focus"]
    assert len(focus) == FOCUS_MAX == 2
    assert all(b["start_at"][11:16] < "19:00" for b in focus)
    assert all(b["end_at"] > b["start_at"] for b in blocks)
    assert (FOCUS_MIN, SNACK_MIN, REST_MIN) == (60, 15, 30)


def test_inbox_constants() -> None:
    from ai_coach.agenda.day_layout import INBOX_CATEGORY, INBOX_MIN, INBOX_TITLE

    assert (INBOX_MIN, INBOX_TITLE, INBOX_CATEGORY) == (20, "Инбокс", "work")


def inboxes(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [b for b in blocks if b["title"] == "Инбокс"]


def spans_of(blocks: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(b["start_at"][11:16], b["end_at"][11:16]) for b in blocks]


def focus_spans(blocks: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return spans_of([b for b in blocks if b["kind"] == "focus"])


def test_weekday_inboxes_are_twenty_minute_work_tasks() -> None:
    blocks, _ = plan()
    found = inboxes(blocks)
    assert spans_of(found) == [("12:00", "12:20"), ("16:15", "16:35")]
    assert {(b["kind"], b["category"]) for b in found} == {("task", "work")}


@pytest.mark.parametrize("day", [SAT, SUN])
def test_weekend_has_no_inbox_and_no_focus(day: date) -> None:
    blocks, _ = plan(day, first="11:00")
    assert inboxes(blocks) == []
    assert all(b["kind"] != "focus" for b in blocks)


def test_inbox_follows_breakfast_end_when_breakfast_is_late() -> None:
    frame = WEEKDAY._replace(breakfast=time(12, 0))
    blocks, _ = plan_day(frame, window(MON), [], [], None, False)
    assert spans_of(inboxes(blocks))[0] == ("13:00", "13:20")


def test_second_inbox_follows_rest_end_when_snack_is_late() -> None:
    frame = WEEKDAY._replace(snack=time(16, 0))
    blocks, _ = plan_day(frame, window(MON), [], [], None, False)
    assert named(blocks, "Прогулка / отдых")["end_at"][11:16] == "16:45"
    assert spans_of(inboxes(blocks))[1] == ("16:45", "17:05")


def test_meeting_after_breakfast_moves_first_inbox_after_it() -> None:
    blocks, _ = plan(busy=[span(MON, "12:00", "13:00")])
    assert spans_of(inboxes(blocks)) == [("13:00", "13:20"), ("16:15", "16:35")]
    assert focus_spans(blocks) == [("13:35", "14:35"), ("16:50", "17:50")]


def test_first_inbox_starts_at_frame_start_when_breakfast_is_skipped() -> None:
    blocks, skipped = plan(busy=[span(MON, "11:45", "14:30")])
    assert any(line.startswith("Завтрак") for line in skipped)
    assert spans_of(inboxes(blocks)) == [("10:00", "10:20"), ("16:15", "16:35")]
    assert focus_spans(blocks) == [("10:35", "11:35"), ("16:50", "17:50")]


def test_second_inbox_is_skipped_when_two_hours_after_nominal_are_busy() -> None:
    blocks, skipped = plan(busy=[span(MON, "16:30", "18:30")])
    assert spans_of(inboxes(blocks)) == [("12:00", "12:20")]
    assert any(line.startswith("Инбокс") for line in skipped)


def test_today_midday_first_inbox_starts_at_now() -> None:
    blocks, _ = plan(first="12:10")
    assert spans_of(inboxes(blocks)) == [("12:10", "12:30"), ("16:15", "16:35")]
    assert focus_spans(blocks) == [("12:45", "13:45"), ("16:50", "17:50")]


def test_today_late_afternoon_second_inbox_is_before_day_start() -> None:
    blocks, skipped = plan(first="18:30")
    assert spans_of(inboxes(blocks)) == [("18:30", "18:50")]
    assert any(line.startswith("Инбокс") and "раньше начала дня" in line for line in skipped)


def test_task_goes_after_inbox_and_focus_after_task() -> None:
    blocks, _ = plan(tasks=[Task("Отчёт", 60, "work")])
    assert spans_of(inboxes(blocks)) == [("12:00", "12:20"), ("16:15", "16:35")]
    assert spans_of([named(blocks, "Отчёт")]) == [("12:20", "13:20")]
    assert focus_spans(blocks) == [("13:35", "14:35"), ("16:50", "17:50")]


def test_long_task_pushes_first_focus_after_second_inbox() -> None:
    blocks, _ = plan(tasks=[Task("Отчёт", 180, "work")])
    assert spans_of([named(blocks, "Отчёт")]) == [("12:20", "15:20")]
    assert focus_spans(blocks) == [("16:50", "17:50")]


def test_each_focus_follows_its_prep_and_prep_follows_its_inbox() -> None:
    blocks, _ = plan()
    ends = [b["end_at"] for b in inboxes(blocks)]
    preps = [b for b in blocks if b["title"] == PREP]
    focus = [b for b in blocks if b["kind"] == "focus"]
    assert [p["start_at"] for p in preps] == ends
    assert [f["start_at"] for f in focus] == [p["end_at"] for p in preps]


def test_meeting_after_first_inbox_leaves_one_focus_after_second_inbox() -> None:
    blocks, _ = plan(busy=[span(MON, "12:20", "15:30")])
    assert focus_spans(blocks) == [("16:50", "17:50")]


def test_second_inbox_skipped_gives_second_focus_right_after_first() -> None:
    blocks, _ = plan(busy=[span(MON, "16:30", "18:30")])
    assert focus_spans(blocks) == [("12:35", "13:35"), ("13:50", "14:50")]


def test_first_inbox_skipped_gives_first_focus_from_frame_start() -> None:
    blocks, _ = plan(busy=[span(MON, "11:45", "14:30")])
    assert focus_spans(blocks)[0] == ("10:35", "11:35")


def test_day_start_0900_morning_has_no_focus() -> None:
    blocks, _ = plan(first="09:00")
    assert focus_spans(blocks) == [("12:35", "13:35"), ("16:50", "17:50")]


def test_focus_max_zero_gives_no_focus_though_both_inboxes_have_room() -> None:
    blocks, _ = plan_day(WEEKDAY, window(MON), [], [], None, False, focus_max=0)
    assert len(inboxes(blocks)) == 2
    assert focus_spans(blocks) == []


def test_focus_limit_one_leaves_only_morning_block() -> None:
    blocks, _ = plan_day(WEEKDAY, window(MON), [], [], None, False, focus_max=1)
    assert focus_spans(blocks) == [("12:35", "13:35")]


def test_weekday_hour_before_breakfast_is_not_focus() -> None:
    blocks, _ = plan()
    assert all(b["start_at"][11:16] >= "11:00" for b in blocks if b["kind"] == "focus")
    assert min(b["start_at"][11:16] for b in blocks) == "10:15"


def test_weekend_has_no_focus() -> None:
    blocks, skipped = plan(SAT, first="11:00")
    assert shape(blocks) == [
        ("rest", "11:15", "11:30"),
        ("meal", "11:30", "12:00"),
        ("meal", "12:00", "13:00"),
        ("meal", "16:00", "16:15"),
        ("rest", "16:15", "16:45"),
        ("meal", "19:00", "19:30"),
        ("meal", "19:30", "20:30"),
        ("rest", "23:45", "00:00"),
    ]
    assert skipped == []


def test_two_cooking_blocks_flush_with_meals_and_none_before_snack() -> None:
    blocks, _ = plan()
    cooks = [b for b in blocks if b["title"] == "Готовка"]
    assert [c["kind"] for c in cooks] == ["meal", "meal"]
    for cook, meal_title in zip(cooks, ("Завтрак", "Ужин"), strict=True):
        assert cook["end_at"] == named(blocks, meal_title)["start_at"]
    assert (cooks[0]["start_at"][11:16], cooks[1]["start_at"][11:16]) == ("10:30", "19:00")
    assert (cooks[0]["end_at"][11:16], cooks[1]["end_at"][11:16]) == ("11:00", "19:30")
    snack = named(blocks, "Перекус")
    assert all(c["end_at"] != snack["start_at"] for c in cooks)


def test_cook_min_is_thirty() -> None:
    assert COOK_MIN == 30


def test_meeting_over_cooking_time_only_moves_whole_segment() -> None:
    blocks, skipped = plan(busy=[span(MON, "10:30", "11:00")])
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    breakfast = named(blocks, "Завтрак")
    assert (cook["start_at"][11:16], cook["end_at"][11:16]) == ("11:00", "11:30")
    assert (breakfast["start_at"][11:16], breakfast["end_at"][11:16]) == ("11:30", "12:30")
    assert [line for line in skipped if not line.startswith(MORNING_ROUTINE)] == []


def test_today_at_1045_cooking_starts_at_now_and_breakfast_follows(
    conn: sqlite3.Connection,
) -> None:
    result = make(conn, now=datetime(2026, 11, 2, 10, 45))
    blocks = result["drafts"]
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    breakfast = named(blocks, "Завтрак")
    assert (cook["start_at"][11:16], cook["end_at"][11:16]) == ("10:45", "11:15")
    assert (breakfast["start_at"][11:16], breakfast["end_at"][11:16]) == ("11:15", "12:15")
    assert not any(
        "раньше начала дня" in s for s in result["skipped"] if not s.startswith(MORNING_ROUTINE)
    )


def test_today_at_1105_breakfast_and_its_cooking_are_skipped(conn: sqlite3.Connection) -> None:
    result = make(conn, now=datetime(2026, 11, 2, 11, 5))
    assert "Завтрак 11:00: раньше начала дня" in result["skipped"]
    assert all(b["title"] != "Завтрак" for b in result["drafts"])
    assert [b["start_at"][11:16] for b in result["drafts"] if b["title"] == "Готовка"] == ["19:00"]


def test_day_end_1930_skips_dinner_with_cooking_as_outside() -> None:
    blocks, skipped = plan_day(WEEKDAY, span(MON, "10:00", "19:30"), [], [], None, False)
    assert "Ужин: вне рамки дня" in skipped
    assert all(b["title"] != "Ужин" for b in blocks)
    assert [b["start_at"][11:16] for b in blocks if b["title"] == "Готовка"] == ["10:30"]


def test_tasks_follow_meals_in_list_order() -> None:
    tasks = [Task("A", 60, "work"), Task("B", 30, "personal")]
    blocks, _ = plan(tasks=tasks)
    first, second = named(blocks, "A"), named(blocks, "B")
    assert first["kind"] == "task"
    assert first["start_at"][11:16] >= "12:00"
    assert second["end_at"] <= first["start_at"] or second["start_at"] >= first["end_at"]
    assert (first["category"], second["category"]) == ("work", "personal")
    focus = [b for b in blocks if b["kind"] == "focus"]
    assert focus and all(b["start_at"] >= second["end_at"] for b in focus)


def test_task_longer_than_any_window_is_skipped() -> None:
    busy = [span(MON, "11:00", "12:00"), span(MON, "13:00", "14:00")]
    blocks, skipped = plan_day(
        WEEKDAY, span(MON, "10:00", "14:00"), busy, [Task("Долгая", 120, "work")], None, False
    )
    assert [b for b in blocks if b["kind"] == "task" and b["title"] != "Инбокс"] == []
    assert any(line.startswith("Долгая") for line in skipped)


def test_task_not_fitting_before_dinner_goes_to_evening_without_focus() -> None:
    busy = [span(MON, "10:00", "19:00")]
    blocks, _ = plan(busy=busy, tasks=[Task("Вечерняя", 60, "work")])
    assert shape(blocks) == [
        ("meal", "19:00", "19:30"),
        ("meal", "19:30", "20:30"),
        ("task", "20:30", "21:30"),
        ("rest", "23:45", "00:00"),
    ]


def test_dinner_keeps_1930_when_task_does_not_fit_in_daytime() -> None:
    busy = [span(MON, "10:00", "19:00")]
    blocks, _ = plan(busy=busy, tasks=[Task("Долго", 60, "work")])
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    assert cook["start_at"][11:16] == "19:00"
    assert named(blocks, "Ужин")["start_at"][11:16] == "19:30"
    assert named(blocks, "Долго")["start_at"][11:16] == "20:30"


def test_task_before_dinner_time_takes_gap_across_it_before_longer_deferred_one() -> None:
    busy = [span(MON, "10:00", "19:00"), span(MON, "20:00", "24:00")]
    tasks = [Task("Длинная", 60, "work"), Task("Короткая", 30, "work")]
    blocks, skipped = plan(busy=busy, tasks=tasks)
    assert named(blocks, "Короткая")["start_at"][11:16] == "19:00"
    assert [b for b in blocks if b["title"] == "Длинная"] == []
    assert any(line.startswith("Длинная") for line in skipped)


def test_breakfast_moves_to_nearest_window_after_meeting() -> None:
    blocks, _ = plan(busy=[span(MON, "11:00", "12:00")])
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    breakfast = named(blocks, "Завтрак")
    assert (cook["start_at"][11:16], cook["end_at"][11:16]) == ("12:00", "12:30")
    assert (breakfast["start_at"][11:16], breakfast["end_at"][11:16]) == ("12:30", "13:30")


def test_breakfast_may_start_exactly_two_hours_later() -> None:
    blocks, skipped = plan(busy=[span(MON, "11:00", "12:30")])
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    assert cook["start_at"][11:16] == "12:30"
    assert named(blocks, "Завтрак")["start_at"][11:16] == "13:00"
    assert not any(line.startswith("Завтрак") for line in skipped)


def test_breakfast_segment_start_later_than_two_hours_is_skipped() -> None:
    blocks, skipped = plan(busy=[(at(MON, "11:00"), at(MON, "12:35"))])
    assert all(b["title"] != "Завтрак" for b in blocks)
    assert any(line.startswith("Завтрак") for line in skipped)


def test_breakfast_later_than_two_hours_is_skipped() -> None:
    busy = [(at(MON, "11:00"), at(MON, "13:05"))]
    blocks, skipped = plan(busy=busy)
    assert all(b["title"] != "Завтрак" for b in blocks)
    assert any(line.startswith("Завтрак") for line in skipped)


def test_snack_moves_after_meeting_and_rest_follows() -> None:
    blocks, _ = plan(busy=[span(MON, "15:30", "16:00")])
    assert (named(blocks, "Перекус")["start_at"][11:16]) == "16:00"
    rest = named(blocks, "Прогулка / отдых")
    assert (rest["start_at"][11:16], rest["end_at"][11:16]) == ("16:15", "16:45")


def test_snack_skipped_means_no_rest() -> None:
    busy = [(at(MON, "15:30"), at(MON, "17:35"))]
    blocks, skipped = plan(busy=busy)
    assert all(b["title"] != "Прогулка / отдых" for b in blocks)
    assert all(b["title"] != "Перекус" for b in blocks)
    assert any(line.startswith("Перекус") for line in skipped)


def test_snack_fits_window_shorter_than_min_slot() -> None:
    blocks, _ = plan(busy=[span(MON, "15:45", "17:00")])
    snack = named(blocks, "Перекус")
    assert (snack["start_at"][11:16], snack["end_at"][11:16]) == ("15:30", "15:45")


def test_dinner_moves_after_meeting() -> None:
    blocks, _ = plan(busy=[span(MON, "19:00", "20:00")])
    cooks = [b for b in blocks if b["title"] == "Готовка"]
    assert cooks[-1]["start_at"][11:16] == "20:00"
    assert named(blocks, "Ужин")["start_at"][11:16] == "20:30"


def test_breakfast_before_window_start_is_skipped_with_reason() -> None:
    blocks, skipped = plan(first="12:00")
    assert "Завтрак 11:00: раньше начала дня" in skipped
    assert all(b["title"] != "Завтрак" for b in blocks)
    assert not any("отовк" in line for line in skipped)
    assert [b["start_at"][11:16] for b in blocks if b["title"] == "Готовка"] == ["19:00"]


def test_today_evening_skips_three_meals_with_reason(conn: sqlite3.Connection) -> None:
    result = make(conn, now=datetime(2026, 11, 2, 20, 30))
    early = [
        s for s in result["skipped"] if "раньше начала дня" in s and not s.startswith("Инбокс")
    ]
    assert early == [
        "Завтрак 11:00: раньше начала дня",
        "Перекус 15:30: раньше начала дня",
        "Ужин 19:30: раньше начала дня",
    ]
    assert not any(s.startswith("Прогулка") for s in result["skipped"])


def test_day_start_after_breakfast_skips_only_breakfast(conn: sqlite3.Connection) -> None:
    result = make(conn, day_start="12:00")
    skipped = result["skipped"]
    assert "Завтрак 11:00: раньше начала дня" in skipped
    assert not any(s.startswith("Перекус") for s in skipped)
    cooks = [d for d in result["drafts"] if d["title"] == "Готовка"]
    assert [(c["start_at"], c["end_at"]) for c in cooks] == [(f"{MON}T19:00", f"{MON}T19:30")]


def test_meal_not_fitting_frame_is_skipped_as_outside() -> None:
    frame = WEEKDAY._replace(dinner=time(23, 30))
    blocks, skipped = plan_day(frame, window(MON), [], [], None, True)
    assert all(b["title"] != "Ужин" for b in blocks)
    assert "Ужин: вне рамки дня" in skipped


def test_meal_blocked_by_busy_is_skipped_as_busy() -> None:
    busy = [(at(MON, "19:00"), at(MON, "21:05"))]
    _, skipped = plan(busy=busy)
    line = next(s for s in skipped if s.startswith("Ужин"))
    assert line.startswith("Ужин: занято")
    assert "вне рамки" not in line


def test_meal_busy_skip_reason_names_two_whole_hours() -> None:
    busy = [(at(MON, "19:00"), at(MON, "21:05"))]
    _, skipped = plan(busy=busy)
    assert "Ужин: занято, окна в течение 2 ч нет" in skipped


def test_meal_desired_exactly_at_window_start_is_placed() -> None:
    blocks, skipped = plan(first="11:00")
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    assert (cook["start_at"][11:16], cook["end_at"][11:16]) == ("11:00", "11:30")
    assert named(blocks, "Завтрак")["start_at"][11:16] == "11:30"
    assert not any(line.startswith("Завтрак") for line in skipped)


def test_meal_segment_ending_exactly_at_window_end_is_placed() -> None:
    frame = WEEKDAY._replace(dinner=time(23, 0))
    blocks, skipped = plan_day(frame, window(MON), [], [], None, True)
    dinner = named(blocks, "Ужин")
    assert (dinner["start_at"][11:16], dinner["end_at"][11:16]) == ("23:00", "00:00")
    assert not any(line.startswith("Ужин") for line in skipped)


def test_dinner_later_than_two_hours_is_skipped() -> None:
    busy = [(at(MON, "19:00"), at(MON, "21:05"))]
    blocks, skipped = plan(busy=busy)
    assert all(b["title"] != "Ужин" for b in blocks)
    assert any(line.startswith("Ужин") for line in skipped)


def training(day: date, clock: str, minutes: int = 60 + TRAINING_PAD_MIN) -> Training:
    return Training("Бег", at(day, clock), minutes, 7)


def test_training_block_has_workout_id_and_blocks_dinner() -> None:
    blocks, _ = plan(training=training(MON, "18:00"))
    run = named(blocks, "Бег")
    assert (run["kind"], run["start_at"][11:16], run["end_at"][11:16]) == (
        "training",
        "18:00",
        "19:15",
    )
    assert run["workout_id"] == 7
    cook = [b for b in blocks if b["title"] == "Готовка"][-1]
    shower = named(blocks, SHOWER)
    assert (shower["start_at"][11:16], shower["end_at"][11:16]) == ("19:15", "19:45")
    assert (cook["start_at"][11:16], cook["end_at"][11:16]) == ("19:45", "20:15")
    assert named(blocks, "Ужин")["start_at"][11:16] == "20:15"
    focus = [b for b in blocks if b["kind"] == "focus"]
    assert all(b["end_at"] <= run["start_at"] or b["start_at"] >= run["end_at"] for b in focus)


def test_training_in_the_evening_stays_inside_frame() -> None:
    blocks, skipped = plan(training=training(MON, "21:00"))
    run = named(blocks, "Бег")
    assert run["end_at"] <= at(MON, "24:00").isoformat(timespec="minutes")
    assert skipped == []


def test_training_over_busy_is_skipped_not_moved() -> None:
    blocks, skipped = plan(busy=[span(MON, "18:30", "19:00")], training=training(MON, "18:00"))
    assert all(b["kind"] != "training" for b in blocks)
    assert any("Тренировка" in line for line in skipped)


def test_training_going_past_end_of_day_is_skipped() -> None:
    blocks, skipped = plan(training=training(MON, "23:30"))
    assert all(b["kind"] != "training" for b in blocks)
    assert any("Тренировка" in line for line in skipped)


def test_training_beats_task_for_its_time() -> None:
    busy = [span(MON, "10:00", "18:00")]
    blocks, _ = plan(busy=busy, tasks=[Task("Т", 60, "work")], training=training(MON, "18:00"))
    assert named(blocks, "Бег")["start_at"][11:16] == "18:00"


def test_blocks_never_overlap_and_stay_inside_frame() -> None:
    rng = random.Random(13)
    for _ in range(50):
        busy: list[tuple[datetime, datetime]] = []
        for _ in range(rng.randint(0, 6)):
            start = at(MON, "08:00") + timedelta(minutes=rng.randrange(0, 17 * 12) * 5)
            busy.append((start, start + timedelta(minutes=rng.randrange(1, 30) * 5)))
        tasks = [Task(f"З{n}", rng.choice([30, 60, 90]), "work") for n in range(rng.randint(0, 3))]
        blocks, _ = plan(busy=busy, tasks=tasks)
        spans = [
            (datetime.fromisoformat(b["start_at"]), datetime.fromisoformat(b["end_at"]))
            for b in blocks
        ]
        lo, hi = window(MON)
        for first, last in spans:
            assert lo <= first < last <= hi
            assert all(last <= b0 or first >= b1 for b0, b1 in busy)
        for i, (first, last) in enumerate(spans):
            for other_first, other_last in spans[i + 1 :]:
                assert last <= other_first or first >= other_last


# --- П18: душ, рутина, буфер перед фокусом ---


def clock_span(block: dict[str, Any]) -> tuple[str, str, str]:
    return block["kind"], block["start_at"][11:16], block["end_at"][11:16]


def test_shower_follows_training_flush() -> None:
    busy = [span(MON, "07:00", "08:00")]
    blocks, skipped = plan(busy=busy, first="07:00", training=training(MON, "08:00", 60))
    assert clock_span(named(blocks, SHOWER)) == ("rest", "09:00", "09:30")
    assert not any(line.startswith(SHOWER) for line in skipped)


def test_no_task_stands_in_shower() -> None:
    busy = [span(MON, "07:00", "08:00")]
    blocks, _ = plan(
        busy=busy,
        tasks=[Task("А", 30, "work"), Task("Б", 30, "work")],
        first="07:00",
        training=training(MON, "08:00", 60),
    )
    shower = named(blocks, SHOWER)
    for task in (b for b in blocks if b["kind"] == "task"):
        assert task["end_at"] <= shower["start_at"] or task["start_at"] >= shower["end_at"]


def test_busy_after_training_gives_no_shower_and_reason() -> None:
    blocks, skipped = plan(
        busy=[span(MON, "09:00", "10:00")], first="07:00", training=training(MON, "08:00", 60)
    )
    assert all(b["title"] != SHOWER for b in blocks)
    assert any(line.startswith(SHOWER) for line in skipped)


def test_busy_after_training_shower_reason_names_start_time() -> None:
    _, skipped = plan(
        busy=[span(MON, "09:00", "10:00")], first="07:00", training=training(MON, "08:00", 60)
    )
    assert "Душ 09:00: время занято или вне рамки дня" in skipped


def test_morning_routine_right_after_breakfast_when_shower_takes_place_before_cooking() -> None:
    frame = WEEKDAY._replace(breakfast=time(9, 0))
    blocks, skipped = plan_day(
        frame, window(MON, "07:00"), [], [], training(MON, "07:00", 60), False
    )
    assert clock_span(named(blocks, SHOWER)) == ("rest", "08:00", "08:30")
    assert clock_span(named(blocks, MORNING_ROUTINE)) == ("rest", "10:00", "10:15")
    assert not any(line.startswith(MORNING_ROUTINE) for line in skipped)


def test_morning_routine_reason_when_place_after_breakfast_is_busy_too() -> None:
    frame = WEEKDAY._replace(breakfast=time(9, 0))
    _, skipped = plan_day(
        frame,
        window(MON, "07:00"),
        [span(MON, "10:00", "10:15")],
        [],
        training(MON, "07:00", 60),
        False,
    )
    assert any(line.startswith(MORNING_ROUTINE) for line in skipped)


def test_morning_routine_before_cooking_when_cooking_starts_fifteen_minutes_after_frame_start() -> (
    None
):
    frame = WEEKDAY._replace(breakfast=time(9, 45))
    blocks, skipped = plan_day(frame, window(MON, "09:00"), [], [], None, False)
    assert clock_span(named(blocks, MORNING_ROUTINE)) == ("rest", "09:00", "09:15")
    assert [b for b in blocks if b["title"] == "Готовка"][0]["start_at"][11:16] == "09:15"
    assert not any(line.startswith(MORNING_ROUTINE) for line in skipped)


def test_no_training_no_shower() -> None:
    blocks, skipped = plan()
    assert all(b["title"] != SHOWER for b in blocks)
    assert not any(line.startswith(SHOWER) for line in skipped)


def test_weekday_routines_flush_with_cooking_and_frame_end() -> None:
    frame = WEEKDAY._replace(breakfast=time(10, 0))
    blocks, skipped = plan_day(frame, window(MON, "09:00"), [], [], None, False)
    assert clock_span(named(blocks, MORNING_ROUTINE)) == ("rest", "09:15", "09:30")
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    assert (cook["start_at"][11:16], named(blocks, "Завтрак")["start_at"][11:16]) == (
        "09:30",
        "10:00",
    )
    assert clock_span(named(blocks, EVENING)) == ("rest", "23:45", "00:00")
    assert not any(line.startswith((MORNING_ROUTINE, EVENING)) for line in skipped)


def test_evening_routine_ends_at_day_end() -> None:
    blocks, _ = plan_day(WEEKDAY, span(MON, "10:00", "22:00"), [], [], None, False)
    assert clock_span(named(blocks, EVENING)) == ("rest", "21:45", "22:00")


@pytest.mark.parametrize("day", [SAT, SUN])
def test_weekend_has_routines_but_no_focus_and_no_prep(day: date) -> None:
    blocks, _ = plan(day, first="11:00")
    assert clock_span(named(blocks, MORNING_ROUTINE)) == ("rest", "11:15", "11:30")
    assert clock_span(named(blocks, EVENING)) == ("rest", "23:45", "00:00")
    assert all(b["kind"] != "focus" and b["title"] != PREP for b in blocks)


def test_each_focus_has_flush_fifteen_minute_prep() -> None:
    blocks, _ = plan()
    preps = [b for b in blocks if b["title"] == PREP]
    focus = [b for b in blocks if b["kind"] == "focus"]
    assert len(preps) == len(focus) == 2
    for prep, block in zip(preps, focus, strict=True):
        assert prep["kind"] == "rest"
        assert prep["end_at"] == block["start_at"]
        gap = datetime.fromisoformat(prep["end_at"]) - datetime.fromisoformat(prep["start_at"])
        assert gap == timedelta(minutes=15)


def test_routine_titles_and_lengths() -> None:
    blocks, _ = plan(first="07:00", training=training(MON, "08:00", 60))
    for title, minutes in ((SHOWER, 30), (MORNING_ROUTINE, 15), (EVENING, 15)):
        block = named(blocks, title)
        length = datetime.fromisoformat(block["end_at"]) - datetime.fromisoformat(block["start_at"])
        assert (block["kind"], length) == ("rest", timedelta(minutes=minutes))


def test_busy_morning_moves_morning_routine_after_breakfast() -> None:
    blocks, skipped = plan(busy=[span(MON, "10:00", "10:30")])
    routine = named(blocks, MORNING_ROUTINE)
    assert routine["start_at"][11:16] == "12:00"
    assert not any(line.startswith(MORNING_ROUTINE) for line in skipped)
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    assert cook["start_at"][11:16] == "10:30"
    assert named(blocks, "Завтрак")["start_at"][11:16] == "11:00"


def test_busy_end_of_day_gives_no_evening_routine_and_reason() -> None:
    blocks, skipped = plan(busy=[span(MON, "23:30", "24:00")])
    assert all(b["title"] != EVENING for b in blocks)
    assert any(line.startswith(EVENING) for line in skipped)


def test_routines_and_prep_are_not_overlapped_by_tasks() -> None:
    tasks = [Task(f"З{n}", 30, "work") for n in range(6)]
    blocks, _ = plan(tasks=tasks)
    fixed = [b for b in blocks if b["title"] in (MORNING_ROUTINE, EVENING, PREP)]
    for task in (b for b in blocks if b["kind"] == "task"):
        for block in fixed:
            assert task["end_at"] <= block["start_at"] or task["start_at"] >= block["end_at"]


# --- create_day_plan ---


def planned_workout(
    conn: sqlite3.Connection, day: date, secs: int | None = 3600, status: str = "approved"
) -> int:
    spec: dict[str, Any] = {"name": "Бег"}
    if secs is not None:
        spec["estimated_duration_secs"] = secs
    return add_planned_workout(
        conn,
        {
            "date": day.isoformat(),
            "sport": "run",
            "name": "Бег",
            "workout_json": spec,
            "status": status,
        },
    )


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM coach_events").fetchone()[0]


def make(conn: sqlite3.Connection, day: date = MON, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("now", NOW)
    return create_day_plan(conn, day, **kwargs)


def test_morning_routine_after_breakfast_when_cooking_starts_at_frame_start() -> None:
    day = MON
    blocks, skipped = plan_day(
        WEEKDAY._replace(breakfast=time(8, 30)),
        (datetime.combine(day, time(8, 0)), datetime.combine(day + timedelta(days=1), time.min)),
        [],
        [],
        None,
        False,
    )
    routine = next(b for b in blocks if b["title"] == "Утренняя рутина")
    assert (routine["start_at"], routine["end_at"]) == (f"{day}T09:30", f"{day}T09:45")
    assert not any(s.startswith("Утренняя рутина") for s in skipped)


def test_no_breakfast_gives_morning_routine_reason() -> None:
    day = MON
    _, skipped = plan_day(
        WEEKDAY,
        (datetime.combine(day, time(13, 0)), datetime.combine(day + timedelta(days=1), time.min)),
        [],
        [],
        None,
        False,
    )
    assert "Утренняя рутина: завтрака в плане нет" in skipped


def test_creates_drafts_with_kinds_and_categories(conn: sqlite3.Connection) -> None:
    planned_workout(conn, MON)
    result = make(
        conn, tasks=[{"title": "Отчёт", "minutes": 60, "category": "hobby"}], training_at="18:00"
    )
    assert result["date"] == MON.isoformat()
    stored = [get_event(conn, d["draft_id"]) for d in result["drafts"]]
    assert all(row is not None and row["status"] == "draft" for row in stored)
    kinds = {row["kind"] for row in stored if row}
    assert kinds == {"task", "meal", "rest", "focus", "training"}
    for row in stored:
        assert row is not None
        if row["title"] in ("Инбокс", "Перед фокусом"):
            expected = "work"
        elif row["title"] in ("Душ", "Утренняя рутина", "Вечерняя рутина"):
            expected = "personal"  # гигиена - не отдых в нагрузке (ревью П18)
        else:
            expected = {"task": "hobby", "rest": "rest"}.get(row["kind"])
        assert row["category"] == expected


def test_drafts_match_response_fields(conn: sqlite3.Connection) -> None:
    result = make(conn)
    for draft in result["drafts"]:
        row = get_event(conn, draft["draft_id"])
        assert row is not None
        assert (row["kind"], row["title"], row["category"]) == (
            draft["kind"],
            draft["title"],
            draft["category"],
        )
        assert row["start_at"][:16] == draft["start_at"]
        assert row["end_at"][:16] == draft["end_at"]


def test_response_has_skipped_and_busy(conn: sqlite3.Connection) -> None:
    calendar(conn, MON, meeting(MON, "12:00", "13:00"))
    result = make(conn)
    assert result["busy"] == 1
    assert isinstance(result["skipped"], list)


def test_drafts_do_not_cross_calendar_events(conn: sqlite3.Connection) -> None:
    calendar(conn, MON, meeting(MON, "12:00", "13:30"))
    result = make(conn, tasks=[{"title": "Т", "minutes": 120, "category": "work"}])
    for draft in result["drafts"]:
        assert draft["end_at"] <= f"{MON}T12:00" or draft["start_at"] >= f"{MON}T13:30"


def test_second_call_is_already_planned_and_adds_nothing(conn: sqlite3.Connection) -> None:
    first = make(conn)
    before = count(conn)
    second = make(conn)
    focus_meal = {d["draft_id"] for d in first["drafts"] if d["kind"] in ("focus", "meal")}
    assert set(second["already_planned"]) == focus_meal
    assert "drafts" not in second
    assert count(conn) == before


def test_cancelled_events_do_not_count_as_planned(conn: sqlite3.Connection) -> None:
    first = make(conn)
    conn.execute("UPDATE coach_events SET status = 'cancelled'")
    second = make(conn)
    assert len(second["drafts"]) == len(first["drafts"])


def test_cancelled_workout_is_not_placed(conn: sqlite3.Connection) -> None:
    planned_workout(conn, MON, status="cancelled")
    result = make(conn, training_at="18:00")
    assert all(d["kind"] != "training" for d in result["drafts"])
    assert result["skipped"]


def test_training_without_plan_is_skipped(conn: sqlite3.Connection) -> None:
    result = make(conn, training_at="18:00")
    assert all(d["kind"] != "training" for d in result["drafts"])
    assert result["skipped"]


def test_training_already_in_agenda_is_not_doubled(conn: sqlite3.Connection) -> None:
    wid = planned_workout(conn, MON)
    coach(conn, MON, "08:00", "09:00", kind="training", category=None, workout_id=wid)
    result = make(conn, training_at="18:00")
    assert all(d["kind"] != "training" for d in result["drafts"])
    assert result["skipped"]


def test_training_block_uses_duration_plus_pad(conn: sqlite3.Connection) -> None:
    planned_workout(conn, MON, secs=3600)
    result = make(conn, training_at="18:00")
    run = next(d for d in result["drafts"] if d["kind"] == "training")
    assert (run["start_at"], run["end_at"]) == (f"{MON}T18:00", f"{MON}T19:15")


def test_training_without_duration_is_sixty_plus_pad(conn: sqlite3.Connection) -> None:
    planned_workout(conn, MON, secs=None)
    result = make(conn, training_at="18:00")
    run = next(d for d in result["drafts"] if d["kind"] == "training")
    assert run["end_at"] == f"{MON}T19:15"


def test_task_category_defaults_to_work_on_weekday(conn: sqlite3.Connection) -> None:
    result = make(conn, tasks=[{"title": "Т", "minutes": 30}])
    assert next(d for d in result["drafts"] if d["title"] == "Т")["category"] == "work"


def test_task_category_defaults_to_personal_on_weekend(conn: sqlite3.Connection) -> None:
    result = make(conn, SAT, tasks=[{"title": "Т", "minutes": 30}])
    assert next(d for d in result["drafts"] if d["kind"] == "task")["category"] == "personal"


def test_weekday_frame_starts_with_breakfast_at_11(conn: sqlite3.Connection) -> None:
    drafts = make(conn)["drafts"]
    assert (drafts[0]["title"], drafts[0]["start_at"]) == (MORNING_ROUTINE, f"{MON}T10:15")
    assert (drafts[1]["title"], drafts[1]["start_at"]) == ("Готовка", f"{MON}T10:30")
    assert (drafts[2]["title"], drafts[2]["start_at"]) == ("Завтрак", f"{MON}T11:00")


@pytest.mark.parametrize("day", [SAT, SUN])
def test_weekend_frame_has_breakfast_at_12_and_no_focus(
    conn: sqlite3.Connection, day: date
) -> None:
    drafts = make(conn, day)["drafts"]
    assert (drafts[0]["title"], drafts[0]["start_at"]) == (MORNING_ROUTINE, f"{day}T11:15")
    assert (drafts[1]["title"], drafts[1]["start_at"]) == ("Готовка", f"{day}T11:30")
    assert (drafts[2]["title"], drafts[2]["start_at"]) == ("Завтрак", f"{day}T12:00")
    assert all(d["kind"] != "focus" for d in drafts)


def test_weekday_plan_has_ten_drafts_and_repeat_returns_all_ids(
    conn: sqlite3.Connection,
) -> None:
    first = make(conn)
    assert len(first["drafts"]) == 14
    second = make(conn)
    standing = {d["draft_id"] for d in first["drafts"] if d["kind"] in ("focus", "meal")}
    assert set(second["already_planned"]) == standing
    # 5 блоков еды (две готовки) и 2 фокуса; rest и «Инбокс» (task) не в PLAN_KINDS
    assert len(standing) == 7


def test_weekday_plan_through_create_day_plan_has_two_work_inboxes(
    conn: sqlite3.Connection,
) -> None:
    drafts = make(conn)["drafts"]
    found = [d for d in drafts if d["title"] == "Инбокс"]
    assert [(d["kind"], d["category"], d["start_at"], d["end_at"]) for d in found] == [
        ("task", "work", f"{MON}T12:00", f"{MON}T12:20"),
        ("task", "work", f"{MON}T16:15", f"{MON}T16:35"),
    ]
    stored = [get_event(conn, d["draft_id"]) for d in found]
    assert [(r["kind"], r["category"]) for r in stored if r] == [("task", "work")] * 2


def test_weekend_plan_through_create_day_plan_has_six_drafts_without_inbox(
    conn: sqlite3.Connection,
) -> None:
    drafts = make(conn, SAT)["drafts"]
    assert len(drafts) == 8
    assert all(d["title"] != "Инбокс" for d in drafts)


def put_day_off(conn: sqlite3.Connection, first: date, last: date) -> None:
    from ai_coach.store.day_off import add_day_off

    add_day_off(conn, first.isoformat(), last.isoformat(), "2026-11-01 09:00:00")


def titles_and_kinds(result: dict[str, Any]) -> list[tuple[str, str]]:
    return [(d["title"], d["kind"]) for d in result["drafts"]]


def test_weekday_without_period_has_inbox_focus_and_no_day_off_key(
    conn: sqlite3.Connection,
) -> None:
    result = make(conn)
    kinds = {d["kind"] for d in result["drafts"]}
    assert "focus" in kinds
    assert any(d["title"] == "Инбокс" for d in result["drafts"])
    assert "day_off" not in result
    assert all("Отпуск" not in line for line in result["skipped"])


def test_weekday_in_period_has_no_inbox_and_no_focus(conn: sqlite3.Connection) -> None:
    put_day_off(conn, MON, MON + timedelta(days=3))
    result = make(conn)
    assert all(d["title"] != "Инбокс" and d["kind"] != "focus" for d in result["drafts"])


def test_weekday_in_period_keeps_weekday_meal_times(conn: sqlite3.Connection) -> None:
    put_day_off(conn, MON, MON)
    drafts = make(conn)["drafts"]
    assert (drafts[0]["title"], drafts[0]["start_at"]) == (MORNING_ROUTINE, f"{MON}T10:15")
    assert (drafts[1]["title"], drafts[1]["start_at"]) == ("Готовка", f"{MON}T10:30")
    assert (drafts[2]["title"], drafts[2]["start_at"]) == ("Завтрак", f"{MON}T11:00")
    cooks = [d["start_at"] for d in drafts if d["title"] == "Готовка"]
    assert cooks == [f"{MON}T10:30", f"{MON}T19:00"]


def test_weekday_in_period_answer_has_day_off_and_note(conn: sqlite3.Connection) -> None:
    put_day_off(conn, MON, MON)
    result = make(conn)
    assert result["day_off"] is True
    assert "Отпуск: инбокса и фокуса нет." in result["skipped"]


def test_weekday_in_period_task_defaults_to_personal(conn: sqlite3.Connection) -> None:
    put_day_off(conn, MON, MON)
    result = make(conn, tasks=[{"title": "Т", "minutes": 30}])
    assert next(d for d in result["drafts"] if d["title"] == "Т")["category"] == "personal"


def test_weekday_in_period_explicit_task_category_is_kept(conn: sqlite3.Connection) -> None:
    put_day_off(conn, MON, MON)
    result = make(conn, tasks=[{"title": "Т", "minutes": 30, "category": "work"}])
    assert next(d for d in result["drafts"] if d["title"] == "Т")["category"] == "work"


def test_day_off_true_without_period_is_same_as_period(conn: sqlite3.Connection) -> None:
    result = make(conn, day_off=True)
    assert result["day_off"] is True
    assert "Отпуск: инбокса и фокуса нет." in result["skipped"]
    assert all(d["title"] != "Инбокс" and d["kind"] != "focus" for d in result["drafts"])


def test_day_off_true_matches_period_drafts(conn: sqlite3.Connection) -> None:
    by_flag = titles_and_kinds(make(conn, day_off=True))
    conn.execute("DELETE FROM coach_events")
    put_day_off(conn, MON, MON)
    assert titles_and_kinds(make(conn)) == by_flag


def test_day_off_false_in_period_is_regular_weekday(conn: sqlite3.Connection) -> None:
    put_day_off(conn, MON, MON + timedelta(days=3))
    result = make(conn, day_off=False, tasks=[{"title": "Т", "minutes": 30}])
    assert "day_off" not in result
    assert any(d["title"] == "Инбокс" for d in result["drafts"])
    assert any(d["kind"] == "focus" for d in result["drafts"])
    assert next(d for d in result["drafts"] if d["title"] == "Т")["category"] == "work"
    assert all("Отпуск" not in line for line in result["skipped"])


def test_day_off_false_on_saturday_is_working_day(conn: sqlite3.Connection) -> None:
    result = make(conn, SAT, day_off=False, tasks=[{"title": "Т", "minutes": 30}])
    assert any(d["title"] == "Инбокс" for d in result["drafts"])
    assert any(d["kind"] == "focus" for d in result["drafts"])
    assert next(d for d in result["drafts"] if d["title"] == "Т")["category"] == "work"


def test_saturday_in_period_is_regular_saturday(conn: sqlite3.Connection) -> None:
    plain = make(conn, SAT)
    conn.execute("DELETE FROM coach_events")
    put_day_off(conn, SAT - timedelta(days=5), SAT + timedelta(days=2))
    result = make(conn, SAT)
    assert "day_off" not in result
    assert result["skipped"] == plain["skipped"]
    assert titles_and_kinds(result) == titles_and_kinds(plain)
    assert [d["start_at"] for d in result["drafts"]] == [d["start_at"] for d in plain["drafts"]]


def test_saturday_with_day_off_true_has_no_day_off_note(conn: sqlite3.Connection) -> None:
    result = make(conn, SAT, day_off=True)
    assert "day_off" not in result
    assert all("Отпуск" not in line for line in result["skipped"])


def test_day_after_period_is_regular_weekday(conn: sqlite3.Connection) -> None:
    put_day_off(conn, MON - timedelta(days=3), MON - timedelta(days=1))
    assert "day_off" not in make(conn)


def test_task_named_inbox_is_not_deduplicated_by_title(conn: sqlite3.Connection) -> None:
    drafts = make(conn, tasks=[{"title": "Инбокс", "minutes": 20, "category": "work"}])["drafts"]
    assert len([d for d in drafts if d["title"] == "Инбокс"]) == 3


def test_weekend_tasks_start_not_before_11(conn: sqlite3.Connection) -> None:
    drafts = make(conn, SAT, tasks=[{"title": "Т", "minutes": 30}])["drafts"]
    assert min(d["start_at"] for d in drafts) >= f"{SAT}T11:00"


def test_day_start_overrides_frame(conn: sqlite3.Connection) -> None:
    drafts = make(conn, day_start="12:00", tasks=[{"title": "Т", "minutes": 30}])["drafts"]
    assert min(d["start_at"] for d in drafts) >= f"{MON}T12:00"


def test_day_end_zero_equals_default(conn: sqlite3.Connection) -> None:
    default = make(conn)["drafts"]
    conn.execute("DELETE FROM coach_events")
    explicit = make(conn, day_end="00:00")["drafts"]
    assert [(d["kind"], d["start_at"], d["end_at"]) for d in explicit] == [
        (d["kind"], d["start_at"], d["end_at"]) for d in default
    ]


def test_day_end_limits_blocks(conn: sqlite3.Connection) -> None:
    drafts = make(conn, day_end="22:00", tasks=[{"title": "Т", "minutes": 30}])["drafts"]
    assert drafts and all(d["end_at"] <= f"{MON}T22:00" for d in drafts)


@pytest.mark.parametrize("start,end", [("12:00", "12:00"), ("12:00", "11:00")])
def test_day_end_not_after_day_start_is_error(
    conn: sqlite3.Connection, start: str, end: str
) -> None:
    with pytest.raises(AgendaError):
        make(conn, day_start=start, day_end=end)
    assert count(conn) == 0


def test_day_start_with_midnight_end_is_ok(conn: sqlite3.Connection) -> None:
    assert make(conn, day_start="12:00", day_end="00:00")["drafts"]


@pytest.mark.parametrize(
    "name", ["day_start", "day_end", "training_at", "breakfast_at", "snack_at", "dinner_at"]
)
@pytest.mark.parametrize("value", ["9:00", "20", "25:00", "ab:cd", "10:00:00"])
def test_bad_clock_is_error(conn: sqlite3.Connection, name: str, value: str) -> None:
    with pytest.raises(AgendaError):
        make(conn, MON, **{name: value})
    assert count(conn) == 0


def test_meal_times_can_be_overridden(conn: sqlite3.Connection) -> None:
    drafts = make(conn, breakfast_at="12:00", snack_at="16:00", dinner_at="20:00")["drafts"]
    by_title = {d["title"]: d for d in drafts}
    assert (by_title["Ужин"]["start_at"], by_title["Ужин"]["end_at"]) == (
        f"{MON}T20:00",
        f"{MON}T21:00",
    )
    assert (by_title["Перекус"]["start_at"], by_title["Перекус"]["end_at"]) == (
        f"{MON}T16:00",
        f"{MON}T16:15",
    )
    assert by_title["Завтрак"]["start_at"] == f"{MON}T12:00"
    cooks = [d["start_at"] for d in drafts if d["title"] == "Готовка"]
    assert cooks == [f"{MON}T11:30", f"{MON}T19:30"]


def test_today_blocks_start_not_before_now_rounded_up(conn: sqlite3.Connection) -> None:
    now = datetime(2026, 11, 2, 12, 7)
    drafts = make(conn, MON, now=now, tasks=[{"title": "Т", "minutes": 30}])["drafts"]
    assert drafts and min(d["start_at"] for d in drafts) >= f"{MON}T12:10"
    assert all(d["title"] != "Завтрак" for d in drafts)


def test_today_evening_has_only_tasks_and_training(conn: sqlite3.Connection) -> None:
    planned_workout(conn, MON)
    now = datetime(2026, 11, 2, 20, 30)
    result = make(
        conn,
        now=now,
        tasks=[{"title": "Т", "minutes": 30, "category": "work"}],
        training_at="21:00",
    )
    assert {d["kind"] for d in result["drafts"]} == {"task", "training", "rest"}
    assert {d["title"] for d in result["drafts"] if d["kind"] == "rest"} == {SHOWER, EVENING}
    assert min(d["start_at"] for d in result["drafts"]) >= f"{MON}T20:30"


def test_block_ending_at_midnight_is_stored_and_visible(conn: sqlite3.Connection) -> None:
    planned_workout(conn, MON)
    result = make(conn, training_at="22:45")
    run = next(d for d in result["drafts"] if d["kind"] == "training")
    assert run["end_at"] == f"{MON + timedelta(days=1)}T00:00"
    row = get_event(conn, run["draft_id"])
    assert row is not None and row["date"] == MON.isoformat()
    assert run["draft_id"] in [e["id"] for e in agenda_rows(conn, MON.isoformat(), MON.isoformat())]


def test_past_date_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        make(conn, date(2026, 10, 31))
    assert count(conn) == 0


def test_today_is_allowed_and_15_days_ahead_is_error(conn: sqlite3.Connection) -> None:
    make(conn, NOW.date())
    with pytest.raises(AgendaError):
        make(conn, NOW.date() + timedelta(days=15))


def test_14_days_ahead_is_allowed(conn: sqlite3.Connection) -> None:
    assert make(conn, NOW.date() + timedelta(days=14))["drafts"]


@pytest.mark.parametrize(
    "task",
    [
        {"title": "Т", "minutes": 0},
        {"title": "Т", "minutes": -5},
        {"title": "Т", "minutes": "30"},
        {"title": "Т"},
        {"minutes": 30},
        {"title": "  ", "minutes": 30},
    ],
)
def test_bad_task_is_error(conn: sqlite3.Connection, task: dict[str, Any]) -> None:
    with pytest.raises(AgendaError):
        make(conn, tasks=[task])
    assert count(conn) == 0


def test_broken_block_leaves_no_drafts(conn: sqlite3.Connection) -> None:
    tasks = [
        {"title": "А", "minutes": 30, "category": "work"},
        {"title": "Б", "minutes": 30, "category": "work"},
        {"title": "В", "minutes": 30, "category": "ignore"},
    ]
    with pytest.raises(AgendaError):
        make(conn, tasks=tasks)
    assert count(conn) == 0


def test_evening_repeat_does_not_double_tasks(conn: sqlite3.Connection) -> None:
    now = datetime(2026, 11, 2, 20, 30)
    tasks = [{"title": "Отчёт", "minutes": 60, "category": "work"}]
    first = make(conn, now=now, tasks=tasks)
    assert [d["title"] for d in first["drafts"] if d["title"] not in ("Инбокс", EVENING)] == [
        "Отчёт"
    ]
    again = make(conn, now=now, tasks=[{"title": "  отчёт ", "minutes": 60, "category": "work"}])
    assert [d for d in again["drafts"] if d["title"].lower() == "отчёт"] == []
    assert any("уже стоит" in line for line in again["skipped"])
    rows = conn.execute("SELECT COUNT(*) FROM coach_events WHERE title = 'Отчёт'").fetchone()
    assert rows[0] == 1


def test_evening_repeat_places_task_with_other_title(conn: sqlite3.Connection) -> None:
    now = datetime(2026, 11, 2, 20, 30)
    make(conn, now=now, tasks=[{"title": "Отчёт", "minutes": 60, "category": "work"}])
    again = make(conn, now=now, tasks=[{"title": "Письмо", "minutes": 30, "category": "work"}])
    assert "Письмо" in [d["title"] for d in again["drafts"]]
    assert not any("уже стоит" in s for s in again["skipped"] if not s.startswith("Инбокс"))
    assert all(
        "раньше начала дня" in line
        or line == "Инбокс: уже стоит в agenda"
        or line.startswith(EVENING)
        or line == "Утренняя рутина: завтрака в плане нет"
        for line in again["skipped"]
    )


def test_evening_repeat_does_not_add_second_inbox(conn: sqlite3.Connection) -> None:
    now = datetime(2026, 11, 2, 20, 30)
    make(conn, now=now)
    again = make(conn, now=now, tasks=[{"title": "Письмо", "minutes": 30, "category": "work"}])
    assert "Инбокс: уже стоит в agenda" in again["skipped"]
    assert [d for d in again["drafts"] if d["title"] == "Инбокс"] == []
    rows = conn.execute("SELECT COUNT(*) FROM coach_events WHERE title = 'Инбокс'").fetchone()
    assert rows[0] == 1


def test_weekday_without_standing_inbox_has_no_inbox_standing_line(
    conn: sqlite3.Connection,
) -> None:
    result = make(conn)
    assert "Инбокс: уже стоит в agenda" not in result["skipped"]


def test_day_off_with_standing_inbox_has_no_inbox_standing_line(
    conn: sqlite3.Connection,
) -> None:
    coach(conn, MON, "09:00", "09:20", kind="task", title="Инбокс", category="work")
    result = make(conn, day_off=True)
    assert result["skipped"] == ["Отпуск: инбокса и фокуса нет."]


def test_task_standing_from_morning_is_not_doubled(conn: sqlite3.Connection) -> None:
    coach(conn, MON, "09:00", "10:00", kind="task", title="Отчёт", category="work")
    result = make(conn, tasks=[{"title": "Отчёт", "minutes": 60, "category": "work"}])
    assert all(d["title"] != "Отчёт" for d in result["drafts"])
    assert any("уже стоит" in line for line in result["skipped"])


def test_frames_match_numbers_from_user() -> None:
    assert (WEEKDAY.start.hour, WEEKDAY.breakfast.hour, WEEKDAY.dinner.hour) == (10, 11, 19)
    assert (WEEKEND.start.hour, WEEKEND.breakfast.hour, WEEKEND.dinner.hour) == (11, 12, 19)
    assert (WEEKDAY.snack.hour, WEEKDAY.snack.minute) == (15, 30)
    assert (WEEKEND.snack.hour, WEEKEND.snack.minute) == (16, 0)


# --- сон: plan_day(focus_until, focus_max) ---


def focus_ends(blocks: list[dict[str, Any]]) -> list[str]:
    return [b["end_at"][11:16] for b in blocks if b["kind"] == "focus"]


def test_plan_day_focus_max_one_gives_one_focus_block() -> None:
    blocks, _ = plan_day(WEEKDAY, window(MON), [], [], None, False, focus_max=1)
    assert len(focus_ends(blocks)) == 1


def test_plan_day_focus_until_cuts_late_blocks() -> None:
    blocks, _ = plan_day(WEEKDAY, window(MON), [], [], None, False, focus_until=time(15, 0))
    ends = focus_ends(blocks)
    assert ends
    assert all(end <= "15:00" for end in ends)


# --- сон: create_day_plan ---

TODAY = MON
TUE = MON + timedelta(days=1)
MORNING = datetime(2026, 11, 2, 9, 0)


def put_night(
    conn: sqlite3.Connection,
    day: date,
    hours: float,
    wake: str | None = None,
    pulse: tuple[float, float] | None = None,
) -> None:
    """pulse - (пульс покоя, HRV за ночь) для сигнала болезни."""
    sleep: dict[str, Any] = {}
    if wake is not None:
        moment = datetime.fromisoformat(f"{day.isoformat()}T{wake}:00").replace(tzinfo=UTC)
        sleep["dailySleepDTO"] = {"sleepEndTimestampLocal": int(moment.timestamp() * 1000)}
    if pulse is not None:
        sleep["restingHeartRate"] = pulse[0]
    upsert_daily_metrics(
        conn,
        {
            "date": day.isoformat(),
            "sleep_seconds": int(hours * 3600),
            "hrv_last_night": None if pulse is None else pulse[1],
            "raw_json": {"sleep": sleep},
        },
    )


def nights_before_today(conn: sqlite3.Connection, recent_hours: float = 7) -> None:
    """24 ночи перед TODAY: 17 по 7 ч и 7 последних по recent_hours (медиана остаётся 7)."""
    for number in range(1, 25):
        hours = recent_hours if number <= 7 else 7
        put_night(conn, TODAY - timedelta(days=number), hours)


def short_night_today(conn: sqlite3.Connection, wake: str = "07:10") -> None:
    nights_before_today(conn)
    put_night(conn, TODAY, 5, wake)


def focus_blocks(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [d for d in result["drafts"] if d["kind"] == "focus"]


def test_no_sleep_rows_three_focus_and_no_sleep_reason(conn: sqlite3.Connection) -> None:
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX
    assert not [s for s in result["skipped"] if "короткая ночь" in s or "долг сна" in s]


def test_short_night_today_gives_two_focus_blocks_with_reason(conn: sqlite3.Connection) -> None:
    short_night_today(conn)
    result = make(conn, MON, now=MORNING)
    focus = focus_blocks(result)
    assert len(focus) == FOCUS_MAX - 1
    assert max(d["end_at"] for d in focus) <= f"{MON.isoformat()}T19:00"
    reasons = [s for s in result["skipped"] if "короткая ночь" in s]
    assert len(reasons) == 1
    assert "5.0 ч против нормы 7.0" in reasons[0]


def test_normal_night_today_keeps_three_blocks(conn: sqlite3.Connection) -> None:
    nights_before_today(conn)
    put_night(conn, TODAY, 7, "07:10")
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX


def test_response_keys_unchanged_with_sleep_signal(conn: sqlite3.Connection) -> None:
    short_night_today(conn)
    assert set(make(conn, MON, now=MORNING)) == {"date", "drafts", "skipped", "busy"}


def late_focus_after_meeting(
    conn: sqlite3.Connection, until: str = "16:30"
) -> list[dict[str, Any]]:
    calendar(conn, MON, meeting(MON, "11:00", until))
    return focus_blocks(make(conn, MON, now=MORNING))


def test_caution_at_1900_does_not_cut_focus(conn: sqlite3.Connection) -> None:
    short_night_today(conn, wake="03:00")
    focus = late_focus_after_meeting(conn)
    assert [(d["start_at"][11:16], d["end_at"][11:16]) for d in focus] == [("17:50", "18:50")]


def test_caution_at_1800_drops_focus_ending_after_it(conn: sqlite3.Connection) -> None:
    short_night_today(conn, wake="02:00")
    assert late_focus_after_meeting(conn) == []


def test_focus_until_1700_leaves_only_morning_block_of_two() -> None:
    blocks, _ = plan_day(
        WEEKDAY, window(MON), [], [], None, False, focus_until=time(17, 0), focus_max=2
    )
    assert focus_spans(blocks) == [("12:35", "13:35")]


def test_caution_at_1800_keeps_focus_ending_before_it(conn: sqlite3.Connection) -> None:
    short_night_today(conn, wake="02:00")
    focus = late_focus_after_meeting(conn, until="15:30")
    assert focus
    assert all(d["end_at"] <= f"{MON.isoformat()}T18:00" for d in focus)


def test_caution_on_next_date_does_not_become_limit(conn: sqlite3.Connection) -> None:
    short_night_today(conn, wake="09:30")
    assert late_focus_after_meeting(conn)


def test_tomorrow_with_sleep_debt_gives_two_blocks_without_hour_limit(
    conn: sqlite3.Connection,
) -> None:
    nights_before_today(conn, recent_hours=6)
    put_night(conn, TODAY, 6, "07:10")
    result = make(conn, TUE, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX - 1
    assert [s for s in result["skipped"] if "долг сна" in s]


def test_tomorrow_focus_may_end_after_todays_caution_from(conn: sqlite3.Connection) -> None:
    nights_before_today(conn, recent_hours=6)
    put_night(conn, TODAY, 6, "02:00")  # caution_from сегодня 18:00
    calendar(conn, TUE, meeting(TUE, "11:00", "16:30"))
    focus = focus_blocks(make(conn, TUE, now=MORNING))
    assert focus
    assert max(d["end_at"] for d in focus) > f"{TUE.isoformat()}T18:00"


def test_tomorrow_with_only_short_night_keeps_three_blocks(conn: sqlite3.Connection) -> None:
    short_night_today(conn)
    result = make(conn, TUE, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX
    assert not [s for s in result["skipped"] if "ночь" in s]


# --- болезнь: illness_risk и фокус ---

ILLNESS_REASON = "возможно, заболеваешь"


def illness_nights(
    conn: sqlite3.Connection,
    out_days: int = 2,
    tonight: float = 7,
    wake: str = "07:10",
) -> None:
    """28 ночей по 7 ч с пульсом 50 и HRV 60 (в одной - 60 и 70), затем out_days последних дней
    TODAY вне коридора (пульс 90, HRV 10); ночь TODAY - tonight ч."""
    for number in range(28, out_days - 1, -1):
        outlier = number == 20
        pulse = (60, 70) if outlier else (50, 60)
        put_night(conn, TODAY - timedelta(days=number), 7, pulse=pulse)
    for number in range(out_days - 1, 0, -1):
        put_night(conn, TODAY - timedelta(days=number), 7, pulse=(90, 10))
    put_night(conn, TODAY, tonight, wake, pulse=(90, 10) if out_days else (50, 60))


def test_illness_today_gives_two_focus_blocks_with_reason(conn: sqlite3.Connection) -> None:
    illness_nights(conn)
    result = make(conn, MON, now=MORNING)
    focus = focus_blocks(result)
    assert len(focus) == FOCUS_MAX - 1
    assert max(d["end_at"] for d in focus) <= f"{MON.isoformat()}T{FOCUS_UNTIL:%H:%M}"
    reasons = [s for s in result["skipped"] if ILLNESS_REASON in s]
    assert len(reasons) == 1
    assert "пульс покоя 90" in reasons[0]
    assert "HRV 10" in reasons[0]


def test_illness_reason_says_rhr_or_hrv_out_of_corridor(conn: sqlite3.Connection) -> None:
    illness_nights(conn)
    result = make(conn, MON, now=MORNING)
    reasons = [s for s in result["skipped"] if ILLNESS_REASON in s]
    assert len(reasons) == 1
    assert "пульс покоя 90 или HRV 10 вне коридора" in reasons[0]


def test_illness_tomorrow_gives_two_focus_blocks_with_reason(conn: sqlite3.Connection) -> None:
    illness_nights(conn)
    result = make(conn, TUE, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX - 1
    assert [s for s in result["skipped"] if ILLNESS_REASON in s]


def test_one_day_out_of_corridor_keeps_three_blocks(conn: sqlite3.Connection) -> None:
    illness_nights(conn, out_days=1)
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX
    assert not [s for s in result["skipped"] if ILLNESS_REASON in s]


def test_first_out_day_weak_signal_keeps_limits_and_gives_no_reason(
    conn: sqlite3.Connection,
) -> None:
    illness_nights(conn, out_days=1)
    got = sleep_limits(conn, TODAY, TODAY, time(19, 0), FOCUS_MAX)
    assert got == (time(19, 0), FOCUS_MAX, [])


def test_rest_after_illness_keeps_sleep_limits_unchanged(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import add_wellbeing

    illness_nights(conn, out_days=0)
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    add_wellbeing(
        conn,
        {"date": yesterday, "logged_at": f"{yesterday} 09:00:00", "score": 2, "text": "озноб"},
    )
    got = sleep_limits(conn, TODAY, TODAY, time(19, 0), FOCUS_MAX)
    assert got == (time(19, 0), FOCUS_MAX, [])


def test_short_night_and_illness_give_two_blocks_not_one(conn: sqlite3.Connection) -> None:
    illness_nights(conn, tonight=5)
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX - 1
    assert [s for s in result["skipped"] if "короткая ночь" in s]
    assert not [s for s in result["skipped"] if ILLNESS_REASON in s]


def test_illness_alone_does_not_apply_caution_from(conn: sqlite3.Connection) -> None:
    illness_nights(conn, wake="02:00")  # ночь 7 ч: caution_from 18:00 есть, сигналов сна нет
    until, blocks, reasons = sleep_limits(conn, TODAY, TODAY, time(19, 0), FOCUS_MAX)
    assert (until, blocks) == (time(19, 0), FOCUS_MAX - 1)
    assert len(reasons) == 1
    assert ILLNESS_REASON in reasons[0]


def test_illness_alone_keeps_focus_ending_after_caution_from(conn: sqlite3.Connection) -> None:
    illness_nights(conn, wake="02:00")
    assert late_focus_after_meeting(conn)


def test_illness_day_after_tomorrow_is_untouched(conn: sqlite3.Connection) -> None:
    illness_nights(conn)
    day = TODAY + timedelta(days=2)
    assert sleep_limits(conn, day, TODAY, time(19, 0), 3) == (time(19, 0), 3, [])


def test_illness_on_saturday_is_untouched(conn: sqlite3.Connection) -> None:
    for number in range(28, 0, -1):
        put_night(conn, SAT - timedelta(days=number), 7, pulse=(50, 60))
    put_night(conn, SAT - timedelta(days=1), 7, pulse=(90, 10))
    put_night(conn, SAT, 7, "07:10", pulse=(90, 10))
    assert sleep_limits(conn, SAT, SAT, time(19, 0), 3) == (time(19, 0), 3, [])


# --- WHO-5: who5_low и фокус ---

WHO5_REASON = "режим щажения (WHO-5 28 из 100"


def put_who5(conn: sqlite3.Connection, day: date, score: int = 28) -> None:
    """Замер WHO-5 с баллом score (кратен 4, не больше 100): ответы раскладываются по пяти."""
    total = score // 4
    items = [min(5, max(0, total - 5 * n)) for n in range(5)]
    add_who5(
        conn,
        {
            "date": day.isoformat(),
            "logged_at": f"{day.isoformat()} 09:00:00",
            **{f"q{n}": value for n, value in enumerate(items, 1)},
            "score": score,
        },
    )


def normal_sleep_today(conn: sqlite3.Connection) -> None:
    """Ночь 7 ч, подъём «02:00»: caution_from 18:00 есть, сигналов сна нет."""
    nights_before_today(conn)
    put_night(conn, TODAY, 7, "02:00")


def test_who5_low_today_gives_two_focus_blocks_with_reason(conn: sqlite3.Connection) -> None:
    normal_sleep_today(conn)
    put_who5(conn, TODAY - timedelta(days=1))
    result = make(conn, MON, now=MORNING)
    focus = focus_blocks(result)
    assert len(focus) == FOCUS_MAX - 1
    assert [s for s in result["skipped"] if WHO5_REASON in s]


def test_who5_low_does_not_apply_caution_from(conn: sqlite3.Connection) -> None:
    normal_sleep_today(conn)
    put_who5(conn, TODAY - timedelta(days=1))
    until, blocks, reasons = sleep_limits(conn, TODAY, TODAY, FOCUS_UNTIL, FOCUS_MAX)
    assert (until, blocks) == (FOCUS_UNTIL, FOCUS_MAX - 1)
    assert len(reasons) == 1
    assert WHO5_REASON in reasons[0]


def test_who5_low_tomorrow_gives_two_focus_blocks_with_reason(conn: sqlite3.Connection) -> None:
    normal_sleep_today(conn)
    put_who5(conn, TODAY - timedelta(days=1))
    result = make(conn, TUE, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX - 1
    assert [s for s in result["skipped"] if WHO5_REASON in s]


def test_who5_low_15_days_ago_keeps_all_focus_blocks(conn: sqlite3.Connection) -> None:
    normal_sleep_today(conn)
    put_who5(conn, TODAY - timedelta(days=15))
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX
    assert not [s for s in result["skipped"] if "щажения" in s]


def test_who5_reduced_does_not_change_focus(conn: sqlite3.Connection) -> None:
    normal_sleep_today(conn)
    put_who5(conn, TODAY - timedelta(days=1), 44)
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX
    assert not [s for s in result["skipped"] if "щажения" in s]


def test_short_night_and_who5_low_give_one_minus_with_sleep_reason(
    conn: sqlite3.Connection,
) -> None:
    short_night_today(conn)
    put_who5(conn, TODAY - timedelta(days=1))
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX - 1
    assert [s for s in result["skipped"] if "короткая ночь" in s]
    assert not [s for s in result["skipped"] if "щажения" in s]


def test_illness_and_who5_low_give_one_minus_with_illness_reason(
    conn: sqlite3.Connection,
) -> None:
    illness_nights(conn)
    put_who5(conn, TODAY - timedelta(days=1))
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX - 1
    assert [s for s in result["skipped"] if ILLNESS_REASON in s]
    assert not [s for s in result["skipped"] if "щажения" in s]


def test_who5_low_on_saturday_is_untouched(conn: sqlite3.Connection) -> None:
    put_who5(conn, SAT - timedelta(days=1))
    assert sleep_limits(conn, SAT, SAT, time(19, 0), 3) == (time(19, 0), 3, [])


def test_who5_low_on_sunday_is_untouched(conn: sqlite3.Connection) -> None:
    put_who5(conn, SUN - timedelta(days=1))
    assert sleep_limits(conn, SUN, SUN, time(19, 0), 3) == (time(19, 0), 3, [])


def test_who5_low_day_after_tomorrow_is_untouched(conn: sqlite3.Connection) -> None:
    put_who5(conn, TODAY - timedelta(days=1))
    day = TODAY + timedelta(days=2)
    assert sleep_limits(conn, day, TODAY, time(19, 0), 3) == (time(19, 0), 3, [])


# --- сон: sleep_limits и фокус (мутанты) ---


def test_sleep_limits_reason_debt_14_names_14_nights(conn: sqlite3.Connection) -> None:
    for number in range(1, 25):
        put_night(conn, TODAY - timedelta(days=number), 6 if 7 < number <= 14 else 7)
    put_night(conn, TODAY, 7, "07:10")  # долг за 7 ночей 0, за 14 - 6
    reasons = sleep_limits(conn, TODAY, TODAY, time(19, 0), 3)[2]
    assert reasons == ["фокус: блоков меньше - долг сна 6.0 ч за 14 ночей"]


def test_sleep_limits_reason_debt_7_names_7_nights(conn: sqlite3.Connection) -> None:
    nights_before_today(conn, recent_hours=6)
    put_night(conn, TODAY, 6, "07:10")  # 7 ночей по 6 ч при норме 7 - долг 7
    reasons = sleep_limits(conn, TUE, TODAY, time(19, 0), 3)[2]
    assert reasons == ["фокус: блоков меньше - долг сна 7.0 ч за 7 ночей"]


def only_ref_debt_nights(conn: sqlite3.Connection) -> None:
    """Н54: 30 ночей по 6 ч, последняя - TODAY: норма 6, долг 0, долг против 7 ч - 7."""
    for number in range(1, 30):
        put_night(conn, TODAY - timedelta(days=number), 6)
    put_night(conn, TODAY, 6, "07:10")


def test_sleep_limits_only_ref_debt_today_is_untouched(conn: sqlite3.Connection) -> None:
    only_ref_debt_nights(conn)
    assert sleep_limits(conn, TODAY, TODAY, time(19, 0), 3) == (time(19, 0), 3, [])


def test_sleep_limits_only_ref_debt_tomorrow_is_untouched(conn: sqlite3.Connection) -> None:
    only_ref_debt_nights(conn)
    assert sleep_limits(conn, TUE, TODAY, time(19, 0), 3) == (time(19, 0), 3, [])


def test_sleep_limits_debt_with_ref_debt_cuts_one_block_with_debt_reason(
    conn: sqlite3.Connection,
) -> None:
    for number in range(1, 25):
        put_night(conn, TODAY - timedelta(days=number), 5 if number <= 7 else 6.5)
    put_night(conn, TODAY, 5, "07:10")  # норма 6.5: долг 10.5 ч, долг против 7 ч - 14 ч
    _, blocks, reasons = sleep_limits(conn, TUE, TODAY, time(19, 0), 3)
    assert blocks == 2
    assert reasons == ["фокус: блоков меньше - долг сна 10.5 ч за 7 ночей"]


def test_plan_day_with_only_ref_debt_keeps_all_focus_blocks(conn: sqlite3.Connection) -> None:
    only_ref_debt_nights(conn)
    result = make(conn, MON, now=MORNING)
    assert len(focus_blocks(result)) == FOCUS_MAX
    assert not [s for s in result["skipped"] if "долг сна" in s]


def test_sleep_limits_saturday_today_is_untouched(conn: sqlite3.Connection) -> None:
    for number in range(1, 25):
        put_night(conn, SAT - timedelta(days=number), 7)
    put_night(conn, SAT, 5, "07:10")
    assert sleep_limits(conn, SAT, SAT, time(19, 0), 3) == (time(19, 0), 3, [])


def test_sleep_limits_day_after_tomorrow_is_untouched(conn: sqlite3.Connection) -> None:
    nights_before_today(conn, recent_hours=6)
    put_night(conn, TODAY, 6, "07:10")
    day = TODAY + timedelta(days=2)
    assert sleep_limits(conn, day, TODAY, time(19, 0), 3) == (time(19, 0), 3, [])


def test_focus_blocks_are_titled_focus() -> None:
    blocks, _ = plan_day(WEEKDAY, window(MON), [], [], None, False)
    assert {b["title"] for b in blocks if b["kind"] == "focus"} == {"Фокус"}


def test_focus_fits_window_of_exactly_focus_min() -> None:
    blocks, _ = plan_day(
        WEEKDAY, window(MON, "12:00"), [], [], None, False, focus_until=time(13, 35)
    )
    assert [(b["start_at"][11:16], b["end_at"][11:16]) for b in blocks if b["kind"] == "focus"] == [
        ("12:35", "13:35")
    ]


def test_focus_with_prep_does_not_fit_when_limit_cuts_prep_segment() -> None:
    blocks, _ = plan_day(
        WEEKDAY, window(MON, "12:00"), [], [], None, False, focus_until=time(13, 30)
    )
    assert focus_spans(blocks) == []
    assert all(b["title"] != PREP for b in blocks)


def test_task_does_not_shift_breakfast() -> None:
    blocks, _ = plan(tasks=[Task("Долгая", 90, "work")])
    cook = [b for b in blocks if b["title"] == "Готовка"][0]
    assert (cook["start_at"][11:16], cook["end_at"][11:16]) == ("10:30", "11:00")
    assert named(blocks, "Завтрак")["start_at"][11:16] == "11:00"
    task = named(blocks, "Долгая")
    assert task["start_at"][11:16] >= "12:00"


def test_hour_task_stays_out_of_breakfast_hour() -> None:
    blocks, _ = plan(tasks=[Task("Час", 60, "work")])
    assert named(blocks, "Завтрак")["start_at"][11:16] == "11:00"
    task = named(blocks, "Час")
    assert task["end_at"][11:16] <= "10:30" or task["start_at"][11:16] >= "12:00"


def test_early_breakfast_keeps_time_and_task_goes_after(conn: sqlite3.Connection) -> None:
    drafts = make(
        conn,
        day_start="08:00",
        breakfast_at="08:30",
        tasks=[{"title": "Т", "minutes": 60, "category": "work"}],
    )["drafts"]
    by_title = {d["title"]: d for d in drafts}
    cooks = [d["start_at"] for d in drafts if d["title"] == "Готовка"]
    assert cooks[0] == f"{MON}T08:00"
    assert (by_title["Завтрак"]["start_at"], by_title["Завтрак"]["end_at"]) == (
        f"{MON}T08:30",
        f"{MON}T09:30",
    )
    assert by_title["Т"]["start_at"] >= by_title["Завтрак"]["end_at"]


def test_cooking_title_matches_pult_constant() -> None:
    """Пульт отличает «Готовку» от еды по названию (web.marks.COOKING)."""
    blocks, _ = plan_day(WEEKDAY, span(MON, "06:00", "22:00"), [], [], None, False)
    cooks = [b for b in blocks if b["kind"] == "meal" and b["title"] == COOKING]
    assert cooks


def test_snack_not_flush_with_shifted_breakfast(conn: sqlite3.Connection) -> None:
    drafts = make(conn, breakfast_at="14:15")["drafts"]
    by_title = {d["title"]: d for d in drafts}
    assert by_title["Завтрак"]["start_at"] == f"{MON}T14:15"
    assert by_title["Перекус"]["start_at"] >= by_title["Завтрак"]["end_at"]
    assert by_title["Перекус"]["start_at"] != by_title["Завтрак"]["end_at"]


# --- доеба Н28: выжившие мутанты ---


def inbox_starts(blocks: list[dict[str, Any]]) -> list[str]:
    return [b["start_at"][11:16] for b in blocks if b["title"] == "Инбокс"]


def test_anchor_past_window_end_is_skipped_as_outside() -> None:
    frame_window = (at(MON, "10:00"), at(MON, "15:40"))
    blocks, skipped = plan_day(WEEKDAY, frame_window, [], [], None, True)
    assert "Перекус: вне рамки дня" in skipped
    assert all(b["title"] != "Перекус" for b in blocks)


def test_anchor_ending_exactly_at_window_end_is_placed() -> None:
    frame_window = (at(MON, "10:00"), at(MON, "15:45"))
    blocks, skipped = plan_day(WEEKDAY, frame_window, [], [], None, True)
    assert named(blocks, "Перекус")["end_at"][11:16] == "15:45"
    assert not any(line.startswith("Перекус") for line in skipped)


def test_anchor_busy_skip_reason_names_two_whole_hours() -> None:
    _, skipped = plan(busy=[span(MON, "15:30", "17:35")])
    assert "Перекус: занято, окна в течение 2 ч нет" in skipped


def test_second_inbox_without_snack_is_nominal_after_snack_and_rest() -> None:
    blocks, skipped = plan(busy=[span(MON, "15:35", "17:35")])
    assert "Перекус: занято, окна в течение 2 ч нет" in skipped
    assert inbox_starts(blocks) == ["12:00", "17:35"]


def test_second_inbox_follows_rest_end_when_rest_is_far_from_nominal() -> None:
    frame = WEEKDAY._replace(snack=time(16, 30))
    busy = [span(MON, "16:45", "18:20")]
    blocks, skipped = plan_day(frame, window(MON), busy, [], None, False)
    assert named(blocks, "Прогулка / отдых")["start_at"][11:16] == "18:20"
    assert inbox_starts(blocks) == ["12:00", "20:30"]
    assert not any(line.startswith("Инбокс") for line in skipped)


def test_late_first_inbox_does_not_cancel_focus_after_second_inbox() -> None:
    frame = WEEKDAY._replace(breakfast=time(19, 0))
    blocks, _ = plan_day(frame, window(MON), [], [], None, False)
    assert inbox_starts(blocks)[-1] >= "19:00"
    assert [(b["start_at"][11:16], b["end_at"][11:16]) for b in blocks if b["kind"] == "focus"] == [
        ("16:50", "17:50")
    ]


@pytest.mark.parametrize(
    "name", ["day_start", "day_end", "training_at", "breakfast_at", "snack_at", "dinner_at"]
)
def test_bad_clock_error_names_the_parameter(conn: sqlite3.Connection, name: str) -> None:
    with pytest.raises(AgendaError, match=rf"^{name}: нужно HH:MM"):
        make(conn, MON, **{name: "9:00"})


def test_date_out_of_range_error_names_ahead_days(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match=r"^План дня — от сегодня до 14 дней вперёд\.$"):
        make(conn, date(2026, 10, 31))


def test_already_planned_answer_has_date(conn: sqlite3.Connection) -> None:
    make(conn)
    assert make(conn)["date"] == MON.isoformat()


def test_drafts_are_checked_against_given_now_not_wall_clock(conn: sqlite3.Connection) -> None:
    now = datetime(2026, 1, 5, 9, 0)
    result = make(conn, date(2026, 1, 12), now=now)
    assert result["drafts"]
