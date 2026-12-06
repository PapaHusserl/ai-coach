"""coach off add | list | drop: отпуск (шаг Н66; даты выдуманные)."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fake_clock import freeze
from typer.testing import CliRunner

from ai_coach.cli import main

runner = CliRunner()
TODAY = "2026-12-10"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "coach.db"
    monkeypatch.setenv("AI_COACH_DB", str(db))
    monkeypatch.setenv("AI_COACH_GARMIN_DIR", str(tmp_path / "garmin"))
    freeze(monkeypatch, f"{TODAY} 12:00:00")
    return db


def run(*args: str) -> Any:
    return runner.invoke(main.app, ["off", *args])


def rows(db: Path) -> list[tuple[int, str, str]]:
    if not db.exists():
        return []
    conn = sqlite3.connect(db)
    try:
        return conn.execute("SELECT id, start_date, end_date FROM day_off ORDER BY id").fetchall()
    finally:
        conn.close()


# add


def test_add_one_day_by_default(isolated: Path) -> None:
    result = run("add", "2026-12-15")
    assert result.exit_code == 0
    assert result.output.strip() == "Отпуск 1 записан: 2026-12-15."
    assert rows(isolated) == [(1, "2026-12-15", "2026-12-15")]


def test_add_period(isolated: Path) -> None:
    result = run("add", "2026-12-15", "2026-12-20")
    assert result.exit_code == 0
    assert result.output.strip() == "Отпуск 1 записан: 2026-12-15 - 2026-12-20."
    assert rows(isolated) == [(1, "2026-12-15", "2026-12-20")]


def test_add_start_in_past_is_allowed(isolated: Path) -> None:
    assert run("add", "2026-12-05", "2026-12-12").exit_code == 0
    assert rows(isolated) == [(1, "2026-12-05", "2026-12-12")]


def test_add_end_today_is_allowed(isolated: Path) -> None:
    assert run("add", TODAY).exit_code == 0
    assert rows(isolated) == [(1, TODAY, TODAY)]


def test_add_end_before_start_is_error(isolated: Path) -> None:
    result = run("add", "2026-12-20", "2026-12-15")
    assert result.exit_code == 1
    assert "Последний день раньше первого." in result.output
    assert rows(isolated) == []


def test_add_end_in_past_is_error(isolated: Path) -> None:
    result = run("add", "2026-12-01", "2026-12-09")
    assert result.exit_code == 1
    assert "Период уже прошёл." in result.output
    assert rows(isolated) == []


def test_add_bad_date_is_error(isolated: Path) -> None:
    result = run("add", "завтра")
    assert result.exit_code != 0
    assert rows(isolated) == []


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-12-16", "2026-12-17"),  # внутри
        ("2026-12-12", "2026-12-15"),  # по левому краю
        ("2026-12-20", "2026-12-25"),  # по правому краю
        ("2026-12-01", "2026-12-31"),  # охватывает
    ],
)
def test_add_overlap_is_error_with_id(isolated: Path, start: str, end: str) -> None:
    assert run("add", "2026-12-15", "2026-12-20").exit_code == 0
    result = run("add", start, end)
    assert result.exit_code == 1
    assert "Пересекается с отпуском 1" in result.output
    assert len(rows(isolated)) == 1


def test_add_overlap_names_all_ids(isolated: Path) -> None:
    run("add", "2026-12-12", "2026-12-13")
    run("add", "2026-12-15", "2026-12-16")
    result = run("add", "2026-12-12", "2026-12-16")
    assert result.exit_code == 1
    assert "Пересекается с отпуском 1, 2" in result.output


def test_add_adjacent_period_is_allowed(isolated: Path) -> None:
    run("add", "2026-12-15", "2026-12-20")
    assert run("add", "2026-12-21", "2026-12-23").exit_code == 0
    assert len(rows(isolated)) == 2


# list


def test_list_empty() -> None:
    result = run("list")
    assert result.exit_code == 0
    assert result.output.strip() == "Отпусков нет."


def test_list_shows_period_and_single_day() -> None:
    run("add", "2026-12-15", "2026-12-20")
    run("add", "2026-12-28")
    result = run("list")
    assert result.exit_code == 0
    assert result.output.splitlines() == ["1  2026-12-15 - 2026-12-20", "2  2026-12-28"]


def test_list_keeps_period_ending_today() -> None:
    run("add", "2026-12-05", TODAY)
    run("add", "2026-12-15")
    assert run("list").output.splitlines() == [f"1  2026-12-05 - {TODAY}", "2  2026-12-15"]


def test_list_past_period_hidden_and_all_shows_it(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run("add", "2026-12-05", "2026-12-12")
    freeze(monkeypatch, "2026-12-13 12:00:00")
    assert run("list").output.strip() == "Отпусков нет."
    result = run("list", "--all")
    assert result.exit_code == 0
    assert result.output.strip() == "1  2026-12-05 - 2026-12-12"


# drop


def test_drop_removes_period(isolated: Path) -> None:
    run("add", "2026-12-15")
    run("add", "2026-12-20")
    result = run("drop", "1")
    assert result.exit_code == 0
    assert result.output.strip() == "Отпуск 1 снят."
    assert rows(isolated) == [(2, "2026-12-20", "2026-12-20")]


def test_drop_unknown_id_is_error(isolated: Path) -> None:
    run("add", "2026-12-15")
    result = run("drop", "7")
    assert result.exit_code == 1
    assert "Отпуска 7 нет." in result.output
    assert len(rows(isolated)) == 1


def test_drop_then_add_same_period(isolated: Path) -> None:
    run("add", "2026-12-15", "2026-12-20")
    run("drop", "1")
    assert run("add", "2026-12-15", "2026-12-20").exit_code == 0
