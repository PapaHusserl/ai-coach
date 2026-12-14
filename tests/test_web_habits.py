"""Шаг Н56.4: блок «Привычки» пульта — habits_view и save_habit (числа выдуманные).

Форма API (кабан пишет под неё):

habits_view(conn, day: "YYYY-MM-DD") -> {"active": [...], "drafts": [...]}
  active - живые привычки (status active, не удалены) по имени:
    {"id", "name", "unit", "done": True | False | None, "amount": float | None}
    (то же, что habits_on: None - за день не отмечена);
  drafts - черновики тренера (status draft, не удалены) по имени, на любом дне:
    {"id", "name", "unit"}.
  Отклонённые и удалённые не видны. Этот словарь - ключ "habits" в /api/day.

save_habit(conn, payload, now) -> dict; POST /api/habit; ошибка - MarkError (HTTP 400):
  {"habit_id": int, "action": "mark", "date": "YYYY-MM-DD", "done": 1 | 0, "amount": число?}
      отметка за день; повтор заменяет; amount - только при done 1 и у привычки с единицей;
      ответ {"action": "mark"}
  {"habit_id", "action": "unmark", "date"}
      снять отметку дня; отметки нет - не ошибка; ответ {"action": "unmark"}
  {"habit_id", "action": "accept"}   черновик -> active, пункт очереди habit -> yes;
      ответ {"action": "accept"}
  {"habit_id", "action": "reject"}   черновик -> rejected и удалён, пункт -> no;
      ответ {"action": "reject"}
  mark/unmark: дата YYYY-MM-DD не позже сегодня (будущий день - отказ), привычка живая (active);
  accept/reject - только черновик; даты не требуют.
"""

import sqlite3
from datetime import datetime
from typing import Any

import pytest

from ai_coach.store.decisions import get_decision
from ai_coach.store.habits import add_habit, delete_habit, habits_on, settle_draft

D = "2026-11-08"
NOW = datetime.fromisoformat(f"{D}T12:00:00")
STAMP = "2026-11-01 10:00:00"


def new_habit(conn: sqlite3.Connection, name: str = "Вода", unit: str | None = "мл") -> int:
    return add_habit(conn, {"name": name, "unit": unit, "created_at": STAMP})


def new_draft(conn: sqlite3.Connection, name: str = "Растяжка", unit: str | None = None) -> int:
    from ai_coach.mcp_server.habits import propose_habit

    return propose_habit(conn, name, unit)["habit_id"]


def body(habit_id: Any, action: str, day: str | None = D, **extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"habit_id": habit_id, "action": action} | extra
    if day is not None:
        result["date"] = day
    return result


def queue_item(conn: sqlite3.Connection, habit_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id FROM decision_log WHERE kind = 'habit' AND ref_id = ?", (habit_id,)
    ).fetchone()
    item = get_decision(conn, row["id"])
    assert item is not None
    return item


def marked(conn: sqlite3.Connection, day: str = D) -> dict[str, Any]:
    return {r["name"]: r for r in habits_on(conn, day)}


# --- habits_view ---


