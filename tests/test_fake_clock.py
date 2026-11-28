"""Прямые тесты freeze. Даты выдуманные."""

import sys
import types
from datetime import date, datetime, timedelta, timezone

import pytest
from fake_clock import freeze


@pytest.fixture
def probe(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    module = types.ModuleType("ai_coach_clock_probe")
    module.datetime = datetime  # type: ignore[attr-defined]
    module.date = date  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ai_coach_clock_probe", module)
    return module


def test_freeze_sets_now(probe: types.ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch, "2030-01-02 03:04:05")
    assert probe.datetime.now() == datetime(2030, 1, 2, 3, 4, 5)


def test_freeze_sets_today(probe: types.ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch, "2030-01-02 03:04:05")
    assert probe.date.today() == date(2030, 1, 2)


def test_second_freeze_replaces_first(
    probe: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze(monkeypatch, "2030-01-02 03:04:05")
    freeze(monkeypatch, "2030-06-07 08:09:10")
    assert probe.datetime.now() == datetime(2030, 6, 7, 8, 9, 10)
    assert probe.date.today() == date(2030, 6, 7)


def test_freeze_now_with_tz_is_same_moment(
    probe: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze(monkeypatch, "2030-01-02 03:04:05")
    tz = timezone(timedelta(hours=5))
    expected = datetime(2030, 1, 2, 3, 4, 5).astimezone(tz)
    assert probe.datetime.now(tz) == expected
    assert probe.datetime.now(tz).utcoffset() == timedelta(hours=5)


def test_after_undo_real_classes_are_back(probe: types.ModuleType) -> None:
    with pytest.MonkeyPatch.context() as mp:
        freeze(mp, "2030-01-02 03:04:05")
        assert probe.datetime is not datetime
    assert probe.datetime is datetime
    assert probe.date is date
    assert not getattr(probe.datetime, "_fake_clock", False)
