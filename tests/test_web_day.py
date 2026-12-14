import sqlite3
from datetime import date, datetime
from typing import Any

import pytest
from test_web_food import ITEMS
from test_web_food import put_offer as put_offer_on
from test_web_training import RUN_SPEC, activity, actual, workout
from workload_fakes import coach_event

from ai_coach.agenda.repeat import moved, on_day
from ai_coach.profile.service import set_value
from ai_coach.store.agenda import add_event
from ai_coach.store.intake import log_intake
from ai_coach.store.journal import add_food, add_slip, add_weight, add_wellbeing, add_who5
from ai_coach.store.meds import add_med
from ai_coach.store.workload import replace_calendar_window
from ai_coach.web.day import day_view
from ai_coach.web.errors import MarkError
from ai_coach.web.marks import save_mark
from ai_coach.workouts.phone import player_payload

DAY = date(2026, 11, 7)
D = "2026-11-07"


def at(hhmm: str) -> datetime:
    return datetime.fromisoformat(f"{D}T{hhmm}:00")


def item(conn: sqlite3.Connection, start: str, end: str, day: str = D, **fields: Any) -> int:
    values = coach_event(date=day, start_at=f"{day}T{start}:00", end_at=f"{day}T{end}:00", **fields)
    event_id = add_event(conn, values)
    conn.commit()
    return event_id


def meeting(
    conn: sqlite3.Connection,
    start: str,
    end: str,
    day: str = D,
    end_day: str | None = None,
    **fields: Any,
) -> int:
    values: dict[str, Any] = {
        "uid": f"uid-{start}-{end}-{day}",
        "date": day,
        "start_at": f"{day}T{start}:00",
        "end_at": f"{end_day or day}T{end}:00",
        "all_day": 0,
        "calendar": "Работа",
        "category": "work",
        "title": "Синтетическая встреча",
        "status": "confirmed",
        "my_status": "accepted",
        "raw_json": {"secret": "сырой ответ"},
        "synced_at": "2026-11-07T08:00:00",
    } | fields
    replace_calendar_window(conn, day, day, _existing(conn, day) + [values])
    conn.commit()
    row = conn.execute("SELECT id FROM calendar_events WHERE uid = ?", (values["uid"],)).fetchone()
    return row["id"]


def _existing(conn: sqlite3.Connection, day: str) -> list[dict[str, Any]]:
    """Прежние встречи дня, чтобы замена окна их не стёрла."""
    rows = conn.execute("SELECT * FROM calendar_events WHERE date = ?", (day,)).fetchall()
    return [{k: r[k] for k in r.keys() if k != "id"} for r in rows]  # noqa: SIM118


def mark(event_id: int, kind: str, **fields: Any) -> dict[str, Any]:
    return {"event_id": event_id, "date": D, "mark": kind, **fields}


def view(conn: sqlite3.Connection, now: str) -> dict[str, Any]:
    return day_view(conn, DAY, at(now))


def test_empty_day(conn: sqlite3.Connection) -> None:
    result = view(conn, "12:00")
    assert result["items"] == []
    assert result["meetings"] == []
    assert result["current"] == []
    assert (result["elapsed_min"], result["left_min"]) == (0, 0)


def test_day_view_has_header_with_weight_of_the_day(conn: sqlite3.Connection) -> None:
    assert view(conn, "12:00")["header"]["weight"] is None
    add_weight(conn, {"measured_at": "2026-11-07 07:00:00", "weight_kg": 81.7})
    header = view(conn, "12:00")["header"]
    assert header["weight"] == {"kg": 81.7, "measured_at": "2026-11-07 07:00:00"}
    assert set(header) == {"weight", "sync", "metrics", "evening_open"}


def put_form(
    conn: sqlite3.Connection, name: str, title: str, created_at: str = "2026-11-01 08:00:00"
) -> None:
    from ai_coach.store.forms import add_form

    fields = '[{"key": "temperature", "type": "number", "label": "Температура"}]'
    add_form(
        conn,
        {"name": name, "title": title, "fields_json": fields, "created_at": created_at},
    )
    conn.commit()


def test_day_view_forms_is_empty_without_forms(conn: sqlite3.Connection) -> None:
    assert view(conn, "12:00")["forms"] == []


def test_day_view_forms_lists_active_forms_with_name_and_title(conn: sqlite3.Connection) -> None:
    put_form(conn, "temp", "Температура")
    forms = view(conn, "12:00")["forms"]
    assert forms == [{"name": "temp", "title": "Температура"}]


def test_day_view_forms_are_ordered_by_creation_time_oldest_first(
    conn: sqlite3.Connection,
) -> None:
    put_form(conn, "rpe", "Тяжесть", "2026-11-03 08:00:00")
    put_form(conn, "temp", "Температура", "2026-11-01 08:00:00")
    put_form(conn, "aaa", "Первая по имени", "2026-11-05 08:00:00")
    assert [f["name"] for f in view(conn, "12:00")["forms"]] == ["temp", "rpe", "aaa"]


def test_day_view_forms_skips_archived_form(conn: sqlite3.Connection) -> None:
    from ai_coach.store.forms import archive_form

    put_form(conn, "temp", "Температура")
    put_form(conn, "rpe", "Тяжесть")
    archive_form(conn, "temp", "2026-11-05 09:00:00")
    conn.commit()
    assert [f["name"] for f in view(conn, "12:00")["forms"]] == ["rpe"]


def three(conn: sqlite3.Connection) -> list[int]:
    return [
        item(conn, "09:00", "10:00"),
        item(conn, "10:00", "11:00"),
        item(conn, "12:00", "13:00"),
    ]


def test_current_and_bar_between_items(conn: sqlite3.Connection) -> None:
    ids = three(conn)
    result = view(conn, "10:30")
    assert result["current"] == [{"source": "item", "id": ids[1]}]
    assert (result["elapsed_min"], result["left_min"]) == (90, 150)


def test_pause_has_no_current(conn: sqlite3.Connection) -> None:
    three(conn)
    result = view(conn, "11:30")
    assert result["current"] == []
    assert (result["elapsed_min"], result["left_min"]) == (150, 90)


def test_boundary_start_inclusive_end_exclusive(conn: sqlite3.Connection) -> None:
    ids = three(conn)
    assert view(conn, "10:00")["current"] == [{"source": "item", "id": ids[1]}]


def test_bar_clamped_before_and_after_frame(conn: sqlite3.Connection) -> None:
    three(conn)
    before = view(conn, "07:00")
    after = view(conn, "15:00")
    assert (before["elapsed_min"], before["left_min"]) == (0, 240)
    assert (after["elapsed_min"], after["left_min"]) == (240, 0)


def test_cancelled_and_removed_items_hidden(conn: sqlite3.Connection) -> None:
    item(conn, "09:00", "10:00", status="cancelled")
    item(conn, "10:00", "11:00", status="removed")
    assert view(conn, "09:30")["items"] == []


def test_draft_and_written_visible_with_status(conn: sqlite3.Connection) -> None:
    item(conn, "09:00", "10:00", status="draft")
    item(conn, "10:00", "11:00", status="written")
    result = view(conn, "09:30")
    assert [i["status"] for i in result["items"]] == ["draft", "written"]


def test_item_fields_whitelist(conn: sqlite3.Connection) -> None:
    item(conn, "09:00", "10:00", note="заметка")
    row = view(conn, "09:30")["items"][0]
    assert set(row) == {
        "id",
        "kind",
        "title",
        "start_at",
        "end_at",
        "all_day",
        "status",
        "note",
        "repeat",
        "marks",
        "due",
        "workout_id",
        "survey",
    }
    assert row["note"] == "заметка"
    assert row["workout_id"] is None


def test_item_survey_is_null_for_non_checkin(conn: sqlite3.Connection) -> None:
    task = item(conn, "09:00", "10:00")
    assert by_id(view(conn, "09:30"), task)["survey"] is None


def test_item_survey_of_checkin_is_given(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "20:00", "20:15", kind="checkin", category=None, survey="focus")
    assert by_id(view(conn, "20:05"), checkin)["survey"] == "focus"


def test_past_feel_checkin_is_due_until_own_feel_mark(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="feel")
    assert by_id(view(conn, "16:00"), checkin)["due"] is True
    save_mark(conn, mark(checkin, "feel", score=4), at("15:10"))
    conn.commit()
    assert by_id(view(conn, "16:00"), checkin)["due"] is False


def test_evening_done_does_not_clear_feel_checkin(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="feel")
    add_wellbeing(conn, {"date": D, "logged_at": f"{D} 22:30:00", "score": 3, "mood": 3})
    conn.commit()
    assert by_id(view(conn, "23:00"), checkin)["due"] is True


