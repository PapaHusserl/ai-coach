"""Шаг П20: миграция 0048 (meal_offer.deleted_at) и мягкое удаление вариантов блюд.
Числа выдуманные."""

import sqlite3
from importlib import resources
from pathlib import Path

from ai_coach.store.db import open_db, schema_version
from ai_coach.store.meal_offer import cancel_offers, get_offer, list_offers, replace_offers

DAY = "2026-11-07"


def one(name: str) -> dict:
    item = {"what": "яйца", "qty": "100 г", "kcal": 150, "protein_g": 10, "fat_g": 5, "carbs_g": 1}
    return {"name": name, "items": [item], "groups": ["eggs"]}


def migrate_from_47(tmp_path: Path) -> sqlite3.Connection:
    folder = resources.files("ai_coach.store").joinpath("migrations")
    old = sqlite3.connect(tmp_path / "v47.db")
    for number in range(1, 48):
        name = next(
            f for f in sorted(p.name for p in folder.iterdir()) if f.startswith(f"{number:04d}")
        )
        sql = folder.joinpath(name).read_text(encoding="utf-8")
        old.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    old.execute(
        "INSERT INTO meal_offer (event_id, date, position, name, items_json, kcal, protein_g,"
        " fat_g, carbs_g, groups_json) VALUES (1, ?, 1, 'Омлет', '[]', 1, 1, 1, 1, '[]')",
        (DAY,),
    )
    old.commit()
    old.close()
    return open_db(tmp_path / "v47.db")


def test_schema_version_is_at_least_48(conn: sqlite3.Connection) -> None:
    assert schema_version(conn) >= 48


def test_meal_offer_has_deleted_at_column(conn: sqlite3.Connection) -> None:
    columns = [r["name"] for r in conn.execute("PRAGMA table_info(meal_offer)")]
    assert "deleted_at" in columns


def test_migration_keeps_old_offers_alive(tmp_path: Path) -> None:
    conn = migrate_from_47(tmp_path)
    row = conn.execute("SELECT name, deleted_at FROM meal_offer").fetchone()
    assert (row["name"], row["deleted_at"]) == ("Омлет", None)


def test_replace_marks_old_offers_deleted_and_keeps_rows(conn: sqlite3.Connection) -> None:
    replace_offers(conn, 1, DAY, [one("Старый")])
    old_id = list_offers(conn, 1, DAY)[0]["id"]
    replace_offers(conn, 1, DAY, [one("Новый")])
    row = conn.execute("SELECT deleted_at FROM meal_offer WHERE id = ?", (old_id,)).fetchone()
    assert row["deleted_at"] is not None


def test_list_offers_after_replace_has_only_new(conn: sqlite3.Connection) -> None:
    replace_offers(conn, 1, DAY, [one("Старый 1"), one("Старый 2")])
    replace_offers(conn, 1, DAY, [one("Новый")])
    assert [o["name"] for o in list_offers(conn, 1, DAY)] == ["Новый"]


def test_get_offer_finds_deleted_offer(conn: sqlite3.Connection) -> None:
    replace_offers(conn, 1, DAY, [one("Старый")])
    old_id = list_offers(conn, 1, DAY)[0]["id"]
    replace_offers(conn, 1, DAY, [one("Новый")])
    found = get_offer(conn, old_id)
    assert found is not None
    assert found["name"] == "Старый"


def test_cancel_offers_marks_deleted_instead_of_delete(conn: sqlite3.Connection) -> None:
    replace_offers(conn, 1, DAY, [one("А"), one("Б")])
    cancel_offers(conn, 1, DAY)
    assert list_offers(conn, 1, DAY) == []
    rows = conn.execute("SELECT deleted_at FROM meal_offer").fetchall()
    assert len(rows) == 2
    assert all(r["deleted_at"] is not None for r in rows)


def test_cancel_offers_does_not_touch_other_day(conn: sqlite3.Connection) -> None:
    replace_offers(conn, 1, DAY, [one("А")])
    replace_offers(conn, 1, "2026-11-08", [one("Б")])
    cancel_offers(conn, 1, DAY)
    assert [o["name"] for o in list_offers(conn, 1, "2026-11-08")] == ["Б"]
