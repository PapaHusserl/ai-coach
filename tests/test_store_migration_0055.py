"""Шаг Н57в: миграция 0055 — таблица irritation_log (замер «до и после» 0–10).

Числа выдуманные."""

import sqlite3
from importlib import resources
from pathlib import Path

import pytest

from ai_coach.store.db import open_db, schema_version

STAMP = "2026-10-01 08:00:00"


def insert(conn: sqlite3.Connection, **values: object) -> None:
    base: dict[str, object] = {
        "date": "2026-10-01",
        "logged_at": STAMP,
        "before_score": 6,
        "after_score": 3,
        "habit_id": 1,
        "event_id": None,
        "practice_id": 4,
    }
    base.update(values)
    names = ", ".join(base)
    marks = ", ".join("?" for _ in base)
    conn.execute(f"INSERT INTO irritation_log ({names}) VALUES ({marks})", tuple(base.values()))


def old_base(path: Path) -> None:
    """База на версии 54 с привычкой и отметкой (миграции до 0054 включительно)."""
    folder = resources.files("ai_coach.store").joinpath("migrations")
    old = sqlite3.connect(path)
    for number in range(1, 55):
        name = next(
            f for f in sorted(p.name for p in folder.iterdir()) if f.startswith(f"{number:04d}")
        )
        sql = folder.joinpath(name).read_text(encoding="utf-8")
        old.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    old.execute(
        "INSERT INTO habit (id, name, unit, created_at, updated_at)"
        f" VALUES (7, 'вода', 'стаканов', '{STAMP}', '{STAMP}')"
    )
    old.execute(
        "INSERT INTO habit_log (habit_id, date, done, amount, logged_at)"
        f" VALUES (7, '2026-10-01', 1, 6, '{STAMP}')"
    )
    old.commit()
    old.close()


def test_schema_version_is_at_least_55(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) >= 55


def test_table_has_columns(conn: sqlite3.Connection) -> None:
    columns = {r[1] for r in conn.execute("PRAGMA table_info(irritation_log)").fetchall()}
    assert {
        "id",
        "date",
        "logged_at",
        "before_score",
        "after_score",
        "habit_id",
        "event_id",
        "practice_id",
    } <= columns


def test_habit_row_is_accepted(conn: sqlite3.Connection) -> None:
    insert(conn, habit_id=1, event_id=None)
    assert conn.execute("SELECT COUNT(*) FROM irritation_log").fetchone()[0] == 1


def test_event_row_is_accepted(conn: sqlite3.Connection) -> None:
    insert(conn, habit_id=None, event_id=9)
    assert conn.execute("SELECT COUNT(*) FROM irritation_log").fetchone()[0] == 1


def test_both_habit_and_event_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(conn, habit_id=1, event_id=9)


def test_neither_habit_nor_event_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(conn, habit_id=None, event_id=None)


@pytest.mark.parametrize("column", ["before_score", "after_score"])
@pytest.mark.parametrize("value", [-1, 11])
def test_score_out_of_range_is_refused(conn: sqlite3.Connection, column: str, value: int) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(conn, **{column: value})


@pytest.mark.parametrize("column", ["before_score", "after_score"])
@pytest.mark.parametrize("value", [0, 10])
def test_score_edge_is_accepted(conn: sqlite3.Connection, column: str, value: int) -> None:
    insert(conn, **{column: value})
    assert conn.execute(f"SELECT {column} FROM irritation_log").fetchone()[0] == value


@pytest.mark.parametrize("column", ["before_score", "after_score"])
def test_score_null_is_refused(conn: sqlite3.Connection, column: str) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert(conn, **{column: None})


def test_same_day_and_habit_twice_is_refused(conn: sqlite3.Connection) -> None:
    insert(conn, habit_id=1)
    with pytest.raises(sqlite3.IntegrityError):
        insert(conn, habit_id=1)


def test_same_day_and_event_twice_is_refused(conn: sqlite3.Connection) -> None:
    insert(conn, habit_id=None, event_id=9)
    with pytest.raises(sqlite3.IntegrityError):
        insert(conn, habit_id=None, event_id=9)


def test_habit_and_event_of_same_day_coexist(conn: sqlite3.Connection) -> None:
    insert(conn, habit_id=1)
    insert(conn, habit_id=None, event_id=9)
    assert conn.execute("SELECT COUNT(*) FROM irritation_log").fetchone()[0] == 2


def test_same_habit_on_other_day_is_accepted(conn: sqlite3.Connection) -> None:
    insert(conn, date="2026-10-01", habit_id=1)
    insert(conn, date="2026-10-02", habit_id=1)
    assert conn.execute("SELECT COUNT(*) FROM irritation_log").fetchone()[0] == 2


def test_migration_keeps_marks_and_makes_empty_table(tmp_path: Path) -> None:
    old_base(tmp_path / "v54.db")
    conn = open_db(tmp_path / "v54.db")
    try:
        log = conn.execute("SELECT * FROM habit_log WHERE habit_id = 7").fetchall()
        count = conn.execute("SELECT COUNT(*) FROM irritation_log").fetchone()[0]
    finally:
        conn.close()
    assert [(r["date"], r["done"], r["amount"]) for r in log] == [("2026-10-01", 1, 6)]
    assert count == 0
