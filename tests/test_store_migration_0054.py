"""Шаг Н57б: миграция 0054 — колонка habit.practice_id (связь привычки с практикой, без FK).

Числа выдуманные."""

import sqlite3
from importlib import resources
from pathlib import Path

from ai_coach.store.db import open_db, schema_version

STAMP = "2026-10-01 08:00:00"


def old_base(path: Path) -> None:
    """База на версии 53 с привычками и отметками (миграции до 0053 включительно)."""
    folder = resources.files("ai_coach.store").joinpath("migrations")
    old = sqlite3.connect(path)
    for number in range(1, 54):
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


def test_schema_version_is_at_least_54(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) >= 54


def test_habit_has_practice_id_column(conn: sqlite3.Connection) -> None:
    columns = {r[1]: r for r in conn.execute("PRAGMA table_info(habit)").fetchall()}
    assert "practice_id" in columns
    assert columns["practice_id"]["notnull"] == 0


def test_habit_practice_id_has_no_foreign_key(conn: sqlite3.Connection) -> None:
    assert conn.execute("PRAGMA foreign_key_list(habit)").fetchall() == []


def test_migration_keeps_marks_and_gives_habits_null(tmp_path: Path) -> None:
    old_base(tmp_path / "v53.db")
    conn = open_db(tmp_path / "v53.db")
    try:
        habit = conn.execute("SELECT * FROM habit WHERE id = 7").fetchone()
        log = conn.execute("SELECT * FROM habit_log WHERE habit_id = 7").fetchall()
    finally:
        conn.close()
    assert habit["name"] == "вода"
    assert habit["practice_id"] is None
    assert [(r["date"], r["done"], r["amount"]) for r in log] == [("2026-10-01", 1, 6)]
