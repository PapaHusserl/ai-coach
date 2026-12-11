"""MCP шага v2.6: create_draft_event, cancel_draft_event, get_agenda, snapshot agenda."""

import asyncio
import sqlite3
from datetime import date, timedelta
from typing import Any

import pytest
from fake_clock import freeze
from mcp.server.mcpserver.exceptions import ToolError
from mcp_fakes import call, call_text, db_file
from workload_fakes import coach_event

from ai_coach.agenda.draft import KINDS
from ai_coach.mcp_server import build_server
from ai_coach.mcp_server.snapshot import SNAPSHOT_MAX_CHARS
from ai_coach.store.agenda import add_event, get_event

NOW = "2026-06-15 12:00:00"
TODAY = date(2026, 6, 15)
TOMORROW = (TODAY + timedelta(days=1)).isoformat()


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch, NOW)


def task(**fields: Any) -> dict[str, Any]:
    base = {
        "kind": "task",
        "title": "Буду работать",
        "start_at": f"{TOMORROW}T10:00:00",
        "end_at": f"{TOMORROW}T12:00:00",
        "category": "work",
    }
    return base | fields


def create(conn: sqlite3.Connection, **fields: Any) -> Any:
    return call(conn, "create_draft_event", **task(**fields))


def test_create_draft_event_returns_id_and_stores_draft(conn: sqlite3.Connection) -> None:
    result = create(conn)
    row = get_event(conn, result["draft_id"])
    assert row is not None
    assert (row["status"], row["kind"], row["title"]) == ("draft", "task", "Буду работать")
    assert (row["date"], row["category"]) == (TOMORROW, "work")
    assert row["calendar_uid"] is None


def count(conn: sqlite3.Connection, status: str) -> int:
    sql = "SELECT COUNT(*) FROM coach_events WHERE status = ?"
    return conn.execute(sql, (status,)).fetchone()[0]


def test_create_never_writes_to_calendar(conn: sqlite3.Connection) -> None:
    create(conn)
    assert count(conn, "written") == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "meeting"},
        {"title": ""},
        {"start_at": f"{TOMORROW}T12:00:00", "end_at": f"{TOMORROW}T10:00:00"},
        {"start_at": "не дата"},
        {"category": "coach"},
        {"repeat": "daily"},
        {"workout_id": 999},
    ],
)
def test_invalid_draft_is_rejected(conn: sqlite3.Connection, bad: dict[str, Any]) -> None:
    with pytest.raises(ToolError):
        create(conn, **bad)
    assert count(conn, "draft") == 0


def test_draft_too_far_ahead_is_rejected(conn: sqlite3.Connection) -> None:
    day = (TODAY + timedelta(days=367)).isoformat()
    with pytest.raises(ToolError):
        create(conn, start_at=f"{day}T10:00:00", end_at=f"{day}T11:00:00")


def test_draft_30_days_back_is_ok(conn: sqlite3.Connection) -> None:
    day = (TODAY - timedelta(days=30)).isoformat()
    create(conn, start_at=f"{day}T10:00:00", end_at=f"{day}T11:00:00")


def test_draft_31_days_back_is_rejected(conn: sqlite3.Connection) -> None:
    day = (TODAY - timedelta(days=31)).isoformat()
    with pytest.raises(ToolError):
        create(conn, start_at=f"{day}T10:00:00", end_at=f"{day}T11:00:00")


def test_checkin_daily_draft(conn: sqlite3.Connection) -> None:
    result = create(
        conn, kind="checkin", title="Чек-ин", category=None, repeat="daily", survey="evening",
        start_at=f"{TOMORROW}T21:00:00", end_at=f"{TOMORROW}T21:15:00", alarm_min=0,
    )  # fmt: skip
    row = get_event(conn, result["draft_id"])
    assert row is not None
    assert row["repeat"] == "daily"


def test_checkin_with_survey_is_stored(conn: sqlite3.Connection) -> None:
    result = create(conn, kind="checkin", category=None, survey="feel")
    row = get_event(conn, result["draft_id"])
    assert row is not None
    assert row["survey"] == "feel"


def test_biweekly_who5_checkin_draft(conn: sqlite3.Connection) -> None:
    result = create(
        conn, kind="checkin", title="WHO-5", category=None, repeat="biweekly", survey="who5",
        start_at=f"{TOMORROW}T09:00:00", end_at=f"{TOMORROW}T09:15:00",
    )  # fmt: skip
    row = get_event(conn, result["draft_id"])
    assert row is not None
    assert (row["survey"], row["repeat"], row["status"]) == ("who5", "biweekly", "draft")


def test_refusal_without_survey_names_who5(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="who5"):
        create(conn, kind="checkin", category=None)