def test_past_focus_checkin_is_due_until_rating(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="focus")
    assert by_id(view(conn, "16:00"), checkin)["due"] is True
    save_mark(conn, mark(checkin, "rating", focus=4, fatigue=2, effort=3), at("15:10"))
    conn.commit()
    assert by_id(view(conn, "16:00"), checkin)["due"] is False


@pytest.mark.parametrize("done", [1, 0])
def test_none_checkin_is_due_without_mark_and_not_with_it(
    conn: sqlite3.Connection, done: int
) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="none")
    assert by_id(view(conn, "16:00"), checkin)["due"] is True
    save_mark(conn, mark(checkin, "done", done=done), at("15:10"))
    conn.commit()
    assert by_id(view(conn, "16:00"), checkin)["due"] is False


def test_none_checkin_unmarked_returns_to_due(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="none")
    save_mark(conn, mark(checkin, "done", done=1), at("15:10"))
    save_mark(conn, mark(checkin, "done", done=None), at("15:12"))
    conn.commit()
    assert by_id(view(conn, "16:00"), checkin)["due"] is True


def test_future_checkin_of_any_survey_is_not_due(conn: sqlite3.Connection) -> None:
    ids = [
        item(conn, "18:00", "18:15", kind="checkin", category=None, survey=s)
        for s in ("evening", "feel", "focus", "none")
    ]
    result = view(conn, "17:00")
    assert [by_id(result, i)["due"] for i in ids] == [False] * 4


WHO5_ANSWERS = {"q1": 5, "q2": 4, "q3": 3, "q4": 4, "q5": 5}


def test_past_who5_checkin_is_due_until_measure_of_the_day(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="who5")
    assert by_id(view(conn, "16:00"), checkin)["due"] is True
    save_mark(conn, mark(checkin, "who5", **WHO5_ANSWERS), at("15:10"))
    conn.commit()
    assert by_id(view(conn, "16:00"), checkin)["due"] is False


def test_who5_measure_from_coach_clears_due_and_is_shown(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="who5")
    add_who5(
        conn,
        {**WHO5_ANSWERS, "score": 84, "date": D, "logged_at": f"{D} 09:00:00", "text": None},
    )
    conn.commit()
    row = by_id(view(conn, "16:00"), checkin)
    assert row["due"] is False
    assert (row["who5"]["score"], row["who5"]["logged_at"]) == (84, f"{D} 09:00:00")


def test_who5_measure_is_shown_only_on_who5_checkin(conn: sqlite3.Connection) -> None:
    other_checkin = item(conn, "13:00", "13:15", kind="checkin", category=None, survey="feel")
    other_kind = item(conn, "14:00", "14:30", kind="task", category="work", survey="who5")
    add_who5(
        conn,
        {**WHO5_ANSWERS, "score": 84, "date": D, "logged_at": f"{D} 09:00:00", "text": None},
    )
    conn.commit()
    rows = view(conn, "16:00")
    assert "who5" not in by_id(rows, other_checkin)
    assert "who5" not in by_id(rows, other_kind)


def test_who5_key_shows_pult_measure(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="who5")
    save_mark(conn, mark(checkin, "who5", **WHO5_ANSWERS), at("15:10"))
    conn.commit()
    assert by_id(view(conn, "16:00"), checkin)["who5"]["score"] == 84


def test_future_who5_checkin_is_not_due(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "18:00", "18:15", kind="checkin", category=None, survey="who5")
    assert by_id(view(conn, "17:00"), checkin)["due"] is False


def test_who5_measure_of_other_day_does_not_clear_due(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "15:00", "15:15", kind="checkin", category=None, survey="who5")
    add_who5(
        conn,
        {**WHO5_ANSWERS, "score": 84, "date": "2026-11-06", "logged_at": "2026-11-06 09:00:00",
         "text": None},
    )  # fmt: skip
    conn.commit()
    assert by_id(view(conn, "16:00"), checkin)["due"] is True


def test_none_checkin_mark_of_other_day_does_not_clear_due(conn: sqlite3.Connection) -> None:
    checkin = item(
        conn, "15:00", "15:15", day="2026-11-05", kind="checkin", category=None,
        survey="none", repeat="daily",
    )  # fmt: skip
    payload = {"event_id": checkin, "date": "2026-11-06", "mark": "done", "done": 1}
    save_mark(conn, payload, at("16:00"))
    conn.commit()
    assert by_id(view(conn, "16:00"), checkin)["due"] is True


def by_id(result: dict[str, Any], event_id: int) -> dict[str, Any]:
    return next(r for r in result["items"] if r["id"] == event_id)


def test_due_for_past_unmarked_task_only(conn: sqlite3.Connection) -> None:
    unmarked = item(conn, "09:00", "10:00")
    rated = item(conn, "10:00", "11:00")
    future = item(conn, "16:00", "17:00")
    save_mark(conn, mark(rated, "rating", focus=4, fatigue=2, effort=3), at("10:30"))
    conn.commit()
    result = view(conn, "15:00")
    assert by_id(result, unmarked)["due"] is True
    assert by_id(result, rated)["due"] is False
    assert by_id(result, future)["due"] is False


def test_practice_done_zero_is_not_due(conn: sqlite3.Connection) -> None:
    practice = item(conn, "12:00", "12:15", kind="practice")
    save_mark(conn, mark(practice, "done", done=0), at("12:05"))
    conn.commit()
    row = by_id(view(conn, "15:00"), practice)
    assert row["due"] is False
    assert row["marks"]["done"]["done"] == 0


def test_checkin_due_follows_evening_done_even_without_event_id(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "20:00", "20:15", kind="checkin")
    assert by_id(view(conn, "23:00"), checkin)["due"] is True
    add_wellbeing(conn, {"date": D, "logged_at": f"{D} 22:30:00", "score": 3, "mood": 3})
    conn.commit()
    assert by_id(view(conn, "23:00"), checkin)["due"] is False


def test_marks_hold_only_own_item_and_day(conn: sqlite3.Connection) -> None:
    mine = item(conn, "09:00", "10:00")
    other = item(conn, "10:00", "11:00")
    save_mark(conn, mark(mine, "slip", text="бесит"), at("09:30"))
    save_mark(conn, mark(other, "feel", score=4), at("10:30"))
    add_slip(
        conn,
        {
            "date": "2026-11-06",
            "logged_at": "2026-11-06 09:30:00",
            "text": "вчера",
            "event_id": mine,
        },
    )
    conn.commit()
    result = view(conn, "12:00")
    assert [s["text"] for s in by_id(result, mine)["marks"]["slips"]] == ["бесит"]
    assert by_id(result, mine)["marks"]["feel"] == []
    assert by_id(result, other)["marks"]["feel"][0]["score"] == 4


def test_past_unmarked_rest_and_practice_are_due(conn: sqlite3.Connection) -> None:
    rest = item(conn, "09:00", "09:30", kind="rest")
    practice = item(conn, "10:00", "10:30", kind="practice")
    result = view(conn, "15:00")
    assert by_id(result, rest)["due"] is True
    assert by_id(result, practice)["due"] is True
    assert by_id(result, rest)["marks"]["done"] is None


def test_done_one_on_rest_is_not_due(conn: sqlite3.Connection) -> None:
    rest = item(conn, "09:00", "09:30", kind="rest")
    save_mark(conn, mark(rest, "done", done=1), at("09:10"))
    conn.commit()
    assert by_id(view(conn, "15:00"), rest)["due"] is False


def test_past_unrated_focus_is_due(conn: sqlite3.Connection) -> None:
    focus = item(conn, "09:00", "10:00", kind="focus")
    assert by_id(view(conn, "15:00"), focus)["due"] is True


def test_feel_and_slip_do_not_fill_a_task(conn: sqlite3.Connection) -> None:
    task = item(conn, "09:00", "10:00")
    save_mark(conn, mark(task, "feel", score=4), at("09:30"))
    save_mark(conn, mark(task, "slip", text="сорвался"), at("09:40"))
    conn.commit()
    assert by_id(view(conn, "15:00"), task)["due"] is True


def test_past_unfilled_checkin_is_due_only_when_past(conn: sqlite3.Connection) -> None:
    checkin = item(conn, "20:00", "20:15", kind="checkin")
    assert by_id(view(conn, "20:05"), checkin)["due"] is False


def test_kinds_without_window_are_never_due_and_have_empty_marks(
    conn: sqlite3.Connection,
) -> None:
    ids = [item(conn, "06:00", "07:00", kind=k) for k in ("sleep",)]
    result = view(conn, "15:00")
    for event_id in ids:
        row = by_id(result, event_id)
        assert row["due"] is False
        assert row["marks"] == {
            "ratings": [], "feel": [], "slips": [], "done": None, "food": [], "forms": [],
            "irritation": None,
        }  # fmt: skip
        assert "meal" not in row


