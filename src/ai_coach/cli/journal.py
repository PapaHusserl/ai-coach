"""Команды `coach weight|food|focus|edit|delete|log`: записи веса, еды, дневных оценок и тестов
реакции, правка, удаление, просмотр."""

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Annotated, NoReturn

import typer

from ai_coach.load.who5 import ITEM_MAX, ITEM_MIN, ITEMS_COUNT, who5_report, who5_score
from ai_coach.pantry.offer import delete_eaten
from ai_coach.pvt import DEVICES, format_summary
from ai_coach.pvt_remind import intake_tails
from ai_coach.store.db import open_db
from ai_coach.store.journal import (
    EVENING_CUTOFF,
    MAX_WEIGHT_KG,
    MIN_WEIGHT_KG,
    add_focus,
    add_food,
    add_slip,
    add_weight,
    add_who5,
    delete_weight,
    edit_food,
    edit_weight,
    list_focus,
    list_food,
    list_pvt,
    list_slip,
    list_weights,
    list_who5,
    wellbeing_day,
)

edit_app = typer.Typer(help="Правка записей веса и еды", no_args_is_help=True)
delete_app = typer.Typer(help="Удаление записей веса и еды", no_args_is_help=True)
log_app = typer.Typer(
    help="Записи веса, еды, оценок и тестов реакции за день (id веса и еды — для edit/delete)",
    no_args_is_help=True,
)
MIN_SCORE = 1
MAX_SCORE = 5


def fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise typer.Exit(1)


def check_scores(
    pairs: Iterable[tuple[str, int | None]], low: int = MIN_SCORE, high: int = MAX_SCORE
) -> None:
    """Оценки (название, значение) от low до high (по умолчанию 1-5); None - не задана; вне
    диапазона - ошибка."""
    for name, value in pairs:
        if value is not None and not low <= value <= high:
            fail(f"{name}: от {low} до {high}.")


def now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def check_date(value: str) -> str:
    """Дата строго YYYY-MM-DD, иначе ошибка."""
    try:
        ok = date.fromisoformat(value).isoformat() == value
    except ValueError:
        ok = False
    if not ok:
        fail(f"Дата должна быть YYYY-MM-DD, получено: {value!r}")
    return value


def parse_at(text: str | None) -> str | None:
    """--at: YYYY-MM-DD или "YYYY-MM-DD HH:MM"; None - не задан. Только дата -> 12:00,
    для сегодня до полудня - текущее время. Будущее - ошибка."""
    if text is None:
        return None
    value = text.strip()
    try:
        if len(value) == len("YYYY-MM-DD"):
            day = date.fromisoformat(check_date(value))
            moment = min(datetime(day.year, day.month, day.day, 12), datetime.now())
            in_future = day > date.today()
        else:
            moment = datetime.strptime(value, "%Y-%m-%d %H:%M")
            check_date(value[:10])
            in_future = moment > datetime.now()
    except ValueError:
        fail(f'--at должен быть YYYY-MM-DD или "YYYY-MM-DD HH:MM", получено: {text!r}')
        return None
    if in_future:
        fail("--at в будущем.")
    return moment.isoformat(sep=" ", timespec="seconds")


def parse_kg(text: str) -> float:
    try:
        kg = float(text.replace(",", "."))
    except ValueError:
        fail(f"Вес должен быть числом, получено: {text!r}")
        return 0
    if not MIN_WEIGHT_KG <= kg <= MAX_WEIGHT_KG:
        fail(f"Вес должен быть от {MIN_WEIGHT_KG} до {MAX_WEIGHT_KG} кг.")
    return kg


def weight(
    text: Annotated[str, typer.Argument(help="Вес, кг (можно 81,7)")],
    at: Annotated[
        str | None, typer.Option("--at", help='Когда: YYYY-MM-DD или "YYYY-MM-DD HH:MM"')
    ] = None,
) -> None:
    """Записать вес (время — сейчас, местное, или --at)."""
    kg = parse_kg(text)
    measured_at = parse_at(at) or now()
    conn = open_db()
    try:
        with conn:
            add_weight(conn, {"measured_at": measured_at, "weight_kg": kg})
    finally:
        conn.close()
    typer.echo(f"Вес {kg} кг записан.")


