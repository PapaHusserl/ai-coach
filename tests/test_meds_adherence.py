"""Шаг П19, сценарий С5: счёт пропусков курсов — meds_adherence и MCP get_meds(date_from, date_to).

Числа и названия курсов выдуманные."""

import sqlite3
from typing import Any

import pytest
from fake_clock import freeze
from mcp.server.mcpserver.exceptions import ToolError
from mcp_fakes import call, rows

from ai_coach.store.intake import delete_intake, log_intake
from ai_coach.store.meds import add_med
from ai_coach.store.plans import add_planned_workout

NOW = "2026-10-01 08:00:00"
TODAY = "2026-10-05"


def day(number: int) -> str:
    return f"2026-10-{number:02d}"


def new_med(conn: sqlite3.Connection, name: str, schedule: str = "daily", **fields: Any) -> int:
    base = {
        "name": name,
        "kind": "vitamin",
        "dose": 25.0,
        "unit": "mcg",
        "schedule": schedule,
        "start_date": day(1),
        "end_date": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    return add_med(conn, {**base, **fields})


def take(conn: sqlite3.Connection, med_id: int, number: int) -> int:
    values = {"item_id": med_id, "date": day(number), "taken_at": f"{day(number)} 09:00:00"}
    return log_intake(conn, values, "med")


def workout(conn: sqlite3.Connection, number: int, status: str = "approved") -> None:
    row = {"date": day(number), "sport": "run", "name": "т", "workout_json": {}, "status": status}
    add_planned_workout(conn, row)


def adherence(conn: sqlite3.Connection, first: int = 1, last: int = 5) -> list[dict[str, Any]]:
    from ai_coach.meds import meds_adherence

    return meds_adherence(conn, day(first), day(last), TODAY)


def of(result: list[dict[str, Any]], med_id: int) -> dict[str, Any]:
    found = next((r for r in result if r["id"] == med_id), None)
    if found is None:  # курс без положенных дней может не попасть в ответ - это те же нули
        return counts(0, 0, [])
    return {k: found[k] for k in ("planned_days", "taken_days", "missed_days", "missed_dates")}


def counts(planned: int, taken: int, missed: list[str]) -> dict[str, Any]:
    return {
        "planned_days": planned,
        "taken_days": taken,
        "missed_days": len(missed),
        "missed_dates": missed,
    }


# --- meds_adherence: daily ---


def test_daily_course_counts_planned_taken_missed(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А", end_date=day(5))
    for number in (1, 2, 4):
        take(conn, med, number)
    assert of(adherence(conn), med) == counts(4, 3, [day(3)])


def test_today_is_not_counted_even_if_not_taken(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А")
    assert of(adherence(conn, 4, 5), med) == counts(1, 0, [day(4)])


def test_today_taken_is_not_counted_either(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А")
    take(conn, med, 5)
    assert of(adherence(conn, 4, 5), med) == counts(1, 0, [day(4)])


def test_period_in_the_future_is_not_counted(conn: sqlite3.Connection) -> None:
    from ai_coach.meds import meds_adherence

    med = new_med(conn, "курс А")
    result = meds_adherence(conn, day(4), day(20), TODAY)
    assert of(result, med) == counts(1, 0, [day(4)])


def test_course_all_taken_has_no_misses(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А")
    for number in (1, 2, 3, 4):
        take(conn, med, number)
    assert of(adherence(conn), med) == counts(4, 4, [])


def test_several_intakes_a_day_count_once(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А")
    take(conn, med, 2)
    take(conn, med, 2)
    assert of(adherence(conn, 2, 3), med) == counts(2, 1, [day(3)])


def test_deleted_intake_is_not_counted(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А")
    take(conn, med, 1)
    gone = take(conn, med, 2)
    delete_intake(conn, gone, "2026-10-03 10:00:00", "med")
    assert of(adherence(conn, 1, 3), med) == counts(3, 1, [day(2), day(3)])


def test_supplement_intake_with_same_id_is_not_a_course_intake(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А")
    log_intake(conn, {"item_id": med, "date": day(1), "taken_at": f"{day(1)} 09:00:00"})
    assert of(adherence(conn, 1, 1), med) == counts(1, 0, [day(1)])


def test_course_borders_clip_planned_days(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А", start_date=day(2), end_date=day(3))
    assert of(adherence(conn, 1, 5), med) == counts(2, 0, [day(2), day(3)])


def test_period_clips_planned_days(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А", start_date="2026-09-20")
    assert of(adherence(conn, 2, 3), med) == counts(2, 0, [day(2), day(3)])


def test_missed_dates_are_sorted_ascending(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А")
    take(conn, med, 2)
    assert of(adherence(conn), med)["missed_dates"] == [day(1), day(3), day(4)]


def test_intake_of_other_course_does_not_count(conn: sqlite3.Connection) -> None:
    first = new_med(conn, "курс А")
    second = new_med(conn, "курс Б")
    take(conn, first, 1)
    result = adherence(conn, 1, 1)
    assert of(result, first) == counts(1, 1, [])
    assert of(result, second) == counts(1, 0, [day(1)])


def test_course_not_started_in_period_is_not_planned(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "курс А", start_date=day(8))
    assert of(adherence(conn, 1, 5), med)["planned_days"] == 0


# --- meds_adherence: тренировочные курсы ---


@pytest.mark.parametrize("schedule", ["training_day", "before", "after"])
def test_training_course_plans_only_workout_days(conn: sqlite3.Connection, schedule: str) -> None:
    med = new_med(conn, "тренировочный", schedule)
    workout(conn, 2)
    workout(conn, 3)
    take(conn, med, 2)
    assert of(adherence(conn), med) == counts(2, 1, [day(3)])


def test_training_course_cancelled_workout_is_not_a_planned_day(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "тренировочный", "after")
    workout(conn, 2)
    workout(conn, 3, "cancelled")
    assert of(adherence(conn), med) == counts(1, 0, [day(2)])


def test_training_course_draft_workout_counts_as_planned_day(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "тренировочный", "after")
    workout(conn, 2, "draft")
    assert of(adherence(conn), med) == counts(1, 0, [day(2)])


def test_training_course_without_workouts_has_nothing_planned(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "тренировочный", "training_day")
    assert of(adherence(conn), med) == counts(0, 0, [])


def test_two_workouts_a_day_count_one_planned_day(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "тренировочный", "after")
    workout(conn, 2)
    workout(conn, 2)
    assert of(adherence(conn), med)["planned_days"] == 1


def test_training_course_workout_today_is_not_counted(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "тренировочный", "after")
    workout(conn, 5)
    assert of(adherence(conn), med)["planned_days"] == 0


def test_training_course_workout_outside_course_is_not_planned(conn: sqlite3.Connection) -> None:
    med = new_med(conn, "тренировочный", "after", start_date=day(3))
    workout(conn, 2)
    workout(conn, 4)
    assert of(adherence(conn), med) == counts(1, 0, [day(4)])


def test_daily_and_training_courses_are_counted_separately(conn: sqlite3.Connection) -> None:
    daily = new_med(conn, "ежедневный")
    training = new_med(conn, "тренировочный", "after")
    workout(conn, 2)
    result = adherence(conn)
    assert of(result, daily)["planned_days"] == 4
    assert of(result, training)["planned_days"] == 1


def test_deleted_course_is_not_in_result(conn: sqlite3.Connection) -> None:
    from ai_coach.store.meds import delete_med

    med = new_med(conn, "курс А")
    delete_med(conn, med, "2026-10-03 10:00:00")
    assert [r["id"] for r in adherence(conn)] == []


# --- MCP get_meds ---


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch, f"{TODAY} 12:00:00")


def test_mcp_period_gives_adherence_fields(conn: sqlite3.Connection, clock: None) -> None:
    med = new_med(conn, "курс А", end_date=day(5))
    for number in (1, 2, 4):
        take(conn, med, number)
    found = rows(conn, "get_meds", date_from=day(1), date_to=day(5))
    assert [r["id"] for r in found] == [med]
    assert of(found, med) == counts(4, 3, [day(3)])


def test_mcp_period_keeps_course_fields(conn: sqlite3.Connection, clock: None) -> None:
    new_med(conn, "курс А")
    row = rows(conn, "get_meds", date_from=day(1), date_to=day(5))[0]
    assert (row["name"], row["kind"], row["dose"], row["unit"]) == (
        "курс А",
        "vitamin",
        25.0,
        "mcg",
    )


@pytest.mark.parametrize("args", [{}, {"date": day(3)}])
def test_mcp_old_calls_have_no_adherence_fields(
    conn: sqlite3.Connection, clock: None, args: dict[str, Any]
) -> None:
    new_med(conn, "курс А")
    for row in rows(conn, "get_meds", **args):
        for key in ("planned_days", "taken_days", "missed_days", "missed_dates"):
            assert key not in row


def test_mcp_old_call_with_date_still_has_taken(conn: sqlite3.Connection, clock: None) -> None:
    med = new_med(conn, "курс А")
    take(conn, med, 3)
    assert rows(conn, "get_meds", date=day(3))[0]["taken"] is True


def test_mcp_period_is_capped_at_92_days(conn: sqlite3.Connection, clock: None) -> None:
    new_med(conn, "курс А")
    with pytest.raises(ToolError):
        call(conn, "get_meds", date_from="2026-06-01", date_to="2026-10-01")


def test_mcp_period_of_92_days_is_allowed(conn: sqlite3.Connection, clock: None) -> None:
    new_med(conn, "курс А")
    assert rows(conn, "get_meds", date_from="2026-07-04", date_to="2026-10-03")


def test_mcp_period_bad_date_is_refused(conn: sqlite3.Connection, clock: None) -> None:
    with pytest.raises(ToolError, match="YYYY-MM-DD"):
        call(conn, "get_meds", date_from="01.10.2026", date_to=day(5))


def test_mcp_period_end_before_start_is_refused(conn: sqlite3.Connection, clock: None) -> None:
    with pytest.raises(ToolError):
        call(conn, "get_meds", date_from=day(5), date_to=day(1))


@pytest.mark.parametrize(
    "args",
    [
        {"date_from": day(1)},
        {"date_to": day(5)},
        {"date": day(3), "date_from": day(1), "date_to": day(5)},
        {"date": day(3), "date_from": day(1)},
        {"date": day(3), "date_to": day(5)},
    ],
)
def test_mcp_incomplete_or_mixed_period_is_refused_with_text(
    conn: sqlite3.Connection, clock: None, args: dict[str, Any]
) -> None:
    new_med(conn, "курс А")
    with pytest.raises(ToolError, match="Период: date_from и date_to вместе, без date.") as err:
        call(conn, "get_meds", **args)
    text = str(err.value)
    assert text.endswith("без date.")
    assert not text.endswith("date.XX")
    assert "XXПериод" not in text


def test_adherence_rows_have_no_taken_field(conn: sqlite3.Connection) -> None:
    new_med(conn, "курс А")
    assert all("taken" not in r for r in adherence(conn))


def test_mcp_period_rows_have_no_taken_field(conn: sqlite3.Connection, clock: None) -> None:
    new_med(conn, "курс А")
    assert all("taken" not in r for r in rows(conn, "get_meds", date_from=day(1), date_to=day(5)))


def test_mcp_before_four_am_yesterday_is_today_and_not_a_miss(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze(monkeypatch, "2026-10-06 01:30:00")
    med = new_med(conn, "курс А")
    found = rows(conn, "get_meds", date_from=day(1), date_to=day(6))
    assert of(found, med) == counts(4, 0, [day(1), day(2), day(3), day(4)])


def test_mcp_after_four_am_yesterday_is_a_miss(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze(monkeypatch, "2026-10-06 04:00:00")
    med = new_med(conn, "курс А")
    found = rows(conn, "get_meds", date_from=day(1), date_to=day(6))
    assert of(found, med)["planned_days"] == 5


def test_mcp_period_shows_slot(conn: sqlite3.Connection, clock: None) -> None:
    new_med(conn, "курс А", slot="evening")
    assert rows(conn, "get_meds", date_from=day(1), date_to=day(5))[0]["slot"] == "evening"


@pytest.mark.parametrize("args", [{}, {"date": day(3)}])
def test_mcp_shows_slot_on_old_calls_too(
    conn: sqlite3.Connection, clock: None, args: dict[str, Any]
) -> None:
    new_med(conn, "курс А", slot="morning")
    assert rows(conn, "get_meds", **args)[0]["slot"] == "morning"
