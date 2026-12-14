import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner
from workload_fakes import coach_event

from ai_coach.cli import main
from ai_coach.load.deviations import main_wellbeing
from ai_coach.pantry.service import stock
from ai_coach.store.agenda import add_event, list_done, mark_done, unmark_done, update_event
from ai_coach.store.journal import (
    add_food,
    evening_done,
    list_focus,
    list_food,
    list_food_pending,
    list_slip,
    list_wellbeing,
)
from ai_coach.store.pantry import add_entry
from ai_coach.store.workload import list_counters
from ai_coach.web.day_marks import marks_for_day
from ai_coach.web.errors import MarkError, NoEvent
from ai_coach.web.marks import save_mark

D = "2026-11-08"


def at(hhmm: str) -> datetime:
    return datetime.fromisoformat(f"{D}T{hhmm}:00")


def event(
    conn: sqlite3.Connection,
    kind: str = "task",
    start: str = "10:00",
    end: str = "11:30",
    **fields: Any,
) -> int:
    values = coach_event(
        kind=kind, date=D, start_at=f"{D}T{start}:00", end_at=f"{D}T{end}:00", **fields
    )
    event_id = add_event(conn, values)
    conn.commit()
    return event_id


def payload(event_id: int, mark: str, **fields: Any) -> dict[str, Any]:
    return {"event_id": event_id, "date": D, "mark": mark, **fields}


RATING = {"focus": 4, "fatigue": 2, "effort": 3}
CHECKIN = {"score": 4, "mood": 3, "stress": 2, "irritability": 2}


def test_rating_goes_to_focus_log_with_event_id_and_now(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    row_id = save_mark(conn, payload(eid, "rating", **RATING, text="ок"), at("10:30"))
    [row] = list_focus(conn, D, D)
    assert row["id"] == row_id
    assert (row["event_id"], row["date"], row["logged_at"]) == (eid, D, f"{D} 10:30:00")
    assert (row["focus"], row["fatigue"], row["effort"], row["text"]) == (4, 2, 3, "ок")


def test_coach_log_focus_shows_rating_from_pult(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eid = event(conn)
    save_mark(conn, payload(eid, "rating", **RATING), at("15:00"))
    conn.commit()
    monkeypatch.setenv("AI_COACH_DB", str(tmp_path / "coach.db"))
    result = CliRunner().invoke(main.app, ["log", "focus", "--date", D])
    assert f"{D} 11:30:00  4/2/3" in result.output


def test_past_item_is_logged_at_its_end(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    save_mark(conn, payload(eid, "rating", **RATING), at("15:00"))
    assert list_focus(conn, D, D)[0]["logged_at"] == f"{D} 11:30:00"


def test_rating_is_append_only(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    save_mark(conn, payload(eid, "rating", **RATING), at("10:30"))
    save_mark(conn, payload(eid, "rating", **RATING), at("10:40"))
    assert len(list_focus(conn, D, D)) == 2


def test_feel_has_no_mood_and_stress(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    save_mark(conn, payload(eid, "feel", score=4, text=" текст "), at("10:30"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["event_id"], row["score"], row["text"]) == (eid, 4, "текст")
    assert (row["mood"], row["stress"]) == (None, None)
    assert not evening_done(conn, D)


def test_slip_for_rest_is_saved(conn: sqlite3.Connection) -> None:
    eid = event(conn, "rest")
    save_mark(conn, payload(eid, "slip", text="бесит"), at("10:30"))
    [row] = list_slip(conn, D, D)
    assert (row["event_id"], row["text"]) == (eid, "бесит")


@pytest.mark.parametrize("text", [None, "", "  "])
def test_slip_with_empty_text_is_rejected(conn: sqlite3.Connection, text: str | None) -> None:
    eid = event(conn)
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "slip", text=text), at("10:30"))


def test_rating_for_rest_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn, "rest")
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "rating", **RATING), at("10:30"))


def test_done_upserts_and_unmarks(conn: sqlite3.Connection) -> None:
    eid = event(conn, "practice")
    assert save_mark(conn, payload(eid, "done", done=1), at("10:30")) is None
    save_mark(conn, payload(eid, "done", done=0), at("10:40"))
    [row] = list_done(conn, D, D)
    assert (row["event_id"], row["done"], row["logged_at"]) == (eid, 0, f"{D} 10:40:00")
    save_mark(conn, payload(eid, "done", done=None), at("10:50"))
    assert list_done(conn, D, D) == []


@pytest.mark.parametrize("done", [2, True, "1"])
def test_done_bad_value_is_rejected(conn: sqlite3.Connection, done: Any) -> None:
    eid = event(conn, "practice")
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "done", done=done), at("10:30"))


def test_done_for_task_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "done", done=1), at("10:30"))


def test_checkin_writes_wellbeing_and_hours(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "22:30", "22:45")
    fields = {**CHECKIN, "work": 6, "thoughts": 2, "flow": 1}
    save_mark(conn, payload(eid, "checkin", **fields), at("22:40"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["mood"], row["stress"], row["work_thoughts"], row["flow"]) == (3, 2, 2, 1)
    assert row["event_id"] == eid
    [counter] = list_counters(conn, D, D, "work_hours")
    assert (counter["value"], counter["source"]) == (6, "manual")
    assert evening_done(conn, D)


@pytest.mark.parametrize(
    "extra",
    [
        {"thoughts": 6},
        {"work": 25},
        {"work": "6"},
        {"work": True},
        {"flow": 2},
        {"flow": True},
        {"mood": 0},
    ],
)
def test_checkin_bad_values_are_rejected(conn: sqlite3.Connection, extra: dict[str, Any]) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "checkin", **{**CHECKIN, **extra}), at("20:05"))
    assert list_wellbeing(conn, D, D) == []


def test_checkin_for_task_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "checkin", score=4), at("10:30"))


@pytest.mark.parametrize("score", [0, 6, None, "4", True])
def test_score_out_of_range_is_rejected(conn: sqlite3.Connection, score: Any) -> None:
    eid = event(conn)
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "feel", score=score), at("10:30"))


@pytest.mark.parametrize("status", ["cancelled", "removed"])
def test_inactive_event_is_not_found(conn: sqlite3.Connection, status: str) -> None:
    eid = event(conn)
    update_event(conn, eid, {"status": status})
    with pytest.raises(NoEvent):
        save_mark(conn, payload(eid, "feel", score=3), at("10:30"))


def test_missing_event_is_not_found(conn: sqlite3.Connection) -> None:
    with pytest.raises(NoEvent):
        save_mark(conn, payload(999, "feel", score=3), at("10:30"))


def test_event_id_must_be_int(conn: sqlite3.Connection) -> None:
    with pytest.raises(NoEvent):
        save_mark(conn, payload("1", "feel", score=3), at("10:30"))  # type: ignore[arg-type]


def test_huge_event_id_is_not_found(conn: sqlite3.Connection) -> None:
    with pytest.raises(NoEvent):
        save_mark(conn, payload(2**63, "feel", score=3), at("10:30"))


