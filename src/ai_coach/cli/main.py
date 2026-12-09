"""Команды `coach`: sync (Garmin и нагрузка), screen (экран), claude (Claude Code), import,
approve, push, cancel, link, status, weight, food, feel, profile, goal, pantry, shop, meal, recipe,
practice, habit, protocol, supplement, med, event, log, edit, delete."""

import sqlite3
from datetime import date, datetime, timedelta
from getpass import getpass
from pathlib import Path
from typing import Annotated

import typer

from ai_coach.agenda.day_float import float_day, float_lines
from ai_coach.cli.agenda import event_app
from ai_coach.cli.covid import covid
from ai_coach.cli.day_off import off_app
from ai_coach.cli.decide import decide_app
from ai_coach.cli.habits import habit_app
from ai_coach.cli.journal import (
    check_scores,
    delete_app,
    edit_app,
    focus,
    food,
    log_app,
    slip,
    weight,
    who5,
)
from ai_coach.cli.meds import med_app
from ai_coach.cli.pantry import meal_app, pantry_app, shop
from ai_coach.cli.practices import practice_app
from ai_coach.cli.profile import goal_app, profile_app
from ai_coach.cli.pvt import pvt
from ai_coach.cli.recipes import recipe_app
from ai_coach.cli.report import report_app
from ai_coach.cli.review import review_app
from ai_coach.cli.sport_nutrition import protocol_app, supplement_app
from ai_coach.cli.status import status
from ai_coach.cli.supplement_log import supplement_log, supplement_take, supplement_untake
from ai_coach.cli.todo import todo_app
from ai_coach.cli.wake import wake
from ai_coach.cli.web import web
from ai_coach.garmin import (
    TOKEN_NAME,
    GarminAuthError,
    GarminError,
    full_login,
    load_client,
    token_dir,
)
from ai_coach.plan import (
    PlanError,
    approve,
    cancel,
    cancellable,
    garmin_json,
    has_old,
    pushable,
    remove_old,
    send,
)
from ai_coach.store.db import open_db
from ai_coach.store.journal import add_wellbeing, wellbeing_day
from ai_coach.store.plans import get_planned_workout
from ai_coach.store.workload import upsert_counter
from ai_coach.sync import FitImportError, import_export, import_fit, summary
from ai_coach.sync import sync as run_sync
from ai_coach.sync import sync_kp as run_kp
from ai_coach.sync import sync_weather as run_weather
from ai_coach.sync import sync_workload as run_workload
from ai_coach.web.plan import default_writer
from ai_coach.workload import (
    AwReader,
    ClaudeError,
    ScreenError,
    WorkloadConfigError,
    load_config,
    read_claude,
    read_screen,
)
from ai_coach.workouts import describe_workout, workout_link_url

app = typer.Typer(help="Личный ИИ-тренер на данных Garmin", no_args_is_help=True)
app.add_typer(profile_app, name="profile")
app.add_typer(goal_app, name="goal")
app.add_typer(edit_app, name="edit")
app.add_typer(delete_app, name="delete")
app.add_typer(log_app, name="log")
app.command()(weight)
app.command()(food)
app.command()(focus)
app.command()(slip)
app.command()(pvt)
app.command()(wake)
app.command()(who5)
app.command()(covid)
app.command("web")(web)
app.add_typer(pantry_app, name="pantry")
app.add_typer(meal_app, name="meal")
app.add_typer(recipe_app, name="recipe")
app.add_typer(practice_app, name="practice")
app.add_typer(habit_app, name="habit")
app.add_typer(review_app, name="review")
app.add_typer(decide_app, name="decide")
app.add_typer(report_app, name="report")
app.add_typer(off_app, name="off")
app.add_typer(event_app, name="event")
app.add_typer(todo_app, name="todo")
app.add_typer(protocol_app, name="protocol")
app.add_typer(supplement_app, name="supplement")
supplement_app.command("take")(supplement_take)
supplement_app.command("log")(supplement_log)
supplement_app.command("untake")(supplement_untake)
app.add_typer(med_app, name="med")
app.command()(shop)

ZIP_WITH_ID = "--id не нужен для zip-экспорта: id активностей берутся из архива."
MAX_HOURS = 24


def fail(message: str) -> None:
    typer.echo(message, err=True)
    raise typer.Exit(1)


def now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


