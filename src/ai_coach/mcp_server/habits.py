"""Инструменты MCP: практики и привычки (отдельно от tools.py из-за размера)."""

import sqlite3
from datetime import datetime
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from ai_coach.decisions import track
from ai_coach.mcp_server.tools import cap, period
from ai_coach.store.habits import add_habit, list_habit_log, list_proposable
from ai_coach.store.practices import list_practices


def practices(conn: sqlite3.Connection) -> dict[str, Any]:
    """Практики восстановления (живые): id, name, kind, minutes, trigger, steps."""
    skip = ("created_at", "updated_at", "deleted_at")
    return cap([{k: v for k, v in row.items() if k not in skip} for row in list_practices(conn)])


def habits(conn: sqlite3.Connection) -> dict[str, Any]:
    """Привычки, живые и черновики тренера: id, name, unit (единица числа или None), status
    (active | draft), practice_id, practice (имя живой связанной практики или None)."""
    skip = ("created_at", "updated_at", "deleted_at")
    return cap([{k: v for k, v in row.items() if k not in skip} for row in list_proposable(conn)])


def propose_habit(
    conn: sqlite3.Connection, name: str, unit: str | None = None, reason: str | None = None
) -> dict[str, Any]:
    """Привычка-черновик (status=draft) и пункт очереди решений одной транзакцией; принимает
    пользователь (coach decide done, пульт). Имя пустое или занято - ToolError."""
    name = name.strip()
    if not name:
        raise ToolError("Название привычки не должно быть пустым.")
    unit = unit.strip() or None if unit is not None else None
    stamp = datetime.now().isoformat(sep=" ", timespec="seconds")
    text = f"{name}: {reason.strip()}" if reason and reason.strip() else name
    try:
        with conn:
            values = {"name": name, "unit": unit, "status": "draft", "created_at": stamp}
            habit_id = add_habit(conn, values)
            track(conn, "habit", habit_id, text, None)
    except ValueError as e:
        raise ToolError(str(e)) from None
    return {"habit_id": habit_id}


def habit_log(conn: sqlite3.Connection, date_from: str, date_to: str) -> dict[str, Any]:
    """Отметки привычек за период (включительно): date, habit_id, name, unit, done (0/1), amount
    (число или None), logged_at, before и after (раздражение 0-10 или None). Только чтение:
    отмечает пользователь."""
    period(date_from, date_to)
    return cap(list_habit_log(conn, date_from, date_to), newest=True)
