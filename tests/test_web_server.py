"""HTTP-сервер пульта: /api/day, /static, методы, ошибки (шаг П1, партия 2)."""

import http.client
import importlib
import json
import socket
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import quote

import pytest
from garmin_fakes import FakeGarmin
from workload_fakes import coach_event

from ai_coach.store.agenda import add_event
from ai_coach.store.db import open_db
from ai_coach.store.plans import add_planned_workout
from ai_coach.web import server as server_module
from ai_coach.web.server import lan_address, make_server


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "coach.db"


@pytest.fixture
def port(db_path: Path) -> Iterator[int]:
    server = make_server("127.0.0.1", 0, db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def request(port: int, path: str, method: str = "GET") -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def test_api_day_returns_json(port: int) -> None:
    status, body = request(port, "/api/day?date=2026-11-07")
    assert status == 200
    data = json.loads(body)
    assert data["items"] == []
    assert data["meetings"] == []


def test_api_day_without_date_is_today(port: int) -> None:
    status, body = request(port, "/api/day")
    assert status == 200
    assert "items" in json.loads(body)


def test_api_day_garbage_date_is_400_with_text(port: int) -> None:
    status, body = request(port, "/api/day?date=" + quote("мусор"))
    assert status == 400
    assert "date" in body.decode()


def test_api_screen_returns_json(
    port: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "w.toml"
    config.write_text('[calendar]\nwork = ["Work"]\n', encoding="utf-8")
    monkeypatch.setenv("AI_COACH_WORKLOAD_CONFIG", str(config))
    status, body = request(port, "/api/screen?date=2026-11-12")
    assert status == 200
    assert json.loads(body) == {"missing": "config"}


def test_api_screen_without_date_is_200(
    port: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "w.toml"
    config.write_text('[calendar]\nwork = ["Work"]\n', encoding="utf-8")
    monkeypatch.setenv("AI_COACH_WORKLOAD_CONFIG", str(config))
    status, _ = request(port, "/api/screen")
    assert status == 200


def test_api_screen_garbage_date_is_400_with_text(port: int) -> None:
    status, body = request(port, "/api/screen?date=" + quote("мусор"))
    assert status == 400
    assert body.decode() == "date: нужна дата YYYY-MM-DD."


def test_api_weather_returns_json(port: int, monkeypatch: pytest.MonkeyPatch) -> None:
    from ai_coach import location, weather
    from ai_coach.web import weather as web_weather

    importlib.reload(web_weather)  # место и кэш погоды - модульные
    today = datetime.now().date()
    days = [(today + timedelta(days=i)).isoformat() for i in range(7)]
    answer = {
        "utc_offset_seconds": 3600,
        "current": {
            "time": f"{days[0]}T14:00",
            "temperature_2m": 3.7,
            "apparent_temperature": 0.3,
            "weather_code": 2,
            "wind_speed_10m": 3.09,
            "pressure_msl": 1015.4,
        },
        "daily": {
            "time": days,
            "weather_code": [3] * 7,
            "temperature_2m_max": [5.6] * 7,
            "temperature_2m_min": [1.9] * 7,
            "precipitation_probability_max": [88] * 7,
        },
    }
    monkeypatch.setattr(location, "read_place", lambda *_, **__: location.Place(52.52, 13.41))
    monkeypatch.setattr(weather, "fetch_forecast", lambda place: answer)
    try:
        status, body = request(port, "/api/weather")
    finally:
        importlib.reload(web_weather)
    assert status == 200
    assert json.loads(body)["current"]["temperature"] == 3.7


def test_api_weather_far_past_date_is_missing_range(port: int) -> None:
    status, body = request(port, "/api/weather?date=2020-01-01")
    assert status == 200
    assert json.loads(body) == {"missing": "range"}


def test_api_weather_garbage_date_is_400_with_text(port: int) -> None:
    status, body = request(port, "/api/weather?date=" + quote("мусор"))
    assert status == 400
    assert body.decode() == "date: нужна дата YYYY-MM-DD."


def test_api_reminders_empty_is_object_with_list(port: int) -> None:
    status, body = request(port, "/api/reminders")
    assert status == 200
    assert json.loads(body) == {"reminders": []}


def test_api_reminders_returns_wake_reminder(
    port: int, db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai_coach.store.wake import set_wake

    fixed_now = datetime(2026, 12, 10, 12, 0, 0)

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> "FixedDatetime":
            return cls.fromisoformat(fixed_now.isoformat())

    monkeypatch.setattr(server_module, "datetime", FixedDatetime)
    woke = fixed_now - timedelta(minutes=40)  # окно 1: от 30 до 60 мин после подъёма
    at = woke.isoformat(sep=" ", timespec="seconds")
    conn = open_db(db_path)
    try:
        set_wake(conn, woke.date().isoformat(), at, at)
        conn.commit()
    finally:
        conn.close()
    status, body = request(port, "/api/reminders")
    assert status == 200
    assert json.loads(body) == {
        "reminders": [
            {
                "key": f"wake-{woke.date().isoformat()}-1",
                "text": "Пора пройти тест реакции.",
                "path": "/?pvt=1",
            }
        ]
    }


def test_static_dotdot_is_404(port: int) -> None:
    status, _ = request(port, "/static/../x")
    assert status == 404


def test_static_missing_file_is_404(port: int) -> None:
    status, _ = request(port, "/static/nope.js")
    assert status == 404


def test_unknown_path_is_404(port: int) -> None:
    status, _ = request(port, "/nope")
    assert status == 404


@pytest.mark.parametrize("method", ["PUT", "DELETE", "PATCH"])
def test_non_get_is_405(port: int, method: str) -> None:
    status, _ = request(port, "/api/day", method)
    assert status == 405


def post(
    port: int,
    body: bytes | dict[str, Any],
    path: str = "/api/mark",
    origin: str | None = "same",
    length: int | None = None,
) -> tuple[int, bytes]:
    """POST; origin "same" - Origin = Host сервера, None - без Origin."""
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = {"Content-Length": str(len(raw) if length is None else length)}
    if origin is not None:
        headers["Origin"] = f"http://127.0.0.1:{port}" if origin == "same" else origin
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("POST", path, body=raw, headers=headers)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def add_task(
    db_path: Path, kind: str = "task", title: str = "Задача", workout_id: int | None = None
) -> int:
    now = datetime.now()
    values = coach_event(
        kind=kind,
        title=title,
        workout_id=workout_id,
        date=now.date().isoformat(),
        start_at=(now - timedelta(hours=1)).isoformat(timespec="seconds"),
        end_at=(now + timedelta(hours=1)).isoformat(timespec="seconds"),
    )
    conn = open_db(db_path)
    try:
        event_id = add_event(conn, values)
        conn.commit()
    finally:
        conn.close()
    return event_id


def mark_body(event_id: int, **fields: Any) -> dict[str, Any]:
    return {"event_id": event_id, "date": datetime.now().date().isoformat()} | fields


def test_post_mark_writes_and_answers_id(port: int, db_path: Path) -> None:
    event_id = add_task(db_path)
    body = mark_body(event_id, mark="rating", focus=4, fatigue=2, effort=3)
    status, answer = post(port, body)
    assert status == 200
    conn = open_db(db_path)
    try:
        [row] = conn.execute("SELECT * FROM focus_log").fetchall()
    finally:
        conn.close()
    assert json.loads(answer) == {"id": row["id"]}
    assert (row["event_id"], row["focus"]) == (event_id, 4)


def test_post_ok_is_json_and_error_is_plain_text(port: int, db_path: Path) -> None:
    event_id = add_task(db_path)
    types = []
    for body in (mark_body(event_id, mark="feel", score=3), mark_body(event_id, mark="slip")):
        raw = json.dumps(body).encode()
        headers = {"Content-Length": str(len(raw)), "Origin": f"http://127.0.0.1:{port}"}
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/api/mark", body=raw, headers=headers)
            types.append(conn.getresponse().getheader("Content-Type"))
        finally:
            conn.close()
    assert types == ["application/json; charset=utf-8", "text/plain; charset=utf-8"]


def put_offer_and_pantry(db_path: Path, event_id: int) -> int:
    day = datetime.now().date().isoformat()
    sql = (
        "INSERT INTO meal_offer (event_id, date, position, name, items_json, kcal, protein_g, "
        "fat_g, carbs_g, groups_json) VALUES (?, ?, 1, 'Рис с соусом', ?, 400, 15, 10, 60, '[]')"
    )
    items = [{"what": "рис", "qty": "150 г"}, {"what": "соус", "qty": "20 г"}]
    conn = open_db(db_path)
    try:
        offer_id = conn.execute(sql, (event_id, day, json.dumps(items))).lastrowid
        stamp = (datetime.now() - timedelta(hours=2)).isoformat(sep=" ", timespec="seconds")
        conn.execute(
            "INSERT INTO pantry_log (item, qty, unit, op, logged_at) "
            "VALUES ('рис', 500, 'g', 'add', ?)",
            (stamp,),
        )
        conn.commit()
    finally:
        conn.close()
    assert offer_id is not None
    return offer_id


def test_post_offer_mark_answers_pantry_report(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "meal")
    offer_id = put_offer_and_pantry(db_path, event_id)
    status, answer = post(port, mark_body(event_id, mark="food", offer_id=offer_id))
    assert status == 200
    reply = json.loads(answer)
    assert reply["pantry"] == {
        "used": ["рис 150 г"],
        "skipped": ["соус 20 г"],
        "warnings": [],
    }


def test_post_text_food_mark_has_no_pantry_key(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "meal")
    status, answer = post(port, mark_body(event_id, mark="food", text="суп"))
    assert status == 200
    assert "pantry" not in json.loads(answer)


def add_course_today(db_path: Path) -> int:
    from ai_coach.store.meds import add_med

    stamp = "2026-01-01 10:00:00"
    conn = open_db(db_path)
    try:
        course = add_med(
            conn,
            {
                "name": "Витамин D",
                "kind": "vitamin",
                "dose": 2000.0,
                "unit": "iu",
                "schedule": "daily",
                "start_date": "2026-01-01",
                "created_at": stamp,
                "updated_at": stamp,
            },
        )
        conn.commit()
    finally:
        conn.close()
    return course


def intake_body(course: int, taken: int) -> dict[str, Any]:
    day = datetime.now().date().isoformat()
    return {"kind": "med", "item_id": course, "date": day, "taken": taken}


def intake_rows(db_path: Path) -> list[Any]:
    conn = open_db(db_path)
    try:
        return conn.execute("SELECT * FROM intake_log WHERE deleted_at IS NULL").fetchall()
    finally:
        conn.close()


def test_post_intake_writes_course_intake(port: int, db_path: Path) -> None:
    course = add_course_today(db_path)
    status, _ = post(port, intake_body(course, 1), path="/api/intake")
    assert status == 200
    [row] = intake_rows(db_path)
    assert (row["kind"], row["item_id"], row["dose"]) == ("med", course, None)


def test_post_intake_untaken_removes_it(port: int, db_path: Path) -> None:
    course = add_course_today(db_path)
    post(port, intake_body(course, 1), path="/api/intake")
    assert post(port, intake_body(course, 0), path="/api/intake")[0] == 200
    assert intake_rows(db_path) == []


@pytest.mark.parametrize("origin", [None, "http://evil.example", "http://127.0.0.1:1"])
def test_post_intake_without_own_origin_is_403_and_writes_nothing(
    port: int, db_path: Path, origin: str | None
) -> None:
    course = add_course_today(db_path)
    status, _ = post(port, intake_body(course, 1), path="/api/intake", origin=origin)
    assert status == 403
    assert intake_rows(db_path) == []


@pytest.mark.parametrize("taken", [1, 0])
def test_post_intake_replies_with_taken(port: int, db_path: Path, taken: int) -> None:
    course = add_course_today(db_path)
    status, body = post(port, intake_body(course, taken), path="/api/intake")
    assert status == 200
    assert json.loads(body) == {"taken": taken}


def test_post_intake_of_foreign_item_is_400(port: int, db_path: Path) -> None:
    add_course_today(db_path)
    assert post(port, intake_body(999, 1), path="/api/intake")[0] == 400
    assert intake_rows(db_path) == []


def test_post_done_answers_null_id(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "practice")
    status, answer = post(port, mark_body(event_id, mark="done", done=1))
    assert (status, json.loads(answer)) == (200, {"id": None})
    conn = open_db(db_path)
    try:
        assert conn.execute("SELECT done FROM done_log").fetchone()["done"] == 1
    finally:
        conn.close()


@pytest.mark.parametrize("origin", [None, "http://evil.example", "http://127.0.0.1:1"])
def test_post_without_own_origin_is_403_and_writes_nothing(
    port: int, db_path: Path, origin: str | None
) -> None:
    event_id = add_task(db_path)
    body = mark_body(event_id, mark="feel", score=3)
    status, _ = post(port, body, origin=origin)
    assert status == 403
    conn = open_db(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM wellbeing_log").fetchone()[0] == 0
    finally:
        conn.close()


@pytest.mark.parametrize("body", [b"not json", b"[1]", b"\xff"])
def test_post_bad_body_is_400(port: int, body: bytes) -> None:
    assert post(port, body)[0] == 400


def test_post_without_length_is_400(port: int) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest("POST", "/api/mark")
        conn.putheader("Origin", f"http://127.0.0.1:{port}")
        conn.endheaders()
        assert conn.getresponse().status == 400
    finally:
        conn.close()


def test_post_body_over_limit_is_413(port: int) -> None:
    status, _ = post(port, b"{}", length=64 * 1024 + 1)
    assert status == 413


def test_post_body_at_limit_is_read(port: int) -> None:
    body = b"{" + b" " * (64 * 1024 - 2) + b"}"
    assert post(port, body)[0] == 404


def test_post_other_path_is_404(port: int) -> None:
    assert post(port, {}, path="/api/day")[0] == 404


def test_post_unknown_api_path_is_404(port: int) -> None:
    assert post(port, {}, path="/api/nothing")[0] == 404


def event_body(event_id: int, **fields: Any) -> dict[str, Any]:
    day = datetime.now().date().isoformat()
    return {"action": "move", "id": event_id, "date": day} | fields


def test_post_event_without_origin_is_403_and_moves_nothing(port: int, db_path: Path) -> None:
    event_id = add_task(db_path)
    start = (datetime.now() + timedelta(days=1)).replace(microsecond=0).isoformat()
    status, _ = post(port, event_body(event_id, start_at=start), path="/api/event", origin=None)
    assert status == 403
    conn = open_db(db_path)
    try:
        row = conn.execute("SELECT start_at FROM coach_events WHERE id = ?", (event_id,)).fetchone()
    finally:
        conn.close()
    assert row[0] != start


def test_post_event_move_draft_moves_it_and_answers_times(port: int, db_path: Path) -> None:
    event_id = add_task(db_path)
    start = (datetime.now() + timedelta(days=1)).replace(microsecond=0)
    status, answer = post(port, event_body(event_id, start_at=start.isoformat()), path="/api/event")
    assert status == 200
    reply = json.loads(answer)
    assert reply["start_at"] == start.isoformat()
    assert reply["date"] == start.date().isoformat()
    conn = open_db(db_path)
    try:
        row = conn.execute("SELECT start_at FROM coach_events WHERE id = ?", (event_id,)).fetchone()
    finally:
        conn.close()
    assert row[0] == start.isoformat()


def test_post_event_resize_changes_end(port: int, db_path: Path) -> None:
    event_id = add_task(db_path)
    conn = open_db(db_path)
    try:
        row = conn.execute("SELECT start_at FROM coach_events WHERE id = ?", (event_id,)).fetchone()
    finally:
        conn.close()
    end = (datetime.fromisoformat(row[0]) + timedelta(minutes=45)).isoformat()
    status, answer = post(
        port, event_body(event_id, action="resize", end_at=end), path="/api/event"
    )
    assert status == 200
    assert json.loads(answer)["end_at"] == end


def test_post_event_error_is_400_with_text(port: int, db_path: Path) -> None:
    event_id = add_task(db_path)
    status, answer = post(
        port, event_body(event_id, action="resize", end_at="2000-01-01T00:00:00"), path="/api/event"
    )
    assert status == 400
    assert answer.decode() != ""


def test_post_event_missing_is_404(port: int) -> None:
    start = (datetime.now() + timedelta(days=1)).replace(microsecond=0).isoformat()
    status, answer = post(port, event_body(999, start_at=start), path="/api/event")
    assert status == 404
    assert answer.decode() == "События 999 нет."


def test_post_mark_error_is_400_with_text(port: int, db_path: Path) -> None:
    event_id = add_task(db_path)
    status, answer = post(port, mark_body(event_id, mark="slip", text=""))
    assert status == 400
    assert answer.decode() == "Текст не может быть пустым."


def test_post_food_writes_food_log_with_event_id(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "meal")
    status, answer = post(port, mark_body(event_id, mark="food", text="омлет"))
    assert status == 200
    conn = open_db(db_path)
    try:
        [row] = conn.execute("SELECT * FROM food_log").fetchall()
    finally:
        conn.close()
    assert json.loads(answer) == {"id": row["id"]}
    assert (row["event_id"], row["text"], row["kcal"]) == (event_id, "омлет", None)


def test_post_food_shows_in_api_day_meal(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "meal")
    post(port, mark_body(event_id, mark="food", text="омлет"))
    status, body = request(port, "/api/day")
    [item] = json.loads(body)["items"]
    assert status == 200
    assert [f["text"] for f in item["meal"]["food"]] == ["омлет"]
    assert [f["text"] for f in item["marks"]["food"]] == ["омлет"]


def test_post_food_empty_text_is_400(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "meal")
    status, answer = post(port, mark_body(event_id, mark="food", text=" "))
    assert (status, answer.decode()) == (400, "Текст не может быть пустым.")


def test_post_food_for_cooking_is_400_and_writes_nothing(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "meal", "Готовка")
    status, _ = post(port, mark_body(event_id, mark="food", text="суп"))
    assert status == 400
    conn = open_db(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM food_log").fetchone()[0] == 0
    finally:
        conn.close()


def test_post_done_for_training_writes_done_log(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "training")
    status, answer = post(port, mark_body(event_id, mark="done", done=1))
    assert status == 200
    assert json.loads(answer) == {"id": None}
    conn = open_db(db_path)
    try:
        [row] = conn.execute("SELECT * FROM done_log").fetchall()
    finally:
        conn.close()
    assert (row["event_id"], row["done"]) == (event_id, 1)


def test_api_day_training_has_plan_and_null_fact(port: int, db_path: Path) -> None:
    conn = open_db(db_path)
    try:
        today = datetime.now().date().isoformat()
        wid = add_planned_workout(
            conn,
            {
                "date": today,
                "sport": "run",
                "name": "Бег",
                "workout_json": {
                    "name": "Бег",
                    "estimated_duration_secs": 1800,
                    "steps": [{"type": "interval", "seconds": 1800}],
                },
            },
        )
        conn.commit()
    finally:
        conn.close()
    event_id = add_task(db_path, "training", workout_id=wid)
    status, body = request(port, "/api/day")
    [item] = json.loads(body)["items"]
    assert status == 200
    assert (item["id"], item["workout_id"]) == (event_id, wid)
    assert item["training"]["plan"]["duration_min"] == 30
    assert item["training"]["fact"] is None


def test_post_food_for_task_is_400(port: int, db_path: Path) -> None:
    event_id = add_task(db_path)
    assert post(port, mark_body(event_id, mark="food", text="суп"))[0] == 400


def test_post_error_is_written_to_stderr(
    port: int, db_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    event_id = add_task(db_path)
    post(port, mark_body(event_id, mark="slip", text=""))
    assert "POST /api/mark 400 Текст не может быть пустым." in capsys.readouterr().err


def test_post_ok_writes_nothing_to_stderr(
    port: int, db_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    event_id = add_task(db_path)
    post(port, mark_body(event_id, mark="feel", score=3))
    assert capsys.readouterr().err == ""


def test_post_missing_event_is_404(port: int) -> None:
    status, _ = post(port, mark_body(999, mark="feel", score=3))
    assert status == 404


def test_head_is_501_with_empty_body(port: int) -> None:
    status, body = request(port, "/", "HEAD")
    assert status == 501
    assert body == b""


def test_root_is_html_without_credentials(port: int) -> None:
    status, _ = request(port, "/")
    assert status == 200


def test_root_serves_index_page(port: int) -> None:
    _, body = request(port, "/")
    page = body.decode()
    assert 'id="rows"' in page
    assert "/static/pult.js" in page


def test_static_serves_real_script(port: int) -> None:
    status, body = request(port, "/static/pult.js")
    assert status == 200
    assert b"formatClock" in body


def test_static_script_content_type(port: int) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/static/pult.js")
        response = conn.getresponse()
        response.read()
        assert response.getheader("Content-Type") == "text/javascript; charset=utf-8"
    finally:
        conn.close()


class Reply(NamedTuple):
    headers: list[tuple[str, str]]
    body: bytes

    def header(self, name: str) -> str | None:
        return next((v for k, v in self.headers if k.lower() == name.lower()), None)


def fetch(port: int, path: str, method: str = "GET") -> Reply:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path)
        response = conn.getresponse()
        return Reply(response.getheaders(), response.read())
    finally:
        conn.close()


def test_not_found_is_plain_text_with_message(port: int) -> None:
    reply = fetch(port, "/nope")
    assert reply.header("Content-Type") == "text/plain; charset=utf-8"
    assert reply.body.decode() == "Не найдено."


def test_static_not_found_is_plain_text_with_message(port: int) -> None:
    reply = fetch(port, "/static/nope.js")
    assert reply.header("Content-Type") == "text/plain; charset=utf-8"
    assert reply.body.decode() == "Не найдено."


def test_method_not_allowed_message(port: int) -> None:
    reply = fetch(port, "/api/day", "PUT")
    assert reply.header("Content-Type") == "text/plain; charset=utf-8"
    assert reply.body.decode() == "Только GET."


def test_bad_date_message(port: int) -> None:
    reply = fetch(port, "/api/day?date=" + quote("мусор"))
    assert reply.body.decode() == "date: нужна дата YYYY-MM-DD."


def test_header_names_canonical_case_and_length(port: int) -> None:
    reply = fetch(port, "/api/day?date=2026-11-07")
    names = [k for k, _ in reply.headers]
    assert "Content-Type" in names
    assert "Content-Length" in names
    assert reply.header("Content-Length") == str(len(reply.body))


def test_api_day_content_type_json(port: int) -> None:
    reply = fetch(port, "/api/day?date=2026-11-07")
    assert reply.header("Content-Type") == "application/json; charset=utf-8"


def test_api_day_keeps_cyrillic_unescaped(port: int, db_path: Path) -> None:
    conn = open_db(db_path)
    add_event(
        conn,
        coach_event(
            date="2026-11-07",
            start_at="2026-11-07T09:00:00",
            end_at="2026-11-07T10:00:00",
            title="Пробежка",
        ),
    )
    conn.commit()
    conn.close()
    raw = fetch(port, "/api/day?date=2026-11-07").body
    assert "Пробежка".encode() in raw
    assert b"\\u" not in raw


def test_root_is_html_content_type(port: int) -> None:
    reply = fetch(port, "/")
    assert reply.header("Content-Type") == "text/html; charset=utf-8"


def test_static_trailing_slash_is_404(port: int) -> None:
    status, _ = request(port, "/static/pult.js/")
    assert status == 404


class _Calls:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.packages: list[str] = []
        self.parts: list[tuple[str, ...]] = []

    def files(self, package: str) -> "_Calls":
        self.packages.append(package)
        return self

    def joinpath(self, *parts: str) -> Path:
        self.parts.append(parts)
        return self.root.joinpath(*parts)


@pytest.fixture
def fake_static(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Calls:
    root = tmp_path / "pkg"
    (root / "static").mkdir(parents=True)
    calls = _Calls(root)
    monkeypatch.setattr(server_module.resources, "files", calls.files)
    return calls


def test_static_lookup_in_package_static_dir(port: int, fake_static: _Calls) -> None:
    (fake_static.root / "static" / "index.html").write_text("<p>x</p>")
    status, body = request(port, "/")
    assert status == 200
    assert body == b"<p>x</p>"
    assert fake_static.packages == ["ai_coach.web"]
    assert fake_static.parts == [("static", "index.html")]


def test_static_unknown_suffix_is_octet_stream(port: int, fake_static: _Calls) -> None:
    (fake_static.root / "static" / "data.bin").write_bytes(b"\x00\x01")
    reply = fetch(port, "/static/data.bin")
    assert reply.header("Content-Type") == "application/octet-stream; charset=utf-8"
    assert reply.body == b"\x00\x01"


def test_static_dotfile_is_404_even_if_exists(port: int, fake_static: _Calls) -> None:
    (fake_static.root / "static" / ".secret").write_text("x")
    status, _ = request(port, "/static/.secret")
    assert status == 404


class _FakeSocket:
    created: list[tuple[Any, ...]] = []
    connected: list[Any] = []
    closed = 0
    fail = False

    def __init__(self, *args: Any) -> None:
        type(self).created.append(args)

    def connect(self, address: Any) -> None:
        type(self).connected.append(address)
        if type(self).fail:
            raise OSError("нет сети")

    def getsockname(self) -> tuple[str, int]:
        return ("192.168.1.5", 54321)

    def close(self) -> None:
        type(self).closed += 1


@pytest.fixture
def fake_socket(monkeypatch: pytest.MonkeyPatch) -> type[_FakeSocket]:
    _FakeSocket.created = []
    _FakeSocket.connected = []
    _FakeSocket.closed = 0
    _FakeSocket.fail = False
    monkeypatch.setattr(server_module.socket, "socket", _FakeSocket)
    return _FakeSocket


def test_lan_address_returns_host_part(fake_socket: type[_FakeSocket]) -> None:
    assert lan_address() == "192.168.1.5"
    assert fake_socket.closed == 1


def test_lan_address_probes_udp_without_sending(fake_socket: type[_FakeSocket]) -> None:
    lan_address()
    assert fake_socket.created == [(socket.AF_INET, socket.SOCK_DGRAM)]
    assert fake_socket.connected == [("10.255.255.255", 1)]


def test_lan_address_no_network_is_none_and_closes(fake_socket: type[_FakeSocket]) -> None:
    fake_socket.fail = True
    assert lan_address() is None
    assert fake_socket.closed == 1


def test_static_css_content_type(port: int) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/static/pult.css")
        response = conn.getresponse()
        response.read()
        assert response.getheader("Content-Type") == "text/css; charset=utf-8"
    finally:
        conn.close()


def test_pult_css_coarse_pointer_inputs_are_not_below_16px() -> None:
    import re

    css = (Path(server_module.__file__).parent / "static" / "pult.css").read_text(encoding="utf-8")
    blocks = re.findall(r"@media\s*\(pointer:\s*coarse\)\s*\{(.*?\})\s*\}", css, re.S)
    assert any(
        re.search(r"input\s*,\s*select\s*,\s*textarea\s*\{[^}]*font-size:\s*max\(16px,\s*1em\)", b)
        for b in blocks
    )


def coarse_css() -> str:
    import re

    css = (Path(server_module.__file__).parent / "static" / "pult.css").read_text(encoding="utf-8")
    return "\n".join(re.findall(r"@media\s*\(pointer:\s*coarse\)\s*\{(.*?\})\s*\}", css, re.S))


def test_pult_css_coarse_meeting_block_is_44px_high() -> None:
    import re

    assert re.search(r"\.blk-ev\.meet\s*\{[^}]*height:\s*44px", coarse_css())


def test_pult_css_coarse_scale_is_150px_high() -> None:
    import re

    assert re.search(r"\.scale\s*\{[^}]*height:\s*150px", coarse_css())


def test_pult_css_now_view_hides_full_pult_parts() -> None:
    import re

    css = (Path(server_module.__file__).parent / "static" / "pult.css").read_text(encoding="utf-8")
    hidden: set[str] = set()
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if not re.search(r"display\s*:\s*none", body):
            continue
        for sel in selectors.split(","):
            sel = sel.strip()
            if sel.startswith('body[data-view="now"]'):
                hidden.add(sel.removeprefix('body[data-view="now"]').strip())
    expected = {
        "#weather",
        "#weight-btn",
        "#sync-btn",
        "#prev",
        "#next",
        ".wrap > .bar",
        "#bar-label",
        "#scale",
        "#tabs",
        "#habits-card",
        '[data-panel]:not([data-panel="plan"])',
        ".plan-h h2",
        ".hsep",
    }
    assert expected <= hidden
    # прогресс идущего пункта (.prog .bar) остаётся виден
    assert ".bar" not in hidden
    assert not [s for s in hidden if s.endswith(" .bar") and not s.endswith(".wrap > .bar")]


def test_pult_js_sets_now_view_only_when_compact_from_location_search() -> None:
    import re

    js = (Path(server_module.__file__).parent / "static" / "pult.js").read_text(encoding="utf-8")
    assert re.search(r"if\s*\(compact\)\s*document\.body\.dataset\.view\s*=\s*\"now\"", js)
    assert len(re.findall(r"dataset\.view\s*=", js)) == 1
    assert re.search(r"const compact\s*=[^;]*isCompact\(location\.search\)", js)


def test_static_woff2_content_type_without_charset(port: int) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/static/manrope-latin.woff2")
        response = conn.getresponse()
        body = response.read()
        assert response.status == 200
        assert response.getheader("Content-Type") == "font/woff2"
        assert body[:4] == b"wOF2"
    finally:
        conn.close()


def test_post_other_path_text(port: int) -> None:
    assert post(port, {}, path="/api/day")[1].decode() == "Не найдено."


def test_post_foreign_origin_text(port: int) -> None:
    status, answer = post(port, {}, origin="http://evil.example")
    assert (status, answer.decode()) == (403, "Запись только со страницы пульта.")


def test_post_without_length_text(port: int) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest("POST", "/api/mark")
        conn.putheader("Origin", f"http://127.0.0.1:{port}")
        conn.endheaders()
        assert conn.getresponse().read().decode() == "Нужно тело запроса."
    finally:
        conn.close()


def test_post_over_limit_text(port: int) -> None:
    status, answer = post(port, b"{}", length=64 * 1024 + 1)
    assert (status, answer.decode()) == (413, "Тело слишком большое.")


def test_post_not_object_text(port: int) -> None:
    status, answer = post(port, b"[1]")
    assert (status, answer.decode()) == (400, "Нужен JSON-объект.")


def test_api_week_returns_seven_days_and_load(port: int) -> None:
    status, body = request(port, "/api/week?date=2026-11-11")
    assert status == 200
    data = json.loads(body)
    assert [d["date"] for d in data["days"]] == [f"2026-11-{n:02d}" for n in range(9, 16)]
    assert set(data["load"]) == {"rows", "error"}


def test_api_week_empty_base_has_load_error_not_500(port: int) -> None:
    _, body = request(port, "/api/week?date=2026-11-11")
    load = json.loads(body)["load"]
    assert load["rows"] is None
    assert "пульса покоя" in load["error"]


def test_api_week_shows_planned_workout(port: int, db_path: Path) -> None:
    conn = open_db(db_path)
    spec = {"name": "Бег", "estimated_duration_secs": 600, "steps": []}
    values = {"date": "2026-11-12", "sport": "run", "name": "Бег", "workout_json": spec}
    add_planned_workout(conn, values)
    conn.commit()
    conn.close()
    _, body = request(port, "/api/week?date=2026-11-11")
    assert json.loads(body)["days"][3]["planned"][0]["name"] == "Бег"


def test_api_week_without_date_is_today(port: int) -> None:
    status, body = request(port, "/api/week")
    assert status == 200
    assert len(json.loads(body)["days"]) == 7


def test_post_food_offer_writes_nutrition_and_shows_offers_in_api_day(
    port: int, db_path: Path
) -> None:
    event_id = add_task(db_path, "meal")
    today = datetime.now().date().isoformat()
    conn = open_db(db_path)
    sql = (
        "INSERT INTO meal_offer (event_id, date, position, name, items_json, kcal, protein_g, "
        "fat_g, carbs_g, groups_json) VALUES (?, ?, 1, 'Омлет', '[]', 270, 16, 11, 25, '[]')"
    )
    offer_id = conn.execute(sql, (event_id, today)).lastrowid
    conn.commit()
    conn.close()
    _, body = request(port, "/api/day")
    [item] = json.loads(body)["items"]
    assert [o["id"] for o in item["meal"]["offers"]] == [offer_id]
    status, _ = post(port, mark_body(event_id, mark="food", offer_id=offer_id))
    assert status == 200
    conn = open_db(db_path)
    try:
        [row] = conn.execute("SELECT * FROM food_log").fetchall()
    finally:
        conn.close()
    assert (row["event_id"], row["kcal"]) == (event_id, 270)


def test_post_food_with_unknown_offer_is_400(port: int, db_path: Path) -> None:
    event_id = add_task(db_path, "meal")
    status, _ = post(port, mark_body(event_id, mark="food", offer_id=999))
    assert status == 400


def test_api_week_garbage_date_is_400_with_text(port: int) -> None:
    status, body = request(port, "/api/week?date=" + quote("мусор"))
    assert status == 400
    assert "date" in body.decode()


# Партия 3: шапка - вес и синк.
def test_api_day_contains_header(port: int) -> None:
    _, body = request(port, "/api/day?date=2026-11-07")
    header = json.loads(body)["header"]
    assert set(header) == {"weight", "sync", "metrics", "evening_open"}
    assert header["weight"] is None


def test_post_weight_writes_record_and_answers_id(port: int, db_path: Path) -> None:
    status, answer = post(port, {"kg": 81.7}, path="/api/weight")
    assert status == 200
    conn = open_db(db_path)
    try:
        [row] = conn.execute("SELECT * FROM weight_log").fetchall()
    finally:
        conn.close()
    assert json.loads(answer) == {"id": row["id"]}
    assert row["weight_kg"] == 81.7


def test_post_weight_shows_in_api_day_header(port: int) -> None:
    post(port, {"kg": 81.7}, path="/api/weight")
    _, body = request(port, "/api/day")
    assert json.loads(body)["header"]["weight"]["kg"] == 81.7


def test_post_weight_out_of_range_is_400_and_writes_nothing(port: int, db_path: Path) -> None:
    status, answer = post(port, {"kg": 301}, path="/api/weight")
    assert status == 400
    assert answer.decode()
    conn = open_db(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM weight_log").fetchone()[0] == 0
    finally:
        conn.close()


def test_post_weight_without_origin_is_403(port: int) -> None:
    assert post(port, {"kg": 81.7}, path="/api/weight", origin=None)[0] == 403


def test_post_hours_writes_manual_counter_and_no_wellbeing(port: int, db_path: Path) -> None:
    today = datetime.now().date().isoformat()
    status, answer = post(port, {"date": today, "work": 6.5}, path="/api/hours")  # число выдуманное
    assert status == 200
    assert json.loads(answer) == {}
    conn = open_db(db_path)
    try:
        [row] = conn.execute("SELECT kind, value, source FROM day_counters").fetchall()
        assert conn.execute("SELECT COUNT(*) FROM wellbeing_log").fetchone()[0] == 0
    finally:
        conn.close()
    assert (row["kind"], row["value"], row["source"]) == ("work_hours", 6.5, "manual")


def test_post_hours_without_numbers_is_400_with_text(port: int) -> None:
    today = datetime.now().date().isoformat()
    status, answer = post(port, {"date": today}, path="/api/hours")
    assert status == 400
    assert answer.decode() == "Часы: нужно хотя бы одно число."


def test_post_hours_without_origin_is_403(port: int) -> None:
    today = datetime.now().date().isoformat()
    body = {"date": today, "work": 6.5}
    assert post(port, body, path="/api/hours", origin=None)[0] == 403


WAIT_SYNC = 5
REAL_SLEEP = (
    time.sleep
)  # настоящий: ниже time.sleep подменяется, а ожидание без паузы душит поток синка


@pytest.fixture
def slow_sync(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Синк пульта не ходит в Garmin: клиент ждёт, пока тест его не отпустит."""
    from ai_coach.web import syncer

    release = threading.Event()

    def slow(*a: object, **k: object) -> FakeGarmin:
        release.wait(WAIT_SYNC)
        return FakeGarmin()

    monkeypatch.setattr(syncer, "load_client", slow)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    yield
    release.set()
    deadline = time.monotonic() + WAIT_SYNC
    while syncer.status()["running"] and time.monotonic() < deadline:
        REAL_SLEEP(0.01)


def test_post_weight_array_body_is_400_json_object_needed(port: int) -> None:
    status, answer = post(port, b"[]", path="/api/weight")
    assert status == 400
    assert answer.decode() == "Нужен JSON-объект."


def test_get_sync_on_empty_base_has_status_keys_and_no_last(port: int) -> None:
    status, body = request(port, "/api/sync")
    assert status == 200
    data = json.loads(body)
    assert set(data) == {"running", "started_at", "error", "last"}
    assert data["last"] is None


@pytest.mark.usefixtures("slow_sync")
def test_post_sync_202_is_json_content_type(port: int) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        headers = {"Content-Length": "2", "Origin": f"http://127.0.0.1:{port}"}
        conn.request("POST", "/api/sync", body=b"{}", headers=headers)
        response = conn.getresponse()
        response.read()
        assert response.status == 202
        assert response.getheader("Content-Type", "").startswith("application/json")
    finally:
        conn.close()


@pytest.mark.usefixtures("slow_sync")
def test_post_sync_twice_is_202_then_409(port: int) -> None:
    status, answer = post(port, {}, path="/api/sync")
    assert status == 202
    assert json.loads(answer) == {"started": True}
    status, answer = post(port, {}, path="/api/sync")
    assert status == 409
    assert answer.decode() == "Синхронизация уже идёт."


@pytest.mark.usefixtures("slow_sync")
def test_post_sync_without_origin_is_403_and_starts_nothing(port: int) -> None:
    from ai_coach.web import syncer

    assert post(port, {}, path="/api/sync", origin=None)[0] == 403
    assert syncer.status()["running"] is False


# Партия 4: вкладка «Еда» - кладовая.
RICE = {"op": "add", "item": "рис", "qty": 200, "unit": "g"}


def pantry_rows(db_path: Path) -> list[Any]:
    conn = open_db(db_path)
    try:
        return conn.execute("SELECT * FROM pantry_log").fetchall()
    finally:
        conn.close()


def test_get_pantry_has_rows_remaining_and_food(port: int) -> None:
    status, body = request(port, "/api/pantry?date=2026-11-07")
    assert status == 200
    data = json.loads(body)
    assert data["rows"] == []
    assert set(data) == {"rows", "to_buy", "remaining", "food"}
    assert data["to_buy"] == []


def test_get_pantry_without_date_is_today(port: int) -> None:
    assert request(port, "/api/pantry")[0] == 200


def test_get_pantry_garbage_date_is_400_with_text(port: int) -> None:
    status, body = request(port, "/api/pantry?date=" + quote("мусор"))
    assert status == 400
    assert body.decode() == "date: нужна дата YYYY-MM-DD."


def test_post_pantry_writes_and_shows_in_get(port: int, db_path: Path) -> None:
    status, answer = post(port, RICE, path="/api/pantry")
    assert status == 200
    assert json.loads(answer) == {"warning": None}
    [row] = pantry_rows(db_path)
    assert (row["item"], row["qty"], row["unit"], row["op"]) == ("рис", 200, "g", "add")
    [shown] = json.loads(request(port, "/api/pantry")[1])["rows"]
    assert (shown["item"], shown["qty"]) == ("рис", 200)


def test_post_pantry_overuse_answers_warning(port: int) -> None:
    post(port, RICE, path="/api/pantry")
    status, answer = post(port, RICE | {"op": "use", "qty": 500}, path="/api/pantry")
    assert status == 200
    assert "остаток 0" in json.loads(answer)["warning"]


def test_post_pantry_error_is_400_with_text_and_writes_nothing(port: int, db_path: Path) -> None:
    status, answer = post(port, RICE | {"op": "use"}, path="/api/pantry")
    assert status == 400
    assert "нет дома" in answer.decode()
    assert pantry_rows(db_path) == []


def test_post_pantry_without_origin_is_403_and_writes_nothing(port: int, db_path: Path) -> None:
    assert post(port, RICE, path="/api/pantry", origin=None)[0] == 403
    assert pantry_rows(db_path) == []


def test_post_pantry_array_body_is_400_json_object_needed(port: int) -> None:
    status, answer = post(port, b"[1]", path="/api/pantry")
    assert (status, answer.decode()) == (400, "Нужен JSON-объект.")


# Партия 5: вкладка «Состояние».
def test_get_state_has_signals_trends_and_load_error(port: int) -> None:
    status, body = request(port, "/api/state?date=2026-11-07")
    assert status == 200
    data = json.loads(body)
    assert data["signals"] == []
    assert set(data) == {"signals", "trends", "load_error"}
    assert data["trends"]["dates"][-1] == "2026-11-07"


def test_get_state_without_date_is_today(port: int) -> None:
    assert request(port, "/api/state")[0] == 200


def test_get_state_garbage_date_is_400_with_text(port: int) -> None:
    status, body = request(port, "/api/state?date=" + quote("мусор"))
    assert status == 400
    assert body.decode() == "date: нужна дата YYYY-MM-DD."


def test_post_sync_starts_syncer_on_the_server_base(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    from email.message import Message

    from ai_coach.web import syncer

    started: list[object] = []
    monkeypatch.setattr(syncer, "start", lambda db: started.append(db) or True)
    headers = Message()
    headers["Origin"] = "http://pult"
    headers["Host"] = "pult"
    headers["Content-Length"] = "2"
    status, _ = server_module.post_reply(db_path, "/api/sync", headers, io.BytesIO(b"{}"))
    assert status == 202
    assert started == [db_path]


@pytest.fixture
def todo_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from types import SimpleNamespace

    from workload_fakes import todo_item, write_todo

    from ai_coach.web import todo as web_todo

    path = write_todo(
        tmp_path / "todo.json",
        [todo_item(1, "todo", "2026-10-01"), todo_item(2, "done", "2026-10-02")],
    )
    monkeypatch.setattr(web_todo, "load_config", lambda: SimpleNamespace(todo_path=path))
    return path


def test_get_api_todo_is_open_items_json(port: int, todo_file: Path) -> None:
    status, body = request(port, "/api/todo")
    assert status == 200
    assert [item["id"] for item in json.loads(body)["items"]] == [1]


def test_post_todo_add_writes_file_and_answers_id(port: int, todo_file: Path) -> None:
    status, body = post(port, {"op": "add", "title": "Новая", "note": ""}, path="/api/todo")
    assert status == 200
    assert json.loads(body) == {"id": 3}
    assert "Новая" in todo_file.read_text(encoding="utf-8")


def test_post_todo_error_is_400_with_text(port: int, todo_file: Path) -> None:
    before = todo_file.read_bytes()
    status, body = post(port, {"op": "move", "id": 2, "state": "doing"}, path="/api/todo")
    assert status == 400
    assert "Нельзя done -> doing" in body.decode()
    assert todo_file.read_bytes() == before


def test_post_todo_without_origin_is_403_and_file_untouched(port: int, todo_file: Path) -> None:
    before = todo_file.read_bytes()
    status, _ = post(
        port, {"op": "add", "title": "Новая", "note": ""}, path="/api/todo", origin=None
    )
    assert status == 403
    assert todo_file.read_bytes() == before


@pytest.fixture
def meeting_id(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    import sys

    from workload_fakes import stored_event

    from ai_coach.store.workload import replace_calendar_window

    monkeypatch.setitem(sys.modules, "EventKit", None)  # EventKit недоступен: ImportError
    conn = open_db(db_path)
    try:
        event = stored_event(uid="m1", my_status=None)
        replace_calendar_window(conn, "2026-10-07", "2026-10-07", [event])
        conn.commit()
        return conn.execute("SELECT id FROM calendar_events").fetchone()[0]
    finally:
        conn.close()


def meeting_rows(db_path: Path) -> list[Any]:
    conn = open_db(db_path)
    try:
        return [tuple(r) for r in conn.execute("SELECT * FROM calendar_events")]
    finally:
        conn.close()


def test_get_api_meeting_is_card_json(port: int, meeting_id: int) -> None:
    status, body = request(port, f"/api/meeting?id={meeting_id}")
    card = json.loads(body)
    assert status == 200
    assert (card["id"], card["title"], card["note"], card["editable"]) == (
        meeting_id,
        "Синтетическая встреча",
        None,
        False,
    )
    assert "EventKit" in card["reason"]


def test_get_api_meeting_bad_id_is_400(port: int) -> None:
    assert request(port, "/api/meeting?id=abc")[0] == 400


def test_get_api_meeting_unknown_id_is_404(port: int) -> None:
    status, body = request(port, "/api/meeting?id=999")
    assert (status, "обнови синк" in body.decode()) == (404, True)


def test_post_meeting_without_origin_is_403_and_row_stays(
    port: int, db_path: Path, meeting_id: int
) -> None:
    before = meeting_rows(db_path)
    status, _ = post(port, {"action": "remove", "id": meeting_id}, path="/api/meeting", origin=None)
    assert status == 403
    assert meeting_rows(db_path) == before


def test_post_meeting_unknown_id_is_404(port: int) -> None:
    status, body = post(port, {"action": "remove", "id": 999}, path="/api/meeting")
    assert (status, "обнови синк" in body.decode()) == (404, True)


def test_post_meeting_calendar_error_is_400_with_text_and_row_stays(
    port: int, db_path: Path, meeting_id: int
) -> None:
    before = meeting_rows(db_path)
    status, body = post(port, {"action": "remove", "id": meeting_id}, path="/api/meeting")
    assert status == 400
    assert "EventKit" in body.decode()
    assert meeting_rows(db_path) == before


def test_two_servers_answer_each_from_own_db(tmp_path: Path) -> None:
    servers = []
    ports = []
    for name, title in (("a.db", "Пробежка"), ("b.db", "Плавание")):
        path = tmp_path / name
        conn = open_db(path)
        add_event(
            conn,
            coach_event(
                date="2026-11-07",
                start_at="2026-11-07T09:00:00",
                end_at="2026-11-07T10:00:00",
                title=title,
            ),
        )
        conn.commit()
        conn.close()
        server = make_server("127.0.0.1", 0, path)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        ports.append(server.server_address[1])
    try:
        bodies = [request(p, "/api/day?date=2026-11-07")[1].decode() for p in ports]
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
    assert ("Пробежка" in bodies[0], "Плавание" in bodies[0]) == (True, False)
    assert ("Плавание" in bodies[1], "Пробежка" in bodies[1]) == (True, False)


# --- POST /api/habit и habits в /api/day (шаг Н56.4; числа выдуманные) ---


def add_habit_in(db_path: Path, name: str = "Вода", unit: str | None = "мл") -> int:
    from ai_coach.store.habits import add_habit

    conn = open_db(db_path)
    try:
        habit = add_habit(conn, {"name": name, "unit": unit, "created_at": "2026-01-01 10:00:00"})
        conn.commit()
    finally:
        conn.close()
    return habit


def add_draft_in(db_path: Path, name: str = "Растяжка") -> int:
    from ai_coach.mcp_server.habits import propose_habit

    conn = open_db(db_path)
    try:
        return propose_habit(conn, name)["habit_id"]
    finally:
        conn.close()


def habit_body(habit: int, action: str, **extra: Any) -> dict[str, Any]:
    day = datetime.now().date().isoformat()
    return {"habit_id": habit, "action": action, "date": day} | extra


def habit_sql(db_path: Path, sql: str) -> list[Any]:
    conn = open_db(db_path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def test_post_habit_mark_writes_log(port: int, db_path: Path) -> None:
    habit = add_habit_in(db_path)
    status, body = post(port, habit_body(habit, "mark", done=1, amount=300), path="/api/habit")
    assert status == 200
    assert json.loads(body) == {"action": "mark"}
    [row] = habit_sql(db_path, "SELECT * FROM habit_log")
    assert (row["habit_id"], row["done"], row["amount"]) == (habit, 1, 300.0)


def test_post_habit_unmark_removes_log(port: int, db_path: Path) -> None:
    habit = add_habit_in(db_path)
    post(port, habit_body(habit, "mark", done=1), path="/api/habit")
    assert post(port, habit_body(habit, "unmark"), path="/api/habit")[0] == 200
    assert habit_sql(db_path, "SELECT * FROM habit_log") == []


@pytest.mark.parametrize("origin", [None, "http://evil.example", "http://127.0.0.1:1"])
def test_post_habit_without_own_origin_is_403_and_writes_nothing(
    port: int, db_path: Path, origin: str | None
) -> None:
    habit = add_habit_in(db_path)
    status, _ = post(port, habit_body(habit, "mark", done=1), path="/api/habit", origin=origin)
    assert status == 403
    assert habit_sql(db_path, "SELECT * FROM habit_log") == []


def test_post_habit_future_day_is_400(port: int, db_path: Path) -> None:
    habit = add_habit_in(db_path)
    tomorrow = (datetime.now().date() + timedelta(days=1)).isoformat()
    body = habit_body(habit, "mark", done=1) | {"date": tomorrow}
    assert post(port, body, path="/api/habit")[0] == 400
    assert habit_sql(db_path, "SELECT * FROM habit_log") == []


def test_post_habit_foreign_id_is_400(port: int, db_path: Path) -> None:
    add_habit_in(db_path)
    assert post(port, habit_body(999, "mark", done=1), path="/api/habit")[0] == 400


def test_post_habit_accept_activates_draft_and_settles_item_yes(port: int, db_path: Path) -> None:
    draft = add_draft_in(db_path)
    status, body = post(port, {"habit_id": draft, "action": "accept"}, path="/api/habit")
    assert status == 200
    assert json.loads(body) == {"action": "accept"}
    [habit] = habit_sql(db_path, "SELECT status FROM habit")
    assert habit["status"] == "active"
    [item] = habit_sql(db_path, "SELECT status FROM decision_log WHERE kind = 'habit'")
    assert item["status"] == "yes"


def test_post_habit_reject_rejects_draft_and_settles_item_no(port: int, db_path: Path) -> None:
    draft = add_draft_in(db_path)
    status, _ = post(port, {"habit_id": draft, "action": "reject"}, path="/api/habit")
    assert status == 200
    [habit] = habit_sql(db_path, "SELECT status, deleted_at FROM habit")
    assert (habit["status"], habit["deleted_at"] is not None) == ("rejected", True)
    [item] = habit_sql(db_path, "SELECT status FROM decision_log WHERE kind = 'habit'")
    assert item["status"] == "no"


def test_post_habit_accept_of_active_is_400(port: int, db_path: Path) -> None:
    habit = add_habit_in(db_path)
    assert post(port, {"habit_id": habit, "action": "accept"}, path="/api/habit")[0] == 400


def test_habit_scenario_survives_day_reload(port: int, db_path: Path) -> None:
    """Сквозь живой сервер: отметка и «принять» видны в новом GET /api/day (числа выдуманные)."""
    water = add_habit_in(db_path)
    draft = add_draft_in(db_path)
    day = datetime.now().date().isoformat()
    mark = {"habit_id": water, "action": "mark", "date": day, "done": 1, "amount": 250}
    assert post(port, mark, path="/api/habit")[0] == 200
    assert post(port, {"habit_id": draft, "action": "accept"}, path="/api/habit")[0] == 200

    habits = json.loads(request(port, f"/api/day?date={day}")[1])["habits"]
    active = {r["id"]: r for r in habits["active"]}
    assert (active[water]["done"], active[water]["amount"]) == (True, 250.0)
    assert (draft in active, active[draft]["done"], habits["drafts"]) == (True, None, [])

    mark_draft = {"habit_id": draft, "action": "mark", "date": day, "done": 1}
    assert post(port, mark_draft, path="/api/habit")[0] == 200
    habits = json.loads(request(port, f"/api/day?date={day}")[1])["habits"]
    assert {r["id"]: r["done"] for r in habits["active"]} == {water: True, draft: True}
    [item] = habit_sql(db_path, "SELECT status FROM decision_log WHERE kind = 'habit'")
    assert item["status"] == "yes"


def test_api_day_shows_habits_and_draft_after_post(port: int, db_path: Path) -> None:
    habit = add_habit_in(db_path)
    draft = add_draft_in(db_path)
    day = datetime.now().date().isoformat()
    post(port, habit_body(habit, "mark", done=1, amount=200), path="/api/habit")
    status, body = request(port, f"/api/day?date={day}")
    assert status == 200
    habits = json.loads(body)["habits"]
    assert habits["active"] == [
        {
            "id": habit,
            "name": "Вода",
            "unit": "мл",
            "practice_id": None,
            "practice": None,
            "before": None,
            "after": None,
            "done": True,
            "amount": 200.0,
        }
    ]
    assert [r["id"] for r in habits["drafts"]] == [draft]


# --- GET и POST /api/pvt (шаг П21б; числа выдуманные) ---


def pvt_rows(db_path: Path) -> list[Any]:
    conn = open_db(db_path)
    try:
        return conn.execute("SELECT * FROM pvt_log").fetchall()
    finally:
        conn.close()


def test_get_api_pvt_returns_settings_from_constants(port: int) -> None:
    from ai_coach import pvt

    status, body = request(port, "/api/pvt")
    assert status == 200
    data = json.loads(body)
    assert (data["duration_s"], data["false_start_ms"], data["no_response_ms"]) == (
        pvt.DURATION_S,
        pvt.FALSE_START_MS,
        pvt.NO_RESPONSE_MS,
    )


def test_post_pvt_writes_row_with_device(port: int, db_path: Path) -> None:
    status, _ = post(port, {"trials": [250, None, 310], "device": "browser"}, path="/api/pvt")
    assert status == 200
    [row] = pvt_rows(db_path)
    assert (row["device"], row["trials"], row["false_starts"]) == ("browser", 3, 1)


def test_post_pvt_then_get_shows_it_in_tests_of_the_day(port: int) -> None:
    _, reply = post(port, {"trials": [250, 300], "device": "phone"}, path="/api/pvt")
    day = json.loads(reply)["date"]  # до 04:00 - вчера: день берётся из ответа, не из часов
    assert len(json.loads(request(port, f"/api/pvt?date={day}")[1])["tests"]) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"trials": [], "device": "phone"},
        {"trials": [250, True], "device": "phone"},
        {"trials": [250], "device": "terminal"},
        {"trials": [250]},
    ],
)
def test_post_pvt_bad_body_is_400_and_writes_nothing(
    port: int, db_path: Path, bad: dict[str, Any]
) -> None:
    assert post(port, bad, path="/api/pvt")[0] == 400
    assert pvt_rows(db_path) == []


def test_post_pvt_without_own_origin_is_403_and_writes_nothing(port: int, db_path: Path) -> None:
    status, _ = post(port, {"trials": [250], "device": "phone"}, path="/api/pvt", origin=None)
    assert status == 403
    assert pvt_rows(db_path) == []


# конструктор форм (П16д)

FORM_FIELDS = [
    {"type": "number", "label": "Температура", "unit": "°C", "min": 34, "max": 43},
    {"type": "yesno", "label": "Был кашель"},
]


def form_body(**extra: Any) -> dict[str, Any]:
    return {"action": "create", "title": "Простуда", "fields": FORM_FIELDS} | extra


def form_names(db_path: Path) -> list[str]:
    conn = open_db(db_path)
    try:
        return [row[0] for row in conn.execute("SELECT name FROM forms ORDER BY name")]
    finally:
        conn.close()


def test_server_docstring_names_form_paths() -> None:
    assert "/api/forms" in (server_module.__doc__ or "")
    assert "/api/form" in (server_module.__doc__ or "").replace("/api/forms", "")


def test_post_form_create_answers_name_and_stores_form(port: int, db_path: Path) -> None:
    status, answer = post(port, form_body(), path="/api/form")
    assert status == 200
    assert json.loads(answer) == {"name": "my1"}
    assert form_names(db_path) == ["my1"]


def test_api_forms_returns_created_form_with_fields_object(port: int) -> None:
    post(port, form_body(), path="/api/form")
    status, body = request(port, "/api/forms")
    assert status == 200
    [form] = json.loads(body)["forms"]
    assert (form["name"], form["title"]) == ("my1", "Простуда")
    assert [field["key"] for field in form["fields"]] == ["f1", "f2"]


def test_api_forms_without_forms_is_empty_list(port: int) -> None:
    assert json.loads(request(port, "/api/forms")[1]) == {"forms": []}


def test_post_form_archive_removes_it_from_api_forms(port: int) -> None:
    post(port, form_body(), path="/api/form")
    status, answer = post(port, {"action": "archive", "name": "my1"}, path="/api/form")
    assert (status, json.loads(answer)) == (200, {"archived": "my1"})
    assert json.loads(request(port, "/api/forms")[1]) == {"forms": []}


def test_post_form_error_is_400_with_text_and_writes_nothing(port: int, db_path: Path) -> None:
    status, answer = post(port, form_body(fields=[]), path="/api/form")
    assert status == 400
    assert answer.decode()
    assert form_names(db_path) == []


def test_post_form_two_creates_in_a_row_get_my1_and_my2_and_both_are_stored(
    port: int, db_path: Path
) -> None:
    first = post(port, form_body(), path="/api/form")
    second = post(port, form_body(title="Кашель"), path="/api/form")
    assert [json.loads(first[1]), json.loads(second[1])] == [{"name": "my1"}, {"name": "my2"}]
    assert form_names(db_path) == ["my1", "my2"]


def test_post_form_taken_title_leaves_only_first_form(port: int, db_path: Path) -> None:
    post(port, form_body(), path="/api/form")
    assert post(port, form_body(title="ПРОСТУДА"), path="/api/form")[0] == 400
    assert form_names(db_path) == ["my1"]


def test_post_form_archive_is_stored_after_request(port: int, db_path: Path) -> None:
    post(port, form_body(), path="/api/form")
    post(port, {"action": "archive", "name": "my1"}, path="/api/form")
    conn = open_db(db_path)
    try:
        assert conn.execute("SELECT archived_at FROM forms").fetchone()[0] is not None
    finally:
        conn.close()


def test_post_form_taken_title_is_400(port: int) -> None:
    post(port, form_body(), path="/api/form")
    status, answer = post(port, form_body(), path="/api/form")
    assert (status, answer.decode()) == (400, "Форма с таким названием уже есть")


def test_post_form_archive_unknown_is_400(port: int) -> None:
    status, answer = post(port, {"action": "archive", "name": "my9"}, path="/api/form")
    assert (status, answer.decode()) == (400, "Такой активной формы нет")


def test_post_form_unknown_action_is_400(port: int) -> None:
    assert post(port, {"action": "rename"}, path="/api/form")[0] == 400


def test_post_form_without_own_origin_is_403_and_writes_nothing(port: int, db_path: Path) -> None:
    status, _ = post(port, form_body(), path="/api/form", origin=None)
    assert status == 403
    assert form_names(db_path) == []
