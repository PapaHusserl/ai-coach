"""CalendarWriter.write: правило повтора и span на подмене EventKit (macOS не нужен)."""

import sys
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from workload_fakes import coach_event

from ai_coach.agenda import calendar_write
from ai_coach.agenda.calendar_write import CalendarWriter
from ai_coach.workload import calendar_eventkit
from ai_coach.workload.calendar_eventkit import HINT, CalendarError

DAILY, WEEKLY, THIS_EVENT, FUTURE_EVENTS = 10, 20, 30, 40


@pytest.fixture
def kit(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    event_kit = MagicMock()
    event_kit.EKRecurrenceFrequencyDaily = DAILY
    event_kit.EKRecurrenceFrequencyWeekly = WEEKLY
    event_kit.EKSpanThisEvent = THIS_EVENT
    event_kit.EKSpanFutureEvents = FUTURE_EVENTS
    calendar = MagicMock()
    calendar.title.return_value = "Coach"
    calendar.allowsContentModifications.return_value = True
    store = event_kit.EKEventStore.alloc.return_value.init.return_value
    store.calendarsForEntityType_.return_value = [calendar]
    store.saveEvent_span_commit_error_.return_value = (True, None)
    monkeypatch.setitem(sys.modules, "EventKit", event_kit)
    monkeypatch.setitem(sys.modules, "Foundation", MagicMock())
    monkeypatch.setattr(calendar_eventkit, "_request_access", lambda store: (True, None))
    monkeypatch.setattr(calendar_write, "_ns_date", lambda foundation, moment: moment)
    return event_kit


def write(repeat: str | None) -> None:
    event: dict[str, Any] = coach_event(
        kind="checkin", category=None, note=None, alarm_min=None, repeat=repeat
    )
    CalendarWriter("Coach").write(event)


def rule_call(kit: MagicMock) -> Any:
    return kit.EKRecurrenceRule.alloc.return_value.initRecurrenceWithFrequency_interval_end_


def span_of(kit: MagicMock) -> Any:
    store = kit.EKEventStore.alloc.return_value.init.return_value
    return store.saveEvent_span_commit_error_.call_args.args[1]


@pytest.mark.parametrize(
    ("repeat", "frequency", "interval"),
    [("daily", DAILY, 1), ("weekly", WEEKLY, 1), ("biweekly", WEEKLY, 2)],
)
def test_repeat_becomes_recurrence_rule(
    kit: MagicMock, repeat: str, frequency: int, interval: int
) -> None:
    write(repeat)
    rule_call(kit).assert_called_once_with(frequency, interval, None)


@pytest.mark.parametrize("repeat", ["daily", "weekly", "biweekly"])
def test_repeating_event_is_saved_with_future_span(kit: MagicMock, repeat: str) -> None:
    write(repeat)
    assert span_of(kit) == FUTURE_EVENTS


def test_event_without_repeat_has_no_rule_and_this_span(kit: MagicMock) -> None:
    write(None)
    rule_call(kit).assert_not_called()
    assert span_of(kit) == THIS_EVENT


# --- Н55, BACKLOG 243: один EKEventStore на процесс ---


def test_twelve_writes_by_one_writer_create_the_store_once(kit: MagicMock) -> None:
    writer = CalendarWriter("Coach")
    for number in range(12):
        event: dict[str, Any] = coach_event(
            kind="checkin",
            title=f"Блок {number}",
            category=None,
            note=None,
            alarm_min=None,
            repeat=None,
        )
        writer.write(event)
    assert kit.EKEventStore.alloc.call_count == 1


def clock_and_requests(monkeypatch: pytest.MonkeyPatch) -> tuple[list[float], list[object]]:
    """Подменяет часы хранилища и запрос доступа; возвращает (часы из одного числа, запросы)."""
    now = [1000.0]
    requests: list[object] = []

    def request(store: object) -> tuple[bool, str]:
        requests.append(store)
        return True, ""

    monkeypatch.setattr(calendar_eventkit, "time_module", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(calendar_eventkit, "_request_access", request)
    return now, requests


def test_store_is_shared_within_ttl(kit: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    now, requests = clock_and_requests(monkeypatch)
    first = calendar_eventkit.open_store(kit)
    now[0] += calendar_eventkit.STORE_TTL_SEC - 1
    assert calendar_eventkit.open_store(kit) is first
    assert kit.EKEventStore.alloc.call_count == 1
    assert len(requests) == 1


def test_store_is_new_exactly_when_ttl_is_over(
    kit: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    now, _ = clock_and_requests(monkeypatch)
    calendar_eventkit.open_store(kit)
    now[0] += calendar_eventkit.STORE_TTL_SEC
    calendar_eventkit.open_store(kit)
    assert kit.EKEventStore.alloc.call_count == 2


def test_store_is_new_after_ttl_and_access_is_asked_again(
    kit: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    now, requests = clock_and_requests(monkeypatch)
    calendar_eventkit.open_store(kit)
    now[0] += calendar_eventkit.STORE_TTL_SEC + 1
    calendar_eventkit.open_store(kit)
    assert kit.EKEventStore.alloc.call_count == 2
    assert len(requests) == 2


def test_save_error_with_access_granted_has_no_permission_hint(kit: MagicMock) -> None:
    store = kit.EKEventStore.alloc.return_value.init.return_value
    store.saveEvent_span_commit_error_.return_value = (False, "ошибка сохранения EventKit")
    with pytest.raises(CalendarError) as raised:
        write(None)
    assert "ошибка сохранения EventKit" in str(raised.value)
    assert HINT not in str(raised.value)
    assert "права доступа" not in str(raised.value)


def test_refusal_with_access_granted_gives_eventkit_text_without_hint(
    kit: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    kit.EKEventStore.authorizationStatusForEntityType_.return_value = 3  # доступ есть
    monkeypatch.setattr(
        calendar_eventkit, "_request_access", lambda store: (False, "сбой EventKit при запросе")
    )
    with pytest.raises(CalendarError) as raised:
        write(None)
    assert "сбой EventKit при запросе" in str(raised.value)
    assert HINT not in str(raised.value)
    kit.EKEventStore.authorizationStatusForEntityType_.assert_called_once_with(0)


def test_refusal_with_access_granted_and_no_text_says_so(
    kit: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    kit.EKEventStore.authorizationStatusForEntityType_.return_value = 3
    monkeypatch.setattr(calendar_eventkit, "_request_access", lambda store: (False, ""))
    with pytest.raises(CalendarError) as raised:
        write(None)
    assert str(raised.value) == "Календарь отказал при выданном доступе: без текста"
