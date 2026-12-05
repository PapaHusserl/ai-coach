import sqlite3
from typing import Any

import pytest
from workload_fakes import stored_event

from ai_coach.store.workload import replace_calendar_window, upsert_counter
from ai_coach.workload.claude import CLAUDE_COUNTERS
from ai_coach.workload.service import workload_day, workload_series

WED = "2026-10-07"
THU = "2026-10-08"
SAT = "2026-10-10"
SUN = "2026-10-11"


def put(conn: sqlite3.Connection, *events: dict[str, Any]) -> None:
    replace_calendar_window(conn, "2026-10-01", "2026-10-31", list(events))


def slot(start: str, end: str, category: str = "work", uid: str | None = None, **fields: Any):
    """start/end вида '2026-10-07 10:00'."""
    return stored_event(
        category,
        uid=uid or f"u-{start}-{end}",
        start_at=start.replace(" ", "T") + ":00",
        end_at=end.replace(" ", "T") + ":00",
        **fields,
    )


def test_demand_hours_split_work_hours(conn: sqlite3.Connection) -> None:
    put(
        conn,
        slot(f"{WED} 10:00", f"{WED} 11:00", demand="challenge"),
        slot(f"{WED} 11:00", f"{WED} 12:00", demand="hindrance"),
    )
    day = workload_day(conn, WED)
    assert day["challenge_hours"] == pytest.approx(1.0)
    assert day["hindrance_hours"] == pytest.approx(1.0)
    assert day["work_hours"] == pytest.approx(2.0)


def test_overlapping_challenge_events_are_united(conn: sqlite3.Connection) -> None:
    put(
        conn,
        slot(f"{WED} 10:00", f"{WED} 12:00", demand="challenge"),
        slot(f"{WED} 11:00", f"{WED} 13:00", demand="challenge"),
    )
    day = workload_day(conn, WED)
    assert day["challenge_hours"] == pytest.approx(3.0)
    assert day["hindrance_hours"] == 0


def test_overlapping_hindrance_events_are_united(conn: sqlite3.Connection) -> None:
    put(
        conn,
        slot(f"{WED} 10:00", f"{WED} 11:30", demand="hindrance"),
        slot(f"{WED} 11:00", f"{WED} 12:00", demand="hindrance"),
    )
    assert workload_day(conn, WED)["hindrance_hours"] == pytest.approx(2.0)


@pytest.mark.parametrize("fields", [{"status": "cancelled"}, {"my_status": "declined"}])
def test_cancelled_or_declined_event_gives_no_demand_hours(
    conn: sqlite3.Connection, fields: dict[str, str]
) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00", demand="challenge", **fields))
    day = workload_day(conn, WED)
    assert day["challenge_hours"] == 0
    assert day["hindrance_hours"] == 0