@app.command()
def login() -> None:
    """Полный логин Garmin (пароль через getpass). Запускать в обычном терминале."""
    try:
        if (token_dir() / TOKEN_NAME).exists():
            try:
                load_client()
            except GarminAuthError:
                typer.echo("Токены протухли, нужен полный логин.")
            else:
                typer.echo("Токены найдены и работают, пароль не нужен.")
                return
        email = getpass("Garmin email (ввод скрыт): ")
        password = getpass("Garmin пароль (ввод скрыт): ")
        full_login(email, password, lambda: getpass("Код MFA: "))
    except GarminError as e:
        fail(str(e))
    typer.echo(f"Логин прошёл, токены: {token_dir() / TOKEN_NAME}")


def _float_plan(conn: sqlite3.Connection) -> None:
    """Старт дня и сдвиг плана (Н55); сбой синк не валит - текст в stderr."""
    try:
        lines = float_lines(float_day(conn, datetime.now(), default_writer))
    except Exception as e:  # noqa: BLE001 - сдвиг не должен ронять синк (plan-n55.md, п. 9)
        typer.echo(f"План дня не сдвинут: {e}", err=True)
        return
    for line in lines:
        typer.echo(line)


@app.command()
def sync(
    days: Annotated[int, typer.Option(help="За сколько последних дней")] = 7,
    calendar: Annotated[
        bool, typer.Option("--calendar", help="Только нагрузка (календарь, туду, груминг, экран)")
    ] = False,
) -> None:
    """Загрузить метрики, активности и подходы силовой из Garmin и нагрузку (календарь, туду,
    груминг) в базу. Ошибка Garmin нагрузку не прерывает, код выхода остаётся 1. С --calendar
    Garmin пропускается."""
    conn = open_db()
    failed = False
    try:
        try:
            if not calendar:
                client = load_client()
                typer.echo(run_sync(conn, client, days, pause=0.5))
        except GarminError as e:
            typer.echo(str(e), err=True)
            failed = True
        typer.echo(run_workload(conn, days))
        if not calendar and not failed:  # старт дня - удачный синк Garmin; встречи уже свежие
            _float_plan(conn)
        typer.echo(run_weather(conn))
        run_kp(conn)
    finally:
        conn.close()
    if failed:
        raise typer.Exit(1)


@app.command("import")
def import_(
    path: Annotated[Path, typer.Argument(help="FIT активности или zip-экспорт Garmin")],
    activity_id: Annotated[
        int | None, typer.Option("--id", help="id активности, если его нет в имени файла")
    ] = None,
) -> None:
    """Импортировать FIT активности или zip-экспорт Garmin (без сети)."""
    is_zip = path.suffix.lower() == ".zip"
    if is_zip and activity_id is not None:
        fail(ZIP_WITH_ID)
    if not path.is_file():
        fail(f"Файл не найден: {path}")
    conn = open_db()
    try:
        if is_zip:
            typer.echo(summary(import_export(conn, path)))
        else:
            typer.echo(import_fit(conn, path, activity_id))
    except FitImportError as e:
        fail(str(e))
    finally:
        conn.close()


@app.command("approve")
def approve_(workout_id: Annotated[int, typer.Argument(help="id тренировки")]) -> None:
    """Утвердить черновик тренировки (draft -> approved)."""
    conn = open_db()
    try:
        approve(conn, workout_id)
        conn.commit()
        typer.echo(f"Тренировка {workout_id} утверждена.")
    except PlanError as e:
        fail(str(e))
    finally:
        conn.close()


@app.command()
def link(
    workout_id: Annotated[int, typer.Argument(help="id тренировки")],
    time: Annotated[str | None, typer.Option("--time", help="Время, HH:MM")] = None,
) -> None:
    """Ссылка на страницу-плеер с тренировкой (для телефона без часов)."""
    conn = open_db()
    try:
        row = get_planned_workout(conn, workout_id)
        typer.echo(workout_link_url(row, workout_id, time)["url"])
    except ValueError as e:
        fail(str(e))
    finally:
        conn.close()


