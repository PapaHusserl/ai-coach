"""HTTP-сервер пульта на стандартной библиотеке: GET /, /static/*, /api/day?date=, /api/week?date=
(неделя Пн-Вс и нагрузка вкладки «Тренировки»), /api/meeting?id=, /api/screen?date= (часы экрана,
живое чтение ActivityWatch, в базу не пишет), /api/weather?date= (погода, в базу не пишет),
/api/pvt?date= (тест реакции), /api/forms (активные формы конструктора); пишет в базу только
POST из таблицы POST_ROUTES (/api/mark, /api/event, /api/hours, /api/pantry, /api/todo,
/api/meeting, /api/pvt, /api/form; Origin = Host, Р1 = 2 П2),
на каждый запрос своё соединение.
Без ключа доступа: решение Влада (Р6 = 1)."""

import json
import socket
import sqlite3
import sys
from collections.abc import Callable
from datetime import date, datetime
from email.message import Message
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from io import BufferedIOBase
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from ai_coach.pvt_remind import reminders_view
from ai_coach.store.db import open_db
from ai_coach.web import syncer, training
from ai_coach.web.day import day_view
from ai_coach.web.errors import MarkError, NoEvent
from ai_coach.web.form_edit import apply_form, forms_list
from ai_coach.web.habits import save_habit
from ai_coach.web.header import save_weight, sync_view
from ai_coach.web.intake import save_intake
from ai_coach.web.marks import save_hours, save_mark
from ai_coach.web.meeting import apply_meeting, meeting_view
from ai_coach.web.pantry import pantry_view, save_pantry
from ai_coach.web.plan import apply_event
from ai_coach.web.pvt import pvt_view, save_pvt
from ai_coach.web.screen import screen_view
from ai_coach.web.state import state_view
from ai_coach.web.todo import save_todo, todo_view
from ai_coach.web.weather import weather_view

MAX_BODY = 64 * 1024
SYNC_PATH = "/api/sync"
STATIC_PREFIX = "/static/"
TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".woff2": "font/woff2",
}


