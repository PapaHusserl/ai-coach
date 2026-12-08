"""Шаг Н29, партия 3: очередь решений в сводке и инструмент get_decisions."""

import json
import sqlite3
from typing import Any

import pytest
from fake_clock import freeze
from mcp.server.mcpserver.exceptions import ToolError
from mcp_fakes import call, rows

from ai_coach.mcp_server.snapshot import SNAPSHOT_MAX_CHARS, SNAPSHOT_ROWS
from ai_coach.store.decisions import add_decision
from ai_coach.store.garmin_data import upsert_activity
from ai_coach.store.goals import add_goal
from ai_coach.store.journal import add_food
from ai_coach.store.plans import add_plan_actual, add_planned_workout

DAY = "2026-10-07"
YESTERDAY = "2026-10-06"
TOMORROW = "2026-10-08"
AFTER = "2026-10-09"


@pytest.fixture(autouse=True)
def today(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch, f"{DAY} 09:00:00")


def put(
    conn: sqlite3.Connection,
    text: str = "решить",
    created: str = f"{DAY} 08:00:00",
    target: str | None = None,
    status: str = "open",
    decided: str | None = None,
    **extra: Any,
) -> int:
    later = {key: extra.pop(key) for key in ("result", "result_at") if key in extra}
    values = {"text": text, "created_at": created, "target_date": target} | extra
    decision_id = add_decision(conn, values)
    if status != "open":
        conn.execute(
            "UPDATE decision_log SET status = ?, decided_at = ? WHERE id = ?",
            (status, decided, decision_id),
        )
    for key, value in later.items():
        conn.execute(f"UPDATE decision_log SET {key} = ? WHERE id = ?", (value, decision_id))
    return decision_id


def snap(conn: sqlite3.Connection) -> dict[str, Any]:
    return call(conn, "get_morning_snapshot", date=DAY)


def pending_texts(conn: sqlite3.Connection) -> list[str]:
    return [r["text"] for r in snap(conn)["decisions_pending"]["rows"]]


def check_texts(conn: sqlite3.Connection) -> list[str]:
    return [r["text"] for r in snap(conn)["decisions_to_check"]["rows"]]


# сводка: решения на будущее


def test_snapshot_keys_are_lists_with_truncated(conn: sqlite3.Connection) -> None:
    snapshot = snap(conn)
    assert snapshot["decisions_pending"] == {"rows": [], "truncated": False}
    assert snapshot["decisions_to_check"] == {"rows": [], "truncated": False}


def draft_workout(conn: sqlite3.Connection) -> int:
    """Черновик тренировки: пункт с объектом в draft сверка не закрывает (Н30)."""
    values = {"date": DAY, "sport": "run", "name": "Бег", "workout_json": {}, "status": "draft"}
    return add_planned_workout(conn, values)


def proposed_phase(conn: sqlite3.Connection) -> int:
    from ai_coach.goals.service import propose_phase

    return propose_phase(conn, "База", start_date=DAY)


def test_pending_has_open_items_with_kind_and_ref(conn: sqlite3.Connection) -> None:
    ref = draft_workout(conn)
    put(conn, "про бег", kind="workout", ref_id=ref, target=TOMORROW)
    row = snap(conn)["decisions_pending"]["rows"][0]
    assert (row["kind"], row["ref_id"], row["text"]) == ("workout", ref, "про бег")
    assert {"id", "target_date", "created_at"} <= set(row)


def test_pending_has_no_closed_items(conn: sqlite3.Connection) -> None:
    put(conn, "закрыто", status="yes", decided=f"{DAY} 08:30:00")
    put(conn, "снято", status="dropped", decided=f"{DAY} 08:30:00")
    assert pending_texts(conn) == []


def test_pending_order_by_target_date_then_no_date_last(conn: sqlite3.Connection) -> None:
    put(conn, "послезавтра", target=AFTER)
    put(conn, "завтра", target=TOMORROW)
    put(conn, "без даты")
    put(conn, "просрочен", target=YESTERDAY)
    assert pending_texts(conn) == ["просрочен", "завтра", "послезавтра", "без даты"]


def test_pending_same_day_older_created_first(conn: sqlite3.Connection) -> None:
    put(conn, "позже", created=f"{DAY} 08:30:00", target=TOMORROW)
    put(conn, "раньше", created=f"{YESTERDAY} 20:00:00", target=TOMORROW)
    assert pending_texts(conn) == ["раньше", "позже"]


