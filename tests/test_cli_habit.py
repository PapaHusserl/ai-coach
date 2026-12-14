"""coach habit add/list/done/undo/edit/delete: привычка - да/нет за день и необязательное число.
Допущения интерфейса: `habit done <id|имя> [число]`, `habit undo <id|имя>`,
`habit edit <id|имя> [--name] [--unit]`, `habit add <имя> [--unit ед]`."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fake_clock import freeze
from typer.testing import CliRunner

from ai_coach.cli import main

runner = CliRunner()
DAY = "2026-10-11"
NOON = f"{DAY} 12:00:00"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "coach.db"
    monkeypatch.setenv("AI_COACH_DB", str(db))
    monkeypatch.setenv("AI_COACH_GARMIN_DIR", str(tmp_path / "garmin"))
    monkeypatch.chdir(tmp_path)

    def no_network(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("habit не должен ходить в Garmin")

    monkeypatch.setattr(main, "load_client", no_network)
    freeze(monkeypatch, NOON)
    return db


def run(*args: str) -> Any:
    return runner.invoke(main.app, list(args))


def query(db: Path, sql: str) -> list[sqlite3.Row]:
    if not db.exists():
        return []
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def habits(db: Path) -> list[sqlite3.Row]:
    return query(db, "SELECT * FROM habit ORDER BY id")


def logs(db: Path) -> list[sqlite3.Row]:
    return query(db, "SELECT * FROM habit_log ORDER BY date, habit_id")


def hid(db: Path, index: int = 0) -> str:
    return str(habits(db)[index]["id"])


# --- add ---


def test_add_saves_habit(isolated: Path) -> None:
    result = run("habit", "add", "зарядка")
    assert result.exit_code == 0
    row = habits(isolated)[0]
    assert (row["name"], row["unit"], row["deleted_at"]) == ("зарядка", None, None)


def test_add_with_unit(isolated: Path) -> None:
    assert run("habit", "add", "вода", "--unit", "стаканов").exit_code == 0
    assert habits(isolated)[0]["unit"] == "стаканов"


def test_add_prints_id(isolated: Path) -> None:
    result = run("habit", "add", "зарядка")
    assert hid(isolated) in result.output


def test_add_empty_name_fails(isolated: Path) -> None:
    assert run("habit", "add", "  ").exit_code == 1
    assert habits(isolated) == []


def test_add_name_of_digits_fails(isolated: Path) -> None:
    assert run("habit", "add", "123").exit_code == 1
    assert habits(isolated) == []


def test_add_duplicate_name_ignoring_case_fails(isolated: Path) -> None:
    run("habit", "add", "Зарядка")
    assert run("habit", "add", "зарядка").exit_code == 1
    assert len(habits(isolated)) == 1


# --- list ---


def test_list_on_empty_database(isolated: Path) -> None:
    assert run("habit", "list").exit_code == 0


def test_list_shows_names_and_units(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    run("habit", "add", "зарядка")
    result = run("habit", "list")
    assert result.exit_code == 0
    for part in ["вода", "стаканов", "зарядка"]:
        assert part in result.output


def test_list_hides_deleted(isolated: Path) -> None:
    run("habit", "add", "вода")
    run("habit", "add", "зарядка")
    run("habit", "delete", hid(isolated, 1))
    result = run("habit", "list")
    assert "вода" in result.output
    assert "зарядка" not in result.output


# --- done ---


def test_done_marks_today_by_id(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert run("habit", "done", hid(isolated)).exit_code == 0
    row = logs(isolated)[0]
    assert (row["date"], row["done"], row["amount"]) == (DAY, 1, None)


def test_done_by_name_ignores_case(isolated: Path) -> None:
    run("habit", "add", "Зарядка")
    assert run("habit", "done", "зарядка").exit_code == 0
    assert len(logs(isolated)) == 1


def test_done_with_amount(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    assert run("habit", "done", "вода", "6").exit_code == 0
    assert logs(isolated)[0]["amount"] == 6


def test_done_amount_with_decimal_comma(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "л")
    assert run("habit", "done", "вода", "1,5").exit_code == 0
    assert logs(isolated)[0]["amount"] == 1.5


def test_done_amount_zero_is_allowed(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "л")
    assert run("habit", "done", "вода", "0").exit_code == 0


@pytest.mark.parametrize("value", ["много", "1.2.3"])
def test_done_bad_amount_fails_and_saves_nothing(isolated: Path, value: str) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    assert run("habit", "done", "вода", value).exit_code == 1
    assert logs(isolated) == []


def test_done_twice_keeps_one_row_and_updates_amount(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    run("habit", "done", "вода", "2")
    assert run("habit", "done", "вода", "5").exit_code == 0
    rows = logs(isolated)
    assert len(rows) == 1
    assert (rows[0]["done"], rows[0]["amount"]) == (1, 5)


def test_done_twice_without_amount_does_not_fail(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "done", "зарядка")
    assert run("habit", "done", "зарядка").exit_code == 0
    assert len(logs(isolated)) == 1


def test_done_marks_only_that_habit(isolated: Path) -> None:
    run("habit", "add", "вода")
    run("habit", "add", "зарядка")
    run("habit", "done", "вода")
    assert [r["habit_id"] for r in logs(isolated)] == [habits(isolated)[0]["id"]]


def test_done_unknown_fails_with_code_1(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert run("habit", "done", "бег").exit_code == 1
    assert run("habit", "done", "99").exit_code == 1
    assert logs(isolated) == []


def test_done_deleted_habit_fails(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "delete", hid(isolated))
    assert run("habit", "done", "зарядка").exit_code == 1
    assert logs(isolated) == []


def test_done_amount_without_unit_fails_and_saves_nothing(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert run("habit", "done", "зарядка", "3").exit_code == 1
    assert logs(isolated) == []


def test_done_without_amount_is_fine_for_habit_without_unit(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert run("habit", "done", "зарядка").exit_code == 0


# --- done --no ---


def test_no_writes_done_zero(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert run("habit", "done", "зарядка", "--no").exit_code == 0
    row = logs(isolated)[0]
    assert (row["date"], row["done"], row["amount"]) == (DAY, 0, None)


def test_no_by_id(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert run("habit", "done", hid(isolated), "--no").exit_code == 0
    assert logs(isolated)[0]["done"] == 0


def test_no_with_amount_fails_and_saves_nothing(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    assert run("habit", "done", "вода", "2", "--no").exit_code == 1
    assert logs(isolated) == []


def test_no_after_done_overwrites_to_zero_and_clears_amount(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    run("habit", "done", "вода", "5")
    assert run("habit", "done", "вода", "--no").exit_code == 0
    rows = logs(isolated)
    assert len(rows) == 1
    assert (rows[0]["done"], rows[0]["amount"]) == (0, None)


def test_done_after_no_overwrites_to_one(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "done", "зарядка", "--no")
    assert run("habit", "done", "зарядка").exit_code == 0
    rows = logs(isolated)
    assert len(rows) == 1
    assert rows[0]["done"] == 1


def test_no_twice_keeps_one_row(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "done", "зарядка", "--no")
    assert run("habit", "done", "зарядка", "--no").exit_code == 0
    assert [r["done"] for r in logs(isolated)] == [0]


def test_no_on_deleted_habit_fails(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "delete", hid(isolated))
    assert run("habit", "done", "зарядка", "--no").exit_code == 1
    assert logs(isolated) == []


# --- undo ---


def test_undo_removes_todays_mark(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "done", "зарядка")
    assert run("habit", "undo", "зарядка").exit_code == 0
    assert [r for r in logs(isolated) if r["done"] == 1] == []


def test_undo_keeps_other_days(isolated: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run("habit", "add", "зарядка")
    run("habit", "done", "зарядка", "--date", "2026-10-10")
    run("habit", "done", "зарядка")
    run("habit", "undo", "зарядка")
    assert [(r["date"], r["done"]) for r in logs(isolated)] == [("2026-10-10", 1)]


def test_undo_keeps_other_habits(isolated: Path) -> None:
    run("habit", "add", "вода")
    run("habit", "add", "зарядка")
    run("habit", "done", "вода")
    run("habit", "done", "зарядка")
    run("habit", "undo", "зарядка")
    done = [r["habit_id"] for r in logs(isolated) if r["done"] == 1]
    assert done == [habits(isolated)[0]["id"]]


def test_undo_without_mark_fails_with_code_1(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert run("habit", "undo", "зарядка").exit_code == 1


def test_undo_unknown_fails_with_code_1(isolated: Path) -> None:
    assert run("habit", "undo", "99").exit_code == 1


def test_done_works_again_after_undo(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "done", "зарядка")
    run("habit", "undo", "зарядка")
    assert run("habit", "done", "зарядка").exit_code == 0
    assert [r["done"] for r in logs(isolated)] == [1]


# --- edit ---


def test_edit_name_and_unit(isolated: Path) -> None:
    run("habit", "add", "вода")
    result = run("habit", "edit", hid(isolated), "--name", "питьё", "--unit", "л")
    assert result.exit_code == 0
    row = habits(isolated)[0]
    assert (row["name"], row["unit"]) == ("питьё", "л")


def test_edit_keeps_history(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    run("habit", "done", "вода", "3")
    run("habit", "edit", hid(isolated), "--name", "питьё")
    assert logs(isolated)[0]["amount"] == 3


def test_edit_to_existing_name_fails(isolated: Path) -> None:
    run("habit", "add", "вода")
    run("habit", "add", "зарядка")
    assert run("habit", "edit", hid(isolated, 1), "--name", "Вода").exit_code == 1
    assert habits(isolated)[1]["name"] == "зарядка"


def test_edit_name_of_digits_fails(isolated: Path) -> None:
    run("habit", "add", "вода")
    assert run("habit", "edit", hid(isolated), "--name", "42").exit_code == 1
    assert habits(isolated)[0]["name"] == "вода"


def test_edit_unknown_fails_with_code_1(isolated: Path) -> None:
    assert run("habit", "edit", "99", "--name", "бег").exit_code == 1


def test_edit_deleted_fails(isolated: Path) -> None:
    run("habit", "add", "вода")
    run("habit", "delete", hid(isolated))
    assert run("habit", "edit", hid(isolated), "--name", "питьё").exit_code == 1


# --- delete (мягкое) ---


def test_delete_marks_habit_and_keeps_row(isolated: Path) -> None:
    run("habit", "add", "вода")
    assert run("habit", "delete", hid(isolated)).exit_code == 0
    rows = habits(isolated)
    assert len(rows) == 1
    assert rows[0]["deleted_at"] is not None


def test_delete_keeps_history(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    run("habit", "done", "вода", "4")
    run("habit", "delete", hid(isolated))
    rows = logs(isolated)
    assert len(rows) == 1
    assert (rows[0]["done"], rows[0]["amount"]) == (1, 4)


def test_delete_by_name(isolated: Path) -> None:
    run("habit", "add", "вода")
    assert run("habit", "delete", "вода").exit_code == 0
    assert habits(isolated)[0]["deleted_at"] is not None


def test_delete_twice_fails_with_code_1(isolated: Path) -> None:
    run("habit", "add", "вода")
    run("habit", "delete", hid(isolated))
    assert run("habit", "delete", hid(isolated)).exit_code == 1


def test_delete_unknown_fails_with_code_1(isolated: Path) -> None:
    assert run("habit", "delete", "99").exit_code == 1


def test_name_can_be_reused_after_delete(isolated: Path) -> None:
    run("habit", "add", "вода")
    run("habit", "delete", hid(isolated))
    assert run("habit", "add", "вода").exit_code == 0
    assert len(habits(isolated)) == 2


# --- черновик тренера (шаг Н56.1) ---


def add_draft(db: Path, name: str = "ночная") -> int:
    """Строка-черновик прямо в базе (создаёт базу, если её ещё нет)."""
    from ai_coach.store.db import open_db

    conn = open_db(db)
    try:
        with conn:
            cursor = conn.execute(
                "INSERT INTO habit (name, unit, created_at, updated_at, status) "
                f"VALUES ('{name}', 'часов', '{NOON}', '{NOON}', 'draft')"
            )
        return int(cursor.lastrowid or 0)
    finally:
        conn.close()


def test_list_hides_draft(isolated: Path) -> None:
    add_draft(isolated)
    run("habit", "add", "вода")
    result = run("habit", "list")
    assert "вода" in result.output
    assert "ночная" not in result.output


def test_done_by_name_of_draft_fails_without_mark(isolated: Path) -> None:
    add_draft(isolated)
    result = run("habit", "done", "ночная")
    assert result.exit_code == 1
    assert "нет" in result.output
    assert logs(isolated) == []


def test_done_by_id_of_draft_fails_without_mark(isolated: Path) -> None:
    draft = add_draft(isolated)
    assert run("habit", "done", str(draft)).exit_code == 1
    assert logs(isolated) == []


def test_draft_name_is_taken_for_add(isolated: Path) -> None:
    add_draft(isolated)
    result = run("habit", "add", "ночная")
    assert result.exit_code == 1
    assert [r["status"] for r in habits(isolated)] == ["draft"]


# --- связь с практикой (шаг Н57б; числа выдуманные) ---


def new_practice(db: Path, name: str = "дыхание") -> str:
    assert run("practice", "add", name, "--kind", "breathing").exit_code == 0
    rows = query(db, f"SELECT id FROM practice WHERE name = '{name}'")
    return str(rows[0]["id"])


def drop_practice(db: Path, pid: str) -> None:
    """Пометка удаления практики (команды удаления практик нет)."""
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE practice SET deleted_at = '2026-10-11 11:00:00' WHERE id = ?", (pid,))


def practice_of(db: Path, index: int = 0) -> Any:
    return query(db, "SELECT practice_id FROM habit ORDER BY id")[index]["practice_id"]


def snapshot(db: Path) -> list[tuple[Any, ...]]:
    return [tuple(r) for r in query(db, "SELECT * FROM habit ORDER BY id")]


def test_add_with_practice_by_id(isolated: Path) -> None:
    pid = new_practice(isolated)
    assert run("habit", "add", "зарядка", "--practice", pid).exit_code == 0
    assert practice_of(isolated) == int(pid)


def test_add_with_practice_by_name(isolated: Path) -> None:
    pid = new_practice(isolated)
    assert run("habit", "add", "зарядка", "--practice", "дыхание").exit_code == 0
    assert practice_of(isolated) == int(pid)


def test_add_without_practice_leaves_null(isolated: Path) -> None:
    assert run("habit", "add", "зарядка").exit_code == 0
    assert practice_of(isolated) is None


@pytest.mark.parametrize("ref", ["99", "нет такой"])
def test_add_with_unknown_practice_fails_and_saves_nothing(isolated: Path, ref: str) -> None:
    new_practice(isolated)
    assert run("habit", "add", "зарядка", "--practice", ref).exit_code == 1
    assert habits(isolated) == []


def test_add_with_deleted_practice_fails(isolated: Path) -> None:
    pid = new_practice(isolated)
    drop_practice(isolated, pid)
    assert run("habit", "add", "зарядка", "--practice", pid).exit_code == 1
    assert habits(isolated) == []


def test_edit_sets_practice_by_name(isolated: Path) -> None:
    pid = new_practice(isolated)
    run("habit", "add", "зарядка")
    assert run("habit", "edit", hid(isolated), "--practice", "дыхание").exit_code == 0
    assert practice_of(isolated) == int(pid)


def test_edit_sets_practice_by_id(isolated: Path) -> None:
    pid = new_practice(isolated)
    run("habit", "add", "зарядка")
    assert run("habit", "edit", "зарядка", "--practice", pid).exit_code == 0
    assert practice_of(isolated) == int(pid)


def test_edit_practice_keeps_name_and_history(isolated: Path) -> None:
    new_practice(isolated)
    run("habit", "add", "вода", "--unit", "стаканов")
    run("habit", "done", "вода", "3")
    assert run("habit", "edit", "вода", "--practice", "дыхание").exit_code == 0
    assert habits(isolated)[0]["name"] == "вода"
    assert logs(isolated)[0]["amount"] == 3


def test_edit_clear_practice_removes_link(isolated: Path) -> None:
    pid = new_practice(isolated)
    run("habit", "add", "зарядка", "--practice", pid)
    assert run("habit", "edit", hid(isolated), "--clear-practice").exit_code == 0
    assert practice_of(isolated) is None


def test_edit_practice_and_clear_together_fails(isolated: Path) -> None:
    pid = new_practice(isolated)
    run("habit", "add", "зарядка", "--practice", pid)
    before = snapshot(isolated)
    result = run("habit", "edit", hid(isolated), "--practice", pid, "--clear-practice")
    assert result.exit_code == 1
    assert snapshot(isolated) == before


@pytest.mark.parametrize("ref", ["99", "нет такой"])
def test_edit_unknown_practice_fails_and_changes_nothing(isolated: Path, ref: str) -> None:
    new_practice(isolated)
    run("habit", "add", "зарядка")
    before = snapshot(isolated)
    assert run("habit", "edit", hid(isolated), "--practice", ref).exit_code == 1
    assert snapshot(isolated) == before


def test_edit_deleted_practice_fails_and_changes_nothing(isolated: Path) -> None:
    pid = new_practice(isolated)
    run("habit", "add", "зарядка")
    drop_practice(isolated, pid)
    before = snapshot(isolated)
    assert run("habit", "edit", hid(isolated), "--practice", pid).exit_code == 1
    assert snapshot(isolated) == before


def test_list_shows_practice_name_of_linked_habit(isolated: Path) -> None:
    new_practice(isolated, "дыхание 4-7-8")
    run("habit", "add", "зарядка", "--practice", "дыхание 4-7-8")
    run("habit", "add", "вода")
    result = run("habit", "list")
    assert result.exit_code == 0
    assert "дыхание 4-7-8" in result.output


def test_list_unlinked_habit_line_has_no_practice_name(isolated: Path) -> None:
    new_practice(isolated, "дыхание 4-7-8")
    run("habit", "add", "зарядка", "--practice", "дыхание 4-7-8")
    run("habit", "add", "вода")
    output = run("habit", "list").output
    assert "дыхание 4-7-8" in output
    line = next(x for x in output.splitlines() if "вода" in x)
    assert "дыхание" not in line


def list_line(output: str, name: str) -> str:
    """Строка привычки без хвоста «  [день: состояние]»."""
    line = next(x for x in output.splitlines() if name in x)
    return line.split("  [")[0]


def test_list_line_of_habit_without_unit_and_practice_is_exact(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert list_line(run("habit", "list").output, "зарядка") == f"{hid(isolated)}  зарядка"


def test_list_line_with_unit_is_exact(isolated: Path) -> None:
    run("habit", "add", "вода", "--unit", "стаканов")
    assert (
        list_line(run("habit", "list").output, "вода") == f"{hid(isolated)}  вода, число в стаканов"
    )


def test_list_line_with_practice_is_exact(isolated: Path) -> None:
    new_practice(isolated)
    run("habit", "add", "зарядка", "--practice", "дыхание")
    expected = f"{hid(isolated)}  зарядка; практика: дыхание"
    assert list_line(run("habit", "list").output, "зарядка") == expected


def test_list_line_after_practice_removal_has_no_practice(isolated: Path) -> None:
    pid = new_practice(isolated)
    run("habit", "add", "зарядка", "--practice", pid)
    drop_practice(isolated, pid)
    assert list_line(run("habit", "list").output, "зарядка") == f"{hid(isolated)}  зарядка"


@pytest.mark.parametrize("command", ["add", "edit"])
def test_unknown_practice_refusal_text_is_exact(isolated: Path, command: str) -> None:
    run("habit", "add", "вода")
    args = ["add", "зарядка"] if command == "add" else ["edit", "вода"]
    result = run("habit", *args, "--practice", "нет такой")
    assert result.exit_code == 1
    assert "Практики 'нет такой' нет." in result.output


# --- замер «до и после» (шаг Н57в; числа выдуманные) ---


def irritation(db: Path) -> list[sqlite3.Row]:
    return query(db, "SELECT * FROM irritation_log ORDER BY date, id")


def linked_habit(db: Path) -> str:
    """Привычка «зарядка», связанная с практикой «дыхание»; id практики."""
    pid = new_practice(db)
    assert run("habit", "add", "зарядка", "--practice", pid).exit_code == 0
    return pid


def test_done_with_pair_marks_and_saves_measure(isolated: Path) -> None:
    pid = linked_habit(isolated)
    assert run("habit", "done", "зарядка", "--before", "6", "--after", "3").exit_code == 0
    assert [(r["done"], r["date"]) for r in logs(isolated)] == [(1, DAY)]
    rows = irritation(isolated)
    assert len(rows) == 1
    row = rows[0]
    assert (row["date"], row["before_score"], row["after_score"]) == (DAY, 6, 3)
    assert (row["habit_id"], row["event_id"], row["practice_id"]) == (
        int(hid(isolated)),
        None,
        int(pid),
    )


def test_done_pair_edges_zero_and_ten_are_fine(isolated: Path) -> None:
    linked_habit(isolated)
    assert run("habit", "done", "зарядка", "--before", "10", "--after", "0").exit_code == 0
    row = irritation(isolated)[0]
    assert (row["before_score"], row["after_score"]) == (10, 0)


@pytest.mark.parametrize(
    ("before", "after"), [("-1", "3"), ("11", "3"), ("6", "-1"), ("6", "11"), ("x", "3")]
)
def test_done_pair_out_of_range_fails_and_saves_nothing(
    isolated: Path, before: str, after: str
) -> None:
    linked_habit(isolated)
    result = run("habit", "done", "зарядка", "--before", before, "--after", after)
    assert result.exit_code != 0
    assert irritation(isolated) == []
    assert logs(isolated) == []


def test_done_before_without_after_fails_with_code_1(isolated: Path) -> None:
    linked_habit(isolated)
    assert run("habit", "done", "зарядка", "--before", "6").exit_code == 1
    assert irritation(isolated) == []
    assert logs(isolated) == []


def test_done_after_without_before_fails_with_code_1(isolated: Path) -> None:
    linked_habit(isolated)
    assert run("habit", "done", "зарядка", "--after", "3").exit_code == 1
    assert irritation(isolated) == []
    assert logs(isolated) == []


def test_done_pair_on_habit_without_practice_fails_and_marks_nothing(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert run("habit", "done", "зарядка", "--before", "6", "--after", "3").exit_code == 1
    assert irritation(isolated) == []
    assert logs(isolated) == []


def test_done_pair_after_practice_removal_fails(isolated: Path) -> None:
    pid = linked_habit(isolated)
    drop_practice(isolated, pid)
    assert run("habit", "done", "зарядка", "--before", "6", "--after", "3").exit_code == 1
    assert irritation(isolated) == []


def test_done_pair_twice_replaces_measure(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка", "--before", "6", "--after", "3")
    assert run("habit", "done", "зарядка", "--before", "5", "--after", "5").exit_code == 0
    rows = irritation(isolated)
    assert [(r["before_score"], r["after_score"]) for r in rows] == [(5, 5)]
    assert len(logs(isolated)) == 1


def test_done_without_pair_keeps_earlier_measure(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка", "--before", "6", "--after", "3")
    assert run("habit", "done", "зарядка").exit_code == 0
    rows = irritation(isolated)
    assert [(r["before_score"], r["after_score"]) for r in rows] == [(6, 3)]


def test_done_without_pair_on_linked_habit_saves_no_measure(isolated: Path) -> None:
    linked_habit(isolated)
    assert run("habit", "done", "зарядка").exit_code == 0
    assert irritation(isolated) == []
    assert len(logs(isolated)) == 1


def test_undo_removes_measure_with_mark(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка", "--before", "6", "--after", "3")
    assert run("habit", "undo", "зарядка").exit_code == 0
    assert logs(isolated) == []
    assert irritation(isolated) == []


def test_undo_keeps_measure_of_other_day(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка", "--before", "6", "--after", "3", "--date", "2026-10-10")
    run("habit", "done", "зарядка", "--before", "4", "--after", "2")
    run("habit", "undo", "зарядка")
    assert [r["date"] for r in irritation(isolated)] == ["2026-10-10"]


def test_no_removes_measure(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка", "--before", "6", "--after", "3")
    assert run("habit", "done", "зарядка", "--no").exit_code == 0
    assert [r["done"] for r in logs(isolated)] == [0]
    assert irritation(isolated) == []


def test_no_with_pair_fails_and_changes_nothing(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка", "--before", "6", "--after", "3")
    result = run("habit", "done", "зарядка", "--no", "--before", "5", "--after", "5")
    assert result.exit_code == 1
    assert [r["done"] for r in logs(isolated)] == [1]
    assert [(r["before_score"], r["after_score"]) for r in irritation(isolated)] == [(6, 3)]


def test_done_pair_with_date_saves_measure_for_that_day(isolated: Path) -> None:
    linked_habit(isolated)
    cmd = ["habit", "done", "зарядка", "--before", "6", "--after", "3", "--date", "2026-10-09"]
    assert run(*cmd).exit_code == 0
    assert [r["date"] for r in irritation(isolated)] == ["2026-10-09"]


def test_list_shows_pair_in_day_state(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка", "--before", "6", "--after", "3")
    line = next(x for x in run("habit", "list").output.splitlines() if "зарядка" in x)
    assert "до 6 → после 3" in line


def test_list_without_measure_has_no_pair(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка")
    line = next(x for x in run("habit", "list").output.splitlines() if "зарядка" in x)
    assert "после" not in line


def test_list_pair_is_per_day(isolated: Path) -> None:
    linked_habit(isolated)
    run("habit", "done", "зарядка", "--before", "6", "--after", "3", "--date", "2026-10-10")
    out = run("habit", "list", "--date", "2026-10-11").output
    line = next(x for x in out.splitlines() if "зарядка" in x)
    assert "до 6" not in line


# --- точные тексты отказов и вывода (добивка мутантов Н57в; числа выдуманные) ---


def test_pair_only_before_refusal_text_is_exact(isolated: Path) -> None:
    linked_habit(isolated)
    result = run("habit", "done", "зарядка", "--before", "6")
    assert result.exit_code == 1
    assert result.output.strip() == "--before и --after - только вместе."


def test_pair_both_given_is_not_refused_as_incomplete(isolated: Path) -> None:
    linked_habit(isolated)
    result = run("habit", "done", "зарядка", "--before", "6", "--after", "3")
    assert result.exit_code == 0
    assert "только вместе" not in result.output


@pytest.mark.parametrize(
    ("before", "after", "flag"),
    [
        ("11", "3", "--before"),
        ("abc", "3", "--before"),
        ("6", "11", "--after"),
        ("6", "abc", "--after"),
        ("²", "3", "--before"),
    ],
)
def test_pair_bad_score_refusal_names_the_flag(
    isolated: Path, before: str, after: str, flag: str
) -> None:
    linked_habit(isolated)
    result = run("habit", "done", "зарядка", "--before", before, "--after", after)
    assert result.exit_code == 1
    assert f"{flag}: целое от 0 до 10." in result.output
    assert not isinstance(result.exception, ValueError)


def test_done_unknown_habit_refusal_text_is_exact(isolated: Path) -> None:
    result = run("habit", "done", "нет такой")
    assert result.exit_code == 1
    assert "Привычки 'нет такой' нет." in result.output


def test_amount_without_unit_refusal_names_the_habit(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    result = run("habit", "done", "зарядка", "5")
    assert result.exit_code == 1
    expected = "У привычки зарядка нет единицы: сначала задай --unit (coach habit edit)."
    assert expected in result.output


def test_pair_without_practice_refusal_names_the_habit(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    result = run("habit", "done", "зарядка", "--before", "6", "--after", "3")
    assert result.exit_code == 1
    assert "У привычки зарядка нет практики: --before/--after не к чему." in result.output


def test_undo_without_mark_refusal_text_is_exact(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    result = run("habit", "undo", "зарядка")
    assert result.exit_code == 1
    assert f"Отметки привычки зарядка за {DAY} нет." in result.output


def test_done_output_text(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    assert f"Привычка зарядка отмечена за {DAY}." in run("habit", "done", "зарядка").output


def test_no_output_text(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    out = run("habit", "done", "зарядка", "--no").output
    assert f"Привычка зарядка отмечена как не сделанная за {DAY}." in out


def test_undo_output_text(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "done", "зарядка")
    assert f"Привычка зарядка снята за {DAY}." in run("habit", "undo", "зарядка").output


def test_done_saves_logged_at_not_null(isolated: Path) -> None:
    run("habit", "add", "зарядка")
    run("habit", "done", "зарядка")
    assert logs(isolated)[0]["logged_at"] == NOON
