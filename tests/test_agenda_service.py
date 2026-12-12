import sqlite3
from datetime import date
from typing import Any

import pytest
from workload_fakes import FakeCalendarWriter, FlakyCommitConn, coach_event

from ai_coach.agenda.draft import (
    AHEAD_DAYS,
    MAX_HOURS,
    PAST_DAYS,
    AgendaError,
    validate_draft,
)
from ai_coach.agenda.service import (
    agenda_rows,
    cancel_event,
    move_draft,
    move_event,
    remove_event,
    write_event,
)
from ai_coach.store.agenda import add_event, get_event
from ai_coach.store.plans import add_planned_workout
from ai_coach.workload.calendar_eventkit import CalendarError

TODAY = date(2026, 10, 11)


def draft(conn: sqlite3.Connection, **fields: Any) -> dict[str, Any]:
    """Входные значения черновика (без служебных полей), как придут из MCP."""
    values = coach_event(**fields)
    values.pop("created_at")
    values.pop("all_day")
    values.pop("date")
    return values


def check(conn: sqlite3.Connection, **fields: Any) -> dict[str, Any]:
    return validate_draft(conn, draft(conn, **fields), today=TODAY)


def at(day: str, start: str = "10:00:00", end: str = "11:00:00") -> dict[str, str]:
    return {"start_at": f"{day}T{start}", "end_at": f"{day}T{end}"}


def stored(conn: sqlite3.Connection, **fields: Any) -> int:
    event_id = add_event(conn, coach_event(**fields))
    conn.commit()
    return event_id


def test_constants() -> None:
    assert (PAST_DAYS, AHEAD_DAYS, MAX_HOURS) == (30, 14, 24)


def test_valid_task_passes_and_gets_date_from_start(conn: sqlite3.Connection) -> None:
    result = check(conn, **at("2026-10-12"))
    assert result["date"] == "2026-10-12"
    assert result["kind"] == "task"
    assert result["category"] == "work"


def test_unknown_kind_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, kind="meeting")


def test_empty_title_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, title="  ")


def test_start_equal_end_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, start_at="2026-10-12T10:00:00", end_at="2026-10-12T10:00:00")


def test_start_after_end_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, start_at="2026-10-12T11:00:00", end_at="2026-10-12T10:00:00")


def test_one_minute_is_ok(conn: sqlite3.Connection) -> None:
    check(conn, **at("2026-10-12", "10:00:00", "10:01:00"))


def test_exactly_24_hours_is_ok(conn: sqlite3.Connection) -> None:
    check(conn, start_at="2026-10-12T10:00:00", end_at="2026-10-13T10:00:00")


def test_over_24_hours_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, start_at="2026-10-12T10:00:00", end_at="2026-10-13T10:01:00")


def test_30_days_back_is_ok(conn: sqlite3.Connection) -> None:
    check(conn, **at("2026-09-11"))


def test_31_days_back_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, **at("2026-09-10"))


def test_14_days_ahead_is_ok(conn: sqlite3.Connection) -> None:
    check(conn, **at("2026-10-25"))


def test_15_days_ahead_once_is_ok(conn: sqlite3.Connection) -> None:
    check(conn, **at("2026-10-26"))


def test_once_ahead_days_constant() -> None:
    from ai_coach.agenda.draft import ONCE_AHEAD_DAYS

    assert ONCE_AHEAD_DAYS == 366


def test_366_days_ahead_once_is_ok(conn: sqlite3.Connection) -> None:
    check(conn, **at("2027-10-12"))


def test_367_days_ahead_once_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, **at("2027-10-13"))


def test_14_days_ahead_repeat_is_ok(conn: sqlite3.Connection) -> None:
    check(conn, **CHECKIN, **at("2026-10-25"))


def test_15_days_ahead_repeat_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, **CHECKIN, **at("2026-10-26"))


def test_once_out_of_range_message(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match=r"^День начала от 30 дней назад до 366 дней вперёд\.$"):
        check(conn, **at("2027-10-13"))


def test_repeat_out_of_range_message(conn: sqlite3.Connection) -> None:
    with pytest.raises(
        AgendaError,
        match=r"^Повторяющееся событие — день начала от 30 дней назад до 14 дней вперёд\.$",
    ):
        check(conn, **CHECKIN, **at("2026-10-26"))


def test_move_draft_to_366_days_ahead_is_ok(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    result = move_draft(conn, event_id, "2027-10-12T10:00", TODAY)
    assert result["date"] == "2027-10-12"


def test_move_draft_to_367_days_ahead_is_error_and_keeps_row(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    before = get_event(conn, event_id)
    with pytest.raises(AgendaError, match="до 366 дней вперёд"):
        move_draft(conn, event_id, "2027-10-13T10:00", TODAY)
    assert get_event(conn, event_id) == before


def test_today_is_ok(conn: sqlite3.Connection) -> None:
    check(conn, **at("2026-10-11"))


def test_unknown_category_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, category="coach")


@pytest.mark.parametrize("kind", ["training", "practice", "checkin"])
def test_uncounted_kinds_have_no_category(conn: sqlite3.Connection, kind: str) -> None:
    assert check(conn, kind=kind, category=None)["category"] is None


@pytest.mark.parametrize("kind", ["focus", "meal"])
def test_plan_kinds_without_category_are_ok(conn: sqlite3.Connection, kind: str) -> None:
    result = check(conn, kind=kind, category=None)
    assert (result["kind"], result["category"]) == (kind, None)


@pytest.mark.parametrize("kind", ["focus", "meal"])
def test_plan_kinds_with_category_are_error(conn: sqlite3.Connection, kind: str) -> None:
    with pytest.raises(AgendaError):
        check(conn, kind=kind, category="work")


@pytest.mark.parametrize("kind", ["rest", "sleep"])
def test_rest_and_sleep_default_to_rest_category(conn: sqlite3.Connection, kind: str) -> None:
    assert check(conn, kind=kind, category=None)["category"] == "rest"


def test_task_without_category_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, category=None)


def test_task_keeps_given_category(conn: sqlite3.Connection) -> None:
    assert check(conn, category="hobby")["category"] == "hobby"


