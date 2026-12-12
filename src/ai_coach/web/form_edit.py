"""Конструктор форм в пульте (П16д): список активных форм (GET /api/forms) и POST /api/form -
create (имя my<N> и ключи f1…fN выдаёт сервер) и archive. Отказы - словами для человека
(Р21), без ключей полей; итоговую проверку делает общая new_form."""

import json
import sqlite3
from datetime import date, datetime
from typing import Any, cast

from ai_coach.agenda.bounds import finite_number
from ai_coach.agenda.draft import AgendaError
from ai_coach.agenda.forms import (
    FIELD_TYPES,
    MAX_FIELDS,
    MAX_LABEL,
    MAX_POLE,
    MAX_TITLE,
    MAX_UNIT,
    MULTI_MAX,
    OPTION_MAX,
    OPTIONS_MAX,
    OPTIONS_MIN,
    new_form,
)
from ai_coach.store.forms import TITLE_TAKEN, archive_form, begin_write, list_forms
from ai_coach.web.errors import MarkError

COMMON = {"type", "label", "required"}
EXTRA = {
    "number": {"unit", "min", "max"},
    "scale": {"low", "high"},
    "yesno": set[str](),
    "choice": {"options"},
    "multi": {"options"},
}
NAMES = {
    "unit": "единица",
    "min": "граница",
    "max": "граница",
    "low": "полюс",
    "high": "полюс",
    "options": "варианты",
}


def forms_list(conn: sqlite3.Connection, day: date, now: datetime) -> dict[str, Any]:
    """Активные формы по времени создания: name, title, fields (списком), created_at."""
    rows = list_forms(conn)
    return {
        "forms": [
            {
                "name": r["name"],
                "title": r["title"],
                "fields": json.loads(r["fields_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    }


def _text(value: Any, limit: int) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit


def _options(kind: str, raw: Any) -> str | None:
    most = MULTI_MAX if kind == "multi" else OPTIONS_MAX
    options = cast(list[Any], raw) if isinstance(raw, list) else []
    if not OPTIONS_MIN <= len(options) <= most:
        return f"вариантов от {OPTIONS_MIN} до {most}"
    if not all(_text(option, OPTION_MAX) for option in options):
        return f"вариант — от 1 до {OPTION_MAX} знаков"
    if len({option.strip() for option in options}) < len(options):
        return "варианты не должны повторяться"
    return None


def _number(field: dict[str, Any]) -> str | None:
    low, high = field.get("min"), field.get("max")
    for bound in (low, high):
        if bound is not None and not finite_number(bound):
            return "границы — числа"
    if low is not None and high is not None and low > high:
        return "нижняя граница больше верхней"
    if "unit" in field and not _text(field["unit"], MAX_UNIT):
        return f"единица — от 1 до {MAX_UNIT} знаков"
    return None


def _shape(field: dict[str, Any]) -> str | None:
    """Ключ, тип и лишние свойства поля."""
    if "key" in field:
        return "ключ поля выдаёт сервер"
    kind = field.get("type")
    if kind not in FIELD_TYPES:
        return "неизвестный тип поля"
    extra = set(field) - COMMON - EXTRA[cast(str, kind)]
    if extra:
        return (
            f"лишнее у этого типа: {', '.join(sorted({NAMES.get(e, 'свойство') for e in extra}))}"
        )
    return None


def _common(field: dict[str, Any]) -> str | None:
    """Подпись и обязательность."""
    if not _text(field.get("label"), MAX_LABEL):
        return f"подпись — от 1 до {MAX_LABEL} знаков"
    if "required" in field and not isinstance(field["required"], bool):
        return "обязательность — да или нет"
    return None


def _own(field: dict[str, Any]) -> str | None:
    """Свойства своего типа: полюса, варианты, границы и единица."""
    kind = field["type"]
    if kind == "scale" and not all(_text(field.get(p), MAX_POLE) for p in ("low", "high")):
        return f"у шкалы оба полюса — от 1 до {MAX_POLE} знаков"
    if kind in ("choice", "multi"):
        return _options(kind, field.get("options"))
    return _number(field) if kind == "number" else None


def _field_problem(given: Any) -> str | None:
    """Что не так с полем из конструктора, словами; None - годится."""
    if not isinstance(given, dict):
        return "нужно поле с типом и подписью"
    field = cast(dict[str, Any], given)
    return _shape(field) or _common(field) or _own(field)


def _free_name(conn: sqlite3.Connection) -> str:
    """Наименьшее свободное my<N> (снятые формы имя держат) - одним запросом."""
    taken = {row[0] for row in conn.execute("SELECT name FROM forms WHERE name LIKE 'my%'")}
    number = 1
    while f"my{number}" in taken:
        number += 1
    return f"my{number}"


def _create(conn: sqlite3.Connection, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    raw_title = payload.get("title")
    title = raw_title.strip() if isinstance(raw_title, str) else raw_title
    if not _text(title, MAX_TITLE):
        raise MarkError(f"Название формы — от 1 до {MAX_TITLE} знаков.")
    raw = payload.get("fields")
    fields = cast(list[Any], raw) if isinstance(raw, list) else []
    if not 1 <= len(fields) <= MAX_FIELDS:
        raise MarkError(f"В форме от 1 до {MAX_FIELDS} полей.")
    for number, field in enumerate(fields, 1):
        problem = _field_problem(field)
        if problem:
            raise MarkError(f"Поле {number}: {problem}.")
    keyed = [{"key": f"f{n}"} | field for n, field in enumerate(fields, 1)]
    try:
        begin_write(conn)  # имя и название проверяются и пишутся одной записью
    except sqlite3.OperationalError:
        raise MarkError("База занята, попробуй ещё раз через минуту.") from None
    name = _free_name(conn)
    try:
        new_form(conn, {"name": name, "title": title, "fields": keyed}, now)
    except AgendaError as error:
        text = str(error)
        raise MarkError(text if text == TITLE_TAKEN else "Форма не принята.") from None
    return {"name": name}


def _archive(conn: sqlite3.Connection, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    name = payload.get("name")
    stamp = now.isoformat(sep=" ", timespec="seconds")
    done = isinstance(name, str) and archive_form(conn, name, stamp)
    if not done:
        raise MarkError("Такой активной формы нет")
    return {"archived": name}


ACTIONS = {"create": _create, "archive": _archive}


def apply_form(conn: sqlite3.Connection, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    """POST /api/form: action create (title, fields без key) или archive (name)."""
    action = payload.get("action")
    if not isinstance(action, str) or action not in ACTIONS:
        raise MarkError(f"action: одно из {', '.join(ACTIONS)}.")
    return ACTIONS[action](conn, payload, now)