def test_date_must_be_a_date(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    bad = {**payload(eid, "feel", score=3), "date": "вчера"}
    with pytest.raises(MarkError):
        save_mark(conn, bad, at("10:30"))


def test_repeat_is_marked_only_on_its_day(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15", repeat="weekly")
    off_day = {**payload(eid, "checkin", **CHECKIN), "date": "2026-11-10"}
    with pytest.raises(MarkError):
        save_mark(conn, off_day, datetime.fromisoformat("2026-11-10T20:05:00"))
    next_week = {**payload(eid, "checkin", **CHECKIN), "date": "2026-11-15"}
    save_mark(conn, next_week, datetime.fromisoformat("2026-11-15T21:00:00"))
    [row] = list_wellbeing(conn, "2026-11-15", "2026-11-15")
    assert row["logged_at"] == "2026-11-15 20:15:00"


def test_future_item_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    with pytest.raises(MarkError, match="не начался"):
        save_mark(conn, payload(eid, "feel", score=3), at("09:59"))


def test_training_done_upserts_and_unmarks(conn: sqlite3.Connection) -> None:
    eid = event(conn, "training", "09:00", "09:40")
    assert save_mark(conn, payload(eid, "done", done=1), at("09:50")) is None
    save_mark(conn, payload(eid, "done", done=0), at("09:55"))
    [row] = list_done(conn, D, D)
    assert (row["event_id"], row["done"]) == (eid, 0)
    save_mark(conn, payload(eid, "done", done=None), at("10:00"))
    assert list_done(conn, D, D) == []


@pytest.mark.parametrize(
    ("mark", "fields"), [("feel", {"score": 4}), ("slip", {"text": "пропустил из-за дождя"})]
)
def test_training_feel_and_slip_are_saved_with_event_id(
    conn: sqlite3.Connection, mark: str, fields: dict[str, Any]
) -> None:
    eid = event(conn, "training", "09:00", "09:40")
    save_mark(conn, payload(eid, mark, **fields), at("09:50"))
    rows = list_wellbeing(conn, D, D) if mark == "feel" else list_slip(conn, D, D)
    assert [r["event_id"] for r in rows] == [eid]


@pytest.mark.parametrize(
    ("mark", "fields"), [("food", {"text": "суп"}), ("rating", RATING), ("checkin", {"score": 3})]
)
def test_training_other_marks_are_rejected(
    conn: sqlite3.Connection, mark: str, fields: dict[str, Any]
) -> None:
    eid = event(conn, "training", "09:00", "09:40")
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, mark, **fields), at("09:50"))
    assert str(error.value) == "У этого пункта нет такой отметки."


def test_future_training_done_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn, "training", "09:00", "09:40")
    with pytest.raises(MarkError, match="не начался"):
        save_mark(conn, payload(eid, "done", done=1), at("08:59"))


def test_marks_for_day_training_done_has_value_and_time(conn: sqlite3.Connection) -> None:
    eid = event(conn, "training", "09:00", "09:40")
    save_mark(conn, payload(eid, "done", done=1), at("09:50"))
    assert marks_for_day(conn, D)[eid]["done"] == {"done": 1, "logged_at": f"{D} 09:40:00"}


@pytest.mark.parametrize("kind", ["sleep"])
def test_kinds_without_window_are_rejected(conn: sqlite3.Connection, kind: str) -> None:
    eid = event(conn, kind)
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "feel", score=3), at("10:30"))


def test_morning_feel_is_not_main_after_evening_checkin(conn: sqlite3.Connection) -> None:
    feel = event(conn)
    checkin = event(conn, "checkin", "20:00", "20:15")
    save_mark(conn, payload(feel, "feel", score=2), at("10:30"))
    save_mark(conn, payload(checkin, "checkin", **CHECKIN), at("20:05"))
    assert main_wellbeing(list_wellbeing(conn, D, D))["event_id"] == checkin  # type: ignore[index]


def test_unmark_done_removes_only_its_day_and_reports(conn: sqlite3.Connection) -> None:
    mark_done(conn, 1, D, 1, "x")
    mark_done(conn, 1, "2026-11-09", 1, "x")
    assert unmark_done(conn, 1, D) is True
    assert unmark_done(conn, 1, D) is False
    assert [r["date"] for r in list_done(conn, D, "2026-11-09")] == ["2026-11-09"]


def test_unknown_mark_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "bogus"), at("10:30"))


def test_item_error_prefixes_of_pult_js_match_mark_errors() -> None:
    root = Path(__file__).parent.parent / "src" / "ai_coach" / "web"
    script = (root / "static" / "marks-model.js").read_text(encoding="utf-8")
    block = script.split("const ITEM_ERRORS = [", 1)[1].split("];", 1)[0]
    prefixes = re.findall(r'"([^"]+)"', block)
    source = "".join(
        (root / name).read_text(encoding="utf-8") for name in ("marks.py", "who5.py", "forms.py")
    )
    texts = re.findall(r'MarkError\(\s*f?"([^"]*)"', source)
    assert prefixes
    for prefix in prefixes:
        assert any(text.startswith(prefix) for text in texts), prefix


REFUSALS = [
    ("task", {"mark": "feel", "score": 9}, "score: от 1 до 5."),
    ("task", {"mark": "rating", "focus": 9, "fatigue": 2, "effort": 3}, "focus: от 1 до 5."),
    ("checkin", {"mark": "checkin"}, "score: от 1 до 5."),
    ("checkin", {"mark": "checkin", "score": 4, "mood": 0}, "mood: от 1 до 5."),
    (
        "checkin",
        {"mark": "checkin", "score": 4, "mood": 3, "stress": 2},
        "irritability: от 1 до 5.",
    ),
    (
        "checkin",
        {"mark": "checkin", **CHECKIN, "work": 25},
        "Часы (work) должны быть числом от 0 до 24.",
    ),
    ("checkin", {"mark": "checkin", **CHECKIN, "flow": 2}, "flow: 0 или 1."),
    ("practice", {"mark": "done", "done": 2}, "done: 1, 0 или null."),
    ("sleep", {"mark": "feel", "score": 3}, "У этого пункта пока нет окна отметок."),
    ("meal", {"mark": "food"}, "Текст не может быть пустым."),
    ("meal", {"mark": "done", "done": 1}, "У этого пункта нет такой отметки."),
    ("task", {"mark": "food", "text": "суп"}, "У этого пункта нет такой отметки."),
    ("task", {"mark": "done", "done": 1}, "У этого пункта нет такой отметки."),
    ("task", {"mark": "feel", "score": 3, "date": "вчера"}, "date: нужна дата YYYY-MM-DD."),
]


@pytest.mark.parametrize(("kind", "fields", "message"), REFUSALS)
def test_refusal_text_is_exact(
    conn: sqlite3.Connection, kind: str, fields: dict[str, Any], message: str
) -> None:
    eid = event(conn, kind)
    with pytest.raises(MarkError) as error:
        save_mark(conn, {"event_id": eid, "date": D, **fields}, at("10:30"))
    assert str(error.value) == message


def test_missing_event_text_is_exact(conn: sqlite3.Connection) -> None:
    with pytest.raises(NoEvent) as error:
        save_mark(conn, payload(999, "feel", score=3), at("10:30"))
    assert str(error.value) == "Пункта нет."