def food(
    text: Annotated[str, typer.Argument(help="Что съедено, как есть")],
    at: Annotated[
        str | None, typer.Option("--at", help='Когда: YYYY-MM-DD или "YYYY-MM-DD HH:MM"')
    ] = None,
) -> None:
    """Записать еду текстом (время — сейчас или --at). КБЖУ посчитает /coach-food."""
    if not text.strip():
        fail("Текст пустой.")
    logged_at = parse_at(at) or now()
    conn = open_db()
    try:
        with conn:
            add_food(conn, {"logged_at": logged_at, "text": text.strip()})
    finally:
        conn.close()
    typer.echo("Еда записана. КБЖУ посчитает /coach-food.")


def focus(
    focus_score: Annotated[int, typer.Argument(help="Фокус от 1 до 5")],
    fatigue: Annotated[int, typer.Argument(help="Умственная усталость от 1 до 5")],
    effort: Annotated[int, typer.Argument(help="Трудно заставить себя работать, от 1 до 5")],
    text: Annotated[str | None, typer.Argument(help="Пояснение, как есть")] = None,
) -> None:
    """Дневная оценка (время — сейчас): фокус, умственная усталость, «трудно заставить себя».
    Записи только добавляются. До 04:00 запись идёт на вчера."""
    check_scores((("Фокус", focus_score), ("Усталость", fatigue), ("Усилие", effort)))
    moment = now()
    values = {
        "date": wellbeing_day(datetime.fromisoformat(moment)),
        "logged_at": moment,
        "focus": focus_score,
        "fatigue": fatigue,
        "effort": effort,
        "text": text,
    }
    conn = open_db()
    try:
        with conn:
            add_focus(conn, values)
    finally:
        conn.close()
    typer.echo("Оценка записана.")


def parse_slip_time(text: str | None) -> str:
    """--at HH:MM: время сегодняшнего дня самочувствия (до 04:00 - ещё вчерашнего); None -
    сейчас. Будущее - ошибка."""
    if text is None:
        return now()
    current = datetime.now()
    try:
        clock = datetime.strptime(text.strip(), "%H:%M").time()
    except ValueError:
        fail(f"--at должен быть HH:MM, получено: {text!r}")
    day = date.fromisoformat(wellbeing_day(current))
    if clock < EVENING_CUTOFF:
        day += timedelta(days=1)
    moment = datetime.combine(day, clock)
    if moment > current:
        fail("--at в будущем.")
    return moment.isoformat(sep=" ", timespec="seconds")


def slip(
    words: Annotated[list[str], typer.Argument(help="Что чувствуешь, как есть, без оценок")],
    at: Annotated[
        str | None, typer.Option("--at", help="Когда это было сегодня, HH:MM (по умолчанию сейчас)")
    ] = None,
) -> None:
    """Срыв в момент: свободный текст эмоций (время — сейчас или --at HH:MM). Записи только
    добавляются. До 04:00 запись идёт на вчера."""
    text = " ".join(words).strip()
    if not text:
        fail("Текст пустой.")
    moment = parse_slip_time(at)
    values = {
        "date": wellbeing_day(datetime.fromisoformat(moment)),
        "logged_at": moment,
        "text": text,
    }
    conn = open_db()
    try:
        with conn:
            add_slip(conn, values)
    finally:
        conn.close()
    typer.echo("Срыв записан.")


