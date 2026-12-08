"""Шаг Н56.1: миграция 0046, у habit колонка status, decision_log принимает kind = 'habit'.
Числа выдуманные."""

import sqlite3
from importlib import resources
from pathlib import Path

import pytest

from ai_coach.store.db import open_db, schema_version

STAMP = "'2026-12-01 10:00:00'"


def migrate_from_45(tmp_path: Path) -> sqlite3.Connection:
    """База версии 45: привычка, пункты очереди видов text, workout, phase."""
    folder = resources.files("ai_coach.store").joinpath("migrations")
    old = sqlite3.connect(tmp_path / "v45.db")
    for number in range(1, 46):
        name = next(
            f for f in sorted(p.name for p in folder.iterdir()) if f.startswith(f"{number:04d}")
        )
        sql = folder.joinpath(name).read_text(encoding="utf-8")
        old.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    old.execute(
        "INSERT INTO habit (name, unit, created_at, updated_at) "
        f"VALUES ('вода', 'стаканов', {STAMP}, {STAMP})"
    )
    old.execute(
        f"INSERT INTO decision_log (text, kind, created_at) VALUES ('слова', 'text', {STAMP})"
    )
    old.execute(
        "INSERT INTO decision_log (text, kind, ref_id, created_at) "
        f"VALUES ('тренировка', 'workout', 7, {STAMP})"
    )
    old.execute(
        "INSERT INTO decision_log (text, kind, ref_id, created_at, status, decided_at) "
        f"VALUES ('фаза', 'phase', 3, {STAMP}, 'yes', {STAMP})"
    )
    old.commit()
    old.close()
    return open_db(tmp_path / "v45.db")


def habit(status: str | None, name: str = "зарядка") -> str:
    if status is None:
        return (
            f"INSERT INTO habit (name, created_at, updated_at) VALUES ('{name}', {STAMP}, {STAMP})"
        )
    return (
        "INSERT INTO habit (name, created_at, updated_at, status) "
        f"VALUES ('{name}', {STAMP}, {STAMP}, '{status}')"
    )


def decision(kind: str, ref_id: int | None) -> str:
    ref = "NULL" if ref_id is None else str(ref_id)
    return (
        "INSERT INTO decision_log (text, kind, ref_id, created_at) "
        f"VALUES ('пункт', '{kind}', {ref}, {STAMP})"
    )


def test_schema_version_is_at_least_46(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) >= 46


def test_habit_status_defaults_to_active(conn: sqlite3.Connection) -> None:
    conn.execute(habit(None))
    assert conn.execute("SELECT status FROM habit").fetchone()["status"] == "active"


@pytest.mark.parametrize("status", ["active", "draft", "rejected"])
def test_habit_status_values_are_allowed(conn: sqlite3.Connection, status: str) -> None:
    conn.execute(habit(status))


@pytest.mark.parametrize("status", ["done", "", "ACTIVE"])
def test_habit_bad_status_is_refused(conn: sqlite3.Connection, status: str) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(habit(status))


def test_old_habit_row_is_active_after_migration(tmp_path: Path) -> None:
    conn = migrate_from_45(tmp_path)
    try:
        row = conn.execute("SELECT name, unit, status, deleted_at FROM habit").fetchone()
        assert tuple(row) == ("вода", "стаканов", "active", None)
    finally:
        conn.close()


def test_draft_name_is_taken_by_alive_index(conn: sqlite3.Connection) -> None:
    conn.execute(habit("draft"))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(habit("active"))


def test_decision_kind_habit_is_allowed(conn: sqlite3.Connection) -> None:
    conn.execute(decision("habit", 5))


def test_decision_kind_habit_needs_ref_id(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(decision("habit", None))


def test_decision_bad_kind_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(decision("protocol", 5))


@pytest.mark.parametrize("kind", ["workout", "phase"])
def test_decision_old_kinds_are_allowed(conn: sqlite3.Connection, kind: str) -> None:
    conn.execute(decision(kind, 5))


def test_decision_one_item_per_object(conn: sqlite3.Connection) -> None:
    conn.execute(decision("habit", 5))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(decision("habit", 5))


def test_old_decision_rows_survive_with_all_fields(tmp_path: Path) -> None:
    conn = migrate_from_45(tmp_path)
    try:
        rows = conn.execute(
            "SELECT text, kind, ref_id, status, decided_at FROM decision_log ORDER BY id"
        ).fetchall()
        assert [tuple(r) for r in rows] == [
            ("слова", "text", None, "open", None),
            ("тренировка", "workout", 7, "open", None),
            ("фаза", "phase", 3, "yes", "2026-12-01 10:00:00"),
        ]
    finally:
        conn.close()


@pytest.mark.parametrize("name", ["decision_log_object", "decision_log_status"])
def test_decision_log_indexes_exist(conn: sqlite3.Connection, name: str) -> None:
    [index] = conn.execute(
        f"SELECT tbl_name FROM sqlite_master WHERE type = 'index' AND name = '{name}'"
    ).fetchall()
    assert index["tbl_name"] == "decision_log"
