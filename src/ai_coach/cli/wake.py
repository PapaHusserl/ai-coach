"""Команда `coach wake`: отметить подъём (от него напоминания о тесте реакции)."""

from typing import Annotated

import typer

from ai_coach.cli.journal import fail, now, parse_slip_time
from ai_coach.store.db import open_db
from ai_coach.store.journal import EVENING_CUTOFF
from ai_coach.store.wake import get_wake, set_wake

NIGHT_END = EVENING_CUTOFF.isoformat(timespec="minutes")  # подъём раньше 04:00 - ночное пробуждение


def _clock(stamp: str) -> str:
    return stamp[11:16]


def wake(
    at: Annotated[str | None, typer.Option("--at", help="Когда встал, HH:MM")] = None,
) -> None:
    """Отметить подъём; день - календарный день времени подъёма. --at после полуночи до 04:00 -
    вчерашний день (как у coach slip). Повтор без --at - отказ, с --at - правка; ночной подъём
    (до 04:00) утренний `coach wake` заменяет."""
    current = now()
    woke = parse_slip_time(at)
    day = woke[:10]
    conn = open_db()
    try:
        with conn:
            conn.execute("BEGIN IMMEDIATE")  # проверка и запись под одной блокировкой
            before = get_wake(conn, day)
            night = before is not None and _clock(before) < NIGHT_END <= _clock(current)
            if before is not None and at is None and not night:
                fail(f"Подъём уже записан: {_clock(before)}. Поправить - coach wake --at HH:MM.")
            if before != woke:
                set_wake(conn, day, woke, current)
    finally:
        conn.close()
    if before is None:
        typer.echo(f"Подъём записан: {_clock(woke)}.")
    elif before == woke:
        typer.echo(f"Подъём уже записан: {_clock(woke)}.")
    else:
        typer.echo(f"Подъём исправлен: было {_clock(before)}, стало {_clock(woke)}.")