def test_off_day_text_is_exact(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15", repeat="weekly")
    off_day = {**payload(eid, "checkin", **CHECKIN), "date": "2026-11-10"}
    with pytest.raises(MarkError) as error:
        save_mark(conn, off_day, datetime.fromisoformat("2026-11-10T20:05:00"))
    assert str(error.value) == "Пункта в этот день нет."


def test_not_started_text_is_exact(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, "feel", score=3), at("09:59"))
    assert str(error.value) == "Пункт ещё не начался."


def test_string_event_id_is_not_found_even_if_such_event_exists(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    with pytest.raises(NoEvent):
        save_mark(conn, payload(str(eid), "feel", score=3), at("10:30"))  # type: ignore[arg-type]


def test_item_can_be_marked_at_its_start_moment(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    save_mark(conn, payload(eid, "feel", score=3), at("10:00"))
    assert list_wellbeing(conn, D, D)[0]["logged_at"] == f"{D} 10:00:00"


def test_logged_at_drops_fractions_of_second(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    save_mark(conn, payload(eid, "feel", score=3), at("10:30").replace(microsecond=500000))
    assert list_wellbeing(conn, D, D)[0]["logged_at"] == f"{D} 10:30:00"


def test_checkin_flow_zero_is_saved(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    save_mark(conn, payload(eid, "checkin", **CHECKIN, flow=0), at("20:05"))
    assert list_wellbeing(conn, D, D)[0]["flow"] == 0


def test_checkin_saves_score_text_and_flow(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    fields = {**CHECKIN, "score": 3, "text": "устал", "flow": 1}
    save_mark(conn, payload(eid, "checkin", **fields), at("20:05"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["score"], row["text"], row["flow"]) == (3, "устал", 1)


def test_checkin_saves_fatigue_and_irritability(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    save_mark(conn, payload(eid, "checkin", **CHECKIN, fatigue=4), at("20:05"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["fatigue"], row["irritability"]) == (4, 2)


def test_checkin_without_fatigue_leaves_it_null(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("20:05"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["fatigue"], row["irritability"]) == (None, 2)


def test_checkin_without_irritability_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    fields = {k: v for k, v in CHECKIN.items() if k != "irritability"}
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, "checkin", **fields), at("20:05"))
    assert str(error.value) == "irritability: от 1 до 5."
    assert list_wellbeing(conn, D, D) == []


@pytest.mark.parametrize("value", [6, 0, "4", True])
def test_checkin_bad_fatigue_is_rejected(conn: sqlite3.Connection, value: Any) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "checkin", **CHECKIN, fatigue=value), at("20:05"))
    assert list_wellbeing(conn, D, D) == []


@pytest.mark.parametrize("value", [6, 0, "4", True])
def test_checkin_bad_irritability_is_rejected(conn: sqlite3.Connection, value: Any) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    fields = {**CHECKIN, "irritability": value}
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "checkin", **fields), at("20:05"))
    assert list_wellbeing(conn, D, D) == []


def test_marks_for_day_feel_has_new_scales(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    save_mark(conn, payload(eid, "checkin", **CHECKIN, fatigue=4), at("20:05"))
    [row] = marks_for_day(conn, D)[eid]["feel"]
    assert (row["fatigue"], row["irritability"]) == (4, 2)


def test_checkin_hours_accept_zero_and_limit(conn: sqlite3.Connection) -> None:
    eid = event(conn, "checkin", "20:00", "20:15")
    save_mark(conn, payload(eid, "checkin", **CHECKIN, work=0, hobby=24), at("20:05"))
    [work] = list_counters(conn, D, D, "work_hours")
    [hobby] = list_counters(conn, D, D, "hobby_hours")
    assert (work["value"], hobby["value"]) == (0, 24)


def test_second_checkin_with_hours_same_day_replaces_counter(conn: sqlite3.Connection) -> None:
    first = event(conn, "checkin", "12:00", "12:15")
    second = event(conn, "checkin", "20:00", "20:15")
    save_mark(conn, payload(first, "checkin", **CHECKIN, work=6), at("12:05"))
    save_mark(conn, payload(second, "checkin", **CHECKIN, work=7), at("20:05"))
    [counter] = list_counters(conn, D, D, "work_hours")
    assert (counter["value"], counter["source"], counter["synced_at"]) == (
        7,
        "manual",
        f"{D} 20:05:00",
    )


def test_second_checkin_with_same_hours_keeps_counter_untouched(conn: sqlite3.Connection) -> None:
    first = event(conn, "checkin", "12:00", "12:15")
    second = event(conn, "checkin", "20:00", "20:15")
    save_mark(conn, payload(first, "checkin", **CHECKIN, work=6), at("12:05"))
    save_mark(conn, payload(second, "checkin", **CHECKIN, work=6), at("20:05"))
    [counter] = list_counters(conn, D, D, "work_hours")
    assert (counter["value"], counter["synced_at"]) == (6, f"{D} 12:05:00")


def test_feel_ignores_checkin_only_fields(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    save_mark(conn, payload(eid, "feel", score=4, mood=3, stress=2, work=5, flow=1), at("10:30"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["mood"], row["stress"], row["flow"]) == (None, None, None)
    assert list_counters(conn, D, D, "work_hours") == []


def test_marks_for_day_done_has_value_and_time(conn: sqlite3.Connection) -> None:
    eid = event(conn, "practice")
    save_mark(conn, payload(eid, "done", done=1), at("10:30"))
    assert marks_for_day(conn, D)[eid]["done"] == {"done": 1, "logged_at": f"{D} 10:30:00"}


def test_food_goes_to_food_log_with_event_id_and_now(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    row_id = save_mark(conn, payload(eid, "food", text=" омлет "), at("08:30"))
    [row] = list_food(conn, D, D)
    assert row["id"] == row_id
    assert (row["event_id"], row["logged_at"], row["text"]) == (eid, f"{D} 08:30:00", "омлет")
    assert row["kcal"] is None


def test_past_meal_is_logged_at_its_end(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    save_mark(conn, payload(eid, "food", text="омлет"), at("15:00"))
    assert list_food(conn, D, D)[0]["logged_at"] == f"{D} 09:00:00"


def test_coach_log_food_shows_entry_from_pult(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    save_mark(conn, payload(eid, "food", text="омлет"), at("08:30"))
    conn.commit()
    monkeypatch.setenv("AI_COACH_DB", str(tmp_path / "coach.db"))
    result = CliRunner().invoke(main.app, ["log", "food", "--date", D])
    assert f"{D} 08:30:00  омлет  [КБЖУ не посчитано]" in result.output


def test_food_entry_from_pult_waits_in_pending(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    save_mark(conn, payload(eid, "food", text="омлет"), at("08:30"))
    assert [r["text"] for r in list_food_pending(conn)] == ["омлет"]


@pytest.mark.parametrize("text", [None, "", "  "])
def test_food_with_empty_text_is_rejected(conn: sqlite3.Connection, text: str | None) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "food", text=text), at("08:30"))
    assert list_food(conn, D, D) == []


def test_food_is_append_only(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    save_mark(conn, payload(eid, "food", text="омлет"), at("08:30"))
    save_mark(conn, payload(eid, "food", text="кофе"), at("08:40"))
    assert [r["text"] for r in list_food(conn, D, D)] == ["омлет", "кофе"]


@pytest.mark.parametrize("kind", ["practice", "rest", "focus", "checkin"])
def test_food_for_other_kinds_is_rejected(conn: sqlite3.Connection, kind: str) -> None:
    eid = event(conn, kind)
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "food", text="суп"), at("10:30"))
    assert list_food(conn, D, D) == []


def test_future_meal_food_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    with pytest.raises(MarkError, match="не начался"):
        save_mark(conn, payload(eid, "food", text="омлет"), at("07:59"))


@pytest.mark.parametrize(
    ("mark", "fields"), [("feel", {"score": 4}), ("slip", {"text": "объелся"})]
)
def test_feel_and_slip_for_meal_are_saved_with_event_id(
    conn: sqlite3.Connection, mark: str, fields: dict[str, Any]
) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    save_mark(conn, payload(eid, mark, **fields), at("08:30"))
    rows = list_wellbeing(conn, D, D) if mark == "feel" else list_slip(conn, D, D)
    assert [r["event_id"] for r in rows] == [eid]


@pytest.mark.parametrize(
    ("mark", "fields"), [("food", {"text": "суп"}), ("feel", {"score": 4}), ("slip", {"text": "х"})]
)
def test_cooking_has_no_window_and_writes_nothing(
    conn: sqlite3.Connection, mark: str, fields: dict[str, Any]
) -> None:
    eid = event(conn, "meal", "08:00", "09:00", title="Готовка")
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, mark, **fields), at("08:30"))
    assert str(error.value) == "У этого пункта пока нет окна отметок."
    assert list_food(conn, D, D) == []
    assert list_wellbeing(conn, D, D) == []
    assert list_slip(conn, D, D) == []


def test_meal_done_is_rejected(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "done", done=1), at("08:30"))


def test_marks_for_day_has_food_of_own_item_and_day(conn: sqlite3.Connection) -> None:
    mine = event(conn, "meal", "08:00", "09:00")
    other = event(conn, "meal", "13:00", "14:00")
    first = save_mark(conn, payload(mine, "food", text="омлет"), at("08:30"))
    save_mark(conn, payload(mine, "food", text="кофе"), at("08:40"))
    save_mark(conn, payload(other, "food", text="суп"), at("13:30"))
    add_food(conn, {"logged_at": f"{D} 08:50:00", "text": "из CLI"})
    add_food(
        conn,
        {"logged_at": "2026-11-07 08:30:00", "text": "вчера", "event_id": mine},
    )
    found = marks_for_day(conn, D)
    assert first is not None
    assert found[mine]["food"] == [
        {
            "id": first,
            "text": "омлет",
            "kcal": None,
            "logged_at": f"{D} 08:30:00",
            "offer_id": None,
        },
        {
            "id": first + 1,
            "text": "кофе",
            "kcal": None,
            "logged_at": f"{D} 08:40:00",
            "offer_id": None,
        },
    ]
    assert [f["text"] for f in found[other]["food"]] == ["суп"]


def test_marks_for_day_food_keeps_kcal_of_ready_entry(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    add_food(
        conn,
        {
            "logged_at": f"{D} 08:30:00",
            "text": "вариант",
            "kcal": 450,
            "protein_g": 30,
            "fat_g": 10,
            "carbs_g": 50,
            "event_id": eid,
        },
    )
    assert marks_for_day(conn, D)[eid]["food"][0]["kcal"] == 450


def test_marks_for_day_food_gives_offer_id_of_offer_entry_and_none_of_own(
    conn: sqlite3.Connection,
) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    add_food(
        conn, {"logged_at": f"{D} 08:30:00", "text": "вариант", "event_id": eid, "offer_id": 77}
    )
    add_food(conn, {"logged_at": f"{D} 08:40:00", "text": "своё", "event_id": eid})
    food = marks_for_day(conn, D)[eid]["food"]
    assert [f["offer_id"] for f in food] == [77, None]


def test_other_marks_have_empty_food(conn: sqlite3.Connection) -> None:
    eid = event(conn, "practice")
    save_mark(conn, payload(eid, "done", done=1), at("10:30"))
    assert marks_for_day(conn, D)[eid]["food"] == []


def survey_checkin(
    conn: sqlite3.Connection, survey: str | None, start: str = "20:00", end: str = "20:15"
) -> int:
    return event(conn, "checkin", start, end, category=None, survey=survey)


NO_SUCH_MARK = "У этого пункта нет такой отметки."


def test_feel_checkin_writes_feel_with_event_id_and_keeps_evening(
    conn: sqlite3.Connection,
) -> None:
    eid = survey_checkin(conn, "feel")
    save_mark(conn, payload(eid, "feel", score=4, text="ок"), at("20:05"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["event_id"], row["score"], row["text"]) == (eid, 4, "ок")
    assert (row["mood"], row["stress"]) == (None, None)
    assert not evening_done(conn, D)


@pytest.mark.parametrize("mark", ["checkin", "rating", "done"])
def test_feel_checkin_refuses_other_marks(conn: sqlite3.Connection, mark: str) -> None:
    eid = survey_checkin(conn, "feel")
    with pytest.raises(MarkError, match=NO_SUCH_MARK):
        save_mark(conn, payload(eid, mark, score=4), at("20:05"))
    assert list_wellbeing(conn, D, D) == []


def test_focus_checkin_writes_rating_with_event_id(conn: sqlite3.Connection) -> None:
    eid = survey_checkin(conn, "focus")
    save_mark(conn, payload(eid, "rating", **RATING), at("20:05"))
    [row] = list_focus(conn, D, D)
    assert (row["event_id"], row["focus"], row["fatigue"], row["effort"]) == (eid, 4, 2, 3)


@pytest.mark.parametrize("mark", ["checkin", "feel", "done"])
def test_focus_checkin_refuses_other_marks(conn: sqlite3.Connection, mark: str) -> None:
    eid = survey_checkin(conn, "focus")
    with pytest.raises(MarkError, match=NO_SUCH_MARK):
        save_mark(conn, payload(eid, mark, score=4, **RATING), at("20:05"))
    assert list_wellbeing(conn, D, D) == []


def test_none_checkin_done_upserts_and_unmarks(conn: sqlite3.Connection) -> None:
    eid = survey_checkin(conn, "none")
    assert save_mark(conn, payload(eid, "done", done=1), at("20:05")) is None
    [row] = list_done(conn, D, D)
    assert (row["event_id"], row["done"]) == (eid, 1)
    save_mark(conn, payload(eid, "done", done=0), at("20:10"))
    assert [r["done"] for r in list_done(conn, D, D)] == [0]
    save_mark(conn, payload(eid, "done", done=None), at("20:12"))
    assert list_done(conn, D, D) == []


@pytest.mark.parametrize("mark", ["checkin", "feel", "rating", "slip"])
def test_none_checkin_refuses_other_marks(conn: sqlite3.Connection, mark: str) -> None:
    eid = survey_checkin(conn, "none")
    with pytest.raises(MarkError, match=NO_SUCH_MARK):
        save_mark(conn, payload(eid, mark, score=4, text="x", **RATING), at("20:05"))
    assert list_wellbeing(conn, D, D) == []


@pytest.mark.parametrize("survey", [None, "evening"])
def test_evening_and_old_checkin_write_checkin_mark(
    conn: sqlite3.Connection, survey: str | None
) -> None:
    eid = survey_checkin(conn, survey, "22:30", "22:45")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("22:40"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["event_id"], row["mood"]) == (eid, 3)
    assert evening_done(conn, D)


@pytest.mark.parametrize("survey", [None, "evening"])
def test_evening_and_old_checkin_refuse_done(conn: sqlite3.Connection, survey: str | None) -> None:
    eid = survey_checkin(conn, survey)
    with pytest.raises(MarkError, match=NO_SUCH_MARK):
        save_mark(conn, payload(eid, "done", done=1), at("20:05"))


def test_survey_of_task_does_not_change_its_marks(conn: sqlite3.Connection) -> None:
    eid = event(conn, "task", survey="feel")
    save_mark(conn, payload(eid, "rating", **RATING), at("10:30"))
    assert len(list_focus(conn, D, D)) == 1


def test_unknown_survey_in_base_gives_no_marks(conn: sqlite3.Connection) -> None:
    eid = survey_checkin(conn, "мусор")
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "checkin", score=4), at("20:05"))


# П10: анкета вечера пульта и правило «вечер закрыт» (22:00, источник), обязательные шкалы.
NEXT_D = "2026-11-09"


def evening_pair(conn: sqlite3.Connection) -> tuple[bool, bool]:
    return evening_done(conn, D), evening_done(conn, NEXT_D)


@pytest.mark.parametrize("survey", [None, "evening"])
def test_evening_pult_entry_of_late_item_closes_own_day_only(
    conn: sqlite3.Connection, survey: str | None
) -> None:
    eid = survey_checkin(conn, survey, "22:30", "22:45")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("22:40"))
    assert evening_pair(conn) == (True, False)


@pytest.mark.parametrize("survey", [None, "evening"])
def test_evening_pult_entry_filled_next_day_closes_original_day(
    conn: sqlite3.Connection, survey: str | None
) -> None:
    eid = survey_checkin(conn, survey, "22:30", "22:45")
    now = datetime.fromisoformat(f"{NEXT_D}T10:00:00")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), now)
    assert list_wellbeing(conn, D, D)[0]["logged_at"] == f"{D} 22:45:00"
    assert evening_pair(conn) == (True, False)


def test_evening_pult_entry_of_morning_item_does_not_close_evening(
    conn: sqlite3.Connection,
) -> None:
    eid = survey_checkin(conn, "evening", "09:30", "09:45")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("09:35"))
    assert len(list_wellbeing(conn, D, D)) == 1
    assert evening_done(conn, D) is False


