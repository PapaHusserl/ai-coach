"""Шаг П21д: миграция 0052 — колонка med_course.pvt_after_min (метка замера реакции).

Числа выдуманные."""

import sqlite3
from importlib import resources
from pathlib import Path

import pytest

from ai_coach.store.db import open_db, schema_version

INSERT = (
    "INSERT INTO med_course (name, kind, dose, unit, schedule, start_date, pvt_after_min,"
    " created_at, updated_at) VALUES ('x', 'vitamin', 1, 'mg', 'daily', '2026-10-01', ?,"
    " '2026-10-01 08:00:00', '2026-10-01 08:00:00')"
)


def old_base(path: Path) -> None:
    """База на версии 51 с курсом без метки (миграции до 0051 включительно)."""
    folder = resources.files("ai_coach.store").joinpath("migrations")
    old = sqlite3.connect(path)
    for number in range(1, 52):
        name = next(
            f for f in sorted(p.name for p in folder.iterdir()) if f.startswith(f"{number:04d}")
        )
        sql = folder.joinpath(name).read_text(encoding="utf-8")
        old.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    old.execute(
        "INSERT INTO med_course (id, name, kind, dose, unit, schedule, start_date,"
        " created_at, updated_at) VALUES (7, 'старый курс', 'vitamin', 25, 'mcg', 'daily',"
        " '2026-10-01', '2026-10-01 08:00:00', '2026-10-01 08:00:00')"
    )
    old.commit()
    old.close()


def test_schema_version_is_at_least_52(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) >= 52


def test_med_course_has_pvt_after_min_column(conn: sqlite3.Connection) -> None:
    columns = {r[1] for r in conn.execute("PRAGMA table_info(med_course)").fetchall()}
    assert "pvt_after_min" in columns


def test_migration_gives_old_courses_null(tmp_path: Path) -> None:
    old_base(tmp_path / "v51.db")
    conn = open_db(tmp_path / "v51.db")
    try:
        row = conn.execute("SELECT * FROM med_course WHERE id = 7").fetchone()
    finally:
        conn.close()
    assert row["name"] == "старый курс"
    assert row["pvt_after_min"] is None


@pytest.mark.parametrize("value", [0, 721])
def test_check_refuses_out_of_range(conn: sqlite3.Connection, value: int) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(INSERT, (value,))


@pytest.mark.parametrize("value", [1, 720])
def test_check_accepts_borders(conn: sqlite3.Connection, value: int) -> None:
    conn.execute(INSERT, (value,))
    row = conn.execute("SELECT pvt_after_min FROM med_course").fetchone()
    assert row["pvt_after_min"] == value
