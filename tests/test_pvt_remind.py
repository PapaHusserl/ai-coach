"""Шаг П21е: напоминания о тесте реакции (pending) и связь теста с приёмом (link_intake).
Числа и названия курсов выдуманные."""

import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from ai_coach import pvt
from ai_coach.store.intake import log_intake
from ai_coach.store.journal import add_pvt
from ai_coach.store.meds import add_med
from ai_coach.store.wake import set_wake

DAY = "2026-12-10"
WOKE = f"{DAY} 08:00:00"
WOKE_DT = datetime.fromisoformat(WOKE)
PATH = "/?pvt=1"
TEXT_FIRST = "Пора пройти тест реакции."
TEXT_SECOND = "Тест реакции ещё не пройден."
TEXT_MED = "Пора пройти тест реакции после приёма."


def after_wake(minutes: float) -> datetime:
    return WOKE_DT + timedelta(minutes=minutes)


def wake(conn: sqlite3.Connection, at: str = WOKE) -> None:
    set_wake(conn, at[:10], at, at)


def course(conn: sqlite3.Connection, name: str = "магний", pvt_after: int | None = 60) -> int:
    values: dict[str, Any] = {
        "name": name,
        "kind": "vitamin",
        "dose": 25,
        "unit": "mcg",
        "schedule": "daily",
        "start_date": "2026-10-01",
        "created_at": "2026-10-01 08:00:00",
        "pvt_after_min": pvt_after,
    }
    return add_med(conn, values)


def intake(conn: sqlite3.Connection, course_id: int, taken_at: str) -> int:
    values = {"item_id": course_id, "date": taken_at[:10], "taken_at": taken_at}
    return log_intake(conn, values, kind="med")


def mark_deleted(conn: sqlite3.Connection, table: str, row_id: int) -> None:
    conn.execute(f"UPDATE {table} SET deleted_at = '2026-12-10 09:00:00' WHERE id = ?", (row_id,))


def done_test(conn: sqlite3.Connection, started_at: str, intake_id: int | None = None) -> int:
    values: dict[str, Any] = {
        "date": started_at[:10],
        "started_at": started_at,
        "duration_s": pvt.DURATION_S,
        **pvt.summarize([250, 300]),
        "rts": "[250, 300]",
        "device": "phone",
    }
    if intake_id is not None:
        values["intake_id"] = intake_id
    return add_pvt(conn, values)


def keys(conn: sqlite3.Connection, now: datetime) -> list[str]:
    from ai_coach.pvt_remind import pending

    return [r["key"] for r in pending(conn, now)]


# --- подъём ---


def test_no_wake_no_reminders(conn: sqlite3.Connection) -> None:
    assert keys(conn, after_wake(45)) == []


def test_wake_before_first_window_is_silent(conn: sqlite3.Connection) -> None:
    wake(conn)
    assert keys(conn, after_wake(30) - timedelta(seconds=1)) == []


def test_wake_first_window_opens_exactly_at_30(conn: sqlite3.Connection) -> None:
    from ai_coach.pvt_remind import pending

    wake(conn)
    assert pending(conn, after_wake(30)) == [
        {"key": f"wake-{DAY}-1", "text": TEXT_FIRST, "path": PATH}
    ]


def test_wake_first_window_lasts_until_60(conn: sqlite3.Connection) -> None:
    wake(conn)
    assert keys(conn, after_wake(60) - timedelta(seconds=1)) == [f"wake-{DAY}-1"]


def test_wake_second_window_opens_exactly_at_60(conn: sqlite3.Connection) -> None:
    from ai_coach.pvt_remind import pending

    wake(conn)
    assert pending(conn, after_wake(60)) == [
        {"key": f"wake-{DAY}-2", "text": TEXT_SECOND, "path": PATH}
    ]


def test_wake_second_window_lasts_until_120(conn: sqlite3.Connection) -> None:
    wake(conn)
    assert keys(conn, after_wake(120) - timedelta(seconds=1)) == [f"wake-{DAY}-2"]


def test_wake_window_closed_at_120(conn: sqlite3.Connection) -> None:
    wake(conn)
    assert keys(conn, after_wake(120)) == []


def test_wake_yesterday_is_still_reminded(conn: sqlite3.Connection) -> None:
    wake(conn, "2026-12-09 23:30:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 00:05:00")) == ["wake-2026-12-09-1"]


def test_test_after_wake_silences_first_window(conn: sqlite3.Connection) -> None:
    wake(conn)
    done_test(conn, f"{DAY} 08:35:00")
    assert keys(conn, after_wake(40)) == []