def test_checkin_daily_is_ok(conn: sqlite3.Connection) -> None:
    result = check(conn, kind="checkin", category=None, repeat="daily")
    assert result["repeat"] == "daily"


def test_repeat_monthly_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, kind="checkin", category=None, repeat="monthly")


def test_repeat_on_task_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, repeat="daily")


CHECKIN = {"kind": "checkin", "category": None, "repeat": "daily"}


@pytest.mark.parametrize("status", ["draft", "written"])
def test_repeating_checkin_at_same_time_is_error(conn: sqlite3.Connection, status: str) -> None:
    stored(conn, **CHECKIN, status=status, **at("2026-10-10", "11:00:00", "11:15:00"))
    with pytest.raises(AgendaError):
        check(conn, **CHECKIN, **at("2026-10-12", "11:00:00", "11:15:00"))


@pytest.mark.parametrize("status", ["draft", "written"])
def test_repeating_checkin_at_other_time_is_ok(conn: sqlite3.Connection, status: str) -> None:
    stored(conn, **CHECKIN, status=status, **at("2026-10-10", "11:00:00", "11:15:00"))
    result = check(conn, **CHECKIN, **at("2026-10-12", "15:00:00", "15:15:00"))
    assert result["repeat"] == "daily"


def test_repeating_checkin_one_minute_apart_is_ok(conn: sqlite3.Connection) -> None:
    stored(conn, **CHECKIN, **at("2026-10-10", "11:00:00", "11:15:00"))
    check(conn, **CHECKIN, **at("2026-10-12", "11:01:00", "11:15:00"))


def test_third_repeating_checkin_at_taken_time_is_error(conn: sqlite3.Connection) -> None:
    stored(conn, **CHECKIN, **at("2026-10-10", "11:00:00", "11:15:00"))
    stored(conn, **CHECKIN, **at("2026-10-10", "15:00:00", "15:15:00"))
    with pytest.raises(AgendaError, match="15:00"):
        check(conn, **CHECKIN, **at("2026-10-12", "15:00:00", "15:15:00"))


SAT, NEXT_SAT, MON = "2026-10-10", "2026-10-17", "2026-10-12"
CLASHES = [
    ("daily", SAT, "weekly", MON),
    ("daily", SAT, "biweekly", MON),
    ("weekly", SAT, "daily", MON),
    ("biweekly", SAT, "daily", MON),
    ("weekly", SAT, "weekly", NEXT_SAT),
    ("weekly", SAT, "biweekly", NEXT_SAT),
    ("biweekly", SAT, "weekly", NEXT_SAT),
    ("biweekly", SAT, "biweekly", NEXT_SAT),
    ("daily", SAT, "daily", MON),
]
NO_CLASHES = [
    ("weekly", SAT, "weekly", MON),
    ("weekly", SAT, "biweekly", MON),
    ("biweekly", SAT, "weekly", MON),
    ("biweekly", SAT, "biweekly", MON),
]


@pytest.mark.parametrize(("old", "old_day", "new", "new_day"), CLASHES)
def test_repeating_checkins_that_share_days_are_error(
    conn: sqlite3.Connection, old: str, old_day: str, new: str, new_day: str
) -> None:
    fields = {"kind": "checkin", "category": None}
    stored(conn, **fields, repeat=old, **at(old_day, "11:00:00", "11:15:00"))
    with pytest.raises(AgendaError, match="11:00"):
        check(conn, **fields, repeat=new, **at(new_day, "11:00:00", "11:15:00"))


@pytest.mark.parametrize(("old", "old_day", "new", "new_day"), NO_CLASHES)
def test_weekly_checkins_on_other_weekdays_are_ok(
    conn: sqlite3.Connection, old: str, old_day: str, new: str, new_day: str
) -> None:
    fields = {"kind": "checkin", "category": None}
    stored(conn, **fields, repeat=old, **at(old_day, "11:00:00", "11:15:00"))
    result = check(conn, **fields, repeat=new, **at(new_day, "11:00:00", "11:15:00"))
    assert result["repeat"] == new


@pytest.mark.parametrize("repeat", ["weekly", "biweekly"])
def test_weekly_repeat_on_checkin_is_ok(conn: sqlite3.Connection, repeat: str) -> None:
    assert check(conn, kind="checkin", category=None, repeat=repeat)["repeat"] == repeat


@pytest.mark.parametrize("repeat", ["weekly", "biweekly"])
def test_weekly_repeat_on_task_is_error(conn: sqlite3.Connection, repeat: str) -> None:
    with pytest.raises(AgendaError):
        check(conn, repeat=repeat)


def test_weekly_checkin_at_other_time_than_daily_is_ok(conn: sqlite3.Connection) -> None:
    stored(conn, **CHECKIN, **at(SAT, "11:00:00", "11:15:00"))
    check(conn, kind="checkin", category=None, repeat="weekly", **at(SAT, "12:00:00", "12:15:00"))


@pytest.mark.parametrize("status", ["cancelled", "removed"])
def test_repeating_checkin_after_inactive_one_is_ok(conn: sqlite3.Connection, status: str) -> None:
    stored(conn, **CHECKIN, status=status, **at("2026-10-10", "11:00:00", "11:15:00"))
    check(conn, **CHECKIN, **at("2026-10-12", "11:00:00", "11:15:00"))


def test_non_repeating_checkin_at_same_time_is_ok(conn: sqlite3.Connection) -> None:
    stored(conn, **CHECKIN, **at("2026-10-10", "11:00:00", "11:15:00"))
    check(conn, kind="checkin", category=None, **at("2026-10-12", "11:00:00", "11:15:00"))


def test_workout_id_must_exist(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, kind="training", category=None, workout_id=999)


def test_existing_workout_is_ok(conn: sqlite3.Connection) -> None:
    spec = {"date": "2026-10-12", "sport": "run", "name": "Бег", "workout_json": {}}
    workout = add_planned_workout(conn, spec)
    result = check(conn, kind="training", category=None, workout_id=workout)
    assert result["workout_id"] == workout


def test_cancelled_workout_is_error(conn: sqlite3.Connection) -> None:
    spec = {"date": "2026-10-12", "sport": "run", "name": "Бег", "workout_json": {}}
    workout = add_planned_workout(conn, spec | {"status": "cancelled"})
    with pytest.raises(AgendaError):
        check(conn, kind="training", category=None, workout_id=workout)


