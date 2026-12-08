"""Шаг П19, сценарии С2 и С3: курсы со слотом в плане дня пульта.

С2 — блок «Добавки к приёму» у пунктов еды; С3 — поле meds у «Утренней/Вечерней рутины» и отметка
«принял» (POST /api/intake). Названия курсов и числа выдуманные."""

import sqlite3
from datetime import date, datetime
from typing import Any

from test_web_day import D, at, by_id, item, meal, view

from ai_coach.store.intake import list_intake
from ai_coach.store.meds import add_med
from ai_coach.web.day import day_view
from ai_coach.web.intake import save_intake

STAMP = "2026-11-01 10:00:00"
ROW_KEYS = ("kind", "id", "name", "dose", "unit", "time_note", "taken")  # как у intake_view до П19


def course(conn: sqlite3.Connection, name: str, slot: str | None = None, **fields: Any) -> int:
    base = {
        "name": name,
        "kind": "vitamin",
        "dose": 100.0,
        "unit": "mg",
        "schedule": "daily",
        "time_note": None,
        "start_date": "2026-11-01",
        "slot": slot,
        "created_at": STAMP,
        "updated_at": STAMP,
    }
    found = add_med(conn, base | fields)
    conn.commit()
    return found


def routine(conn: sqlite3.Connection, title: str, start: str, end: str, day: str = D) -> int:
    return item(conn, start, end, day, kind="rest", title=title)


def intake_names(result: dict[str, Any], event_id: int) -> list[str]:
    return sorted(r["name"] for r in by_id(result, event_id)["meal"]["intake"])


def meds_names(result: dict[str, Any], event_id: int) -> list[str]:
    return sorted(r["name"] for r in by_id(result, event_id)["meds"])


# --- С2: еда ---


def test_dinner_shows_own_slot_and_slotless_courses(conn: sqlite3.Connection) -> None:
    course(conn, "курс А", "dinner")
    course(conn, "курс Б")
    course(conn, "курс В", "morning")
    routine(conn, "Утренняя рутина", "07:00", "07:30")
    dinner = meal(conn, "19:00", "20:00", title="Ужин")
    assert intake_names(view(conn, "21:00"), dinner) == ["курс А", "курс Б"]


def test_breakfast_shows_only_slotless_when_other_slots(conn: sqlite3.Connection) -> None:
    course(conn, "курс А", "dinner")
    course(conn, "курс Б")
    course(conn, "курс В", "morning")
    routine(conn, "Утренняя рутина", "07:00", "07:30")
    meal(conn, "19:00", "20:00", title="Ужин")
    breakfast = meal(conn)
    assert intake_names(view(conn, "21:00"), breakfast) == ["курс Б"]


def test_breakfast_shows_breakfast_slot_course(conn: sqlite3.Connection) -> None:
    course(conn, "курс Г", "breakfast")
    course(conn, "курс Б")
    breakfast = meal(conn)
    assert intake_names(view(conn, "21:00"), breakfast) == ["курс Б", "курс Г"]


def test_snack_shows_own_slot_and_slotless(conn: sqlite3.Connection) -> None:
    course(conn, "курс Д", "snack")
    course(conn, "курс Б")
    course(conn, "курс Г", "breakfast")
    meal(conn, "08:00", "09:00", title="Завтрак")
    snack = meal(conn, "16:00", "16:30", title="Перекус")
    assert intake_names(view(conn, "21:00"), snack) == ["курс Б", "курс Д"]


def test_other_meal_shows_only_slotless(conn: sqlite3.Connection) -> None:
    course(conn, "курс А", "dinner")
    course(conn, "курс Б")
    course(conn, "курс Г", "breakfast")
    meal(conn, "08:00", "09:00", title="Завтрак")
    meal(conn, "19:00", "20:00", title="Ужин")
    lunch = meal(conn, "13:00", "14:00", title="Обед")
    assert intake_names(view(conn, "21:00"), lunch) == ["курс Б"]


def test_course_without_its_item_in_day_shows_in_every_meal(conn: sqlite3.Connection) -> None:
    course(conn, "утренний", "morning")
    course(conn, "курс Б")
    lunch = meal(conn, "13:00", "14:00", title="Обед")
    dinner = meal(conn, "19:00", "20:00", title="Ужин")
    result = view(conn, "21:00")
    assert intake_names(result, lunch) == ["курс Б", "утренний"]
    assert intake_names(result, dinner) == ["курс Б", "утренний"]