def test_all_day_event_gives_no_demand_hours(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 00:00", f"{THU} 00:00", all_day=True, demand="challenge"))
    assert workload_day(conn, WED)["challenge_hours"] == 0


def test_event_without_demand_is_in_neither_demand_column(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00"))
    day = workload_day(conn, WED)
    assert day["work_hours"] == pytest.approx(1.0)
    assert day["challenge_hours"] == 0
    assert day["hindrance_hours"] == 0


def test_demand_of_non_work_event_is_not_counted(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00", "personal", demand="challenge"))
    assert workload_day(conn, WED)["challenge_hours"] == 0


def test_demand_hours_are_clipped_to_the_day(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 23:00", f"{THU} 02:00", demand="challenge"))
    assert workload_day(conn, WED)["challenge_hours"] == pytest.approx(1.0)
    assert workload_day(conn, THU)["challenge_hours"] == pytest.approx(2.0)


def test_day_without_events_has_zero_demand_hours(conn: sqlite3.Connection) -> None:
    day = workload_day(conn, WED)
    assert day["challenge_hours"] == 0.0
    assert day["hindrance_hours"] == 0.0


def test_events_list_carries_demand(conn: sqlite3.Connection) -> None:
    put(
        conn,
        slot(f"{WED} 10:00", f"{WED} 11:00", demand="challenge"),
        slot(f"{WED} 12:00", f"{WED} 13:00"),
    )
    found = workload_day(conn, WED, True)["events"]
    assert [e["demand"] for e in found] == ["challenge", None]


def test_day_has_no_event_list_by_default(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00"))
    day = workload_day(conn, WED)
    assert "events" not in day
    assert "claude_repos_names" not in day


def test_day_events_include_all_day_event_started_yesterday(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 00:00", "2026-10-09 00:00", all_day=True, uid="trip"))
    found = workload_day(conn, THU, True)["events"]
    assert [e["all_day"] for e in found] == [True]


def test_day_events_skip_event_that_ended_yesterday(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00"))
    assert workload_day(conn, THU, True)["events"] == []


def test_day_events_look_back_over_two_days(conn: sqlite3.Connection) -> None:
    # событие со вторника 10:00 до четверга 01:00: в четверг в списке и в часах
    put(conn, slot("2026-10-06 10:00", f"{THU} 01:00", uid="long", title="Долгое"))
    day = workload_day(conn, THU, True)
    assert ([e["title"] for e in day["events"]], day["work_hours"]) == (
        ["Долгое"],
        pytest.approx(1.0),
    )


def test_timed_multi_day_event_gives_full_hours_on_middle_day(conn: sqlite3.Connection) -> None:
    put(conn, slot("2026-10-06 10:00", f"{THU} 01:00"))
    day = workload_day(conn, WED)
    assert (day["work_hours"], day["work_evening_hours"]) == (
        pytest.approx(24.0),
        pytest.approx(5.0),
    )


MULTI_DAY = ("2026-10-06 00:00", "2026-10-10 00:00")  # со вторника по пятницу, на весь день


def test_all_day_event_over_several_days_sets_flag_on_last_days(conn: sqlite3.Connection) -> None:
    put(conn, slot(*MULTI_DAY, all_day=True, uid="trip"))
    assert [workload_day(conn, d)["all_day_work"] for d in (THU, "2026-10-09", SAT)] == [
        True,
        True,
        False,
    ]


def test_all_day_event_over_several_days_is_listed_on_last_days(conn: sqlite3.Connection) -> None:
    put(conn, slot(*MULTI_DAY, all_day=True, uid="trip"))
    found = [workload_day(conn, d, True)["events"] for d in (THU, "2026-10-09", SAT)]
    assert [[(e["all_day"], e["start_at"], e["end_at"]) for e in es] for es in found] == [
        [(1, "2026-10-06T00:00:00", "2026-10-10T00:00:00")],
        [(1, "2026-10-06T00:00:00", "2026-10-10T00:00:00")],
        [],
    ]


def test_series_marks_all_days_of_multi_day_event(conn: sqlite3.Connection) -> None:
    put(conn, slot(*MULTI_DAY, all_day=True, uid="trip"))
    rows = workload_series(conn, "2026-10-06", SAT)
    assert [r["all_day_work"] for r in rows] == [True, True, True, True, False]
    assert [r["work_hours"] for r in rows] == [0, 0, 0, 0, 0]


def test_series_starting_inside_multi_day_event_sees_it(conn: sqlite3.Connection) -> None:
    put(conn, slot(*MULTI_DAY, all_day=True, uid="trip"))
    rows = workload_series(conn, THU, SAT)
    assert [r["all_day_work"] for r in rows] == [True, True, False]


def test_event_starting_tomorrow_is_not_in_today(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{THU} 10:00", f"{THU} 11:00"))
    assert workload_day(conn, WED, True)["events"] == []


@pytest.mark.parametrize("fields", [{"status": "cancelled"}, {"my_status": "declined"}])
def test_dropped_multi_day_event_gives_no_flag_but_stays_listed(
    conn: sqlite3.Connection, fields: dict[str, str]
) -> None:
    put(conn, slot(*MULTI_DAY, all_day=True, uid="trip", title="Поездка", **fields))
    day = workload_day(conn, THU, True)
    assert (day["all_day_work"], [e["title"] for e in day["events"]]) == (False, ["Поездка"])


def test_dropped_timed_multi_day_event_gives_no_hours(conn: sqlite3.Connection) -> None:
    put(conn, slot("2026-10-06 10:00", f"{THU} 01:00", status="cancelled"))
    assert workload_day(conn, WED)["work_hours"] == 0


def test_work_hours_sum_of_events(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:30"), slot(f"{WED} 14:00", f"{WED} 15:00"))
    assert workload_day(conn, WED)["work_hours"] == pytest.approx(2.5)


def test_day_without_events_is_zero(conn: sqlite3.Connection) -> None:
    day = workload_day(conn, WED)
    assert day["date"] == WED
    assert day["work_hours"] == 0
    assert day["work_evening_hours"] == 0


def test_overlapping_events_are_united(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 12:00"), slot(f"{WED} 11:00", f"{WED} 13:00"))
    assert workload_day(conn, WED)["work_hours"] == pytest.approx(3.0)


def test_nested_event_does_not_add_hours(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 13:00"), slot(f"{WED} 11:00", f"{WED} 12:00"))
    assert workload_day(conn, WED)["work_hours"] == pytest.approx(3.0)


def test_recurring_instances_count_each_on_own_day(conn: sqlite3.Connection) -> None:
    put(
        conn,
        slot(f"{WED} 10:00", f"{WED} 11:00", uid="series"),
        slot(f"{THU} 10:00", f"{THU} 11:00", uid="series"),
    )
    assert workload_day(conn, WED)["work_hours"] == pytest.approx(1.0)
    assert workload_day(conn, THU)["work_hours"] == pytest.approx(1.0)


def test_all_day_work_event_gives_flag_not_hours(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 00:00", f"{THU} 00:00", all_day=True))
    day = workload_day(conn, WED)
    assert day["all_day_work"] is True
    assert day["work_hours"] == 0


def test_no_all_day_flag_without_all_day_event(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00"))
    assert workload_day(conn, WED)["all_day_work"] is False


def test_all_day_personal_event_does_not_set_work_flag(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 00:00", f"{THU} 00:00", "personal", all_day=True))
    assert workload_day(conn, WED)["all_day_work"] is False


def test_cancelled_event_is_not_counted(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00", status="cancelled"))
    assert workload_day(conn, WED)["work_hours"] == 0


def test_declined_event_is_not_counted(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00", my_status="declined"))
    assert workload_day(conn, WED)["work_hours"] == 0


def test_tentative_event_is_counted(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00", status="tentative", my_status="tentative"))
    assert workload_day(conn, WED)["work_hours"] == pytest.approx(1.0)


def test_event_from_18_30_to_19_30_gives_half_hour_evening(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 18:30", f"{WED} 19:30"))
    day = workload_day(conn, WED)
    assert day["work_hours"] == pytest.approx(1.0)
    assert day["work_evening_hours"] == pytest.approx(0.5)


def test_event_ending_at_19_00_gives_no_evening(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 17:00", f"{WED} 19:00"))
    assert workload_day(conn, WED)["work_evening_hours"] == 0


def test_event_fully_after_19_is_all_evening(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 20:00", f"{WED} 21:30"))
    assert workload_day(conn, WED)["work_evening_hours"] == pytest.approx(1.5)


def test_evening_overlap_is_not_double_counted(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 19:00", f"{WED} 21:00"), slot(f"{WED} 20:00", f"{WED} 22:00"))
    assert workload_day(conn, WED)["work_evening_hours"] == pytest.approx(3.0)


def test_event_across_midnight_is_cut_by_days(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 22:00", f"{THU} 01:00"))
    wed, thu = workload_day(conn, WED), workload_day(conn, THU)
    assert wed["work_hours"] == pytest.approx(2.0)
    assert wed["work_evening_hours"] == pytest.approx(2.0)
    assert thu["work_hours"] == pytest.approx(1.0)
    assert thu["work_evening_hours"] == 0


def test_saturday_is_weekend(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{SAT} 10:00", f"{SAT} 12:00"))
    day = workload_day(conn, SAT)
    assert day["weekend"] is True
    assert day["work_hours"] == pytest.approx(2.0)


def test_sunday_is_weekend(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{SUN} 10:00", f"{SUN} 11:00"))
    assert workload_day(conn, SUN)["weekend"] is True


def test_weekday_is_not_weekend(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 12:00"))
    assert workload_day(conn, WED)["weekend"] is False


def test_personal_and_hobby_have_own_hours(conn: sqlite3.Connection) -> None:
    put(
        conn,
        slot(f"{WED} 10:00", f"{WED} 11:00", "personal"),
        slot(f"{WED} 12:00", f"{WED} 14:00", "hobby"),
    )
    day = workload_day(conn, WED)
    assert day["personal_hours"] == pytest.approx(1.0)
    assert day["hobby_hours"] == pytest.approx(2.0)
    assert day["work_hours"] == 0


def test_personal_events_follow_same_rules(conn: sqlite3.Connection) -> None:
    put(
        conn,
        slot(f"{WED} 10:00", f"{WED} 12:00", "personal"),
        slot(f"{WED} 11:00", f"{WED} 13:00", "personal"),
        slot(f"{WED} 15:00", f"{WED} 16:00", "personal", status="cancelled"),
    )
    assert workload_day(conn, WED)["personal_hours"] == pytest.approx(3.0)


def test_unknown_calendar_events_are_not_in_load(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 12:00", "unknown"))
    day = workload_day(conn, WED)
    assert (day["work_hours"], day["personal_hours"], day["hobby_hours"]) == (0, 0, 0)


def test_work_events_do_not_mix_with_other_categories(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 10:00", f"{WED} 11:00"), slot(f"{WED} 10:00", f"{WED} 12:00", "hobby"))
    assert workload_day(conn, WED)["work_hours"] == pytest.approx(1.0)


def test_day_has_counters_of_that_day(conn: sqlite3.Connection) -> None:
    for kind, value in (("todo_closed", 3), ("grooming_done", 5)):
        upsert_counter(
            conn,
            {
                "date": WED,
                "kind": kind,
                "value": value,
                "source": "x",
                "raw_json": {},
                "synced_at": "2026-10-08T10:00:00",
            },
        )
    day = workload_day(conn, WED)
    assert day["todo_closed"] == 3
    assert day["grooming_done"] == 5


def test_missing_counter_is_none(conn: sqlite3.Connection) -> None:
    assert workload_day(conn, WED)["todo_open"] is None


def test_claude_counters_are_integers_in_day_and_series(conn: sqlite3.Connection) -> None:
    for kind in CLAUDE_COUNTERS:
        upsert_counter(
            conn,
            {
                "date": WED,
                "kind": kind,
                "value": 3.0,
                "source": "claude",
                "raw_json": None,
                "synced_at": "2026-10-08T10:00:00",
            },
        )
    for row in (workload_day(conn, WED), workload_series(conn, WED, WED)[0]):
        for kind in CLAUDE_COUNTERS:
            assert row[kind] == 3
            assert isinstance(row[kind], int)


def test_claude_counters_without_data_are_none(conn: sqlite3.Connection) -> None:
    day = workload_day(conn, WED)
    assert [day[kind] for kind in CLAUDE_COUNTERS] == [None] * len(CLAUDE_COUNTERS)
    assert workload_series(conn, WED, WED)[0]["claude_prompts"] is None


def counter(conn: sqlite3.Connection, kind: str, value: float, source: str = "screen") -> None:
    upsert_counter(
        conn,
        {
            "date": WED,
            "kind": kind,
            "value": value,
            "source": source,
            "raw_json": None,
            "synced_at": "2026-10-08T10:00:00",
        },
    )


def test_screen_hours_keep_fraction(conn: sqlite3.Connection) -> None:
    counter(conn, "screen_work_hours", 2.25)
    day = workload_series(conn, WED, WED)[0]
    assert day["screen_work_hours"] == 2.25
    assert isinstance(day["screen_work_hours"], float)


def test_demand_counters_are_float_and_none_without_data(conn: sqlite3.Connection) -> None:
    assert workload_series(conn, WED, WED)[0]["screen_challenge_hours"] is None
    counter(conn, "screen_challenge_hours", 1.5)
    day = workload_series(conn, WED, WED)[0]
    assert day["screen_challenge_hours"] == 1.5
    assert isinstance(day["screen_challenge_hours"], float)
    assert day["screen_hindrance_hours"] is None


def test_all_six_screen_counters_are_in_the_row(conn: sqlite3.Connection) -> None:
    expected = {
        "screen_work_hours": 3.5,
        "screen_hobby_hours": 1.25,
        "screen_browser_hours": 0.75,
        "screen_evening_hours": 2.5,
        "screen_work_evening_hours": 1.75,
        "screen_challenge_hours": 1.5,
        "screen_hindrance_hours": 0.5,
        "screen_switches_hour": 6.5,
        "screen_stretch_hours": 2.25,
    }
    for kind, value in expected.items():
        counter(conn, kind, value)
    day = workload_series(conn, WED, WED)[0]
    assert {k: v for k, v in day.items() if k.startswith("screen_")} == expected


def test_work_evening_counter_is_a_float(conn: sqlite3.Connection) -> None:
    counter(conn, "screen_work_evening_hours", 2)
    day = workload_series(conn, WED, WED)[0]
    assert day["screen_work_evening_hours"] == 2
    assert isinstance(day["screen_work_evening_hours"], float)


def test_screen_zero_stays_zero_not_none(conn: sqlite3.Connection) -> None:
    counter(conn, "screen_work_hours", 0)
    assert workload_series(conn, WED, WED)[0]["screen_work_hours"] == 0


def test_todo_counter_stays_int_next_to_screen_hours(conn: sqlite3.Connection) -> None:
    counter(conn, "todo_open", 4, "todo")
    counter(conn, "screen_work_hours", 2.25)
    day = workload_series(conn, WED, WED)[0]
    assert day["todo_open"] == 4
    assert isinstance(day["todo_open"], int)


def test_series_without_screen_counters_has_none_fields(conn: sqlite3.Connection) -> None:
    day = workload_series(conn, WED, WED)[0]
    for kind in (
        "screen_work_hours",
        "screen_hobby_hours",
        "screen_browser_hours",
        "screen_evening_hours",
        "screen_work_evening_hours",
    ):
        assert day[kind] is None


def test_screen_counter_of_another_day_is_not_taken(conn: sqlite3.Connection) -> None:
    counter(conn, "screen_work_hours", 2.0)
    assert workload_series(conn, THU, THU)[0]["screen_work_hours"] is None


def test_series_has_row_per_day_in_order(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{THU} 10:00", f"{THU} 11:00"))
    series = workload_series(conn, WED, SAT)
    assert [d["date"] for d in series] == [WED, THU, "2026-10-09", SAT]
    assert [d["work_hours"] for d in series] == [0, pytest.approx(1.0), 0, 0]


def test_series_includes_midnight_tail_of_previous_day_event(conn: sqlite3.Connection) -> None:
    put(conn, slot(f"{WED} 23:00", f"{THU} 02:00"))
    assert workload_series(conn, THU, THU)[0]["work_hours"] == pytest.approx(2.0)