def test_evening_pult_second_entry_late_for_early_item_stays_before_22(
    conn: sqlite3.Connection,
) -> None:
    eid = survey_checkin(conn, "evening", "21:00", "21:15")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("21:10"))
    assert evening_done(conn, D) is False
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("23:00"))
    assert list_wellbeing(conn, D, D)[1]["logged_at"] == f"{D} 21:15:00"
    assert evening_done(conn, D) is False


def test_evening_pult_entry_of_early_item_does_not_close_evening_in_snapshot(
    conn: sqlite3.Connection,
) -> None:
    from mcp_fakes import call

    eid = survey_checkin(conn, "evening", "21:00", "21:15")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("21:10"))
    conn.commit()
    assert call(conn, "get_morning_snapshot", date=D)["evening_done_today"] is False


def test_evening_pult_boundary_item_ending_before_2200_never_closes(
    conn: sqlite3.Connection,
) -> None:
    eid = survey_checkin(conn, "evening", "21:44", "21:59")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("22:30"))
    assert evening_done(conn, D) is False


def test_evening_pult_boundary_item_ending_at_2200_closes(conn: sqlite3.Connection) -> None:
    eid = survey_checkin(conn, "evening", "21:45", "22:00")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("22:30"))
    assert list_wellbeing(conn, D, D)[0]["logged_at"] == f"{D} 22:00:00"
    assert evening_done(conn, D) is True