def test_practice_id_must_exist(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, kind="practice", category=None, practice_id=999)


def test_deleted_practice_is_error(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO practice (id, name, kind, created_at, updated_at, deleted_at) "
        "VALUES (1, 'Синтетика', 'pause', '2026-10-01', '2026-10-01', '2026-10-02')"
    )
    with pytest.raises(AgendaError):
        check(conn, kind="practice", category=None, practice_id=1)


def test_validate_does_not_write(conn: sqlite3.Connection) -> None:
    check(conn)
    assert conn.execute("SELECT COUNT(*) FROM coach_events").fetchone()[0] == 0


def test_write_draft_sets_written_uid_and_time(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    writer = FakeCalendarWriter()
    write_event(conn, event_id, writer)
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["status"], row["calendar_uid"]) == ("written", "fake-uid-1")
    assert row["written_at"]


def test_write_passes_the_event_to_writer(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    writer = FakeCalendarWriter()
    write_event(conn, event_id, writer)
    assert writer.written[0]["id"] == event_id
    assert writer.written[0]["start_at"] == "2026-10-10T10:00:00"


@pytest.mark.parametrize("status", ["written", "cancelled", "removed"])
def test_write_only_from_draft(conn: sqlite3.Connection, status: str) -> None:
    event_id = stored(conn, status=status)
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError):
        write_event(conn, event_id, writer)
    assert writer.written == []


