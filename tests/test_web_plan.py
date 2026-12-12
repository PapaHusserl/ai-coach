"""Правка плана из пульта: apply_event (шаг П4, партия 1)."""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from workload_fakes import FakeCalendarWriter, coach_event

from ai_coach.store.agenda import add_event, get_event, list_events
from ai_coach.web.errors import MarkError, NoEvent
from ai_coach.workload import CalendarError, WorkloadConfigError

NOW = datetime(2026, 10, 11, 12, 0, 0)
DAY = "2026-10-10"


def apply(conn: sqlite3.Connection, payload: dict[str, Any], writer: Any = None) -> Any:
    from ai_coach.web.plan import apply_event

    def factory() -> Any:
        if writer is None:
            raise AssertionError("писатель не должен вызываться")
        return writer

    return apply_event(conn, payload, NOW, factory)


def stored(conn: sqlite3.Connection, **fields: Any) -> int:
    event_id = add_event(conn, coach_event(**fields))
    conn.commit()
    return event_id


def move(event_id: int, start_at: str) -> dict[str, Any]:
    return {"action": "move", "id": event_id, "date": DAY, "start_at": start_at}


def resize(event_id: int, end_at: str) -> dict[str, Any]:
    return {"action": "resize", "id": event_id, "date": DAY, "end_at": end_at}


def create(**fields: Any) -> dict[str, Any]:
    return {
        "action": "create",
        "kind": "task",
        "title": "Новый пункт",
        "start_at": "2026-10-11T15:00:00",
        "end_at": "2026-10-11T15:30:00",
        "category": "work",
    } | fields


def test_move_draft_updates_row_without_writer(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    result = apply(conn, move(event_id, "2026-10-11T15:30:00"))
    assert result == {
        "start_at": "2026-10-11T15:30:00",
        "end_at": "2026-10-11T17:30:00",
        "date": "2026-10-11",
    }
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["start_at"], row["date"]) == ("2026-10-11T15:30:00", "2026-10-11")