def test_test_after_wake_silences_second_window(conn: sqlite3.Connection) -> None:
    wake(conn)
    done_test(conn, f"{DAY} 08:35:00")
    assert keys(conn, after_wake(70)) == []


def test_test_exactly_at_wake_silences(conn: sqlite3.Connection) -> None:
    wake(conn)
    done_test(conn, WOKE)
    assert keys(conn, after_wake(40)) == []


def test_test_before_wake_does_not_silence(conn: sqlite3.Connection) -> None:
    wake(conn)
    done_test(conn, f"{DAY} 07:59:59")
    assert keys(conn, after_wake(40)) == [f"wake-{DAY}-1"]


# --- приём ---


def test_med_window_opens_exactly_at_due(conn: sqlite3.Connection) -> None:
    from ai_coach.pvt_remind import pending

    intake_id = intake(conn, course(conn, pvt_after=45), f"{DAY} 10:00:00")
    assert pending(conn, datetime.fromisoformat(f"{DAY} 10:45:00")) == [
        {"key": f"med-{intake_id}", "text": TEXT_MED, "path": PATH}
    ]


def test_med_before_due_is_silent(conn: sqlite3.Connection) -> None:
    intake(conn, course(conn, pvt_after=45), f"{DAY} 10:00:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 10:44:59")) == []


def test_med_window_lasts_until_due_plus_60(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=45), f"{DAY} 10:00:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 11:44:59")) == [f"med-{intake_id}"]


def test_med_window_closed_at_due_plus_60(conn: sqlite3.Connection) -> None:
    intake(conn, course(conn, pvt_after=45), f"{DAY} 10:00:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 11:45:00")) == []


def test_med_deleted_intake_is_silent(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=45), f"{DAY} 10:00:00")
    mark_deleted(conn, "intake_log", intake_id)
    assert keys(conn, datetime.fromisoformat(f"{DAY} 10:50:00")) == []


def test_med_course_without_mark_is_silent(conn: sqlite3.Connection) -> None:
    intake(conn, course(conn, pvt_after=None), f"{DAY} 10:00:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 10:50:00")) == []


def test_med_deleted_course_is_silent(conn: sqlite3.Connection) -> None:
    course_id = course(conn, pvt_after=45)
    intake(conn, course_id, f"{DAY} 10:00:00")
    mark_deleted(conn, "med_course", course_id)
    assert keys(conn, datetime.fromisoformat(f"{DAY} 10:50:00")) == []


def test_med_linked_test_silences(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=45), f"{DAY} 10:00:00")
    done_test(conn, f"{DAY} 10:47:00", intake_id)
    assert keys(conn, datetime.fromisoformat(f"{DAY} 10:50:00")) == []


def test_med_unlinked_test_does_not_silence(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=45), f"{DAY} 10:00:00")
    done_test(conn, f"{DAY} 10:47:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 10:50:00")) == [f"med-{intake_id}"]


def test_med_supplement_intake_is_silent(conn: sqlite3.Connection) -> None:
    course_id = course(conn, pvt_after=45)
    conn.execute(
        "INSERT INTO intake_log (kind, item_id, date, taken_at) VALUES ('supplement', ?, ?, ?)",
        (course_id, DAY, f"{DAY} 10:00:00"),
    )
    assert keys(conn, datetime.fromisoformat(f"{DAY} 10:50:00")) == []


# --- порядок и тексты ---


def test_wake_rows_come_before_med_rows_and_meds_by_id(conn: sqlite3.Connection) -> None:
    wake(conn, f"{DAY} 10:00:00")
    first = intake(conn, course(conn, "магний", 30), f"{DAY} 10:10:00")
    second = intake(conn, course(conn, "цинк", 30), f"{DAY} 10:05:00")
    now = datetime.fromisoformat(f"{DAY} 10:45:00")
    assert keys(conn, now) == [f"wake-{DAY}-1", f"med-{first}", f"med-{second}"]


def test_texts_have_no_digits_and_no_course_name(conn: sqlite3.Connection) -> None:
    from ai_coach.pvt_remind import pending

    wake(conn, f"{DAY} 10:00:00")
    intake(conn, course(conn, "магний", 30), f"{DAY} 10:10:00")
    rows = pending(conn, datetime.fromisoformat(f"{DAY} 10:45:00"))
    assert len(rows) == 2
    for row in rows:
        assert not re.search(r"\d", row["text"])
        assert "магний" not in row["text"]


