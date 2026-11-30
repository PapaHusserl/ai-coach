"""Джетлаг: смена пояса по смещению места в weather_now (Н60, партия 1).

Смена - последняя пара соседних строк macos в окне LOOKBACK_DAYS с разницей смещений от MIN_ZONES
поясов (меньшие пропускаются); пояса, направление и срок адаптации считаются по ней.
Правило грубое (консенсус 2021), не норма.
"""

import math
import sqlite3
from datetime import date, timedelta
from typing import Any

from ai_coach.store.weather import list_zone_offsets

MIN_ZONES = 3
EAST_DAYS_PER_ZONE = 1.0
WEST_DAYS_PER_ZONE = 0.5
LOOKBACK_DAYS = 14
SECONDS_IN_HOUR = 3600
HALF_DAY_HOURS = 12
DAY_HOURS = 24


def adapt_days(zones: float, direction: str) -> int:
    """Срок адаптации в днях: на восток - день на пояс, на запад - полдня, вверх до целого."""
    per_zone = EAST_DAYS_PER_ZONE if direction == "east" else WEST_DAYS_PER_ZONE
    return math.ceil(zones * per_zone)


def zone_shift(rows: list[dict[str, Any]], day: str) -> dict[str, Any] | None:
    """Последняя смена пояса от MIN_ZONES (меньшие пропускаются), день `day` внутри её срока
    адаптации, иначе None (к ранней смене не возвращаемся).
    rows - observed_at и utc_offset_seconds по возрастанию времени."""
    found = None
    for before, after in zip(rows, rows[1:], strict=False):
        hours = (after["utc_offset_seconds"] - before["utc_offset_seconds"]) / SECONDS_IN_HOUR
        if hours > HALF_DAY_HOURS:
            hours -= DAY_HOURS
        elif hours < -HALF_DAY_HOURS:
            hours += DAY_HOURS
        if abs(hours) >= MIN_ZONES:
            found = (after, hours)
    if found is None:
        return None
    after, hours = found
    zones = abs(hours)
    direction = "east" if hours > 0 else "west"
    days = adapt_days(zones, direction)
    arrived = date.fromisoformat(after["observed_at"][:10])
    day_n = (date.fromisoformat(day) - arrived).days + 1
    if not 1 <= day_n <= days:
        return None
    return {
        "zones": int(zones) if zones.is_integer() else zones,
        "direction": direction,
        "arrived": arrived.isoformat(),
        "day_n": day_n,
        "days": days,
        "until": (arrived + timedelta(days=days - 1)).isoformat(),
    }


def jetlag_report(conn: sqlite3.Connection, day: str) -> dict[str, Any]:
    """{date, shift, signals}: shift - zones, direction, arrived, day_n, days, until или None;
    signals - один сигнал jetlag (value - день, limit - срок) в окне адаптации."""
    start = (date.fromisoformat(day) - timedelta(days=LOOKBACK_DAYS)).isoformat()
    shift = zone_shift(list_zone_offsets(conn, start, day), day)
    signals = [{"kind": "jetlag", "value": shift["day_n"], "limit": shift["days"]}] if shift else []
    return {"date": day, "shift": shift, "signals": signals}
