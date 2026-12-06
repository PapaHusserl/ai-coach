"""Шаг Н66: store/day_off.py — периоды отпуска (даты выдуманные)."""

import sqlite3

import pytest

from ai_coach.store.day_off import (
    add_day_off,
    drop_day_off,
    is_day_off,
    list_days_off,
    overlapping,
)

CREATED = "2026-12-01 10:00:00"


def put(conn: sqlite3.Connection, start: str, end: str) -> int:
    return add_day_off(conn, start, end, CREATED)


def test_add_returns_id_and_stores_row(conn: sqlite3.Connection) -> None:
    day_off_id = put(conn, "2026-12-10", "2026-12-14")
    [row] = list_days_off(conn)
    assert (row["id"], row["start_date"], row["end_date"], row["created_at"]) == (
        day_off_id,
        "2026-12-10",
        "2026-12-14",
        CREATED,
    )


def test_add_rejects_start_after_end(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        put(conn, "2026-12-14", "2026-12-10")


def test_list_is_sorted_by_start(conn: sqlite3.Connection) -> None:
    put(conn, "2026-12-20", "2026-12-22")
    put(conn, "2026-12-10", "2026-12-12")
    assert [r["start_date"] for r in list_days_off(conn)] == ["2026-12-10", "2026-12-20"]


def test_list_since_keeps_periods_ending_on_or_after(conn: sqlite3.Connection) -> None:
    put(conn, "2026-12-01", "2026-12-04")
    put(conn, "2026-12-05", "2026-12-08")
    put(conn, "2026-12-09", "2026-12-12")
    assert [r["end_date"] for r in list_days_off(conn, "2026-12-08")] == [
        "2026-12-08",
        "2026-12-12",
    ]


def test_list_empty(conn: sqlite3.Connection) -> None:
    assert list_days_off(conn) == []


def test_overlapping_inside(conn: sqlite3.Connection) -> None:
    day_off_id = put(conn, "2026-12-10", "2026-12-20")
    assert [r["id"] for r in overlapping(conn, "2026-12-12", "2026-12-14")] == [day_off_id]


def test_overlapping_touches_start_edge(conn: sqlite3.Connection) -> None:
    day_off_id = put(conn, "2026-12-10", "2026-12-20")
    assert [r["id"] for r in overlapping(conn, "2026-12-05", "2026-12-10")] == [day_off_id]


def test_overlapping_touches_end_edge(conn: sqlite3.Connection) -> None:
    day_off_id = put(conn, "2026-12-10", "2026-12-20")
    assert [r["id"] for r in overlapping(conn, "2026-12-20", "2026-12-25")] == [day_off_id]


def test_overlapping_covers_period(conn: sqlite3.Connection) -> None:
    day_off_id = put(conn, "2026-12-10", "2026-12-12")
    assert [r["id"] for r in overlapping(conn, "2026-12-01", "2026-12-31")] == [day_off_id]


def test_overlapping_misses_adjacent_days(conn: sqlite3.Connection) -> None:
    put(conn, "2026-12-10", "2026-12-12")
    assert overlapping(conn, "2026-12-05", "2026-12-09") == []
    assert overlapping(conn, "2026-12-13", "2026-12-20") == []


def test_is_day_off_includes_both_ends_only(conn: sqlite3.Connection) -> None:
    put(conn, "2026-12-10", "2026-12-12")
    found = [
        d for d in ("2026-12-09", "2026-12-10", "2026-12-12", "2026-12-13") if is_day_off(conn, d)
    ]
    assert found == ["2026-12-10", "2026-12-12"]


def test_drop_removes_row_and_returns_true(conn: sqlite3.Connection) -> None:
    keep = put(conn, "2026-12-01", "2026-12-02")
    gone = put(conn, "2026-12-10", "2026-12-12")
    assert drop_day_off(conn, gone) is True
    assert [r["id"] for r in list_days_off(conn)] == [keep]


def test_drop_unknown_id_returns_false(conn: sqlite3.Connection) -> None:
    put(conn, "2026-12-01", "2026-12-02")
    assert drop_day_off(conn, 999) is False
    assert len(list_days_off(conn)) == 1
