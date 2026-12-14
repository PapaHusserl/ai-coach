"""Привычки: habit и отметки habit_log."""

import sqlite3
from typing import Any

from ai_coach.store.db import fetch_all, upsert
from ai_coach.store.sport_nutrition import add_row, delete_row, edit_row, get_row

HABIT = "habit"
ACTIVE = "active"
# Имя связанной практики - только живой: удалённая даёт NULL.
PRACTICE_JOIN = "LEFT JOIN practice p ON p.id = h.practice_id AND p.deleted_at IS NULL"


def add_habit(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: name, created_at; не обязательно unit, updated_at. Имя занято - ValueError."""
    return add_row(conn, HABIT, values)


def list_proposable(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Живые привычки и черновики тренера (не удалены, не отклонены) по имени; practice - имя
    живой связанной практики или None."""
    sql = (
        f"SELECT h.*, p.name AS practice FROM habit h {PRACTICE_JOIN} "
        "WHERE h.deleted_at IS NULL ORDER BY h.name, h.id"
    )
    return fetch_all(conn, sql, ())


def get_habit(conn: sqlite3.Connection, key: int | str) -> dict[str, Any] | None:
    """Живая привычка по id или по имени (без учёта регистра); нет, удалена или черновик - None."""
    row = get_row(conn, HABIT, key)
    return row if row is not None and row["status"] == ACTIVE else None


def edit_habit(
    conn: sqlite3.Connection, habit_id: int, values: dict[str, Any], updated_at: str
) -> bool:
    return edit_row(conn, HABIT, habit_id, values, updated_at)


def delete_habit(conn: sqlite3.Connection, habit_id: int, deleted_at: str) -> bool:
    """Пометка удаления; отметки остаются."""
    return delete_row(conn, HABIT, habit_id, deleted_at)


def settle_draft(conn: sqlite3.Connection, habit_id: int, accept: bool, at: str) -> None:
    """Черновик тренера: принять (active) или отклонить (rejected и удалён, имя свободно).
    Не черновик - ValueError."""
    sql = "SELECT status FROM habit WHERE id = ? AND deleted_at IS NULL"
    row = conn.execute(sql, (habit_id,)).fetchone()
    if row is None or row[0] != "draft":
        raise ValueError(f"Привычка {habit_id}: не черновик.")
    if accept:
        conn.execute(
            "UPDATE habit SET status = ?, updated_at = ? WHERE id = ?", (ACTIVE, at, habit_id)
        )
    else:
        conn.execute(
            "UPDATE habit SET status = 'rejected', deleted_at = ?, updated_at = ? WHERE id = ?",
            (at, at, habit_id),
        )


def mark_habit(
    conn: sqlite3.Connection,
    habit_id: int,
    day: str,
    done: int,
    amount: float | None,
    logged_at: str,
) -> None:
    """Отметка за день: повтор заменяет прежнюю (done 1 - сделано, 0 - нет)."""
    values = {"date": day, "habit_id": habit_id, "done": done, "amount": amount}
    upsert(conn, "habit_log", ["date", "habit_id"], {**values, "logged_at": logged_at})


def unmark_habit(conn: sqlite3.Connection, habit_id: int, day: str) -> bool:
    """Снять отметку за день (строка удаляется; другие дни не трогает). False - отметки нет."""
    sql = "DELETE FROM habit_log WHERE habit_id = ? AND date = ?"
    return conn.execute(sql, (habit_id, day)).rowcount > 0


def list_habit_log(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Отметки с датой start..end включительно (в т.ч. по удалённым привычкам), по дате:
    date, habit_id, name, unit, done, amount, logged_at, before и after (замер раздражения
    0-10 за день или None)."""
    sql = (
        "SELECT l.date, l.habit_id, h.name, h.unit, l.done, l.amount, l.logged_at, "
        "i.before_score AS before, i.after_score AS after "
        "FROM habit_log l JOIN habit h ON h.id = l.habit_id "
        "LEFT JOIN irritation_log i ON i.habit_id = l.habit_id AND i.date = l.date "
        "WHERE l.date BETWEEN ? AND ? ORDER BY l.date, h.name, l.id"
    )
    return fetch_all(conn, sql, (start, end))


def habits_on(conn: sqlite3.Connection, day: str) -> list[dict[str, Any]]:
    """Живые привычки с отметкой за день: id, name, unit, practice_id, practice (имя живой
    практики или None), done, amount (done True/False, None - не отмечена)."""
    sql = (
        "SELECT h.id, h.name, h.unit, h.practice_id, p.name AS practice, l.done, l.amount "
        f"FROM habit h {PRACTICE_JOIN} "
        "LEFT JOIN habit_log l ON l.habit_id = h.id AND l.date = ? "
        "WHERE h.deleted_at IS NULL AND h.status = 'active' ORDER BY h.name, h.id"
    )
    rows = fetch_all(conn, sql, (day,))
    return [{**r, "done": None if r["done"] is None else bool(r["done"])} for r in rows]
