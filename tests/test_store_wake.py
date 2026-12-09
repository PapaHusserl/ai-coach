"""store/wake.py: get_wake и set_wake (шаг П21г). Числа выдуманные."""

import sqlite3

DAY = "2026-11-07"


def test_get_wake_empty_is_none(conn: sqlite3.Connection) -> None:
    from ai_coach.store.wake import get_wake

    assert get_wake(conn, DAY) is None


def test_set_wake_inserts_row(conn: sqlite3.Connection) -> None:
    from ai_coach.store.wake import get_wake, set_wake

    set_wake(conn, DAY, f"{DAY} 07:10:00", f"{DAY} 07:15:00")
    assert get_wake(conn, DAY) == f"{DAY} 07:10:00"
    row = conn.execute("SELECT woke_at, updated_at FROM wake_log WHERE date = ?", (DAY,)).fetchone()
    assert (row["woke_at"], row["updated_at"]) == (f"{DAY} 07:10:00", f"{DAY} 07:15:00")


def test_set_wake_replaces_same_day(conn: sqlite3.Connection) -> None:
    from ai_coach.store.wake import get_wake, set_wake

    set_wake(conn, DAY, f"{DAY} 07:10:00", f"{DAY} 07:15:00")
    set_wake(conn, DAY, f"{DAY} 06:50:00", f"{DAY} 08:00:00")
    assert get_wake(conn, DAY) == f"{DAY} 06:50:00"
    rows = conn.execute("SELECT updated_at FROM wake_log").fetchall()
    assert [r["updated_at"] for r in rows] == [f"{DAY} 08:00:00"]


def test_get_wake_other_day_is_none(conn: sqlite3.Connection) -> None:
    from ai_coach.store.wake import get_wake, set_wake

    set_wake(conn, DAY, f"{DAY} 07:10:00", f"{DAY} 07:15:00")
    assert get_wake(conn, "2026-11-08") is None
