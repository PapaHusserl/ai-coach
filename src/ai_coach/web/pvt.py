"""Тест реакции в пульте (П21б): настройки теста и тесты дня, запись итога с телефона.
Числа теста живут только в ai_coach.pvt, экран берёт их отсюда."""

import json
import math
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any, cast

from ai_coach import pvt
from ai_coach.store.journal import add_pvt, list_pvt, wellbeing_day
from ai_coach.web.errors import MarkError

PULT_DEVICES = tuple(d for d in pvt.DEVICES if d != "terminal")  # терминал пишет coach pvt
MAX_TRIALS = math.ceil(pvt.DURATION_S * 1000 / pvt.ISI_MIN_MS) + 1  # больше за тест не успеть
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
    try:
        started = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        started = None
    earliest = now - timedelta(seconds=pvt.DURATION_S) - SEND_GRACE
    if started is None or started.tzinfo is not None or not earliest <= started <= now:
        raise MarkError("Негодное время начала теста.")
    return started


def save_pvt(conn: sqlite3.Connection, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    """POST /api/pvt {trials, device, started_at?}: итог через summarize и строка в pvt_log;
    день - wellbeing_day от начала, как в терминале. Повтор того же теста (то же начало и
    устройство) не пишет вторую строку. Ответ: id, date, summary."""
    trials, device = payload.get("trials"), payload.get("device")
    if device not in PULT_DEVICES:
        raise MarkError("Нужно устройство: phone или browser.")
    if not isinstance(trials, list) or not 0 < len(cast(list[Any], trials)) <= MAX_TRIALS:
        raise MarkError(f"Нужен список проб, от 1 до {MAX_TRIALS}.")
    checked = [_trial(t) for t in cast(list[Any], trials)]
    started = _started(payload.get("started_at"), now).isoformat(sep=" ", timespec="seconds")
    day = wellbeing_day(datetime.fromisoformat(started))
    summary = pvt.summarize(checked)
    same = [
        r for r in list_pvt(conn, day, day) if (r["started_at"], r["device"]) == (started, device)
    ]
    if same:
        return {"id": same[0]["id"], "date": day, "summary": pvt.format_summary(same[0])}
    values = {
        "date": day,
        "started_at": started,
        "duration_s": pvt.DURATION_S,
        **summary,
        "rts": json.dumps(checked),
        "device": device,
    }
    return {"id": add_pvt(conn, values), "date": day, "summary": pvt.format_summary(summary)}
