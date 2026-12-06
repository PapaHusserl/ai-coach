"""Команда `coach off`: отпуск - периоды дней без работы для плана дня (без инбокса и фокуса)."""

from typing import Annotated, Any

import typer

from ai_coach.cli.journal import check_date, fail, now
from ai_coach.store.day_off import add_day_off, drop_day_off, list_days_off, overlapping
from ai_coach.store.db import open_db

off_app = typer.Typer(help="Отпуск: дни без инбокса и фокуса в плане дня", no_args_is_help=True)


def _dates(start: str, end: str) -> str:
    return start if start == end else f"{start} - {end}"


def _line(row: dict[str, Any]) -> str:
    return f"{row['id']}  {_dates(row['start_date'], row['end_date'])}"


@off_app.command("add")
def off_add(
    start: Annotated[str, typer.Argument(help="Первый день, YYYY-MM-DD")],
    end: Annotated[str | None, typer.Argument(help="Последний день (иначе = первый)")] = None,
) -> None:
    """Отметить отпуск с start по end включительно; периоды не пересекаются."""
    first = check_date(start)
    last = first if end is None else check_date(end)
    if last < first:
        fail("Последний день раньше первого.")
    if last < now()[:10]:
        fail("Период уже прошёл.")
    conn = open_db()
    try:
        clash = overlapping(conn, first, last)
        if clash:
            ids = ", ".join(str(row["id"]) for row in clash)
            fail(f"Пересекается с отпуском {ids}: сначала coach off drop <id>.")
        with conn:
            day_off_id = add_day_off(conn, first, last, now())
    finally:
        conn.close()
    typer.echo(f"Отпуск {day_off_id} записан: {_dates(first, last)}.")


@off_app.command("list")
def off_list(
    all_items: Annotated[bool, typer.Option("--all", help="Вместе с прошедшими.")] = False,
) -> None:
    """Периоды отпуска: id, даты; без --all - кончающиеся сегодня и позже."""
    conn = open_db()
    try:
        rows = list_days_off(conn, None if all_items else now()[:10])
    finally:
        conn.close()
    if not rows:
        typer.echo("Отпусков нет.")
    for row in rows:
        typer.echo(_line(row))


@off_app.command("drop")
def off_drop(
    day_off_id: Annotated[int, typer.Argument(help="id отпуска (coach off list)")],
) -> None:
    """Снять период отпуска."""
    conn = open_db()
    try:
        with conn:
            dropped = drop_day_off(conn, day_off_id)
    finally:
        conn.close()
    if not dropped:
        fail(f"Отпуска {day_off_id} нет.")
    typer.echo(f"Отпуск {day_off_id} снят.")
