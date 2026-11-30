"""Джетлаг: смена пояса по смещению места в weather_now (Н60, партия 1).

Числа выдуманные. Смещения в часах для краткости, в базе - секунды; D - день первой строки с новым
смещением.
"""

import sqlite3
from datetime import date, timedelta
from typing import Any

import pytest

D = date(2026, 11, 10)


def put_zone(
    conn: sqlite3.Connection, day: date, hours: float, source: str = "macos", time: str = "12:00"
) -> None:
    conn.execute(
        "INSERT INTO weather_now (observed_at, temperature, apparent, code, wind, pressure, "
        "fetched_at, lat, lon, place_source, utc_offset_seconds) "
        "VALUES (?, 3.7, 0.3, 2, 3.09, 1018.4, '2026-11-01T14:10:00', 52.5, 13.4, ?, ?)",
        (f"{day.isoformat()}T{time}", source, int(hours * 3600)),
    )
    conn.commit()


def put_shift(conn: sqlite3.Connection, hours: float, arrived: date = D) -> None:
    """Сутки до прилёта - смещение 0, в день прилёта - смещение hours."""
    put_zone(conn, arrived - timedelta(days=1), 0)
    put_zone(conn, arrived, hours)


def report(conn: sqlite3.Connection, day: date) -> dict[str, Any]:
    from ai_coach.load.jetlag import jetlag_report

    return jetlag_report(conn, day.isoformat())


def test_no_macos_rows_gives_no_shift_and_no_signals(conn: sqlite3.Connection) -> None:
    result = report(conn, D)
    assert result["shift"] is None
    assert result["signals"] == []


def test_same_offset_in_all_rows_gives_no_shift(conn: sqlite3.Connection) -> None:
    put_zone(conn, D - timedelta(days=3), 1)
    put_zone(conn, D - timedelta(days=1), 1)
    assert report(conn, D)["shift"] is None


def test_shift_east_five_on_arrival_day(conn: sqlite3.Connection) -> None:
    put_shift(conn, 5)
    shift = report(conn, D)["shift"]
    assert shift == {
        "zones": 5,
        "direction": "east",
        "arrived": D.isoformat(),
        "day_n": 1,
        "days": 5,
        "until": (D + timedelta(days=4)).isoformat(),
    }


def test_shift_east_five_gives_signal_with_day_and_limit(conn: sqlite3.Connection) -> None:
    put_shift(conn, 5)
    assert report(conn, D)["signals"] == [{"kind": "jetlag", "value": 1, "limit": 5}]


def test_report_has_date(conn: sqlite3.Connection) -> None:
    assert report(conn, D)["date"] == D.isoformat()


def test_last_day_of_window_still_has_signal(conn: sqlite3.Connection) -> None:
    put_shift(conn, 5)
    result = report(conn, D + timedelta(days=4))
    assert result["shift"]["day_n"] == 5
    assert result["signals"] == [{"kind": "jetlag", "value": 5, "limit": 5}]


def test_day_after_window_gives_no_shift(conn: sqlite3.Connection) -> None:
    put_shift(conn, 5)
    result = report(conn, D + timedelta(days=5))
    assert result["shift"] is None
    assert result["signals"] == []


@pytest.mark.parametrize(("hours", "days"), [(-6, 3), (-5, 3), (-3, 2)])
def test_shift_west_takes_half_day_per_zone_rounded_up(
    conn: sqlite3.Connection, hours: float, days: int
) -> None:
    put_shift(conn, hours)
    shift = report(conn, D)["shift"]
    assert shift["direction"] == "west"
    assert shift["zones"] == abs(hours)
    assert shift["days"] == days


def test_shift_of_two_zones_is_below_threshold(conn: sqlite3.Connection) -> None:
    put_shift(conn, 2)
    result = report(conn, D)
    assert result["shift"] is None
    assert result["signals"] == []


def test_shift_of_three_zones_east_is_threshold(conn: sqlite3.Connection) -> None:
    put_shift(conn, 3)
    result = report(conn, D)
    assert result["shift"]["days"] == 3
    assert result["signals"] == [{"kind": "jetlag", "value": 1, "limit": 3}]


def test_half_hour_shift_is_counted_and_rounded_up(conn: sqlite3.Connection) -> None:
    put_shift(conn, 5.5)
    shift = report(conn, D)["shift"]
    assert shift["zones"] == 5.5
    assert shift["days"] == 6


def test_shift_over_twelve_hours_goes_the_short_way(conn: sqlite3.Connection) -> None:
    put_shift(conn, 14)
    shift = report(conn, D)["shift"]
    assert shift["zones"] == 10
    assert shift["direction"] == "west"


def test_config_row_with_other_offset_is_ignored(conn: sqlite3.Connection) -> None:
    put_zone(conn, D - timedelta(days=1), 0)
    put_zone(conn, D, 5, source="config")
    assert report(conn, D)["shift"] is None


def test_last_of_two_shifts_wins(conn: sqlite3.Connection) -> None:
    put_zone(conn, D - timedelta(days=1), 0)
    put_zone(conn, D, 5)
    put_zone(conn, D + timedelta(days=3), 0)
    shift = report(conn, D + timedelta(days=3))["shift"]
    assert shift["direction"] == "west"
    assert shift["arrived"] == (D + timedelta(days=3)).isoformat()
    assert shift["day_n"] == 1
    assert shift["days"] == 3


def test_shift_older_than_lookback_gives_no_shift(conn: sqlite3.Connection) -> None:
    from ai_coach.load.jetlag import LOOKBACK_DAYS

    old = D - timedelta(days=LOOKBACK_DAYS + 1)
    put_shift(conn, 5, arrived=old)
    assert report(conn, D)["shift"] is None


