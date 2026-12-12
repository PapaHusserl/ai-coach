"""Формы тренера: проверка определения (check_form) и ответов пользователя (check_answers).

Определение: name (латиница, цифры, _, с буквы, до MAX_NAME знаков, не имя готового опросника),
title, fields - от 1 до MAX_FIELDS полей {key, type, label, required?, unit?, min?, max?,
low?, high?, options?}. Типы FIELD_TYPES: number (с границами min, max и единицей unit), scale
(целое 1-5; полюса low и high обязательны, у score не задаются), yesno, choice (один вариант из
OPTIONS_MIN-OPTIONS_MAX, подпись до OPTION_MAX знаков), multi (несколько вариантов из
OPTIONS_MIN-MULTI_MAX, ответ - список без повторов). Ключ score - только шкала.
"""

import math
import re
import sqlite3
from datetime import datetime
from typing import Any, cast

from ai_coach.agenda.bounds import finite_number, limits, within
from ai_coach.agenda.draft import SURVEY_TITLES, SURVEYS, AgendaError
from ai_coach.agenda.ready_scales import KNOWN_FIELDS, check_groups, check_ready
from ai_coach.store.forms import add_form, ensure_free

MIN_SCORE = 1
MAX_SCORE = 5
FIELD_TYPES = ("number", "scale", "yesno", "choice", "multi")
MAX_NAME = 24
MAX_FIELDS = 8
MAX_TITLE = 24
MAX_LABEL = 40
MAX_POLE = 24
MAX_UNIT = 8
OPTIONS_MIN = 2
OPTIONS_MAX = 6
MULTI_MAX = 8
OPTION_MAX = 24
IDENT = re.compile(rf"[A-Za-z][A-Za-z0-9_]{{0,{MAX_NAME - 1}}}")


def _ident(value: Any, what: str) -> str:
    if not isinstance(value, str) or not IDENT.fullmatch(value):
        raise AgendaError(
            f"{what}: латиница, цифры и _, с буквы, до {MAX_NAME} знаков, получено: {value!r}"
        )
    return value


def _text(value: Any, what: str, limit: int) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise AgendaError(f"{what}: непустой текст до {limit} знаков, получено: {value!r}")


def _options(field: dict[str, Any]) -> None:
    raw: Any = field.get("options")
    kind = field["type"]
    if kind not in ("choice", "multi"):
        if raw is not None:
            raise AgendaError(f"{field['key']}: options только у choice и multi.")
        return
    options = cast(list[Any], raw) if isinstance(raw, list) else []
    most = MULTI_MAX if kind == "multi" else OPTIONS_MAX
    if not OPTIONS_MIN <= len(options) <= most:
        raise AgendaError(f"{field['key']}: у {kind} от {OPTIONS_MIN} до {most} вариантов.")
    for option in options:
        _text(option, f"{field['key']}: вариант", OPTION_MAX)
    if len({option.strip() for option in options}) < len(options):
        raise AgendaError(f"{field['key']}: варианты не должны повторяться.")


def _poles(field: dict[str, Any]) -> None:
    """Полюса шкалы: у scale low и high обязательны, у score не задаются; у остальных - отказ."""
    key = field["key"]
    poles = [name for name in ("low", "high") if name in field]
    if field["type"] != "scale" or key in KNOWN_FIELDS:
        if poles:
            raise AgendaError(f"{key}: low и high только у своей шкалы, не у готовой.")
        return
    if len(poles) < 2:
        raise AgendaError(f"{key}: у шкалы нужны полюса low и high.")
    for name in poles:
        _text(field[name], f"{key}: {name}", MAX_POLE)


def _number_limits(field: dict[str, Any]) -> None:
    low, high = field.get("min"), field.get("max")
    for bound in (low, high):
        if bound is not None and not finite_number(bound):
            raise AgendaError(f"{field['key']}: min и max - числа, получено: {bound!r}")
    if low is not None and high is not None and low > high:
        raise AgendaError(f"{field['key']}: min больше max.")


