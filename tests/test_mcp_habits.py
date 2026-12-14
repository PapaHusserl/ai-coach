"""get_habits и get_habit_log: привычки и журнал отметок (только чтение)."""

import re
import sqlite3
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp_fakes import call, call_text, db_file, rows, tool_names
from typer.testing import CliRunner

from ai_coach.cli import main

runner = CliRunner()


@pytest.fixture(autouse=True)
def cli_env(conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_COACH_DB", db_file(conn))
    monkeypatch.setenv("AI_COACH_GARMIN_DIR", str(tmp_path / "garmin"))


def coach(*args: str) -> None:
    assert runner.invoke(main.app, list(args)).exit_code == 0


def log(conn: sqlite3.Connection, start: str, end: str) -> list[dict]:
    return rows(conn, "get_habit_log", date_from=start, date_to=end)


def test_tools_exist(conn: sqlite3.Connection) -> None:
    assert {"get_habits", "get_habit_log"} <= tool_names(conn)


# --- get_habits ---


def test_get_habits_on_empty_database(conn: sqlite3.Connection) -> None:
    assert call(conn, "get_habits") == {"rows": [], "truncated": False}


def test_get_habits_row_has_id_name_unit(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода", "--unit", "стаканов")
    coach("habit", "add", "зарядка")
    found = {r["name"]: r for r in rows(conn, "get_habits")}
    assert found["вода"]["unit"] == "стаканов"
    assert found["зарядка"]["unit"] is None
    assert isinstance(found["вода"]["id"], int)


def test_get_habits_hides_deleted(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода")
    coach("habit", "add", "зарядка")
    coach("habit", "delete", "вода")
    assert [r["name"] for r in rows(conn, "get_habits")] == ["зарядка"]


def test_get_habits_has_no_service_fields(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода")
    text = call_text(conn, "get_habits")
    assert "deleted_at" not in text
    assert "created_at" not in text


def test_get_habits_is_capped(conn: sqlite3.Connection) -> None:
    for number in range(100):
        coach("habit", "add", f"привычка {number}")
    result = call(conn, "get_habits")
    assert result["truncated"] is True
    assert len(result["rows"]) <= 60


# --- get_habit_log ---


def test_get_habit_log_on_empty_database(conn: sqlite3.Connection) -> None:
    assert log(conn, "2026-10-01", "2026-10-31") == []


def test_get_habit_log_row_fields(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода", "--unit", "стаканов")
    coach("habit", "done", "вода", "6", "--date", "2026-10-10")
    row = log(conn, "2026-10-10", "2026-10-10")[0]
    assert (row["date"], row["name"], row["unit"]) == ("2026-10-10", "вода", "стаканов")
    assert (row["done"], row["amount"]) == (1, 6)
    assert isinstance(row["habit_id"], int)


def test_get_habit_log_shows_no_as_zero(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "зарядка")
    coach("habit", "done", "зарядка", "--no", "--date", "2026-10-10")
    row = log(conn, "2026-10-10", "2026-10-10")[0]
    assert (row["done"], row["amount"]) == (0, None)


def test_get_habit_log_period_is_inclusive_and_cuts_outside(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "зарядка")
    for day in ("2026-10-08", "2026-10-09", "2026-10-10", "2026-10-11"):
        coach("habit", "done", "зарядка", "--date", day)
    found = [r["date"] for r in log(conn, "2026-10-09", "2026-10-10")]
    assert sorted(found) == ["2026-10-09", "2026-10-10"]


def test_get_habit_log_has_no_unmarked_days(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "зарядка")
    coach("habit", "done", "зарядка", "--date", "2026-10-10")
    assert len(log(conn, "2026-10-01", "2026-10-31")) == 1


def test_get_habit_log_covers_several_habits(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода")
    coach("habit", "add", "зарядка")
    coach("habit", "done", "вода", "--date", "2026-10-10")
    coach("habit", "done", "зарядка", "--date", "2026-10-10")
    assert {r["name"] for r in log(conn, "2026-10-10", "2026-10-10")} == {"вода", "зарядка"}


def test_get_habit_log_end_before_start_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="Конец периода раньше начала."):
        call(conn, "get_habit_log", date_from="2026-10-10", date_to="2026-10-09")


def test_get_habit_log_bad_date_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="YYYY-MM-DD"):
        call(conn, "get_habit_log", date_from="вчера", date_to="2026-10-09")


def test_get_habit_log_period_over_92_days_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="Период не больше 92 дней."):
        call(conn, "get_habit_log", date_from="2026-01-01", date_to="2026-06-01")


def test_get_habit_log_is_capped(conn: sqlite3.Connection) -> None:
    for number in range(70):
        coach("habit", "add", f"привычка {number}")
        coach("habit", "done", f"привычка {number}", "--date", "2026-10-10")
    result = call(conn, "get_habit_log", date_from="2026-10-10", date_to="2026-10-10")
    assert result["truncated"] is True
    assert len(result["rows"]) <= 60


# --- propose_habit (Н56.2) ---


def propose(conn: sqlite3.Connection, name: str = "вода", **extra: str) -> dict:
    return call(conn, "propose_habit", name=name, **extra)


def habit_row(conn: sqlite3.Connection, habit_id: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM habit WHERE id = ?", (habit_id,)).fetchone()


def test_propose_habit_tool_exists(conn: sqlite3.Connection) -> None:
    assert "propose_habit" in tool_names(conn)


def test_propose_habit_creates_draft_with_unit(conn: sqlite3.Connection) -> None:
    habit_id = propose(conn, unit="стаканов")["habit_id"]
    row = habit_row(conn, habit_id)
    assert (row["name"], row["unit"], row["status"]) == ("вода", "стаканов", "draft")
    assert row["deleted_at"] is None


def test_propose_habit_puts_open_item_with_name_in_text(conn: sqlite3.Connection) -> None:
    habit_id = propose(conn, reason="пью мало")["habit_id"]
    items = conn.execute("SELECT * FROM decision_log WHERE kind = 'habit'").fetchall()
    assert len(items) == 1
    assert (items[0]["ref_id"], items[0]["status"]) == (habit_id, "open")
    assert "вода" in items[0]["text"]


@pytest.mark.parametrize("taken", ["вода", "ВОДА"])
def test_propose_habit_refuses_name_of_live_habit(conn: sqlite3.Connection, taken: str) -> None:
    coach("habit", "add", "вода")
    assert propose(conn, name="другая")["habit_id"]
    with pytest.raises(ToolError):
        propose(conn, name=taken)


def test_propose_habit_refuses_name_of_draft_habit(conn: sqlite3.Connection) -> None:
    propose(conn, name="Зарядка")
    with pytest.raises(ToolError):
        propose(conn, name="зарядка")


@pytest.mark.parametrize("empty", ["", "   "])
def test_propose_habit_refuses_empty_name(conn: sqlite3.Connection, empty: str) -> None:
    assert propose(conn, name="другая")["habit_id"]
    with pytest.raises(ToolError):
        propose(conn, name=empty)


def test_propose_habit_error_leaves_no_habit_and_no_item(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода")
    assert propose(conn, name="другая")["habit_id"]
    with pytest.raises(ToolError):
        propose(conn, name="вода")
    assert conn.execute("SELECT count(*) FROM habit").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM decision_log").fetchone()[0] == 1


def test_propose_habit_item_failure_rolls_back_habit(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> int:
        raise ValueError("сбой очереди")

    monkeypatch.setattr("ai_coach.mcp_server.habits.track", broken)
    with pytest.raises(ToolError):
        propose(conn)
    assert conn.execute("SELECT count(*) FROM habit").fetchone()[0] == 0


def test_propose_habit_empty_name_message(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="Название привычки не должно быть пустым."):
        propose(conn, name=" ")


def test_propose_habit_taken_name_message_has_name(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода")
    with pytest.raises(ToolError, match="'вода' уже есть."):
        propose(conn, name="вода")


def test_propose_habit_created_at_is_seconds_format(conn: sqlite3.Connection) -> None:
    habit_id = propose(conn)["habit_id"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", habit_row(conn, habit_id)["created_at"])


def item_text(conn: sqlite3.Connection) -> str:
    return conn.execute("SELECT text FROM decision_log WHERE kind = 'habit'").fetchone()[0]


def test_propose_habit_reason_goes_to_item_text(conn: sqlite3.Connection) -> None:
    propose(conn, reason=" пью мало ")
    assert item_text(conn) == "вода: пью мало"


def test_propose_habit_blank_reason_gives_name_only(conn: sqlite3.Connection) -> None:
    propose(conn, reason="   ")
    assert item_text(conn) == "вода"


# --- get_habits: черновики ---


def test_get_habits_row_keys_are_exact(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода")
    propose(conn, name="зарядка")
    for row in rows(conn, "get_habits"):
        assert set(row) == {"id", "name", "unit", "status", "practice_id", "practice"}


# --- get_habits: связь с практикой (шаг Н57б; числа выдуманные) ---


def add_practice(conn: sqlite3.Connection, name: str = "дыхание") -> int:
    coach("practice", "add", name, "--kind", "breathing")
    return int(conn.execute("SELECT id FROM practice WHERE name = ?", (name,)).fetchone()["id"])


def test_get_habits_linked_habit_has_practice_id_and_name(conn: sqlite3.Connection) -> None:
    practice = add_practice(conn)
    coach("habit", "add", "зарядка", "--practice", "дыхание")
    [row] = rows(conn, "get_habits")
    assert (row["practice_id"], row["practice"]) == (practice, "дыхание")


def test_get_habits_unlinked_habit_has_null_practice(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "вода")
    [row] = rows(conn, "get_habits")
    assert (row["practice_id"], row["practice"]) == (None, None)


def test_get_habits_draft_has_null_practice(conn: sqlite3.Connection) -> None:
    propose(conn, name="вода")
    [row] = rows(conn, "get_habits")
    assert (row["practice_id"], row["practice"]) == (None, None)


def test_get_habits_deleted_practice_gives_null_name(conn: sqlite3.Connection) -> None:
    add_practice(conn)
    coach("habit", "add", "зарядка", "--practice", "дыхание")
    with conn:
        conn.execute("UPDATE practice SET deleted_at = '2026-10-10 09:00:00'")
    [row] = rows(conn, "get_habits")
    assert row["practice"] is None


def test_get_habits_shows_live_and_draft_with_status(conn: sqlite3.Connection) -> None:
    coach("habit", "add", "зарядка")
    propose(conn, name="вода")
    found = {r["name"]: r["status"] for r in rows(conn, "get_habits")}
    assert found == {"зарядка": "active", "вода": "draft"}


def test_get_habits_hides_rejected_draft(conn: sqlite3.Connection) -> None:
    habit_id = propose(conn)["habit_id"]
    conn.execute(
        "UPDATE habit SET status = 'rejected', deleted_at = '2026-10-10 09:00:00' WHERE id = ?",
        (habit_id,),
    )
    assert rows(conn, "get_habits") == []


def test_get_habits_hides_deleted_draft(conn: sqlite3.Connection) -> None:
    habit_id = propose(conn)["habit_id"]
    conn.execute("UPDATE habit SET deleted_at = '2026-10-10 09:00:00' WHERE id = ?", (habit_id,))
    assert rows(conn, "get_habits") == []


# --- get_habit_log: замер «до и после» (шаг Н57в; числа выдуманные) ---


def test_get_habit_log_row_with_measure_has_before_and_after(conn: sqlite3.Connection) -> None:
    add_practice(conn)
    coach("habit", "add", "зарядка", "--practice", "дыхание")
    coach("habit", "done", "зарядка", "--before", "6", "--after", "3", "--date", "2026-10-10")
    [row] = log(conn, "2026-10-10", "2026-10-10")
    assert (row["before"], row["after"]) == (6, 3)


def test_get_habit_log_row_without_measure_has_null_before_and_after(
    conn: sqlite3.Connection,
) -> None:
    coach("habit", "add", "зарядка")
    coach("habit", "done", "зарядка", "--date", "2026-10-10")
    [row] = log(conn, "2026-10-10", "2026-10-10")
    assert "before" in row
    assert "after" in row
    assert (row["before"], row["after"]) == (None, None)


def test_get_habit_log_zero_scores_are_zero_not_null(conn: sqlite3.Connection) -> None:
    add_practice(conn)
    coach("habit", "add", "зарядка", "--practice", "дыхание")
    coach("habit", "done", "зарядка", "--before", "0", "--after", "0", "--date", "2026-10-10")
    [row] = log(conn, "2026-10-10", "2026-10-10")
    assert (row["before"], row["after"]) == (0, 0)


def test_get_habit_log_measure_follows_replacement(conn: sqlite3.Connection) -> None:
    add_practice(conn)
    coach("habit", "add", "зарядка", "--practice", "дыхание")
    coach("habit", "done", "зарядка", "--before", "6", "--after", "3", "--date", "2026-10-10")
    coach("habit", "done", "зарядка", "--before", "5", "--after", "5", "--date", "2026-10-10")
    [row] = log(conn, "2026-10-10", "2026-10-10")
    assert (row["before"], row["after"]) == (5, 5)


def test_get_habit_log_measure_belongs_to_its_own_day_and_habit(conn: sqlite3.Connection) -> None:
    add_practice(conn)
    coach("habit", "add", "зарядка", "--practice", "дыхание")
    coach("habit", "add", "вода")
    coach("habit", "done", "зарядка", "--before", "6", "--after", "3", "--date", "2026-10-10")
    coach("habit", "done", "зарядка", "--date", "2026-10-11")
    coach("habit", "done", "вода", "--date", "2026-10-10")
    found = {
        (r["name"], r["date"]): (r["before"], r["after"])
        for r in log(conn, "2026-10-10", "2026-10-11")
    }
    assert found == {
        ("зарядка", "2026-10-10"): (6, 3),
        ("зарядка", "2026-10-11"): (None, None),
        ("вода", "2026-10-10"): (None, None),
    }


def test_get_habit_log_after_undo_row_is_gone(conn: sqlite3.Connection) -> None:
    add_practice(conn)
    coach("habit", "add", "зарядка", "--practice", "дыхание")
    coach("habit", "done", "зарядка", "--before", "6", "--after", "3", "--date", "2026-10-10")
    coach("habit", "undo", "зарядка", "--date", "2026-10-10")
    assert log(conn, "2026-10-10", "2026-10-10") == []
