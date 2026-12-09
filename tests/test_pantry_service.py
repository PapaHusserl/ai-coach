import sqlite3
from typing import Any

import pytest

from ai_coach.pantry.service import PantryEntry, missing, stock
from ai_coach.pantry.service import record as save


def record(
    conn: sqlite3.Connection, op: str, item: str, qty: float, unit: str, now: str, **fields: Any
) -> str | None:
    return save(conn, PantryEntry(op, item, qty, unit, now, **fields))


T1 = "2026-10-01T10:00:00"
T2 = "2026-10-02T10:00:00"
T3 = "2026-10-03T10:00:00"


def amounts(conn: sqlite3.Connection) -> dict[str, float]:
    return {row["item"]: row["qty"] for row in stock(conn)}


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM pantry_log").fetchone()[0]


def test_add_then_use_leaves_the_rest(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 500, "g", T1)
    record(conn, "use", "курица", 200, "g", T2)
    assert amounts(conn) == {"курица": 300}


def test_stock_row_has_item_qty_and_unit(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 500, "g", T1)
    row = stock(conn)[0]
    assert (row["item"], row["qty"], row["unit"]) == ("курица", 500, "g")


def test_set_replaces_the_stock(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 500, "g", T1)
    record(conn, "set", "курица", 1000, "g", T2)
    assert amounts(conn) == {"курица": 1000}


def test_entries_before_set_do_not_matter(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 500, "g", T1)
    record(conn, "use", "курица", 100, "g", T1)
    record(conn, "set", "курица", 1000, "g", T2)
    record(conn, "add", "курица", 50, "g", T3)
    assert amounts(conn) == {"курица": 1050}


def test_set_to_zero_removes_item_from_stock(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 500, "g", T1)
    record(conn, "set", "курица", 0, "g", T2)
    assert amounts(conn) == {}


def test_item_is_normalized_to_lower_case_without_extra_spaces(conn: sqlite3.Connection) -> None:
    record(conn, "add", "Курица ", 500, "g", T1)
    record(conn, "add", "курица", 100, "g", T2)
    assert amounts(conn) == {"курица": 600}


def test_inner_spaces_are_collapsed(conn: sqlite3.Connection) -> None:
    record(conn, "add", "рис  басмати", 100, "g", T1)
    record(conn, "add", " рис басмати", 100, "g", T2)
    assert amounts(conn) == {"рис басмати": 200}


def test_synonyms_are_not_merged(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 500, "g", T1)
    record(conn, "add", "куриная грудка", 300, "g", T1)
    assert amounts(conn) == {"курица": 500, "куриная грудка": 300}


def test_other_unit_for_known_item_is_an_error_and_writes_nothing(
    conn: sqlite3.Connection,
) -> None:
    record(conn, "add", "курица", 500, "g", T1)
    with pytest.raises(ValueError):
        record(conn, "add", "курица", 2, "pcs", T2)
    assert count(conn) == 1


@pytest.mark.parametrize("op", ["add", "use"])
@pytest.mark.parametrize("qty", [0, -5])
def test_add_and_use_need_positive_qty(conn: sqlite3.Connection, op: str, qty: float) -> None:
    with pytest.raises(ValueError):
        record(conn, op, "курица", qty, "g", T1)
    assert count(conn) == 0


def test_set_with_negative_qty_is_an_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError):
        record(conn, "set", "курица", -1, "g", T1)
    assert count(conn) == 0


def test_unknown_unit_is_an_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError):
        record(conn, "add", "курица", 1, "kg", T1)
    assert count(conn) == 0


def test_unknown_op_is_an_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError):
        record(conn, "delete", "курица", 1, "g", T1)
    assert count(conn) == 0


def test_empty_item_is_an_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError):
        record(conn, "add", "   ", 1, "g", T1)
    assert count(conn) == 0


def test_use_more_than_stock_gives_zero_and_warning_without_exception(
    conn: sqlite3.Connection,
) -> None:
    record(conn, "add", "курица", 100, "g", T1)
    warnings = record(conn, "use", "курица", 300, "g", T2)
    assert warnings
    assert amounts(conn) == {}


def test_normal_use_has_no_warnings(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 100, "g", T1)
    assert not record(conn, "use", "курица", 50, "g", T2)


def test_overuse_does_not_become_debt_for_next_add(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 100, "g", T1)
    record(conn, "use", "курица", 300, "g", T2)
    record(conn, "set", "курица", 50, "g", T3)
    assert amounts(conn) == {"курица": 50}


def test_stock_of_empty_pantry_is_empty(conn: sqlite3.Connection) -> None:
    assert stock(conn) == []


def test_missing_lists_what_to_buy(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 200, "g", T1)
    need = [
        {"item": "курица", "qty": 300, "unit": "g"},
        {"item": "рис", "qty": 100, "unit": "g"},
    ]
    result = {r["item"]: (r["qty"], r["unit"]) for r in missing(conn, need)}
    assert result == {"курица": (100, "g"), "рис": (100, "g")}


def test_missing_is_empty_when_everything_is_there(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 300, "g", T1)
    record(conn, "add", "рис", 100, "g", T1)
    need = [
        {"item": "курица", "qty": 300, "unit": "g"},
        {"item": "рис", "qty": 100, "unit": "g"},
    ]
    assert missing(conn, need) == []