def test_evening_pult_item_across_2200_closes_only_with_entry_after_2200(
    conn: sqlite3.Connection,
) -> None:
    eid = survey_checkin(conn, "evening", "21:50", "22:10")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("21:55"))
    assert evening_done(conn, D) is False
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("22:05"))
    assert evening_done(conn, D) is True


def test_evening_pult_item_across_midnight_closes_its_own_day(conn: sqlite3.Connection) -> None:
    values = coach_event(
        kind="checkin",
        date=D,
        start_at=f"{D}T23:50:00",
        end_at=f"{NEXT_D}T00:10:00",
        category=None,
        survey="evening",
    )
    eid = add_event(conn, values)
    conn.commit()
    now = datetime.fromisoformat(f"{NEXT_D}T09:00:00")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), now)
    assert list_wellbeing(conn, D, D)[0]["logged_at"] == f"{NEXT_D} 00:10:00"
    assert evening_pair(conn) == (True, False)


def test_evening_pult_item_after_midnight_closes_neither_day(conn: sqlite3.Connection) -> None:
    values = coach_event(
        kind="checkin",
        date=NEXT_D,
        start_at=f"{NEXT_D}T00:30:00",
        end_at=f"{NEXT_D}T00:45:00",
        category=None,
        survey="evening",
    )
    eid = add_event(conn, values)
    conn.commit()
    body = {"event_id": eid, "date": NEXT_D, "mark": "checkin", **CHECKIN}
    save_mark(conn, body, datetime.fromisoformat(f"{NEXT_D}T00:35:00"))
    assert evening_pair(conn) == (False, False)


@pytest.mark.parametrize(
    "fields",
    [{"score": 4}, {"score": 4, "mood": 3}, {"score": 4, "mood": None, "stress": 2}],
)
def test_evening_pult_entry_without_mood_or_stress_is_refused_with_text(
    conn: sqlite3.Connection, fields: dict[str, Any]
) -> None:
    eid = survey_checkin(conn, "evening", "22:30", "22:45")
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, "checkin", work=6, **fields), at("22:40"))
    expected = "stress: от 1 до 5." if fields.get("mood") == 3 else "mood: от 1 до 5."
    assert str(error.value) == expected
    assert list_wellbeing(conn, D, D) == []
    assert list_counters(conn, D, D, "work_hours") == []


def test_evening_pult_entry_of_early_item_is_saved_with_other_scales_null(
    conn: sqlite3.Connection,
) -> None:
    eid = survey_checkin(conn, "evening", "20:00", "20:15")
    save_mark(conn, payload(eid, "checkin", **CHECKIN), at("20:05"))
    [row] = list_wellbeing(conn, D, D)
    assert (row["event_id"], row["mood"], row["stress"]) == (eid, 3, 2)
    assert row["irritability"] == 2
    for name in ("fatigue", "work_thoughts", "hindrance", "valuable"):
        assert row[name] is None
    assert evening_done(conn, D) is False


