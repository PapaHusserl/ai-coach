"""get_pult_day: день пульта одним вызовом - пункты с красными (due), журналы дня, привычки, курсы.

Только чтение. Числа в сценариях выдуманные. Момент «сейчас» заморожен: 2026-11-21 в полдень."""

import json
import sqlite3
from typing import Any

import pytest
from fake_clock import freeze
from mcp.server.mcpserver.exceptions import ToolError
from mcp_fakes import call, tool_names
from test_web_training import activity, actual, workout
from workload_fakes import coach_event

from ai_coach.mcp_server import server  # noqa: F401 - модули ai_coach.* до freeze
from ai_coach.store.agenda import add_event, mark_done
from ai_coach.store.forms import add_form, add_form_entry
from ai_coach.store.habits import add_habit, mark_habit
from ai_coach.store.intake import log_intake
from ai_coach.store.journal import add_focus, add_food, add_slip, add_wellbeing
from ai_coach.store.meds import add_med
from ai_coach.store.sport_nutrition import add_supplement
from ai_coach.store.wake import set_wake

NOW = "2026-11-21 12:00:00"
DAY = "2026-11-20"  # вчера: все пункты прошедшие
TODAY = "2026-11-21"
SECTIONS = (
    "items",
    "forms",
    "focus",
    "slips",
    "pvt",
    "food",
    "wellbeing",
    "supplements",
    "meds_taken",
    "habits",
    "meds",
)
STAMP = "2026-11-01 10:00:00"


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch, NOW)


def pult(conn: sqlite3.Connection, day: str = DAY) -> dict[str, Any]:
    return call(conn, "get_pult_day", date=day)


def item(conn: sqlite3.Connection, start: str, end: str, day: str = DAY, **fields: Any) -> int:
    values = coach_event(date=day, start_at=f"{day}T{start}:00", end_at=f"{day}T{end}:00", **fields)
    return add_event(conn, values)


def checkin(conn: sqlite3.Connection, survey: str, start: str = "20:00", end: str = "20:15") -> int:
    return item(conn, start, end, kind="checkin", category=None, survey=survey)


def row_of(result: dict[str, Any], event_id: int) -> dict[str, Any]:
    return next(r for r in result["items"]["rows"] if r["id"] == event_id)


def due_of(conn: sqlite3.Connection, event_id: int, day: str = DAY) -> bool:
    return row_of(pult(conn, day), event_id)["due"]


def temp_form(conn: sqlite3.Connection) -> None:
    field = {
        "key": "t",
        "type": "number",
        "label": "Температура",
        "unit": "°C",
        "min": 34,
        "max": 43,
    }
    add_form(
        conn,
        {"name": "temp", "title": "Температура", "fields_json": [field], "created_at": STAMP},
    )


def answer(conn: sqlite3.Connection, event_id: int | None) -> None:
    add_form_entry(
        conn,
        {
            "date": DAY,
            "time": "09:00:00",
            "event_id": event_id,
            "form": "temp",
            "values_json": json.dumps({"t": 36.6}),  # числа выдуманные
            "text": "",
        },
    )


def new_supplement(conn: sqlite3.Connection) -> int:
    values = {"name": "креатин", "dose": 5.0, "unit": "g", "schedule": "daily", "created_at": STAMP}
    return add_supplement(conn, values | {"updated_at": STAMP})


def new_med(conn: sqlite3.Connection, name: str = "Витамин D") -> int:
    return add_med(
        conn,
        {
            "name": name,
            "kind": "vitamin",
            "dose": 2000.0,
            "unit": "iu",
            "schedule": "daily",
            "start_date": "2026-11-01",
            "created_at": STAMP,
            "updated_at": STAMP,
        },
    )


def test_tool_exists(conn: sqlite3.Connection) -> None:
    assert "get_pult_day" in tool_names(conn)


def test_t1_empty_database_gives_empty_sections(conn: sqlite3.Connection) -> None:
    result = pult(conn)
    assert result["date"] == DAY
    for name in SECTIONS:
        assert result[name] == {"rows": [], "truncated": False}, name