def test_second_wake_text_has_no_digits(conn: sqlite3.Connection) -> None:
    from ai_coach.pvt_remind import pending

    wake(conn)
    (row,) = pending(conn, after_wake(70))
    assert not re.search(r"\d", row["text"])


# --- link_intake ---


def link(conn: sqlite3.Connection, started_at: str) -> int | None:
    from ai_coach.pvt_remind import link_intake

    return link_intake(conn, started_at)


def test_link_no_intake_is_none(conn: sqlite3.Connection) -> None:
    assert link(conn, f"{DAY} 11:00:00") is None


def test_link_finds_intake_whose_due_is_near(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=60), f"{DAY} 10:00:00")
    assert link(conn, f"{DAY} 11:00:00") == intake_id


def test_link_border_60_minutes_before_test_is_included(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=60), f"{DAY} 10:00:00")  # due 11:00
    assert link(conn, f"{DAY} 12:00:00") == intake_id


def test_link_due_over_60_minutes_before_test_is_none(conn: sqlite3.Connection) -> None:
    intake(conn, course(conn, pvt_after=60), f"{DAY} 10:00:00")
    assert link(conn, f"{DAY} 12:00:01") is None


def test_link_border_10_minutes_after_test_is_included(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=60), f"{DAY} 10:00:00")  # due 11:00
    assert link(conn, f"{DAY} 10:50:00") == intake_id


def test_link_due_over_10_minutes_after_test_is_none(conn: sqlite3.Connection) -> None:
    intake(conn, course(conn, pvt_after=60), f"{DAY} 10:00:00")
    assert link(conn, f"{DAY} 10:49:59") is None


def test_link_skips_already_linked_intake(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=60), f"{DAY} 10:00:00")
    done_test(conn, f"{DAY} 11:00:00", intake_id)
    assert link(conn, f"{DAY} 11:05:00") is None


def test_link_prefers_later_taken_at(conn: sqlite3.Connection) -> None:
    c = course(conn, pvt_after=60)
    intake(conn, c, f"{DAY} 10:05:00")
    later = intake(conn, c, f"{DAY} 10:20:00")
    assert link(conn, f"{DAY} 11:30:00") == later


def test_link_equal_taken_at_takes_bigger_id(conn: sqlite3.Connection) -> None:
    first = intake(conn, course(conn, "магний", 60), f"{DAY} 10:00:00")
    second = intake(conn, course(conn, "цинк", 60), f"{DAY} 10:00:00")
    assert second > first
    assert link(conn, f"{DAY} 11:00:00") == second


def test_link_skips_deleted_intake(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=60), f"{DAY} 10:00:00")
    mark_deleted(conn, "intake_log", intake_id)
    assert link(conn, f"{DAY} 11:00:00") is None


def test_link_skips_course_without_mark(conn: sqlite3.Connection) -> None:
    intake(conn, course(conn, pvt_after=None), f"{DAY} 10:00:00")
    assert link(conn, f"{DAY} 11:00:00") is None


def test_link_skips_deleted_course(conn: sqlite3.Connection) -> None:
    course_id = course(conn, pvt_after=60)
    intake(conn, course_id, f"{DAY} 10:00:00")
    mark_deleted(conn, "med_course", course_id)
    assert link(conn, f"{DAY} 11:00:00") is None


def test_link_uses_course_n_for_due(conn: sqlite3.Connection) -> None:
    """Приём в 09:00 с N=5: due 09:05 - далеко от теста в 11:00, связи нет."""
    intake(conn, course(conn, pvt_after=5), f"{DAY} 09:00:00")
    assert link(conn, f"{DAY} 11:00:00") is None


# --- приём задним числом, ночной подъём, предел истории ---

YESTERDAY = "2026-12-09"


def backdated(conn: sqlite3.Connection, taken_at: str, date: str = YESTERDAY) -> int:
    values = {"item_id": course(conn, pvt_after=30), "date": date, "taken_at": taken_at}
    return log_intake(conn, values, kind="med")


def test_med_backdated_intake_is_silent(conn: sqlite3.Connection) -> None:
    backdated(conn, f"{DAY} 10:00:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 10:30:00")) == []


def test_link_backdated_intake_is_none(conn: sqlite3.Connection) -> None:
    backdated(conn, f"{DAY} 10:00:00")
    assert link(conn, f"{DAY} 10:30:00") is None


