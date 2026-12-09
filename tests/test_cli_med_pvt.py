"""Шаг П21д: метка курса «замерять реакцию через N мин» — coach med add --pvt / --pvt-after N,
coach med pvt <id> [N] / --off; видна в list и show. Названия курсов и числа выдуманные."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fake_clock import freeze
from typer.testing import CliRunner

from ai_coach.cli import main

runner = CliRunner()
NOW = "2026-10-10 12:00:00"
DOSE = ("--kind", "vitamin", "--dose", "25", "--unit", "mcg", "--schedule", "daily")
RANGE_ERROR = "--pvt-after - целое от 1 до 720."
BOTH_ERROR = "--pvt и --pvt-after вместе нельзя."
OFF_ERROR = "Число и --off вместе нельзя."
LINE = "1  магний  vitamin, 25 mcg, daily; 2026-10-01 - бессрочно"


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


def test_add_with_pvt_saves_60(isolated: Path) -> None:
    assert add("магний", "--pvt").exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] == 60


def test_add_with_pvt_after_saves_number(isolated: Path) -> None:
    assert add("магний", "--pvt-after", "45").exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] == 45


@pytest.mark.parametrize("value", ["1", "720"])
def test_add_pvt_after_borders_pass(isolated: Path, value: str) -> None:
    assert add("магний", "--pvt-after", value).exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] == int(value)


def test_add_without_pvt_leaves_null(isolated: Path) -> None:
    assert add("магний").exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] is None


@pytest.mark.parametrize("value", ["0", "721", "abc", "1.5"])
def test_add_bad_pvt_after_fails_and_adds_nothing(isolated: Path, value: str) -> None:
    result = add("магний", "--pvt-after", value)
    assert result.exit_code == 1
    assert RANGE_ERROR in result.output
    assert med_rows(isolated) == []


def test_add_pvt_with_pvt_after_fails(isolated: Path) -> None:
    result = add("магний", "--pvt", "--pvt-after", "45")
    assert result.exit_code == 1
    assert result.output.strip() == BOTH_ERROR
    assert med_rows(isolated) == []


# --- coach med pvt ---


def test_pvt_without_number_sets_60(isolated: Path) -> None:
    add("магний")
    assert run("med", "pvt", "1").exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] == 60


def test_pvt_with_number_sets_it(isolated: Path) -> None:
    add("магний")
    assert run("med", "pvt", "1", "45").exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] == 45


def test_pvt_changes_old_number(isolated: Path) -> None:
    add("магний", "--pvt-after", "45")
    assert run("med", "pvt", "1", "90").exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] == 90


@pytest.mark.parametrize("value", ["1", "720"])
def test_pvt_borders_pass(isolated: Path, value: str) -> None:
    add("магний")
    assert run("med", "pvt", "1", value).exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] == int(value)


def test_pvt_prints_label_message(isolated: Path) -> None:
    add("магний")
    result = run("med", "pvt", "1", "45")
    assert "Курс 1: реакция через 45 мин после приёма." in result.output


def test_pvt_without_number_prints_60(isolated: Path) -> None:
    add("магний")
    assert "Курс 1: реакция через 60 мин после приёма." in run("med", "pvt", "1").output


def test_pvt_keeps_other_fields(isolated: Path) -> None:
    add("магний", "--slot", "morning", "--time-note", "с водой", "--note", "заметка")
    before = dict(med_rows(isolated)[0])
    assert run("med", "pvt", "1", "45").exit_code == 0
    after = dict(med_rows(isolated)[0])
    changed = {k for k in before if before[k] != after[k]}
    assert "pvt_after_min" in changed
    assert changed <= {"pvt_after_min", "updated_at"}


def test_edit_other_field_keeps_pvt(isolated: Path) -> None:
    add("магний", "--pvt-after", "45")
    assert run("med", "edit", "1", "--note", "новая заметка").exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] == 45


def test_pvt_off_clears_it(isolated: Path) -> None:
    add("магний", "--pvt-after", "45")
    assert run("med", "pvt", "1", "--off").exit_code == 0
    assert med_rows(isolated)[0]["pvt_after_min"] is None


def test_pvt_off_prints_message(isolated: Path) -> None:
    add("магний", "--pvt-after", "45")
    assert "Курс 1: замер реакции снят." in run("med", "pvt", "1", "--off").output


def test_pvt_off_keeps_other_fields(isolated: Path) -> None:
    add("магний", "--pvt-after", "45", "--slot", "morning", "--time-note", "с водой")
    before = dict(med_rows(isolated)[0])
    assert run("med", "pvt", "1", "--off").exit_code == 0
    after = dict(med_rows(isolated)[0])
    changed = {k for k in before if before[k] != after[k]}
    assert "pvt_after_min" in changed
    assert changed <= {"pvt_after_min", "updated_at"}


@pytest.mark.parametrize("value", ["0", "721", "abc", "1.5"])
def test_pvt_bad_number_fails_and_keeps_old(isolated: Path, value: str) -> None:
    add("магний", "--pvt-after", "45")
    result = run("med", "pvt", "1", value)
    assert result.exit_code == 1
    assert result.output.strip() == "Минуты - целое от 1 до 720."
    assert med_rows(isolated)[0]["pvt_after_min"] == 45


def test_pvt_number_with_off_fails_and_keeps_old(isolated: Path) -> None:
    add("магний", "--pvt-after", "45")
    result = run("med", "pvt", "1", "90", "--off")
    assert result.exit_code == 1
    assert OFF_ERROR in result.output
    assert med_rows(isolated)[0]["pvt_after_min"] == 45


def test_pvt_unknown_course_fails(isolated: Path) -> None:
    add("магний")
    result = run("med", "pvt", "99", "45")
    assert result.exit_code == 1
    assert "99" in result.output


def test_pvt_off_unknown_course_fails(isolated: Path) -> None:
    result = run("med", "pvt", "99", "--off")
    assert result.exit_code == 1
    assert "99" in result.output


@pytest.mark.parametrize("args", [(), ("45",), ("--off",), ("abc",)])
def test_pvt_unknown_course_says_only_course_missing(isolated: Path, args: tuple[str, ...]) -> None:
    result = run("med", "pvt", "99", *args)
    assert result.exit_code == 1
    assert result.output.strip() == "Курса '99' нет."


@pytest.mark.parametrize("value", ["４５", "٤٥"])
def test_add_pvt_after_non_ascii_digits_fail(isolated: Path, value: str) -> None:
    result = add("магний", "--pvt-after", value)
    assert result.exit_code == 1
    assert RANGE_ERROR in result.output
    assert med_rows(isolated) == []


@pytest.mark.parametrize("value", ["４５", "٤٥"])
def test_pvt_non_ascii_digits_fail_and_keep_old(isolated: Path, value: str) -> None:
    add("магний", "--pvt-after", "45")
    result = run("med", "pvt", "1", value)
    assert result.exit_code == 1
    assert result.output.strip() == "Минуты - целое от 1 до 720."
    assert med_rows(isolated)[0]["pvt_after_min"] == 45


# --- list и show ---


def test_list_line_with_pvt_label(isolated: Path) -> None:
    add("магний", "--pvt-after", "45")
    assert f"{LINE}; реакция через 45 мин" in run("med", "list").output


def test_list_line_with_pvt_default_60(isolated: Path) -> None:
    add("магний", "--pvt")
    assert f"{LINE}; реакция через 60 мин" in run("med", "list").output


def test_list_line_without_label_is_unchanged(isolated: Path) -> None:
    add("магний")
    lines = run("med", "list").output.splitlines()
    assert lines == [LINE]


def test_show_line_with_pvt_label(isolated: Path) -> None:
    add("магний", "--pvt-after", "45")
    assert f"{LINE}; реакция через 45 мин" in run("med", "show", "магний").output


def test_show_line_without_label_has_no_reaction(isolated: Path) -> None:
    add("магний")
    assert "реакция" not in run("med", "show", "магний").output


def test_list_after_no_pvt_has_no_reaction(isolated: Path) -> None:
    add("магний", "--pvt")
    run("med", "pvt", "1", "--off")
    assert "реакция" not in run("med", "list").output