def test_now_key_is_frozen_moment(conn: sqlite3.Connection) -> None:
    assert pult(conn)["now"].startswith("2026-11-21T12:00:00")


def test_t2_form_answer_is_in_forms_and_clears_due(conn: sqlite3.Connection) -> None:
    temp_form(conn)
    event_id = checkin(conn, "form:temp")
    answer(conn, event_id)
    result = pult(conn)
    assert [r["values"] for r in result["forms"]["rows"]] == [{"t": 36.6}]
    assert row_of(result, event_id)["due"] is False


def test_t3_form_item_without_answer_is_due(conn: sqlite3.Connection) -> None:
    temp_form(conn)
    event_id = checkin(conn, "form:temp")
    assert due_of(conn, event_id) is True


def test_t3_practice_without_mark_is_due_with_done_none(conn: sqlite3.Connection) -> None:
    event_id = item(conn, "09:00", "09:30", kind="practice", category=None, title="Растяжка")
    row = row_of(pult(conn), event_id)
    assert (row["due"], row["done"]) == (True, None)


def test_t3_practice_marked_done_is_not_due(conn: sqlite3.Connection) -> None:
    event_id = item(conn, "09:00", "09:30", kind="practice", category=None)
    mark_done(conn, event_id, DAY, 1, f"{DAY} 09:30:00")
    row = row_of(pult(conn), event_id)
    assert (row["due"], row["done"]) == (False, 1)


def test_t3_practice_marked_skipped_is_not_due(conn: sqlite3.Connection) -> None:
    event_id = item(conn, "09:00", "09:30", kind="practice", category=None)
    mark_done(conn, event_id, DAY, 0, f"{DAY} 09:30:00")
    row = row_of(pult(conn), event_id)
    assert (row["due"], row["done"]) == (False, 0)


def test_t4_item_ending_after_now_is_not_due(conn: sqlite3.Connection) -> None:
    event_id = item(conn, "15:00", "15:30", day=TODAY, kind="practice", category=None)
    assert due_of(conn, event_id, TODAY) is False


def test_t5_habit_without_mark_has_done_none(conn: sqlite3.Connection) -> None:
    add_habit(conn, {"name": "вода", "unit": "стаканов", "created_at": STAMP})
    row = pult(conn)["habits"]["rows"][0]
    assert (row["name"], row["done"]) == ("вода", None)


def test_t5_habit_marked_no_is_false(conn: sqlite3.Connection) -> None:
    habit = add_habit(conn, {"name": "вода", "created_at": STAMP})
    mark_habit(conn, habit, DAY, 0, None, f"{DAY} 21:00:00")
    assert pult(conn)["habits"]["rows"][0]["done"] is False


def test_t5_habit_done_is_true(conn: sqlite3.Connection) -> None:
    habit = add_habit(conn, {"name": "вода", "created_at": STAMP})
    mark_habit(conn, habit, DAY, 1, 6.0, f"{DAY} 21:00:00")
    assert pult(conn)["habits"]["rows"][0]["done"] is True


def test_t5_habit_has_practice_id_and_name(conn: sqlite3.Connection) -> None:
    habit = add_habit(conn, {"name": "вода", "created_at": STAMP})
    add_habit(conn, {"name": "зарядка", "created_at": STAMP})
    practice = conn.execute(
        'INSERT INTO practice (name, kind, minutes, "trigger", steps, created_at, updated_at)'
        f" VALUES ('дыхание', 'breathing', 5, 'стресс 4+', 'вдох 4', '{STAMP}', '{STAMP}')"
    ).lastrowid
    conn.execute("UPDATE habit SET practice_id = ? WHERE id = ?", (practice, habit))
    found = {r["name"]: r for r in pult(conn)["habits"]["rows"]}
    assert (found["вода"]["practice_id"], found["вода"]["practice"]) == (practice, "дыхание")
    assert (found["зарядка"]["practice_id"], found["зарядка"]["practice"]) == (None, None)


