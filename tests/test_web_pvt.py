"""Шаг П21б: тест реакции в пульте без экрана — pvt_view и save_pvt (числа выдуманные)."""

import json
import re
import sqlite3
from datetime import datetime
from typing import Any

import pytest

from ai_coach import pvt
from ai_coach.store.journal import add_pvt, list_pvt
from ai_coach.web.errors import MarkError
from ai_coach.web.pvt import MAX_TRIALS, save_pvt

D = "2026-11-08"
NOW = datetime.fromisoformat(f"{D}T12:00:00")
TRIALS: list[int | None] = [250, None, 310, 400, 10000]  # числа выдуманные


def body(**fields: Any) -> dict[str, Any]:
    return {"trials": TRIALS, "device": "phone"} | fields


def rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return list_pvt(conn, "2000-01-01", "2100-01-01")


def seed(conn: sqlite3.Connection, day: str = D) -> None:
    summary = pvt.summarize([250, 300])
    add_pvt(
        conn,
        {
            "date": day,
            "started_at": f"{day} 08:00:00",
            "duration_s": pvt.DURATION_S,
            **summary,
            "rts": json.dumps([250, 300]),
        },
    )


# --- pvt_view ---


def test_view_has_settings_from_constants(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import pvt_view

    view = pvt_view(conn, NOW.date(), NOW)
    assert (
        view["duration_s"],
        view["isi_min_ms"],
        view["isi_max_ms"],
        view["false_start_ms"],
        view["lapse_ms"],
        view["no_response_ms"],
    ) == (
        pvt.DURATION_S,
        pvt.ISI_MIN_MS,
        pvt.ISI_MAX_MS,
        pvt.FALSE_START_MS,
        pvt.LAPSE_MS,
        pvt.NO_RESPONSE_MS,
    )


def test_view_has_feedback_ms_from_constant(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import pvt_view

    assert pvt_view(conn, NOW.date(), NOW)["feedback_ms"] == round(pvt.FEEDBACK_S * 1000)


def test_view_has_max_trials_of_post(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import MAX_TRIALS, pvt_view

    assert pvt_view(conn, NOW.date(), NOW)["max_trials"] == MAX_TRIALS


def test_view_shows_tests_of_the_day(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import pvt_view

    seed(conn)
    assert len(pvt_view(conn, NOW.date(), NOW)["tests"]) == 1


def test_view_has_no_tests_of_other_day(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import pvt_view

    seed(conn, "2026-11-07")
    assert pvt_view(conn, NOW.date(), NOW)["tests"] == []


# --- save_pvt ---


def test_save_writes_row_with_summary_and_device(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import save_pvt

    save_pvt(conn, body(), NOW)
    [row] = rows(conn)
    expected = pvt.summarize(TRIALS)
    assert {k: row[k] for k in expected} == expected
    assert (row["device"], row["duration_s"]) == ("phone", pvt.DURATION_S)


def test_save_writes_trials_as_json_in_rts(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import save_pvt

    save_pvt(conn, body(), NOW)
    assert json.loads(rows(conn)[0]["rts"]) == TRIALS


def test_save_browser_device(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import save_pvt

    save_pvt(conn, body(device="browser"), NOW)
    assert rows(conn)[0]["device"] == "browser"


def test_save_date_is_today_after_cutoff(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import save_pvt

    save_pvt(conn, body(), datetime.fromisoformat(f"{D}T04:03:00"))  # начало 04:00
    assert rows(conn)[0]["date"] == D


def test_save_date_is_yesterday_before_cutoff(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import save_pvt

    save_pvt(conn, body(), datetime.fromisoformat(f"{D}T04:02:59"))  # начало 03:59:59
    assert rows(conn)[0]["date"] == "2026-11-07"


def test_save_accepts_bounds_of_rt(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import save_pvt

    trials = [pvt.FALSE_START_MS, pvt.NO_RESPONSE_MS]
    save_pvt(conn, body(trials=trials), NOW)
    assert json.loads(rows(conn)[0]["rts"]) == trials


@pytest.mark.parametrize(
    "bad",
    [
        {"trials": []},
        {"trials": "250"},
        {"trials": {"0": 250}},
        {"trials": None},
        {"trials": [250, "300"]},
        {"trials": [250, 300.5]},
        {"trials": [250, True]},
        {"trials": [False, 250]},
        {"trials": [250, [300]]},
        {"trials": [250, pvt.NO_RESPONSE_MS + 1]},
        {"trials": [250] * (MAX_TRIALS + 1)},
        {"started_at": "вчера"},
        {"started_at": 1},
        {"started_at": f"{D}T12:00:01"},  # позже now
        {"started_at": f"{D}T11:46:59"},  # раньше now - 3 мин - 10 мин
        {"started_at": f"{D}T11:57:00+05:00"},
        {"trials": [-5]},
        {"device": "terminal"},
        {"device": "tablet"},
        {"device": None},
        {"device": 1},
    ],
)
def test_save_bad_body_is_refused_and_writes_nothing(
    conn: sqlite3.Connection, bad: dict[str, Any]
) -> None:
    from ai_coach.web.pvt import save_pvt

    with pytest.raises(MarkError):
        save_pvt(conn, body(**bad), NOW)
    assert rows(conn) == []


@pytest.mark.parametrize("missing", ["trials", "device"])
def test_save_missing_field_is_refused_and_writes_nothing(
    conn: sqlite3.Connection, missing: str
) -> None:
    from ai_coach.web.pvt import save_pvt

    payload = body()
    del payload[missing]
    with pytest.raises(MarkError):
        save_pvt(conn, payload, NOW)
    assert rows(conn) == []


# --- правки по ревью П21б (числа выдуманные) ---


def test_save_faster_than_false_start_is_false_start(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(trials=[pvt.FALSE_START_MS - 1, 250]), NOW)
    (row,) = rows(conn)
    assert (row["false_starts"], json.loads(row["rts"])) == (1, [None, 250])


def test_save_max_trials_is_accepted(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(trials=[250] * MAX_TRIALS), NOW)
    assert rows(conn)[0]["trials"] == MAX_TRIALS


def test_save_started_at_from_screen(conn: sqlite3.Connection) -> None:
    reply = save_pvt(conn, body(started_at=f"{D}T11:50:00"), NOW)
    assert rows(conn)[0]["started_at"] == f"{D} 11:50:00"
    assert reply["date"] == D


def test_save_started_at_earliest_bound_is_accepted(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(started_at=f"{D}T11:47:00"), NOW)
    assert rows(conn)[0]["started_at"] == f"{D} 11:47:00"


def test_save_without_started_at_is_now_minus_duration(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(), NOW)
    assert rows(conn)[0]["started_at"] == f"{D} 11:57:00"


def test_save_day_follows_start_not_end(conn: sqlite3.Connection) -> None:
    end = datetime.fromisoformat(f"{D}T04:01:00")
    reply = save_pvt(conn, body(started_at=f"{D}T03:58:00"), end)
    assert (rows(conn)[0]["date"], reply["date"]) == ("2026-11-07", "2026-11-07")


def test_save_repeat_of_same_test_writes_one_row(conn: sqlite3.Connection) -> None:
    first = save_pvt(conn, body(started_at=f"{D}T11:55:00"), NOW)
    again = save_pvt(conn, body(started_at=f"{D}T11:55:00"), NOW)
    assert len(rows(conn)) == 1
    assert again == first


def marked_intake(conn: sqlite3.Connection, taken_at: str, name: str = "магний") -> int:
    from ai_coach.store.intake import log_intake
    from ai_coach.store.meds import add_med

    course = add_med(
        conn,
        {
            "name": name,
            "kind": "vitamin",
            "dose": 25,
            "unit": "mcg",
            "schedule": "daily",
            "start_date": "2026-10-01",
            "created_at": "2026-10-01 08:00:00",
            "pvt_after_min": 30,
        },
    )
    values = {"item_id": course, "date": taken_at[:10], "taken_at": taken_at}
    return log_intake(conn, values, kind="med")


def test_save_writes_intake_id_of_marked_intake(conn: sqlite3.Connection) -> None:
    intake = marked_intake(conn, f"{D} 10:30:00")  # due 11:00, тест начался в 11:57
    save_pvt(conn, body(), NOW)
    assert rows(conn)[0]["intake_id"] == intake


def test_save_without_intake_writes_no_link(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(), NOW)
    assert rows(conn)[0]["intake_id"] is None


def test_save_repeat_keeps_first_link(conn: sqlite3.Connection) -> None:
    first = marked_intake(conn, f"{D} 10:30:00")
    save_pvt(conn, body(started_at=f"{D}T11:55:00"), NOW)
    marked_intake(conn, f"{D} 10:40:00", "цинк")
    save_pvt(conn, body(started_at=f"{D}T11:55:00"), NOW)
    (row,) = rows(conn)
    assert row["intake_id"] == first


def test_save_same_start_other_device_is_new_row(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(started_at=f"{D}T11:55:00"), NOW)
    save_pvt(conn, body(started_at=f"{D}T11:55:00", device="browser"), NOW)
    assert len(rows(conn)) == 2


# --- круг по мутантам П21б (числа выдуманные) ---


def test_view_tests_have_no_rts_but_keep_other_keys(conn: sqlite3.Connection) -> None:
    from ai_coach.web.pvt import pvt_view

    seed(conn)
    (test,) = pvt_view(conn, NOW.date(), NOW)["tests"]
    assert "rts" not in test
    assert {"device", "started_at", "date"} <= set(test)


def test_save_zero_trial_is_false_start(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(trials=[0, 250]), NOW)
    (row,) = rows(conn)
    assert (row["false_starts"], json.loads(row["rts"])) == (1, [None, 250])


def test_save_single_trial_is_accepted(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(trials=[250]), NOW)
    assert rows(conn)[0]["trials"] == 1


def test_save_started_at_equal_now_is_accepted(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(started_at=f"{D}T12:00:00"), NOW)
    assert rows(conn)[0]["started_at"] == f"{D} 12:00:00"


def test_save_started_at_has_no_fraction_of_second(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(), NOW.replace(microsecond=123456))
    assert rows(conn)[0]["started_at"] == f"{D} 11:57:00"


@pytest.mark.parametrize(
    ("bad", "text"),
    [
        ({"trials": [250, "300"]}, "Негодная проба теста реакции."),
        ({"started_at": "вчера"}, "Негодное время начала теста."),
        ({"device": "tablet"}, "Нужно устройство: phone или browser."),
        ({"trials": []}, f"Нужен список проб, от 1 до {MAX_TRIALS}."),
    ],
)
def test_save_refusal_text(conn: sqlite3.Connection, bad: dict[str, Any], text: str) -> None:
    with pytest.raises(MarkError, match=f"^{re.escape(text)}$"):
        save_pvt(conn, body(**bad), NOW)


# --- правки по аудиту П21б (числа выдуманные) ---


def test_save_repeat_without_started_at_writes_one_row(conn: sqlite3.Connection) -> None:
    first = save_pvt(conn, body(), NOW)
    again = save_pvt(conn, body(), datetime.fromisoformat(f"{D}T12:00:40"))
    assert (len(rows(conn)), again) == (1, first)


def test_save_late_repeat_answers_first_row(conn: sqlite3.Connection) -> None:
    first = save_pvt(conn, body(started_at=f"{D}T11:55:00"), NOW)
    again = save_pvt(
        conn, body(started_at=f"{D}T11:55:00"), datetime.fromisoformat(f"{D}T12:30:00")
    )
    assert (len(rows(conn)), again) == (1, first)


def test_save_other_trials_same_device_is_new_row(conn: sqlite3.Connection) -> None:
    save_pvt(conn, body(), NOW)
    save_pvt(conn, body(trials=[260, 270]), NOW)
    assert len(rows(conn)) == 2


@pytest.mark.parametrize(
    "started",
    [
        f"{D}T11:55",
        f"{D}T11:55:00.500",
        f"{D}T1155",
        "20261108T115500",
        D,
        f"{D} 11:55:00",
        f"{D}T25:00:00",
    ],
)
def test_save_started_at_strict_format(conn: sqlite3.Connection, started: str) -> None:
    with pytest.raises(MarkError, match="^Негодное время начала теста.$"):
        save_pvt(conn, body(started_at=started), NOW)
    assert rows(conn) == []


def test_pult_test_twice_in_base_is_refused(conn: sqlite3.Connection) -> None:
    """Гонка двух POST: второй add_pvt того же теста упирается в уникальный индекс 0050."""
    values = {
        "date": D,
        "started_at": f"{D} 11:57:00",
        "duration_s": pvt.DURATION_S,
        **pvt.summarize([250]),
        "rts": "[250]",
        "device": "phone",
    }
    add_pvt(conn, values)
    with pytest.raises(sqlite3.IntegrityError):
        add_pvt(conn, values)


def test_terminal_same_trials_twice_is_allowed(conn: sqlite3.Connection) -> None:
    values = {
        "date": D,
        "started_at": f"{D} 11:57:00",
        "duration_s": pvt.DURATION_S,
        **pvt.summarize([250]),
        "rts": "[250]",
    }
    add_pvt(conn, values)
    add_pvt(conn, values)
    assert len(rows(conn)) == 2


def test_save_race_lost_answers_winner_row(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Параллельный запрос записал тест между поиском и вставкой: ответ - его строка."""
    from ai_coach.store.journal import find_pvt
    from ai_coach.web import pvt as web_pvt

    winner = save_pvt(conn, body(), NOW)
    seen: list[str] = []

    def late_find(c: sqlite3.Connection, device: str, rts: str) -> dict[str, Any] | None:
        seen.append(rts)
        return None if len(seen) == 1 else find_pvt(c, device, rts)  # первый поиск опоздал

    monkeypatch.setattr(web_pvt, "find_pvt", late_find)
    assert save_pvt(conn, body(), NOW) == winner
    assert len(rows(conn)) == 1