def who5(
    q1: Annotated[int, typer.Argument(help="Утверждение 1, от 0 до 5")],
    q2: Annotated[int, typer.Argument(help="Утверждение 2, от 0 до 5")],
    q3: Annotated[int, typer.Argument(help="Утверждение 3, от 0 до 5")],
    q4: Annotated[int, typer.Argument(help="Утверждение 4, от 0 до 5")],
    q5: Annotated[int, typer.Argument(help="Утверждение 5, от 0 до 5")],
    text: Annotated[str | None, typer.Argument(help="Пояснение, как есть")] = None,
) -> None:
    """Опросник WHO-5 раз в 2 недели: пять ответов 0-5 (5 - всё время, 0 - никогда), балл 0-100
    (сумма × 4). Записи только добавляются. До 04:00 запись идёт на вчера."""
    items = [q1, q2, q3, q4, q5]
    check_scores(
        [(f"Утверждение {n}", value) for n, value in enumerate(items, 1)], ITEM_MIN, ITEM_MAX
    )
    moment = now()
    day = wellbeing_day(datetime.fromisoformat(moment))
    values = {
        "date": day,
        "logged_at": moment,
        **{f"q{n}": value for n, value in enumerate(items, 1)},
        "score": who5_score(items),
        "text": text,
    }
    conn = open_db()
    try:
        with conn:
            add_who5(conn, values)
        report = who5_report(conn, day)
    finally:
        conn.close()
    prev = ""
    if report["prev_score"] is not None:
        prev = f" (прошлый {report['prev_score']}, {report['delta']:+})"
    typer.echo(f"WHO-5: {report['score']} из 100{prev} - записано.")
    for signal in report["signals"]:
        typer.echo(f"Сигнал: {signal['kind']}")


@edit_app.command("weight")
def edit_weight_(
    weight_id: Annotated[int, typer.Argument(help="id записи (coach log weight)")],
    text: Annotated[str | None, typer.Argument(help="Новый вес, кг")] = None,
    at: Annotated[
        str | None, typer.Option("--at", help='Новое время: YYYY-MM-DD или "YYYY-MM-DD HH:MM"')
    ] = None,
) -> None:
    """Поправить вес и/или время записи."""
    if text is None and at is None:
        fail("Нужен новый вес или --at.")
    kg = parse_kg(text) if text is not None else None
    measured_at = parse_at(at)
    conn = open_db()
    try:
        with conn:
            done = edit_weight(conn, weight_id, kg, measured_at)
    finally:
        conn.close()
    if not done:
        fail(f"Записи веса {weight_id} нет или она удалена.")
    typer.echo(f"Запись веса {weight_id} исправлена.")


@edit_app.command("food")
def edit_food_(
    food_id: Annotated[int, typer.Argument(help="id записи (coach log food)")],
    text: Annotated[str | None, typer.Argument(help="Новый текст (КБЖУ сбросится)")] = None,
    at: Annotated[
        str | None, typer.Option("--at", help='Новое время: YYYY-MM-DD или "YYYY-MM-DD HH:MM"')
    ] = None,
) -> None:
    """Поправить текст и/или время еды. Новый текст сбрасывает КБЖУ (посчитает /coach-food)."""
    if text is None and at is None:
        fail("Нужен новый текст или --at.")
    if text is not None and not text.strip():
        fail("Текст пустой.")
    logged_at = parse_at(at)
    conn = open_db()
    try:
        with conn:
            done = edit_food(conn, food_id, text.strip() if text is not None else None, logged_at)
    finally:
        conn.close()
    if not done:
        fail(f"Записи еды {food_id} нет или она удалена.")
    typer.echo(f"Запись еды {food_id} исправлена.")


@delete_app.command("weight")
def delete_weight_(weight_id: Annotated[int, typer.Argument(help="id записи")]) -> None:
    """Удалить запись веса (пометка, строка остаётся в базе)."""
    conn = open_db()
    try:
        with conn:
            done = delete_weight(conn, weight_id, now())
    finally:
        conn.close()
    if not done:
        fail(f"Записи веса {weight_id} нет или она уже удалена.")
    typer.echo(f"Запись веса {weight_id} удалена.")


@delete_app.command("food")
def delete_food_(food_id: Annotated[int, typer.Argument(help="id записи")]) -> None:
    """Удалить запись еды (пометка, строка остаётся в базе)."""
    conn = open_db()
    try:
        with conn:
            lines = delete_eaten(conn, food_id, now())
    finally:
        conn.close()
    if lines is None:
        fail(f"Записи еды {food_id} нет или она уже удалена.")
    typer.echo("\n".join(lines))


def log_day(day: str | None) -> str:
    if day is None:
        return date.today().isoformat()
    return check_date(day)