def test_repeated_write_does_not_create_second_event(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    writer = FakeCalendarWriter()
    write_event(conn, event_id, writer)
    with pytest.raises(AgendaError):
        write_event(conn, event_id, writer)
    assert len(writer.written) == 1


def test_write_missing_event_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        write_event(conn, 999, FakeCalendarWriter())


def test_calendar_error_leaves_database_unchanged(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    writer = FakeCalendarWriter(error=CalendarError("нет доступа"))
    with pytest.raises((AgendaError, CalendarError)):
        write_event(conn, event_id, writer)
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["status"], row["calendar_uid"], row["written_at"]) == ("draft", None, None)


def test_database_error_after_calendar_reports_uid(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    conn.execute(
        "CREATE TRIGGER boom BEFORE UPDATE ON coach_events BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError, match="fake-uid-1"):
        write_event(conn, event_id, writer)


def test_remove_written_event(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1")
    writer = FakeCalendarWriter()
    remove_event(conn, event_id, writer)
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["status"], row["removed_by"]) == ("removed", "cli")
    assert row["removed_at"]
    assert writer.removed == [("u1", False)]


def test_remove_repeating_event_removes_future_occurrences(conn: sqlite3.Connection) -> None:
    fields = {"kind": "checkin", "category": None, "repeat": "daily"}
    event_id = stored(conn, status="written", calendar_uid="r1", **fields)
    writer = FakeCalendarWriter()
    remove_event(conn, event_id, writer)
    assert writer.removed == [("r1", True)]


@pytest.mark.parametrize("status", ["draft", "cancelled", "removed"])
def test_remove_only_from_written(conn: sqlite3.Connection, status: str) -> None:
    event_id = stored(conn, status=status)
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError):
        remove_event(conn, event_id, writer)
    assert writer.removed == []


def test_remove_foreign_uid_leaves_status(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="alien")
    writer = FakeCalendarWriter(foreign=("alien",))
    with pytest.raises((AgendaError, CalendarError)):
        remove_event(conn, event_id, writer)
    row = get_event(conn, event_id)
    assert row is not None
    assert row["status"] == "written"


def test_remove_database_error_reports_uid(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u9")
    conn.execute(
        "CREATE TRIGGER boom BEFORE UPDATE ON coach_events BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    with pytest.raises(AgendaError, match="u9"):
        remove_event(conn, event_id, FakeCalendarWriter())


def test_cancel_draft(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    cancel_event(conn, event_id)
    row = get_event(conn, event_id)
    assert row is not None
    assert row["status"] == "cancelled"


@pytest.mark.parametrize("status", ["written", "cancelled", "removed"])
def test_cancel_only_from_draft(conn: sqlite3.Connection, status: str) -> None:
    event_id = stored(conn, status=status)
    with pytest.raises(AgendaError):
        cancel_event(conn, event_id)
    row = get_event(conn, event_id)
    assert row is not None
    assert row["status"] == status


def test_cancel_missing_event_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        cancel_event(conn, 999)


def test_agenda_rows_put_all_earlier_repeats_first_by_start(conn: sqlite3.Connection) -> None:
    for clock, title in (("15:00:00", "поздний"), ("11:00:00", "ранний")):
        stored(
            conn, **CHECKIN, title=title, date="2026-10-01", **at("2026-10-01", clock, "16:00:00")
        )
    stored(conn, title="задача", **at("2026-10-12"), date="2026-10-12")
    rows = agenda_rows(conn, "2026-10-10", "2026-10-14")
    assert [r["title"] for r in rows] == ["ранний", "поздний", "задача"]


def test_agenda_rows_do_not_duplicate_repeats_inside_range(conn: sqlite3.Connection) -> None:
    stored(conn, **CHECKIN, title="внутри", date="2026-10-12", **at("2026-10-12", "11:00:00"))
    rows = agenda_rows(conn, "2026-10-10", "2026-10-14")
    assert [r["title"] for r in rows] == ["внутри"]


def test_agenda_rows_skip_inactive_repeats(conn: sqlite3.Connection) -> None:
    stored(conn, **CHECKIN, status="cancelled", date="2026-10-01", **at("2026-10-01"))
    assert agenda_rows(conn, "2026-10-10", "2026-10-14") == []


def series(conn: sqlite3.Connection, repeat: str, day: str = "2026-10-01", **fields: Any) -> int:
    clock = at(day, "11:00:00", "11:15:00")
    return stored(conn, **{**CHECKIN, "repeat": repeat}, date=day, **clock, **fields)


def test_by_day_daily_gives_row_per_day(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    event_id = series(conn, "daily")
    rows = agenda_by_day(conn, "2026-10-10", "2026-10-12")
    assert [r["start_at"] for r in rows] == [
        "2026-10-10T11:00:00",
        "2026-10-11T11:00:00",
        "2026-10-12T11:00:00",
    ]
    assert [r["end_at"] for r in rows] == [
        "2026-10-10T11:15:00",
        "2026-10-11T11:15:00",
        "2026-10-12T11:15:00",
    ]
    assert [r["date"] for r in rows] == ["2026-10-10", "2026-10-11", "2026-10-12"]
    assert {r["id"] for r in rows} == {event_id}


def test_by_day_weekly_outside_its_weekday_has_no_rows(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    series(conn, "weekly")
    assert agenda_by_day(conn, "2026-10-10", "2026-10-14") == []


def test_by_day_weekly_single_day_on_its_weekday(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    series(conn, "weekly")
    rows = agenda_by_day(conn, "2026-10-08", "2026-10-08")
    assert [r["date"] for r in rows] == ["2026-10-08"]


def test_by_day_weekly_includes_series_start_day(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    series(conn, "weekly")
    rows = agenda_by_day(conn, "2026-10-01", "2026-10-15")
    assert [r["date"] for r in rows] == ["2026-10-01", "2026-10-08", "2026-10-15"]


def test_by_day_biweekly_every_second_week(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    series(conn, "biweekly")
    rows = agenda_by_day(conn, "2026-10-02", "2026-10-31")
    assert [r["date"] for r in rows] == ["2026-10-15", "2026-10-29"]


def test_by_day_series_has_no_rows_before_its_date(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    series(conn, "daily", "2026-10-12")
    rows = agenda_by_day(conn, "2026-10-10", "2026-10-14")
    assert [r["date"] for r in rows] == ["2026-10-12", "2026-10-13", "2026-10-14"]


def test_by_day_series_after_period_has_no_rows(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    series(conn, "daily", "2026-10-20")
    assert agenda_by_day(conn, "2026-10-10", "2026-10-14") == []


def test_by_day_orders_by_start_within_day(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    for clock, title in (("15:00:00", "поздний"), ("11:00:00", "ранний")):
        stored(
            conn, **CHECKIN, title=title, date="2026-10-01", **at("2026-10-01", clock, "16:00:00")
        )
    stored(conn, title="задача", **at("2026-10-12", "12:00:00", "13:00:00"), date="2026-10-12")
    rows = agenda_by_day(conn, "2026-10-12", "2026-10-12")
    assert [r["title"] for r in rows] == ["ранний", "задача", "поздний"]


@pytest.mark.parametrize("status", ["cancelled", "removed"])
def test_by_day_skips_inactive_series(conn: sqlite3.Connection, status: str) -> None:
    from ai_coach.agenda.service import agenda_by_day

    series(conn, "daily", status=status)
    assert agenda_by_day(conn, "2026-10-10", "2026-10-12") == []


def test_by_day_event_without_repeat_is_one_row_like_agenda_rows(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    stored(conn, title="задача", **at("2026-10-12"), date="2026-10-12")
    rows = agenda_by_day(conn, "2026-10-10", "2026-10-14")
    assert rows == agenda_rows(conn, "2026-10-10", "2026-10-14")
    assert len(rows) == 1


def test_by_day_hides_service_fields(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import agenda_by_day

    series(conn, "daily")
    stored(conn, title="задача", **at("2026-10-11"), date="2026-10-11")
    hidden = {"calendar_uid", "created_at", "written_at", "removed_at", "removed_by"}
    for row in agenda_by_day(conn, "2026-10-10", "2026-10-12"):
        assert hidden.isdisjoint(row)


def test_commit_error_after_write_reports_uid(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    with pytest.raises(AgendaError, match="fake-uid-1"):
        write_event(FlakyCommitConn(conn), event_id, FakeCalendarWriter())  # type: ignore[arg-type]


NEW_START = "2026-10-12T15:30"


def test_move_draft_keeps_duration_and_updates_date(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    result = move_draft(conn, event_id, NEW_START, TODAY)
    assert result == {
        "start_at": "2026-10-12T15:30:00",
        "end_at": "2026-10-12T17:30:00",
        "date": "2026-10-12",
    }
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["start_at"], row["end_at"], row["date"]) == tuple(result.values())


@pytest.mark.parametrize("status", ["written", "cancelled", "removed"])
def test_move_draft_of_non_draft_is_error(conn: sqlite3.Connection, status: str) -> None:
    event_id = stored(conn, status=status, calendar_uid="u1")
    with pytest.raises(AgendaError):
        move_draft(conn, event_id, NEW_START, TODAY)


def test_move_draft_unknown_id_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        move_draft(conn, 999, NEW_START, TODAY)


def test_move_draft_to_bad_time_is_error_and_keeps_row(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    before = get_event(conn, event_id)
    with pytest.raises(AgendaError):
        move_draft(conn, event_id, "завтра", TODAY)
    with pytest.raises(AgendaError):
        move_draft(conn, event_id, "2027-10-13T10:00", TODAY)
    assert get_event(conn, event_id) == before


def test_move_draft_of_rest_event_keeps_category(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="rest", category="rest")
    assert move_draft(conn, event_id, NEW_START, TODAY)["date"] == "2026-10-12"


def test_move_draft_of_old_checkin_keeps_survey_null(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="checkin", category=None)
    assert move_draft(conn, event_id, NEW_START, TODAY)["date"] == "2026-10-12"
    row = get_event(conn, event_id)
    assert row is not None
    assert row["survey"] is None


def test_surveys_constant() -> None:
    from ai_coach.agenda.draft import SURVEYS

    assert SURVEYS[:4] == ("evening", "feel", "focus", "none")
    assert "who5" in SURVEYS


def test_checkin_with_survey_keeps_it(conn: sqlite3.Connection) -> None:
    assert check(conn, kind="checkin", category=None, survey="feel")["survey"] == "feel"


@pytest.mark.parametrize("survey", ["evening", "focus", "none", "who5"])
def test_checkin_accepts_each_survey(conn: sqlite3.Connection, survey: str) -> None:
    assert check(conn, kind="checkin", category=None, survey=survey)["survey"] == survey


def test_checkin_without_survey_gives_none(conn: sqlite3.Connection) -> None:
    result = check(conn, kind="checkin", category=None)
    assert "survey" in result
    assert result["survey"] is None


def test_unknown_survey_is_error_with_list(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="feel"):
        check(conn, kind="checkin", category=None, survey="мусор")


def test_survey_on_task_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, survey="feel")


def test_task_without_survey_gives_none(conn: sqlite3.Connection) -> None:
    assert check(conn)["survey"] is None


def put_form(conn: sqlite3.Connection, name: str = "temp", archived: bool = False) -> None:
    import json

    from ai_coach.store.forms import add_form, archive_form

    fields = [{"key": "temperature", "type": "number", "label": "Температура"}]
    add_form(
        conn,
        {
            "name": name,
            "title": "Температура",
            "fields_json": json.dumps(fields, ensure_ascii=False),
            "created_at": "2026-10-01 10:00:00",
        },
    )
    if archived:
        archive_form(conn, name, "2026-10-05 10:00:00")


def test_checkin_with_live_form_keeps_value(conn: sqlite3.Connection) -> None:
    put_form(conn)
    result = check(conn, kind="checkin", category=None, survey="form:temp")
    assert result["survey"] == "form:temp"


def test_checkin_with_unknown_form_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, kind="checkin", category=None, survey="form:нет")


def test_checkin_with_archived_form_is_error(conn: sqlite3.Connection) -> None:
    put_form(conn, archived=True)
    with pytest.raises(AgendaError):
        check(conn, kind="checkin", category=None, survey="form:temp")


def test_unknown_survey_refusal_names_get_forms(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="get_forms"):
        check(conn, kind="checkin", category=None, survey="мусор")


@pytest.mark.parametrize("kind", ["training", "rest", "sleep"])
def test_form_on_other_kind_keeps_value(conn: sqlite3.Connection, kind: str) -> None:
    put_form(conn)
    assert check(conn, kind=kind, category=None, survey="form:temp")["survey"] == "form:temp"


def test_form_on_task_keeps_value(conn: sqlite3.Connection) -> None:
    put_form(conn)
    assert check(conn, survey="form:temp")["survey"] == "form:temp"


def test_unknown_form_on_training_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, kind="training", category=None, survey="form:нет")


def test_archived_form_on_task_is_error(conn: sqlite3.Connection) -> None:
    put_form(conn, archived=True)
    with pytest.raises(AgendaError):
        check(conn, survey="form:temp")


def test_ready_survey_on_training_is_still_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        check(conn, kind="training", category=None, survey="evening")


def test_move_draft_after_form_archived_keeps_survey(conn: sqlite3.Connection) -> None:
    put_form(conn, archived=True)
    event_id = stored(conn, kind="checkin", category=None, survey="form:temp")
    assert move_draft(conn, event_id, NEW_START, TODAY)["date"] == "2026-10-12"
    row = get_event(conn, event_id)
    assert row is not None
    assert row["survey"] == "form:temp"


def test_move_draft_with_unknown_survey_in_base_keeps_survey(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="checkin", category=None, survey="form:нет")
    assert move_draft(conn, event_id, NEW_START, TODAY)["date"] == "2026-10-12"
    row = get_event(conn, event_id)
    assert row is not None
    assert row["survey"] == "form:нет"


def test_move_draft_of_training_with_archived_form_keeps_survey(conn: sqlite3.Connection) -> None:
    put_form(conn, archived=True)
    event_id = stored(conn, kind="training", category=None, survey="form:temp")
    assert move_draft(conn, event_id, NEW_START, TODAY)["date"] == "2026-10-12"
    row = get_event(conn, event_id)
    assert row is not None
    assert row["survey"] == "form:temp"


def test_move_draft_repeating_is_refused_with_hint(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, **CHECKIN)
    with pytest.raises(AgendaError, match="снять .* и поставить заново"):
        move_draft(conn, event_id, NEW_START, TODAY)


def test_move_written_event_moves_calendar_then_database(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u7")
    writer = FakeCalendarWriter()
    result = move_event(conn, event_id, NEW_START, writer, TODAY)
    assert writer.moved == [("u7", "2026-10-12T15:30:00", "2026-10-12T17:30:00")]
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["status"], row["start_at"], row["end_at"], row["date"]) == (
        "written",
        result["start_at"],
        result["end_at"],
        "2026-10-12",
    )


def test_move_event_of_draft_is_error_and_does_not_touch_writer(
    conn: sqlite3.Connection,
) -> None:
    event_id = stored(conn)
    before = get_event(conn, event_id)
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError, match="записанное"):
        move_event(conn, event_id, NEW_START, writer, TODAY)
    assert writer.moved == []
    assert get_event(conn, event_id) == before


@pytest.mark.parametrize("status", ["cancelled", "removed"])
def test_move_event_of_inactive_is_error(conn: sqlite3.Connection, status: str) -> None:
    event_id = stored(conn, status=status, calendar_uid="u1")
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError):
        move_event(conn, event_id, NEW_START, writer, TODAY)
    assert writer.moved == []


def test_move_event_repeating_written_is_refused_before_calendar(
    conn: sqlite3.Connection,
) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1", **CHECKIN)
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError, match="снять .* и поставить заново"):
        move_event(conn, event_id, NEW_START, writer, TODAY)
    assert writer.moved == []


def test_move_event_calendar_error_keeps_database(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1")
    before = get_event(conn, event_id)
    with pytest.raises(CalendarError):
        move_event(conn, event_id, NEW_START, FakeCalendarWriter(error=CalendarError("нет")), TODAY)
    assert get_event(conn, event_id) == before


def test_commit_error_after_move_reports_uid(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u9")
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError, match="u9"):
        move_event(FlakyCommitConn(conn), event_id, NEW_START, writer, TODAY)  # type: ignore[arg-type]
    assert len(writer.moved) == 1


def test_shifted_with_end_at_changes_duration(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import shifted

    row = get_event(conn, stored(conn))
    assert row is not None
    result = shifted(conn, row, "2026-10-10T10:00", TODAY, end_at="2026-10-10T13:30")
    assert result == {
        "start_at": "2026-10-10T10:00:00",
        "end_at": "2026-10-10T13:30:00",
        "date": "2026-10-10",
    }


def test_shifted_without_end_at_keeps_duration(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import shifted

    row = get_event(conn, stored(conn))
    assert row is not None
    assert shifted(conn, row, NEW_START, TODAY)["end_at"] == "2026-10-12T17:30:00"


@pytest.mark.parametrize("end_at", ["2026-10-10T10:00", "2026-10-10T09:00"])
def test_shifted_end_not_after_start_is_error(conn: sqlite3.Connection, end_at: str) -> None:
    from ai_coach.agenda.service import shifted

    row = get_event(conn, stored(conn))
    assert row is not None
    with pytest.raises(AgendaError):
        shifted(conn, row, "2026-10-10T10:00", TODAY, end_at=end_at)


def test_shifted_end_over_24_hours_is_error(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import shifted

    row = get_event(conn, stored(conn))
    assert row is not None
    with pytest.raises(AgendaError):
        shifted(conn, row, "2026-10-10T10:00", TODAY, end_at="2026-10-11T10:01")


def test_shifted_repeating_with_end_at_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import shifted

    row = get_event(conn, stored(conn, **CHECKIN))
    assert row is not None
    with pytest.raises(AgendaError, match="повторяющееся"):
        shifted(conn, row, NEW_START, TODAY, end_at="2026-10-12T17:30")


def test_move_draft_with_end_at_resizes_and_saves(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    result = move_draft(conn, event_id, "2026-10-10T10:00", TODAY, end_at="2026-10-10T11:00")
    assert result["end_at"] == "2026-10-10T11:00:00"
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["start_at"], row["end_at"]) == ("2026-10-10T10:00:00", "2026-10-10T11:00:00")


def test_move_draft_end_before_start_is_error_and_keeps_row(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    before = get_event(conn, event_id)
    with pytest.raises(AgendaError):
        move_draft(conn, event_id, "2026-10-10T10:00", TODAY, end_at="2026-10-10T09:00")
    assert get_event(conn, event_id) == before


def test_move_event_with_end_at_gives_writer_new_end(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u5")
    writer = FakeCalendarWriter()
    result = move_event(
        conn, event_id, "2026-10-10T10:00", writer, TODAY, end_at="2026-10-10T14:00"
    )
    assert writer.moved == [("u5", "2026-10-10T10:00:00", "2026-10-10T14:00:00")]
    row = get_event(conn, event_id)
    assert row is not None
    assert row["end_at"] == result["end_at"] == "2026-10-10T14:00:00"


def test_move_event_end_before_start_does_not_touch_writer(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u5")
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError):
        move_event(conn, event_id, "2026-10-10T10:00", writer, TODAY, end_at="2026-10-10T10:00")
    assert writer.moved == []


def test_unknown_kind_message_names_kind(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match=r"kind должен быть из .*meeting"):
        check(conn, kind="meeting")


def test_empty_title_message(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="^Название события пустое"):
        check(conn, title="  ")


def test_bad_start_message_names_start_at(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="^start_at: нужно YYYY-MM-DDTHH:MM"):
        check(conn, start_at="завтра")


def test_bad_end_message_names_end_at(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="^end_at: нужно YYYY-MM-DDTHH:MM"):
        check(conn, start_at="2026-10-12T10:00:00", end_at="завтра")


def test_start_after_end_message(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="^Начало события должно быть раньше конца"):
        check(conn, start_at="2026-10-12T11:00:00", end_at="2026-10-12T10:00:00")


def test_over_24_hours_message(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="^Событие не длиннее 24 часов"):
        check(conn, start_at="2026-10-12T10:00:00", end_at="2026-10-13T10:01:00")


def test_day_out_of_range_message(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="^День начала от 30 дней назад до 366 дней вперёд"):
        check(conn, **at("2027-10-13"))


def test_alarm_is_kept(conn: sqlite3.Connection) -> None:
    assert check(conn, alarm_min=15)["alarm_min"] == 15


def test_alarm_without_value_is_none(conn: sqlite3.Connection) -> None:
    assert check(conn)["alarm_min"] is None


@pytest.mark.parametrize("alarm", [0, 1440])
def test_alarm_bounds_are_ok(conn: sqlite3.Connection, alarm: int) -> None:
    assert check(conn, alarm_min=alarm)["alarm_min"] == alarm


@pytest.mark.parametrize("alarm", [-1, 1441])
def test_alarm_out_of_bounds_message(conn: sqlite3.Connection, alarm: int) -> None:
    with pytest.raises(AgendaError, match=rf"^alarm_min от 0 до 1440 минут, получено: {alarm}"):
        check(conn, alarm_min=alarm)


def test_bad_repeat_message(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match="^repeat только .*daily.*weekly.*biweekly.*checkin"):
        check(conn, repeat="daily")


def test_repeat_clash_message_has_clock_without_seconds(conn: sqlite3.Connection) -> None:
    stored(conn, **CHECKIN, **at("2026-10-10", "11:00:00", "11:15:00"))
    with pytest.raises(AgendaError, match=r"на 11:00 уже есть"):
        check(conn, **CHECKIN, **at("2026-10-12", "11:00:00", "11:15:00"))


def test_note_is_stripped(conn: sqlite3.Connection) -> None:
    assert check(conn, note="  заметка ")["note"] == "заметка"


@pytest.mark.parametrize("note", [None, "", "   "])
def test_empty_note_is_none(conn: sqlite3.Connection, note: str | None) -> None:
    assert check(conn, note=note)["note"] is None


def test_missing_note_is_none(conn: sqlite3.Connection) -> None:
    assert check(conn)["note"] is None


def test_all_day_flag_becomes_one(conn: sqlite3.Connection) -> None:
    values = draft(conn, **at("2026-10-12")) | {"all_day": True}
    assert validate_draft(conn, values, today=TODAY)["all_day"] == 1
    assert check(conn)["all_day"] == 0


def test_title_is_stripped_and_returned(conn: sqlite3.Connection) -> None:
    assert check(conn, title="  Созвон ")["title"] == "Созвон"


@pytest.mark.parametrize("bad", [5, ["a"]])
def test_note_non_string_is_error_with_exact_text(conn: sqlite3.Connection, bad: Any) -> None:
    with pytest.raises(AgendaError) as raised:
        check(conn, note=bad)
    assert str(raised.value) == "note: нужна строка."


def no_writer() -> Any:
    raise AssertionError("писатель не должен вызываться")


def test_note_event_draft_does_not_call_factory_and_returns_clean_text(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.agenda.service import note_event

    event_id = stored(conn)
    assert note_event(conn, event_id, "  взять ключи ", no_writer) == "взять ключи"
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "взять ключи"


def test_note_event_empty_returns_none(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import note_event

    event_id = stored(conn, note="была")
    assert note_event(conn, event_id, "  ", no_writer) is None


def test_note_event_removed_is_error_with_text(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import note_event

    event_id = stored(conn, status="removed", calendar_uid="u1")
    with pytest.raises(AgendaError) as raised:
        note_event(conn, event_id, "x", no_writer)
    assert str(raised.value) == (
        f"Заметку правят у черновика или записанного, а {event_id} — removed."
    )


def test_note_event_repeating_is_error_with_text(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import note_event

    event_id = stored(conn, kind="checkin", category=None, repeat="daily")
    with pytest.raises(AgendaError) as raised:
        note_event(conn, event_id, "x", no_writer)
    assert str(raised.value) == "у повтора заметку не правят."


def test_note_event_commit_error_after_calendar_reports_uid(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import note_event

    event_id = stored(conn, status="written", calendar_uid="u5")
    writer = FakeCalendarWriter()
    with pytest.raises(AgendaError, match=r"uid=u5.*база не обновлена"):
        note_event(FlakyCommitConn(conn), event_id, "x", lambda: writer)  # type: ignore[arg-type]
    assert writer.noted == [("u5", "x")]


def test_note_of_500_chars_passes(conn: sqlite3.Connection) -> None:
    assert check(conn, note="я" * 500)["note"] == "я" * 500


def test_note_of_501_chars_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError, match=r"^Заметка не длиннее 500 знаков\.$"):
        check(conn, note="я" * 501)


def test_note_of_501_with_edge_spaces_passes_when_500_after_strip(conn: sqlite3.Connection) -> None:
    check(conn, note="  " + "я" * 500 + " ")


def test_existing_practice_is_kept_in_result(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO practice (id, name, kind, created_at, updated_at) "
        "VALUES (1, 'Синтетика', 'pause', '2026-10-01', '2026-10-01')"
    )
    result = check(conn, kind="practice", category=None, practice_id=1)
    assert result["practice_id"] == 1


def test_move_draft_keeps_link_to_workout(conn: sqlite3.Connection) -> None:
    spec = {"date": "2026-10-12", "sport": "run", "name": "Бег", "workout_json": {}}
    workout = add_planned_workout(conn, spec)
    event_id = stored(conn, kind="training", category=None, workout_id=workout)
    assert move_draft(conn, event_id, NEW_START, TODAY)["date"] == "2026-10-12"
    row = get_event(conn, event_id)
    assert row is not None
    assert row["workout_id"] == workout


def test_move_event_keeps_link_to_workout(conn: sqlite3.Connection) -> None:
    spec = {"date": "2026-10-12", "sport": "run", "name": "Бег", "workout_json": {}}
    workout = add_planned_workout(conn, spec)
    fields = {"kind": "training", "category": None, "workout_id": workout}
    event_id = stored(conn, status="written", calendar_uid="u1", **fields)
    writer = FakeCalendarWriter()
    move_event(conn, event_id, NEW_START, writer, TODAY)
    assert len(writer.moved) == 1
    row = get_event(conn, event_id)
    assert row is not None
    assert row["workout_id"] == workout


def test_move_draft_keeps_old_long_note(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, note="я" * 700)
    move_draft(conn, event_id, NEW_START, TODAY)
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "я" * 700


def test_move_event_keeps_old_long_note(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1", note="я" * 700)
    move_event(conn, event_id, NEW_START, FakeCalendarWriter(), TODAY)
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "я" * 700


def test_move_draft_checks_range_against_given_today(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    result = move_draft(conn, event_id, "2026-09-11T10:00", TODAY)
    assert result["date"] == "2026-09-11"


def test_move_event_checks_range_against_given_today(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1")
    result = move_event(conn, event_id, "2026-09-11T10:00", FakeCalendarWriter(), TODAY)
    assert result["date"] == "2026-09-11"


def test_move_draft_of_non_draft_message(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1")
    with pytest.raises(AgendaError, match=rf"^Это не черновик: событие {event_id} — written"):
        move_draft(conn, event_id, NEW_START, TODAY)


def test_commit_error_after_remove_reports_uid(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u7")
    with pytest.raises(AgendaError, match="u7"):
        remove_event(FlakyCommitConn(conn), event_id, FakeCalendarWriter())  # type: ignore[arg-type]


def test_move_draft_bad_start_names_start_at_field(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    with pytest.raises(AgendaError, match=r"^start_at: нужно YYYY-MM-DDTHH:MM, получено: 'завтра'"):
        move_draft(conn, event_id, "завтра", TODAY)


def test_move_draft_bad_end_names_end_at_field(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    with pytest.raises(AgendaError, match=r"^end_at: нужно YYYY-MM-DDTHH:MM, получено: 'вечером'"):
        move_draft(conn, event_id, NEW_START, TODAY, end_at="вечером")


def test_move_draft_end_with_timezone_names_end_at_field(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    with pytest.raises(AgendaError, match=r"^end_at: время местное, без часового пояса\."):
        move_draft(conn, event_id, NEW_START, TODAY, end_at="2026-10-12T17:30:00+05:00")


def survey_of(conn: sqlite3.Connection, event_id: int) -> str | None:
    row = get_event(conn, event_id)
    assert row is not None
    return row["survey"]


def test_survey_event_sets_form_on_draft_task(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn)
    assert survey_event(conn, event_id, "form:temp") == "form:temp"
    assert survey_of(conn, event_id) == "form:temp"


def test_survey_event_sets_form_on_written_event(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn, status="written", calendar_uid="u1")
    assert survey_event(conn, event_id, "form:temp") == "form:temp"
    assert survey_of(conn, event_id) == "form:temp"


def test_survey_event_commits(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn)
    survey_event(conn, event_id, "form:temp")
    assert conn.in_transaction is False


def test_survey_event_replaces_old_form(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    put_form(conn, "other")
    event_id = stored(conn, survey="form:temp")
    survey_event(conn, event_id, "form:other")
    assert survey_of(conn, event_id) == "form:other"


@pytest.mark.parametrize("value", [None, ""])
def test_survey_event_empty_value_removes_form_of_task(
    conn: sqlite3.Connection, value: str | None
) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn, survey="form:temp")
    assert survey_event(conn, event_id, value) is None
    assert survey_of(conn, event_id) is None


@pytest.mark.parametrize("value", [None, ""])
def test_survey_event_empty_value_on_checkin_is_error_and_keeps_survey(
    conn: sqlite3.Connection, value: str | None
) -> None:
    from ai_coach.agenda.service import survey_event

    event_id = stored(conn, kind="checkin", category=None, survey="feel")
    with pytest.raises(AgendaError):
        survey_event(conn, event_id, value)
    assert survey_of(conn, event_id) == "feel"


def test_survey_event_checkin_ready_survey_to_other_ready(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    event_id = stored(conn, kind="checkin", category=None, survey="feel")
    assert survey_event(conn, event_id, "evening") == "evening"
    assert survey_of(conn, event_id) == "evening"


def test_survey_event_checkin_to_form(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn, kind="checkin", category=None, survey="feel")
    survey_event(conn, event_id, "form:temp")
    assert survey_of(conn, event_id) == "form:temp"


def test_survey_event_ready_survey_on_task_is_error(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    event_id = stored(conn)
    with pytest.raises(AgendaError):
        survey_event(conn, event_id, "evening")
    assert survey_of(conn, event_id) is None


@pytest.mark.parametrize("archived", [True, False])
def test_survey_event_archived_or_unknown_form_is_error(
    conn: sqlite3.Connection, archived: bool
) -> None:
    from ai_coach.agenda.service import survey_event

    if archived:
        put_form(conn, archived=True)
    event_id = stored(conn)
    with pytest.raises(AgendaError, match="get_forms"):
        survey_event(conn, event_id, "form:temp")
    assert survey_of(conn, event_id) is None


def test_survey_event_unknown_ready_survey_on_checkin_is_error(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    event_id = stored(conn, kind="checkin", category=None, survey="feel")
    with pytest.raises(AgendaError):
        survey_event(conn, event_id, "мусор")
    assert survey_of(conn, event_id) == "feel"


@pytest.mark.parametrize("status", ["removed", "cancelled"])
def test_survey_event_inactive_is_error_and_keeps_survey(
    conn: sqlite3.Connection, status: str
) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn, status=status, calendar_uid="u1")
    with pytest.raises(AgendaError, match=status):
        survey_event(conn, event_id, "form:temp")
    assert survey_of(conn, event_id) is None


def test_survey_event_unknown_event_is_error(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    with pytest.raises(AgendaError):
        survey_event(conn, 999, None)


def test_survey_event_repeating_event_is_allowed(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    event_id = stored(conn, kind="checkin", category=None, repeat="daily", survey="feel")
    assert survey_event(conn, event_id, "evening") == "evening"
    assert survey_of(conn, event_id) == "evening"


def test_survey_event_repeat_change_is_seen_in_every_day_including_past(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.agenda.service import agenda_by_day, survey_event

    put_form(conn)
    event_id = stored(
        conn,
        kind="checkin",
        category=None,
        repeat="daily",
        survey="feel",
        date="2026-10-08",
        start_at="2026-10-08T09:00:00",
        end_at="2026-10-08T09:10:00",
    )
    survey_event(conn, event_id, "form:temp")
    rows = [r for r in agenda_by_day(conn, "2026-10-08", "2026-10-12") if r["id"] == event_id]
    assert [r["date"] for r in rows] == [f"2026-10-{d:02d}" for d in range(8, 13)]
    assert {r["survey"] for r in rows} == {"form:temp"}


def test_survey_event_checkin_empty_value_error_text(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    event_id = stored(conn, kind="checkin", category=None, survey="feel")
    with pytest.raises(AgendaError) as err:
        survey_event(conn, event_id, None)
    assert str(err.value) == "у чек-ина нужен опросник."


def test_survey_event_change_is_visible_in_new_connection(
    conn: sqlite3.Connection, tmp_path: Any
) -> None:
    from ai_coach.agenda.service import survey_event
    from ai_coach.store.db import open_db

    put_form(conn)
    event_id = stored(conn)
    survey_event(conn, event_id, "form:temp")
    other = open_db(tmp_path / "coach.db")
    try:
        row = get_event(other, event_id)
        assert row is not None
        assert row["survey"] == "form:temp"
    finally:
        other.close()


def test_survey_event_does_not_touch_note_or_title(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn, note="была", title="Пункт")
    survey_event(conn, event_id, "form:temp")
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["note"], row["title"]) == ("была", "Пункт")


def test_survey_event_spaces_remove_form_of_task(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn, survey="form:temp")
    assert survey_event(conn, event_id, "  ") is None
    assert survey_of(conn, event_id) is None


def test_survey_event_spaces_on_checkin_is_error_and_keeps_survey(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    event_id = stored(conn, kind="checkin", category=None, survey="feel")
    with pytest.raises(AgendaError, match="у чек-ина нужен опросник"):
        survey_event(conn, event_id, "  ")
    assert survey_of(conn, event_id) == "feel"


def test_survey_event_same_value_returns_it_unchanged(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn)
    event_id = stored(conn, survey="form:temp")
    assert survey_event(conn, event_id, "form:temp") == "form:temp"
    assert survey_of(conn, event_id) == "form:temp"


def test_survey_event_same_value_of_archived_form_is_not_error(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.service import survey_event

    put_form(conn, archived=True)
    event_id = stored(conn, survey="form:temp")
    assert survey_event(conn, event_id, "form:temp") == "form:temp"
    assert survey_of(conn, event_id) == "form:temp"
