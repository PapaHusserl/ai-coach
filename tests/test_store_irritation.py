"""Шаг Н57в: store/irritation.py — замер «до и после» 0–10 у привычки или пункта календаря.

Числа выдуманные."""

import sqlite3
from typing import Any

import pytest

STAMP = "2026-10-11 12:00:00"


def values(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "date": "2026-10-11",
        "logged_at": STAMP,
        "before_score": 6,
        "after_score": 3,
        "habit_id": 1,
        "practice_id": 4,
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None or k != "habit_id"}


def event_values(**over: Any) -> dict[str, Any]:
    base = values(habit_id=None)
    base.pop("habit_id", None)
    base["event_id"] = 9
    base.update(over)
    return base


def test_save_returns_id_and_row_is_listed(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    row_id = save_irritation(conn, values())
    found = list_irritation(conn, "2026-10-11", "2026-10-11")
    assert isinstance(row_id, int)
    assert len(found) == 1
    row = found[0]
    assert (row["date"], row["before_score"], row["after_score"]) == ("2026-10-11", 6, 3)
    assert (row["habit_id"], row["event_id"], row["practice_id"]) == (1, None, 4)


def test_save_event_row(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    save_irritation(conn, event_values())
    row = list_irritation(conn, "2026-10-11", "2026-10-11")[0]
    assert (row["habit_id"], row["event_id"]) == (None, 9)


def test_save_again_replaces_habit_row(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    save_irritation(conn, values())
    save_irritation(conn, values(before_score=5, after_score=5, logged_at="2026-10-11 13:00:00"))
    found = list_irritation(conn, "2026-10-11", "2026-10-11")
    assert [(r["before_score"], r["after_score"]) for r in found] == [(5, 5)]
    assert found[0]["logged_at"] == "2026-10-11 13:00:00"


def test_save_again_replaces_event_row(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    save_irritation(conn, event_values())
    save_irritation(conn, event_values(before_score=2, after_score=1))
    found = list_irritation(conn, "2026-10-11", "2026-10-11")
    assert [(r["before_score"], r["after_score"]) for r in found] == [(2, 1)]


def test_other_habit_same_day_is_a_separate_row(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    save_irritation(conn, values(habit_id=1))
    save_irritation(conn, values(habit_id=2))
    assert len(list_irritation(conn, "2026-10-11", "2026-10-11")) == 2


def test_habit_and_event_same_day_are_two_rows(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    save_irritation(conn, values())
    save_irritation(conn, event_values())
    assert len(list_irritation(conn, "2026-10-11", "2026-10-11")) == 2


def test_save_with_both_habit_and_event_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    with pytest.raises(ValueError):
        save_irritation(conn, values(event_id=9))
    assert list_irritation(conn, "2026-10-01", "2026-10-31") == []


def test_save_with_neither_habit_nor_event_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    bare = values()
    bare.pop("habit_id")
    with pytest.raises(ValueError):
        save_irritation(conn, bare)
    assert list_irritation(conn, "2026-10-01", "2026-10-31") == []


@pytest.mark.parametrize("field", ["before_score", "after_score"])
@pytest.mark.parametrize("score", [0, 10])
def test_score_edges_are_saved(conn: sqlite3.Connection, field: str, score: int) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    save_irritation(conn, values(**{field: score}))
    assert list_irritation(conn, "2026-10-11", "2026-10-11")[0][field] == score


@pytest.mark.parametrize("field", ["before_score", "after_score"])
@pytest.mark.parametrize("score", [-1, 11])
def test_score_out_of_range_is_refused_and_saves_nothing(
    conn: sqlite3.Connection, field: str, score: int
) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    with pytest.raises((ValueError, sqlite3.IntegrityError)):
        save_irritation(conn, values(**{field: score}))
    assert list_irritation(conn, "2026-10-01", "2026-10-31") == []


def test_drop_habit_row_returns_true_and_removes(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import drop_irritation, list_irritation, save_irritation

    save_irritation(conn, values())
    assert drop_irritation(conn, date="2026-10-11", habit_id=1) is True
    assert list_irritation(conn, "2026-10-11", "2026-10-11") == []


def test_drop_event_row_returns_true_and_removes(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import drop_irritation, list_irritation, save_irritation

    save_irritation(conn, event_values())
    assert drop_irritation(conn, date="2026-10-11", event_id=9) is True
    assert list_irritation(conn, "2026-10-11", "2026-10-11") == []


def test_drop_missing_returns_false(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import drop_irritation

    assert drop_irritation(conn, date="2026-10-11", habit_id=1) is False


def test_drop_keeps_other_day_and_other_habit(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import drop_irritation, list_irritation, save_irritation

    save_irritation(conn, values(date="2026-10-10"))
    save_irritation(conn, values(habit_id=2))
    save_irritation(conn, values())
    drop_irritation(conn, date="2026-10-11", habit_id=1)
    left = list_irritation(conn, "2026-10-01", "2026-10-31")
    assert sorted((r["date"], r["habit_id"]) for r in left) == [
        ("2026-10-10", 1),
        ("2026-10-11", 2),
    ]


def test_drop_habit_does_not_touch_event_of_same_day(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import drop_irritation, list_irritation, save_irritation

    save_irritation(conn, values())
    save_irritation(conn, event_values())
    drop_irritation(conn, date="2026-10-11", habit_id=1)
    assert [r["event_id"] for r in list_irritation(conn, "2026-10-11", "2026-10-11")] == [9]


def test_list_is_inclusive_by_period_and_sorted_by_date(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation, save_irritation

    for day in ("2026-10-12", "2026-10-09", "2026-10-10", "2026-10-11", "2026-10-13"):
        save_irritation(conn, values(date=day))
    found = list_irritation(conn, "2026-10-10", "2026-10-12")
    assert [r["date"] for r in found] == ["2026-10-10", "2026-10-11", "2026-10-12"]


def test_list_on_empty_table(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation

    assert list_irritation(conn, "2026-10-01", "2026-10-31") == []


# --- добивка мутантов Н57в (числа выдуманные) ---


@pytest.mark.parametrize("field", ["before_score", "after_score"])
def test_score_eleven_is_value_error_with_text(conn: sqlite3.Connection, field: str) -> None:
    from ai_coach.store.irritation import save_irritation

    with pytest.raises(ValueError) as err:
        save_irritation(conn, values(**{field: 11}))
    assert str(err.value) == f"{field}: целое 0-10."


@pytest.mark.parametrize("bad", ["5", 5.0, None, True])
def test_score_not_int_is_value_error_with_text(conn: sqlite3.Connection, bad: object) -> None:
    from ai_coach.store.irritation import save_irritation

    with pytest.raises(ValueError) as err:
        save_irritation(conn, values(before_score=bad))
    assert str(err.value) == "before_score: целое 0-10."


def test_owner_both_refusal_text_is_exact(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import save_irritation

    with pytest.raises(ValueError) as err:
        save_irritation(conn, values(event_id=9))
    assert str(err.value) == "Нужно ровно одно: habit_id или event_id."


def test_owner_neither_refusal_text_is_exact(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import save_irritation

    bare = values()
    bare.pop("habit_id")
    with pytest.raises(ValueError) as err:
        save_irritation(conn, bare)
    assert str(err.value) == "Нужно ровно одно: habit_id или event_id."