def test_course_with_its_item_in_day_is_not_in_meals(conn: sqlite3.Connection) -> None:
    course(conn, "утренний", "morning")
    routine(conn, "Утренняя рутина", "07:00", "07:30")
    lunch = meal(conn, "13:00", "14:00", title="Обед")
    assert intake_names(view(conn, "21:00"), lunch) == []


def test_evening_course_without_evening_routine_shows_in_meals(conn: sqlite3.Connection) -> None:
    course(conn, "вечерний", "evening")
    lunch = meal(conn, "13:00", "14:00", title="Обед")
    assert intake_names(view(conn, "21:00"), lunch) == ["вечерний"]


def test_breakfast_course_without_breakfast_shows_at_dinner_only_with_no_own(
    conn: sqlite3.Connection,
) -> None:
    course(conn, "курс Г", "breakfast")
    dinner = meal(conn, "19:00", "20:00", title="Ужин")
    assert intake_names(view(conn, "21:00"), dinner) == ["курс Г"]


def test_breakfast_course_with_breakfast_is_only_there(conn: sqlite3.Connection) -> None:
    course(conn, "курс Г", "breakfast")
    breakfast = meal(conn, "08:00", "09:00", title="Завтрак")
    dinner = meal(conn, "19:00", "20:00", title="Ужин")
    result = view(conn, "21:00")
    assert intake_names(result, breakfast) == ["курс Г"]
    assert intake_names(result, dinner) == []


def test_course_without_home_item_does_not_get_routine_meds_field(
    conn: sqlite3.Connection,
) -> None:
    course(conn, "утренний", "morning")
    other = item(conn, "10:00", "11:00", kind="rest", title="Прогулка")
    assert "meds" not in by_id(view(conn, "21:00"), other)


def test_routine_slot_courses_are_in_no_meal(conn: sqlite3.Connection) -> None:
    course(conn, "утренний", "morning")
    course(conn, "вечерний", "evening")
    routine(conn, "Утренняя рутина", "07:00", "07:30")
    routine(conn, "Вечерняя рутина", "22:00", "22:30")
    ids = [
        meal(conn, "08:00", "09:00", title="Завтрак"),
        meal(conn, "13:00", "14:00", title="Обед"),
        meal(conn, "16:00", "16:30", title="Перекус"),
        meal(conn, "19:00", "20:00", title="Ужин"),
    ]
    result = view(conn, "21:00")
    assert [intake_names(result, i) for i in ids] == [[], [], [], []]


def test_meal_intake_row_has_same_fields_as_before(conn: sqlite3.Connection) -> None:
    found = course(conn, "курс А", "dinner", time_note="с едой")
    dinner = meal(conn, "19:00", "20:00", title="Ужин")
    row = by_id(view(conn, "21:00"), dinner)["meal"]["intake"][0]
    assert {k: row[k] for k in ROW_KEYS} == {
        "kind": "med",
        "id": found,
        "name": "курс А",
        "dose": 100.0,
        "unit": "mg",
        "time_note": "с едой",
        "taken": False,
    }


def test_slot_course_taken_shows_in_its_meal(conn: sqlite3.Connection) -> None:
    found = course(conn, "курс А", "dinner")
    dinner = meal(conn, "19:00", "20:00", title="Ужин")
    save_intake(conn, {"kind": "med", "item_id": found, "date": D, "taken": 1}, at("20:30"))
    conn.commit()
    assert by_id(view(conn, "21:00"), dinner)["meal"]["intake"][0]["taken"] is True


# --- С3: рутина ---


def test_morning_routine_has_meds_with_morning_course(conn: sqlite3.Connection) -> None:
    found = course(conn, "курс В", "morning", time_note="натощак")
    course(conn, "курс А", "dinner")
    course(conn, "курс Б")
    morning = routine(conn, "Утренняя рутина", "07:00", "07:30")
    meds = by_id(view(conn, "21:00"), morning)["meds"]
    assert len(meds) == 1
    assert {k: meds[0][k] for k in ROW_KEYS} == {
        "kind": "med",
        "id": found,
        "name": "курс В",
        "dose": 100.0,
        "unit": "mg",
        "time_note": "натощак",
        "taken": False,
    }