def test_pending_mixes_kinds_in_one_list(conn: sqlite3.Connection) -> None:
    put(conn, "слова", target=AFTER)
    put(conn, "фаза", kind="phase", ref_id=proposed_phase(conn), target=TOMORROW)
    put(conn, "черновик", kind="workout", ref_id=draft_workout(conn), target=DAY)
    assert pending_texts(conn) == ["черновик", "фаза", "слова"]


def test_pending_keeps_overdue_item(conn: sqlite3.Connection) -> None:
    put(conn, "просрочен", target=YESTERDAY)
    assert pending_texts(conn) == ["просрочен"]


def test_pending_truncated_over_snapshot_decisions(conn: sqlite3.Connection) -> None:
    from ai_coach.mcp_server.snapshot import SNAPSHOT_DECISIONS

    for number in range(SNAPSHOT_DECISIONS + 1):
        put(conn, f"пункт {number}")
    block = snap(conn)["decisions_pending"]
    assert block["truncated"] is True
    assert len(block["rows"]) == SNAPSHOT_DECISIONS


def test_to_check_yes_text_with_past_target_and_no_result(conn: sqlite3.Connection) -> None:
    put(conn, "съездить", target=YESTERDAY, status="yes", decided=f"{YESTERDAY} 08:00:00")
    block = snap(conn)["decisions_to_check"]
    row = block["rows"][0]
    assert (row["text"], row["target_date"]) == ("съездить", YESTERDAY)
    assert {"id", "decided_at"} <= set(row)


def test_to_check_excludes_target_today(conn: sqlite3.Connection) -> None:
    put(conn, "сегодня", target=DAY, status="yes", decided=f"{YESTERDAY} 08:00:00")
    assert check_texts(conn) == []


def test_to_check_excludes_no_target(conn: sqlite3.Connection) -> None:
    put(conn, "без даты", status="yes", decided=f"{YESTERDAY} 08:00:00")
    assert check_texts(conn) == []


def test_to_check_excludes_item_with_result(conn: sqlite3.Connection) -> None:
    put(
        conn,
        "сделано",
        target=YESTERDAY,
        status="yes",
        decided=f"{YESTERDAY} 08:00:00",
        result="kept",
        result_at=f"{DAY} 08:00:00",
    )
    assert check_texts(conn) == []


@pytest.mark.parametrize("status", ["no", "dropped", "open"])
def test_to_check_excludes_not_yes(conn: sqlite3.Connection, status: str) -> None:
    put(conn, "не да", target=YESTERDAY, status=status, decided=f"{YESTERDAY} 08:00:00")
    assert check_texts(conn) == []


def test_to_check_excludes_workout_and_phase(conn: sqlite3.Connection) -> None:
    decided = f"{YESTERDAY} 08:00:00"
    put(
        conn,
        "тренировка",
        kind="workout",
        ref_id=5,
        target=YESTERDAY,
        status="yes",
        decided=decided,
    )
    put(conn, "фаза", kind="phase", ref_id=5, target=YESTERDAY, status="yes", decided=decided)
    assert check_texts(conn) == []


def test_snapshot_with_decisions_survives_truncation(conn: sqlite3.Connection) -> None:
    big = "я" * 300
    for number in range(SNAPSHOT_ROWS * 2):
        put(conn, f"пункт {number} {big}", target=TOMORROW)
        put(
            conn,
            f"проверка {number} {big}",
            target=YESTERDAY,
            status="yes",
            decided=f"{DAY} 08:00:00",
        )
        add_goal(conn, {"title": f"Цель {number} {big}", "status": "active"})
        add_food(conn, {"logged_at": f"{DAY} 09:00:00", "text": f"еда {number} {big}"})
    snapshot = snap(conn)
    assert len(json.dumps(snapshot, ensure_ascii=False)) <= SNAPSHOT_MAX_CHARS
    assert "decisions_pending" in snapshot


# get_decisions


def test_tool_rejects_period_over_92_days(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="Период не больше 92 дней"):
        call(conn, "get_decisions", date_from="2026-01-01", date_to="2026-05-01")


def test_tool_rejects_end_before_start(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="Конец периода раньше начала"):
        call(conn, "get_decisions", date_from=DAY, date_to=YESTERDAY)


def test_tool_returns_rows_with_parts(conn: sqlite3.Connection) -> None:
    put(conn, "утро-вечер", created=f"{DAY} 09:00:00", status="yes", decided=f"{DAY} 20:00:00")
    row = rows(conn, "get_decisions", date_from=DAY, date_to=DAY)[0]
    assert (row["created_part"], row["decided_part"]) == ("morning", "evening")