def test_checkin_without_survey_is_rejected_with_list(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError, match="feel"):
        create(conn, kind="checkin", category=None)
    assert count(conn, "draft") == 0


def test_checkin_with_unknown_survey_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        create(conn, kind="checkin", category=None, survey="мусор")
    assert count(conn, "draft") == 0


def test_task_without_survey_has_null_survey(conn: sqlite3.Connection) -> None:
    row = get_event(conn, create(conn)["draft_id"])
    assert row is not None
    assert row["survey"] is None


def test_survey_on_task_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        create(conn, survey="feel")
    assert count(conn, "draft") == 0


def make_form(conn: sqlite3.Connection, name: str = "temp") -> None:
    fields = [{"key": "temperature", "type": "number", "label": "Температура", "unit": "°C"}]
    call(conn, "create_form", name=name, title="Температура", fields=fields)


def test_checkin_with_form_is_stored(conn: sqlite3.Connection) -> None:
    make_form(conn)
    row = get_event(
        conn, create(conn, kind="checkin", category=None, survey="form:temp")["draft_id"]
    )
    assert row is not None
    assert (row["survey"], row["status"]) == ("form:temp", "draft")


def test_training_with_form_is_draft(conn: sqlite3.Connection) -> None:
    make_form(conn)
    row = get_event(
        conn, create(conn, kind="training", category=None, survey="form:temp")["draft_id"]
    )
    assert row is not None
    assert (row["survey"], row["status"]) == ("form:temp", "draft")


def test_unknown_form_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        create(conn, kind="checkin", category=None, survey="form:нет")
    assert count(conn, "draft") == 0


def test_archived_form_is_rejected(conn: sqlite3.Connection) -> None:
    make_form(conn)
    call(conn, "archive_form", name="temp")
    with pytest.raises(ToolError):
        create(conn, kind="checkin", category=None, survey="form:temp")
    assert count(conn, "draft") == 0


def test_get_agenda_returns_form_survey(conn: sqlite3.Connection) -> None:
    make_form(conn)
    create(conn, kind="checkin", category=None, survey="form:temp")
    rows = call(conn, "get_agenda", date_from=TOMORROW, date_to=TOMORROW)["rows"]
    assert [r["survey"] for r in rows] == ["form:temp"]


def test_get_agenda_returns_survey(conn: sqlite3.Connection) -> None:
    create(conn, kind="checkin", category=None, survey="focus")
    rows = call(conn, "get_agenda", date_from=TOMORROW, date_to=TOMORROW)["rows"]
    assert [r["survey"] for r in rows] == ["focus"]


def checkin(conn: sqlite3.Connection, clock: str) -> Any:
    return create(
        conn, kind="checkin", title="Чек-ин", category=None, repeat="daily", survey="evening",
        start_at=f"{TOMORROW}T{clock}:00", end_at=f"{TOMORROW}T{clock}:15",
    )  # fmt: skip


def test_second_checkin_daily_at_other_time_gets_draft_id(conn: sqlite3.Connection) -> None:
    first = checkin(conn, "11:00")
    second = checkin(conn, "15:00")
    assert second["draft_id"] != first["draft_id"]
    assert count(conn, "draft") == 2


def test_second_checkin_daily_at_same_time_is_rejected(conn: sqlite3.Connection) -> None:
    checkin(conn, "11:00")
    with pytest.raises(ToolError):
        checkin(conn, "11:00")
    assert count(conn, "draft") == 1


def test_get_agenda_returns_all_earlier_repeating_checkins(conn: sqlite3.Connection) -> None:
    for clock in ("15:00", "11:00"):
        add_event(conn, coach_event(
            kind="checkin", category=None, repeat="daily", title=f"Чек-ин {clock}",
            date="2026-10-01", start_at=f"2026-10-01T{clock}:00", end_at=f"2026-10-01T{clock}:15",
        ))  # fmt: skip
    data = call(conn, "get_agenda", date_from="2026-10-10", date_to="2026-10-10")
    assert [r["title"] for r in data["rows"]] == ["Чек-ин 11:00", "Чек-ин 15:00"]


def add_daily(conn: sqlite3.Connection, clock: str = "11:00", repeat: str = "daily") -> None:
    add_event(conn, coach_event(
        kind="checkin", category=None, repeat=repeat, title=f"Чек-ин {clock}",
        date="2026-10-01", start_at=f"2026-10-01T{clock}:00", end_at=f"2026-10-01T{clock}:15",
    ))  # fmt: skip


