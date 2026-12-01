"""evening_done_today в snapshot: до EVENING_CUTOFF (04:00) «день самочувствия» - вчера,
поэтому ночью виден вчерашний чек-ин; остальные поля snapshot - по переданной дате."""

import sqlite3
from datetime import date, timedelta

import pytest
from fake_clock import freeze
from mcp_fakes import call, rows
from workload_fakes import stored_event

from ai_coach.store.workload import replace_calendar_window

TODAY = "2026-10-11"
YESTERDAY = "2026-10-10"


def heavy_days_until(conn: sqlite3.Connection, last: str, count: int) -> None:
    """Работа 08:00-22:00 в count днях подряд, последний - last."""
    for number in range(count):
        day = (date.fromisoformat(last) - timedelta(days=number)).isoformat()
        event = stored_event(
            uid=f"w-{day}", start_at=f"{day}T08:00:00", end_at=f"{day}T22:00:00", calendar="Work"
        )
        replace_calendar_window(conn, day, day, [event])


def feel(
    conn: sqlite3.Connection, day: str, at: str, logged_on: str | None = None, **fields: object
) -> None:
    values = {"date": day, "logged_at": f"{logged_on or day} {at}", "score": 3, **fields}
    names = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    conn.execute(f"INSERT INTO wellbeing_log ({names}) VALUES ({marks})", tuple(values.values()))


def done(conn: sqlite3.Connection, day: str = TODAY) -> bool:
    return call(conn, "get_morning_snapshot", date=day)["evening_done_today"]


def test_at_0100_sees_yesterdays_checkin(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, YESTERDAY, "22:00:00", mood=4)
    freeze(monkeypatch, "2026-10-11 01:00:00")
    assert done(conn) is True


def test_at_0100_checkin_written_after_midnight_counts(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, YESTERDAY, "01:51:00", logged_on=TODAY, stress=2)
    freeze(monkeypatch, "2026-10-11 02:00:00")
    assert done(conn) is True


def test_at_0359_still_yesterday(conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    feel(conn, YESTERDAY, "22:00:00", mood=4)
    freeze(monkeypatch, "2026-10-11 03:59:00")
    assert done(conn) is True


def test_at_0400_yesterdays_checkin_is_not_counted(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, YESTERDAY, "22:00:00", mood=4)
    freeze(monkeypatch, "2026-10-11 04:00:00")
    assert done(conn) is False


def test_at_0100_todays_dated_checkin_is_not_counted(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, TODAY, "00:30:00", mood=4)
    freeze(monkeypatch, "2026-10-11 01:00:00")
    assert done(conn) is False


def test_at_0100_without_checkin_is_false(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze(monkeypatch, "2026-10-11 01:00:00")
    assert done(conn) is False


def test_at_0100_morning_entry_without_mood_stress_is_not_evening(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, YESTERDAY, "08:00:00", score=4)
    freeze(monkeypatch, "2026-10-11 01:00:00")
    assert done(conn) is False


def test_at_0100_on_first_of_month_sees_last_day_of_previous(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, "2026-10-31", "22:00:00", mood=3)
    freeze(monkeypatch, "2026-11-01 01:00:00")
    assert done(conn, "2026-11-01") is True


def test_daytime_uses_the_given_date(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, YESTERDAY, "22:00:00", mood=4)
    freeze(monkeypatch, "2026-10-11 12:00:00")
    assert done(conn) is False


def test_at_0100_explicit_yesterday_date_sees_its_checkin(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, YESTERDAY, "22:00:00", mood=4)
    freeze(monkeypatch, "2026-10-11 01:00:00")
    assert done(conn, YESTERDAY) is True


def test_at_0100_deviations_of_yesterday_give_stress_row_without_day(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, YESTERDAY, "00:40:00", logged_on=TODAY, stress=4)  # число выдуманное
    freeze(monkeypatch, "2026-10-11 01:00:00")
    found = [r for r in rows(conn, "get_deviations", date=YESTERDAY) if r["kind"] == "stress"]
    assert len(found) == 1
    assert "day" not in found[0]


def test_at_0100_deviations_of_today_carry_the_same_stress_with_yesterdays_day(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    feel(conn, YESTERDAY, "00:40:00", logged_on=TODAY, stress=4)
    freeze(monkeypatch, "2026-10-11 01:00:00")
    found = [r for r in rows(conn, "get_deviations", date=TODAY) if r["kind"] == "stress"]
    assert len(found) == 1
    assert found[0]["day"] == YESTERDAY


def test_at_0100_overload_of_yesterday_keeps_streak_and_total_of_that_day(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    heavy_days_until(conn, YESTERDAY, 13)
    freeze(monkeypatch, "2026-10-11 01:00:00")
    answer = call(conn, "get_overload", date=YESTERDAY)
    assert answer["date"] == YESTERDAY
    assert answer["days"][-1]["date"] == YESTERDAY
    assert answer["total"] == answer["days"][-1]["total"] > 0
    assert "total_streak" in [s["kind"] for s in answer["signals"]]
    today_kinds = [s["kind"] for s in call(conn, "get_overload", date=TODAY)["signals"]]
    assert "total_streak" not in today_kinds
