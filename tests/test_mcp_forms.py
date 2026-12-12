"""Шаг П12, партия 2: инструменты MCP create_form, archive_form, get_forms, get_form_log."""

import asyncio
import json
import sqlite3
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp_fakes import call, db_file
from workload_fakes import coach_event

from ai_coach.mcp_server import build_server
from ai_coach.store.agenda import add_event
from ai_coach.store.forms import add_form_entry, get_form

SCORE = {"key": "score", "type": "scale", "label": "Самочувствие"}
TEMPERATURE = {
    "key": "temperature",
    "type": "number",
    "label": "Температура",
    "unit": "°C",
    "min": 34,
    "max": 43,
}
STOOL = {
    "key": "stool",
    "type": "choice",
    "label": "Стул",
    "options": ["норма", "жидкий", "твёрдый"],
}
SYMPTOMS = {
    "key": "symptoms",
    "type": "multi",
    "label": "Симптомы",
    "options": ["кашель", "насморк", "боль в горле"],
}


def create(conn: sqlite3.Connection, name: str = "temp", **fields: Any) -> Any:
    arguments = {"name": name, "title": "Температура", "fields": [SCORE, TEMPERATURE]} | fields
    return call(conn, "create_form", **arguments)


def form_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM forms").fetchone()[0]


def test_create_form_stores_definition(conn: sqlite3.Connection) -> None:
    create(conn)
    row = get_form(conn, "temp")
    assert row is not None
    assert (row["title"], row["archived_at"]) == ("Температура", None)
    assert json.loads(row["fields_json"])[1]["unit"] == "°C"


def test_create_form_twice_is_error_and_keeps_one_form(conn: sqlite3.Connection) -> None:
    create(conn)
    with pytest.raises(ToolError):
        create(conn)
    assert form_count(conn) == 1


def test_create_form_with_title_of_active_form_is_error(conn: sqlite3.Connection) -> None:
    create(conn)
    with pytest.raises(ToolError):
        create(conn, name="other")
    assert form_count(conn) == 1


def test_create_form_with_title_of_active_form_differing_by_spaces_is_error(
    conn: sqlite3.Connection,
) -> None:
    create(conn)
    with pytest.raises(ToolError):
        create(conn, name="other", title=" Температура ")
    assert form_count(conn) == 1


@pytest.mark.parametrize("other", ["температура", "ТЕМПЕРАТУРА", "Температура\t"])
def test_create_form_with_title_differing_by_case_is_error(
    conn: sqlite3.Connection, other: str
) -> None:
    create(conn)
    with pytest.raises(ToolError):
        create(conn, name="other", title=other)
    assert form_count(conn) == 1


def test_create_form_with_title_differing_by_inner_spaces_is_error(
    conn: sqlite3.Connection,
) -> None:
    create(conn, title="Сон утро")
    with pytest.raises(ToolError):
        create(conn, name="other", title="Сон  утро")
    assert form_count(conn) == 1


@pytest.mark.parametrize("title", ["вечер", "Самочувствие", " ФОКУС ", "напоминание", "who-5"])
def test_create_form_with_title_of_ready_survey_is_error(
    conn: sqlite3.Connection, title: str
) -> None:
    with pytest.raises(ToolError, match="Форма с таким названием уже есть"):
        create(conn, title=title)
    assert form_count(conn) == 0


def test_create_form_commits_and_closes_transaction(conn: sqlite3.Connection) -> None:
    create(conn)
    assert conn.in_transaction is False
    assert form_count(conn) == 1


def test_create_form_error_leaves_no_transaction_and_no_row(conn: sqlite3.Connection) -> None:
    create(conn)
    with pytest.raises(ToolError):
        create(conn, name="other")
    assert conn.in_transaction is False
    assert form_count(conn) == 1


def test_create_form_with_title_of_archived_form_is_stored(conn: sqlite3.Connection) -> None:
    create(conn)
    call(conn, "archive_form", name="temp")
    create(conn, name="other")
    assert get_form(conn, "other") is not None


def test_create_form_trims_title(conn: sqlite3.Connection) -> None:
    create(conn, title="  Температура ")
    row = get_form(conn, "temp")
    assert row is not None
    assert row["title"] == "Температура"


def test_create_form_taken_name_error_keeps_old_text(conn: sqlite3.Connection) -> None:
    create(conn)
    with pytest.raises(ToolError, match="уже есть"):
        create(conn, title="Другая")


def test_create_form_with_bad_name_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        create(conn, name="my temp")
    assert form_count(conn) == 0


def test_create_form_with_ready_survey_name_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        create(conn, name="feel")
    assert form_count(conn) == 0


def test_create_form_with_scale_without_poles_is_error(conn: sqlite3.Connection) -> None:
    field = {"key": "energy", "type": "scale", "label": "Энергия"}
    with pytest.raises(ToolError):
        create(conn, fields=[field])
    assert form_count(conn) == 0


def test_create_form_with_scale_poles_stores_them(conn: sqlite3.Connection) -> None:
    field = {
        "key": "energy",
        "type": "scale",
        "label": "Энергия",
        "low": "плохо",
        "high": "хорошо",
    }
    create(conn, fields=[field])
    stored = call(conn, "get_forms")["rows"][0]["fields"][0]
    assert (stored["low"], stored["high"]) == ("плохо", "хорошо")