def test_get_agenda_gives_occurrence_day_in_date_and_start(conn: sqlite3.Connection) -> None:
    add_daily(conn, "11:00")
    add_daily(conn, "15:00")
    rows = call(conn, "get_agenda", date_from="2026-10-10", date_to="2026-10-10")["rows"]
    assert len(rows) == 2
    assert {r["date"] for r in rows} == {"2026-10-10"}
    assert all(r["start_at"].startswith("2026-10-10") for r in rows)


def test_get_agenda_weekly_outside_its_weekday_is_empty(conn: sqlite3.Connection) -> None:
    add_daily(conn, repeat="weekly")
    data = call(conn, "get_agenda", date_from="2026-10-10", date_to="2026-10-10")
    assert data["rows"] == []
    assert data["truncated"] is False


def test_get_agenda_long_period_of_daily_is_cut_to_60(conn: sqlite3.Connection) -> None:
    add_daily(conn)
    end = (date(2026, 10, 10) + timedelta(days=91)).isoformat()
    data = call(conn, "get_agenda", date_from="2026-10-10", date_to=end)
    assert len(data["rows"]) == 60
    assert data["truncated"] is True


def test_cancel_draft_event(conn: sqlite3.Connection) -> None:
    draft_id = create(conn)["draft_id"]
    result = call(conn, "cancel_draft_event", event_id=draft_id)
    assert result == {"cancelled_id": draft_id}
    row = get_event(conn, draft_id)
    assert row is not None
    assert row["status"] == "cancelled"


def test_cancel_written_event_is_rejected(conn: sqlite3.Connection) -> None:
    event_id = add_event(conn, coach_event(status="written", calendar_uid="u1"))
    with pytest.raises(ToolError):
        call(conn, "cancel_draft_event", event_id=event_id)
    row = get_event(conn, event_id)
    assert row is not None
    assert row["status"] == "written"


def test_cancel_missing_event_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        call(conn, "cancel_draft_event", event_id=999)


AFTER = (TODAY + timedelta(days=2)).isoformat()


def test_move_draft_event_moves_draft_keeping_duration(conn: sqlite3.Connection) -> None:
    draft_id = create(conn)["draft_id"]
    result = call(conn, "move_draft_event", event_id=draft_id, start_at=f"{AFTER}T15:30")
    assert result == {
        "start_at": f"{AFTER}T15:30:00",
        "end_at": f"{AFTER}T17:30:00",
        "date": AFTER,
    }
    row = get_event(conn, draft_id)
    assert row is not None
    assert (row["start_at"], row["date"], row["status"]) == (f"{AFTER}T15:30:00", AFTER, "draft")


def test_move_draft_event_written_changes_nothing_and_gives_command(
    conn: sqlite3.Connection,
) -> None:
    event_id = add_event(conn, coach_event(status="written", calendar_uid="u1"))
    before = get_event(conn, event_id)
    result = call(conn, "move_draft_event", event_id=event_id, start_at=f"{AFTER}T15:30")
    assert result == {"command": f"uv run coach event move {event_id} {AFTER}T15:30"}
    assert get_event(conn, event_id) == before


def test_move_draft_event_written_repeating_is_rejected(conn: sqlite3.Connection) -> None:
    fields = {"kind": "checkin", "category": None, "repeat": "daily"}
    event_id = add_event(conn, coach_event(status="written", calendar_uid="u1", **fields))
    before = get_event(conn, event_id)
    with pytest.raises(ToolError, match="поставить заново"):
        call(conn, "move_draft_event", event_id=event_id, start_at=f"{AFTER}T15:30")
    assert get_event(conn, event_id) == before


def test_move_draft_event_written_bad_time_is_rejected(conn: sqlite3.Connection) -> None:
    event_id = add_event(conn, coach_event(status="written", calendar_uid="u1"))
    before = get_event(conn, event_id)
    with pytest.raises(ToolError):
        call(conn, "move_draft_event", event_id=event_id, start_at="завтра")
    with pytest.raises(ToolError):
        call(conn, "move_draft_event", event_id=event_id, start_at="2099-01-01T10:00")
    assert get_event(conn, event_id) == before


@pytest.mark.parametrize("status", ["cancelled", "removed"])
def test_move_draft_event_inactive_is_rejected(conn: sqlite3.Connection, status: str) -> None:
    event_id = add_event(conn, coach_event(status=status, calendar_uid="u1"))
    with pytest.raises(ToolError):
        call(conn, "move_draft_event", event_id=event_id, start_at=f"{AFTER}T15:30")


def test_move_draft_event_missing_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        call(conn, "move_draft_event", event_id=999, start_at=f"{AFTER}T15:30")


def test_move_draft_event_repeating_is_rejected(conn: sqlite3.Connection) -> None:
    draft_id = create(conn, kind="checkin", category=None, repeat="daily", survey="evening")[
        "draft_id"
    ]
    with pytest.raises(ToolError, match="поставить заново"):
        call(conn, "move_draft_event", event_id=draft_id, start_at=f"{AFTER}T15:30")


