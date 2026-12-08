"""Шаг Н55: store/day_start.py — старт дня, одна строка на день (даты и время выдуманные)."""

import sqlite3

from ai_coach.store.day_start import get_day_start, set_day_start

DAY = "2026-12-14"
AT = "2026-12-14T11:20:00"


def test_get_returns_none_when_day_has_no_start(conn: sqlite3.Connection) -> None:
    assert get_day_start(conn, DAY) is None


def test_first_set_returns_true_and_stores_time(conn: sqlite3.Connection) -> None:
    assert set_day_start(conn, DAY, AT) is True
    assert get_day_start(conn, DAY) == AT


def test_second_set_returns_false(conn: sqlite3.Connection) -> None:
    set_day_start(conn, DAY, AT)
    assert set_day_start(conn, DAY, "2026-12-14T12:00:00") is False


def test_second_set_keeps_first_time(conn: sqlite3.Connection) -> None:
    set_day_start(conn, DAY, AT)
    set_day_start(conn, DAY, "2026-12-14T12:00:00")
    assert get_day_start(conn, DAY) == AT


def test_days_are_independent(conn: sqlite3.Connection) -> None:
    set_day_start(conn, DAY, AT)
    assert set_day_start(conn, "2026-12-15", "2026-12-15T09:00:00") is True
    assert get_day_start(conn, DAY) == AT
    assert get_day_start(conn, "2026-12-15") == "2026-12-15T09:00:00"