def test_tool_day_part_by_row_hours(conn: sqlite3.Connection) -> None:
    put(conn, "день", created=f"{DAY} 12:00:00", status="no", decided=f"{DAY} 18:59:00")
    row = rows(conn, "get_decisions", date_from=DAY, date_to=DAY)[0]
    assert (row["created_part"], row["decided_part"]) == ("day", "day")


def stats(conn: sqlite3.Connection, start: str = DAY, end: str = DAY) -> dict[str, Any]:
    return call(conn, "get_decisions", date_from=start, date_to=end)["stats"]


def test_stats_counts_yes_and_kept_by_decided_part(conn: sqlite3.Connection) -> None:
    put(
        conn,
        "съездить",
        target=YESTERDAY,
        status="yes",
        decided=f"{DAY} 09:00:00",
        result="kept",
        result_at=f"{DAY} 10:00:00",
    )
    morning = stats(conn)["morning"]
    assert (morning["yes"], morning["kept"], morning["no"]) == (1, 1, 0)


def test_stats_counts_no_dropped_and_missed(conn: sqlite3.Connection) -> None:
    put(conn, "а", status="no", decided=f"{DAY} 13:00:00")
    put(conn, "б", status="dropped", decided=f"{DAY} 20:00:00")
    put(
        conn,
        "в",
        status="yes",
        decided=f"{DAY} 20:30:00",
        result="missed",
        result_at=f"{DAY} 21:00:00",
    )
    found = stats(conn)
    assert found["day"]["no"] == 1
    assert (found["evening"]["dropped"], found["evening"]["yes"]) == (1, 1)
    assert found["evening"]["missed"] == 1


def test_stats_ignores_open_items(conn: sqlite3.Connection) -> None:
    put(conn, "открыто", created=f"{DAY} 09:00:00")
    found = stats(conn)
    assert [found["morning"][key] for key in ("yes", "no", "dropped", "kept", "missed")] == [0] * 5


def test_stats_counts_item_created_before_period_decided_inside(
    conn: sqlite3.Connection,
) -> None:
    put(conn, "давнее", created=f"{YESTERDAY} 20:00:00", status="yes", decided=f"{DAY} 09:00:00")
    assert [r["text"] for r in rows(conn, "get_decisions", date_from=DAY, date_to=DAY)] == [
        "давнее"
    ]
    assert stats(conn)["morning"]["yes"] == 1


def test_stats_skips_item_decided_after_period(conn: sqlite3.Connection) -> None:
    put(conn, "позже", created=f"{DAY} 09:00:00", status="yes", decided=f"{TOMORROW} 09:00:00")
    assert len(rows(conn, "get_decisions", date_from=DAY, date_to=DAY)) == 1
    assert stats(conn)["morning"]["yes"] == 0


# исполнение тренировок берётся из plan_actual (Р18 = 1)


def workout_item(conn: sqlite3.Connection, status: str, actual: str | None) -> dict[str, Any]:
    planned = add_planned_workout(
        conn, {"date": YESTERDAY, "sport": "run", "name": "Бег", "workout_json": {}}
    )
    if actual is not None:
        values: dict[str, Any] = {"date": YESTERDAY, "kind": actual, "planned_id": planned}
        if actual != "skipped":
            upsert_activity(
                conn,
                {
                    "activity_id": 900,
                    "start_time_local": f"{YESTERDAY} 07:00:00",
                    "type_key": "running",
                    "name": "Бег",
                    "raw_json": {},
                },
            )
            values["activity_id"] = 900
        add_plan_actual(conn, values)
    decided = None if status == "open" else f"{YESTERDAY} 08:00:00"
    decision_id = put(
        conn,
        "Бег",
        kind="workout",
        ref_id=planned,
        target=YESTERDAY,
        status=status,
        decided=decided,
    )
    found = rows(conn, "get_decisions", date_from=YESTERDAY, date_to=DAY)
    row = next(r for r in found if r["id"] == decision_id)
    stored = conn.execute("SELECT result FROM decision_log WHERE id = ?", (decision_id,)).fetchone()
    return row | {"stored": stored[0]}


@pytest.mark.parametrize(
    ("actual", "result"),
    [("done", "kept"), ("skipped", "missed"), ("different", "missed"), (None, None)],
)
def test_workout_result_comes_from_plan_actual(
    conn: sqlite3.Connection, actual: str | None, result: str | None
) -> None:
    assert workout_item(conn, "yes", actual)["result"] == result