def test_get_agenda_returns_rows_with_statuses(conn: sqlite3.Connection) -> None:
    add_event(conn, coach_event(status="draft", title="Черновик"))
    add_event(conn, coach_event(status="written", calendar_uid="u1", title="Записано"))
    data = call(conn, "get_agenda", date_from="2026-10-10", date_to="2026-10-10")
    assert set(data) == {"rows", "truncated"}
    assert {r["title"]: r["status"] for r in data["rows"]} == {
        "Черновик": "draft",
        "Записано": "written",
    }


def test_get_agenda_filters_by_dates(conn: sqlite3.Connection) -> None:
    add_event(conn, coach_event(date="2026-10-09", start_at="2026-10-09T10:00:00"))
    inside = add_event(conn, coach_event(date="2026-10-10"))
    add_event(conn, coach_event(date="2026-10-12", start_at="2026-10-12T10:00:00"))
    data = call(conn, "get_agenda", date_from="2026-10-10", date_to="2026-10-11")
    assert [r["id"] for r in data["rows"]] == [inside]


def test_get_agenda_empty(conn: sqlite3.Connection) -> None:
    data = call(conn, "get_agenda", date_from="2026-10-10", date_to="2026-10-11")
    assert data == {"rows": [], "truncated": False}


def test_get_agenda_92_days_is_ok(conn: sqlite3.Connection) -> None:
    call(conn, "get_agenda", date_from="2026-10-01", date_to="2026-12-31")


def test_get_agenda_over_92_days_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        call(conn, "get_agenda", date_from="2026-10-01", date_to="2027-01-02")


def test_get_agenda_reversed_dates_are_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        call(conn, "get_agenda", date_from="2026-10-11", date_to="2026-10-10")


def test_get_agenda_bad_date_is_rejected(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        call(conn, "get_agenda", date_from="вчера", date_to="2026-10-10")


DAY = "2026-10-10"


def put(conn: sqlite3.Connection, day: str, **fields: Any) -> int:
    values = coach_event(date=day, start_at=f"{day}T10:00:00", end_at=f"{day}T11:00:00", **fields)
    return add_event(conn, values)


def test_snapshot_agenda_covers_minus_1_to_plus_7(conn: sqlite3.Connection) -> None:
    for day in ("2026-10-08", "2026-10-09", "2026-10-10", "2026-10-17", "2026-10-18"):
        put(conn, day)
    agenda = call(conn, "get_morning_snapshot", date=DAY)["agenda"]
    assert set(agenda) == {"rows", "truncated"}
    assert sorted(r["start_at"][:10] for r in agenda["rows"]) == [
        "2026-10-09",
        "2026-10-10",
        "2026-10-17",
    ]


def test_snapshot_agenda_has_only_draft_and_written(conn: sqlite3.Connection) -> None:
    for status in ("draft", "written", "cancelled", "removed"):
        put(conn, DAY, status=status)
    rows = call(conn, "get_morning_snapshot", date=DAY)["agenda"]["rows"]
    assert sorted(r["status"] for r in rows) == ["draft", "written"]


def test_snapshot_agenda_empty(conn: sqlite3.Connection) -> None:
    agenda = call(conn, "get_morning_snapshot", date=DAY)["agenda"]
    assert agenda == {"rows": [], "truncated": False}


def test_snapshot_with_20_long_events_fits_max_chars(conn: sqlite3.Connection) -> None:
    for i in range(20):
        day = f"2026-10-{10 + i % 8:02d}"
        put(conn, day, title="Длинное название " * 5, note="Очень длинная заметка " * 10)
    text = call_text(conn, "get_morning_snapshot", date=DAY)
    assert len(text) <= SNAPSHOT_MAX_CHARS


def tool_description(conn: sqlite3.Connection, name: str) -> str:
    server = build_server(db_file(conn))
    return next(t.description or "" for t in asyncio.run(server.list_tools()) if t.name == name)


def test_create_draft_event_description_names_both_limits(conn: sqlite3.Connection) -> None:
    text = tool_description(conn, "create_draft_event")
    assert "366" in text
    assert "14" in text


def test_create_draft_event_description_names_note_limit(conn: sqlite3.Connection) -> None:
    assert "500" in tool_description(conn, "create_draft_event")


@pytest.mark.parametrize("tool", ["get_agenda", "create_draft_event"])
def test_tool_description_names_every_kind(conn: sqlite3.Connection, tool: str) -> None:
    text = tool_description(conn, tool)
    assert [kind for kind in KINDS if kind not in text] == []