def test_evening_routine_has_only_evening_courses(conn: sqlite3.Connection) -> None:
    course(conn, "курс В", "morning")
    course(conn, "вечерний", "evening")
    evening = routine(conn, "Вечерняя рутина", "22:00", "22:30")
    assert meds_names(view(conn, "21:00"), evening) == ["вечерний"]


def test_routine_has_no_meds_field_without_slot_courses(conn: sqlite3.Connection) -> None:
    course(conn, "курс А", "dinner")
    course(conn, "курс Б")
    morning = routine(conn, "Утренняя рутина", "07:00", "07:30")
    assert "meds" not in by_id(view(conn, "21:00"), morning)


def test_morning_routine_ignores_evening_courses_only(conn: sqlite3.Connection) -> None:
    course(conn, "вечерний", "evening")
    morning = routine(conn, "Утренняя рутина", "07:00", "07:30")
    assert "meds" not in by_id(view(conn, "21:00"), morning)


def test_routine_title_on_non_rest_item_has_no_meds_field(conn: sqlite3.Connection) -> None:
    course(conn, "курс В", "morning")
    course(conn, "вечерний", "evening")
    task = item(conn, "07:00", "07:30", title="Утренняя рутина")
    eating = meal(conn, "22:00", "22:30", title="Вечерняя рутина")
    result = view(conn, "23:00")
    assert "meds" not in by_id(result, task)
    assert "meds" not in by_id(result, eating)


def test_other_items_have_no_meds_field(conn: sqlite3.Connection) -> None:
    course(conn, "курс В", "morning")
    plain = item(conn, "10:00", "11:00")
    rest = item(conn, "12:00", "12:30", kind="rest", title="Прогулка")
    dinner = meal(conn, "19:00", "20:00", title="Ужин")
    result = view(conn, "21:00")
    for found in (plain, rest, dinner):
        assert "meds" not in by_id(result, found)


def test_routine_meds_taken_follows_intake(conn: sqlite3.Connection) -> None:
    found = course(conn, "курс В", "morning")
    morning = routine(conn, "Утренняя рутина", "07:00", "07:30")
    save_intake(conn, {"kind": "med", "item_id": found, "date": D, "taken": 1}, at("07:10"))
    conn.commit()
    assert by_id(view(conn, "21:00"), morning)["meds"][0]["taken"] is True


def test_routine_meds_skip_training_course_without_workout(conn: sqlite3.Connection) -> None:
    course(conn, "тренировочный", "morning", schedule="after")
    course(conn, "ежедневный", "morning")
    morning = routine(conn, "Утренняя рутина", "07:00", "07:30")
    assert meds_names(view(conn, "21:00"), morning) == ["ежедневный"]


def test_routine_meds_skip_course_out_of_period(conn: sqlite3.Connection) -> None:
    course(conn, "закончен", "morning", start_date="2026-10-01", end_date="2026-10-31")
    morning = routine(conn, "Утренняя рутина", "07:00", "07:30")
    assert "meds" not in by_id(view(conn, "21:00"), morning)


def test_routine_meds_on_future_day_are_listed(conn: sqlite3.Connection) -> None:
    course(conn, "курс В", "morning")
    tomorrow = "2026-11-08"
    morning = routine(conn, "Утренняя рутина", "07:00", "07:30", tomorrow)
    result = day_view(conn, date.fromisoformat(tomorrow), datetime.fromisoformat(f"{D}T12:00:00"))
    assert meds_names(result, morning) == ["курс В"]


def test_marking_routine_course_writes_med_intake_and_repeat_removes_it(
    conn: sqlite3.Connection,
) -> None:
    found = course(conn, "курс В", "morning")
    routine(conn, "Утренняя рутина", "07:00", "07:30")
    payload = {"kind": "med", "item_id": found, "date": D, "taken": 1}
    save_intake(conn, payload, at("07:10"))
    assert [r["item_id"] for r in list_intake(conn, D, D, "med")] == [found]
    save_intake(conn, payload | {"taken": 0}, at("07:20"))
    assert list_intake(conn, D, D, "med") == []
