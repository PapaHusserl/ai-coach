"""Команда `coach med`: курсы витаминов, минералов, электролитов и безрецептурных средств."""

from datetime import date
from functools import partial
from typing import Annotated, Any

import typer

from ai_coach.cli.habits import DATE_HELP as DAY_HELP
from ai_coach.cli.habits import habit_day
from ai_coach.cli.journal import check_date, fail, now
from ai_coach.cli.recipes import read_name
from ai_coach.cli.sport_nutrition import (
    SCHEDULES,
    change,
    clear_field,
    find,
    one_of,
    read_dose,
    remove,
    save,
    show_note,
)
from ai_coach.cli.supplement_log import describe_intake
from ai_coach.meds import meds_for_day
from ai_coach.store.db import open_db
from ai_coach.store.intake import delete_intake, list_intake, log_intake
from ai_coach.store.meds import add_med, delete_med, edit_med, get_med, list_meds

med_app = typer.Typer(help="Курсы витаминов и безрецептурных средств", no_args_is_help=True)
KINDS = ("vitamin", "mineral", "electrolyte", "otc")
UNITS = ("mg", "mcg", "iu", "g", "ml", "pcs")
KIND_HELP = "vitamin | mineral | electrolyte | otc"
UNIT_HELP = "mg | mcg | iu | g | ml | pcs"
SCHEDULE_HELP = "daily | training_day | before | after"
SLOTS = ("breakfast", "snack", "dinner", "morning", "evening")
SLOT_HELP = "Слот в дне: breakfast | snack | dinner | morning | evening"
PVT_DEFAULT_MIN = 60
PVT_MAX_MIN = 720
PVT_HELP = f"Замерять реакцию через {PVT_DEFAULT_MIN} мин после приёма"
PVT_AFTER_HELP = f"Замерять реакцию через N мин после приёма (1-{PVT_MAX_MIN})"
PVT_MINUTES_HELP = (
    f"Через сколько минут после приёма, 1-{PVT_MAX_MIN}; без числа - {PVT_DEFAULT_MIN}"
)


def describe_med(row: dict[str, Any]) -> str:
    when = f", {row['time_note']}" if row["time_note"] else ""
    when = f", {row['slot']}{when}" if row.get("slot") else when
    end = row["end_date"] or "бессрочно"
    pvt = row.get("pvt_after_min")
    mark = f"; реакция через {pvt} мин" if pvt else ""
    return (
        f"{row['id']}  {row['name']}  {row['kind']}, {row['dose']:g} {row['unit']}, "
        f"{row['schedule']}{when}; {row['start_date']} - {end}{mark}"
    )


def read_pvt(pvt: bool, pvt_after: str | None) -> int | None:
    """--pvt - 60 мин, --pvt-after N - N (1-720); ничего - None."""
    if pvt and pvt_after is not None:
        fail("--pvt и --pvt-after вместе нельзя.")
    if pvt:
        return PVT_DEFAULT_MIN
    return None if pvt_after is None else pvt_minutes(pvt_after, "--pvt-after")


def pvt_minutes(text: str, label: str) -> int:
    """Минуты метки: целое 1-720, иначе отказ с именем параметра."""
    if not (text.isascii() and text.isdigit()) or not 1 <= int(text) <= PVT_MAX_MIN:
        fail(f"{label} - целое от 1 до {PVT_MAX_MIN}.")
    return int(text)


def check_period(start: str, end: str | None) -> None:
    if end is not None and end < start:
        fail("--end не может быть раньше --start.")


