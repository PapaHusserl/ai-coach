"""Журналы: weight_log, food_log, wellbeing_log, sync_log."""

import sqlite3
from datetime import datetime, time, timedelta
from typing import Any

from ai_coach.store.db import fetch_all, fetch_one, insert, upsert

EVENING_CUTOFF = time(4, 0)  # чек-ин раньше этого времени относится к прошедшему вечеру
EVENING_CHECKIN_FROM = "22:00"  # запись самочувствия раньше этого времени вечер не закрывает
MIN_WEIGHT_KG = 20
MAX_WEIGHT_KG = 300


def add_weight(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: measured_at, weight_kg."""
    return insert(conn, "weight_log", values)


def list_weights(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Замеры с датой measured_at start..end включительно, по времени."""
    sql = (
        "SELECT * FROM weight_log WHERE substr(measured_at, 1, 10) BETWEEN ? AND ? "
        "AND deleted_at IS NULL ORDER BY measured_at, id"
    )
    return fetch_all(conn, sql, (start, end))


def add_food(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: logged_at, text (сырой текст; КБЖУ пусты до /coach-food)."""
    return insert(conn, "food_log", values)


def update_food(conn: sqlite3.Connection, food_id: int, values: dict[str, Any]) -> bool:
    """Запись КБЖУ (kcal, protein_g, fat_g, carbs_g) в запись, где оно ещё пусто.
    True — записано; False — записи нет, она удалена или КБЖУ уже посчитано."""
    sql = (
        "UPDATE food_log SET kcal = ?, protein_g = ?, fat_g = ?, carbs_g = ? "
        "WHERE id = ? AND kcal IS NULL AND deleted_at IS NULL"
    )
    args = (values["kcal"], values["protein_g"], values["fat_g"], values["carbs_g"], food_id)
    return conn.execute(sql, args).rowcount > 0


def add_food_groups(conn: sqlite3.Connection, food_id: int, groups: list[str]) -> bool:
    """Группы продуктов записи, если их ещё нет. True - записано; False - группы уже есть.
    Неизвестный ключ - sqlite3.IntegrityError (CHECK в миграции 0020)."""
    if conn.execute("SELECT 1 FROM food_group WHERE food_id = ?", (food_id,)).fetchone():
        return False
    conn.executemany(
        "INSERT INTO food_group (food_id, group_key) VALUES (?, ?)",
        [(food_id, key) for key in dict.fromkeys(groups)],
    )
    return True


def list_food_groups(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Группы живых записей с датой logged_at start..end включительно: food_id, day, group_key."""
    sql = (
        "SELECT g.food_id, substr(f.logged_at, 1, 10) AS day, g.group_key "
        "FROM food_group g JOIN food_log f ON f.id = g.food_id "
        "WHERE substr(f.logged_at, 1, 10) BETWEEN ? AND ? AND f.deleted_at IS NULL "
        "ORDER BY f.logged_at, g.food_id, g.group_key"
    )
    return fetch_all(conn, sql, (start, end))


def list_food(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Записи с датой logged_at start..end включительно, по времени."""
    sql = (
        "SELECT * FROM food_log WHERE substr(logged_at, 1, 10) BETWEEN ? AND ? "
        "AND deleted_at IS NULL ORDER BY logged_at, id"
    )
    return fetch_all(conn, sql, (start, end))


def list_food_without_groups(
    conn: sqlite3.Connection, start: str, end: str
) -> list[dict[str, Any]]:
    """Живые записи с КБЖУ и без групп продуктов, с датой logged_at start..end включительно,
    по времени."""
    sql = (
        "SELECT * FROM food_log f WHERE substr(f.logged_at, 1, 10) BETWEEN ? AND ? "
        "AND f.deleted_at IS NULL AND f.kcal IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM food_group g WHERE g.food_id = f.id) "
        "ORDER BY f.logged_at, f.id"
    )
    return fetch_all(conn, sql, (start, end))


def list_food_pending(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Записи без КБЖУ (kcal пуст), по времени."""
    sql = "SELECT * FROM food_log WHERE kcal IS NULL AND deleted_at IS NULL ORDER BY logged_at, id"
    return fetch_all(conn, sql, ())


def edit_weight(
    conn: sqlite3.Connection,
    weight_id: int,
    weight_kg: float | None = None,
    measured_at: str | None = None,
) -> bool:
    """Правка веса и/или времени замера (что не None). True - исправлено; False - записи нет
    или она удалена."""
    sql = (
        "UPDATE weight_log SET weight_kg = COALESCE(?, weight_kg), "
        "measured_at = COALESCE(?, measured_at) WHERE id = ? AND deleted_at IS NULL"
    )
    return conn.execute(sql, (weight_kg, measured_at, weight_id)).rowcount > 0


def delete_weight(conn: sqlite3.Connection, weight_id: int, deleted_at: str) -> bool:
    """Пометка удаления. True - удалена; False - записи нет или уже удалена."""
    sql = "UPDATE weight_log SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL"
    return conn.execute(sql, (deleted_at, weight_id)).rowcount > 0


def edit_food(
    conn: sqlite3.Connection,
    food_id: int,
    text: str | None = None,
    logged_at: str | None = None,
) -> bool:
    """Правка текста и/или времени записи еды (что не None). Новый текст сбрасывает КБЖУ в NULL
    и группы продуктов (посчитает /coach-food), одно время - не трогает. True - исправлено;
    False - записи нет или она удалена."""
    if (
        conn.execute(
            "SELECT 1 FROM food_log WHERE id = ? AND deleted_at IS NULL", (food_id,)
        ).fetchone()
        is None
    ):
        return False
    if text is not None:
        sql = (
            "UPDATE food_log SET text = ?, kcal = NULL, protein_g = NULL, fat_g = NULL, "
            "carbs_g = NULL WHERE id = ?"
        )
        conn.execute(sql, (text, food_id))
        conn.execute("DELETE FROM food_group WHERE food_id = ?", (food_id,))
    if logged_at is not None:
        conn.execute("UPDATE food_log SET logged_at = ? WHERE id = ?", (logged_at, food_id))
    return True


def delete_food(conn: sqlite3.Connection, food_id: int, deleted_at: str) -> bool:
    """Пометка удаления. True - удалена; False - записи нет или уже удалена."""
    sql = "UPDATE food_log SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL"
    return conn.execute(sql, (deleted_at, food_id)).rowcount > 0


def wellbeing_day(moment: datetime) -> str:
    """День самочувствия: вчера, если сейчас раньше EVENING_CUTOFF, иначе сегодня."""
    day = moment.date()
    if moment.time() < EVENING_CUTOFF:
        day -= timedelta(days=1)
    return day.isoformat()


def add_wellbeing(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: date, logged_at, score (1-5), text (может быть пуст); необязательно mood и stress
    (1-5, вечерний чек-ин), fatigue, irritability, work_thoughts, hindrance, valuable (1-5) и
    flow (0/1) оттуда же. Только добавление."""
    return insert(conn, "wellbeing_log", values)


def list_wellbeing(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Записи с датой date start..end включительно, по времени (последняя за день — основная)."""
    sql = "SELECT * FROM wellbeing_log WHERE date BETWEEN ? AND ? ORDER BY logged_at, id"
    return fetch_all(conn, sql, (start, end))


def first_wellbeing_day(conn: sqlite3.Connection) -> str | None:
    """Дата первой отметки самочувствия; отметок нет - None."""
    row = fetch_one(conn, "SELECT MIN(date) AS day FROM wellbeing_log", ())
    return row["day"] if row else None


def add_focus(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: date, logged_at, focus, fatigue, effort (1-5), text (может быть пуст).
    Только добавление."""
    return insert(conn, "focus_log", values)


def list_focus(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Дневные оценки с датой date start..end включительно, по времени."""
    sql = "SELECT * FROM focus_log WHERE date BETWEEN ? AND ? ORDER BY logged_at, id"
    return fetch_all(conn, sql, (start, end))


def add_slip(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: date, logged_at, text (не пуст). Только добавление."""
    return insert(conn, "slip_log", values)


def list_slip(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Срывы с датой date start..end включительно, по времени."""
    sql = "SELECT * FROM slip_log WHERE date BETWEEN ? AND ? ORDER BY logged_at, id"
    return fetch_all(conn, sql, (start, end))


def add_pvt(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: date, started_at, duration_s, trials, false_starts, lapses, mean_rt_ms,
    median_rt_ms, slow10_ms, speed (могут быть None), rts (JSON); device (terminal, phone, browser;
    нет - terminal), intake_id (может не быть). Только добавление."""
    return insert(conn, "pvt_log", values)


def find_pvt(conn: sqlite3.Connection, device: str, rts: str) -> dict[str, Any] | None:
    """Тест реакции с тем же устройством и сырым списком проб (повтор отправки) или None."""
    rows = fetch_all(conn, "SELECT * FROM pvt_log WHERE device = ? AND rts = ?", (device, rts))
    return rows[0] if rows else None


def list_pvt(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Тесты реакции с датой date start..end включительно, по времени."""
    sql = "SELECT * FROM pvt_log WHERE date BETWEEN ? AND ? ORDER BY started_at, id"
    return fetch_all(conn, sql, (start, end))


def add_who5(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: date, logged_at, q1..q5 (0-5), score (сумма × 4), text (может быть пуст).
    Только добавление."""
    return insert(conn, "who5_log", values)


def list_who5(conn: sqlite3.Connection, start: str, end: str) -> list[dict[str, Any]]:
    """Замеры WHO-5 с датой date start..end включительно, по времени."""
    sql = "SELECT * FROM who5_log WHERE date BETWEEN ? AND ? ORDER BY logged_at, id"
    return fetch_all(conn, sql, (start, end))


def last_who5(conn: sqlite3.Connection, day: str, n: int = 2) -> list[dict[str, Any]]:
    """Последние n замеров WHO-5 с датой не позже day, новые первыми."""
    sql = (
        "SELECT * FROM who5_log WHERE date <= ? ORDER BY date DESC, logged_at DESC, id DESC LIMIT ?"
    )
    return fetch_all(conn, sql, (day, n))


def evening_done(conn: sqlite3.Connection, day: str) -> bool:
    """Вечерний чек-ин за день сделан: запись самочувствия с настроением или стрессом, сделанная
    не раньше EVENING_CHECKIN_FROM своего дня, командой (нет пункта) или анкетой вечера пункта."""
    sql = (
        "SELECT COUNT(*) AS n FROM wellbeing_log w "
        "LEFT JOIN coach_events e ON e.id = w.event_id "
        "WHERE w.date = ? AND (w.mood IS NOT NULL OR w.stress IS NOT NULL) "
        "AND w.logged_at >= w.date || ' ' || ? "
        "AND (w.event_id IS NULL OR "
        "(e.kind = 'checkin' AND COALESCE(e.survey, 'evening') = 'evening'))"
    )
    row = fetch_one(conn, sql, (day, EVENING_CHECKIN_FROM))
    return bool(row and row["n"])


def mark_covid(conn: sqlite3.Connection, day: str, marked_at: str) -> None:
    """Отметить COVID за день (повтор обновляет время отметки)."""
    upsert(conn, "covid_marks", ["date"], {"date": day, "marked_at": marked_at})


def unmark_covid(conn: sqlite3.Connection, day: str) -> bool:
    """Снять отметку за день (другие дни не трогает). False - отметки нет."""
    return conn.execute("DELETE FROM covid_marks WHERE date = ?", (day,)).rowcount > 0


def list_covid_marks(conn: sqlite3.Connection, start: str, end: str) -> list[str]:
    """Даты отметок COVID start..end включительно, по возрастанию."""
    sql = "SELECT date FROM covid_marks WHERE date BETWEEN ? AND ? ORDER BY date"
    return [row["date"] for row in fetch_all(conn, sql, (start, end))]


def add_sync_log(conn: sqlite3.Connection, values: dict[str, Any]) -> int:
    """values: started_at, kind (sync/import), status, finished_at, message."""
    return insert(conn, "sync_log", values)


def last_sync_log(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """Последняя запись sync_log (по id), кроме погоды и Kp ('weather', 'weather_archive', 'kp')."""
    sql = (
        "SELECT * FROM sync_log WHERE kind NOT IN ('weather', 'weather_archive', 'kp') "
        "ORDER BY id DESC LIMIT 1"
    )
    return fetch_one(conn, sql, ())


def sync_runs_on(conn: sqlite3.Connection, day: str) -> int:
    """Сколько запусков sync (любой статус) начато в указанный день."""
    sql = "SELECT COUNT(*) AS n FROM sync_log WHERE kind = 'sync' AND substr(started_at, 1, 10) = ?"
    row = fetch_one(conn, sql, (day,))
    return row["n"] if row else 0
