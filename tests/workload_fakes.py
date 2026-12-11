"""Помощники для тестов нагрузки: подмена читателя календаря, файлы туду и груминга.

Всё синтетическое, macOS и EventKit не нужны.
"""

import hashlib
import json
import os
import sqlite3
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any


def raw_event(**fields: Any) -> dict[str, Any]:
    """Событие так, как его отдаёт CalendarReader.read: время местное, без часового пояса."""
    base: dict[str, Any] = {
        "uid": "e1",
        "calendar": "Work",
        "title": "Синтетическая встреча",
        "start_at": "2026-10-07T10:00:00",
        "end_at": "2026-10-07T11:00:00",
        "all_day": False,
        "status": "confirmed",
        "my_status": "accepted",
        "raw_json": {},
    }
    return base | fields


def stored_event(category: str = "work", /, **fields: Any) -> dict[str, Any]:
    """Событие в виде, готовом для replace_calendar_window; demand (challenge/hindrance) - в
    fields, по умолчанию None."""
    event = raw_event(**fields)
    event.setdefault("date", event["start_at"][:10])
    event["category"] = category
    event.setdefault("demand", None)
    event.setdefault("raw_json", {})
    event.setdefault("synced_at", "2026-10-08T10:00:00")
    return event


class FakeCalendar:
    """Подмена CalendarReader: read(start, end) -> события, пересекающие окно (начатые до окна и
    идущие в нём тоже)."""

    def __init__(self, events: list[dict[str, Any]] | None = None, error: Exception | None = None):
        self.events = events or []
        self.error = error
        self.calls: list[tuple[date, date]] = []

    def read(self, date_from: date, date_to: date) -> list[dict[str, Any]]:
        self.calls.append((date_from, date_to))
        if self.error is not None:
            raise self.error
        return [
            e
            for e in self.events
            if e["start_at"][:10] <= date_to.isoformat()
            and (
                e["start_at"][:10] >= date_from.isoformat()
                or e["end_at"] > f"{date_from.isoformat()}T00:00:00"
            )
        ]


def write_config(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def write_todo(path: Path, items: list[dict[str, Any]]) -> Path:
    path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return path


def todo_item(
    item_id: int, state: str, updated: str, created: str = "2026-10-01"
) -> dict[str, Any]:
    return {
        "id": item_id,
        "title": f"Синтетическая задача {item_id}",
        "note": "",
        "state": state,
        "created": created,
        "updated": updated,
    }


def write_hb(root: Path, done: dict[str, str], pending: dict[str, str]) -> Path:
    """Каталог hb-watch: {имя файла: 'YYYY-MM-DD HH:MM' mtime} для done/ и pending/."""
    for folder, files in (("done", done), ("pending", pending)):
        (root / folder).mkdir(parents=True, exist_ok=True)
        for name, stamp in files.items():
            path = root / folder / name
            path.write_text("pr: 1\n", encoding="utf-8")
            moment = datetime.strptime(stamp, "%Y-%m-%d %H:%M").timestamp()
            os.utime(path, (moment, moment))
    return root


def tree_state(*roots: Path) -> dict[str, tuple[str, float]]:
    """Хэш содержимого и mtime каждого файла под путями — для проверки «только чтение»."""
    state: dict[str, tuple[str, float]] = {}
    for root in roots:
        files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
        for p in files:
            state[str(p)] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime)
    return state


def coach_event(**fields: Any) -> dict[str, Any]:
    """Значения для store.agenda.add_event: черновик задачи «буду работать» (синтетика)."""
    base: dict[str, Any] = {
        "kind": "task",
        "title": "Синтетическая задача коуча",
        "date": "2026-10-10",
        "start_at": "2026-10-10T10:00:00",
        "end_at": "2026-10-10T12:00:00",
        "all_day": 0,
        "category": "work",
        "created_at": "2026-10-09T09:00:00",
    }
    return base | fields


class FakeCalendarWriter:
    """Подмена CalendarWriter: write(event) -> uid, remove(uid, future). Календарь не нужен.

    error - исключение на любой вызов; foreign - uid, которых нет в календаре коуча
    (remove по ним падает CalendarError, как у настоящего писателя)."""

    def __init__(self, error: Exception | None = None, foreign: tuple[str, ...] = ()):
        self.error = error
        self.foreign = foreign
        self.written: list[dict[str, Any]] = []
        self.removed: list[tuple[str, bool]] = []
        self.moved: list[tuple[str, str, str]] = []
        self.noted: list[tuple[str, str]] = []

    def set_note(self, uid: str, note: str) -> None:
        if self.error is not None:
            raise self.error
        self.noted.append((uid, note))

    def move(self, uid: str, start_at: str, end_at: str) -> None:
        if self.error is not None:
            raise self.error
        self.moved.append((uid, start_at, end_at))

    def write(self, event: dict[str, Any]) -> str:
        if self.error is not None:
            raise self.error
        self.written.append(dict(event))
        return f"fake-uid-{len(self.written)}"

    def remove(self, uid: str, future: bool = False) -> None:
        if self.error is not None:
            raise self.error
        if uid in self.foreign:
            from ai_coach.workload.calendar_eventkit import CalendarError

            raise CalendarError("событие не в календаре коуча")
        self.removed.append((uid, future))


