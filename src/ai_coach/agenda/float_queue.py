"""Очередь плавающего плана дня (Н55): чистая геометрия, базы не знает."""

from datetime import datetime, timedelta
from typing import Any

from ai_coach.agenda.slots import ceil_step
from ai_coach.workload.service import Span


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _units(movable: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Блоки, склеенные по glue (id следующего блока), в отрезки по порядку."""
    units: list[list[dict[str, Any]]] = []
    glued_to: Any = None
    for block in movable:
        if units and glued_to is not None and block["id"] == glued_to:
            units[-1].append(block)
        else:
            units.append([block])
        glued_to = block.get("glue")
    return units


def _fit(desired: datetime, length: timedelta, hard: list[Span]) -> datetime:
    """Первое начало не раньше desired, при котором отрезок длины length не задевает hard."""
    begin = desired
    moved = True
    while moved:
        moved = False
        for first, last in hard:
            if begin < last and first < begin + length:
                begin = ceil_step(last)
                moved = True
    return begin


def _shifted(unit: list[dict[str, Any]], shift: timedelta) -> list[dict[str, Any]]:
    return [
        {
            "id": block["id"],
            "start_at": (at(block["start_at"]) + shift).isoformat(timespec="seconds"),
            "end_at": (at(block["end_at"]) + shift).isoformat(timespec="seconds"),
        }
        for block in unit
    ]


def float_queue(
    movable: list[dict[str, Any]], hard: list[Span], start: datetime, until: datetime
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Очередь от start: отрезки в прежнем порядке, каждый не раньше конца предыдущего плюс прежний
    зазор, мимо hard, целиком до until. Ответ - сдвинутые (id, start_at, end_at) и не влезшие
    (исходные строки; за не влезшим не влезают и следующие). Не влезшие стоят на месте, поэтому
    сдвинутые их обходят: очередь пересчитывается, пока список не влезших растёт. Δ ≤ 0 - оба
    списка пусты."""
    units = _units(sorted(movable, key=lambda block: block["start_at"]))
    if not units or start <= at(units[0][0]["start_at"]):
        return [], []
    staying: list[dict[str, Any]] = []
    while True:
        fixed = [(at(b["start_at"]), at(b["end_at"])) for b in staying]
        count = len(units) - sum(1 for u in units if u[0] in staying)
        moved, left = _queue(units[:count], hard + fixed, start, until)
        if not left:
            return moved, staying
        staying = left + staying


def _queue(
    units: list[list[dict[str, Any]]], hard: list[Span], start: datetime, until: datetime
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    taken = list(hard)
    moved: list[dict[str, Any]] = []
    left: list[dict[str, Any]] = []
    cursor = start
    previous_end: datetime | None = None
    for unit in units:
        first, last = at(unit[0]["start_at"]), at(unit[-1]["end_at"])
        gap = first - previous_end if previous_end is not None else timedelta(0)
        begin = _fit(cursor + max(gap, timedelta(0)), last - first, taken)
        if left or begin + (last - first) > until:
            left.extend(unit)
            continue
        moved.extend(_shifted(unit, begin - first))
        cursor = begin + (last - first)
        taken.append((begin, cursor))
        previous_end = last
    return moved, left