def test_report_for_day_before_arrival_gives_no_shift(conn: sqlite3.Connection) -> None:
    put_shift(conn, 5)
    assert report(conn, D - timedelta(days=1))["shift"] is None


def put_chain(conn: sqlite3.Connection, steps: list[tuple[int, float]]) -> None:
    """Накануне первой смены - смещение 0, дальше (день от D, смещение в часах) по порядку."""
    put_zone(conn, D + timedelta(days=min(d for d, _ in steps) - 1), 0)
    for offset_day, hours in steps:
        put_zone(conn, D + timedelta(days=offset_day), hours)


def test_small_shift_after_big_does_not_hide_it(conn: sqlite3.Connection) -> None:
    put_chain(conn, [(0, 5), (2, 6)])
    result = report(conn, D + timedelta(days=2))
    assert result["shift"] == {
        "zones": 5,
        "direction": "east",
        "arrived": D.isoformat(),
        "day_n": 3,
        "days": 5,
        "until": (D + timedelta(days=4)).isoformat(),
    }
    assert result["signals"] == [{"kind": "jetlag", "value": 3, "limit": 5}]


def test_small_shift_after_big_last_day_of_big_window(conn: sqlite3.Connection) -> None:
    put_chain(conn, [(0, 5), (2, 6)])
    assert report(conn, D + timedelta(days=4))["shift"]["day_n"] == 5


def test_small_shift_after_big_gives_nothing_after_big_window(conn: sqlite3.Connection) -> None:
    put_chain(conn, [(0, 5), (2, 6)])
    result = report(conn, D + timedelta(days=5))
    assert result["shift"] is None
    assert result["signals"] == []


def test_small_shift_back_does_not_hide_big_east(conn: sqlite3.Connection) -> None:
    put_chain(conn, [(0, 5), (1, 3)])
    shift = report(conn, D + timedelta(days=1))["shift"]
    assert (shift["zones"], shift["direction"], shift["day_n"]) == (5, "east", 2)
    assert shift["arrived"] == D.isoformat()


def test_small_shift_before_big_is_skipped(conn: sqlite3.Connection) -> None:
    put_chain(conn, [(-2, 1), (0, 6)])
    shift = report(conn, D)["shift"]
    assert (shift["zones"], shift["arrived"], shift["day_n"]) == (5, D.isoformat(), 1)


def test_transfer_in_one_day_takes_last_big_pair_not_sum(conn: sqlite3.Connection) -> None:
    put_zone(conn, D - timedelta(days=1), 0)
    put_zone(conn, D, 2, time="08:00")
    put_zone(conn, D, 5, time="14:00")
    shift = report(conn, D)["shift"]
    assert (shift["zones"], shift["direction"], shift["days"]) == (3, "east", 3)


def test_two_small_shifts_give_no_shift(conn: sqlite3.Connection) -> None:
    put_chain(conn, [(0, 2), (1, 4)])
    assert report(conn, D + timedelta(days=1))["shift"] is None


def test_back_and_forth_does_not_return_to_earlier_big_shift(conn: sqlite3.Connection) -> None:
    put_chain(conn, [(0, 8), (3, 0)])
    assert report(conn, D + timedelta(days=7))["shift"] is None


def test_zone_shift_small_after_big_over_rows_without_base() -> None:
    from ai_coach.load.jetlag import zone_shift

    rows = [
        {"observed_at": "2026-11-09T12:00", "utc_offset_seconds": 0},
        {"observed_at": "2026-11-10T12:00", "utc_offset_seconds": 5 * 3600},
        {"observed_at": "2026-11-12T12:00", "utc_offset_seconds": 6 * 3600},
    ]
    assert zone_shift(rows, "2026-11-12") == {
        "zones": 5,
        "direction": "east",
        "arrived": "2026-11-10",
        "day_n": 3,
        "days": 5,
        "until": "2026-11-14",
    }


def test_zone_shift_is_pure_over_rows_and_day() -> None:
    from ai_coach.load.jetlag import zone_shift

    rows = [
        {"observed_at": "2026-11-09T12:00", "utc_offset_seconds": 0},
        {"observed_at": "2026-11-10T12:00", "utc_offset_seconds": 5 * 3600},
    ]
    found = zone_shift(rows, D.isoformat())
    assert found is not None
    assert found["direction"] == "east"


def test_adapt_days_east_day_per_zone_west_half_rounded_up() -> None:
    from ai_coach.load.jetlag import adapt_days

    assert adapt_days(5, "east") == 5
    assert adapt_days(5, "west") == 3
    assert adapt_days(3, "west") == 2


def test_shift_of_exactly_plus_twelve_hours_is_east(conn: sqlite3.Connection) -> None:
    put_shift(conn, 12)
    shift = report(conn, D)["shift"]
    assert shift["zones"] == 12
    assert shift["direction"] == "east"
    assert shift["days"] == 12


def test_shift_of_exactly_minus_twelve_hours_is_west(conn: sqlite3.Connection) -> None:
    put_shift(conn, -12)
    shift = report(conn, D)["shift"]
    assert shift["zones"] == 12
    assert shift["direction"] == "west"
    assert shift["days"] == 6


def test_shift_under_minus_twelve_hours_goes_east_the_short_way(conn: sqlite3.Connection) -> None:
    put_shift(conn, -13)
    shift = report(conn, D)["shift"]
    assert shift["zones"] == 11
    assert shift["direction"] == "east"
    assert shift["days"] == 11


def test_whole_zones_are_int_not_float(conn: sqlite3.Connection) -> None:
    put_shift(conn, 5)
    assert type(report(conn, D)["shift"]["zones"]) is int
