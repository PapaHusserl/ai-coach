"""Тест реакции в пульте (П21б): настройки теста и тесты дня, запись итога с телефона.
Числа теста живут только в ai_coach.pvt, экран берёт их отсюда."""

import contextlib
import json
import math
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any, cast

from ai_coach import pvt
from ai_coach.pvt_remind import link_intake
from ai_coach.store.journal import add_pvt, find_pvt, list_pvt, wellbeing_day
from ai_coach.web.errors import MarkError

PULT_DEVICES = tuple(d for d in pvt.DEVICES if d != "terminal")  # терминал пишет coach pvt
MAX_TRIALS = math.ceil(pvt.DURATION_S * 1000 / pvt.ISI_MIN_MS) + 1  # больше за тест не успеть
STARTED_FORMAT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")  # без зоны и долей секунды
SEND_GRACE = timedelta(minutes=10)  # запоздалая отправка с телефона (сеть, переподключение)


def pvt_view(conn: sqlite3.Connection, day: date, now: datetime) -> dict[str, Any]:
    """GET /api/pvt?date=: настройки теста и тесты дня day без сырого списка rts (now не
    нужен). Экран после ночного теста спрашивает день из ответа POST (до 04:00 - вчера)."""
    rows = list_pvt(conn, day.isoformat(), day.isoformat())
    return {
        "duration_s": pvt.DURATION_S,
        "isi_min_ms": pvt.ISI_MIN_MS,
        "isi_max_ms": pvt.ISI_MAX_MS,
        "false_start_ms": pvt.FALSE_START_MS,
        "lapse_ms": pvt.LAPSE_MS,
        "no_response_ms": pvt.NO_RESPONSE_MS,
        "feedback_ms": round(pvt.FEEDBACK_S * 1000),
        "max_trials": MAX_TRIALS,
        "tests": [{k: v for k, v in r.items() if k != "rts"} for r in rows],
    }


def _trial(value: Any) -> int | None:
    """Проба: None или целое 0..NO_RESPONSE_MS; быстрее FALSE_START_MS - фальстарт (None),
    как в терминале; иначе MarkError."""
    if value is None:
        return None
    if type(value) is not int or not 0 <= value <= pvt.NO_RESPONSE_MS:
        raise MarkError("Негодная проба теста реакции.")
    return None if value < pvt.FALSE_START_MS else value


def _started(value: Any, now: datetime) -> datetime:
    """Начало теста от экрана (YYYY-MM-DDTHH:MM:SS, местное); нет - now минус длительность.
    Не позже now и не раньше, чем тест плюс SEND_GRACE назад."""
    if value is None:
        return now - timedelta(seconds=pvt.DURATION_S)
    started = None
    if isinstance(value, str) and STARTED_FORMAT.fullmatch(value):
        with contextlib.suppress(ValueError):  # 2026-02-30 и подобное
            started = datetime.fromisoformat(value)
    earliest = now - timedelta(seconds=pvt.DURATION_S) - SEND_GRACE
    if started is None or not earliest <= started <= now:
        raise MarkError("Негодное время начала теста.")
    return started


def save_pvt(conn: sqlite3.Connection, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    """POST /api/pvt {trials, device, started_at?}: итог через summarize и строка в pvt_log;
    день - wellbeing_day от начала, как в терминале. Повтор того же теста (то же начало и
    устройство и сырой список проб, хоть позже окна SEND_GRACE, хоть одновременно - уникальный
    индекс 0050) не пишет вторую строку и отвечает первой. Ответ: id, date, summary."""
    trials, device = payload.get("trials"), payload.get("device")
    if device not in PULT_DEVICES:
        raise MarkError("Нужно устройство: phone или browser.")
    if not isinstance(trials, list) or not 0 < len(cast(list[Any], trials)) <= MAX_TRIALS:
        raise MarkError(f"Нужен список проб, от 1 до {MAX_TRIALS}.")
    checked = [_trial(t) for t in cast(list[Any], trials)]
    rts = json.dumps(checked)
    same = find_pvt(conn, device, rts)
    if same:
        return _reply(same)
    started = _started(payload.get("started_at"), now).isoformat(sep=" ", timespec="seconds")
    summary = pvt.summarize(checked)
    values = {
        "date": wellbeing_day(datetime.fromisoformat(started)),
        "started_at": started,
        "duration_s": pvt.DURATION_S,
        **summary,
        "rts": rts,
        "device": device,
        "intake_id": link_intake(conn, started),
    }
    with contextlib.suppress(sqlite3.IntegrityError):  # тот же тест записал параллельный запрос
        add_pvt(conn, values)
    return _reply(cast(dict[str, Any], find_pvt(conn, device, rts)))


def _reply(row: dict[str, Any]) -> dict[str, Any]:
    return {"id": row["id"], "date": row["date"], "summary": pvt.format_summary(row)}
