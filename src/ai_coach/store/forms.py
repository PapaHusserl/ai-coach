"""Формы тренера: forms (определения) и form_log (ответы). Функции записи НЕ делают commit."""

import json
import sqlite3
from collections.abc import Callable
from typing import Any

from ai_coach.store.db import fetch_all, fetch_one, insert
from ai_coach.store.scale_keys import FOCUS_FIELDS, WELLBEING_FIELDS, column


def add_form(conn: sqlite3.Connection, values: dict[str, Any]) -> None:
    """values: name, title, fields_json (объект или строка JSON), created_at."""
    insert(conn, "forms", values)


def get_form(conn: sqlite3.Connection, name: str) -> dict[str, Any] | None:
    """Форма по имени, в том числе снятая (archived_at не NULL)."""
    return fetch_one(conn, "SELECT * FROM forms WHERE name = ?", (name,))


TITLE_TAKEN = "Форма с таким названием уже есть"


def _plain(title: str) -> str:
    return " ".join(title.split()).casefold()


def begin_write(conn: sqlite3.Connection) -> None:
    """Открыть запись сразу (BEGIN IMMEDIATE), если транзакции нет: проверка занятости и вставка
    формы - одной записью, без гонки двух процессов."""
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")


def ensure_free(
    conn: sqlite3.Connection,
    form: tuple[str, str],
    reserved: tuple[str, ...],
    error: Callable[[str], Exception],
) -> None:
    """Открыть запись; имя формы (form[0]) не занято (в том числе снятой), название (form[1])
    не занято активной формой и не из reserved (без учёта регистра и лишних пробелов); иначе
    исключение error(текст)."""
    begin_write(conn)
    name, title = form
    if get_form(conn, name) is not None:
        raise error(f"Форма {name} уже есть (активная или снятая): нужно другое имя.")
    taken = [row["title"] for row in list_forms(conn)] + list(reserved)
    if any(_plain(other) == _plain(title) for other in taken):
        raise error(TITLE_TAKEN)


def list_forms(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Активные (не снятые) формы по времени создания."""
    sql = "SELECT * FROM forms WHERE archived_at IS NULL ORDER BY created_at, name"
    return fetch_all(conn, sql, ())


def archive_form(conn: sqlite3.Connection, name: str, archived_at: str) -> bool:
    """Снять активную форму. False - формы нет или она уже снята."""
    sql = "UPDATE forms SET archived_at = ? WHERE name = ? AND archived_at IS NULL"
    return conn.execute(sql, (archived_at, name)).rowcount > 0


def add_form_entry(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: date, time, event_id, form, values_json; не обязательно text, wellbeing_id,
    focus_id."""
    return insert(conn, "form_log", values)


# готовые шкалы формы из журналов: ключ формы -> колонка выборки (score - своей колонкой);
# fatigue - из того журнала, на запись которого ссылается ответ (оба сразу не бывает)
JOURNAL_KEYS = [
    *((k, f"w_{column(k)}") for k in WELLBEING_FIELDS if k != "score"),
    *((k, f"f_{k}") for k in FOCUS_FIELDS),
]


def _with_journals(row: dict[str, Any]) -> dict[str, Any]:
    """values_json ответа + готовые шкалы из записей журналов, на которые он ссылается."""
    values = json.loads(row["values_json"])
    for key, name in JOURNAL_KEYS:
        if row[name] is not None:
            values[key] = row[name]
    plain = {k: v for k, v in row.items() if not k.startswith(("w_", "f_"))}
    return {**plain, "values_json": json.dumps(values, ensure_ascii=False)}


def list_form_log(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Ответы с датой start..end включительно, по дате и времени. Оценка (score) и текст - из
    записи самочувствия, если ответ на неё ссылается; иначе score NULL, текст - свой. Готовые
    шкалы журналов самочувствия и фокуса - в values_json по ключам формы."""
    sql = (
        "SELECT l.id, l.date, l.time, l.event_id, l.form, l.values_json, l.wellbeing_id, "
        "l.focus_id, w.score, COALESCE(w.text, l.text) AS text, "
        "w.mood AS w_mood, w.stress AS w_stress, w.irritability AS w_irritability, "
        "w.work_thoughts AS w_work_thoughts, w.hindrance AS w_hindrance, "
        "w.valuable AS w_valuable, w.fatigue AS w_fatigue, "
        "f.focus AS f_focus, f.fatigue AS f_fatigue, f.effort AS f_effort "
        "FROM form_log l LEFT JOIN wellbeing_log w ON w.id = l.wellbeing_id "
        "LEFT JOIN focus_log f ON f.id = l.focus_id "
        "WHERE l.date BETWEEN ? AND ? ORDER BY l.date, l.time, l.id"
    )
    return [_with_journals(row) for row in fetch_all(conn, sql, (start, end))]
