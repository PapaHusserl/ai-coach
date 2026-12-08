"""Шаг П19, сценарий С1: слот курса — coach med add/edit --slot, --clear-slot, миграция 0047.

Названия курсов и числа выдуманные."""

import sqlite3
from importlib import resources
from pathlib import Path
from typing import Any

import pytest
from fake_clock import freeze
from typer.testing import CliRunner

from ai_coach.cli import main
from ai_coach.store.db import open_db

runner = CliRunner()
NOW = "2026-10-10 12:00:00"
SLOTS = ["breakfast", "snack", "dinner", "morning", "evening"]
DOSE = ("--kind", "vitamin", "--dose", "25", "--unit", "mcg", "--schedule", "daily")


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    freeze(monkeypatch, NOW)
    db = tmp_path / "coach.db"
    monkeypatch.setenv("AI_COACH_DB", str(db))
    monkeypatch.setenv("AI_COACH_GARMIN_DIR", str(tmp_path / "garmin"))
    monkeypatch.chdir(tmp_path)
    return db


def run(*args: str) -> Any:
    return runner.invoke(main.app, list(args))


def med_rows(db: Path) -> list[sqlite3.Row]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM med_course ORDER BY id").fetchall()
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def add(name: str, *extra: str) -> Any:
    return run("med", "add", name, *DOSE, "--start", "2026-10-01", *extra)


# --- add ---


@pytest.mark.parametrize("slot", SLOTS)
def test_add_with_slot_saves_it(isolated: Path, slot: str) -> None:
    assert add("магний", "--slot", slot).exit_code == 0
    assert med_rows(isolated)[0]["slot"] == slot


def test_add_without_slot_leaves_null(isolated: Path) -> None:
    assert add("магний").exit_code == 0
    assert med_rows(isolated)[0]["slot"] is None


def test_list_shows_slot(isolated: Path) -> None:
    add("магний", "--slot", "evening")
    assert "evening" in run("med", "list").output


def test_list_line_without_slot_time_note_and_end(isolated: Path) -> None:
    add("магний")
    assert "1  магний  vitamin, 25 mcg, daily; 2026-10-01 - бессрочно" in run("med", "list").output


def test_list_line_with_time_note_only(isolated: Path) -> None:
    add("магний", "--time-note", "с едой")
    assert "daily, с едой; 2026-10-01 - бессрочно" in run("med", "list").output


def test_list_line_with_slot_only(isolated: Path) -> None:
    add("магний", "--slot", "evening")
    assert "daily, evening; 2026-10-01 - бессрочно" in run("med", "list").output


def test_list_line_with_slot_time_note_and_end(isolated: Path) -> None:
    add("магний", "--slot", "evening", "--time-note", "с едой", "--end", "2026-10-31")
    assert "daily, evening, с едой; 2026-10-01 - 2026-10-31" in run("med", "list").output


def test_show_shows_slot(isolated: Path) -> None:
    add("магний", "--slot", "evening")
    assert "evening" in run("med", "show", "магний").output


def test_add_unknown_slot_fails_and_lists_choices(isolated: Path) -> None:
    result = add("магний", "--slot", "lunch")
    assert result.exit_code == 1
    for slot in SLOTS:
        assert slot in result.output
    assert med_rows(isolated) == []


# --- edit ---


def test_edit_sets_slot(isolated: Path) -> None:
    add("магний")
    assert run("med", "edit", "1", "--slot", "snack").exit_code == 0
    assert med_rows(isolated)[0]["slot"] == "snack"


def test_edit_changes_slot_and_keeps_other_fields(isolated: Path) -> None:
    add("магний", "--slot", "morning", "--time-note", "с водой")
    assert run("med", "edit", "1", "--slot", "dinner").exit_code == 0
    row = med_rows(isolated)[0]
    assert (row["slot"], row["time_note"], row["name"]) == ("dinner", "с водой", "магний")


def test_edit_unknown_slot_fails_and_keeps_old(isolated: Path) -> None:
    add("магний", "--slot", "morning")
    result = run("med", "edit", "1", "--slot", "lunch")
    assert result.exit_code == 1
    for slot in SLOTS:
        assert slot in result.output
    assert med_rows(isolated)[0]["slot"] == "morning"


def test_edit_clear_slot_removes_it(isolated: Path) -> None:
    add("магний", "--slot", "evening")
    assert run("med", "edit", "1", "--clear-slot").exit_code == 0
    assert med_rows(isolated)[0]["slot"] is None


def test_edit_clear_slot_alone_counts_as_a_change(isolated: Path) -> None:
    add("магний")
    result = run("med", "edit", "1", "--clear-slot")
    assert "Нечего менять" not in result.output


def test_edit_slot_with_clear_slot_fails_and_keeps_old(isolated: Path) -> None:
    add("магний", "--slot", "evening")
    result = run("med", "edit", "1", "--slot", "morning", "--clear-slot")
    assert result.exit_code == 1
    assert med_rows(isolated)[0]["slot"] == "evening"


def test_edit_other_field_keeps_slot(isolated: Path) -> None:
    add("магний", "--slot", "evening")
    assert run("med", "edit", "1", "--note", "новая заметка").exit_code == 0
    assert med_rows(isolated)[0]["slot"] == "evening"


# --- миграция 0047 ---


def old_base(path: Path) -> None:
    """База на версии 46 с курсом без слота (миграции до 0046 включительно)."""
    folder = resources.files("ai_coach.store").joinpath("migrations")
    old = sqlite3.connect(path)
    for number in range(1, 47):
        name = next(
            f for f in sorted(p.name for p in folder.iterdir()) if f.startswith(f"{number:04d}")
        )
        sql = folder.joinpath(name).read_text(encoding="utf-8")
        old.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    old.execute(
        "INSERT INTO med_course (id, name, kind, dose, unit, schedule, start_date,"
        " created_at, updated_at) VALUES (7, 'старый курс', 'vitamin', 25, 'mcg', 'daily',"
        " '2026-10-01', '2026-10-01 08:00:00', '2026-10-01 08:00:00')"
    )
    old.commit()
    old.close()


def test_migration_gives_old_courses_null_slot(tmp_path: Path) -> None:
    old_base(tmp_path / "v46.db")
    conn = open_db(tmp_path / "v46.db")
    try:
        row = conn.execute("SELECT * FROM med_course WHERE id = 7").fetchone()
    finally:
        conn.close()
    assert row["name"] == "старый курс"
    assert row["slot"] is None


def test_migration_adds_slot_column(conn: sqlite3.Connection) -> None:
    columns = {r[1] for r in conn.execute("PRAGMA table_info(med_course)").fetchall()}
    assert "slot" in columns


def test_db_refuses_unknown_slot(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO med_course (name, kind, dose, unit, schedule, start_date, slot,"
            " created_at, updated_at) VALUES ('x', 'vitamin', 1, 'mg', 'daily', '2026-10-01',"
            " 'lunch', '2026-10-01 08:00:00', '2026-10-01 08:00:00')"
        )