class FakeForeignEditor:
    """Подмена ForeignWriter: update/remove/note/writable по (uid, start_at). Календарь не нужен.

    error - исключение на любой вызов; readonly - календарь без права записи (writable False,
    update/remove падают CalendarError); missing - вхождения нет (всё падает CalendarError)."""

    def __init__(
        self,
        error: Exception | None = None,
        readonly: bool = False,
        missing: bool = False,
        note: str = "заметка из календаря",
    ):
        self.error = error
        self.readonly = readonly
        self.missing = missing
        self.text = note
        self.updated: list[tuple[str, str, dict[str, Any]]] = []
        self.removed: list[tuple[str, str]] = []

    def _check(self, write: bool) -> None:
        from ai_coach.workload.calendar_eventkit import CalendarError

        if self.error is not None:
            raise self.error
        if self.missing:
            raise CalendarError("события нет в календаре - обнови синк")
        if write and self.readonly:
            raise CalendarError("календарь только для чтения")

    def update(self, uid: str, start_at: str, values: dict[str, Any]) -> None:
        self._check(True)
        self.updated.append((uid, start_at, dict(values)))

    def remove(self, uid: str, start_at: str) -> None:
        self._check(True)
        self.removed.append((uid, start_at))

    def note(self, uid: str, start_at: str) -> str:
        self._check(False)
        return self.text

    def writable(self, uid: str, start_at: str) -> bool:
        self._check(False)
        return not self.readonly


class FakeAw:
    """Подмена ScreenReader: fetch(periods) -> секунды по (приложение, категория) на период.

    days: день 'YYYY-MM-DD' -> (весь день 04:00→04:00, вечер 19:00→04:00); нет дня - события
    окон не было. Периоды различаются по часу начала (04:00 - день, 19:00 - вечер)."""

    def __init__(
        self,
        days: dict[str, tuple[dict[tuple[str, str], float], dict[tuple[str, str], float]]]
        | None = None,
        error: Exception | None = None,
        timelines: dict[str, list[tuple[datetime, datetime, str]]] | None = None,
        timeline_error: Exception | None = None,
    ):
        self.days = days or {}
        self.error = error
        self.timelines = timelines or {}
        self.timeline_error = timeline_error
        self.calls: list[list[tuple[datetime, datetime]]] = []
        self.timeline_calls: list[list[tuple[datetime, datetime]]] = []

    def timeline(
        self, periods: list[tuple[datetime, datetime]]
    ) -> list[list[tuple[datetime, datetime, str]]]:
        """Лента отрезков (начало, конец, класс) на каждый период; нет дня в timelines - пусто."""
        self.timeline_calls.append(list(periods))
        if self.timeline_error is not None:
            raise self.timeline_error
        return [list(self.timelines.get(start.date().isoformat(), [])) for start, _ in periods]

    def fetch(self, periods: list[tuple[datetime, datetime]]) -> list[dict[tuple[str, str], float]]:
        self.calls.append(list(periods))
        if self.error is not None:
            raise self.error
        out: list[dict[tuple[str, str], float]] = []
        for start, _ in periods:
            whole, evening = self.days.get(start.date().isoformat(), ({}, {}))
            out.append(dict(whole if start.hour == 4 else evening))
        return out


class FlakyCommitConn:
    """Обёртка над соединением: первые `fail` вызовов commit() падают OperationalError."""

    def __init__(self, conn: Any, fail: int = 1):
        self._conn = conn
        self.fail = fail

    def commit(self) -> None:
        if self.fail > 0:
            self.fail -= 1
            raise sqlite3.OperationalError("disk I/O error")
        self._conn.commit()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


class _AwResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def read(self) -> bytes:
        return self.payload

    def __enter__(self) -> "_AwResponse":
        return self

    def __exit__(self, *_: object) -> None:
        return None


def serve_aw(
    monkeypatch: Any,
    fetch_events: list[dict[str, Any]],
    timeline_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Подмена urlopen: ответ по запросу, не по порядку вызовов. Запрос ленты (sort_by_timestamp)
    получает timeline_events на каждый период, остальные - fetch_events. Возвращает тела POST."""
    bodies: list[dict[str, Any]] = []

    def urlopen(request: Any, **_: Any) -> _AwResponse:
        body = json.loads(request.data)
        bodies.append(body)
        is_timeline = any("sort_by_timestamp" in line for line in body["query"])
        events = timeline_events if is_timeline else fetch_events
        return _AwResponse(json.dumps([events] * len(body["timeperiods"])).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return bodies