def test_workout_result_not_written_to_table(conn: sqlite3.Connection) -> None:
    assert workout_item(conn, "yes", "done")["stored"] is None


@pytest.mark.parametrize("actual", ["done", "skipped", None])
def test_workout_no_has_null_result(conn: sqlite3.Connection, actual: str | None) -> None:
    assert workout_item(conn, "no", actual)["result"] is None


def test_phase_result_is_null(conn: sqlite3.Connection) -> None:
    put(conn, "фаза", kind="phase", ref_id=3, status="yes", decided=f"{DAY} 08:00:00")
    row = rows(conn, "get_decisions", date_from=DAY, date_to=DAY)[0]
    assert row["result"] is None


# Н30: сверка в сводке, stats_by_kind, events_stats (числа выдуманные)


def pushed_workout_item(conn: sqlite3.Connection) -> int:
    planned = add_planned_workout(
        conn, {"date": DAY, "sport": "run", "name": "Бег", "workout_json": {}, "status": "pushed"}
    )
    return put(conn, "Бег", kind="workout", ref_id=planned, target=DAY)


def test_snapshot_closes_diverged_item_and_keeps_it_in_database(conn: sqlite3.Connection) -> None:
    from mcp_fakes import db_file

    decision_id = pushed_workout_item(conn)
    assert pending_texts(conn) == []
    other = sqlite3.connect(db_file(conn))
    try:
        stored = other.execute(
            "SELECT status FROM decision_log WHERE id = ?", (decision_id,)
        ).fetchone()
    finally:
        other.close()
    assert stored[0] == "yes"


def put_event(conn: sqlite3.Connection, written_at: str | None, kind: str = "practice") -> int:
    from ai_coach.store.agenda import add_event

    values = {
        "kind": kind,
        "title": "Растяжка",
        "date": DAY,
        "start_at": f"{DAY} 18:00:00",
        "end_at": f"{DAY} 18:30:00",
        "created_at": f"{YESTERDAY} 10:00:00",
        "status": "written",
        "written_at": written_at,
    }
    return add_event(conn, values)


def mark(conn: sqlite3.Connection, event_id: int, day: str, done: int) -> None:
    from ai_coach.store.agenda import mark_done

    mark_done(conn, event_id, day, done, f"{day} 21:00:00")


def events_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    answer = call(conn, "get_decisions", date_from=YESTERDAY, date_to=DAY)
    return answer["events_stats"]


def counts(found: dict[str, Any], part: str) -> tuple[int, int, int]:
    block = found[part]
    return (block["marked"], block["done"], block["missed"])


def test_stats_by_kind_counts_each_kind_by_decided_part(conn: sqlite3.Connection) -> None:
    put(conn, "а", kind="workout", ref_id=1, status="yes", decided=f"{DAY} 09:00:00")
    put(conn, "б", kind="workout", ref_id=2, status="yes", decided=f"{DAY} 13:00:00")
    put(conn, "в", status="no", decided=f"{DAY} 20:00:00")
    found = call(conn, "get_decisions", date_from=DAY, date_to=DAY)["stats_by_kind"]
    assert found["workout"]["morning"]["yes"] == 1
    assert found["workout"]["day"]["yes"] == 1
    assert found["text"]["evening"]["no"] == 1
    assert found["text"]["morning"]["yes"] == 0


def draft_habit(conn: sqlite3.Connection) -> int:
    return call(conn, "propose_habit", name="вода")["habit_id"]


def test_stats_by_kind_has_habit_kind(conn: sqlite3.Connection) -> None:
    put(conn, "вода", kind="habit", ref_id=1, status="yes", decided=f"{DAY} 09:00:00")
    found = call(conn, "get_decisions", date_from=DAY, date_to=DAY)["stats_by_kind"]
    assert found["habit"]["morning"]["yes"] == 1


def test_stats_by_kind_habit_is_zero_without_items(conn: sqlite3.Connection) -> None:
    found = call(conn, "get_decisions", date_from=DAY, date_to=DAY)["stats_by_kind"]
    assert sum(sum(part.values()) for part in found["habit"].values()) == 0


def test_proposed_habit_is_in_snapshot_pending(conn: sqlite3.Connection) -> None:
    habit_id = draft_habit(conn)
    items = snap(conn)["decisions_pending"]["rows"]
    assert [(r["kind"], r["ref_id"]) for r in items] == [("habit", habit_id)]


def test_accepted_habit_leaves_snapshot_pending(conn: sqlite3.Connection) -> None:
    habit_id = draft_habit(conn)
    conn.execute("UPDATE habit SET status = 'active' WHERE id = ?", (habit_id,))
    assert snap(conn)["decisions_pending"]["rows"] == []


