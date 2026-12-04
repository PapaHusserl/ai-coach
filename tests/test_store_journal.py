import sqlite3
from typing import Any

import pytest

from ai_coach.store.journal import (
    add_food,
    add_sync_log,
    add_weight,
    add_who5,
    last_sync_log,
    last_who5,
    list_food,
    list_weights,
    list_who5,
    sync_runs_on,
    update_food,
)


def test_weight_roundtrip(conn: sqlite3.Connection) -> None:
    wid = add_weight(conn, {"measured_at": "2026-03-10T07:00:00", "weight_kg": 81.4})
    rows = list_weights(conn, "2026-03-10", "2026-03-10")
    row = {"id": wid, "measured_at": "2026-03-10T07:00:00", "weight_kg": 81.4, "deleted_at": None}
    assert rows == [row]


def test_weights_inclusive_by_date_sorted_by_time_then_id(conn: sqlite3.Connection) -> None:
    add_weight(conn, {"measured_at": "2026-03-09T23:59:00", "weight_kg": 1.0})
    late = add_weight(conn, {"measured_at": "2026-03-11T22:00:00", "weight_kg": 2.0})
    early = add_weight(conn, {"measured_at": "2026-03-10T00:00:00", "weight_kg": 3.0})
    same_a = add_weight(conn, {"measured_at": "2026-03-11T06:00:00", "weight_kg": 4.0})
    same_b = add_weight(conn, {"measured_at": "2026-03-11T06:00:00", "weight_kg": 5.0})
    add_weight(conn, {"measured_at": "2026-03-12T00:00:00", "weight_kg": 6.0})
    rows = list_weights(conn, "2026-03-10", "2026-03-11")
    assert [r["id"] for r in rows] == [early, same_a, same_b, late]


def test_weight_log_has_no_raw_json_column(conn: sqlite3.Connection) -> None:
    # Вес вводится руками, не из Garmin.
    columns = {r[1] for r in conn.execute("PRAGMA table_info(weight_log)").fetchall()}
    assert "raw_json" not in columns


def test_food_saved_as_raw_text_without_macros(conn: sqlite3.Connection) -> None:
    fid = add_food(conn, {"logged_at": "2026-03-10T08:00:00", "text": "овсянка, 2 яйца"})
    row = list_food(conn, "2026-03-10", "2026-03-10")[0]
    assert row["id"] == fid
    assert row["text"] == "овсянка, 2 яйца"
    assert row["kcal"] is None
    assert row["protein_g"] is None
    assert row["fat_g"] is None
    assert row["carbs_g"] is None


def test_food_update_sets_macros_keeps_text(conn: sqlite3.Connection) -> None:
    fid = add_food(conn, {"logged_at": "2026-03-10T08:00:00", "text": "каша"})
    other = add_food(conn, {"logged_at": "2026-03-10T09:00:00", "text": "чай"})
    update_food(conn, fid, {"kcal": 350.0, "protein_g": 12.0, "fat_g": 6.0, "carbs_g": 60.0})
    rows = {r["id"]: r for r in list_food(conn, "2026-03-10", "2026-03-10")}
    assert rows[fid]["text"] == "каша"
    assert rows[fid]["kcal"] == 350.0
    assert rows[fid]["protein_g"] == 12.0
    assert rows[fid]["fat_g"] == 6.0
    assert rows[fid]["carbs_g"] == 60.0
    assert rows[other]["kcal"] is None


def test_food_inclusive_by_date_sorted(conn: sqlite3.Connection) -> None:
    add_food(conn, {"logged_at": "2026-03-09T23:00:00", "text": "a"})
    dinner = add_food(conn, {"logged_at": "2026-03-11T19:00:00", "text": "b"})
    breakfast = add_food(conn, {"logged_at": "2026-03-10T08:00:00", "text": "c"})
    add_food(conn, {"logged_at": "2026-03-12T08:00:00", "text": "d"})
    rows = list_food(conn, "2026-03-10", "2026-03-11")
    assert [r["id"] for r in rows] == [breakfast, dinner]


def test_last_sync_log_empty_is_none(conn: sqlite3.Connection) -> None:
    assert last_sync_log(conn) is None