def test_feel_mark_of_task_still_takes_score_only(conn: sqlite3.Connection) -> None:
    eid = event(conn)
    save_mark(conn, payload(eid, "feel", score=4), at("10:30"))
    assert len(list_wellbeing(conn, D, D)) == 1


# П8 партия 1: «Съел вариант» списывает продукты из кладовой.
OFFER_ITEMS = [{"what": "рис", "qty": "150 г"}, {"what": "яйцо", "qty": "2 шт"}]


def put_meal_offer(conn: sqlite3.Connection, event_id: int, day: str = D) -> int:
    sql = (
        "INSERT INTO meal_offer (event_id, date, position, name, items_json, kcal, protein_g, "
        "fat_g, carbs_g, groups_json) VALUES (?, ?, 1, 'Рис с яйцом', ?, 400, 15, 10, 60, '[]')"
    )
    cursor = conn.execute(sql, (event_id, day, json.dumps(OFFER_ITEMS)))
    conn.commit()
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def pantry_add(conn: sqlite3.Connection, item: str, qty: float, unit: str) -> None:
    add_entry(
        conn,
        {"item": item, "qty": qty, "unit": unit, "op": "add", "logged_at": f"{D} 07:00:00"},
    )
    conn.commit()


def pantry_amounts(conn: sqlite3.Connection) -> dict[str, float]:
    return {row["item"]: row["qty"] for row in stock(conn)}