def test_t5_habit_with_deleted_practice_has_null_name(conn: sqlite3.Connection) -> None:
    habit = add_habit(conn, {"name": "вода", "created_at": STAMP})
    practice = conn.execute(
        'INSERT INTO practice (name, kind, minutes, "trigger", steps, created_at, updated_at,'
        f" deleted_at) VALUES ('дыхание', 'breathing', 5, 'стресс 4+', 'вдох 4', '{STAMP}',"
        f" '{STAMP}', '{STAMP}')"
    ).lastrowid
    conn.execute("UPDATE habit SET practice_id = ? WHERE id = ?", (practice, habit))
    assert pult(conn)["habits"]["rows"][0]["practice"] is None


def test_t5_draft_habit_is_not_in_pult(conn: sqlite3.Connection) -> None:
    add_habit(conn, {"name": "вода", "created_at": STAMP})
    with conn:
        conn.execute(
            "INSERT INTO habit (name, created_at, updated_at, status) "
            f"VALUES ('ночная', '{STAMP}', '{STAMP}', 'draft')"
        )
    assert [r["name"] for r in pult(conn)["habits"]["rows"]] == ["вода"]


def test_t6_med_without_intake_is_not_taken(conn: sqlite3.Connection) -> None:
    new_med(conn)
    row = pult(conn)["meds"]["rows"][0]
    assert (row["name"], row["taken"]) == ("Витамин D", False)


def test_t6_med_with_intake_is_taken(conn: sqlite3.Connection) -> None:
    med = new_med(conn)
    log_intake(conn, {"item_id": med, "date": DAY, "taken_at": f"{DAY} 08:00:00"}, "med")
    assert pult(conn)["meds"]["rows"][0]["taken"] is True


def test_wake_is_null_without_coach_wake(conn: sqlite3.Connection) -> None:
    assert pult(conn)["wake"] is None


def test_wake_is_day_wake_log(conn: sqlite3.Connection) -> None:
    set_wake(conn, DAY, f"{DAY} 07:10:00", STAMP)
    set_wake(conn, "2026-11-19", "2026-11-19 06:00:00", STAMP)
    assert pult(conn)["wake"] == f"{DAY} 07:10:00"


def test_night_wake_is_null(conn: sqlite3.Connection) -> None:
    set_wake(conn, DAY, f"{DAY} 03:59:00", STAMP)
    assert pult(conn)["wake"] is None


def test_wake_at_cutoff_is_kept(conn: sqlite3.Connection) -> None:
    set_wake(conn, DAY, f"{DAY} 04:00:00", STAMP)
    assert pult(conn)["wake"] == f"{DAY} 04:00:00"


def test_t7_bad_date_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="Дата должна быть YYYY-MM-DD, получено: '20.11'"):
        pult(conn, "20.11")


def test_t8_journal_sections_equal_rows_of_their_tools(conn: sqlite3.Connection) -> None:
    temp_form(conn)
    answer(conn, checkin(conn, "form:temp"))
    add_focus(
        conn,
        {
            "date": DAY,
            "logged_at": f"{DAY} 15:00:00",
            "focus": 4,
            "fatigue": 2,
            "effort": 3,
            "text": "",
        },
    )
    add_slip(conn, {"date": DAY, "logged_at": f"{DAY} 16:00:00", "text": "злость"})
    conn.execute(
        "INSERT INTO pvt_log (date, started_at, duration_s, trials, false_starts, lapses, "
        "mean_rt_ms, median_rt_ms, slow10_ms, speed, rts) "
        "VALUES (?, ?, 180, 54, 1, 2, 301, 300, 420, 3.41, '[250, null]')",
        (DAY, f"{DAY} 09:30:00"),
    )
    add_food(conn, {"logged_at": f"{DAY} 13:00:00", "text": "омлет"})
    add_wellbeing(conn, {"date": DAY, "logged_at": f"{DAY} 18:00:00", "score": 4, "text": "норм"})
    log_intake(conn, {"item_id": new_supplement(conn), "date": DAY, "taken_at": f"{DAY} 08:00:00"})
    log_intake(conn, {"item_id": new_med(conn), "date": DAY, "taken_at": f"{DAY} 08:05:00"}, "med")
    result = pult(conn)
    span = {"date_from": DAY, "date_to": DAY}
    period = {"start": DAY, "end": DAY}
    expected = {
        "forms": call(conn, "get_form_log", **span),
        "focus": call(conn, "get_focus_log", **period),
        "slips": call(conn, "get_slip_log", **period),
        "pvt": call(conn, "get_pvt_log", **period),
        "food": call(conn, "get_food", **period),
        "wellbeing": call(conn, "get_wellbeing", **period),
        "supplements": call(conn, "get_supplement_log", **span),
        "meds_taken": call(conn, "get_supplement_log", kind="med", **span),
    }
    for name, tool_result in expected.items():
        assert tool_result["rows"], name
        assert result[name]["rows"] == tool_result["rows"], name