@med_app.command("add")
def med_add(
    name: Annotated[str, typer.Argument(help="Название")],
    kind: Annotated[str, typer.Option("--kind", help=KIND_HELP)],
    dose: Annotated[str, typer.Option("--dose", help="Доза за приём, больше 0")],
    unit: Annotated[str, typer.Option("--unit", help=UNIT_HELP)],
    schedule: Annotated[str, typer.Option("--schedule", help=SCHEDULE_HELP)],
    start: Annotated[
        str | None, typer.Option("--start", help="Начало, YYYY-MM-DD, обязательно")
    ] = None,
    end: Annotated[
        str | None, typer.Option("--end", help="Конец, YYYY-MM-DD; без него - бессрочно")
    ] = None,
    time_note: Annotated[str | None, typer.Option("--time-note", help="Когда принимать")] = None,
    note: Annotated[str | None, typer.Option("--note", help="Заметка")] = None,
    slot: Annotated[str | None, typer.Option("--slot", help=SLOT_HELP)] = None,
    pvt: Annotated[bool, typer.Option("--pvt", help=PVT_HELP)] = False,
    pvt_after: Annotated[str | None, typer.Option("--pvt-after", help=PVT_AFTER_HELP)] = None,
) -> None:
    """Сохранить курс: что, доза за приём, график, с какого по какое число."""
    name = read_name(name)
    pvt_min = read_pvt(pvt, pvt_after)
    one_of(slot, SLOTS, "--slot")
    one_of(kind, KINDS, "--kind")
    one_of(unit, UNITS, "--unit")
    one_of(schedule, SCHEDULES, "--schedule")
    if start is None:
        fail("--start обязателен: укажи дату начала курса, YYYY-MM-DD.")
        return
    first = check_date(start)
    last = check_date(end) if end is not None else None
    check_period(first, last)
    values = {"name": name, "kind": kind, "dose": read_dose(dose), "unit": unit}
    values |= {"schedule": schedule, "start_date": first, "end_date": last}
    values |= {"time_note": time_note, "note": note, "slot": slot, "pvt_after_min": pvt_min}
    typer.echo(f"Курс {save(add_med, values)} сохранён.")


@med_app.command("list")
def med_list(
    on: Annotated[
        str | None, typer.Option("--date", help="Курсы на дату; по умолчанию сегодня")
    ] = None,
    all_courses: Annotated[
        bool, typer.Option("--all", help="Все курсы, в т.ч. закончившиеся")
    ] = False,
) -> None:
    """Курсы на дату или все."""
    if all_courses and on is not None:
        fail("--date и --all вместе нельзя.")
    day = check_date(on) if on is not None else date.today().isoformat()
    conn = open_db()
    try:
        rows = list_meds(conn) if all_courses else meds_for_day(conn, day)
    finally:
        conn.close()
    if not rows:
        typer.echo("Курсов нет.")
    for row in rows:
        typer.echo(describe_med(row))


@med_app.command("show")
def med_show(key: Annotated[str, typer.Argument(help="id или название")]) -> None:
    """Курс с заметкой."""
    row = find(get_med, key, "Курса")
    typer.echo(describe_med(row))
    show_note(row)


@med_app.command("edit")
def med_edit(
    med_id: Annotated[int, typer.Argument(help="id курса (coach med list --all)")],
    name: Annotated[str | None, typer.Option("--name", help="Новое название")] = None,
    kind: Annotated[str | None, typer.Option("--kind", help=KIND_HELP)] = None,
    dose: Annotated[str | None, typer.Option("--dose", help="Доза за приём, больше 0")] = None,
    unit: Annotated[str | None, typer.Option("--unit", help=UNIT_HELP)] = None,
    schedule: Annotated[str | None, typer.Option("--schedule", help=SCHEDULE_HELP)] = None,
    start: Annotated[str | None, typer.Option("--start", help="Начало, YYYY-MM-DD")] = None,
    end: Annotated[str | None, typer.Option("--end", help="Конец, YYYY-MM-DD")] = None,
    time_note: Annotated[str | None, typer.Option("--time-note", help="Когда принимать")] = None,
    note: Annotated[str | None, typer.Option("--note", help="Заметка")] = None,
    no_end: Annotated[bool, typer.Option("--no-end", help="Сделать курс бессрочным")] = False,
    clear_time_note: Annotated[
        bool, typer.Option("--clear-time-note", help="Убрать пометку о времени")
    ] = False,
    clear_note: Annotated[bool, typer.Option("--clear-note", help="Убрать заметку")] = False,
    slot: Annotated[str | None, typer.Option("--slot", help=SLOT_HELP)] = None,
    clear_slot: Annotated[bool, typer.Option("--clear-slot", help="Убрать слот")] = False,
) -> None:
    """Поправить курс (что передано)."""
    fields: dict[str, Any] = {
        "slot": one_of(slot, SLOTS, "--slot"),
        "kind": one_of(kind, KINDS, "--kind"),
        "dose": read_dose(dose),
        "unit": one_of(unit, UNITS, "--unit"),
        "schedule": one_of(schedule, SCHEDULES, "--schedule"),
        "start_date": check_date(start) if start is not None else None,
        "end_date": check_date(end) if end is not None else None,
        "time_note": time_note,
        "note": note,
        "name": read_name(name) if name is not None else None,
    }
    fields = {key: value for key, value in fields.items() if value is not None}
    clear_field(fields, "end_date", end, no_end, "--end и --no-end")
    clear_field(fields, "time_note", time_note, clear_time_note, "--time-note и --clear-time-note")
    clear_field(fields, "note", note, clear_note, "--note и --clear-note")
    clear_field(fields, "slot", slot, clear_slot, "--slot и --clear-slot")
    if not fields:
        fail("Нечего менять: нужен хотя бы один параметр курса.")
    old = find(get_med, str(med_id), "Курса")
    merged = {**old, **fields}
    check_period(merged["start_date"], merged["end_date"])
    change(edit_med, med_id, fields, "Курса")
    typer.echo(f"Курс {med_id} исправлен.")


