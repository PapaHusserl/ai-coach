"""Отметки к пункту плана из пульта: те же store-функции, что у команд тренера, плюс event_id."""

import sqlite3
from datetime import date, datetime
from typing import Any

from ai_coach.agenda.forms import MAX_SCORE, MIN_SCORE
from ai_coach.agenda.repeat import moved, on_day
from ai_coach.store.agenda import ACTIVE, get_event, mark_done, unmark_done
from ai_coach.store.journal import add_focus, add_slip, add_wellbeing
from ai_coach.store.scale_keys import column as journal_column
from ai_coach.store.workload import upsert_counter
from ai_coach.web.errors import MarkError, NoEvent
from ai_coach.web.food import save_food
from ai_coach.web.forms import save_form
from ai_coach.web.irritation import drop_item_pair, save_item_pair
from ai_coach.web.survey import is_form, marks_of
from ai_coach.web.who5 import save_who5

ALLOWED = {
    "task": ("rating", "feel", "slip"),
    "focus": ("rating", "feel", "slip"),
    "practice": ("done", "feel", "slip", "irritation"),
    "rest": ("done", "feel", "slip"),
    "training": ("done", "feel", "slip"),
    "meal": ("food", "feel", "slip"),
}  # у checkin отметки задаёт опросник: web/survey.py
COOKING = "Готовка"  # пункт meal из agenda/day_layout.py: окна нет, красным не бывает
# служебные rest плана дня (agenda/day_layout.py): отметить можно, красным не бывают
SERVICE_REST = frozenset({"Перед фокусом", "Душ", "Утренняя рутина", "Вечерняя рутина"})
MAX_ID = 2**63 - 1  # предел INTEGER sqlite
MAX_HOURS = 24  # как cli/main.py MAX_HOURS
HOURS = ("work", "hobby", "rest")
CHECKIN_SCORES = {  # необязательные шкалы анкеты вечера; остальные обязательны, как score
    "fatigue": "fatigue",
    "thoughts": journal_column("thoughts"),
    "hindrance": "hindrance",
    "valuable": "valuable",
}