def test_get_decisions_shows_habit_item_as_yes_after_accept(conn: sqlite3.Connection) -> None:
    habit_id = draft_habit(conn)
    conn.execute("UPDATE habit SET status = 'active' WHERE id = ?", (habit_id,))
    snap(conn)  # сверку очереди делает сводка; get_decisions только читает
    found = rows(conn, "get_decisions", date_from=DAY, date_to=DAY)
    assert [(r["kind"], r["status"]) for r in found] == [("habit", "yes")]


def test_stats_by_kind_skips_open_items(conn: sqlite3.Connection) -> None:
    put(conn, "открыто", kind="workout", ref_id=1, created=f"{DAY} 09:00:00")
    found = call(conn, "get_decisions", date_from=DAY, date_to=DAY)["stats_by_kind"]
    total = sum(sum(part.values()) for kind in found.values() for part in kind.values())
    assert total == 0


def test_stats_stays_total_over_kinds_next_to_stats_by_kind(conn: sqlite3.Connection) -> None:
    put(conn, "а", kind="workout", ref_id=1, status="yes", decided=f"{DAY} 09:00:00")
    put(conn, "в", status="no", decided=f"{DAY} 09:30:00")
    morning = stats(conn)["morning"]
    assert (morning["yes"], morning["no"]) == (1, 1)


def test_events_stats_counts_marks_by_written_part(conn: sqlite3.Connection) -> None:
    event_id = put_event(conn, f"{YESTERDAY} 09:00:00")
    mark(conn, event_id, DAY, 1)
    mark(conn, event_id, YESTERDAY, 0)
    found = events_stats(conn)
    assert counts(found, "morning") == (2, 1, 1)
    assert counts(found, "day") == (0, 0, 0)
    assert counts(found, "evening") == (0, 0, 0)


def test_events_stats_sums_several_marks_of_same_outcome(conn: sqlite3.Connection) -> None:
    done_id = put_event(conn, f"{YESTERDAY} 09:00:00")
    missed_id = put_event(conn, f"{YESTERDAY} 09:30:00")
    for day in (YESTERDAY, DAY):
        mark(conn, done_id, day, 1)
        mark(conn, missed_id, day, 0)
    assert counts(events_stats(conn), "morning") == (4, 2, 2)


def test_events_stats_skips_event_without_written_at(conn: sqlite3.Connection) -> None:
    event_id = put_event(conn, None)
    mark(conn, event_id, DAY, 1)
    found = events_stats(conn)
    assert [counts(found, part) for part in ("morning", "day", "evening")] == [(0, 0, 0)] * 3


def test_events_stats_skips_mark_outside_period(conn: sqlite3.Connection) -> None:
    event_id = put_event(conn, f"{YESTERDAY} 09:00:00")
    mark(conn, event_id, TOMORROW, 1)
    mark(conn, event_id, DAY, 0)
    assert counts(events_stats(conn), "morning") == (1, 0, 1)


def test_events_stats_after_midnight_written_is_evening(conn: sqlite3.Connection) -> None:
    event_id = put_event(conn, f"{DAY} 01:30:00")
    mark(conn, event_id, DAY, 1)
    found = events_stats(conn)
    assert counts(found, "evening") == (1, 1, 0)
    assert counts(found, "morning") == (0, 0, 0)


def test_tool_stats_keys_present_for_empty_period(conn: sqlite3.Connection) -> None:
    answer = call(conn, "get_decisions", date_from=DAY, date_to=DAY)
    assert {"stats", "stats_by_kind", "events_stats"} <= set(answer)
    assert counts(answer["events_stats"], "day") == (0, 0, 0)
    assert answer["stats"]["morning"]["yes"] == 0


def test_get_decisions_description_names_new_keys() -> None:
    from ai_coach.mcp_server.server import TOOLS

    description = TOOLS["get_decisions"][1]
    assert "stats_by_kind" in description
    assert "events_stats" in description


def test_tool_over_row_limit_keeps_newest_rows(conn: sqlite3.Connection) -> None:
    for index in range(61):
        put(conn, f"п{index:02d}", created=f"{DAY} {index // 60:02d}:{index % 60:02d}:00")
    answer = call(conn, "get_decisions", date_from=DAY, date_to=DAY)
    texts = [r["text"] for r in answer["rows"]]
    assert answer["truncated"] is True
    assert (texts[0], texts[-1]) == ("п01", "п60")
