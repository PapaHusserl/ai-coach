"""Шаг П21а: миграция 0049 (pvt_log.device, pvt_log.intake_id) и add_pvt с ними.
Числа выдуманные."""

import sqlite3
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

from ai_coach.store.db import open_db, schema_version
from ai_coach.store.journal import add_pvt, list_pvt

DAY = "2026-11-07"


def values(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "date": DAY,
        "started_at": f"{DAY} 09:30:00",
        "duration_s": 180,
        "trials": 4,
        "false_starts": 1,
        "lapses": 1,
        "mean_rt_ms": 317,
        "median_rt_ms": 300,
        "slow10_ms": 400,
        "speed": 3.28,
        "rts": "[250, 300, 400, null]",
    }
    base.update(over)
    return base


def migrate_from_48(tmp_path: Path) -> sqlite3.Connection:
    folder = resources.files("ai_coach.store").joinpath("migrations")
    old = sqlite3.connect(tmp_path / "v48.db")
    for number in range(1, 49):
        name = next(
            f for f in sorted(p.name for p in folder.iterdir()) if f.startswith(f"{number:04d}")
        )
        sql = folder.joinpath(name).read_text(encoding="utf-8")
        old.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    old.execute(
        "INSERT INTO pvt_log (date, started_at, duration_s, trials, false_starts, lapses, rts)"
        " VALUES (?, ?, 180, 2, 0, 0, '[250, 300]')",
        (DAY, f"{DAY} 08:00:00"),
    )
    old.commit()
    old.close()
    return open_db(tmp_path / "v48.db")


def test_schema_version_is_at_least_49(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) >= 49


def test_pvt_log_has_device_and_intake_id_columns(conn: sqlite3.Connection) -> None:
    columns = [r["name"] for r in conn.execute("PRAGMA table_info(pvt_log)")]
    assert "device" in columns
    assert "intake_id" in columns


def test_old_row_reads_as_terminal_without_intake(tmp_path: Path) -> None:
    conn = migrate_from_48(tmp_path)
    row = conn.execute("SELECT device, intake_id FROM pvt_log").fetchone()
    assert (row["device"], row["intake_id"]) == ("terminal", None)


def test_add_pvt_without_device_defaults_to_terminal(conn: sqlite3.Connection) -> None:
    add_pvt(conn, values())
    (row,) = list_pvt(conn, DAY, DAY)
    assert (row["device"], row["intake_id"]) == ("terminal", None)


@pytest.mark.parametrize("device", ["terminal", "phone", "browser"])
def test_add_pvt_stores_device(conn: sqlite3.Connection, device: str) -> None:
    add_pvt(conn, values(device=device))
    (row,) = list_pvt(conn, DAY, DAY)
    assert row["device"] == device


def test_add_pvt_stores_intake_id(conn: sqlite3.Connection) -> None:
    intake = conn.execute(
        "INSERT INTO intake_log (kind, item_id, date, taken_at) "
        f"VALUES ('med', 1, '{DAY}', '{DAY} 08:00:00')"
    ).lastrowid
    add_pvt(conn, values(device="phone", intake_id=intake))
    (row,) = list_pvt(conn, DAY, DAY)
    assert row["intake_id"] == intake


def test_add_pvt_rejects_missing_intake(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        add_pvt(conn, values(device="phone", intake_id=7))


def test_add_pvt_rejects_unknown_device(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        add_pvt(conn, values(device="watch"))


def test_add_pvt_rejects_null_device(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        add_pvt(conn, values(device=None))
