"""coach wake [--at HH:MM]: подъём календарного дня (шаг П21г; числа выдуманные)."""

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
    return runner.invoke(main.app, ["wake", *args])


def rows(db: Path) -> list[tuple[str, str]]:
    if not db.exists():
        return []
    conn = sqlite3.connect(db)
    try:
        return conn.execute("SELECT date, woke_at FROM wake_log ORDER BY date").fetchall()
    finally:
        conn.close()


def test_first_wake_without_at_writes_now(isolated: Path) -> None:
    result = run()
    assert result.exit_code == 0
    assert result.output.strip() == "Подъём записан: 12:00."
    assert rows(isolated) == [(TODAY, f"{TODAY} 12:00:00")]


def test_repeat_without_at_is_refused_and_row_kept(isolated: Path) -> None:
    assert run("--at", "07:10").exit_code == 0
    result = run()
    assert result.exit_code == 1
    assert "Подъём уже записан: 07:10. Поправить - coach wake --at HH:MM." in result.output
    assert rows(isolated) == [(TODAY, f"{TODAY} 07:10:00")]


def test_at_in_past_writes_with_zero_seconds(isolated: Path) -> None:
    result = run("--at", "07:10")
    assert result.exit_code == 0
    assert result.output.strip() == "Подъём записан: 07:10."
    assert rows(isolated) == [(TODAY, f"{TODAY} 07:10:00")]


def test_at_replaces_existing(isolated: Path) -> None:
    run("--at", "07:10")
    result = run("--at", "06:45")
    assert result.exit_code == 0
    assert result.output.strip() == "Подъём исправлен: было 07:10, стало 06:45."
    assert rows(isolated) == [(TODAY, f"{TODAY} 06:45:00")]


def test_at_same_time_keeps_row_and_says_already(isolated: Path) -> None:
    run("--at", "07:10")
    result = run("--at", "07:10")
    assert result.exit_code == 0
    assert result.output.strip() == "Подъём уже записан: 07:10."
    assert rows(isolated) == [(TODAY, f"{TODAY} 07:10:00")]


def test_bad_time_shows_received_value(isolated: Path) -> None:
    assert "Получено: '7:30'." in run("--at", "7:30").output


def test_at_in_future_is_refused(isolated: Path) -> None:
    result = run("--at", "12:01")
    assert result.exit_code == 1
    assert result.output.strip() == "Время подъёма в будущем."
    assert rows(isolated) == []


def test_future_at_does_not_change_existing(isolated: Path) -> None:
    run("--at", "07:10")
    assert run("--at", "18:00").exit_code == 1
    assert rows(isolated) == [(TODAY, f"{TODAY} 07:10:00")]


def test_at_exactly_now_is_allowed(isolated: Path) -> None:
    result = run("--at", "12:00")
    assert result.exit_code == 0
    assert rows(isolated) == [(TODAY, f"{TODAY} 12:00:00")]


@pytest.mark.parametrize("bad", ["7:30", "24:00", "12:60", "abc", "12:30:00"])
def test_bad_time_format_is_refused(isolated: Path, bad: str) -> None:
    result = run("--at", bad)
    assert result.exit_code == 1
    assert result.output.strip() == f"Время - HH:MM. Получено: {bad!r}."
    assert rows(isolated) == []


def test_day_is_calendar_at_night(isolated: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch, f"{TODAY} 02:00:00")
    assert run().exit_code == 0
    assert rows(isolated) == [(TODAY, f"{TODAY} 02:00:00")]