def meal(conn: sqlite3.Connection, start: str = "08:00", end: str = "09:00", **fields: Any) -> int:
    return item(conn, start, end, kind="meal", title=fields.pop("title", "Завтрак"), **fields)


def profile(conn: sqlite3.Connection) -> None:
    for key, value in [
        ("sex", "m"),
        ("birth_date", "1990-01-15"),
        ("height_cm", "180"),
        ("kcal_target", "2400"),
    ]:
        set_value(conn, key, value, "manual", "2026-10-01T10:00:00")
    add_weight(conn, {"measured_at": "2026-11-06 07:00:00", "weight_kg": 80.0})
    conn.commit()


def eaten(conn: sqlite3.Connection, text: str, kcal: float | None, **fields: Any) -> None:
    values = {"logged_at": f"{D} 08:00:00", "text": text, "kcal": kcal}
    if kcal is not None:
        values |= {"protein_g": 30, "fat_g": 10, "carbs_g": 50}
    add_food(conn, values | fields)
    conn.commit()


def test_past_meal_without_food_is_due(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    assert by_id(view(conn, "15:00"), breakfast)["due"] is True


def test_future_or_running_meal_is_not_due(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn, "16:00", "17:00")
    assert by_id(view(conn, "15:00"), breakfast)["due"] is False
    assert by_id(view(conn, "16:30"), breakfast)["due"] is False


def test_food_text_without_nutrition_clears_due(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    save_mark(conn, mark(breakfast, "food", text="омлет"), at("08:30"))
    conn.commit()
    assert by_id(view(conn, "15:00"), breakfast)["due"] is False


def test_food_of_another_item_does_not_clear_due(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    supper = meal(conn, "13:00", "14:00", title="Ужин")
    save_mark(conn, mark(supper, "food", text="суп"), at("13:30"))
    conn.commit()
    result = view(conn, "15:00")
    assert by_id(result, breakfast)["due"] is True
    assert by_id(result, supper)["due"] is False


def test_food_from_cli_without_event_does_not_clear_due(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    eaten(conn, "из CLI", None)
    assert by_id(view(conn, "15:00"), breakfast)["due"] is True


def offers_of(conn: sqlite3.Connection, event_id: int, now: str = "15:00") -> list[dict[str, Any]]:
    return by_id(view(conn, now), event_id)["meal"]["offers"]


def put_offer(conn: sqlite3.Connection, day: str = D, **fields: Any) -> int:
    """Вариант на день этого файла (D), не на день test_web_food."""
    return put_offer_on(conn, day=day, **fields)


def test_meal_offers_of_other_day_are_not_shown(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    put_offer(conn, event_id=breakfast, name="Вчерашний", day="2026-11-06")
    put_offer(conn, event_id=breakfast, name="Сегодняшний")
    assert [o["name"] for o in offers_of(conn, breakfast)] == ["Сегодняшний"]


def test_meal_without_offers_has_empty_offers_list(conn: sqlite3.Connection) -> None:
    assert offers_of(conn, meal(conn)) == []


def test_meal_offers_have_id_name_items_and_totals(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    offer_id = put_offer(conn, event_id=breakfast, name="Омлет")
    [offer] = offers_of(conn, breakfast)
    assert offer["id"] == offer_id
    assert offer["name"] == "Омлет"
    assert offer["items"] == ITEMS
    totals = (offer["kcal"], offer["protein_g"], offer["fat_g"], offer["carbs_g"])
    assert totals == (270, 16, 11, 25)


def test_meal_offers_follow_position_order(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    put_offer(conn, event_id=breakfast, name="Второй", position=2)
    put_offer(conn, event_id=breakfast, name="Первый", position=1)
    assert [o["name"] for o in offers_of(conn, breakfast)] == ["Первый", "Второй"]


def test_meal_offers_are_only_of_own_item(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    supper = meal(conn, "13:00", "14:00", title="Ужин")
    put_offer(conn, event_id=supper, name="Суп")
    assert offers_of(conn, breakfast) == []
    assert [o["name"] for o in offers_of(conn, supper)] == ["Суп"]


def test_cooking_has_no_offers_key_even_with_offer_row(conn: sqlite3.Connection) -> None:
    cooking = meal(conn, title="Готовка")
    put_offer(conn, event_id=cooking)
    assert "meal" not in by_id(view(conn, "15:00"), cooking)


def test_taking_offer_lowers_remaining_by_its_kcal_without_pending(
    conn: sqlite3.Connection,
) -> None:
    profile(conn)
    breakfast = meal(conn)
    before = by_id(view(conn, "15:00"), breakfast)["meal"]["remaining"]
    offer_id = put_offer(conn, event_id=breakfast)
    save_mark(conn, mark(breakfast, "food", offer_id=offer_id), at("08:30"))
    conn.commit()
    after = by_id(view(conn, "15:00"), breakfast)["meal"]["remaining"]
    assert before["kcal"] - after["kcal"] == 270
    assert after["pending_count"] == 0


def test_taking_offer_clears_meal_due(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    offer_id = put_offer(conn, event_id=breakfast)
    save_mark(conn, mark(breakfast, "food", offer_id=offer_id), at("08:30"))
    conn.commit()
    assert by_id(view(conn, "15:00"), breakfast)["due"] is False


def test_offer_of_another_meal_item_is_rejected_by_save_mark(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    supper = meal(conn, "13:00", "14:00", title="Ужин")
    offer_id = put_offer(conn, event_id=supper)
    with pytest.raises(MarkError):
        save_mark(conn, mark(breakfast, "food", offer_id=offer_id), at("08:30"))


def test_feel_does_not_clear_meal_due(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    save_mark(conn, mark(breakfast, "feel", score=4), at("08:30"))
    conn.commit()
    assert by_id(view(conn, "15:00"), breakfast)["due"] is True


def test_cooking_is_never_due(conn: sqlite3.Connection) -> None:
    cooking = meal(conn, title="Готовка")
    row = by_id(view(conn, "15:00"), cooking)
    assert row["due"] is False


def add_course(conn: sqlite3.Connection, name: str = "Витамин D") -> int:
    stamp = "2026-11-01 10:00:00"
    course = add_med(
        conn,
        {
            "name": name,
            "kind": "vitamin",
            "dose": 2000.0,
            "unit": "iu",
            "schedule": "daily",
            "time_note": "утром",
            "start_date": "2026-11-01",
            "created_at": stamp,
            "updated_at": stamp,
        },
    )
    conn.commit()
    return course


def test_every_meal_item_has_same_intake_list(conn: sqlite3.Connection) -> None:
    course = add_course(conn)
    breakfast = meal(conn)
    supper = meal(conn, "13:00", "14:00", title="Ужин")
    result = view(conn, "15:00")
    expected = [
        {
            "kind": "med",
            "id": course,
            "name": "Витамин D",
            "dose": 2000.0,
            "unit": "iu",
            "time_note": "утром",
            "slot": None,
            "taken": False,
        }
    ]
    assert by_id(result, breakfast)["meal"]["intake"] == expected
    assert by_id(result, supper)["meal"]["intake"] == expected


def test_cooking_has_no_intake(conn: sqlite3.Connection) -> None:
    add_course(conn)
    cooking = meal(conn, title="Готовка")
    assert "meal" not in by_id(view(conn, "15:00"), cooking)


def test_meal_intake_is_empty_without_courses_and_supplements(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    assert by_id(view(conn, "15:00"), breakfast)["meal"]["intake"] == []


def test_meal_intake_shows_taken_in_every_item(conn: sqlite3.Connection) -> None:
    course = add_course(conn)
    breakfast = meal(conn)
    supper = meal(conn, "13:00", "14:00", title="Ужин")
    log_intake(conn, {"item_id": course, "date": D, "taken_at": f"{D} 09:00:00"}, "med")
    conn.commit()
    result = view(conn, "15:00")
    assert by_id(result, breakfast)["meal"]["intake"][0]["taken"] is True
    assert by_id(result, supper)["meal"]["intake"][0]["taken"] is True


def test_untaken_course_does_not_make_past_meal_with_food_due(conn: sqlite3.Connection) -> None:
    add_course(conn)
    breakfast = meal(conn)
    save_mark(conn, mark(breakfast, "food", text="омлет"), at("08:30"))
    conn.commit()
    assert by_id(view(conn, "15:00"), breakfast)["due"] is False


def test_taken_course_does_not_clear_due_of_meal_without_food(conn: sqlite3.Connection) -> None:
    course = add_course(conn)
    breakfast = meal(conn)
    log_intake(conn, {"item_id": course, "date": D, "taken_at": f"{D} 09:00:00"}, "med")
    conn.commit()
    assert by_id(view(conn, "15:00"), breakfast)["due"] is True


def test_cooking_has_no_meal_key_and_breakfast_has(conn: sqlite3.Connection) -> None:
    cooking = meal(conn, title="Готовка")
    breakfast = meal(conn, "10:00", "11:00")
    result = view(conn, "15:00")
    assert "meal" not in by_id(result, cooking)
    assert "meal" in by_id(result, breakfast)


def test_meal_item_has_food_of_own_item_only(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    supper = meal(conn, "13:00", "14:00", title="Ужин")
    save_mark(conn, mark(breakfast, "food", text="омлет"), at("08:30"))
    save_mark(conn, mark(supper, "food", text="суп"), at("13:30"))
    eaten(conn, "из CLI", None)
    conn.commit()
    result = view(conn, "15:00")
    assert [f["text"] for f in by_id(result, breakfast)["meal"]["food"]] == ["омлет"]
    assert [f["text"] for f in by_id(result, supper)["meal"]["food"]] == ["суп"]


def test_meal_food_row_fields(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    eaten(conn, "каша", 400, event_id=breakfast)
    [food] = by_id(view(conn, "15:00"), breakfast)["meal"]["food"]
    assert set(food) == {"id", "text", "kcal", "logged_at", "offer_id"}  # offer_id - П23, кр. 3
    assert (food["text"], food["kcal"], food["logged_at"]) == ("каша", 400, f"{D} 08:00:00")


def test_meal_food_of_other_day_is_not_shown(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    eaten(conn, "вчера", None, event_id=breakfast, logged_at="2026-11-06 08:00:00")
    assert by_id(view(conn, "15:00"), breakfast)["meal"]["food"] == []


def test_meal_remaining_is_none_without_profile(conn: sqlite3.Connection) -> None:
    breakfast = meal(conn)
    row = by_id(view(conn, "15:00"), breakfast)
    assert row["meal"]["remaining"] is None


def test_meal_remaining_is_target_minus_all_day_food(conn: sqlite3.Connection) -> None:
    profile(conn)
    breakfast = meal(conn)
    supper = meal(conn, "13:00", "14:00", title="Ужин")
    eaten(conn, "каша", 500, event_id=breakfast)
    eaten(conn, "из CLI", 300)
    eaten(conn, "без КБЖУ", None, event_id=supper)
    result = view(conn, "15:00")
    for event_id in (breakfast, supper):
        remaining = by_id(result, event_id)["meal"]["remaining"]
        assert remaining["kcal"] == 2400 - 800
        assert remaining["pending_count"] == 1
        assert set(remaining) == {"kcal", "protein_g", "fat_g", "carbs_g", "pending_count"}


def test_meal_remaining_ignores_other_day_food(conn: sqlite3.Connection) -> None:
    profile(conn)
    breakfast = meal(conn)
    eaten(conn, "вчера", 900, logged_at="2026-11-06 20:00:00")
    assert by_id(view(conn, "15:00"), breakfast)["meal"]["remaining"]["kcal"] == 2400


def test_marks_carry_fields_and_order_by_time(conn: sqlite3.Connection) -> None:
    task = item(conn, "09:00", "11:00")
    save_mark(conn, mark(task, "rating", focus=4, fatigue=2, effort=3, text="ок"), at("09:30"))
    save_mark(conn, mark(task, "rating", focus=1, fatigue=5, effort=5), at("10:30"))
    save_mark(conn, mark(task, "feel", score=2, text="устал"), at("10:00"))
    conn.commit()
    marks = by_id(view(conn, "12:00"), task)["marks"]
    first, second = marks["ratings"]
    assert (first["focus"], first["fatigue"], first["effort"], first["text"]) == (4, 2, 3, "ок")
    assert first["logged_at"] == f"{D} 09:30:00"
    assert second["focus"] == 1
    assert (marks["feel"][0]["score"], marks["feel"][0]["text"]) == (2, "устал")
    assert marks["feel"][0]["logged_at"] == f"{D} 10:00:00"


def test_meetings_have_no_marks(conn: sqlite3.Connection) -> None:
    meeting(conn, "09:00", "10:00")
    row = view(conn, "12:00")["meetings"][0]
    assert "marks" not in row
    assert "due" not in row


def test_cancelled_and_declined_meetings_hidden(conn: sqlite3.Connection) -> None:
    meeting(conn, "09:00", "10:00", status="cancelled")
    meeting(conn, "10:00", "11:00", my_status="declined")
    assert view(conn, "09:30")["meetings"] == []


def test_meeting_from_previous_evening_clipped_to_midnight(conn: sqlite3.Connection) -> None:
    meeting(conn, "23:00", "01:00", day="2026-11-06", end_day=D)
    found = view(conn, "00:30")["meetings"]
    assert [(m["start_at"], m["end_at"]) for m in found] == [(f"{D}T00:00:00", f"{D}T01:00:00")]


def test_meeting_ending_tomorrow_clipped_to_next_midnight(conn: sqlite3.Connection) -> None:
    meeting(conn, "23:00", "02:00", end_day="2026-11-08")
    found = view(conn, "23:30")["meetings"]
    assert [(m["start_at"], m["end_at"]) for m in found] == [
        (f"{D}T23:00:00", "2026-11-08T00:00:00")
    ]


def test_meeting_started_two_days_ago_clipped_to_midnight(conn: sqlite3.Connection) -> None:
    meeting(conn, "22:00", "01:00", day="2026-11-05", end_day=D)
    found = view(conn, "00:30")["meetings"]
    assert [(m["start_at"], m["end_at"]) for m in found] == [(f"{D}T00:00:00", f"{D}T01:00:00")]


def test_all_day_meeting_started_three_days_ago_listed_once(conn: sqlite3.Connection) -> None:
    meeting(conn, "00:00", "00:00", day="2026-11-04", end_day="2026-11-08", all_day=1)
    found = view(conn, "12:00")["meetings"]
    assert [bool(m["all_day"]) for m in found] == [True]


def test_all_day_meeting_ended_yesterday_not_listed(conn: sqlite3.Connection) -> None:
    meeting(conn, "00:00", "00:00", day="2026-11-04", end_day="2026-11-07", all_day=1)
    assert view(conn, "12:00")["meetings"] == []


def test_result_has_date_and_now(conn: sqlite3.Connection) -> None:
    result = view(conn, "12:00")
    assert result["date"] == D
    assert result["now"] == f"{D}T12:00:00"


def test_meeting_fully_yesterday_hidden(conn: sqlite3.Connection) -> None:
    meeting(conn, "10:00", "11:00", day="2026-11-06")
    assert view(conn, "10:30")["meetings"] == []


def test_meeting_fields_whitelist_and_title(conn: sqlite3.Connection) -> None:
    meeting(conn, "10:00", "11:00")
    row = view(conn, "10:30")["meetings"][0]
    assert set(row) == {
        "id",
        "start_at",
        "end_at",
        "all_day",
        "title",
        "calendar",
        "recurring",
        "editable",
    }
    assert row["title"] == "Синтетическая встреча"
    assert "сырой ответ" not in str(view(conn, "10:30"))
    assert "uid-10:00" not in str(view(conn, "10:30"))


def test_meeting_with_uid_of_written_coach_item_is_hidden(conn: sqlite3.Connection) -> None:
    item(conn, "10:00", "11:00", status="written", calendar_uid="uid-10:00-11:00-2026-11-07")
    meeting(conn, "10:00", "11:00")
    meeting(conn, "12:00", "13:00")
    found = view(conn, "10:30")["meetings"]
    assert [m["start_at"] for m in found] == [f"{D}T12:00:00"]


def test_meeting_editable_only_without_attendee_status(conn: sqlite3.Connection) -> None:
    meeting(conn, "09:00", "10:00", my_status="accepted")
    meeting(conn, "10:00", "11:00", my_status=None)
    found = view(conn, "12:00")["meetings"]
    assert [(m["start_at"][11:16], m["editable"]) for m in found] == [
        ("09:00", False),
        ("10:00", True),
    ]


def test_meeting_recurring_comes_from_raw_json(conn: sqlite3.Connection) -> None:
    meeting(conn, "09:00", "10:00", raw_json={"recurring": True})
    meeting(conn, "10:00", "11:00", raw_json={})
    found = view(conn, "12:00")["meetings"]
    assert [m["recurring"] for m in found] == [True, False]


@pytest.mark.parametrize("raw_json", [None, ""])
def test_recurring_without_raw_json_is_false(raw_json: str | None) -> None:
    from ai_coach.web.day import recurring

    assert recurring({"raw_json": raw_json}) is False


def test_meeting_current_and_frame(conn: sqlite3.Connection) -> None:
    item(conn, "09:00", "10:00")
    mid = meeting(conn, "14:00", "15:00")
    result = view(conn, "14:30")
    assert result["current"] == [{"source": "meeting", "id": mid}]
    assert (result["elapsed_min"], result["left_min"]) == (330, 30)


def test_early_meeting_moves_frame_start(conn: sqlite3.Connection) -> None:
    item(conn, "09:00", "10:00")
    meeting(conn, "08:00", "08:30")
    result = view(conn, "09:00")
    assert (result["elapsed_min"], result["left_min"]) == (60, 60)


def test_all_day_meeting_listed_not_current_not_in_frame(conn: sqlite3.Connection) -> None:
    item(conn, "09:00", "10:00")
    meeting(conn, "00:00", "23:59", all_day=1)
    result = view(conn, "09:30")
    assert [m["all_day"] for m in result["meetings"]] == [1]
    assert result["current"] == [{"source": "item", "id": result["items"][0]["id"]}]
    assert (result["elapsed_min"], result["left_min"]) == (30, 30)


def test_all_day_item_listed_not_current_not_in_frame(conn: sqlite3.Connection) -> None:
    item(conn, "00:00", "23:59", all_day=1)
    result = view(conn, "12:00")
    assert len(result["items"]) == 1
    assert result["current"] == []
    assert (result["elapsed_min"], result["left_min"]) == (0, 0)


def test_overlap_meeting_and_training_both_current(conn: sqlite3.Connection) -> None:
    mid = meeting(conn, "10:00", "11:00")
    tid = item(conn, "10:30", "11:30", kind="training")
    assert view(conn, "10:45")["current"] == [
        {"source": "meeting", "id": mid},
        {"source": "item", "id": tid},
    ]
    assert view(conn, "11:00")["current"] == [{"source": "item", "id": tid}]


def test_two_items_overlap_both_current(conn: sqlite3.Connection) -> None:
    a = item(conn, "10:00", "11:00")
    b = item(conn, "10:30", "11:30")
    assert view(conn, "10:45")["current"] == [
        {"source": "item", "id": a},
        {"source": "item", "id": b},
    ]


def checkin(conn: sqlite3.Connection, repeat: str, since: str, start: str = "20:00") -> int:
    return item(conn, start, "20:15", day=since, kind="checkin", repeat=repeat)


def test_weekly_checkin_only_on_its_weekday(conn: sqlite3.Connection) -> None:
    checkin(conn, "weekly", "2026-10-31")
    assert len(view(conn, "12:00")["items"]) == 1
    assert day_view(conn, date(2026, 11, 8), at("12:00"))["items"] == []
    assert day_view(conn, date(2026, 11, 5), at("12:00"))["items"] == []


def test_daily_checkin_every_day(conn: sqlite3.Connection) -> None:
    checkin(conn, "daily", "2026-10-31")
    for day in (date(2026, 11, 7), date(2026, 11, 8), date(2026, 11, 12)):
        assert len(day_view(conn, day, at("12:00"))["items"]) == 1


def test_biweekly_checkin_every_two_weeks(conn: sqlite3.Connection) -> None:
    checkin(conn, "biweekly", "2026-10-24")
    assert len(view(conn, "12:00")["items"]) == 1
    assert day_view(conn, date(2026, 11, 14), at("12:00"))["items"] == []


def test_repeat_on_its_day_moved_current_and_extends_frame(conn: sqlite3.Connection) -> None:
    cid = checkin(conn, "weekly", "2026-10-31")
    item(conn, "09:00", "10:00")
    result = view(conn, "20:05")
    assert result["items"][1]["start_at"] == f"{D}T20:00:00"
    assert {"source": "item", "id": cid} in result["current"]
    assert (result["elapsed_min"], result["left_min"]) == (665, 10)


def repeat_row(repeat: str | None, since: str = "2026-10-31") -> dict[str, Any]:
    return {
        "repeat": repeat,
        "date": since,
        "start_at": f"{since}T20:00:00",
        "end_at": f"{since}T20:15:00",
    }


def test_on_day_without_repeat_or_on_start_day_defers_to_query() -> None:
    assert on_day(repeat_row(None), date(2026, 11, 7))
    assert on_day(repeat_row("weekly"), date(2026, 10, 31))
    assert on_day(repeat_row("weekly"), date(2026, 10, 30))


def test_on_day_by_repeat_kind() -> None:
    assert on_day(repeat_row("weekly"), date(2026, 11, 7))
    assert not on_day(repeat_row("weekly"), date(2026, 11, 8))
    assert on_day(repeat_row("biweekly"), date(2026, 11, 14))
    assert not on_day(repeat_row("biweekly"), date(2026, 11, 7))


def test_moved_shifts_dates_keeping_time_of_day() -> None:
    row = moved(repeat_row("weekly"), date(2026, 11, 7))
    assert (row["start_at"], row["end_at"]) == ("2026-11-07T20:00:00", "2026-11-07T20:15:00")


def test_moved_on_start_day_returns_row_untouched() -> None:
    row = {**repeat_row("weekly"), "start_at": "2026-10-31 20:00", "end_at": "2026-10-31 20:15"}
    assert moved(row, date(2026, 10, 31)) == row


def test_item_ending_exactly_now_is_past_and_due(conn: sqlite3.Connection) -> None:
    task = item(conn, "09:00", "10:00")
    assert by_id(view(conn, "10:00"), task)["due"] is True


def test_moved_leaves_non_repeating_row() -> None:
    row = repeat_row(None)
    assert moved(row, date(2026, 11, 7)) == row


def test_repeat_on_other_day_does_not_extend_frame(conn: sqlite3.Connection) -> None:
    checkin(conn, "weekly", "2026-10-31")
    item(conn, "09:00", "10:00", day="2026-11-05")
    result = day_view(conn, date(2026, 11, 5), datetime(2026, 11, 5, 9, 30))
    assert [i["kind"] for i in result["items"]] != ["checkin"]
    assert (result["elapsed_min"], result["left_min"]) == (30, 30)


def run_item(conn: sqlite3.Connection, start: str = "09:00", end: str = "09:40") -> tuple[int, int]:
    wid = workout(conn)
    return item(conn, start, end, kind="training", workout_id=wid), wid


def test_training_item_has_workout_id(conn: sqlite3.Connection) -> None:
    eid, wid = run_item(conn)
    assert by_id(view(conn, "15:00"), eid)["workout_id"] == wid


def test_training_plan_has_name_sport_duration_and_player_steps(conn: sqlite3.Connection) -> None:
    eid, _ = run_item(conn)
    plan = by_id(view(conn, "15:00"), eid)["training"]["plan"]
    assert (plan["name"], plan["sport"], plan["duration_min"]) == ("Лёгкий бег", "run", 40)
    assert plan["steps"] == player_payload("run", RUN_SPEC, D)["b"]


def test_training_fact_is_none_before_sync(conn: sqlite3.Connection) -> None:
    eid, _ = run_item(conn)
    assert by_id(view(conn, "15:00"), eid)["training"]["fact"] is None


def test_training_fact_after_sync(conn: sqlite3.Connection) -> None:
    eid, wid = run_item(conn)
    actual(conn, wid, activity_id=activity(conn))
    fact = by_id(view(conn, "15:00"), eid)["training"]["fact"]
    assert (fact["kind"], fact["duration_s"]) == ("done", 2400)


def test_other_kinds_have_no_training_key(conn: sqlite3.Connection) -> None:
    task = item(conn, "09:00", "10:00")
    assert "training" not in by_id(view(conn, "15:00"), task)


def test_past_training_without_mark_and_fact_is_due(conn: sqlite3.Connection) -> None:
    eid, _ = run_item(conn)
    assert by_id(view(conn, "15:00"), eid)["due"] is True


def test_future_training_is_not_due(conn: sqlite3.Connection) -> None:
    eid, _ = run_item(conn, "16:00", "16:40")
    assert by_id(view(conn, "15:00"), eid)["due"] is False


@pytest.mark.parametrize("kind", ["done", "different"])
def test_training_with_garmin_fact_is_not_due(conn: sqlite3.Connection, kind: str) -> None:
    eid, wid = run_item(conn)
    actual(conn, wid, kind, activity_id=activity(conn))
    assert by_id(view(conn, "15:00"), eid)["due"] is False


def test_skipped_fact_without_mark_stays_due(conn: sqlite3.Connection) -> None:
    eid, wid = run_item(conn)
    actual(conn, wid, "skipped")
    row = by_id(view(conn, "15:00"), eid)
    assert row["training"]["fact"]["kind"] == "skipped"
    assert row["due"] is True


@pytest.mark.parametrize("done", [1, 0])
def test_manual_mark_clears_training_due(conn: sqlite3.Connection, done: int) -> None:
    eid, wid = run_item(conn)
    actual(conn, wid, "skipped")
    save_mark(conn, mark(eid, "done", done=done), at("09:50"))
    conn.commit()
    assert by_id(view(conn, "15:00"), eid)["due"] is False


def test_feel_does_not_clear_training_due(conn: sqlite3.Connection) -> None:
    eid, _ = run_item(conn)
    save_mark(conn, mark(eid, "feel", score=4), at("09:50"))
    conn.commit()
    assert by_id(view(conn, "15:00"), eid)["due"] is True


def test_fact_of_another_workout_does_not_clear_due(conn: sqlite3.Connection) -> None:
    eid, _ = run_item(conn)
    other = workout(conn)
    actual(conn, other, activity_id=activity(conn))
    assert by_id(view(conn, "15:00"), eid)["due"] is True


UNLINKED = [None, 9999]


@pytest.mark.parametrize("workout_id", UNLINKED)
def test_unlinked_training_has_no_training_key(
    conn: sqlite3.Connection, workout_id: int | None
) -> None:
    eid = item(conn, "09:00", "09:40", kind="training", workout_id=workout_id)
    assert "training" not in by_id(view(conn, "15:00"), eid)


@pytest.mark.parametrize("workout_id", UNLINKED)
def test_unlinked_past_training_is_due_until_marked(
    conn: sqlite3.Connection, workout_id: int | None
) -> None:
    eid = item(conn, "09:00", "09:40", kind="training", workout_id=workout_id)
    assert by_id(view(conn, "15:00"), eid)["due"] is True
    save_mark(conn, mark(eid, "done", done=0), at("09:50"))
    conn.commit()
    assert by_id(view(conn, "15:00"), eid)["due"] is False


@pytest.mark.parametrize("workout_id", UNLINKED)
def test_unlinked_training_takes_done_feel_and_slip(
    conn: sqlite3.Connection, workout_id: int | None
) -> None:
    eid = item(conn, "09:00", "09:40", kind="training", workout_id=workout_id)
    save_mark(conn, mark(eid, "done", done=1), at("09:50"))
    save_mark(conn, mark(eid, "feel", score=4), at("09:51"))
    save_mark(conn, mark(eid, "slip", text="устал"), at("09:52"))
    conn.commit()
    marks = by_id(view(conn, "15:00"), eid)["marks"]
    assert marks["done"]["done"] == 1
    assert [f["score"] for f in marks["feel"]] == [4]
    assert [s["text"] for s in marks["slips"]] == ["устал"]


def test_meal_remaining_counts_calories_burned_that_day(conn: sqlite3.Connection) -> None:
    for key, value in [
        ("sex", "m"),
        ("birth_date", "1990-01-15"),
        ("height_cm", "180"),
        ("activity_level", "light"),
    ]:
        set_value(conn, key, value, "manual", "2026-10-01T10:00:00")
    add_weight(conn, {"measured_at": "2026-11-06 07:00:00", "weight_kg": 80.0})
    breakfast = meal(conn)
    conn.commit()
    before = by_id(view(conn, "15:00"), breakfast)["meal"]["remaining"]
    activity(conn, 1, calories=600.0)
    after = by_id(view(conn, "15:00"), breakfast)["meal"]["remaining"]
    assert after["kcal"] > before["kcal"]


# --- П10: «красное» вечернего пункта по новому правилу, часы дня ---

CHECKIN_BODY = {"score": 4, "mood": 3, "stress": 2, "irritability": 2}


def evening_item(conn: sqlite3.Connection, start: str, end: str, **fields: Any) -> int:
    return item(conn, start, end, kind="checkin", category=None, survey="evening", **fields)


def entry(conn: sqlite3.Connection, logged_at: str, **fields: Any) -> None:
    values = {"date": D, "logged_at": f"{D} {logged_at}", "score": 3, "text": ""} | fields
    add_wellbeing(conn, values)
    conn.commit()


def test_early_evening_item_with_own_entry_is_not_due_and_keeps_the_entry(
    conn: sqlite3.Connection,
) -> None:
    checkin = evening_item(conn, "09:30", "09:45")
    save_mark(conn, mark(checkin, "checkin", **CHECKIN_BODY), at("09:35"))
    conn.commit()
    row = by_id(view(conn, "10:00"), checkin)
    assert row["due"] is False
    assert len(row["marks"]["feel"]) == 1


def test_item_across_2200_with_early_entry_is_not_due(conn: sqlite3.Connection) -> None:
    checkin = evening_item(conn, "21:50", "22:10")
    save_mark(conn, mark(checkin, "checkin", **CHECKIN_BODY), at("21:55"))
    conn.commit()
    assert by_id(view(conn, "22:20"), checkin)["due"] is False


def test_item_after_midnight_with_own_entry_is_not_due(conn: sqlite3.Connection) -> None:
    next_day = "2026-11-08"
    checkin = evening_item(conn, "00:30", "00:45", day=next_day)
    body = {"event_id": checkin, "date": next_day, "mark": "checkin", **CHECKIN_BODY}
    save_mark(conn, body, datetime.fromisoformat(f"{next_day}T00:35:00"))
    conn.commit()
    result = day_view(conn, date(2026, 11, 8), datetime.fromisoformat(f"{next_day}T01:00:00"))
    assert by_id(result, checkin)["due"] is False


def test_old_score_only_pult_entry_makes_item_not_due(conn: sqlite3.Connection) -> None:
    checkin = evening_item(conn, "22:30", "22:45")
    entry(conn, "23:00:00", event_id=checkin)
    assert by_id(view(conn, "23:50"), checkin)["due"] is False


def test_item_with_late_entry_made_by_pult_is_not_due(conn: sqlite3.Connection) -> None:
    checkin = evening_item(conn, "20:00", "20:15")
    save_mark(conn, mark(checkin, "checkin", **CHECKIN_BODY), at("20:05"))
    conn.commit()
    assert by_id(view(conn, "20:30"), checkin)["due"] is False


def test_item_without_entry_is_due_while_only_early_command_entry_exists(
    conn: sqlite3.Connection,
) -> None:
    checkin = evening_item(conn, "21:00", "21:15")
    entry(conn, "21:30:00", mood=3)
    assert by_id(view(conn, "21:45"), checkin)["due"] is True


def test_item_without_entry_is_not_due_after_command_entry_at_2210(
    conn: sqlite3.Connection,
) -> None:
    checkin = evening_item(conn, "21:00", "21:15")
    entry(conn, "22:10:00", mood=3)
    assert by_id(view(conn, "22:30"), checkin)["due"] is False


def test_two_items_morning_entry_leaves_evening_item_due(conn: sqlite3.Connection) -> None:
    morning = evening_item(conn, "09:30", "09:45")
    late = evening_item(conn, "23:30", "23:45")
    assert by_id(view(conn, "12:00"), morning)["due"] is True
    save_mark(conn, mark(morning, "checkin", **CHECKIN_BODY), at("09:35"))
    conn.commit()
    assert by_id(view(conn, "12:00"), morning)["due"] is False
    result = view(conn, "23:50")
    assert (by_id(result, morning)["due"], by_id(result, late)["due"]) == (False, True)


def test_two_items_own_late_entry_clears_both(conn: sqlite3.Connection) -> None:
    morning = evening_item(conn, "09:30", "09:45")
    late = evening_item(conn, "23:30", "23:45")
    save_mark(conn, mark(late, "checkin", **CHECKIN_BODY), at("23:40"))
    conn.commit()
    result = view(conn, "23:50")
    assert (by_id(result, morning)["due"], by_id(result, late)["due"]) == (False, False)


def test_two_items_command_entry_at_2340_clears_both(conn: sqlite3.Connection) -> None:
    morning = evening_item(conn, "09:30", "09:45")
    late = evening_item(conn, "23:30", "23:45")
    entry(conn, "23:40:00", mood=3)
    result = view(conn, "23:50")
    assert (by_id(result, morning)["due"], by_id(result, late)["due"]) == (False, False)


def put_counter(conn: sqlite3.Connection, kind: str, value: float, **fields: Any) -> None:
    from ai_coach.store.workload import upsert_counter

    values = {
        "date": D,
        "kind": kind,
        "value": value,
        "source": "manual",
        "synced_at": f"{D} 09:00:00",
    } | fields
    upsert_counter(conn, values)


def test_manual_hours_has_only_recorded_manual_counters_of_the_day(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.web.day_marks import manual_hours

    put_counter(conn, "work_hours", 6)
    put_counter(conn, "hobby_hours", 1.5)
    put_counter(conn, "screen_work_hours", 4, source="activitywatch")
    put_counter(conn, "rest_hours", 3, date="2026-11-06")
    assert manual_hours(conn, D) == {"work": 6.0, "hobby": 1.5}


def test_manual_hours_without_counters_is_empty(conn: sqlite3.Connection) -> None:
    from ai_coach.web.day_marks import manual_hours

    assert manual_hours(conn, D) == {}


@pytest.mark.parametrize("survey", ["evening", None])
def test_evening_checkin_item_has_hours(conn: sqlite3.Connection, survey: str | None) -> None:
    checkin = item(conn, "22:30", "22:45", kind="checkin", category=None, survey=survey)
    put_counter(conn, "work_hours", 6)
    assert by_id(view(conn, "22:40"), checkin)["hours"] == {"work": 6.0}


@pytest.mark.parametrize("survey", ["feel", "who5", "focus", "none", "form:temp"])
def test_other_checkin_items_have_no_hours_key(conn: sqlite3.Connection, survey: str) -> None:
    checkin = item(conn, "22:30", "22:45", kind="checkin", category=None, survey=survey)
    assert "hours" not in by_id(view(conn, "22:40"), checkin)


def test_task_item_has_no_hours_key(conn: sqlite3.Connection) -> None:
    task = item(conn, "09:00", "10:00")
    assert "hours" not in by_id(view(conn, "09:30"), task)


def test_saved_evening_hours_show_in_next_day_view_and_are_replaced(
    conn: sqlite3.Connection,
) -> None:
    checkin = evening_item(conn, "22:30", "22:45")
    save_mark(conn, mark(checkin, "checkin", **CHECKIN_BODY, work=6), at("22:40"))
    conn.commit()
    assert by_id(view(conn, "22:41"), checkin)["hours"] == {"work": 6.0}
    save_mark(conn, mark(checkin, "checkin", **CHECKIN_BODY, work=7), at("22:42"))
    conn.commit()
    assert by_id(view(conn, "22:43"), checkin)["hours"] == {"work": 7.0}


@pytest.mark.parametrize("title", ["Душ", "Перед фокусом", "Утренняя рутина", "Вечерняя рутина"])
def test_past_service_rest_without_mark_is_not_due(title: str) -> None:
    from ai_coach.web.day_marks import due, empty_marks

    assert due("rest", empty_marks(), False, True, title) is False


def test_past_plain_rest_without_mark_is_due() -> None:
    from ai_coach.web.day_marks import due, empty_marks

    assert due("rest", empty_marks(), False, True, "Прогулка / отдых") is True


def test_past_service_rest_with_mark_is_not_due() -> None:
    from ai_coach.web.day_marks import due, empty_marks

    marks = {**empty_marks(), "done": {"done": 1, "logged_at": "2026-11-07 09:00:00"}}
    assert due("rest", marks, False, True, "Душ") is False


# --- ключ habits (шаг Н56.4; числа выдуманные) ---


def test_day_has_habits_with_mark_of_the_day(conn: sqlite3.Connection) -> None:
    from ai_coach.store.habits import add_habit, mark_habit

    habit = add_habit(conn, {"name": "Вода", "unit": "мл", "created_at": "2026-11-01 10:00:00"})
    mark_habit(conn, habit, D, 1, 250.0, f"{D} 09:00:00")
    conn.commit()
    assert view(conn, "12:00")["habits"] == {
        "active": [
            {
                "id": habit,
                "name": "Вода",
                "unit": "мл",
                "done": True,
                "amount": 250.0,
                "practice_id": None,
                "practice": None,
                "before": None,
                "after": None,
            }
        ],
        "drafts": [],
    }


def test_day_habit_shows_linked_practice(conn: sqlite3.Connection) -> None:
    from ai_coach.store.habits import add_habit

    habit = add_habit(conn, {"name": "Вода", "created_at": "2026-11-01 10:00:00"})
    stamp = "2026-11-01 10:00:00"
    practice = conn.execute(
        'INSERT INTO practice (name, kind, minutes, "trigger", steps, created_at, updated_at)'
        " VALUES ('дыхание', 'breathing', 5, 'стресс 4+', 'вдох 4', ?, ?)",
        (stamp, stamp),
    ).lastrowid
    conn.execute("UPDATE habit SET practice_id = ? WHERE id = ?", (practice, habit))
    conn.commit()
    [row] = view(conn, "12:00")["habits"]["active"]
    assert (row["practice_id"], row["practice"]) == (practice, "дыхание")


def test_day_habit_with_deleted_practice_has_null_name(conn: sqlite3.Connection) -> None:
    from ai_coach.store.habits import add_habit

    habit = add_habit(conn, {"name": "Вода", "created_at": "2026-11-01 10:00:00"})
    stamp = "2026-11-01 10:00:00"
    practice = conn.execute(
        'INSERT INTO practice (name, kind, minutes, "trigger", steps, created_at, updated_at,'
        " deleted_at) VALUES ('дыхание', 'breathing', 5, 'стресс 4+', 'вдох 4', ?, ?, ?)",
        (stamp, stamp, stamp),
    ).lastrowid
    conn.execute("UPDATE habit SET practice_id = ? WHERE id = ?", (practice, habit))
    conn.commit()
    [row] = view(conn, "12:00")["habits"]["active"]
    assert row["practice"] is None


def test_day_without_habits_has_empty_habits(conn: sqlite3.Connection) -> None:
    assert view(conn, "12:00")["habits"] == {"active": [], "drafts": []}


def test_day_habits_show_draft_and_hide_rejected(conn: sqlite3.Connection) -> None:
    from ai_coach.mcp_server.habits import propose_habit
    from ai_coach.store.habits import settle_draft

    draft = propose_habit(conn, "Растяжка", "мин")["habit_id"]
    rejected = propose_habit(conn, "Холодный душ")["habit_id"]
    settle_draft(conn, rejected, False, "2026-11-01 10:00:00")
    conn.commit()
    habits = view(conn, "12:00")["habits"]
    assert habits["active"] == []
    assert habits["drafts"] == [{"id": draft, "name": "Растяжка", "unit": "мин"}]


def test_day_habits_follow_selected_day(conn: sqlite3.Connection) -> None:
    from ai_coach.store.habits import add_habit, mark_habit

    habit = add_habit(conn, {"name": "Зарядка", "created_at": "2026-11-01 10:00:00"})
    mark_habit(conn, habit, "2026-11-06", 1, None, "2026-11-06 09:00:00")
    conn.commit()
    other = day_view(conn, date(2026, 11, 6), at("12:00"))
    assert other["habits"]["active"][0]["done"] is True
    assert view(conn, "12:00")["habits"]["active"][0]["done"] is None


def put_labeled_form(conn: sqlite3.Connection, name: str, label: str) -> None:
    import json

    from ai_coach.store.forms import add_form

    fields = [{"key": "k", "type": "number", "label": label}]
    add_form(
        conn,
        {
            "name": name,
            "title": f"Форма {name}",
            "fields_json": json.dumps(fields, ensure_ascii=False),
            "created_at": "2026-11-01 08:00:00",
        },
    )
    conn.commit()


def form_answer(conn: sqlite3.Connection, event_id: int, form: str, time: str) -> None:
    import json

    from ai_coach.store.forms import add_form_entry

    add_form_entry(
        conn,
        {
            "date": D,
            "time": time,
            "event_id": event_id,
            "form": form,
            "values_json": json.dumps({"k": 7}),  # число выдуманное
            "text": "",
        },
    )
    conn.commit()


def test_item_with_changed_form_shows_old_answer_with_its_form_name(
    conn: sqlite3.Connection,
) -> None:
    put_labeled_form(conn, "old", "Подпись старой")
    put_labeled_form(conn, "new", "Подпись новой")
    task = item(conn, "09:00", "10:00", survey="form:new")
    form_answer(conn, task, "old", "09:30:00")
    result = by_id(view(conn, "12:00"), task)
    assert [a["form"] for a in result["marks"]["forms"]] == ["old"]
    assert result["due"] is True


def test_item_with_changed_form_gives_definition_of_old_form(conn: sqlite3.Connection) -> None:
    import json

    put_labeled_form(conn, "old", "Подпись старой")
    put_labeled_form(conn, "new", "Подпись новой")
    task = item(conn, "09:00", "10:00", survey="form:new")
    form_answer(conn, task, "old", "09:30:00")
    result = by_id(view(conn, "12:00"), task)
    assert "Подпись старой" in json.dumps(result, ensure_ascii=False)
    assert result["form"]["name"] == "new"  # текущая форма пункта прежняя


def test_item_old_form_definition_survives_when_old_form_is_archived(
    conn: sqlite3.Connection,
) -> None:
    import json

    from ai_coach.store.forms import archive_form

    put_labeled_form(conn, "old", "Подпись старой")
    put_labeled_form(conn, "new", "Подпись новой")
    task = item(conn, "09:00", "10:00", survey="form:new")
    form_answer(conn, task, "old", "09:30:00")
    archive_form(conn, "old", "2026-11-06 09:00:00")
    conn.commit()
    result = by_id(view(conn, "12:00"), task)
    assert "Подпись старой" in json.dumps(result, ensure_ascii=False)
    assert [a["form"] for a in result["marks"]["forms"]] == ["old"]


def test_item_with_answers_of_both_forms_has_both_names_and_is_not_due(
    conn: sqlite3.Connection,
) -> None:
    put_labeled_form(conn, "old", "Подпись старой")
    put_labeled_form(conn, "new", "Подпись новой")
    task = item(conn, "09:00", "10:00", survey="form:new")
    form_answer(conn, task, "old", "09:30:00")
    form_answer(conn, task, "new", "09:40:00")
    result = by_id(view(conn, "12:00"), task)
    assert [a["form"] for a in result["marks"]["forms"]] == ["old", "new"]
    assert result["marks"]["forms"][0]["values"] == {"k": 7}


def test_item_old_forms_is_dict_name_to_definition_without_current_form(
    conn: sqlite3.Connection,
) -> None:
    put_labeled_form(conn, "old", "Подпись старой")
    put_labeled_form(conn, "new", "Подпись новой")
    task = item(conn, "09:00", "10:00", survey="form:new")
    form_answer(conn, task, "old", "09:30:00")
    form_answer(conn, task, "new", "09:40:00")
    result = by_id(view(conn, "12:00"), task)
    assert list(result["old_forms"]) == ["old"]
    old = result["old_forms"]["old"]
    assert (old["name"], old["title"]) == ("old", "Форма old")
    assert old["fields"][0]["label"] == "Подпись старой"


def test_checkin_changed_from_form_named_feel_to_ready_feel_keeps_old_form_answer(
    conn: sqlite3.Connection,
) -> None:
    put_labeled_form(conn, "feel", "Подпись формы feel")
    checkin = item(conn, "09:00", "10:00", kind="checkin", category=None, survey="feel")
    form_answer(conn, checkin, "feel", "09:30:00")
    result = by_id(view(conn, "12:00"), checkin)
    assert list(result["old_forms"]) == ["feel"]
    assert result["old_forms"]["feel"]["fields"][0]["label"] == "Подпись формы feel"


def test_item_with_only_current_form_answer_has_no_old_forms_key(
    conn: sqlite3.Connection,
) -> None:
    put_labeled_form(conn, "new", "Подпись новой")
    task = item(conn, "09:00", "10:00", survey="form:new")
    form_answer(conn, task, "new", "09:40:00")
    assert "old_forms" not in by_id(view(conn, "12:00"), task)


def test_item_without_survey_gives_all_answer_forms_as_old(conn: sqlite3.Connection) -> None:
    put_labeled_form(conn, "old", "Подпись старой")
    task = item(conn, "09:00", "10:00")
    form_answer(conn, task, "old", "09:30:00")
    assert list(by_id(view(conn, "12:00"), task)["old_forms"]) == ["old"]


def test_item_without_change_keeps_form_answer_and_is_not_due_by_form(
    conn: sqlite3.Connection,
) -> None:
    put_labeled_form(conn, "temp", "Подпись")
    checkin = item(conn, "09:00", "10:00", kind="checkin", category=None, survey="form:temp")
    assert by_id(view(conn, "12:00"), checkin)["due"] is True
    form_answer(conn, checkin, "temp", "09:30:00")
    result = by_id(view(conn, "12:00"), checkin)
    assert result["due"] is False
    assert [a["form"] for a in result["marks"]["forms"]] == ["temp"]


def test_checkin_with_changed_form_is_due_until_answer_of_new_one(
    conn: sqlite3.Connection,
) -> None:
    put_labeled_form(conn, "old", "Подпись старой")
    put_labeled_form(conn, "new", "Подпись новой")
    checkin = item(conn, "09:00", "10:00", kind="checkin", category=None, survey="form:new")
    form_answer(conn, checkin, "old", "09:30:00")
    assert by_id(view(conn, "12:00"), checkin)["due"] is True
    form_answer(conn, checkin, "new", "09:40:00")
    assert by_id(view(conn, "12:00"), checkin)["due"] is False


def test_cooking_with_form_is_not_due_by_form(conn: sqlite3.Connection) -> None:
    put_labeled_form(conn, "new", "Подпись новой")
    cooking = item(
        conn, "09:00", "10:00", kind="meal", category=None, title="Готовка", survey="form:new"
    )
    assert by_id(view(conn, "12:00"), cooking)["due"] is False


# --- Н57г: замер раздражения «до и после» в /api/day (числа выдуманные) ---


def test_day_practice_item_shows_irritation_in_marks(conn: sqlite3.Connection) -> None:
    practice = item(conn, "12:00", "12:15", kind="practice")
    save_mark(conn, mark(practice, "irritation", before=6, after=3), at("12:05"))
    conn.commit()
    row = by_id(view(conn, "15:00"), practice)
    assert row["marks"]["irritation"] == {"before": 6, "after": 3, "logged_at": f"{D} 12:05:00"}


def test_day_practice_item_without_measure_has_null_irritation(conn: sqlite3.Connection) -> None:
    practice = item(conn, "12:00", "12:15", kind="practice")
    assert by_id(view(conn, "15:00"), practice)["marks"]["irritation"] is None


def test_day_irritation_of_other_item_is_not_shown(conn: sqlite3.Connection) -> None:
    first = item(conn, "12:00", "12:15", kind="practice")
    second = item(conn, "13:00", "13:15", kind="practice")
    save_mark(conn, mark(first, "irritation", before=6, after=3), at("12:05"))
    conn.commit()
    assert by_id(view(conn, "15:00"), second)["marks"]["irritation"] is None


def test_day_irritation_clears_due_of_practice(conn: sqlite3.Connection) -> None:
    # Р9 (Н57д): замер ставит «Сделал», красное снимается.
    practice = item(conn, "12:00", "12:15", kind="practice")
    save_mark(conn, mark(practice, "irritation", before=6, after=3), at("12:05"))
    conn.commit()
    assert by_id(view(conn, "15:00"), practice)["due"] is False


def test_day_practice_done_without_measure_is_not_due(conn: sqlite3.Connection) -> None:
    practice = item(conn, "12:00", "12:15", kind="practice")
    save_mark(conn, mark(practice, "done", done=1), at("12:05"))
    conn.commit()
    row = by_id(view(conn, "15:00"), practice)
    assert (row["due"], row["marks"]["irritation"]) == (False, None)


def test_day_practice_done_with_measure_is_not_due(conn: sqlite3.Connection) -> None:
    practice = item(conn, "12:00", "12:15", kind="practice")
    save_mark(conn, mark(practice, "done", done=1), at("12:05"))
    save_mark(conn, mark(practice, "irritation", before=6, after=3), at("12:06"))
    conn.commit()
    assert by_id(view(conn, "15:00"), practice)["due"] is False


def test_due_function_ignores_irritation_mark() -> None:
    from ai_coach.web.day_marks import due, empty_marks

    marks = {**empty_marks(), "irritation": {"before": 6, "after": 3, "logged_at": "x"}}
    assert due("practice", marks, False, True) is True
    assert due("practice", empty_marks(), False, True) is True
    done = {**empty_marks(), "done": {"done": 1, "logged_at": "x"}}
    assert due("practice", done, False, True) is False


def test_day_habit_shows_measure_of_the_day(conn: sqlite3.Connection) -> None:
    from ai_coach.store.habits import add_habit
    from ai_coach.store.irritation import save_irritation

    habit = add_habit(conn, {"name": "Вздох", "created_at": "2026-11-01 10:00:00"})
    stamp = "2026-11-01 10:00:00"
    practice = conn.execute(
        'INSERT INTO practice (name, kind, minutes, "trigger", steps, created_at, updated_at)'
        " VALUES ('дыхание', 'breathing', 2, 'стресс 4+', 'вдох 4', ?, ?)",
        (stamp, stamp),
    ).lastrowid
    conn.execute("UPDATE habit SET practice_id = ? WHERE id = ?", (practice, habit))
    values = {"date": D, "logged_at": f"{D} 13:00:00", "before_score": 6, "after_score": 3}
    save_irritation(conn, {**values, "habit_id": habit, "practice_id": practice})
    conn.commit()
    [row] = view(conn, "15:00")["habits"]["active"]
    assert (row["before"], row["after"]) == (6, 3)


def test_day_habit_measure_of_other_day_is_not_shown(conn: sqlite3.Connection) -> None:
    from ai_coach.store.habits import add_habit
    from ai_coach.store.irritation import save_irritation

    habit = add_habit(conn, {"name": "Вздох", "created_at": "2026-11-01 10:00:00"})
    values = {"date": "2026-11-06", "logged_at": "2026-11-06 13:00:00", "before_score": 6}
    save_irritation(conn, {**values, "after_score": 3, "habit_id": habit, "practice_id": 1})
    conn.commit()
    [row] = view(conn, "15:00")["habits"]["active"]
    assert (row["before"], row["after"]) == (None, None)
