"""Команда `coach practice`: справочник практик восстановления (дыхание, пауза, прогулка, сон)."""

from typing import Annotated, Any

import typer

from ai_coach.cli.journal import fail
from ai_coach.cli.recipes import read_name
from ai_coach.cli.sport_nutrition import change, clear_field, find, minutes, one_of, save
from ai_coach.store.db import open_db
from ai_coach.store.practices import add_practice, edit_practice, get_practice, list_practices

practice_app = typer.Typer(help="Практики восстановления", no_args_is_help=True)
KINDS = ("breathing", "pause", "walk", "sleep")
KIND_HELP = "breathing | pause | walk | sleep"


def describe_practice(row: dict[str, Any]) -> str:
    length = f", {row['minutes']} мин" if row["minutes"] else ""
    when = f"; когда: {row['trigger']}" if row["trigger"] else ""
    return f"{row['id']}  {row['name']}  {row['kind']}{length}{when}"


@practice_app.command("add")
def practice_add(
    name: Annotated[str, typer.Argument(help="Название")],
    kind: Annotated[str, typer.Option("--kind", help=KIND_HELP)],
    minutes_text: Annotated[
        str | None, typer.Option("--minutes", help="Длительность, мин, больше 0")
    ] = None,
    steps: Annotated[str | None, typer.Option("--steps", help="Шаги текстом")] = None,
    trigger: Annotated[
        str | None, typer.Option("--trigger", help="Когда применять (признак, сигнал)")
    ] = None,
) -> None:
    """Сохранить практику: вид, длительность, когда применять и шаги."""
    name = read_name(name)
    one_of(kind, KINDS, "--kind")
    length = minutes(minutes_text, "--minutes")
    if length == 0:
        fail("--minutes должно быть больше 0.")
    values = {
        "name": name,
        "kind": kind,
        "minutes": length,
        "trigger": trigger.strip() if trigger else None,
    }
    values |= {"steps": steps.strip() if steps else None}
    typer.echo(f"Практика {save(add_practice, values)} сохранена.")


@practice_app.command("list")
def practice_list() -> None:
    """Все практики."""
    conn = open_db()
    try:
        rows = list_practices(conn)
    finally:
        conn.close()
    if not rows:
        typer.echo("Практик нет.")
    for row in rows:
        typer.echo(describe_practice(row))


@practice_app.command("show")
def practice_show(key: Annotated[str, typer.Argument(help="id или название")]) -> None:
    """Практика с шагами."""
    row = find(get_practice, key, "Практики")
    typer.echo(describe_practice(row))
    if row["steps"]:
        typer.echo(f"Шаги: {row['steps']}")


def _clear(name: str, what: str) -> Any:
    return typer.Option(f"--clear-{name}", help=f"Убрать {what}")


@practice_app.command("edit")
def practice_edit(
    key: Annotated[str, typer.Argument(help="id или название (coach practice list)")],
    name: Annotated[str | None, typer.Option("--name", help="Новое название")] = None,
    kind: Annotated[str | None, typer.Option("--kind", help=KIND_HELP)] = None,
    minutes_text: Annotated[
        str | None, typer.Option("--minutes", help="Длительность, мин, больше 0")
    ] = None,
    trigger: Annotated[str | None, typer.Option("--trigger", help="Когда применять")] = None,
    steps: Annotated[str | None, typer.Option("--steps", help="Шаги текстом")] = None,
    clear_minutes: Annotated[bool, _clear("minutes", "длительность")] = False,
    clear_trigger: Annotated[bool, _clear("trigger", "«когда применять»")] = False,
    clear_steps: Annotated[bool, _clear("steps", "шаги")] = False,
) -> None:
    """Поправить практику: что передано; id прежний."""
    if kind is not None:
        one_of(kind, KINDS, "--kind")
    length = minutes(minutes_text, "--minutes")
    if length == 0:
        fail("--minutes должно быть больше 0.")
    for flag, text in (("--trigger", trigger), ("--steps", steps)):
        if text is not None and not text.strip():
            fail(f"{flag} пустой: снять поле - --clear-{flag[2:]}.")
    fields: dict[str, Any] = {
        "name": read_name(name) if name is not None else None,
        "kind": kind,
        "minutes": length,
        "trigger": trigger.strip() if trigger is not None else None,
        "steps": steps.strip() if steps is not None else None,
    }
    fields = {field: value for field, value in fields.items() if value is not None}
    clear_field(fields, "minutes", minutes_text, clear_minutes, "--minutes и --clear-minutes")
    clear_field(fields, "trigger", trigger, clear_trigger, "--trigger и --clear-trigger")
    clear_field(fields, "steps", steps, clear_steps, "--steps и --clear-steps")
    if not fields:
        fail("Нечего менять: нужен хотя бы один флаг (coach practice edit --help).")
    practice_id = find(get_practice, key, "Практики")["id"]
    change(edit_practice, practice_id, fields, "Практики")
    typer.echo(f"Практика {practice_id} исправлена.")