def test_t9_focus_rating_without_event_is_listed_and_not_linked(conn: sqlite3.Connection) -> None:
    add_focus(
        conn,
        {
            "date": DAY,
            "logged_at": f"{DAY} 15:00:00",
            "focus": 4,
            "fatigue": 2,
            "effort": 3,
            "text": "",
        },
    )
    task = item(conn, "10:00", "11:00", kind="task")
    result = pult(conn)
    assert len(result["focus"]["rows"]) == 1
    assert result["focus"]["rows"][0]["event_id"] is None
    assert row_of(result, task)["due"] is True


def test_t10_yesterday_marks_due_only_for_unmarked(conn: sqlite3.Connection) -> None:
    marked = item(conn, "09:00", "09:30", kind="practice", category=None)
    unmarked = item(conn, "10:00", "10:30", kind="practice", category=None)
    mark_done(conn, marked, DAY, 1, f"{DAY} 09:30:00")
    result = pult(conn)
    assert {r["id"]: r["due"] for r in result["items"]["rows"]} == {marked: False, unmarked: True}


def training(conn: sqlite3.Connection) -> tuple[int, int]:
    """Пункт-тренировка вчерашнего дня со своим планом: (id пункта, id плана)."""
    workout_id = workout(conn)
    conn.execute("UPDATE planned_workouts SET date = ? WHERE id = ?", (DAY, workout_id))
    return item(conn, "09:00", "09:40", kind="training", workout_id=workout_id), workout_id


def test_t11_training_without_mark_and_garmin_fact_is_not_due(conn: sqlite3.Connection) -> None:
    event_id, workout_id = training(conn)
    synced = activity(conn, start_time_local=f"{DAY} 09:00:00")
    actual(conn, workout_id, "done", date=DAY, activity_id=synced)
    assert due_of(conn, event_id) is False


def test_t11_training_without_fact_is_due(conn: sqlite3.Connection) -> None:
    event_id, _ = training(conn)
    assert due_of(conn, event_id) is True


def test_t11_cooking_without_food_is_not_due(conn: sqlite3.Connection) -> None:
    event_id = item(conn, "18:00", "18:30", kind="meal", category=None, title="Готовка")
    assert due_of(conn, event_id) is False


def test_t12_evening_checkin_at_22_10_clears_evening_item(conn: sqlite3.Connection) -> None:
    event_id = checkin(conn, "evening", "21:00", "21:30")
    add_wellbeing(
        conn, {"date": DAY, "logged_at": f"{DAY} 22:10:00", "score": 4, "mood": 4, "text": ""}
    )
    assert due_of(conn, event_id) is False


def test_t12_evening_checkin_at_21_00_does_not_clear_without_own_form(
    conn: sqlite3.Connection,
) -> None:
    event_id = checkin(conn, "evening", "21:00", "21:30")
    add_wellbeing(
        conn, {"date": DAY, "logged_at": f"{DAY} 21:00:00", "score": 4, "mood": 4, "text": ""}
    )
    assert due_of(conn, event_id) is True