@log_app.command("weight")
def log_weight(
    day: Annotated[
        str | None, typer.Option("--date", help="День, YYYY-MM-DD (по умолчанию сегодня)")
    ] = None,
) -> None:
    """Записи веса за день: id, время, кг."""
    day = log_day(day)
    conn = open_db()
    try:
        rows = list_weights(conn, day, day)
    finally:
        conn.close()
    if not rows:
        typer.echo("Записей нет.")
    for row in rows:
        typer.echo(f"{row['id']}  {row['measured_at']}  {row['weight_kg']} кг")


@log_app.command("focus")
def log_focus(
    day: Annotated[
        str | None, typer.Option("--date", help="День, YYYY-MM-DD (по умолчанию сегодня)")
    ] = None,
) -> None:
    """Дневные оценки за день: id, время, фокус/усталость/усилие, текст."""
    day = log_day(day)
    conn = open_db()
    try:
        rows = list_focus(conn, day, day)
    finally:
        conn.close()
    if not rows:
        typer.echo("Записей нет.")
    for row in rows:
        scores = f"{row['focus']}/{row['fatigue']}/{row['effort']}"
        typer.echo(f"{row['id']}  {row['logged_at']}  {scores}  {row['text'] or ''}".rstrip())


@log_app.command("slip")
def log_slip(
    day: Annotated[
        str | None, typer.Option("--date", help="День, YYYY-MM-DD (по умолчанию сегодня)")
    ] = None,
) -> None:
    """Срывы за день: id, время, текст."""
    day = log_day(day)
    conn = open_db()
    try:
        rows = list_slip(conn, day, day)
    finally:
        conn.close()
    if not rows:
        typer.echo("Записей нет.")
    for row in rows:
        text = " ".join(row["text"].split())
        typer.echo(f"{row['id']}  {row['logged_at']}  {text}")


@log_app.command("pvt")
def log_pvt(
    day: Annotated[
        str | None, typer.Option("--date", help="День, YYYY-MM-DD (по умолчанию сегодня)")
    ] = None,
) -> None:
    """Тесты реакции за день: id, время, медиана, среднее, медленные 10 %, скорость, провалы,
    устройство."""
    day = log_day(day)
    conn = open_db()
    try:
        rows = list_pvt(conn, day, day)
        tails = intake_tails(conn, rows)
    finally:
        conn.close()
    if not rows:
        typer.echo("Записей нет.")
    for row in rows:
        device = DEVICES[row["device"]]
        tail = tails[row["id"]]
        typer.echo(f"{row['id']}  {row['started_at']}  {format_summary(row)}, {device}{tail}")


@log_app.command("who5")
def log_who5(
    day: Annotated[
        str | None, typer.Option("--date", help="День, YYYY-MM-DD (по умолчанию сегодня)")
    ] = None,
) -> None:
    """Замеры WHO-5 за день: id, время, балл, пять ответов, текст."""
    day = log_day(day)
    conn = open_db()
    try:
        rows = list_who5(conn, day, day)
    finally:
        conn.close()
    if not rows:
        typer.echo("Записей нет.")
    for row in rows:
        answers = " ".join(str(row[f"q{n}"]) for n in range(1, ITEMS_COUNT + 1))
        head = f"{row['id']}  {row['logged_at']}  {row['score']}  {answers}"
        typer.echo(f"{head}  {row['text'] or ''}".rstrip())


@log_app.command("food")
def log_food(
    day: Annotated[
        str | None, typer.Option("--date", help="День, YYYY-MM-DD (по умолчанию сегодня)")
    ] = None,
) -> None:
    """Записи еды за день: id, время, текст, КБЖУ (если посчитано)."""
    day = log_day(day)
    conn = open_db()
    try:
        rows = list_food(conn, day, day)
    finally:
        conn.close()
    if not rows:
        typer.echo("Записей нет.")
    for row in rows:
        if row["kcal"] is None:
            nutrition = "КБЖУ не посчитано"
        else:
            nutrition = (
                f"{row['kcal']:g} ккал, Б {row['protein_g']:g} / Ж {row['fat_g']:g} "
                f"/ У {row['carbs_g']:g}"
            )
        typer.echo(f"{row['id']}  {row['logged_at']}  {row['text']}  [{nutrition}]")
