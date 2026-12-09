"""Шаг П21г: миграция 0051 — таблица wake_log (подъём, строка на день). Числа выдуманные."""

import sqlite3

import pytest

from ai_coach.store.db import schema_version


def columns(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {r["name"]: r for r in conn.execute("PRAGMA table_info(wake_log)")}


def test_schema_version_is_at_least_51(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) >= 51


def test_wake_log_has_three_columns(conn: sqlite3.Connection) -> None:
    assert set(columns(conn)) == {"date", "woke_at", "updated_at"}


def test_date_is_primary_key(conn: sqlite3.Connection) -> None:
    cols = columns(conn)
    assert cols["date"]["pk"] == 1
    assert cols["woke_at"]["pk"] == 0
    assert cols["updated_at"]["pk"] == 0


@pytest.mark.parametrize("name", ["woke_at", "updated_at"])
def test_columns_are_not_null(conn: sqlite3.Connection, name: str) -> None:
    assert columns(conn)[name]["notnull"] == 1


def test_second_row_for_same_day_is_rejected(conn: sqlite3.Connection) -> None:
    sql = "INSERT INTO wake_log (date, woke_at, updated_at) VALUES (?, ?, ?)"
    conn.execute(sql, ("2026-11-07", "2026-11-07 07:10:00", "2026-11-07 07:10:00"))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, ("2026-11-07", "2026-11-07 07:20:00", "2026-11-07 07:20:00"))


def test_null_woke_at_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO wake_log (date, woke_at, updated_at) VALUES (?, NULL, ?)",
            ("2026-11-07", "2026-11-07 07:10:00"),
        )