def test_view_active_habit_has_mark_of_the_day(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    habit = new_habit(conn)
    save_habit(conn, body(habit, "mark", done=1, amount=250), NOW)
    [row] = habits_view(conn, D)["active"]
    assert row == {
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


def test_view_unmarked_habit_has_none(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view

    habit = new_habit(conn, "Зарядка", None)
    [row] = habits_view(conn, D)["active"]
    assert row == {
        "id": habit,
        "name": "Зарядка",
        "unit": None,
        "done": None,
        "amount": None,
        "practice_id": None,
        "practice": None,
        "before": None,
        "after": None,
    }


def link_practice(conn: sqlite3.Connection, habit: int, deleted: bool = False) -> int:
    """Практика «дыхание» и связь с ней привычки прямо в базе (числа выдуманные)."""
    cursor = conn.execute(
        'INSERT INTO practice (name, kind, minutes, "trigger", steps, created_at, updated_at,'
        " deleted_at) VALUES ('дыхание', 'breathing', 5, 'стресс 4+', 'вдох 4', ?, ?, ?)",
        (STAMP, STAMP, STAMP if deleted else None),
    )
    practice = int(cursor.lastrowid or 0)
    conn.execute("UPDATE habit SET practice_id = ? WHERE id = ?", (practice, habit))
    return practice


def test_view_linked_habit_has_practice_id_and_name(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view

    habit = new_habit(conn)
    practice = link_practice(conn, habit)
    [row] = habits_view(conn, D)["active"]
    assert (row["practice_id"], row["practice"]) == (practice, "дыхание")


def test_view_deleted_practice_gives_null_name(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view

    habit = new_habit(conn)
    link_practice(conn, habit, deleted=True)
    [row] = habits_view(conn, D)["active"]
    assert row["practice"] is None


def test_habits_on_linked_habit_has_practice_fields(conn: sqlite3.Connection) -> None:
    habit = new_habit(conn)
    practice = link_practice(conn, habit)
    [row] = habits_on(conn, D)
    assert (row["practice_id"], row["practice"]) == (practice, "дыхание")


def test_habits_on_unlinked_habit_has_null_practice_fields(conn: sqlite3.Connection) -> None:
    new_habit(conn)
    [row] = habits_on(conn, D)
    assert (row["practice_id"], row["practice"]) == (None, None)


def test_habits_on_deleted_practice_gives_null_name(conn: sqlite3.Connection) -> None:
    habit = new_habit(conn)
    link_practice(conn, habit, deleted=True)
    [row] = habits_on(conn, D)
    assert row["practice"] is None


def test_view_done_zero_is_false(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    habit = new_habit(conn)
    save_habit(conn, body(habit, "mark", done=0), NOW)
    assert habits_view(conn, D)["active"][0]["done"] is False


def test_view_mark_of_other_day_is_not_shown(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    habit = new_habit(conn)
    save_habit(conn, body(habit, "mark", "2026-11-07", done=1), NOW)
    assert habits_view(conn, D)["active"][0]["done"] is None


def test_view_empty_without_habits(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view

    assert habits_view(conn, D) == {"active": [], "drafts": []}


def test_view_draft_is_in_drafts_not_in_active(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view

    draft = new_draft(conn, "Растяжка", "мин")
    view = habits_view(conn, D)
    assert view["active"] == []
    assert view["drafts"] == [{"id": draft, "name": "Растяжка", "unit": "мин"}]


def test_view_draft_is_shown_on_any_day(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view

    draft = new_draft(conn)
    for day in ("2026-01-01", D, "2027-01-01"):
        assert [r["id"] for r in habits_view(conn, day)["drafts"]] == [draft]


def test_view_rejected_and_deleted_are_hidden(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view

    rejected = new_draft(conn, "Первая")
    settle_draft(conn, rejected, False, STAMP)
    gone = new_habit(conn, "Вторая")
    delete_habit(conn, gone, STAMP)
    assert habits_view(conn, D) == {"active": [], "drafts": []}


def test_view_sorted_by_name(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view

    new_habit(conn, "Яблоко", None)
    new_habit(conn, "Арбуз", None)
    new_draft(conn, "Я-черновик")
    new_draft(conn, "А-черновик")
    view = habits_view(conn, D)
    assert [r["name"] for r in view["active"]] == ["Арбуз", "Яблоко"]
    assert [r["name"] for r in view["drafts"]] == ["А-черновик", "Я-черновик"]


# --- save_habit: отметка ---


def test_mark_yes_writes_done_one(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    assert save_habit(conn, body(habit, "mark", done=1), NOW) == {"action": "mark"}
    row = marked(conn)["Зарядка"]
    assert (row["done"], row["amount"]) == (True, None)


def test_mark_no_writes_done_zero(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    save_habit(conn, body(habit, "mark", done=0), NOW)
    assert marked(conn)["Зарядка"]["done"] is False


def test_mark_with_amount_for_habit_with_unit(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn)
    save_habit(conn, body(habit, "mark", done=1, amount=1500.5), NOW)
    row = marked(conn)["Вода"]
    assert (row["done"], row["amount"]) == (True, 1500.5)


def test_mark_amount_for_habit_without_unit_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=1, amount=3), NOW)
    assert marked(conn)["Зарядка"]["done"] is None


def test_mark_amount_with_no_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=0, amount=100), NOW)
    assert marked(conn)["Вода"]["done"] is None


@pytest.mark.parametrize("amount", ["100", True, [1]])
def test_mark_bad_amount_is_refused(conn: sqlite3.Connection, amount: Any) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=1, amount=amount), NOW)
    assert marked(conn)["Вода"]["done"] is None


@pytest.mark.parametrize("done", [2, -1, "1", None, True])
def test_mark_bad_done_is_refused(conn: sqlite3.Connection, done: Any) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=done), NOW)
    assert marked(conn)["Вода"]["done"] is None


def test_second_mark_replaces_first(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn)
    save_habit(conn, body(habit, "mark", done=1, amount=100), NOW)
    save_habit(conn, body(habit, "mark", done=0), NOW)
    row = marked(conn)["Вода"]
    assert (row["done"], row["amount"]) == (False, None)
    count = conn.execute("SELECT count(*) FROM habit_log").fetchone()[0]
    assert count == 1


def test_mark_past_day_and_today_are_allowed(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    save_habit(conn, body(habit, "mark", "2026-11-05", done=1), NOW)
    save_habit(conn, body(habit, "mark", D, done=1), NOW)
    assert marked(conn, "2026-11-05")["Зарядка"]["done"] is True
    assert marked(conn, D)["Зарядка"]["done"] is True


def test_mark_future_day_is_refused_and_nothing_written(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", "2026-11-09", done=1), NOW)
    assert conn.execute("SELECT count(*) FROM habit_log").fetchone()[0] == 0


def test_unmark_future_day_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "unmark", "2026-11-09"), NOW)


@pytest.mark.parametrize("day", [None, "мусор", "2026-13-40", 5])
def test_mark_bad_date_is_refused(conn: sqlite3.Connection, day: Any) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    request = body(habit, "mark", None, done=1)
    if day is not None:
        request["date"] = day
    with pytest.raises(MarkError):
        save_habit(conn, request, NOW)
    assert conn.execute("SELECT count(*) FROM habit_log").fetchone()[0] == 0


@pytest.mark.parametrize("habit_id", [999, 0, -1, "1", None, True])
def test_foreign_habit_id_is_refused(conn: sqlite3.Connection, habit_id: Any) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    new_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit_id, "mark", done=1), NOW)
    assert conn.execute("SELECT count(*) FROM habit_log").fetchone()[0] == 0


@pytest.mark.parametrize("action", ["", "toggle", "done", None, 5])
def test_bad_action_is_refused(conn: sqlite3.Connection, action: Any) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, action, done=1), NOW)
    assert conn.execute("SELECT count(*) FROM habit_log").fetchone()[0] == 0


def test_mark_draft_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    draft = new_draft(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(draft, "mark", done=1), NOW)
    assert conn.execute("SELECT count(*) FROM habit_log").fetchone()[0] == 0


def test_mark_rejected_and_deleted_are_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    rejected = new_draft(conn, "Первая")
    settle_draft(conn, rejected, False, STAMP)
    gone = new_habit(conn, "Вторая")
    delete_habit(conn, gone, STAMP)
    for habit_id in (rejected, gone):
        with pytest.raises(MarkError):
            save_habit(conn, body(habit_id, "mark", done=1), NOW)
    assert conn.execute("SELECT count(*) FROM habit_log").fetchone()[0] == 0


# --- save_habit: снять отметку ---


def test_unmark_removes_mark_of_the_day_only(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    save_habit(conn, body(habit, "mark", done=1), NOW)
    save_habit(conn, body(habit, "mark", "2026-11-07", done=1), NOW)
    assert save_habit(conn, body(habit, "unmark"), NOW) == {"action": "unmark"}
    assert marked(conn, D)["Зарядка"]["done"] is None
    assert marked(conn, "2026-11-07")["Зарядка"]["done"] is True


def test_unmark_without_mark_is_not_an_error(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    assert save_habit(conn, body(habit, "unmark"), NOW) == {"action": "unmark"}


def test_unmark_draft_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    draft = new_draft(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(draft, "unmark"), NOW)


# --- save_habit: принять / отклонить ---


def test_accept_makes_draft_active_and_settles_item_yes(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    draft = new_draft(conn, "Растяжка", "мин")
    assert save_habit(conn, body(draft, "accept", None), NOW) == {"action": "accept"}
    view = habits_view(conn, D)
    assert [r["id"] for r in view["active"]] == [draft]
    assert view["drafts"] == []
    item = queue_item(conn, draft)
    assert (item["status"], item["decided_at"] is not None) == ("yes", True)


def test_accepted_habit_can_be_marked(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    draft = new_draft(conn, "Растяжка", "мин")
    save_habit(conn, body(draft, "accept", None), NOW)
    save_habit(conn, body(draft, "mark", done=1, amount=15), NOW)
    assert marked(conn)["Растяжка"]["amount"] == 15.0


def test_reject_hides_draft_frees_name_and_settles_item_no(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    draft = new_draft(conn, "Растяжка")
    assert save_habit(conn, body(draft, "reject", None), NOW) == {"action": "reject"}
    assert habits_view(conn, D) == {"active": [], "drafts": []}
    assert queue_item(conn, draft)["status"] == "no"
    new_habit(conn, "Растяжка", None)  # имя свободно


def test_accept_does_not_touch_other_draft(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    first = new_draft(conn, "Первая")
    second = new_draft(conn, "Вторая")
    save_habit(conn, body(first, "accept", None), NOW)
    assert [r["id"] for r in habits_view(conn, D)["drafts"]] == [second]
    assert queue_item(conn, second)["status"] == "open"


@pytest.mark.parametrize("action", ["accept", "reject"])
def test_settle_of_active_habit_is_refused_and_keeps_it(
    conn: sqlite3.Connection, action: str
) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import habits_view, save_habit

    habit = new_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, action, None), NOW)
    assert [r["id"] for r in habits_view(conn, D)["active"]] == [habit]


@pytest.mark.parametrize("action", ["accept", "reject"])
def test_settle_twice_is_refused(conn: sqlite3.Connection, action: str) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    draft = new_draft(conn)
    save_habit(conn, body(draft, action, None), NOW)
    with pytest.raises(MarkError):
        save_habit(conn, body(draft, action, None), NOW)


@pytest.mark.parametrize("action", ["accept", "reject"])
def test_settle_of_missing_habit_is_refused(conn: sqlite3.Connection, action: str) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    with pytest.raises(MarkError):
        save_habit(conn, body(999, action, None), NOW)


# --- тексты отказов (пульт показывает тело 400) и метки времени ---

NOW_US = datetime.fromisoformat(f"{D}T12:34:56.123456")
STAMP_NOW = f"{D} 12:34:56"


def refusal(conn: sqlite3.Connection, payload: dict[str, Any]) -> str:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    with pytest.raises(MarkError) as info:
        save_habit(conn, payload, NOW)
    return str(info.value)


@pytest.mark.parametrize("day", [None, "мусор", 5])
def test_text_bad_date(conn: sqlite3.Connection, day: Any) -> None:
    habit = new_habit(conn)
    request = body(habit, "mark", None, done=1)
    if day is not None:
        request["date"] = day
    assert refusal(conn, request) == "Дата должна быть YYYY-MM-DD."


def test_text_future_day(conn: sqlite3.Connection) -> None:
    habit = new_habit(conn)
    request = body(habit, "mark", "2026-11-09", done=1)
    assert refusal(conn, request) == "Привычка отмечается за сегодня и прошлые дни."


def test_text_bad_amount(conn: sqlite3.Connection) -> None:
    habit = new_habit(conn)
    assert refusal(conn, body(habit, "mark", done=1, amount="100")) == "amount: число."


@pytest.mark.parametrize("unit,done", [(None, 1), ("мл", 0)])
def test_text_amount_only_with_yes_and_unit(
    conn: sqlite3.Connection, unit: str | None, done: int
) -> None:
    habit = new_habit(conn, "Вода", unit)
    expected = "Число - только к «да» у привычки с единицей."
    assert refusal(conn, body(habit, "mark", done=done, amount=5)) == expected


@pytest.mark.parametrize("habit_id", ["1", None, True])
def test_text_bad_habit_id(conn: sqlite3.Connection, habit_id: Any) -> None:
    assert refusal(conn, body(habit_id, "mark", done=1)) == "Такой привычки нет."


def test_text_habit_not_alive(conn: sqlite3.Connection) -> None:
    draft = new_draft(conn)
    assert refusal(conn, body(draft, "mark", done=1)) == "Такой привычки нет."
    assert refusal(conn, body(999, "unmark")) == "Такой привычки нет."


@pytest.mark.parametrize("action", ["toggle", None])
def test_text_bad_action(conn: sqlite3.Connection, action: Any) -> None:
    habit = new_habit(conn)
    expected = "action: mark, unmark, accept или reject."
    assert refusal(conn, body(habit, action, done=1)) == expected


@pytest.mark.parametrize("done", [2, "1", None])
def test_text_bad_done(conn: sqlite3.Connection, done: Any) -> None:
    habit = new_habit(conn)
    assert refusal(conn, body(habit, "mark", done=done)) == "done: 1 или 0."


@pytest.mark.parametrize("action", ["accept", "reject"])
def test_text_settle_of_active_habit(conn: sqlite3.Connection, action: str) -> None:
    habit = new_habit(conn)
    assert refusal(conn, body(habit, action, None)) == f"Привычка {habit}: не черновик."


def test_mark_writes_logged_at_without_microseconds(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn)
    save_habit(conn, body(habit, "mark", done=1), NOW_US)
    assert conn.execute("SELECT logged_at FROM habit_log").fetchone()[0] == STAMP_NOW


@pytest.mark.parametrize("action", ["accept", "reject"])
def test_settle_writes_updated_at_without_microseconds(
    conn: sqlite3.Connection, action: str
) -> None:
    from ai_coach.web.habits import save_habit

    draft = new_draft(conn)
    save_habit(conn, body(draft, action, None), NOW_US)
    sql = "SELECT updated_at FROM habit WHERE id = ?"
    assert conn.execute(sql, (draft,)).fetchone()[0] == STAMP_NOW


# --- Н57г: замер «до и после» при отметке привычки с практикой (числа выдуманные) ---


def linked_habit(conn: sqlite3.Connection, deleted: bool = False) -> tuple[int, int]:
    """Привычка без единицы со связью на практику: (id привычки, id практики)."""
    habit = new_habit(conn, "Вздох", None)
    return habit, link_practice(conn, habit, deleted)


def measures(conn: sqlite3.Connection, day: str = D) -> list[tuple[Any, ...]]:
    from ai_coach.store.irritation import list_irritation

    rows = list_irritation(conn, day, day)
    return [(r["habit_id"], r["before_score"], r["after_score"]) for r in rows]


def test_mark_with_pair_writes_done_and_measure(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import list_irritation
    from ai_coach.web.habits import save_habit

    habit, practice = linked_habit(conn)
    result = save_habit(conn, body(habit, "mark", done=1, before=6, after=3), NOW_US)
    assert result == {"action": "mark"}
    assert marked(conn)["Вздох"]["done"] is True
    [row] = list_irritation(conn, D, D)
    assert (row["habit_id"], row["event_id"], row["practice_id"]) == (habit, None, practice)
    assert (row["before_score"], row["after_score"], row["logged_at"]) == (6, 3, STAMP_NOW)


def test_mark_without_pair_writes_no_measure(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    save_habit(conn, body(habit, "mark", done=1), NOW)
    assert marked(conn)["Вздох"]["done"] is True
    assert measures(conn) == []


def test_mark_with_pair_repeat_replaces_measure(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    save_habit(conn, body(habit, "mark", done=1, before=6, after=3), NOW)
    save_habit(conn, body(habit, "mark", done=1, before=5, after=5), NOW)
    assert measures(conn) == [(habit, 5, 5)]


def test_mark_repeat_without_pair_keeps_measure(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    save_habit(conn, body(habit, "mark", done=1, before=6, after=3), NOW)
    save_habit(conn, body(habit, "mark", done=1), NOW)
    assert measures(conn) == [(habit, 6, 3)]


@pytest.mark.parametrize("pair", [(0, 0), (10, 10), (0, 10)])
def test_mark_pair_accepts_the_edges_of_the_scale(
    conn: sqlite3.Connection, pair: tuple[int, int]
) -> None:
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    save_habit(conn, body(habit, "mark", done=1, before=pair[0], after=pair[1]), NOW)
    assert measures(conn) == [(habit, *pair)]


@pytest.mark.parametrize("name", ["before", "after"])
@pytest.mark.parametrize("value", [-1, 11, 5.5, "5", True, [1]])
def test_mark_bad_pair_score_is_refused_and_writes_nothing(
    conn: sqlite3.Connection, name: str, value: Any
) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    pair = {"before": 6, "after": 3, name: value}
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=1, **pair), NOW)
    assert measures(conn) == []
    assert marked(conn)["Вздох"]["done"] is None


@pytest.mark.parametrize("pair", [{"before": 6}, {"after": 3}])
def test_mark_one_score_without_the_other_is_refused(
    conn: sqlite3.Connection, pair: dict[str, Any]
) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=1, **pair), NOW)
    assert measures(conn) == []
    assert marked(conn)["Вздох"]["done"] is None


def test_mark_pair_for_habit_without_practice_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit = new_habit(conn, "Зарядка", None)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=1, before=6, after=3), NOW)
    assert measures(conn) == []
    assert marked(conn)["Зарядка"]["done"] is None


def test_mark_pair_for_habit_with_deleted_practice_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn, deleted=True)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=1, before=6, after=3), NOW)
    assert measures(conn) == []


def test_mark_no_with_pair_is_refused_and_writes_nothing(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", done=0, before=6, after=3), NOW)
    assert measures(conn) == []
    assert marked(conn)["Вздох"]["done"] is None


def test_mark_no_removes_earlier_measure_of_the_day(conn: sqlite3.Connection) -> None:
    from ai_coach.store.irritation import save_irritation
    from ai_coach.web.habits import save_habit

    habit, practice = linked_habit(conn)
    stored = {"date": D, "logged_at": STAMP_NOW, "before_score": 6, "after_score": 3}
    save_irritation(conn, {**stored, "habit_id": habit, "practice_id": practice})
    save_habit(conn, body(habit, "mark", done=0), NOW)
    assert marked(conn)["Вздох"]["done"] is False
    assert measures(conn) == []


def test_unmark_removes_measure_of_the_day_only(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    save_habit(conn, body(habit, "mark", done=1, before=6, after=3), NOW)
    save_habit(conn, body(habit, "mark", "2026-11-07", done=1, before=4, after=2), NOW)
    save_habit(conn, body(habit, "unmark"), NOW)
    assert measures(conn, D) == []
    assert measures(conn, "2026-11-07") == [(habit, 4, 2)]


def test_unmark_without_measure_is_not_an_error(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    assert save_habit(conn, body(habit, "unmark"), NOW) == {"action": "unmark"}


def test_mark_pair_on_future_day_is_refused_and_writes_nothing(conn: sqlite3.Connection) -> None:
    from ai_coach.web.errors import MarkError
    from ai_coach.web.habits import save_habit

    habit, _ = linked_habit(conn)
    with pytest.raises(MarkError):
        save_habit(conn, body(habit, "mark", "2026-11-09", done=1, before=6, after=3), NOW)
    assert measures(conn, "2026-11-09") == []


def test_view_shows_measure_of_the_day_on_linked_habit(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    habit, _ = linked_habit(conn)
    save_habit(conn, body(habit, "mark", done=1, before=6, after=3), NOW)
    [row] = habits_view(conn, D)["active"]
    assert (row["before"], row["after"]) == (6, 3)


def test_view_measure_of_other_day_is_not_shown(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    habit, _ = linked_habit(conn)
    save_habit(conn, body(habit, "mark", "2026-11-07", done=1, before=6, after=3), NOW)
    [row] = habits_view(conn, D)["active"]
    assert (row["before"], row["after"]) == (None, None)


def test_view_habit_without_measure_has_null_pair(conn: sqlite3.Connection) -> None:
    from ai_coach.web.habits import habits_view, save_habit

    habit, _ = linked_habit(conn)
    save_habit(conn, body(habit, "mark", done=1), NOW)
    [row] = habits_view(conn, D)["active"]
    assert (row["before"], row["after"]) == (None, None)


# Тексты отказов пульта: в плане их нет, это предположения теста (в стиле соседних).


@pytest.mark.parametrize("pair", [{"before": 6}, {"after": 3}])
def test_text_one_score_without_the_other(conn: sqlite3.Connection, pair: dict[str, Any]) -> None:
    habit, _ = linked_habit(conn)
    expected = "before и after - только вместе."
    assert refusal(conn, body(habit, "mark", done=1, **pair)) == expected


@pytest.mark.parametrize("name", ["before", "after"])
@pytest.mark.parametrize("value", [-1, 11, "5"])
def test_text_bad_score(conn: sqlite3.Connection, name: str, value: Any) -> None:
    habit, _ = linked_habit(conn)
    pair = {"before": 6, "after": 3, name: value}
    assert refusal(conn, body(habit, "mark", done=1, **pair)) == f"{name}: целое от 0 до 10."


def test_text_pair_for_habit_without_practice(conn: sqlite3.Connection) -> None:
    habit = new_habit(conn, "Зарядка", None)
    expected = "Замер до и после - только у привычки с практикой."
    assert refusal(conn, body(habit, "mark", done=1, before=6, after=3)) == expected


def test_text_pair_with_no(conn: sqlite3.Connection) -> None:
    habit, _ = linked_habit(conn)
    expected = "Замер до и после - только к «да»."
    assert refusal(conn, body(habit, "mark", done=0, before=6, after=3)) == expected