@app.command()
def push(
    workout_id: Annotated[int, typer.Argument(help="id тренировки")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Без вопросов y/N")] = False,
) -> None:
    """Отправить утверждённую тренировку в Garmin и запланировать на дату (спросит y/N,
    --yes — без вопросов). Повторный push заменяет только свою прежнюю копию — после
    отдельного y/N; --yes пропускает и его."""
    conn = open_db()
    try:
        row = pushable(conn, workout_id)
        typer.echo(f"Дата: {row['date']}")
        typer.echo(describe_workout(garmin_json(row)))
        if not yes and not typer.confirm("Отправить в Garmin?", default=False):
            typer.echo("Ничего не отправлено.")
            return
        client = load_client()
        if has_old(row):
            typer.echo(
                "В Garmin уже есть эта тренировка, после отправки новой её снимут с календаря "
                "и удалят: "
                f"workoutId={row['garmin_workout_id']}, scheduleId={row['garmin_schedule_id']}"
            )
            if not yes and not typer.confirm("Отправить новую и удалить старую?", default=False):
                typer.echo("Ничего не отправлено и не удалено.")
                return
        send(conn, client, row)
        conn.commit()
        if has_old(row):
            remove_old(client, row["garmin_workout_id"], row["garmin_schedule_id"])
        typer.echo("Отправлено. Синхронизируй часы.")
    except (PlanError, GarminError) as e:
        fail(str(e))
    finally:
        conn.close()


SYNC_TAIL = {False: ".", True: " и удалена из Garmin. Синхронизируй часы."}


@app.command("cancel")
def cancel_(
    workout_id: Annotated[int, typer.Argument(help="id тренировки")],
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Без вопроса y/N")] = False,
) -> None:
    """Отменить тренировку (draft, approved или pushed). Отправленную после y/N (--yes —
    без вопроса) снимает с календаря Garmin и удаляет из Garmin."""
    conn = open_db()
    try:
        row = cancellable(conn, workout_id)
        typer.echo(f"{row['date']}  {row['sport']}  {row['name']}  [{row['status']}]")
        in_garmin = has_old(row)
        if in_garmin:
            typer.echo(
                "В Garmin: "
                f"workoutId={row['garmin_workout_id']}, scheduleId={row['garmin_schedule_id']}; "
                "после отмены её снимут с календаря и удалят"
            )
            if not yes and not typer.confirm("Отменить и удалить из Garmin?", default=False):
                typer.echo("Ничего не отменено.")
                return
            remove_old(load_client(), row["garmin_workout_id"], row["garmin_schedule_id"])
        cancel(conn, workout_id)
        conn.commit()
        typer.echo(f"Тренировка {workout_id} отменена{SYNC_TAIL[in_garmin]}")
    except (PlanError, GarminError) as e:
        fail(str(e))
    finally:
        conn.close()


app.command()(status)


def parse_hours(kind: str, text: str) -> float:
    """Часы дня из текста (запятая как точка), от 0 до MAX_HOURS; иначе ошибка и выход."""
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        value = -1
    if not 0 <= value <= MAX_HOURS:
        fail(f"Часы ({kind}) должны быть числом от 0 до {MAX_HOURS}.")
    return value


@app.command()
def feel(
    score: Annotated[int, typer.Argument(help="Самочувствие от 1 до 5")],
    text: Annotated[str | None, typer.Argument(help="Пояснение, как есть")] = None,
    mood: Annotated[int | None, typer.Option(help="Настроение от 1 до 5")] = None,
    stress: Annotated[int | None, typer.Option(help="Стресс от 1 до 5")] = None,
    fatigue: Annotated[int | None, typer.Option(help="Усталость за день от 1 до 5")] = None,
    irritability: Annotated[int | None, typer.Option(help="Раздражительность от 1 до 5")] = None,
    work: Annotated[str | None, typer.Option(help="Часы работы за день")] = None,
    hobby: Annotated[str | None, typer.Option(help="Часы хобби за день")] = None,
    rest: Annotated[str | None, typer.Option(help="Часы отдыха за день")] = None,
    thoughts: Annotated[int | None, typer.Option(help="Мысли о работе вечером, 1-5")] = None,
    flow: Annotated[bool | None, typer.Option(help="Был отрезок полного погружения")] = None,
    hindrance: Annotated[int | None, typer.Option(help="Сколько дня ушло на помехи, 1-5")] = None,
    valuable: Annotated[
        int | None, typer.Option(help="Сколько сделанного было ценным, 1-5")
    ] = None,
) -> None:
    """Записать самочувствие (время — сейчас), вечером ещё настроение, стресс, часы за день,
    мысли о работе, погружение, помехи и ценность дня. Записи самочувствия только добавляются;
    часы за день перезаписываются. До 04:00 запись и часы идут на вчера."""
    scores = (
        ("Оценка", score),
        ("Настроение", mood),
        ("Стресс", stress),
        ("Усталость", fatigue),
        ("Раздражительность", irritability),
        ("Мысли о работе", thoughts),
        ("Помехи", hindrance),
        ("Ценность", valuable),
    )
    check_scores(scores)
    hours = {"work_hours": work, "hobby_hours": hobby, "rest_hours": rest}
    given = {kind: parse_hours(kind, value) for kind, value in hours.items() if value is not None}
    moment = now()
    day = wellbeing_day(datetime.fromisoformat(moment))
    values = {
        "date": day,
        "logged_at": moment,
        "score": score,
        "text": text,
        "mood": mood,
        "stress": stress,
        "fatigue": fatigue,
        "irritability": irritability,
        "work_thoughts": thoughts,
        "hindrance": hindrance,
        "valuable": valuable,
        "flow": None if flow is None else int(flow),
    }
    conn = open_db()
    try:
        with conn:
            add_wellbeing(conn, values)
            for kind, value in given.items():
                counter = {"date": day, "kind": kind, "value": value}
                upsert_counter(conn, {**counter, "source": "manual", "synced_at": moment})
    finally:
        conn.close()
    typer.echo(f"Самочувствие {score} записано.")


SCREEN_LABELS = (
    ("screen_work_hours", "работа"),
    ("screen_hobby_hours", "хобби"),
    ("screen_browser_hours", "браузер"),
    ("screen_evening_hours", "вечер"),
    ("screen_work_evening_hours", "работа вечером"),
    ("screen_challenge_hours", "вызов"),
    ("screen_hindrance_hours", "помехи"),
)


@app.command()
def screen(
    days: Annotated[int, typer.Option(min=1, help="За сколько последних дней")] = 1,
) -> None:
    """Прочитать экранное время из ActivityWatch в базу (только экран, не sync) и напечатать
    часы по категориям за день самочувствия (до 04:00 — вчера). Нет [screen] в конфиге или
    ActivityWatch не отвечает — одна строка и код 1."""
    try:
        config = load_config()
    except WorkloadConfigError as e:
        fail(str(e))
        return
    if config.screen is None:
        fail("Экран не настроен: нет секции [screen] в конфиге нагрузки.")
        return
    moment = now()
    day = wellbeing_day(datetime.fromisoformat(moment))
    first = date.fromisoformat(day) - timedelta(days=days - 1)
    try:
        rows, _ = read_screen(
            AwReader(config.screen), config.screen, first, date.fromisoformat(day)
        )
    except ScreenError as e:
        fail(f"Экран: {e}")
        return
    conn = open_db()
    try:
        with conn:
            for row in rows:
                upsert_counter(conn, {**row, "synced_at": moment})
    finally:
        conn.close()
    hours = {r["kind"]: r["value"] for r in rows if r["date"] == day}
    if not hours:
        typer.echo(f"Экран {day}: событий окон нет.")
        return
    parts = [f"{label} {hours[kind]} ч" for kind, label in SCREEN_LABELS if kind in hours]
    typer.echo(f"Экран {day}: {', '.join(parts)}.")


CLAUDE_LABELS = (
    ("claude_decisions", "решений"),
    ("claude_repos", "репо"),
    ("claude_switches", "переключений"),
)


@app.command()
def claude(
    days: Annotated[int, typer.Option(min=1, help="За сколько последних дней")] = 1,
) -> None:
    """Прочитать транскрипты Claude Code в базу (только Claude, не sync) и напечатать числа за
    день самочувствия (до 04:00 — вчера): реплики, вопросы-решения, репо, переключения; имена
    каталогов не печатаются. Нет каталога транскриптов — одна строка, код 0."""
    try:
        config = load_config()
    except WorkloadConfigError as e:
        fail(str(e))
        return
    moment = now()
    day = wellbeing_day(datetime.fromisoformat(moment))
    first = date.fromisoformat(day) - timedelta(days=days - 1)
    try:
        rows = read_claude(config.claude_projects_path, first, date.fromisoformat(day))
    except ClaudeError as e:
        fail(f"Claude: {e}")
        return
    if not rows:
        typer.echo(f"Claude {day}: транскриптов нет.")
        return
    conn = open_db()
    try:
        with conn:
            for row in rows:
                upsert_counter(conn, {**row, "synced_at": moment})
    finally:
        conn.close()
    values = {r["kind"]: r["value"] for r in rows if r["date"] == day}
    tail = ", ".join(f"{label} {values[kind]}" for kind, label in CLAUDE_LABELS)
    prompts = f"реплик {values['claude_prompts']} (вечером {values['claude_prompts_evening']})"
    typer.echo(f"Claude {day}: {prompts}, {tail}.")