def test_missing_normalizes_item_names(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 300, "g", T1)
    assert missing(conn, [{"item": "Курица ", "qty": 300, "unit": "g"}]) == []


# --- П20: статус продукта (числа выдуманные) ---

SAME_DAY = "2026-10-01"
DAYS_6 = "2026-10-07"
DAYS_7 = "2026-10-08"
DAYS_8 = "2026-10-09"


def statuses(conn: sqlite3.Connection, today: str = SAME_DAY) -> dict[str, str]:
    return {row["item"]: row["status"] for row in stock(conn, today)}


def test_use_down_to_20_percent_is_low(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 1000, "g", T1)
    record(conn, "use", "курица", 800, "g", T1)
    assert statuses(conn) == {"курица": "low"}


def test_use_down_to_exactly_25_percent_is_low(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 1000, "g", T1)
    record(conn, "use", "курица", 750, "g", T1)
    assert statuses(conn) == {"курица": "low"}


def test_use_down_to_30_percent_is_have(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 1000, "g", T1)
    record(conn, "use", "курица", 700, "g", T1)
    assert statuses(conn) == {"курица": "have"}


def test_set_restarts_peak(conn: sqlite3.Connection) -> None:
    record(conn, "add", "курица", 1000, "g", T1)
    record(conn, "set", "курица", 200, "g", T2)
    row = stock(conn, "2026-10-02")[0]
    assert (row["status"], row["peak"]) == ("have", 200)


def test_peak_is_highest_stock_since_set(conn: sqlite3.Connection) -> None:
    # числа выдуманные: 1000 - 300 + 400 = 1100 - пик
    record(conn, "add", "курица", 1000, "g", T1)
    record(conn, "use", "курица", 300, "g", T1)
    record(conn, "add", "курица", 400, "g", T2)
    assert stock(conn, "2026-10-02")[0]["peak"] == 1100


def test_small_plus_does_not_lift_low(conn: sqlite3.Connection) -> None:
    # решение по ревью П20: «+» 50 г к 200 при пике 1000 - всё ещё «кончается»; числа выдуманные
    record(conn, "add", "курица", 1000, "g", T1)
    record(conn, "use", "курица", 800, "g", T1)
    record(conn, "add", "курица", 50, "g", T2)
    row = stock(conn, "2026-10-02")[0]
    assert (row["status"], row["peak"]) == ("low", 1000)


def test_pieces_with_one_left_are_low(conn: sqlite3.Connection) -> None:
    record(conn, "add", "яйца", 6, "pcs", T1)
    record(conn, "use", "яйца", 5, "pcs", T1)
    assert statuses(conn) == {"яйца": "low"}


def test_pieces_with_two_left_are_have(conn: sqlite3.Connection) -> None:
    record(conn, "add", "яйца", 6, "pcs", T1)
    record(conn, "use", "яйца", 4, "pcs", T1)
    assert statuses(conn) == {"яйца": "have"}


def test_pieces_rule_beats_quarter_rule_one_of_two_is_low(conn: sqlite3.Connection) -> None:
    record(conn, "add", "яйца", 2, "pcs", T1)
    record(conn, "use", "яйца", 1, "pcs", T1)
    assert statuses(conn) == {"яйца": "low"}


def test_last_record_8_days_ago_is_unsure(conn: sqlite3.Connection) -> None:
    record(conn, "add", "рис", 1000, "g", T1)
    assert statuses(conn, DAYS_8) == {"рис": "unsure"}


def test_last_record_7_days_ago_is_have(conn: sqlite3.Connection) -> None:
    record(conn, "add", "рис", 1000, "g", T1)
    assert statuses(conn, DAYS_7) == {"рис": "have"}


def test_last_record_6_days_ago_is_have(conn: sqlite3.Connection) -> None:
    record(conn, "add", "рис", 1000, "g", T1)
    assert statuses(conn, DAYS_6) == {"рис": "have"}


def test_fresh_use_record_makes_item_sure_again(conn: sqlite3.Connection) -> None:
    record(conn, "add", "рис", 1000, "g", T1)
    record(conn, "use", "рис", 100, "g", "2026-10-08T10:00:00")
    assert statuses(conn, DAYS_8) == {"рис": "have"}


def test_low_beats_unsure(conn: sqlite3.Connection) -> None:
    record(conn, "add", "рис", 1000, "g", T1)
    record(conn, "use", "рис", 900, "g", T1)
    assert statuses(conn, DAYS_8) == {"рис": "low"}


def test_stock_without_today_uses_current_date(conn: sqlite3.Connection) -> None:
    record(conn, "add", "рис", 1000, "g", T1)
    assert stock(conn)[0]["status"] == "unsure"


def test_to_buy_has_low_and_unsure_but_not_have(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.service import to_buy

    record(conn, "add", "курица", 1000, "g", "2026-10-08T10:00:00")
    record(conn, "use", "курица", 900, "g", "2026-10-08T10:00:00")
    record(conn, "add", "рис", 1000, "g", T1)
    record(conn, "add", "гречка", 1000, "g", "2026-10-08T10:00:00")
    names = set(to_buy(stock(conn, DAYS_8)))
    assert names == {"курица", "рис"}


def test_to_buy_of_everything_in_stock_is_empty(conn: sqlite3.Connection) -> None:
    from ai_coach.pantry.service import to_buy

    record(conn, "add", "гречка", 1000, "g", T1)
    assert to_buy(stock(conn, SAME_DAY)) == []