@med_app.command("pvt")
def med_pvt(
    med_id: Annotated[int, typer.Argument(help="id курса")],
    minutes: Annotated[str | None, typer.Argument(help=PVT_MINUTES_HELP)] = None,
    off: Annotated[bool, typer.Option("--off", help="Снять замер реакции")] = False,
) -> None:
    """Замерять реакцию через N минут после приёма курса (или снять)."""
    if off and minutes is not None:
        fail("Число и --off вместе нельзя.")
    find(get_med, str(med_id), "Курса")
    value = None
    if not off:
        value = PVT_DEFAULT_MIN if minutes is None else pvt_minutes(minutes, "Минуты")
    change(edit_med, med_id, {"pvt_after_min": value}, "Курса")
    typer.echo(
        f"Курс {med_id}: замер реакции снят."
        if value is None
        else f"Курс {med_id}: реакция через {value} мин после приёма."
    )


@med_app.command("delete")
def med_delete(med_id: Annotated[int, typer.Argument(help="id курса")]) -> None:
    """Удалить курс (пометка, строка остаётся в базе)."""
    remove(delete_med, med_id, "Курса")
    typer.echo(f"Курс {med_id} удалён.")


@med_app.command("take")
def med_take(
    key: Annotated[str, typer.Argument(help="id или название курса")],
    on: Annotated[str | None, typer.Option("--date", help=DAY_HELP)] = None,
    dose: Annotated[
        str | None, typer.Option("--dose", help="Принятая доза; без неё - по курсу")
    ] = None,
    note: Annotated[str | None, typer.Option("--note", help="Заметка")] = None,
) -> None:
    """Отметить приём курса за день (можно несколько раз в день)."""
    day = habit_day(on)
    if day > date.today().isoformat():
        fail("--date в будущем.")
    taken_dose = read_dose(dose)
    course = find(get_med, key, "Курса")
    conn = open_db()
    try:
        if course["id"] not in {m["id"] for m in meds_for_day(conn, day)}:
            fail(f"Курс {course['name']} {day} не положен: вне дат курса или день без тренировки.")
        values = {"item_id": course["id"], "date": day, "taken_at": now()}
        values |= {"dose": taken_dose, "note": note}
        with conn:
            log_id = log_intake(conn, values, "med")
    finally:
        conn.close()
    typer.echo(f"Приём {log_id} записан: {course['name']}, {day}.")


@med_app.command("log")
def med_log(
    date_from: Annotated[
        str | None, typer.Option("--from", help="Начало; без него - сегодня (до 04:00 - вчера)")
    ] = None,
    date_to: Annotated[
        str | None, typer.Option("--to", help="Конец; без него - как --from")
    ] = None,
) -> None:
    """Приёмы курсов за период."""
    first = habit_day(date_from)
    last = check_date(date_to) if date_to is not None else first
    if last < first:
        fail("--to не может быть раньше --from.")
    conn = open_db()
    try:
        rows = list_intake(conn, first, last, "med")
    finally:
        conn.close()
    if not rows:
        typer.echo("Приёмов нет.")
    for row in rows:
        typer.echo(describe_intake(row))


@med_app.command("untake")
def med_untake(
    log_id: Annotated[int, typer.Argument(help="id приёма (coach med log)")],
) -> None:
    """Удалить отметку приёма курса (пометка, строка остаётся в базе)."""
    remove(partial(delete_intake, kind="med"), log_id, "Приёма")
    typer.echo(f"Приём {log_id} удалён.")