def test_last_sync_log_skips_weather_rows(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-11-22T10:00:00", "kind": "workload", "status": "ok"})
    add_sync_log(conn, {"started_at": "2026-11-22T10:00:01", "kind": "weather", "status": "error"})
    row = last_sync_log(conn)
    assert row is not None
    assert row["kind"] == "workload"


def test_last_sync_log_skips_kp_rows(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-11-22T10:00:00", "kind": "workload", "status": "ok"})
    add_sync_log(conn, {"started_at": "2026-11-22T10:00:01", "kind": "kp", "status": "error"})
    row = last_sync_log(conn)
    assert row is not None
    assert row["kind"] == "workload"


def test_last_sync_log_only_kp_rows_is_none(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-11-22T10:00:01", "kind": "kp", "status": "ok"})
    assert last_sync_log(conn) is None


def test_last_sync_log_only_weather_rows_is_none(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-11-22T10:00:01", "kind": "weather", "status": "ok"})
    assert last_sync_log(conn) is None


def test_last_sync_log_returns_latest_by_id(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-03-11T00:00:00", "kind": "sync", "status": "ok"})
    last = add_sync_log(
        conn,
        {
            "started_at": "2026-03-10T00:00:00",
            "finished_at": "2026-03-10T00:01:00",
            "kind": "import",
            "status": "error",
            "message": "429",
        },
    )
    row = last_sync_log(conn)
    assert row is not None
    assert row["id"] == last
    assert row["kind"] == "import"
    assert row["status"] == "error"
    assert row["message"] == "429"
    assert row["finished_at"] == "2026-03-10T00:01:00"


# --- шаг 22: sync_runs_on ---


def test_sync_runs_on_is_zero_for_empty_log(conn: sqlite3.Connection) -> None:
    assert sync_runs_on(conn, "2026-03-10") == 0


def test_sync_runs_on_counts_sync_of_the_day_in_both_formats(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-03-10T06:00:00", "kind": "sync", "status": "ok"})
    add_sync_log(conn, {"started_at": "2026-03-10 12:00:00", "kind": "sync", "status": "ok"})
    assert sync_runs_on(conn, "2026-03-10") == 2


def test_sync_runs_on_counts_error_status(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-03-10 06:00:00", "kind": "sync", "status": "error"})
    assert sync_runs_on(conn, "2026-03-10") == 1


def test_sync_runs_on_ignores_import(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-03-10 06:00:00", "kind": "import", "status": "ok"})
    assert sync_runs_on(conn, "2026-03-10") == 0


def test_sync_runs_on_ignores_other_days(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-03-09 23:59:59", "kind": "sync", "status": "ok"})
    add_sync_log(conn, {"started_at": "2026-03-11T00:00:00", "kind": "sync", "status": "ok"})
    assert sync_runs_on(conn, "2026-03-10") == 0


# --- Н12: who5_log ---


def who5_values(
    day: str, at: str = "09:00:00", q1: int = 5, text: str | None = None
) -> dict[str, Any]:
    """Замер: q1 задаётся, остальные ответы по 1; балл сходится с суммой."""
    return {
        "date": day,
        "logged_at": f"{day} {at}",
        "q1": q1,
        "q2": 1,
        "q3": 1,
        "q4": 1,
        "q5": 1,
        "score": (q1 + 4) * 4,
        "text": text,
    }


def test_who5_saves_every_field(conn: sqlite3.Connection) -> None:
    wid = add_who5(conn, who5_values("2026-03-10", "08:30:00", 3, "устал"))
    (row,) = list_who5(conn, "2026-03-10", "2026-03-10")
    assert row == {
        "id": wid,
        "date": "2026-03-10",
        "logged_at": "2026-03-10 08:30:00",
        "q1": 3,
        "q2": 1,
        "q3": 1,
        "q4": 1,
        "q5": 1,
        "score": 28,
        "text": "устал",
    }


def test_who5_text_may_be_empty(conn: sqlite3.Connection) -> None:
    add_who5(conn, who5_values("2026-03-10"))
    assert list_who5(conn, "2026-03-10", "2026-03-10")[0]["text"] is None


def test_who5_list_inclusive_by_date_sorted_by_time(conn: sqlite3.Connection) -> None:
    add_who5(conn, who5_values("2026-03-09"))
    late = add_who5(conn, who5_values("2026-03-11", "22:00:00"))
    early = add_who5(conn, who5_values("2026-03-10", "07:00:00"))
    add_who5(conn, who5_values("2026-03-12"))
    rows = list_who5(conn, "2026-03-10", "2026-03-11")
    assert [r["id"] for r in rows] == [early, late]


def test_last_who5_returns_two_latest_not_after_day_newest_first(conn: sqlite3.Connection) -> None:
    add_who5(conn, who5_values("2026-03-01", q1=1))
    middle = add_who5(conn, who5_values("2026-03-10", q1=2))
    newest = add_who5(conn, who5_values("2026-03-12", q1=3))
    add_who5(conn, who5_values("2026-03-20", q1=4))
    rows = last_who5(conn, "2026-03-12", 2)
    assert [r["id"] for r in rows] == [newest, middle]


def test_last_who5_same_date_takes_later_entry_first(conn: sqlite3.Connection) -> None:
    add_who5(conn, who5_values("2026-03-12", "08:00:00"))
    later = add_who5(conn, who5_values("2026-03-12", "21:00:00"))
    assert last_who5(conn, "2026-03-12", 1)[0]["id"] == later


def test_last_who5_takes_two_entries_by_default(conn: sqlite3.Connection) -> None:
    for day in ("2026-03-01", "2026-03-10", "2026-03-12"):
        add_who5(conn, who5_values(day))
    assert len(last_who5(conn, "2026-03-12")) == 2


def test_last_who5_empty(conn: sqlite3.Connection) -> None:
    assert last_who5(conn, "2026-03-12", 2) == []


def test_who5_rejects_answer_above_five(conn: sqlite3.Connection) -> None:
    values = who5_values("2026-03-10") | {"q1": 6, "score": 40}
    with pytest.raises(sqlite3.IntegrityError):
        add_who5(conn, values)


def test_who5_rejects_negative_answer(conn: sqlite3.Connection) -> None:
    values = who5_values("2026-03-10") | {"q3": -1, "score": 8}
    with pytest.raises(sqlite3.IntegrityError):
        add_who5(conn, values)


def test_who5_rejects_score_not_equal_sum_times_four(conn: sqlite3.Connection) -> None:
    values = who5_values("2026-03-10") | {"score": 99}
    with pytest.raises(sqlite3.IntegrityError):
        add_who5(conn, values)


# --- отметки COVID (Н49, партия 2) ---


def test_list_covid_marks_inclusive_bounds_ascending(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import list_covid_marks, mark_covid

    for day in ("2026-11-18", "2026-10-30", "2026-11-21", "2026-10-31", "2026-11-20"):
        mark_covid(conn, day, f"{day} 12:00:00")
    assert list_covid_marks(conn, "2026-10-31", "2026-11-20") == [
        "2026-10-31",
        "2026-11-18",
        "2026-11-20",
    ]


def test_list_covid_marks_empty_table(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import list_covid_marks

    assert list_covid_marks(conn, "2026-10-31", "2026-11-20") == []


def test_mark_covid_twice_keeps_one_row(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import mark_covid

    mark_covid(conn, "2026-11-20", "2026-11-20 12:00:00")
    mark_covid(conn, "2026-11-20", "2026-11-20 13:00:00")
    assert conn.execute("SELECT COUNT(*) AS n FROM covid_marks").fetchone()["n"] == 1


def test_unmark_covid_removes_row_and_repeat_is_false(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import list_covid_marks, mark_covid, unmark_covid

    mark_covid(conn, "2026-11-20", "2026-11-20 12:00:00")
    assert unmark_covid(conn, "2026-11-20") is True
    assert list_covid_marks(conn, "2026-11-20", "2026-11-20") == []
    assert unmark_covid(conn, "2026-11-20") is False


def test_unmark_covid_keeps_other_days(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import list_covid_marks, mark_covid, unmark_covid

    mark_covid(conn, "2026-11-18", "2026-11-18 12:00:00")
    mark_covid(conn, "2026-11-20", "2026-11-20 12:00:00")
    unmark_covid(conn, "2026-11-20")
    assert list_covid_marks(conn, "2026-11-01", "2026-11-30") == ["2026-11-18"]


def test_first_wellbeing_day_is_the_earliest_date(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import add_wellbeing, first_wellbeing_day

    for day in ("2026-10-09", "2026-10-07", "2026-10-08"):
        add_wellbeing(conn, {"date": day, "logged_at": f"{day} 09:00:00", "score": 3, "text": ""})
    assert first_wellbeing_day(conn) == "2026-10-07"


def test_first_wellbeing_day_without_marks_is_none(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import first_wellbeing_day

    assert first_wellbeing_day(conn) is None


# --- П10: вечерний чек-ин (evening_done) — по времени записи и источнику ---

DAY = "2026-11-08"
NEXT = "2026-11-09"


def feel_row(conn: sqlite3.Connection, logged_at: str, day: str = DAY, **fields: Any) -> None:
    from ai_coach.store.journal import add_wellbeing

    values = {"date": day, "logged_at": logged_at, "score": 3, "text": ""} | fields
    add_wellbeing(conn, values)


def evening_event(conn: sqlite3.Connection, **fields: Any) -> int:
    from workload_fakes import coach_event

    from ai_coach.store.agenda import add_event

    values = coach_event(
        kind="checkin",
        date=DAY,
        start_at=f"{DAY}T22:30:00",
        end_at=f"{DAY}T22:45:00",
        category=None,
        **fields,
    )
    return add_event(conn, values)


def test_evening_done_entry_without_event_at_noon_is_not_evening(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import evening_done

    feel_row(conn, f"{DAY} 12:00:00", mood=3)
    assert evening_done(conn, DAY) is False


def test_evening_done_boundary_2159_no_and_2200_yes(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import evening_done

    feel_row(conn, f"{DAY} 21:59:59", mood=3)
    assert evening_done(conn, DAY) is False
    feel_row(conn, f"{DAY} 22:00:00", mood=3)
    assert evening_done(conn, DAY) is True


@pytest.mark.parametrize("at", ["18:00:00", "20:00:00"])
def test_evening_done_daytime_entries_before_22_are_not_evening(
    conn: sqlite3.Connection, at: str
) -> None:
    from ai_coach.store.journal import evening_done

    feel_row(conn, f"{DAY} {at}", mood=3)
    assert evening_done(conn, DAY) is False


@pytest.mark.parametrize("at", ["01:30:00", "03:59:59"])
def test_evening_done_entry_after_midnight_belongs_to_previous_day(
    conn: sqlite3.Connection, at: str
) -> None:
    from ai_coach.store.journal import evening_done

    feel_row(conn, f"{NEXT} {at}", stress=2)
    assert evening_done(conn, DAY) is True
    assert evening_done(conn, NEXT) is False


def test_evening_done_entry_dated_next_day_at_0400_is_nobodys_evening(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.store.journal import evening_done

    feel_row(conn, f"{NEXT} 04:00:00", day=NEXT, mood=3)
    assert evening_done(conn, DAY) is False
    assert evening_done(conn, NEXT) is False


@pytest.mark.parametrize("field", ["fatigue", "work_thoughts", "flow"])
def test_evening_done_other_scales_alone_do_not_close_evening(
    conn: sqlite3.Connection, field: str
) -> None:
    from ai_coach.store.journal import evening_done

    scales: dict[str, Any] = {field: 1}
    feel_row(conn, f"{DAY} 23:00:00", **scales)
    assert evening_done(conn, DAY) is False


def test_evening_done_old_pult_entry_with_score_only_is_not_evening(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.store.journal import evening_done

    event_id = evening_event(conn, survey="evening")
    feel_row(conn, f"{DAY} 23:00:00", event_id=event_id)
    assert evening_done(conn, DAY) is False


@pytest.mark.parametrize(("at", "expected"), [("23:00:00", True), ("15:00:00", False)])
def test_evening_done_pult_entry_with_mood_without_stress_follows_time(
    conn: sqlite3.Connection, at: str, expected: bool
) -> None:
    from ai_coach.store.journal import evening_done

    event_id = evening_event(conn, survey="evening")
    feel_row(conn, f"{DAY} {at}", event_id=event_id, mood=3)
    assert evening_done(conn, DAY) is expected


@pytest.mark.parametrize("survey", ["evening", None])
def test_evening_done_entry_of_evening_or_legacy_checkin_counts(
    conn: sqlite3.Connection, survey: str | None
) -> None:
    from ai_coach.store.journal import evening_done

    event_id = evening_event(conn, survey=survey)
    feel_row(conn, f"{DAY} 23:00:00", event_id=event_id, mood=3, stress=2)
    assert evening_done(conn, DAY) is True


@pytest.mark.parametrize("survey", ["feel", "form:temp"])
def test_evening_done_entry_of_other_survey_checkin_does_not_count(
    conn: sqlite3.Connection, survey: str
) -> None:
    from ai_coach.store.journal import evening_done

    event_id = evening_event(conn, survey=survey)
    feel_row(conn, f"{DAY} 23:00:00", event_id=event_id, mood=3)
    assert evening_done(conn, DAY) is False


def test_evening_done_entry_of_task_does_not_count(conn: sqlite3.Connection) -> None:
    from workload_fakes import coach_event

    from ai_coach.store.agenda import add_event
    from ai_coach.store.journal import evening_done

    task = add_event(conn, coach_event(date=DAY, start_at=f"{DAY}T10:00:00"))
    feel_row(conn, f"{DAY} 23:00:00", event_id=task, mood=3)
    assert evening_done(conn, DAY) is False


def test_evening_done_entry_of_missing_event_does_not_count(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import evening_done

    conn.execute("PRAGMA foreign_keys = OFF")
    feel_row(conn, f"{DAY} 23:00:00", event_id=9999, mood=3)
    assert evening_done(conn, DAY) is False


def test_evening_done_entry_of_removed_evening_checkin_counts(conn: sqlite3.Connection) -> None:
    from ai_coach.store.journal import evening_done

    event_id = evening_event(conn, survey="evening", status="removed")
    feel_row(conn, f"{DAY} 23:00:00", event_id=event_id, mood=3)
    assert evening_done(conn, DAY) is True


def test_last_sync_log_skips_weather_archive_row(conn: sqlite3.Connection) -> None:
    add_sync_log(conn, {"started_at": "2026-11-22T10:00:00", "kind": "sync", "status": "ok"})
    add_sync_log(
        conn, {"started_at": "2026-11-22T10:00:01", "kind": "weather_archive", "status": "ok"}
    )
    last = last_sync_log(conn)
    assert last is not None
    assert last["kind"] == "sync"