def test_med_cutoff_03_59_with_yesterday_date_counts(conn: sqlite3.Connection) -> None:
    intake_id = backdated(conn, f"{DAY} 03:59:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 04:29:00")) == [f"med-{intake_id}"]


def test_med_cutoff_04_00_with_yesterday_date_is_silent(conn: sqlite3.Connection) -> None:
    backdated(conn, f"{DAY} 04:00:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 04:30:00")) == []


def test_wake_night_wake_is_silent_at_03_00(conn: sqlite3.Connection) -> None:
    wake(conn, f"{DAY} 02:30:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 03:00:00")) == []


def test_wake_night_wake_is_silent_at_03_45(conn: sqlite3.Connection) -> None:
    wake(conn, f"{DAY} 02:30:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 03:45:00")) == []


def test_wake_exactly_at_04_00_is_reminded(conn: sqlite3.Connection) -> None:
    wake(conn, f"{DAY} 04:00:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 04:30:00")) == [f"wake-{DAY}-1"]


def test_med_history_limit_720_minutes_gives_reminder(conn: sqlite3.Connection) -> None:
    intake_id = intake(conn, course(conn, pvt_after=720), f"{DAY} 06:00:00")
    assert keys(conn, datetime.fromisoformat(f"{DAY} 18:00:00")) == [f"med-{intake_id}"]


def test_med_older_than_history_limit_is_silent(conn: sqlite3.Connection) -> None:
    now = datetime.fromisoformat(f"{DAY} 18:00:00")
    taken = (now - timedelta(minutes=781)).isoformat(sep=" ")
    intake(conn, course(conn, pvt_after=720), taken)
    assert keys(conn, now) == []


NEXT_DAY = "2026-12-11"


def test_med_night_pult_intake_with_calendar_date_gives_reminder(conn: sqlite3.Connection) -> None:
    """Пульт ночью: date - календарный день (D+1), taken_at D+1 01:00."""
    intake_id = backdated(conn, f"{NEXT_DAY} 01:00:00", date=NEXT_DAY)
    assert keys(conn, datetime.fromisoformat(f"{NEXT_DAY} 01:30:00")) == [f"med-{intake_id}"]


def test_link_night_pult_intake_with_calendar_date(conn: sqlite3.Connection) -> None:
    intake_id = backdated(conn, f"{NEXT_DAY} 01:00:00", date=NEXT_DAY)
    assert link(conn, f"{NEXT_DAY} 01:30:00") == intake_id


def test_med_night_terminal_intake_with_previous_date_gives_reminder(
    conn: sqlite3.Connection,
) -> None:
    """Терминал ночью: date = D (день самочувствия), taken_at D+1 01:00."""
    intake_id = backdated(conn, f"{NEXT_DAY} 01:00:00", date=DAY)
    assert keys(conn, datetime.fromisoformat(f"{NEXT_DAY} 01:30:00")) == [f"med-{intake_id}"]


def test_link_night_terminal_intake_with_previous_date(conn: sqlite3.Connection) -> None:
    intake_id = backdated(conn, f"{NEXT_DAY} 01:00:00", date=DAY)
    assert link(conn, f"{NEXT_DAY} 01:30:00") == intake_id


def test_link_mark_720_minutes_finds_intake_775_minutes_before_test(
    conn: sqlite3.Connection,
) -> None:
    """Метка 720: due = начало теста - 55 мин, внутри окна «до теста» в 60 мин."""
    started = datetime.fromisoformat(f"{DAY} 18:00:00")
    taken = (started - timedelta(minutes=775)).isoformat(sep=" ")
    intake_id = intake(conn, course(conn, pvt_after=720), taken)
    assert link(conn, started.isoformat(sep=" ")) == intake_id


def test_med_mark_720_gives_reminder_779_minutes_after_intake(conn: sqlite3.Connection) -> None:
    """Метка 720: due = now - 59 мин, окно напоминания ещё открыто."""
    now = datetime.fromisoformat(f"{DAY} 18:00:00")
    taken = (now - timedelta(minutes=779)).isoformat(sep=" ")
    intake_id = intake(conn, course(conn, pvt_after=720), taken)
    assert keys(conn, now) == [f"med-{intake_id}"]


def test_link_older_than_history_limit_is_none(conn: sqlite3.Connection) -> None:
    now = datetime.fromisoformat(f"{DAY} 18:00:00")
    taken = (now - timedelta(minutes=781)).isoformat(sep=" ")
    intake(conn, course(conn, pvt_after=720), taken)
    assert link(conn, now.isoformat(sep=" ")) is None
