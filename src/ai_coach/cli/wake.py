"""Команда `coach wake`: отметить подъём (от него напоминания о тесте реакции)."""

import re
from typing import Annotated

import typer

from ai_coach.cli.journal import fail, now
from ai_coach.store.db import open_db
from ai_coach.store.wake import get_wake, set_wake

CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def wake(
    at: Annotated[str | None, typer.Option("--at", help="Когда встал, HH:MM")] = None,
) -> None:
    """Отметить подъём сегодня; повтор без --at - отказ, с --at - правка."""
    current = now()
    day = current[:10]
    if at is not None and not CLOCK.fullmatch(at):
        fail(f"Время - HH:MM. Получено: {at!r}.")
    woke = current if at is None else f"{day} {at}:00"
    if woke > current:
        fail("Время подъёма в будущем.")
    conn = open_db()
    try:
        before = get_wake(conn, day)
        if before is not None and at is None:
            fail(f"Подъём уже записан: {before[11:16]}. Поправить - coach wake --at HH:MM.")
        if before == woke:
            typer.echo(f"Подъём уже записан: {woke[11:16]}.")
            return
        with conn:
            set_wake(conn, day, woke, current)
    finally:
        conn.close()
    if before is None:
        typer.echo(f"Подъём записан: {woke[11:16]}.")
    else:
        typer.echo(f"Подъём исправлен: было {before[11:16]}, стало {woke[11:16]}.")