def _score(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not MIN_SCORE <= value <= MAX_SCORE:
        raise MarkError(f"{name}: от {MIN_SCORE} до {MAX_SCORE}.")
    return value


def _optional_score(name: str, payload: dict[str, Any]) -> int | None:
    value = payload.get(name)
    return None if value is None else _score(name, value)


def _done(conn: sqlite3.Connection, row: dict[str, Any], base: dict[str, Any], done: Any) -> None:
    """«Сделал» 1, «пропустил» 0, null - снять; не «да» у практики снимает её замер."""
    if done is None:
        unmark_done(conn, row["id"], base["date"])
    elif type(done) is int and done in (0, 1):
        mark_done(conn, row["id"], base["date"], done, base["logged_at"])
    else:
        raise MarkError("done: 1, 0 или null.")
    drop_item_pair(conn, row, base["date"], done)


def _hours(name: str, value: Any) -> float:
    ok = isinstance(value, int | float) and not isinstance(value, bool)
    if not ok or not 0 <= value <= MAX_HOURS:
        raise MarkError(f"Часы ({name}) должны быть числом от 0 до {MAX_HOURS}.")
    return float(value)


def _text(payload: dict[str, Any], required: bool = False) -> str:
    value = payload.get("text")
    text = value.strip() if isinstance(value, str) else ""
    if required and not text:
        raise MarkError("Текст не может быть пустым.")
    return text


def _event(conn: sqlite3.Connection, payload: dict[str, Any]) -> tuple[dict[str, Any], date]:
    """Живой пункт и день: повтор - только в свой день."""
    event_id = payload.get("event_id")
    row = None
    if isinstance(event_id, int) and abs(event_id) <= MAX_ID:
        row = get_event(conn, event_id)
    if row is None or row["status"] not in ACTIVE:
        raise NoEvent("Пункта нет.")
    try:
        day = date.fromisoformat(str(payload.get("date")))
    except ValueError:
        raise MarkError("date: нужна дата YYYY-MM-DD.") from None
    if not on_day(row, day):
        raise MarkError("Пункта в этот день нет.")
    return moved(row, day), day


def _kinds(row: dict[str, Any], mark: Any) -> None:
    kinds = marks_of(row["survey"]) if row["kind"] == "checkin" else ALLOWED.get(row["kind"])
    if is_form(row["survey"]):
        kinds = (*(kinds or ()), "form")  # у вида без штатных отметок (сон) - только она
    if kinds is None or (row["kind"] == "meal" and row["title"] == COOKING):
        raise MarkError("У этого пункта пока нет окна отметок.")
    if mark not in kinds:
        raise MarkError("У этого пункта нет такой отметки.")


def _checkin(conn: sqlite3.Connection, payload: dict[str, Any], base: dict[str, Any]) -> int:
    flow = payload.get("flow")
    if flow is not None and not (type(flow) is int and flow in (0, 1)):
        raise MarkError("flow: 0 или 1.")
    values = {
        **base,
        "score": _score("score", payload.get("score")),
        "mood": _score("mood", payload.get("mood")),
        "stress": _score("stress", payload.get("stress")),
        "irritability": _score("irritability", payload.get("irritability")),
        "text": _text(payload),
        "flow": flow,
    }
    for name, column in CHECKIN_SCORES.items():
        values[column] = _optional_score(name, payload)
    hours = {k: _hours(k, payload[k]) for k in HOURS if payload.get(k) is not None}
    wellbeing_id = add_wellbeing(conn, values)
    for kind, value in hours.items():
        counter = {"date": base["date"], "kind": f"{kind}_hours", "value": value}
        upsert_counter(conn, {**counter, "source": "manual", "synced_at": base["logged_at"]})
    return wellbeing_id


def save_hours(conn: sqlite3.Connection, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    """POST /api/hours: одни часы дня (work, hobby, rest - названные) без записи самочувствия."""
    try:
        day = date.fromisoformat(str(payload.get("date")))
    except ValueError:
        raise MarkError("date: нужна дата YYYY-MM-DD.") from None
    if day > now.date():
        raise MarkError("Часы: день ещё не наступил.")
    hours = {k: _hours(k, payload[k]) for k in HOURS if payload.get(k) is not None}
    if not hours:
        raise MarkError("Часы: нужно хотя бы одно число.")
    moment = now.isoformat(sep=" ", timespec="seconds")
    for kind, value in hours.items():
        counter = {"date": day.isoformat(), "kind": f"{kind}_hours", "value": value}
        upsert_counter(conn, {**counter, "source": "manual", "synced_at": moment})
    return {}


def _entry(
    conn: sqlite3.Connection,
    mark: Any,
    payload: dict[str, Any],
    base: dict[str, Any],
    spent: tuple[str, dict[str, Any] | None],
) -> int:
    """Запись в журнал: food, irritation, rating, feel, slip; id строки. spent: момент и отчёт
    списания кладовой (только у food)."""
    if mark == "food":
        return save_food(conn, payload, base, *spent)
    if mark == "irritation":
        return save_item_pair(conn, payload, base)
    if mark == "rating":
        scores = {k: _score(k, payload.get(k)) for k in ("focus", "fatigue", "effort")}
        return add_focus(conn, {**base, **scores, "text": _text(payload)})
    if mark == "feel":
        values = {**base, "score": _score("score", payload.get("score")), "text": _text(payload)}
        return add_wellbeing(conn, values)
    return add_slip(conn, {**base, "text": _text(payload, required=True)})


def save_mark(
    conn: sqlite3.Connection,
    payload: dict[str, Any],
    now: datetime,
    report: dict[str, Any] | None = None,
) -> int | None:
    """Записать отметку пункта (без commit); id строки, у done - None. date - день пункта,
    logged_at - min(сейчас, конец пункта): у прошедшего пункта - его конец. report получает
    итог списания кладовой у варианта еды."""
    row, day = _event(conn, payload)
    mark = payload.get("mark")
    _kinds(row, mark)
    if datetime.fromisoformat(row["start_at"]) > now:
        raise MarkError("Пункт ещё не начался.")
    moment = min(now, datetime.fromisoformat(row["end_at"])).isoformat(sep=" ", timespec="seconds")
    base = {"event_id": row["id"], "date": day.isoformat(), "logged_at": moment}
    if mark == "done":
        _done(conn, row, base, payload.get("done"))
        return None
    if mark == "checkin":
        return _checkin(conn, payload, base)
    if mark == "who5":
        return save_who5(conn, payload, base)
    if mark == "form":
        return save_form(conn, payload, base, row["survey"])
    if mark == "irritation":
        base = {**base, "practice_id": row["practice_id"]}
    return _entry(conn, mark, payload, base, (now.isoformat(sep=" ", timespec="seconds"), report))