def test_move_written_goes_to_calendar_then_database(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1")
    writer = FakeCalendarWriter()
    apply(conn, move(event_id, "2026-10-11T15:30:00"), writer)
    assert writer.moved == [("u1", "2026-10-11T15:30:00", "2026-10-11T17:30:00")]
    row = get_event(conn, event_id)
    assert row is not None
    assert row["start_at"] == "2026-10-11T15:30:00"


def test_move_written_writer_error_keeps_database_and_gives_text(
    conn: sqlite3.Connection,
) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1")
    before = get_event(conn, event_id)
    with pytest.raises(MarkError, match="календарь сломан"):
        apply(
            conn,
            move(event_id, "2026-10-11T15:30:00"),
            FakeCalendarWriter(CalendarError("календарь сломан")),
        )
    assert get_event(conn, event_id) == before


def test_move_written_without_calendar_config_is_mark_error(conn: sqlite3.Connection) -> None:
    from ai_coach.web.plan import apply_event

    event_id = stored(conn, status="written", calendar_uid="u1")

    def factory() -> Any:
        raise WorkloadConfigError("Календарь коуча не задан.")

    with pytest.raises(MarkError, match="Календарь коуча не задан"):
        apply_event(conn, move(event_id, "2026-10-11T15:30:00"), NOW, factory)


def test_move_repeating_is_mark_error(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="checkin", category=None, repeat="daily")
    with pytest.raises(MarkError, match="повторяющееся"):
        apply(conn, move(event_id, "2026-10-11T15:30:00"))


def test_move_unknown_event_is_no_event(conn: sqlite3.Connection) -> None:
    with pytest.raises(NoEvent):
        apply(conn, move(999, "2026-10-11T15:30:00"))


@pytest.mark.parametrize("status", ["cancelled", "removed"])
def test_move_inactive_event_is_mark_error(conn: sqlite3.Connection, status: str) -> None:
    event_id = stored(conn, status=status, calendar_uid="u1")
    with pytest.raises(MarkError):
        apply(conn, move(event_id, "2026-10-11T15:30:00"))


def test_resize_draft_changes_only_end(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    result = apply(conn, resize(event_id, "2026-10-10T13:00:00"))
    assert result == {
        "start_at": "2026-10-10T10:00:00",
        "end_at": "2026-10-10T13:00:00",
        "date": DAY,
    }
    row = get_event(conn, event_id)
    assert row is not None
    assert (row["start_at"], row["end_at"]) == ("2026-10-10T10:00:00", "2026-10-10T13:00:00")


def test_resize_written_gives_calendar_new_end(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u2")
    writer = FakeCalendarWriter()
    apply(conn, resize(event_id, "2026-10-10T11:00:00"), writer)
    assert writer.moved == [("u2", "2026-10-10T10:00:00", "2026-10-10T11:00:00")]
    row = get_event(conn, event_id)
    assert row is not None
    assert row["end_at"] == "2026-10-10T11:00:00"


@pytest.mark.parametrize("end_at", ["2026-10-10T10:00:00", "2026-10-10T09:00:00"])
def test_resize_end_not_after_start_is_mark_error(conn: sqlite3.Connection, end_at: str) -> None:
    event_id = stored(conn)
    before = get_event(conn, event_id)
    with pytest.raises(MarkError):
        apply(conn, resize(event_id, end_at))
    assert get_event(conn, event_id) == before


def test_resize_repeating_is_mark_error(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="checkin", category=None, repeat="daily")
    with pytest.raises(MarkError, match="повторяющееся"):
        apply(conn, resize(event_id, "2026-10-10T13:00:00"))


def test_create_writes_draft_to_calendar_and_marks_written(conn: sqlite3.Connection) -> None:
    writer = FakeCalendarWriter()
    result = apply(conn, create(), writer)
    assert result["status"] == "written"
    row = get_event(conn, result["id"])
    assert row is not None
    assert (row["status"], row["calendar_uid"], row["title"]) == (
        "written",
        "fake-uid-1",
        "Новый пункт",
    )
    assert len(writer.written) == 1


def test_create_calendar_error_leaves_draft_with_text(conn: sqlite3.Connection) -> None:
    result = apply(conn, create(), FakeCalendarWriter(CalendarError("календарь сломан")))
    assert result["status"] == "draft"
    assert "календарь сломан" in result["error"]
    row = get_event(conn, result["id"])
    assert row is not None
    assert (row["status"], row["calendar_uid"]) == ("draft", None)


def test_create_without_calendar_config_leaves_draft_with_text(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.web.plan import apply_event

    def factory() -> Any:
        raise WorkloadConfigError("Календарь коуча не задан.")

    result = apply_event(conn, create(), NOW, factory)
    assert result["status"] == "draft"
    assert "Календарь коуча не задан" in result["error"]
    row = get_event(conn, result["id"])
    assert row is not None
    assert row["status"] == "draft"


@pytest.mark.parametrize("kind", ["training", "practice"])
def test_create_kind_outside_pult_list_is_mark_error(conn: sqlite3.Connection, kind: str) -> None:
    with pytest.raises(MarkError, match="kind: .*чек-ин"):
        apply(conn, create(kind=kind, category=None), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


@pytest.mark.parametrize("title", [5, ["a"]])
def test_create_non_string_title_is_mark_error(conn: sqlite3.Connection, title: Any) -> None:
    with pytest.raises(MarkError, match="title: нужна строка."):
        apply(conn, create(title=title), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def test_default_writer_without_coach_calendar_is_config_error() -> None:
    from ai_coach.web.plan import default_writer

    with pytest.raises(WorkloadConfigError, match="Календарь коуча не задан"):
        default_writer()


def test_default_writer_uses_coach_calendar_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai_coach.web import plan

    config = tmp_path / "coach-calendar.toml"
    config.write_text('[coach]\ncalendar = "Коуч"\n', encoding="utf-8")
    monkeypatch.setenv("AI_COACH_WORKLOAD_CONFIG", str(config))
    names: list[str] = []

    class Spy:
        def __init__(self, name: str) -> None:
            names.append(name)

    monkeypatch.setattr(plan, "CalendarWriter", Spy)
    assert isinstance(plan.default_writer(), Spy)
    assert names == ["Коуч"]


def test_create_invalid_is_mark_error_and_adds_nothing(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError):
        apply(conn, create(title="  "), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def test_create_end_not_after_start_is_mark_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError):
        apply(conn, create(end_at="2026-10-11T15:00:00"), FakeCalendarWriter())


def test_resize_without_end_at_is_mark_error_and_keeps_row(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    before = get_event(conn, event_id)
    with pytest.raises(MarkError):
        apply(conn, {"action": "resize", "id": event_id, "date": DAY})
    assert get_event(conn, event_id) == before


def test_huge_id_is_mark_error_with_text(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError, match="id: нужен номер события.") as raised:
        apply(conn, move(2**70, "2026-10-11T15:30:00"))
    assert type(raised.value) is MarkError


@pytest.mark.parametrize("bad_id", ["1", "7", True])
def test_non_integer_id_is_plain_mark_error_not_no_event(
    conn: sqlite3.Connection, bad_id: Any
) -> None:
    event_id = stored(conn)
    before = get_event(conn, event_id)
    with pytest.raises(MarkError) as raised:
        apply(conn, move(bad_id, "2026-10-11T15:30:00"))
    assert type(raised.value) is MarkError
    assert event_id == 1
    assert get_event(conn, 1) == before


def test_default_writer_config_error_has_exact_text() -> None:
    from ai_coach.web.plan import default_writer

    with pytest.raises(WorkloadConfigError) as raised:
        default_writer()
    assert str(raised.value) == "Календарь коуча не задан: добавь [coach] calendar в workload.toml."


def test_id_equal_to_sqlite_limit_is_no_event_not_mark_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(NoEvent):
        apply(conn, move(2**63 - 1, "2026-10-11T15:30:00"))


def test_huge_id_mark_error_text_is_exact(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError) as raised:
        apply(conn, move(2**70, "2026-10-11T15:30:00"))
    assert str(raised.value) == "id: нужен номер события."


def test_move_ignores_end_at_from_payload(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    before = get_event(conn, event_id)
    assert before is not None
    length = datetime.fromisoformat(before["end_at"]) - datetime.fromisoformat(before["start_at"])
    payload = move(event_id, "2026-10-11T15:30:00") | {"end_at": "2026-10-11T23:00:00"}
    apply(conn, payload)
    row = get_event(conn, event_id)
    assert row is not None
    assert datetime.fromisoformat(row["end_at"]) == datetime(2026, 10, 11, 15, 30) + length


def test_move_without_start_at_reports_empty_value(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    with pytest.raises(MarkError) as raised:
        apply(conn, {"action": "move", "id": event_id, "date": DAY})
    assert str(raised.value) == "start_at: нужно YYYY-MM-DDTHH:MM, получено: ''"


def test_resize_without_end_at_mark_error_text_is_exact(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    with pytest.raises(MarkError) as raised:
        apply(conn, {"action": "resize", "id": event_id, "date": DAY})
    assert str(raised.value) == "end_at: нужно время конца."


def test_create_bad_kind_mark_error_text_is_exact(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError) as raised:
        apply(conn, create(kind="training", category=None), FakeCalendarWriter())
    assert str(raised.value) == "kind: задача, фокус, отдых, еда или чек-ин."


def test_create_checkin_with_survey_writes_event_with_survey(conn: sqlite3.Connection) -> None:
    writer = FakeCalendarWriter()
    result = apply(conn, create(kind="checkin", survey="feel", category=None), writer)
    assert result["status"] == "written"
    row = get_event(conn, result["id"])
    assert row is not None
    assert (row["kind"], row["survey"]) == ("checkin", "feel")
    assert len(writer.written) == 1


def test_create_checkin_without_survey_is_mark_error_and_adds_nothing(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(MarkError, match="survey"):
        apply(conn, create(kind="checkin", category=None), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def test_create_checkin_with_unknown_survey_is_mark_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError, match="survey"):
        apply(conn, create(kind="checkin", survey="мусор", category=None), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def test_create_task_with_survey_is_mark_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError, match="survey только у checkin"):
        apply(conn, create(survey="feel"), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def put_form(conn: sqlite3.Connection, name: str = "temp") -> None:
    from ai_coach.store.forms import add_form

    fields = '[{"key": "temperature", "type": "number", "label": "Температура"}]'
    add_form(
        conn,
        {
            "name": name,
            "title": "Температура",
            "fields_json": fields,
            "created_at": "2026-10-10 08:00:00",
        },
    )
    conn.commit()


def test_create_checkin_with_form_writes_event_with_form_survey(conn: sqlite3.Connection) -> None:
    put_form(conn)
    result = apply(
        conn, create(kind="checkin", survey="form:temp", category=None), FakeCalendarWriter()
    )
    row = get_event(conn, result["id"])
    assert row is not None
    assert (row["kind"], row["survey"]) == ("checkin", "form:temp")


def test_create_checkin_with_unknown_form_is_mark_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError):
        apply(conn, create(kind="checkin", survey="form:temp", category=None), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def test_create_checkin_with_archived_form_is_mark_error(conn: sqlite3.Connection) -> None:
    from ai_coach.store.forms import archive_form

    put_form(conn)
    archive_form(conn, "temp", "2026-10-10 09:00:00")
    conn.commit()
    with pytest.raises(MarkError):
        apply(conn, create(kind="checkin", survey="form:temp", category=None), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


@pytest.mark.parametrize("kind", ["task", "focus", "rest", "meal"])
def test_create_non_checkin_with_form_writes_form_survey(
    conn: sqlite3.Connection, kind: str
) -> None:
    put_form(conn)
    category = "work" if kind == "task" else None
    result = apply(
        conn, create(kind=kind, survey="form:temp", category=category), FakeCalendarWriter()
    )
    row = get_event(conn, result["id"])
    assert row is not None
    assert (row["kind"], row["survey"]) == (kind, "form:temp")


def test_create_task_with_archived_form_is_mark_error(conn: sqlite3.Connection) -> None:
    from ai_coach.store.forms import archive_form

    put_form(conn)
    archive_form(conn, "temp", "2026-10-10 09:00:00")
    conn.commit()
    with pytest.raises(MarkError):
        apply(conn, create(survey="form:temp"), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def test_create_focus_with_unknown_form_is_mark_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError):
        apply(conn, create(kind="focus", survey="form:temp", category=None), FakeCalendarWriter())
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def note(event_id: int, text: Any) -> dict[str, Any]:
    return {"action": "note", "id": event_id, "note": text}


def test_create_with_note_stores_note(conn: sqlite3.Connection) -> None:
    result = apply(conn, create(note="взять ключи"), FakeCalendarWriter())
    row = get_event(conn, result["id"])
    assert row is not None
    assert row["note"] == "взять ключи"


def test_create_non_string_note_is_mark_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError) as raised:
        apply(conn, create(note=5), FakeCalendarWriter())
    assert str(raised.value) == "note: нужна строка."
    assert list_events(conn, "2026-01-01", "2027-12-31") == []


def test_note_draft_updates_database_without_writer(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, note="старая")
    apply(conn, note(event_id, "взять ключи"))
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "взять ключи"


def test_note_written_gives_writer_the_note_and_updates_database(
    conn: sqlite3.Connection,
) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1")
    writer = FakeCalendarWriter()
    apply(conn, note(event_id, "взять ключи"), writer)
    assert writer.noted == [("u1", "взять ключи")]
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "взять ключи"


def test_note_written_writer_error_keeps_old_note(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1", note="прежняя")
    with pytest.raises(MarkError, match="календарь сломан"):
        apply(conn, note(event_id, "новая"), FakeCalendarWriter(CalendarError("календарь сломан")))
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "прежняя"


def test_note_empty_string_makes_note_null(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, note="была")
    apply(conn, note(event_id, "  "))
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] is None


def test_note_of_repeating_event_is_mark_error(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="checkin", category=None, repeat="daily", note="общая")
    with pytest.raises(MarkError, match="у повтора заметку не правят."):
        apply(conn, note(event_id, "новая"))
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "общая"


def test_note_over_500_is_mark_error_and_keeps_note(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, note="прежняя")
    with pytest.raises(MarkError, match="Заметка не длиннее 500 знаков."):
        apply(conn, note(event_id, "я" * 501))
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "прежняя"


def test_note_of_exactly_500_is_accepted(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    apply(conn, note(event_id, "я" * 500))
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == "я" * 500


def test_note_of_repeating_event_text_is_exact(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="checkin", category=None, repeat="daily")
    with pytest.raises(MarkError) as raised:
        apply(conn, note(event_id, "новая"))
    assert str(raised.value) == "у повтора заметку не правят."


def test_note_written_empty_gives_writer_empty_string(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="written", calendar_uid="u1", note="была")
    writer = FakeCalendarWriter()
    apply(conn, note(event_id, "  "), writer)
    assert writer.noted == [("u1", "")]


def test_note_result_has_exactly_id_and_note(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    assert apply(conn, note(event_id, "взять ключи")) == {"id": event_id, "note": "взять ключи"}


def test_note_result_for_empty_note_is_none(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, note="была")
    assert apply(conn, note(event_id, "")) == {"id": event_id, "note": None}


def test_note_removed_is_mark_error(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, status="removed", calendar_uid="u1")
    with pytest.raises(MarkError, match="removed"):
        apply(conn, note(event_id, "x"))


def test_note_non_string_is_mark_error(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    with pytest.raises(MarkError) as raised:
        apply(conn, note(event_id, 5))
    assert str(raised.value) == "note: нужна строка."


def test_note_unknown_event_is_no_event(conn: sqlite3.Connection) -> None:
    with pytest.raises(NoEvent):
        apply(conn, note(999, "текст"))


def test_create_bad_title_mark_error_text_is_exact(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError) as raised:
        apply(conn, create(title=5), FakeCalendarWriter())
    assert str(raised.value) == "title: нужна строка."


def test_create_checks_date_window_against_now_not_real_today(conn: sqlite3.Connection) -> None:
    payload = create(start_at="2026-09-20T15:00:00", end_at="2026-09-20T15:30:00")
    apply(conn, payload, FakeCalendarWriter())
    assert len(list_events(conn, "2026-01-01", "2027-12-31")) == 1


def test_unknown_action_mark_error_text_is_exact(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError) as raised:
        apply(conn, {"action": "delete", "id": 1, "date": DAY})
    assert str(raised.value) == "action: move, resize, create, note или survey."


LONG_NOTE = "я" * 700


@pytest.mark.parametrize("status", ["draft", "written"])
@pytest.mark.parametrize("make", [move, resize])
def test_move_resize_keep_old_long_note(conn: sqlite3.Connection, status: str, make: Any) -> None:
    event_id = stored(conn, status=status, calendar_uid="u1", note=LONG_NOTE)
    arg = "2026-10-11T15:30:00" if make is move else "2026-10-10T13:00:00"
    apply(conn, make(event_id, arg), FakeCalendarWriter())
    row = get_event(conn, event_id)
    assert row is not None
    assert row["note"] == LONG_NOTE


NOT_ACTION = r"^(?!action:)"  # отказ по делу, а не «неизвестное действие»


def survey(event_id: int, value: Any) -> dict[str, Any]:
    return {"action": "survey", "id": event_id, "survey": value}


def survey_of(conn: sqlite3.Connection, event_id: int) -> Any:
    row = get_event(conn, event_id)
    assert row is not None
    return row["survey"]


@pytest.mark.parametrize("kind", ["task", "focus", "rest", "meal", "checkin"])
def test_survey_sets_form_without_writer_for_each_pult_kind(
    conn: sqlite3.Connection, kind: str
) -> None:
    put_form(conn)
    category = "work" if kind == "task" else None
    event_id = stored(
        conn, kind=kind, category=category, survey="feel" if kind == "checkin" else None
    )
    assert apply(conn, survey(event_id, "form:temp")) == {"id": event_id, "survey": "form:temp"}
    assert survey_of(conn, event_id) == "form:temp"


def test_survey_written_event_does_not_call_writer(conn: sqlite3.Connection) -> None:
    put_form(conn)
    event_id = stored(conn, status="written", calendar_uid="u1")
    writer = FakeCalendarWriter()
    apply(conn, survey(event_id, "form:temp"), writer)
    assert (writer.written, writer.moved, writer.noted, writer.removed) == ([], [], [], [])
    assert survey_of(conn, event_id) == "form:temp"


def test_survey_none_removes_form_and_result_has_none(conn: sqlite3.Connection) -> None:
    put_form(conn)
    event_id = stored(conn, survey="form:temp")
    assert apply(conn, survey(event_id, None)) == {"id": event_id, "survey": None}
    assert survey_of(conn, event_id) is None


def test_survey_checkin_to_ready_survey(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="checkin", category=None, survey="feel")
    assert apply(conn, survey(event_id, "evening")) == {"id": event_id, "survey": "evening"}


def test_survey_checkin_none_is_mark_error_and_keeps_survey(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="checkin", category=None, survey="feel")
    with pytest.raises(MarkError, match=NOT_ACTION):
        apply(conn, survey(event_id, None))
    assert survey_of(conn, event_id) == "feel"


@pytest.mark.parametrize("kind", ["training", "practice", "sleep"])
def test_survey_kind_outside_pult_list_is_mark_error(conn: sqlite3.Connection, kind: str) -> None:
    put_form(conn)
    event_id = stored(conn, kind=kind, category=None)
    with pytest.raises(MarkError, match=NOT_ACTION):
        apply(conn, survey(event_id, "form:temp"))
    assert survey_of(conn, event_id) is None


def test_survey_unknown_form_is_mark_error_and_keeps_survey(conn: sqlite3.Connection) -> None:
    put_form(conn)
    event_id = stored(conn, survey="form:temp")
    with pytest.raises(MarkError, match=NOT_ACTION):
        apply(conn, survey(event_id, "form:нет"))
    assert survey_of(conn, event_id) == "form:temp"


def test_survey_archived_form_is_mark_error(conn: sqlite3.Connection) -> None:
    from ai_coach.store.forms import archive_form

    put_form(conn)
    archive_form(conn, "temp", "2026-10-10 09:00:00")
    conn.commit()
    event_id = stored(conn)
    with pytest.raises(MarkError, match=NOT_ACTION):
        apply(conn, survey(event_id, "form:temp"))
    assert survey_of(conn, event_id) is None


def test_survey_form_on_cooking_is_mark_error_and_keeps_survey(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import COOKING

    put_form(conn)
    event_id = stored(conn, kind="meal", category=None, title=COOKING)
    with pytest.raises(MarkError, match="у «Готовки» формы нет"):
        apply(conn, survey(event_id, "form:temp"))
    assert survey_of(conn, event_id) is None


def test_survey_none_on_cooking_is_allowed(conn: sqlite3.Connection) -> None:
    from ai_coach.web.marks import COOKING

    put_form(conn)
    event_id = stored(conn, kind="meal", category=None, title=COOKING, survey="form:temp")
    assert apply(conn, survey(event_id, None)) == {"id": event_id, "survey": None}
    assert survey_of(conn, event_id) is None


def test_survey_ready_survey_on_task_is_mark_error(conn: sqlite3.Connection) -> None:
    event_id = stored(conn)
    with pytest.raises(MarkError, match=NOT_ACTION):
        apply(conn, survey(event_id, "evening"))


def test_survey_unknown_event_is_no_event(conn: sqlite3.Connection) -> None:
    with pytest.raises(NoEvent):
        apply(conn, survey(999, "form:temp"))


def test_survey_removed_event_is_mark_error(conn: sqlite3.Connection) -> None:
    put_form(conn)
    event_id = stored(conn, status="removed", calendar_uid="u1")
    with pytest.raises(MarkError, match="removed"):
        apply(conn, survey(event_id, "form:temp"))


def test_survey_non_integer_id_is_mark_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(MarkError, match=r"^id: "):
        apply(conn, {"action": "survey", "id": "1", "survey": None})


def test_survey_kind_outside_pult_list_error_text(conn: sqlite3.Connection) -> None:
    event_id = stored(conn, kind="training", category=None)
    with pytest.raises(MarkError) as err:
        apply(conn, survey(event_id, "form:temp"))
    assert str(err.value) == "survey: форму меняют у задачи, фокуса, отдыха, еды или чек-ина."


@pytest.mark.parametrize("value", [5, ["form:temp"], {"a": 1}])
def test_survey_non_string_value_is_mark_error_with_text(
    conn: sqlite3.Connection, value: Any
) -> None:
    event_id = stored(conn, survey="form:temp")
    with pytest.raises(MarkError) as err:
        apply(conn, survey(event_id, value))
    assert str(err.value) == "survey: нужна строка или null."
    assert survey_of(conn, event_id) == "form:temp"


def test_survey_of_repeating_event_changes_stored_row(conn: sqlite3.Connection) -> None:
    put_form(conn)
    event_id = stored(conn, kind="checkin", category=None, repeat="daily", survey="feel")
    apply(conn, survey(event_id, "form:temp"))
    assert survey_of(conn, event_id) == "form:temp"
