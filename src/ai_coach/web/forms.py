"""Форма под пунктом из пульта: определение формы и запись ответа (чтение - day_marks.py)."""

import json
import sqlite3
from typing import Any, cast

from ai_coach.agenda.draft import FORM_PREFIX, AgendaError
from ai_coach.agenda.forms import check_answers
from ai_coach.store.forms import add_form_entry, get_form
from ai_coach.store.journal import add_focus, add_wellbeing
from ai_coach.store.scale_keys import split
from ai_coach.web.errors import MarkError
from ai_coach.web.survey import is_form


def form_view(conn: sqlite3.Connection, survey: str | None) -> dict[str, Any] | None:
    """Определение формы пункта {name, title, fields}, в том числе снятой; нет формы - None."""
    if survey is None or not is_form(survey):
        return None
    row = get_form(conn, survey.removeprefix(FORM_PREFIX))
    if row is None:
        return None
    return {"name": row["name"], "title": row["title"], "fields": json.loads(row["fields_json"])}


def save_form(
    conn: sqlite3.Connection, payload: dict[str, Any], base: dict[str, Any], survey: str | None
) -> int:
    """Записать ответ формы (без commit): все проверки до первой записи. Готовые шкалы -
    записи журналов (score с прочими шкалами самочувствия и текстом; тройка фокуса), остальное -
    form_log со ссылками; id строки form_log."""
    form = form_view(conn, survey)
    if form is None:
        raise MarkError("У этого пункта нет такой отметки.")
    given = payload.get("values")
    if not isinstance(given, dict):
        raise MarkError("values: нужен объект с ответами.")
    try:
        answers = check_answers(form["fields"], cast(dict[str, Any], given))
    except AgendaError as error:
        raise MarkError(f"Ответ формы не принят: {error}") from None
    raw = payload.get("text")
    text = raw.strip() if isinstance(raw, str) else ""
    focus, wellbeing, answers = split(form["fields"], answers)
    focus_id = add_focus(conn, {**base, **focus, "text": ""}) if focus else None
    wellbeing_id = add_wellbeing(conn, {**base, **wellbeing, "text": text}) if wellbeing else None
    entry = {
        "date": base["date"],
        "time": base["logged_at"][11:],
        "event_id": base["event_id"],
        "form": form["name"],
        "values_json": json.dumps(answers, ensure_ascii=False),
        "text": None if wellbeing_id else text or None,
        "wellbeing_id": wellbeing_id,
        "focus_id": focus_id,
    }
    return add_form_entry(conn, entry)
