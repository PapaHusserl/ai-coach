import sqlite3

import pytest

from ai_coach.pantry.service import PantryEntry, stock
from ai_coach.pantry.service import record as save
from ai_coach.store.pantry import list_entries

T1 = "2026-11-08 08:00:00"
T2 = "2026-11-08 12:00:00"


def add(conn: sqlite3.Connection, item: str, qty: float, unit: str) -> None:
    save(conn, PantryEntry("add", item, qty, unit, T1))


def amounts(conn: sqlite3.Connection) -> dict[str, float]:
    return {row["item"]: row["qty"] for row in stock(conn)}


def use_count(conn: sqlite3.Connection) -> int:
    return len([e for e in list_entries(conn) if e["op"] == "use"])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("150 г", (150.0, "g")),
        ("200 мл", (200.0, "ml")),
        ("2 шт", (2.0, "pcs")),
        ("1,5 шт", (1.5, "pcs")),
        ("горсть", None),
        ("", None),
        ("150", None),
        ("0 г", None),
        ("0,0 г", None),
        ("0 шт", None),
    ],
)
def test_parse_qty(text: str, expected: tuple[float, str] | None) -> None:
    from ai_coach.pantry.offer import parse_qty

    assert parse_qty(text) == expected


def test_use_offer_writes_use_with_food_note_and_lowers_stock(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import use_offer

    add(conn, "рис", 500, "g")
    result = use_offer(conn, [{"what": "рис", "qty": "150 г"}], 7, T2)
    assert amounts(conn) == {"рис": 350}
    [use] = [e for e in list_entries(conn) if e["op"] == "use"]
    assert use["note"] == "food:7"
    assert result == {"used": ["рис 150 г"], "skipped": [], "warnings": []}


def test_use_offer_skips_product_not_in_pantry(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import use_offer

    result = use_offer(conn, [{"what": "соус", "qty": "20 г"}], 7, T2)
    assert result == {"used": [], "skipped": ["соус 20 г"], "warnings": []}
    assert list_entries(conn) == []


def test_use_offer_skips_other_unit(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import use_offer

    add(conn, "молоко", 1000, "ml")
    result = use_offer(conn, [{"what": "молоко", "qty": "50 г"}], 7, T2)
    assert result["skipped"] == ["молоко 50 г"]
    assert (result["used"], use_count(conn)) == ([], 0)
    assert amounts(conn) == {"молоко": 1000}


def test_use_offer_skips_unreadable_qty(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import use_offer

    add(conn, "зелень", 100, "g")
    result = use_offer(conn, [{"what": "зелень", "qty": "горсть"}], 7, T2)
    assert result["skipped"] == ["зелень горсть"]
    assert (result["used"], use_count(conn)) == ([], 0)
    assert amounts(conn) == {"зелень": 100}


def test_use_offer_more_than_stock_leaves_zero_with_warning(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import use_offer

    add(conn, "рис", 100, "g")
    result = use_offer(conn, [{"what": "рис", "qty": "150 г"}], 7, T2)
    assert amounts(conn) == {}
    assert result["warnings"] == ["рис: списано больше остатка, остаток 0."]
    assert result["used"] == ["рис 150 г"]


@pytest.mark.parametrize(
    ("what", "qty", "unit", "line"),
    [
        ("соль", "0 г", "g", "соль 0 г"),
        ("соль", "0,0 г", "g", "соль 0,0 г"),
        ("яйцо", "0 шт", "pcs", "яйцо 0 шт"),
    ],
)
def test_use_offer_skips_zero_qty_without_error(
    conn: sqlite3.Connection, what: str, qty: str, unit: str, line: str
) -> None:
    from ai_coach.pantry.offer import use_offer

    add(conn, what, 100, unit)
    result = use_offer(conn, [{"what": what, "qty": qty}], 7, T2)
    assert result == {"used": [], "skipped": [line], "warnings": []}
    assert (use_count(conn), amounts(conn)) == (0, {what: 100})


def test_use_offer_product_with_zero_stock_goes_to_used_with_warning(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.pantry.offer import use_offer

    add(conn, "рис", 100, "g")
    save(conn, PantryEntry("use", "рис", 100, "g", "2026-11-08 09:00:00"))
    result = use_offer(conn, [{"what": "рис", "qty": "150 г"}], 7, T2)
    assert result["used"] == ["рис 150 г"]
    assert result["skipped"] == []
    assert result["warnings"] == ["рис: списано больше остатка, остаток 0."]
    assert use_count(conn) == 2


def test_use_offer_matches_name_by_normalize(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import use_offer

    add(conn, "рис басмати", 500, "g")
    use_offer(conn, [{"what": "  Рис   Басмати ", "qty": "100 г"}], 7, T2)
    assert amounts(conn) == {"рис басмати": 400}


def test_use_offer_mixed_items_split_between_used_and_skipped(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import use_offer

    add(conn, "яйцо", 10, "pcs")
    items = [{"what": "яйцо", "qty": "2 шт"}, {"what": "соус", "qty": "20 г"}]
    result = use_offer(conn, items, 7, T2)
    assert (result["used"], result["skipped"]) == (["яйцо 2 шт"], ["соус 20 г"])
    assert amounts(conn) == {"яйцо": 8}


# --- П20: возврат списанного (числа выдуманные) ---

T3 = "2026-11-08 18:00:00"


def returns(conn: sqlite3.Connection) -> list[dict]:
    return [e for e in list_entries(conn) if str(e["note"]).startswith("return:")]


def test_return_food_restores_the_stock(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import return_food, use_offer

    add(conn, "рис", 500, "g")
    add(conn, "яйцо", 10, "pcs")
    use_offer(conn, [{"what": "рис", "qty": "150 г"}, {"what": "яйцо", "qty": "2 шт"}], 7, T2)
    return_food(conn, 7, T3)
    assert amounts(conn) == {"рис": 500, "яйцо": 10}


def test_return_food_writes_add_with_return_note(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import return_food, use_offer

    add(conn, "рис", 500, "g")
    use_offer(conn, [{"what": "рис", "qty": "150 г"}], 7, T2)
    return_food(conn, 7, T3)
    [back] = returns(conn)
    assert (back["op"], back["item"], back["qty"], back["unit"]) == ("add", "рис", 150, "g")
    assert back["note"] == "return:food:7"


def test_return_food_returns_lines_item_qty_unit(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import return_food, use_offer

    add(conn, "рис", 500, "g")
    add(conn, "яйцо", 10, "pcs")
    use_offer(conn, [{"what": "рис", "qty": "150 г"}, {"what": "яйцо", "qty": "2 шт"}], 7, T2)
    assert sorted(return_food(conn, 7, T3)) == ["рис 150 g", "яйцо 2 pcs"]


def test_return_food_twice_gives_no_second_return(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import return_food, use_offer

    add(conn, "рис", 500, "g")
    use_offer(conn, [{"what": "рис", "qty": "150 г"}], 7, T2)
    return_food(conn, 7, T3)
    assert return_food(conn, 7, T3) == []
    assert (len(returns(conn)), amounts(conn)) == (1, {"рис": 500})


def test_return_food_without_use_is_empty_and_writes_nothing(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import return_food

    add(conn, "рис", 500, "g")
    assert return_food(conn, 7, T3) == []
    assert returns(conn) == []


def test_return_food_ignores_use_of_other_food(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import return_food, use_offer

    add(conn, "рис", 500, "g")
    use_offer(conn, [{"what": "рис", "qty": "150 г"}], 8, T2)
    assert return_food(conn, 7, T3) == []
    assert amounts(conn) == {"рис": 350}


def test_delete_eaten_joins_two_returned_products_with_comma_space(
    conn: sqlite3.Connection,
) -> None:
    from ai_coach.pantry.offer import delete_eaten, use_offer
    from ai_coach.store.journal import add_food

    add(conn, "рис", 500, "g")
    add(conn, "яйцо", 10, "pcs")
    food_id = add_food(conn, {"logged_at": T2, "text": "рис с яйцом"})
    use_offer(conn, [{"what": "рис", "qty": "150 г"}, {"what": "яйцо", "qty": "2 шт"}], food_id, T2)
    lines = delete_eaten(conn, food_id, T3)
    assert lines is not None
    assert lines[0] == f"Запись еды {food_id} удалена."
    assert lines[1] in (
        "Вернул в кладовую: рис 150 g, яйцо 2 pcs.",
        "Вернул в кладовую: яйцо 2 pcs, рис 150 g.",
    )
    assert len(lines) == 2


def test_save_food_with_offer_writes_use_with_note_of_the_new_food_id(
    conn: sqlite3.Connection,
) -> None:
    from workload_fakes import coach_event

    from ai_coach.store.agenda import add_event
    from ai_coach.store.meal_offer import replace_offers
    from ai_coach.web.food import save_food

    day = "2026-11-08"
    event_id = add_event(
        conn,
        coach_event(
            kind="meal",
            title="Обед",
            date=day,
            start_at=f"{day}T12:00:00",
            end_at=f"{day}T13:00:00",
        ),
    )
    item = {"what": "рис", "qty": "150 г", "kcal": 200, "protein_g": 4, "fat_g": 1, "carbs_g": 40}
    replace_offers(conn, event_id, day, [{"name": "Рис", "items": [item], "groups": []}])
    [offer] = conn.execute("SELECT id FROM meal_offer").fetchall()
    add(conn, "рис", 500, "g")
    base = {"event_id": event_id, "date": day, "logged_at": f"{day} 12:00:00"}
    food_id = save_food(conn, {"offer_id": offer["id"]}, base, T2)
    [use] = [e for e in list_entries(conn) if e["op"] == "use"]
    assert use["note"] == f"food:{food_id}"
    assert amounts(conn) == {"рис": 350}


def test_return_food_gives_back_only_what_was_really_taken(conn: sqlite3.Connection) -> None:
    # ревью П20: дома 100 г, вариант списал «300 г» (остаток 0) - вернуть 100, не 300
    from ai_coach.pantry.offer import return_food, use_offer

    add(conn, "рис", 100, "g")
    use_offer(conn, [{"what": "рис", "qty": "300 г"}], 7, T2)
    assert return_food(conn, 7, T3) == ["рис 100 g"]
    assert amounts(conn) == {"рис": 100}


def test_return_food_skips_use_when_nothing_was_left(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.offer import return_food, use_offer

    add(conn, "рис", 100, "g")
    save(conn, PantryEntry("use", "рис", 100, "g", T1))
    use_offer(conn, [{"what": "рис", "qty": "50 г"}], 7, T2)
    assert return_food(conn, 7, T3) == []
    assert returns(conn) == []


def test_return_does_not_count_as_fresh_record(conn: sqlite3.Connection) -> None:
    # ревью П20: возврат не сверка - updated_at остаётся временем списания
    from ai_coach.pantry.offer import return_food, use_offer

    add(conn, "рис", 500, "g")
    use_offer(conn, [{"what": "рис", "qty": "150 г"}], 7, T2)
    return_food(conn, 7, T3)
    assert stock(conn)[0]["updated_at"] == T2
