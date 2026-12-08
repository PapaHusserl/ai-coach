"""Шаг Н29, партия 1: часть дня по часам."""

import sqlite3
from datetime import datetime
from typing import Any

import pytest
from fake_clock import freeze

DAY = "2026-10-07"


@pytest.mark.parametrize(
    ("clock", "part"),
    [
        ("04:00", "morning"),
        ("11:59", "morning"),
        ("12:00", "day"),
        ("18:59", "day"),
        ("19:00", "evening"),
        ("23:59", "evening"),
        ("00:30", "evening"),
        ("03:59", "evening"),
    ],
)
def test_day_part_boundaries(clock: str, part: str) -> None:
    from ai_coach.decisions import day_part

    assert day_part(datetime.fromisoformat(f"{DAY} {clock}:00")) == part


# партия 2: track и settle


def row_of(conn: sqlite3.Connection, decision_id: int) -> dict[str, Any]:
    from ai_coach.store.decisions import get_decision

    found = get_decision(conn, decision_id)
    assert found is not None
    return found


def test_track_puts_open_item(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import track

    decision_id = track(conn, "workout", 5, "Бег 5 км", "2026-11-13")
    row = row_of(conn, decision_id)
    expected = ("workout", 5, "Бег 5 км", "2026-11-13", "open")
    assert (row["kind"], row["ref_id"], row["text"], row["target_date"], row["status"]) == expected
    assert row["created_at"]


def test_track_without_target_date_gives_null(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import track

    decision_id = track(conn, "phase", 2, "База", None)
    assert row_of(conn, decision_id)["target_date"] is None


def test_track_takes_time_from_clock(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai_coach.decisions import track

    freeze(monkeypatch, "2026-11-12 09:30:00")
    decision_id = track(conn, "workout", 5, "Бег", "2026-11-13")
    created = row_of(conn, decision_id)["created_at"]
    assert created.startswith("2026-11-12")
    assert "09:30" in created


def test_settle_closes_item_with_decided_at(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import settle, track

    decision_id = track(conn, "workout", 5, "Бег", "2026-11-13")
    assert settle(conn, "workout", 5, "yes") is True
    row = row_of(conn, decision_id)
    assert row["status"] == "yes"
    assert row["decided_at"]


def test_settle_takes_time_from_clock(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai_coach.decisions import settle, track

    decision_id = track(conn, "workout", 5, "Бег", "2026-11-13")
    freeze(monkeypatch, "2026-11-12 20:15:00")
    settle(conn, "workout", 5, "dropped")
    decided = row_of(conn, decision_id)["decided_at"]
    assert decided.startswith("2026-11-12")
    assert "20:15" in decided


def test_settle_twice_returns_false_and_keeps_row(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import settle, track

    decision_id = track(conn, "workout", 5, "Бег", "2026-11-13")
    settle(conn, "workout", 5, "yes")
    before = row_of(conn, decision_id)
    assert settle(conn, "workout", 5, "no") is False
    assert row_of(conn, decision_id) == before


def test_settle_object_without_item_returns_false(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import settle

    assert settle(conn, "workout", 5, "yes") is False
    assert conn.execute("SELECT COUNT(*) FROM decision_log").fetchone()[0] == 0


def test_settle_does_not_touch_other_kind(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import settle, track

    phase_id = track(conn, "phase", 5, "База", None)
    assert settle(conn, "workout", 5, "yes") is False
    assert row_of(conn, phase_id)["status"] == "open"


# выжившие мутанты партии 2


def stat_row(decided: str | None, status: str = "yes", result: str | None = None) -> dict[str, Any]:
    return {"decided_at": decided, "status": status, "result": result}


def test_decision_stats_skips_open_row_and_counts_later_ones() -> None:
    from ai_coach.decisions import decision_stats

    found = decision_stats([stat_row(None, "open"), stat_row(f"{DAY} 09:00:00")])
    assert found["morning"]["yes"] == 1


def test_decision_stats_sums_same_status_and_result() -> None:
    from ai_coach.decisions import decision_stats

    rows = [stat_row(f"{DAY} 09:00:00", "yes", "kept"), stat_row(f"{DAY} 10:00:00", "yes", "kept")]
    morning = decision_stats(rows)["morning"]
    assert (morning["yes"], morning["kept"]) == (2, 2)


# Н30: сверка очереди с состоянием объектов (числа выдуманные)


def tracked_workout(conn: sqlite3.Connection, status: str) -> tuple[int, int]:
    from ai_coach.decisions import track
    from ai_coach.store.plans import add_planned_workout

    values = {"date": DAY, "sport": "run", "name": "т", "workout_json": {}, "status": status}
    workout_id = add_planned_workout(conn, values)
    return track(conn, "workout", workout_id, "Бег", DAY), workout_id


def tracked_phase(conn: sqlite3.Connection, status: str) -> int:
    from ai_coach.decisions import track
    from ai_coach.goals.service import propose_phase

    phase_id = propose_phase(conn, "База", start_date="2026-11-16")
    conn.execute("UPDATE phases SET status = ? WHERE id = ?", (status, phase_id))
    return track(conn, "phase", phase_id, "База", None)


@pytest.mark.parametrize("status", ["pushed", "approved"])
def test_reconcile_workout_pushed_or_approved_closes_yes(
    conn: sqlite3.Connection, status: str
) -> None:
    from ai_coach.decisions import reconcile

    decision_id, _ = tracked_workout(conn, status)
    assert reconcile(conn) == 1
    row = row_of(conn, decision_id)
    assert row["status"] == "yes"
    assert row["decided_at"]


def test_reconcile_workout_cancelled_closes_dropped(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import reconcile

    decision_id, _ = tracked_workout(conn, "cancelled")
    reconcile(conn)
    assert row_of(conn, decision_id)["status"] == "dropped"


def test_reconcile_workout_deleted_closes_dropped(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import reconcile

    decision_id, workout_id = tracked_workout(conn, "pushed")
    conn.execute("DELETE FROM planned_workouts WHERE id = ?", (workout_id,))
    reconcile(conn)
    assert row_of(conn, decision_id)["status"] == "dropped"


@pytest.mark.parametrize(("phase_status", "expected"), [("accepted", "yes"), ("rejected", "no")])
def test_reconcile_phase_closes_by_status(
    conn: sqlite3.Connection, phase_status: str, expected: str
) -> None:
    from ai_coach.decisions import reconcile

    decision_id = tracked_phase(conn, phase_status)
    reconcile(conn)
    assert row_of(conn, decision_id)["status"] == expected


def test_reconcile_leaves_proposed_phase_and_draft_workout_open(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import reconcile

    phase_item = tracked_phase(conn, "proposed")
    workout_item, _ = tracked_workout(conn, "draft")
    assert reconcile(conn) == 0
    assert row_of(conn, phase_item)["status"] == "open"
    assert row_of(conn, workout_item)["status"] == "open"


def tracked_habit(conn: sqlite3.Connection, status: str, name: str = "вода") -> int:
    from ai_coach.decisions import track
    from ai_coach.store.habits import add_habit

    habit_id = add_habit(conn, {"name": name, "created_at": f"{DAY} 08:00:00"})
    conn.execute("UPDATE habit SET status = ? WHERE id = ?", (status, habit_id))
    return track(conn, "habit", habit_id, name, None)


@pytest.mark.parametrize(("habit_status", "expected"), [("active", "yes"), ("rejected", "no")])
def test_reconcile_habit_closes_by_status(
    conn: sqlite3.Connection, habit_status: str, expected: str
) -> None:
    from ai_coach.decisions import reconcile

    decision_id = tracked_habit(conn, habit_status)
    assert reconcile(conn) == 1
    row = row_of(conn, decision_id)
    assert row["status"] == expected
    assert row["decided_at"]


def test_reconcile_leaves_draft_habit_open(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import reconcile

    decision_id = tracked_habit(conn, "draft")
    assert reconcile(conn) == 0
    assert row_of(conn, decision_id)["status"] == "open"


def test_stale_open_lists_habit_only_when_not_draft(conn: sqlite3.Connection) -> None:
    from ai_coach.store.decisions import stale_open

    tracked_habit(conn, "draft")
    accepted = tracked_habit(conn, "active", "зарядка")
    assert [row["id"] for row in stale_open(conn)] == [accepted]


def test_pending_does_not_show_accepted_habit(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import pending

    tracked_habit(conn, "active")
    assert pending(conn, DAY)["pending"] == []


def test_reconcile_does_not_touch_text_items(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import reconcile
    from ai_coach.store.decisions import add_decision

    decision_id = add_decision(conn, {"text": "ехать ли", "created_at": f"{DAY} 08:00:00"})
    assert reconcile(conn) == 0
    assert row_of(conn, decision_id)["status"] == "open"


def test_reconcile_keeps_already_closed_item(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import reconcile
    from ai_coach.store.decisions import close_decision

    decision_id, _ = tracked_workout(conn, "cancelled")
    close_decision(conn, decision_id, "no", f"{DAY} 08:00:00")
    before = row_of(conn, decision_id)
    assert reconcile(conn) == 0
    assert row_of(conn, decision_id) == before


def test_reconcile_returns_number_of_closed_items(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import reconcile

    tracked_workout(conn, "pushed")
    tracked_workout(conn, "cancelled")
    tracked_workout(conn, "draft")
    assert reconcile(conn) == 2


def test_pending_does_not_show_reconciled_item(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import pending

    tracked_workout(conn, "pushed")
    assert pending(conn, DAY)["pending"] == []


def test_stale_open_lists_only_open_workout_and_phase_with_settled_object(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.store.decisions import stale_open

    stale, _ = tracked_workout(conn, "pushed")
    tracked_workout(conn, "draft")
    tracked_phase(conn, "proposed")
    assert [row["id"] for row in stale_open(conn)] == [stale]


def test_approve_non_draft_message_names_workout_and_status(conn: sqlite3.Connection) -> None:
    from ai_coach.plan.service import PlanError, approve
    from ai_coach.store.plans import add_planned_workout

    row = {"date": DAY, "sport": "run", "name": "т", "workout_json": {}, "status": "cancelled"}
    workout_id = add_planned_workout(conn, row)
    with pytest.raises(PlanError, match=f"тренировка {workout_id} — cancelled"):
        approve(conn, workout_id)


def test_reconcile_takes_decided_at_from_pushed_at(conn: sqlite3.Connection) -> None:
    # числа выдуманные: отправлено вечером, сверка позже - часть дня решения по pushed_at
    from ai_coach.decisions import reconcile

    decision_id, workout_id = tracked_workout(conn, "pushed")
    pushed = f"{DAY}T20:15:00"
    conn.execute("UPDATE planned_workouts SET pushed_at = ? WHERE id = ?", (pushed, workout_id))
    reconcile(conn)
    row = conn.execute(
        "SELECT decided_at FROM decision_log WHERE id = ?", (decision_id,)
    ).fetchone()
    assert row[0] == pushed


def test_reconcile_takes_decided_at_from_accepted_at(conn: sqlite3.Connection) -> None:
    from ai_coach.decisions import reconcile

    decision_id = tracked_phase(conn, "accepted")
    accepted = f"{DAY} 21:40:00"
    conn.execute("UPDATE phases SET accepted_at = ?", (accepted,))
    reconcile(conn)
    row = conn.execute(
        "SELECT decided_at FROM decision_log WHERE id = ?", (decision_id,)
    ).fetchone()
    assert row[0] == accepted