def lan_address() -> str | None:
    """Адрес этого компьютера в локальной сети (UDP-connect, ничего не отправляется)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()


def _content_type(kind: str) -> str:
    """Заголовок Content-Type: у текста charset, у бинарного шрифта его нет."""
    return kind if kind.startswith("font/") else f"{kind}; charset=utf-8"


def _refusal(path: str, headers: Message) -> tuple[int, str] | None:
    """Ответ-отказ до чтения тела: не тот путь, чужой Origin, нет или слишком большое тело."""
    origin = headers.get("Origin")
    length = headers.get("Content-Length", "")
    if urlsplit(path).path not in POST_PATHS:
        return HTTPStatus.NOT_FOUND, "Не найдено."
    if origin is None or urlsplit(origin).netloc != headers.get("Host"):
        return HTTPStatus.FORBIDDEN, "Запись только со страницы пульта."
    if not (length.isascii() and length.isdigit()):
        return HTTPStatus.BAD_REQUEST, "Нужно тело запроса."
    if int(length) > MAX_BODY:
        return HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Тело слишком большое."
    return None


def _mark(conn: sqlite3.Connection, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    report: dict[str, Any] = {}
    reply: dict[str, Any] = {"id": save_mark(conn, payload, now, report)}
    if report:
        reply["pantry"] = report
    return reply


POST_ROUTES: dict[str, Callable[[sqlite3.Connection, dict[str, Any], datetime], dict[str, Any]]] = {
    "/api/mark": _mark,
    "/api/event": apply_event,
    "/api/weight": save_weight,
    "/api/hours": save_hours,
    "/api/pantry": save_pantry,
    "/api/intake": save_intake,
    "/api/habit": save_habit,
    "/api/todo": save_todo,
    "/api/meeting": apply_meeting,
    "/api/pvt": save_pvt,
    "/api/form": apply_form,
}
POST_PATHS = frozenset(POST_ROUTES) | {SYNC_PATH}


def sync_reply(db: str | Path | None) -> tuple[int, str]:
    """POST /api/sync: запуск синка в фоне (202) или отказ, если он уже идёт (409)."""
    if syncer.start(db):
        return HTTPStatus.ACCEPTED, json.dumps({"started": True})
    return HTTPStatus.CONFLICT, "Синхронизация уже идёт."


def post_reply(
    db: str | Path | None, path: str, headers: Message, rfile: BufferedIOBase
) -> tuple[int, str]:
    """POST по таблице POST_ROUTES: (статус, тело ответа). Общая проверка и разбор JSON."""
    refusal = _refusal(path, headers)
    if refusal:
        return refusal
    try:
        payload = json.loads(rfile.read(int(headers["Content-Length"])))
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        return HTTPStatus.BAD_REQUEST, "Нужен JSON-объект."
    if urlsplit(path).path == SYNC_PATH:
        return sync_reply(db)
    conn = open_db(db)
    try:
        with conn:
            route = POST_ROUTES[urlsplit(path).path]
            reply = route(conn, cast(dict[str, Any], payload), datetime.now())
    except MarkError as error:
        status = HTTPStatus.NOT_FOUND if isinstance(error, NoEvent) else HTTPStatus.BAD_REQUEST
        return status, str(error)
    finally:
        conn.close()
    return HTTPStatus.OK, json.dumps(reply)


def week_view(conn: sqlite3.Connection, day: date, now: datetime) -> dict[str, Any]:
    """GET /api/week: неделя Пн-Вс дня day и нагрузка за 14 дней до него (now не нужен)."""
    return training.week(conn, day.isoformat()) | {"load": training.load(conn, day.isoformat())}


GET_VIEWS: dict[str, Callable[..., dict[str, Any]]] = {
    "/api/day": day_view,
    "/api/week": week_view,
    "/api/pantry": pantry_view,
    "/api/todo": todo_view,
    "/api/meeting": meeting_view,
    "/api/state": state_view,
    "/api/screen": screen_view,
    "/api/weather": weather_view,
    "/api/pvt": pvt_view,
    "/api/reminders": reminders_view,
    "/api/forms": forms_list,
    SYNC_PATH: sync_view,
}


class Handler(BaseHTTPRequestHandler):
    """Обработчик пульта; db - атрибут класса, make_server даёт каждому серверу свой наследник."""

    db: str | Path | None = None

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", _content_type(content_type))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def text(self, status: int, message: str) -> None:
        self.send(status, message.encode(), "text/plain")

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        if parts.path == "/":
            self.static("index.html")
        elif parts.path in GET_VIEWS:
            self.api(parse_qs(parts.query), GET_VIEWS[parts.path])
        elif parts.path.startswith(STATIC_PREFIX):
            self.static(parts.path[len(STATIC_PREFIX) :])
        else:
            self.text(HTTPStatus.NOT_FOUND, "Не найдено.")

    def api(self, query: dict[str, list[str]], build: Callable[..., dict[str, Any]]) -> None:
        """GET с ?date= (нет - сегодня): build(conn, day, now) JSON-ом; кривая дата - 400."""
        now = datetime.now()
        try:
            day = date.fromisoformat(query["date"][0]) if "date" in query else now.date()
        except ValueError:
            self.text(HTTPStatus.BAD_REQUEST, "date: нужна дата YYYY-MM-DD.")
            return
        conn = open_db(self.db)
        try:
            view = build(conn, day, now, query) if build is meeting_view else build(conn, day, now)
        except MarkError as error:
            status = HTTPStatus.NOT_FOUND if isinstance(error, NoEvent) else HTTPStatus.BAD_REQUEST
            self.text(status, str(error))
            return
        finally:
            conn.close()
        body = json.dumps(view, ensure_ascii=False).encode()
        self.send(HTTPStatus.OK, body, "application/json")

    def static(self, name: str) -> None:
        file = resources.files("ai_coach.web").joinpath("static", name)
        if not name or "/" in name or name.startswith(".") or not file.is_file():
            self.text(HTTPStatus.NOT_FOUND, "Не найдено.")
            return
        kind = TYPES.get(Path(name).suffix, "application/octet-stream")
        self.send(HTTPStatus.OK, file.read_bytes(), kind)

    def refuse(self) -> None:
        self.text(HTTPStatus.METHOD_NOT_ALLOWED, "Только GET.")

    def do_POST(self) -> None:
        status, body = post_reply(self.db, self.path, self.headers, self.rfile)
        if status != HTTPStatus.OK:
            print(f"POST {self.path} {int(status)} {body}", file=sys.stderr)
        self.send(status, body.encode(), "application/json" if status < 300 else "text/plain")

    do_PUT = do_DELETE = do_PATCH = do_OPTIONS = refuse


def make_server(host: str, port: int, db: str | Path | None = None) -> ThreadingHTTPServer:
    """Сервер пульта; порт 0 - любой свободный. db - путь к базе (по умолчанию как у coach)."""
    return ThreadingHTTPServer((host, port), type("PultHandler", (Handler,), {"db": db}))
