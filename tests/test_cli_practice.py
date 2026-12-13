"""coach practice add/list/show: справочник практик (дыхание, пауза, прогулка, сон)."""

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from ai_coach.cli import main

runner = CliRunner()
SETTINGS = Path(__file__).resolve().parent.parent / ".claude" / "settings.json"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "coach.db"
    monkeypatch.setenv("AI_COACH_DB", str(db))
    monkeypatch.setenv("AI_COACH_GARMIN_DIR", str(tmp_path / "garmin"))
    monkeypatch.chdir(tmp_path)

    def no_network(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("practice не должен ходить в Garmin")

    monkeypatch.setattr(main, "load_client", no_network)
    return db


def run(*args: str) -> Any:
    return runner.invoke(main.app, list(args))


def practice_rows(db: Path) -> list[sqlite3.Row]:
    if not db.exists():
        return []
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM practice ORDER BY id").fetchall()
    finally:
        conn.close()


def add(name: str = "дыхание 4-7-8", *extra: str) -> Any:
    return run("practice", "add", name, "--kind", "breathing", *extra)


# --- add ---


def test_add_saves_practice(isolated: Path) -> None:
    result = add("дыхание 4-7-8")
    assert result.exit_code == 0
    row = practice_rows(isolated)[0]
    assert (row["name"], row["kind"]) == ("дыхание 4-7-8", "breathing")
    assert row["minutes"] is None
    assert row["deleted_at"] is None


def test_add_with_all_fields(isolated: Path) -> None:
    result = add(
        "дыхание 4-7-8",
        "--minutes",
        "5",
        "--trigger",
        "стресс 4 и выше",
        "--steps",
        "вдох 4, пауза 7, выдох 8",
    )
    assert result.exit_code == 0
    row = practice_rows(isolated)[0]
    assert row["minutes"] == 5
    assert row["trigger"] == "стресс 4 и выше"
    assert row["steps"] == "вдох 4, пауза 7, выдох 8"


@pytest.mark.parametrize("kind", ["breathing", "pause", "walk", "sleep"])
def test_add_every_kind(isolated: Path, kind: str) -> None:
    assert run("practice", "add", "практика", "--kind", kind).exit_code == 0
    assert practice_rows(isolated)[0]["kind"] == kind


def test_add_prints_id(isolated: Path) -> None:
    result = add()
    assert str(practice_rows(isolated)[0]["id"]) in result.output


def test_add_unknown_kind_fails_with_code_1(isolated: Path) -> None:
    result = run("practice", "add", "йога", "--kind", "yoga")
    assert result.exit_code == 1
    assert practice_rows(isolated) == []


@pytest.mark.parametrize("value", ["0", "-5", "много"])
def test_add_bad_minutes_fails_with_code_1(isolated: Path, value: str) -> None:
    result = add("дыхание", "--minutes", value)
    assert result.exit_code == 1
    assert practice_rows(isolated) == []


def test_add_empty_name_fails(isolated: Path) -> None:
    assert add("  ").exit_code == 1
    assert practice_rows(isolated) == []


def test_add_name_of_digits_fails(isolated: Path) -> None:
    assert add("123").exit_code == 1
    assert practice_rows(isolated) == []


def test_add_duplicate_name_ignoring_case_fails(isolated: Path) -> None:
    add("Прогулка")
    assert add("прогулка").exit_code == 1
    assert len(practice_rows(isolated)) == 1


# --- list / show ---


def test_list_on_empty_database(isolated: Path) -> None:
    assert run("practice", "list").exit_code == 0


def test_list_shows_names_and_kinds(isolated: Path) -> None:
    add("дыхание 4-7-8")
    run("practice", "add", "прогулка у воды", "--kind", "walk")
    result = run("practice", "list")
    assert result.exit_code == 0
    for part in ["дыхание 4-7-8", "прогулка у воды", "breathing", "walk"]:
        assert part in result.output


def test_list_hides_deleted(isolated: Path) -> None:
    add("дыхание")
    add("пауза у окна")
    conn = sqlite3.connect(isolated)
    conn.execute("UPDATE practice SET deleted_at = '2026-10-11 10:00:00' WHERE name = 'дыхание'")
    conn.commit()
    conn.close()
    result = run("practice", "list")
    assert "пауза у окна" in result.output
    assert "дыхание" not in result.output


def test_show_by_id_prints_all_fields(isolated: Path) -> None:
    add("дыхание 4-7-8", "--minutes", "5", "--trigger", "перед сном", "--steps", "вдох, выдох")
    pid = str(practice_rows(isolated)[0]["id"])
    result = run("practice", "show", pid)
    assert result.exit_code == 0
    for part in ["дыхание 4-7-8", "breathing", "5", "перед сном", "вдох, выдох"]:
        assert part in result.output


def test_show_by_name_ignores_case(isolated: Path) -> None:
    add("Дыхание", "--steps", "вдох, выдох")
    result = run("practice", "show", "дыхание")
    assert result.exit_code == 0
    assert "вдох, выдох" in result.output


def test_show_unknown_fails_with_code_1(isolated: Path) -> None:
    add("дыхание")
    assert run("practice", "show", "прогулка").exit_code == 1
    assert run("practice", "show", "99").exit_code == 1


# --- edit (числа выдуманные) ---


def full_practice() -> str:
    add(
        "дыхание",
        "--minutes",
        "5",
        "--trigger",
        "стресс; перед сном",
        "--steps",
        "вдох 4, выдох 6",
    )
    return str(practice_rows(Path(os.environ["AI_COACH_DB"]))[0]["id"])


def test_edit_trigger_only_keeps_rest_and_id(isolated: Path) -> None:
    pid = full_practice()
    result = run("practice", "edit", pid, "--trigger", "стресс 4 и выше")
    assert result.exit_code == 0
    rows = practice_rows(isolated)
    assert len(rows) == 1
    row = rows[0]
    assert str(row["id"]) == pid
    assert (row["name"], row["kind"], row["minutes"]) == ("дыхание", "breathing", 5)
    assert (row["trigger"], row["steps"]) == ("стресс 4 и выше", "вдох 4, выдох 6")


def test_edit_shows_new_trigger_in_show(isolated: Path) -> None:
    pid = full_practice()
    run("practice", "edit", pid, "--trigger", "после обеда")
    assert "после обеда" in run("practice", "show", pid).output


def test_edit_by_name_ignores_case(isolated: Path) -> None:
    full_practice()
    assert run("practice", "edit", "ДЫХАНИЕ", "--minutes", "7").exit_code == 0
    assert practice_rows(isolated)[0]["minutes"] == 7


def test_edit_name_kind_steps(isolated: Path) -> None:
    pid = full_practice()
    result = run(
        "practice", "edit", pid, "--name", "дыхание 4-6", "--kind", "pause", "--steps", "сесть"
    )
    assert result.exit_code == 0
    row = practice_rows(isolated)[0]
    assert (row["name"], row["kind"], row["steps"]) == ("дыхание 4-6", "pause", "сесть")


def test_edit_name_taken_by_other_live_practice_fails(isolated: Path) -> None:
    add("дыхание")
    run("practice", "add", "прогулка", "--kind", "walk")
    result = run("practice", "edit", "прогулка", "--name", "Дыхание")
    assert result.exit_code == 1
    assert "уже есть" in result.output
    assert [row["name"] for row in practice_rows(isolated)] == ["дыхание", "прогулка"]


def test_edit_same_name_of_itself_is_ok(isolated: Path) -> None:
    add("дыхание")
    assert run("practice", "edit", "дыхание", "--name", "Дыхание").exit_code == 0
    assert practice_rows(isolated)[0]["name"] == "Дыхание"


def test_edit_without_flags_fails_nothing_to_change(isolated: Path) -> None:
    add("дыхание")
    result = run("practice", "edit", "дыхание")
    assert result.exit_code == 1
    assert "Нечего менять" in result.output


def test_edit_minutes_zero_fails(isolated: Path) -> None:
    pid = full_practice()
    assert run("practice", "edit", pid, "--minutes", "0").exit_code == 1
    assert practice_rows(isolated)[0]["minutes"] == 5


@pytest.mark.parametrize("field", ["trigger", "steps"])
def test_edit_blank_text_fails(isolated: Path, field: str) -> None:
    pid = full_practice()
    before = practice_rows(isolated)[0][field]
    result = run("practice", "edit", pid, f"--{field}", "  ")
    assert result.exit_code == 1
    assert f"--clear-{field}" in result.output
    assert practice_rows(isolated)[0][field] == before


def test_edit_unknown_kind_fails(isolated: Path) -> None:
    pid = full_practice()
    assert run("practice", "edit", pid, "--kind", "yoga").exit_code == 1
    assert practice_rows(isolated)[0]["kind"] == "breathing"


@pytest.mark.parametrize("field", ["minutes", "trigger", "steps"])
def test_edit_clear_flag_empties_field(isolated: Path, field: str) -> None:
    pid = full_practice()
    assert run("practice", "edit", pid, f"--clear-{field}").exit_code == 0
    assert practice_rows(isolated)[0][field] is None


def test_edit_value_and_clear_together_fails(isolated: Path) -> None:
    pid = full_practice()
    result = run("practice", "edit", pid, "--trigger", "новое", "--clear-trigger")
    assert result.exit_code == 1
    assert practice_rows(isolated)[0]["trigger"] == "стресс; перед сном"


def test_edit_unknown_practice_fails(isolated: Path) -> None:
    add("дыхание")
    assert run("practice", "edit", "прогулка", "--minutes", "5").exit_code == 1
    assert run("practice", "edit", "99", "--minutes", "5").exit_code == 1


def test_edit_deleted_practice_fails(isolated: Path) -> None:
    add("дыхание")
    conn = sqlite3.connect(isolated)
    conn.execute("UPDATE practice SET deleted_at = '2026-10-11 10:00:00'")
    conn.commit()
    conn.close()
    assert run("practice", "edit", "дыхание", "--minutes", "5").exit_code == 1


# --- allow ---


def test_settings_allow_add_list_show_but_not_delete() -> None:
    allow = json.loads(SETTINGS.read_text())["permissions"]["allow"]
    assert "Bash(uv run coach practice add:*)" in allow
    assert "Bash(uv run coach practice list:*)" in allow
    assert "Bash(uv run coach practice show:*)" in allow
    assert not [rule for rule in allow if "practice delete" in rule]
    assert "Bash(uv run coach practice:*)" not in allow