def test_create_form_with_unit_on_scale_is_error(conn: sqlite3.Connection) -> None:
    field = {"key": "score", "type": "scale", "label": "Самочувствие", "unit": "балл"}
    with pytest.raises(ToolError):
        create(conn, fields=[field])
    assert form_count(conn) == 0


def test_archive_unknown_form_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        call(conn, "archive_form", name="нет")


def test_archive_form_sets_archived_at(conn: sqlite3.Connection) -> None:
    create(conn)
    call(conn, "archive_form", name="temp")
    row = get_form(conn, "temp")
    assert row is not None
    assert row["archived_at"] is not None


def test_get_forms_without_forms_is_empty(conn: sqlite3.Connection) -> None:
    assert call(conn, "get_forms") == {"rows": [], "truncated": False}


def test_get_forms_gives_fields_as_object(conn: sqlite3.Connection) -> None:
    create(conn)
    row = call(conn, "get_forms")["rows"][0]
    assert row["name"] == "temp"
    assert [f["key"] for f in row["fields"]] == ["score", "temperature"]
    assert "fields_json" not in row


def test_get_forms_gives_options_of_choice_as_list(conn: sqlite3.Connection) -> None:
    create(conn, name="stool", title="Стул", fields=[STOOL])
    field = call(conn, "get_forms")["rows"][0]["fields"][0]
    assert field["options"] == ["норма", "жидкий", "твёрдый"]


def test_create_form_with_multi_stores_options(conn: sqlite3.Connection) -> None:
    create(conn, name="sick", title="Симптомы", fields=[SYMPTOMS])
    field = call(conn, "get_forms")["rows"][0]["fields"][0]
    assert (field["type"], field["options"]) == ("multi", ["кашель", "насморк", "боль в горле"])


def test_create_form_with_multi_of_one_option_is_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(ToolError):
        create(conn, name="sick", fields=[SYMPTOMS | {"options": ["кашель"]}])
    assert form_count(conn) == 0


def test_create_form_with_multi_of_nine_options_is_error(conn: sqlite3.Connection) -> None:
    options = [f"вариант {i}" for i in range(9)]
    with pytest.raises(ToolError):
        create(conn, name="sick", fields=[SYMPTOMS | {"options": options}])
    assert form_count(conn) == 0


def test_create_form_with_multi_of_eight_options_is_stored(conn: sqlite3.Connection) -> None:
    options = [f"вариант {i}" for i in range(8)]
    create(conn, name="sick", fields=[SYMPTOMS | {"options": options}])
    assert form_count(conn) == 1


def test_create_form_description_names_multi_and_its_limits(conn: sqlite3.Connection) -> None:
    server = build_server(db_file(conn))
    tools = asyncio.run(server.list_tools())
    text = next(t.description or "" for t in tools if t.name == "create_form")
    assert "multi" in text
    assert "8 вариантов" in text


def test_get_form_log_gives_multi_values_as_list(conn: sqlite3.Connection) -> None:
    create(conn, name="sick", title="Симптомы", fields=[SYMPTOMS])
    event_id = add_event(conn, coach_event(kind="checkin", category=None, survey="form:sick"))
    add_form_entry(
        conn,
        {
            "date": "2026-11-15",
            "time": "09:00:00",
            "event_id": event_id,
            "form": "sick",
            "values_json": json.dumps({"symptoms": ["кашель", "насморк"]}),
            "text": None,
        },
    )
    rows = call(conn, "get_form_log", date_from="2026-11-15", date_to="2026-11-15")["rows"]
    assert rows[0]["values"] == {"symptoms": ["кашель", "насморк"]}


def test_get_forms_skips_archived_form(conn: sqlite3.Connection) -> None:
    create(conn, name="temp")
    create(conn, name="stool", title="Стул", fields=[STOOL])
    call(conn, "archive_form", name="temp")
    assert [r["name"] for r in call(conn, "get_forms")["rows"]] == ["stool"]


def test_get_form_log_without_entries_is_empty(conn: sqlite3.Connection) -> None:
    create(conn)
    result = call(conn, "get_form_log", date_from="2026-11-01", date_to="2026-11-30")
    assert result == {"rows": [], "truncated": False}


def test_get_form_log_gives_entry_with_values_as_object(conn: sqlite3.Connection) -> None:
    create(conn)
    event_id = add_event(conn, coach_event(kind="checkin", category=None, survey="form:temp"))
    add_form_entry(
        conn,
        {
            "date": "2026-11-15",
            "time": "09:00:00",
            "event_id": event_id,
            "form": "temp",
            "values_json": json.dumps({"temperature": 37.2}),
            "text": "знобит",
        },
    )
    rows = call(conn, "get_form_log", date_from="2026-11-15", date_to="2026-11-15")["rows"]
    assert len(rows) == 1
    assert (rows[0]["form"], rows[0]["event_id"], rows[0]["text"]) == ("temp", event_id, "знобит")
    assert rows[0]["values"] == {"temperature": 37.2}
