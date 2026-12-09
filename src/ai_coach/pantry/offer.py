"""Списание из кладовой по составу варианта блюда («Съел вариант» в пульте)."""

import re
import sqlite3
from typing import Any

from ai_coach.pantry.batches import batches_of
from ai_coach.pantry.service import PantryEntry, normalize, record
from ai_coach.store.journal import delete_food
from ai_coach.store.pantry import add_entry, list_entries

QTY = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(г|мл|шт)\s*$")
UNITS = {"г": "g", "мл": "ml", "шт": "pcs"}


def parse_qty(text: str) -> tuple[float, str] | None:
    """«150 г» -> (150.0, "g"); «мл» -> ml, «шт» -> pcs; иначе и при количестве 0 - None."""
    found = QTY.match(text)
    if found is None:
        return None
    amount = float(found[1].replace(",", "."))
    return (amount, UNITS[found[2]]) if amount > 0 else None


def use_offer(
    conn: sqlite3.Connection, items: list[dict[str, Any]], food_id: int, now: str
) -> dict[str, list[str]]:
    """Списать строки состава (what, qty), что есть в кладовой под тем же именем и единицей; запись
    use с note «food:<id>». Ответ: used и skipped - «<what> <qty>» как в варианте, warnings."""
    used: list[str] = []
    skipped: list[str] = []
    warnings: list[str] = []
    for item in items:
        line = f"{item['what']} {item['qty']}"
        name = normalize(item["what"])
        amount = parse_qty(item["qty"])
        entries = list_entries(conn, name)
        if amount is None or not entries or entries[0]["unit"] != amount[1]:
            skipped.append(line)
            continue
        entry = PantryEntry("use", name, amount[0], amount[1], now, note=f"food:{food_id}")
        warning = record(conn, entry)
        used.append(line)
        if warning:
            warnings.append(warning)
    return {"used": used, "skipped": skipped, "warnings": warnings}


def return_food(conn: sqlite3.Connection, food_id: int, now: str) -> list[str]:
    """Вернуть в кладовую списанное по записи еды food_id (записи use с note «food:<id>»): на
    каждую - add с note «return:food:<id>». Уже возвращено - ничего.
    Ответ: строки «<item> <qty> <unit>»."""
    mark = f"return:food:{food_id}"
    entries = list_entries(conn)
    if any(e["note"] == mark for e in entries):
        return []
    returned: list[str] = []
    for index, entry in enumerate(entries):
        if entry["op"] == "use" and entry["note"] == f"food:{food_id}":
            qty = _taken(entries[:index], entry)
            if qty <= 0:
                continue
            values = {"item": entry["item"], "qty": qty, "unit": entry["unit"]}
            add_entry(conn, values | {"op": "add", "logged_at": now, "note": mark})
            returned.append(f"{entry['item']} {qty:g} {entry['unit']}")
    return returned


def _taken(before: list[dict[str, Any]], use: dict[str, Any]) -> float:
    """Сколько списала запись use на деле: не больше остатка продукта перед ней."""
    same = [e for e in before if e["item"] == use["item"]]
    return min(use["qty"], sum(b["qty"] for b in batches_of(same)))


def delete_eaten(conn: sqlite3.Connection, food_id: int, now: str) -> list[str] | None:
    """Удалить запись еды (пометка) и вернуть списанное в кладовую. None - записи нет или она
    уже удалена; иначе строки ответа: «Запись еды N удалена.» и «Вернул в кладовую: …»."""
    if not delete_food(conn, food_id, now):
        return None
    returned = return_food(conn, food_id, now)
    back = [f"Вернул в кладовую: {', '.join(returned)}."] if returned else []
    return [f"Запись еды {food_id} удалена.", *back]
