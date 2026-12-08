"""Шаг П19, сценарий С4: coach med take / untake / log — журнал приёма курсов.

Названия курсов и числа выдуманные."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fake_clock import freeze
from typer.testing import CliRunner

from ai_coach.cli import main
from ai_coach.store.db import open_db
from ai_coach.store.plans import add_planned_workout

runner = CliRunner()
NOW = "2026-10-10 12:00:00"
TODAY = "2026-10-10"
YESTERDAY = "2026-10-09"
TOMORROW = "2026-10-11"
DOSE = ("--kind", "vitamin", "--dose", "25", "--unit", "mcg")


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


def table_rows(db: Path, table: str) -> list[sqlite3.Row]:
    if not db.exists():
        return []
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def intake_rows(db: Path) -> list[sqlite3.Row]:
    return table_rows(db, "intake_log")


def add_med(name: str = "магний", schedule: str = "daily", *extra: str) -> Any:
    args = ("--schedule", schedule, "--start", "2026-10-01", *extra)
    return run("med", "add", name, *DOSE, *args)


def workout_on(db: Path, day: str) -> None:
    conn = open_db(db)
    try:
        row = {"date": day, "sport": "run", "name": "т", "workout_json": {}, "status": "approved"}
        add_planned_workout(conn, row)
        conn.commit()
    finally:
        conn.close()


# --- take ---


def test_take_by_name_saves_med_intake_for_today(isolated: Path) -> None:
    add_med()
    result = run("med", "take", "магний")
    assert result.exit_code == 0
    row = intake_rows(isolated)[0]
    assert (row["kind"], row["item_id"], row["date"]) == ("med", 1, TODAY)
    assert (row["dose"], row["note"], row["deleted_at"]) == (None, None, None)
    assert row["taken_at"].startswith(TODAY)


def test_take_by_id(isolated: Path) -> None:
    add_med()
    assert run("med", "take", "1").exit_code == 0
    assert intake_rows(isolated)[0]["item_id"] == 1


def test_take_prints_log_id(isolated: Path) -> None:
    add_med()
    result = run("med", "take", "магний")
    assert str(intake_rows(isolated)[0]["id"]) in result.output


def test_take_with_dose_and_note(isolated: Path) -> None:
    add_med()
    assert run("med", "take", "магний", "--dose", "10", "--note", "с обедом").exit_code == 0
    row = intake_rows(isolated)[0]
    assert (row["dose"], row["note"]) == (10, "с обедом")


@pytest.mark.parametrize("value", ["0", "-1", "много"])
def test_take_bad_dose_fails_and_saves_nothing(isolated: Path, value: str) -> None:
    add_med()
    result = run("med", "take", "магний", "--dose", value)
    assert result.exit_code == 1
    assert intake_rows(isolated) == []


def test_take_backdated(isolated: Path) -> None:
    add_med()
    assert run("med", "take", "магний", "--date", YESTERDAY).exit_code == 0
    assert intake_rows(isolated)[0]["date"] == YESTERDAY


def test_take_future_date_fails(isolated: Path) -> None:
    add_med()
    result = run("med", "take", "магний", "--date", TOMORROW)
    assert result.exit_code == 1
    assert intake_rows(isolated) == []


def test_take_bad_date_fails(isolated: Path) -> None:
    add_med()
    result = run("med", "take", "магний", "--date", "08.10.2026")
    assert result.exit_code == 1
    assert "YYYY-MM-DD" in result.output
    assert intake_rows(isolated) == []


def test_take_unknown_name_fails(isolated: Path) -> None:
    add_med()
    result = run("med", "take", "борщ")
    assert result.exit_code == 1
    assert intake_rows(isolated) == []


def test_take_deleted_course_fails(isolated: Path) -> None:
    add_med()
    run("med", "delete", "1")
    assert run("med", "take", "магний").exit_code == 1
    assert intake_rows(isolated) == []


def test_take_supplement_name_is_not_a_course(isolated: Path) -> None:
    run("supplement", "add", "креатин", "--dose", "5", "--unit", "g", "--schedule", "daily")
    assert run("med", "take", "креатин").exit_code == 1
    assert intake_rows(isolated) == []


def test_take_ended_course_fails(isolated: Path) -> None:
    add_med("магний", "daily", "--end", "2026-10-05")
    result = run("med", "take", "магний")
    assert result.exit_code == 1
    assert intake_rows(isolated) == []


def test_take_ended_course_still_takes_inside_its_period(isolated: Path) -> None:
    add_med("магний", "daily", "--end", "2026-10-05")
    assert run("med", "take", "магний", "--date", "2026-10-05").exit_code == 0
    assert run("med", "take", "магний", "--date", "2026-10-06").exit_code == 1
    assert len(intake_rows(isolated)) == 1


def test_take_before_course_start_fails(isolated: Path) -> None:
    add_med()
    result = run("med", "take", "магний", "--date", "2026-09-30")
    assert result.exit_code == 1
    assert intake_rows(isolated) == []


@pytest.mark.parametrize("schedule", ["training_day", "before", "after"])
def test_take_training_course_without_workout_fails(isolated: Path, schedule: str) -> None:
    add_med("магний", schedule)
    result = run("med", "take", "магний")
    assert result.exit_code == 1
    assert intake_rows(isolated) == []


@pytest.mark.parametrize("schedule", ["training_day", "before", "after"])
def test_take_training_course_on_workout_day_works(isolated: Path, schedule: str) -> None:
    add_med("магний", schedule)
    workout_on(isolated, TODAY)
    assert run("med", "take", "магний").exit_code == 0
    assert len(intake_rows(isolated)) == 1


def test_take_training_course_on_other_day_fails(isolated: Path) -> None:
    add_med("магний", "after")
    workout_on(isolated, TODAY)
    assert run("med", "take", "магний", "--date", YESTERDAY).exit_code == 1
    assert intake_rows(isolated) == []


def test_take_takes_only_med_kind_and_leaves_supplement_log_empty(isolated: Path) -> None:
    add_med()
    run("med", "take", "магний")
    assert "Приёмов нет." in run("supplement", "log").output


def test_take_without_date_before_four_am_is_yesterday(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_med()
    freeze(monkeypatch, "2026-10-10 03:00:00")
    assert run("med", "take", "магний").exit_code == 0
    assert intake_rows(isolated)[0]["date"] == YESTERDAY


def test_take_without_date_after_four_am_is_today(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_med()
    freeze(monkeypatch, "2026-10-10 04:00:00")
    assert run("med", "take", "магний").exit_code == 0
    assert intake_rows(isolated)[0]["date"] == TODAY


# --- untake ---


def test_untake_marks_row_deleted(isolated: Path) -> None:
    add_med()
    run("med", "take", "магний")
    lid = str(intake_rows(isolated)[0]["id"])
    assert run("med", "untake", lid).exit_code == 0
    assert intake_rows(isolated)[0]["deleted_at"] is not None


def test_untake_twice_fails(isolated: Path) -> None:
    add_med()
    run("med", "take", "магний")
    lid = str(intake_rows(isolated)[0]["id"])
    run("med", "untake", lid)
    assert run("med", "untake", lid).exit_code == 1


def test_untake_unknown_id_fails(isolated: Path) -> None:
    assert run("med", "untake", "99").exit_code == 1


def test_untake_refuses_supplement_intake_and_keeps_it(isolated: Path) -> None:
    run("supplement", "add", "креатин", "--dose", "5", "--unit", "g", "--schedule", "daily")
    run("supplement", "take", "креатин")
    lid = str(intake_rows(isolated)[0]["id"])
    result = run("med", "untake", lid)
    assert result.exit_code == 1
    assert intake_rows(isolated)[0]["deleted_at"] is None


def test_untake_keeps_other_intakes(isolated: Path) -> None:
    add_med()
    run("med", "take", "магний", "--note", "первый")
    run("med", "take", "магний", "--note", "второй")
    run("med", "untake", str(intake_rows(isolated)[0]["id"]))
    assert intake_rows(isolated)[1]["deleted_at"] is None
    out = run("med", "log").output
    assert "первый" not in out
    assert "второй" in out


def test_can_take_again_after_untake(isolated: Path) -> None:
    add_med()
    run("med", "take", "магний")
    run("med", "untake", str(intake_rows(isolated)[0]["id"]))
    assert run("med", "take", "магний").exit_code == 0
    assert len(intake_rows(isolated)) == 2


# --- log ---


def test_log_empty_says_no_intakes(isolated: Path) -> None:
    result = run("med", "log")
    assert result.exit_code == 0
    assert "Приёмов нет." in result.output


def test_log_shows_course_name_id_dose_and_note(isolated: Path) -> None:
    add_med()
    run("med", "take", "магний", "--dose", "10", "--note", "с обедом")
    out = run("med", "log").output
    for part in [str(intake_rows(isolated)[0]["id"]), "магний", "10", "с обедом"]:
        assert part in out


def test_log_without_options_shows_today_only(isolated: Path) -> None:
    add_med()
    run("med", "take", "магний", "--note", "сегодняшний")
    run("med", "take", "магний", "--date", YESTERDAY, "--note", "вчерашний")
    out = run("med", "log").output
    assert "сегодняшний" in out
    assert "вчерашний" not in out


def test_log_without_from_before_four_am_shows_yesterday(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_med()
    run("med", "take", "магний", "--date", YESTERDAY, "--note", "вчерашний")
    run("med", "take", "магний", "--date", TODAY, "--note", "сегодняшний")
    freeze(monkeypatch, "2026-10-10 03:00:00")
    out = run("med", "log").output
    assert "вчерашний" in out
    assert "сегодняшний" not in out


def test_log_without_from_after_four_am_shows_today(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_med()
    run("med", "take", "магний", "--date", YESTERDAY, "--note", "вчерашний")
    run("med", "take", "магний", "--date", TODAY, "--note", "сегодняшний")
    freeze(monkeypatch, "2026-10-10 04:00:00")
    out = run("med", "log").output
    assert "сегодняшний" in out
    assert "вчерашний" not in out


def test_log_by_range_is_inclusive(isolated: Path) -> None:
    add_med()
    for day, note in [("2026-10-05", "n5"), ("2026-10-06", "n6"), ("2026-10-08", "n8")]:
        run("med", "take", "магний", "--date", day, "--note", note)
    run("med", "take", "магний", "--date", "2026-10-09", "--note", "n9")
    out = run("med", "log", "--from", "2026-10-06", "--to", "2026-10-08").output
    assert "n6" in out
    assert "n8" in out
    assert "n5" not in out
    assert "n9" not in out


def test_log_does_not_show_supplement_intake(isolated: Path) -> None:
    run("supplement", "add", "креатин", "--dose", "5", "--unit", "g", "--schedule", "daily")
    run("supplement", "take", "креатин")
    out = run("med", "log").output
    assert "креатин" not in out
    assert "Приёмов нет." in out


def test_log_to_before_from_fails(isolated: Path) -> None:
    assert run("med", "log", "--from", "2026-10-08", "--to", "2026-10-07").exit_code == 1


def test_log_bad_date_fails(isolated: Path) -> None:
    result = run("med", "log", "--from", "08.10.2026", "--to", TODAY)
    assert result.exit_code == 1
    assert "YYYY-MM-DD" in result.output