def test_offer_entry_lowers_pantry_and_keeps_offer_id(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    offer_id = put_meal_offer(conn, eid)
    pantry_add(conn, "рис", 500, "g")
    pantry_add(conn, "яйцо", 6, "pcs")
    food_id = save_mark(conn, payload(eid, "food", offer_id=offer_id), at("08:30"))
    assert pantry_amounts(conn) == {"рис": 350, "яйцо": 4}
    [row] = list_food(conn, D, D)
    assert (row["id"], row["offer_id"]) == (food_id, offer_id)


def test_text_entry_does_not_touch_pantry_and_has_null_offer_id(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    pantry_add(conn, "рис", 500, "g")
    save_mark(conn, payload(eid, "food", text="рис 150 г"), at("08:30"))
    assert pantry_amounts(conn) == {"рис": 500}
    assert list_food(conn, D, D)[0]["offer_id"] is None


def test_foreign_offer_is_rejected_and_pantry_is_intact(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    other = event(conn, "meal", "13:00", "14:00")
    offer_id = put_meal_offer(conn, other)
    pantry_add(conn, "рис", 500, "g")
    with pytest.raises(MarkError, match="Такого варианта у пункта нет."):
        save_mark(conn, payload(eid, "food", offer_id=offer_id), at("08:30"))
    assert pantry_amounts(conn) == {"рис": 500}
    assert list_food(conn, D, D) == []


def test_past_meal_offer_uses_pantry_by_real_now_not_item_end(conn: sqlite3.Connection) -> None:
    eid = event(conn, "meal", "08:00", "09:00")
    offer_id = put_meal_offer(conn, eid)
    pantry_add(conn, "рис", 500, "g")
    save_entry = {"item": "рис", "qty": 400, "unit": "g", "op": "set", "logged_at": f"{D} 10:00:00"}
    add_entry(conn, save_entry)
    conn.commit()
    save_mark(conn, payload(eid, "food", offer_id=offer_id), at("12:00"))
    assert pantry_amounts(conn) == {"рис": 250}


# --- save_hours: одни часы без записи самочувствия (П17, Г) ---


def hours_counters(conn: sqlite3.Connection) -> list[tuple[str, float, str]]:
    return [(r["kind"], r["value"], r["source"]) for r in list_counters(conn, D, D)]


def test_save_hours_writes_manual_counter_and_answers_empty(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import save_hours

    reply = save_hours(conn, {"date": D, "work": 6.5}, at("21:00"))  # числа выдуманные
    assert reply == {}
    assert hours_counters(conn) == [("work_hours", 6.5, "manual")]


def test_save_hours_stores_source_and_write_moment(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import save_hours

    save_hours(conn, {"date": D, "work": 6.5}, at("21:00"))
    [counter] = list_counters(conn, D, D, "work_hours")
    assert (counter["source"], counter["synced_at"]) == ("manual", f"{D} 21:00:00")


def test_save_hours_moment_drops_fractions_of_second(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import save_hours

    now = datetime.fromisoformat(f"{D}T21:00:07.123456")
    save_hours(conn, {"date": D, "work": 6.5}, now)
    [counter] = list_counters(conn, D, D, "work_hours")
    assert counter["synced_at"] == f"{D} 21:00:07"


def test_save_hours_repeat_with_same_body_keeps_first_write_moment(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.web.marks import save_hours

    save_hours(conn, {"date": D, "work": 6.5}, at("21:00"))
    save_hours(conn, {"date": D, "work": 6.5}, at("21:05"))
    [counter] = list_counters(conn, D, D, "work_hours")
    assert (counter["value"], counter["synced_at"]) == (6.5, f"{D} 21:00:00")


def test_save_hours_writes_no_wellbeing_and_does_not_close_the_evening(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.web.marks import save_hours

    save_hours(conn, {"date": D, "work": 6.5}, at("23:00"))
    assert list_wellbeing(conn, D, D) == []
    assert evening_done(conn, D) is False


def test_save_hours_repeat_replaces_value_in_one_row(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import save_hours

    save_hours(conn, {"date": D, "work": 6.5}, at("21:00"))
    save_hours(conn, {"date": D, "work": 7}, at("21:05"))
    assert hours_counters(conn) == [("work_hours", 7.0, "manual")]


def test_save_hours_writes_only_named_kinds(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import save_hours

    save_hours(conn, {"date": D, "hobby": 1.5, "rest": 0}, at("21:00"))
    assert sorted(hours_counters(conn)) == [
        ("hobby_hours", 1.5, "manual"),
        ("rest_hours", 0.0, "manual"),
    ]


def test_save_hours_writes_a_past_day(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import save_hours

    save_hours(conn, {"date": "2026-11-07", "work": 4}, at("09:00"))
    assert [r["date"] for r in list_counters(conn, "2026-11-07", "2026-11-07")] == ["2026-11-07"]


HOURS_REFUSALS = [
    ({"date": D}, "Часы: нужно хотя бы одно число."),
    ({"date": D, "work": None}, "Часы: нужно хотя бы одно число."),
    ({"date": D, "work": 25}, "Часы (work) должны быть числом от 0 до 24."),
    ({"date": D, "work": "6"}, "Часы (work) должны быть числом от 0 до 24."),
    ({"date": D, "work": True}, "Часы (work) должны быть числом от 0 до 24."),
    ({"date": "2026-11-09", "work": 6}, "Часы: день ещё не наступил."),
    ({"date": "завтра", "work": 6}, "date: нужна дата YYYY-MM-DD."),
    ({"work": 6}, "date: нужна дата YYYY-MM-DD."),
]


@pytest.mark.parametrize(("fields", "text"), HOURS_REFUSALS)
def test_save_hours_refusal_has_exact_text_and_writes_nothing(
    conn: sqlite3.Connection, fields: dict[str, Any], text: str
) -> None:
    from ai_coach.web.marks import save_hours

    with pytest.raises(MarkError) as raised:
        save_hours(conn, fields, at("21:00"))
    assert str(raised.value) == text
    assert list_counters(conn, "2026-11-01", "2026-11-30") == []


def test_save_hours_bad_second_kind_writes_nothing(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import save_hours

    with pytest.raises(MarkError):
        save_hours(conn, {"date": D, "work": 6, "rest": 30}, at("21:00"))
    assert list_counters(conn, D, D) == []


def test_save_hours_today_does_not_enter_no_day_off_before_checkin(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.load.overload import overload_report
    from ai_coach.web.marks import save_hours

    for back in range(1, 7):  # шесть дней работы до D, числа выдуманные
        day = f"2026-11-{8 - back:02d}"
        save_hours(conn, {"date": day, "work": 6}, at("21:00"))
    save_hours(conn, {"date": D, "work": 6}, at("21:00"))
    kinds = [s["kind"] for s in overload_report(conn, D, {})["signals"]]
    assert "no_day_off" not in kinds


def put_form(conn: sqlite3.Connection, name: str) -> None:
    from ai_coach.store.forms import add_form

    fields = [{"key": "temperature", "type": "number", "label": "Температура"}]
    add_form(
        conn,
        {
            "name": name,
            "title": name,
            "fields_json": json.dumps(fields, ensure_ascii=False),
            "created_at": "2026-11-01 08:00:00",
        },
    )
    conn.commit()


def form_answer(conn: sqlite3.Connection, event_id: int, form: str, time: str = "10:30:00") -> None:
    from ai_coach.store.forms import add_form_entry

    add_form_entry(
        conn,
        {
            "date": D,
            "time": time,
            "event_id": event_id,
            "form": form,
            "values_json": json.dumps({"temperature": 36.6}),  # число выдуманное
            "text": "",
        },
    )
    conn.commit()


def is_due_of(
    conn: sqlite3.Connection, eid: int, kind: str, survey: str | None, title: str = ""
) -> bool:
    from ai_coach.web.day_marks import due, empty_marks

    marks = marks_for_day(conn, D).get(eid, empty_marks())
    if kind == "task":  # красное по оценке закрыто, остаётся только форма
        marks = {**marks, "ratings": [{"focus": 4}]}
    if kind == "meal":
        marks = {**marks, "food": [{"id": 1}]}
    return due(kind, marks, False, True, title, None, survey)


def test_marks_forms_answer_has_name_of_its_form(conn: sqlite3.Connection) -> None:
    put_form(conn, "temp")
    eid = event(conn, survey="form:temp")
    form_answer(conn, eid, "temp")
    [answer] = marks_for_day(conn, D)[eid]["forms"]
    assert answer["form"] == "temp"


def test_marks_forms_keep_form_name_of_each_answer_in_time_order(
    conn: sqlite3.Connection,
) -> None:
    put_form(conn, "old")
    put_form(conn, "new")
    eid = event(conn, survey="form:new")
    form_answer(conn, eid, "old", "10:30:00")
    form_answer(conn, eid, "new", "10:40:00")
    assert [a["form"] for a in marks_for_day(conn, D)[eid]["forms"]] == ["old", "new"]


def test_marks_forms_name_of_archived_form_stays(conn: sqlite3.Connection) -> None:
    from ai_coach.store.forms import archive_form

    put_form(conn, "old")
    eid = event(conn, survey="form:old")
    form_answer(conn, eid, "old")
    archive_form(conn, "old", "2026-11-05 09:00:00")
    conn.commit()
    assert marks_for_day(conn, D)[eid]["forms"][0]["form"] == "old"


def test_task_with_changed_form_and_answer_of_old_one_is_due(conn: sqlite3.Connection) -> None:
    put_form(conn, "old")
    put_form(conn, "new")
    eid = event(conn, survey="form:new")
    form_answer(conn, eid, "old")
    assert is_due_of(conn, eid, "task", "form:new") is True


def test_task_with_changed_form_and_answer_of_new_one_is_not_due(conn: sqlite3.Connection) -> None:
    put_form(conn, "old")
    put_form(conn, "new")
    eid = event(conn, survey="form:new")
    form_answer(conn, eid, "old", "10:30:00")
    form_answer(conn, eid, "new", "10:40:00")
    assert is_due_of(conn, eid, "task", "form:new") is False


def test_checkin_with_changed_form_and_answer_of_old_one_is_due(conn: sqlite3.Connection) -> None:
    put_form(conn, "old")
    put_form(conn, "new")
    eid = survey_checkin(conn, "form:new")
    form_answer(conn, eid, "old")
    assert is_due_of(conn, eid, "checkin", "form:new") is True


def test_meal_with_changed_form_and_answer_of_old_one_is_due(conn: sqlite3.Connection) -> None:
    put_form(conn, "old")
    put_form(conn, "new")
    eid = event(conn, "meal", category=None, survey="form:new", title="Обед")
    form_answer(conn, eid, "old")
    assert is_due_of(conn, eid, "meal", "form:new", "Обед") is True


def test_unchanged_form_with_answer_of_it_is_not_due(conn: sqlite3.Connection) -> None:
    put_form(conn, "temp")
    eid = survey_checkin(conn, "form:temp")
    form_answer(conn, eid, "temp")
    assert is_due_of(conn, eid, "checkin", "form:temp") is False


def test_unchanged_form_without_answer_is_due(conn: sqlite3.Connection) -> None:
    put_form(conn, "temp")
    eid = survey_checkin(conn, "form:temp")
    assert is_due_of(conn, eid, "checkin", "form:temp") is True


def test_cooking_with_form_is_never_due_by_form(conn: sqlite3.Connection) -> None:
    put_form(conn, "old")
    put_form(conn, "new")
    eid = event(conn, "meal", category=None, survey="form:new", title="Готовка")
    assert is_due_of(conn, eid, "meal", "form:new", "Готовка") is False
    form_answer(conn, eid, "old")
    assert is_due_of(conn, eid, "meal", "form:new", "Готовка") is False


def test_marks_forms_of_other_event_do_not_close_this_one(conn: sqlite3.Connection) -> None:
    put_form(conn, "temp")
    mine = survey_checkin(conn, "form:temp")
    other = survey_checkin(conn, "form:temp", "21:00", "21:15")
    form_answer(conn, other, "temp")
    assert is_due_of(conn, mine, "checkin", "form:temp") is True


# --- Н57г: отметка irritation у пункта «практика» (числа выдуманные) ---


def practice_item(conn: sqlite3.Connection, **fields: Any) -> tuple[int, int]:
    """Пункт «практика» со связью на живую практику: (id пункта, id практики)."""
    from ai_coach.store.practices import add_practice

    practice = add_practice(
        conn,
        {
            "name": "дыхание",
            "kind": "breathing",
            "minutes": 2,
            "steps": "вдох 4",
            "created_at": "2026-11-01 10:00:00",
        },
    )
    return event(conn, "practice", practice_id=practice, **fields), practice


def irritation_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    from ai_coach.store.irritation import list_irritation

    return list_irritation(conn, "2000-01-01", "2100-01-01")


def test_irritation_is_saved_with_event_practice_and_moment(conn: sqlite3.Connection) -> None:
    eid, practice = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    [row] = irritation_rows(conn)
    assert (row["event_id"], row["habit_id"], row["practice_id"]) == (eid, None, practice)
    assert (row["date"], row["logged_at"]) == (D, f"{D} 10:30:00")
    assert (row["before_score"], row["after_score"]) == (6, 3)


def test_irritation_of_past_item_is_logged_at_its_end(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("15:00"))
    assert irritation_rows(conn)[0]["logged_at"] == f"{D} 11:30:00"


def test_irritation_repeat_replaces_the_day_measure(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    save_mark(conn, payload(eid, "irritation", before=5, after=5), at("10:40"))
    [row] = irritation_rows(conn)
    assert (row["before_score"], row["after_score"]) == (5, 5)


def test_irritation_of_other_item_is_kept(conn: sqlite3.Connection) -> None:
    first, _ = practice_item(conn)
    second = event(conn, "practice", "12:00", "12:30")
    save_mark(conn, payload(first, "irritation", before=6, after=3), at("12:10"))
    save_mark(conn, payload(second, "irritation", before=4, after=1), at("12:10"))
    assert sorted(r["event_id"] for r in irritation_rows(conn)) == sorted([first, second])


@pytest.mark.parametrize("pair", [(0, 0), (10, 10), (0, 10)])
def test_irritation_accepts_the_edges_of_the_scale(
    conn: sqlite3.Connection, pair: tuple[int, int]
) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=pair[0], after=pair[1]), at("10:30"))
    [row] = irritation_rows(conn)
    assert (row["before_score"], row["after_score"]) == pair


@pytest.mark.parametrize("name", ["before", "after"])
@pytest.mark.parametrize("value", [-1, 11, 5.5, "5", True, None])
def test_irritation_bad_score_is_rejected_and_writes_nothing(
    conn: sqlite3.Connection, name: str, value: Any
) -> None:
    eid, _ = practice_item(conn)
    fields = {"before": 6, "after": 3, name: value}
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, "irritation", **fields), at("10:30"))
    assert "нет такой отметки" not in str(error.value)
    assert irritation_rows(conn) == []


@pytest.mark.parametrize("fields", [{"before": 6}, {"after": 3}, {}])
def test_irritation_one_score_or_none_is_rejected(
    conn: sqlite3.Connection, fields: dict[str, Any]
) -> None:
    eid, _ = practice_item(conn)
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, "irritation", **fields), at("10:30"))
    assert "нет такой отметки" not in str(error.value)
    assert irritation_rows(conn) == []


@pytest.mark.parametrize("kind", ["task", "focus", "rest", "training", "meal"])
def test_irritation_for_other_kinds_is_rejected_with_exact_text(
    conn: sqlite3.Connection, kind: str
) -> None:
    eid = event(conn, kind)
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    assert str(error.value) == "У этого пункта нет такой отметки."
    assert irritation_rows(conn) == []


def test_irritation_before_item_start_is_rejected(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, "irritation", before=6, after=3), at("09:59"))
    assert str(error.value) == "Пункт ещё не начался."
    assert irritation_rows(conn) == []


def test_irritation_does_not_write_feel(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    assert list_wellbeing(conn, D, D) == []


# Н57д, Р9: замер у пункта «практика» сам ставит «Сделал» за день тем же моментом.


def test_irritation_marks_the_item_done_with_the_same_moment(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    [done] = list_done(conn, D, D)
    assert (done["event_id"], done["done"], done["logged_at"]) == (eid, 1, f"{D} 10:30:00")
    assert done["logged_at"] == irritation_rows(conn)[0]["logged_at"]


def test_irritation_of_past_item_marks_done_at_its_end(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("15:00"))
    assert list_done(conn, D, D)[0]["logged_at"] == f"{D} 11:30:00"


def test_irritation_repeat_keeps_one_done_row(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    save_mark(conn, payload(eid, "irritation", before=5, after=5), at("10:40"))
    [done] = list_done(conn, D, D)
    assert (done["done"], done["logged_at"]) == (1, f"{D} 10:40:00")
    assert len(irritation_rows(conn)) == 1


def test_irritation_after_skip_turns_the_item_done(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "done", done=0), at("10:20"))
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    [done] = list_done(conn, D, D)
    assert done["done"] == 1
    assert len(irritation_rows(conn)) == 1


def test_skip_after_measure_leaves_skipped_and_no_measure(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    save_mark(conn, payload(eid, "done", done=0), at("10:40"))
    [done] = list_done(conn, D, D)
    assert done["done"] == 0
    assert irritation_rows(conn) == []


def test_rejected_irritation_does_not_mark_done(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    with pytest.raises(MarkError):
        save_mark(conn, payload(eid, "irritation", before=6), at("10:30"))
    assert list_done(conn, D, D) == []


def test_marks_for_day_shows_done_after_irritation(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    assert marks_for_day(conn, D)[eid]["done"] == {"done": 1, "logged_at": f"{D} 10:30:00"}


def test_marks_for_day_has_irritation_of_own_item_only(conn: sqlite3.Connection) -> None:
    mine, _ = practice_item(conn)
    other = event(conn, "practice", "12:00", "12:30")
    save_mark(conn, payload(mine, "irritation", before=6, after=3), at("10:30"))
    marks = marks_for_day(conn, D)
    assert marks[mine]["irritation"] == {"before": 6, "after": 3, "logged_at": f"{D} 10:30:00"}
    assert other not in marks or marks[other]["irritation"] is None


def test_marks_for_day_irritation_of_other_day_is_not_shown(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    assert eid not in marks_for_day(conn, "2026-11-09")


def test_empty_marks_have_no_irritation() -> None:
    from ai_coach.web.day_marks import empty_marks

    assert empty_marks()["irritation"] is None


@pytest.mark.parametrize("done", [0, None])
def test_practice_skip_or_unmark_removes_its_measure(conn: sqlite3.Connection, done: Any) -> None:
    eid, _ = practice_item(conn)
    save_mark(conn, payload(eid, "irritation", before=6, after=3), at("10:30"))
    save_mark(conn, payload(eid, "done", done=1), at("10:31"))
    assert len(irritation_rows(conn)) == 1
    save_mark(conn, payload(eid, "done", done=done), at("10:32"))
    assert irritation_rows(conn) == []


def test_irritation_without_scores_refusal_text_is_exact(conn: sqlite3.Connection) -> None:
    eid, _ = practice_item(conn)
    with pytest.raises(MarkError) as error:
        save_mark(conn, payload(eid, "irritation"), at("10:30"))
    assert str(error.value) == "before и after - только вместе."