def _field(given: Any) -> str:
    if not isinstance(given, dict):
        raise AgendaError(f"Поле формы - объект, получено: {given!r}")
    field = cast(dict[str, Any], given)
    key = _ident(field.get("key"), "key поля")
    if field.get("type") not in FIELD_TYPES:
        raise AgendaError(f"{key}: type из {list(FIELD_TYPES)}, получено: {field.get('type')!r}")
    check_ready(field)
    _text(field.get("label"), f"{key}: label", MAX_LABEL)
    if "required" in field and not isinstance(field["required"], bool):
        raise AgendaError(f"{key}: required - true или false.")
    _options(field)
    _poles(field)
    if field["type"] == "number":
        _number_limits(field)
        if "unit" in field:
            _text(field["unit"], f"{key}: unit", MAX_UNIT)
    elif "unit" in field:
        raise AgendaError(f"{key}: unit только у number.")
    return key


def check_form(form: dict[str, Any]) -> None:
    """Определение формы (name, title, fields) годится, иначе AgendaError."""
    if _ident(form.get("name"), "name формы") in SURVEYS:
        raise AgendaError(f"name формы не может быть именем готового опросника {list(SURVEYS)}.")
    _text(form.get("title"), "title формы", MAX_TITLE)
    raw: Any = form.get("fields")
    fields = cast(list[Any], raw) if isinstance(raw, list) else []
    if not 1 <= len(fields) <= MAX_FIELDS:
        raise AgendaError(f"В форме от 1 до {MAX_FIELDS} полей.")
    keys = [_field(field) for field in fields]
    if len(set(keys)) < len(keys):
        raise AgendaError("Ключи полей не должны повторяться.")
    check_groups(set(keys))


def new_form(conn: sqlite3.Connection, form: dict[str, Any], now: datetime) -> None:
    """Завести форму (тренер и пульт, без commit, запись открыта сразу): check_form, имя не
    занято (в том числе снятой), название не занято активной формой и готовым опросником;
    название пишется без пробелов по краям."""
    check_form(form)
    name, title = form["name"], form["title"].strip()
    ensure_free(conn, (name, title), SURVEY_TITLES, AgendaError)
    add_form(
        conn,
        {
            "name": name,
            "title": title,
            "fields_json": form["fields"],
            "created_at": now.isoformat(sep=" ", timespec="seconds"),
        },
    )


def _multi(field: dict[str, Any], value: Any) -> bool:
    """Ответ multi: список вариантов из options без повторов; пустой - только у необязательного."""
    if not isinstance(value, list):
        return False
    chosen = cast(list[Any], value)
    if not chosen and field.get("required", True):
        raise AgendaError(f"{field['key']}: обязательное поле, нужен хотя бы один вариант.")
    return all(isinstance(x, str) and x in field["options"] for x in chosen) and len(
        set(chosen)
    ) == len(chosen)


def _answer(field: dict[str, Any], value: Any) -> Any:
    key, kind = field["key"], field["type"]
    if kind == "yesno":
        ok = isinstance(value, bool)
    elif kind == "choice":
        ok = isinstance(value, str) and value in field["options"]
    elif kind == "multi":
        ok = _multi(field, value)
    elif kind == "scale":
        ok = (
            isinstance(value, int)
            and not isinstance(value, bool)
            and MIN_SCORE <= value <= MAX_SCORE
        )
    else:
        ok = isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
        if ok and not within(field, value):
            raise AgendaError(f"{field['label']} — {limits(field)}.")
    if not ok:
        raise AgendaError(f"{key}: ответ не подходит полю ({kind}), получено: {value!r}")
    return value


def check_answers(fields: list[dict[str, Any]], answers: dict[str, Any]) -> dict[str, Any]:
    """Ответы по полям формы: тип, границы, вариант из списка, обязательность (required, по
    умолчанию да); лишний ключ - отказ. Возвращает ответы без пропущенных необязательных."""
    known = {field["key"] for field in fields}
    extra = sorted(set(answers) - known)
    if extra:
        raise AgendaError(f"В форме нет полей: {extra}.")
    result: dict[str, Any] = {}
    for field in fields:
        if field["key"] in answers:
            result[field["key"]] = _answer(field, answers[field["key"]])
        elif field.get("required", True):
            raise AgendaError(f"{field['key']}: обязательное поле.")
    return result
