"""Шаг П16д: конструктор форм в пульте — web/form_edit.py (forms_list, apply_form).

Числа выдуманные."""

import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from ai_coach.store.forms import add_form, archive_form, get_form
from ai_coach.web.errors import MarkError

DAY = date(2026, 12, 5)
NOW = datetime(2026, 12, 5, 9, 30, 15)
NUMBER = {"type": "number", "label": "Температура", "unit": "°C", "min": 34, "max": 43}
SCALE = {"type": "scale", "label": "Энергия", "low": "плохо", "high": "хорошо"}
YESNO = {"type": "yesno", "label": "Был кашель"}
CHOICE = {"type": "choice", "label": "Стул", "options": ["норма", "жидкий", "твёрдый"]}
MULTI = {"type": "multi", "label": "Симптомы", "options": ["кашель", "насморк"]}
INNER_WORDS = re.compile(r"\bf\d|label|\blow\b|\bhigh\b|options|key|получено")


def create(conn: sqlite3.Connection, now: datetime = NOW, **extra: Any) -> dict[str, Any]:
    from ai_coach.web.form_edit import apply_form

    payload = {"action": "create", "title": "Утро", "fields": [NUMBER, SCALE]} | extra
    return apply_form(conn, payload, now)


def archive(conn: sqlite3.Connection, name: Any) -> dict[str, Any]:
    from ai_coach.web.form_edit import apply_form

    return apply_form(conn, {"action": "archive", "name": name}, NOW)


def forms_of(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    from ai_coach.web.form_edit import forms_list

    return forms_list(conn, DAY, NOW)["forms"]


def table(conn: sqlite3.Connection) -> list[tuple[Any, ...]]:
    return [tuple(row) for row in conn.execute("SELECT * FROM forms ORDER BY name")]


def put(
    conn: sqlite3.Connection, name: str, title: str, created: str = "2026-12-01 08:00:00"
) -> None:
    add_form(
        conn,
        {
            "name": name,
            "title": title,
            "fields_json": [YESNO | {"key": "f1"}],
            "created_at": created,
        },
    )


def refusal(conn: sqlite3.Connection, **extra: Any) -> str:
    before = table(conn)
    with pytest.raises(MarkError) as caught:
        create(conn, **extra)
    assert table(conn) == before
    return str(caught.value)


# create: успех


def test_create_answers_name_my1(conn: sqlite3.Connection) -> None:
    assert create(conn) == {"name": "my1"}


def test_create_stores_title_and_created_at(conn: sqlite3.Connection) -> None:
    create(conn, title="  Утро ")
    row = get_form(conn, "my1")
    assert row is not None
    assert (row["title"], row["created_at"], row["archived_at"]) == (
        "Утро",
        "2026-12-05 09:30:15",
        None,
    )


def test_create_gives_keys_f1_to_fn_in_order(conn: sqlite3.Connection) -> None:
    create(conn, fields=[NUMBER, SCALE, YESNO, CHOICE])
    row = get_form(conn, "my1")
    assert row is not None
    assert [field["key"] for field in json.loads(row["fields_json"])] == ["f1", "f2", "f3", "f4"]


def test_create_keeps_field_properties(conn: sqlite3.Connection) -> None:
    create(conn, fields=[NUMBER, SCALE, MULTI])
    row = get_form(conn, "my1")
    assert row is not None
    assert json.loads(row["fields_json"]) == [
        NUMBER | {"key": "f1"},
        SCALE | {"key": "f2"},
        MULTI | {"key": "f3"},
    ]


def test_create_accepts_number_without_bounds_and_unit(conn: sqlite3.Connection) -> None:
    create(conn, fields=[{"type": "number", "label": "Пульс"}])
    assert len(forms_of(conn)) == 1


def test_create_accepts_eight_fields(conn: sqlite3.Connection) -> None:
    create(conn, fields=[YESNO] * 8)
    assert len(forms_of(conn)[0]["fields"]) == 8


def test_create_accepts_required_false(conn: sqlite3.Connection) -> None:
    create(conn, fields=[YESNO | {"required": False}])
    assert forms_of(conn)[0]["fields"][0]["required"] is False


def test_create_accepts_limit_lengths(conn: sqlite3.Connection) -> None:
    field = SCALE | {"label": "я" * 40, "low": "н" * 24, "high": "в" * 24}
    create(conn, title="т" * 24, fields=[field])
    assert len(forms_of(conn)) == 1


# create: имена my<N>


def test_second_create_gets_my2(conn: sqlite3.Connection) -> None:
    create(conn)
    assert create(conn, title="Другая") == {"name": "my2"}


def test_name_skips_archived_form(conn: sqlite3.Connection) -> None:
    create(conn)
    archive(conn, "my1")
    assert create(conn, title="Другая") == {"name": "my2"}


def test_name_takes_smallest_free_number(conn: sqlite3.Connection) -> None:
    put(conn, "my1", "Первая")
    put(conn, "my3", "Третья")
    assert create(conn) == {"name": "my2"}


def test_name_ignores_forms_with_other_names(conn: sqlite3.Connection) -> None:
    put(conn, "temp", "Температура")
    assert create(conn) == {"name": "my1"}


# create: отказы (критерий 4)

FIELD_REFUSALS = [
    ("unknown type", [YESNO, {"type": "date", "label": "Дата"}]),
    ("empty label", [YESNO, YESNO | {"label": ""}]),
    ("blank label", [YESNO, YESNO | {"label": "   "}]),
    ("long label", [YESNO, YESNO | {"label": "я" * 41}]),
    ("scale without poles", [YESNO, {"type": "scale", "label": "Энергия"}]),
    ("scale with one pole", [YESNO, {"type": "scale", "label": "Энергия", "low": "плохо"}]),
    ("long pole", [YESNO, SCALE | {"high": "в" * 25}]),
    ("choice one option", [YESNO, CHOICE | {"options": ["норма"]}]),
    ("choice seven options", [YESNO, CHOICE | {"options": [str(n) for n in range(7)]}]),
    ("choice repeated options", [YESNO, CHOICE | {"options": ["норма", "норма"]}]),
    ("choice without options", [YESNO, {"type": "choice", "label": "Стул"}]),
    ("long option", [YESNO, CHOICE | {"options": ["норма", "н" * 25]}]),
    ("multi nine options", [YESNO, MULTI | {"options": [str(n) for n in range(9)]}]),
    ("multi one option", [YESNO, MULTI | {"options": ["кашель"]}]),
    ("min above max", [YESNO, NUMBER | {"min": 50, "max": 40}]),
    ("long unit", [YESNO, NUMBER | {"unit": "миллиметров"}]),
    ("unit on yesno", [YESNO, YESNO | {"unit": "кг"}]),
    ("options on number", [YESNO, NUMBER | {"options": ["а", "б"]}]),
    ("pole on number", [YESNO, NUMBER | {"low": "мало"}]),
    ("pole on yesno", [YESNO, YESNO | {"high": "да"}]),
    ("key in field", [YESNO, YESNO | {"key": "f2"}]),
    ("ready scale key in field", [YESNO, YESNO | {"key": "score"}]),
    ("required not bool", [YESNO, YESNO | {"required": "yes"}]),
    ("field not object", [YESNO, "поле"]),
]


@pytest.mark.parametrize(
    "fields", [pair[1] for pair in FIELD_REFUSALS], ids=[p[0] for p in FIELD_REFUSALS]
)
def test_create_field_refusal_names_field_number_without_inner_words(
    conn: sqlite3.Connection, fields: list[Any]
) -> None:
    text = refusal(conn, fields=fields)
    assert "Поле 2" in text
    assert not INNER_WORDS.search(text)


def test_create_refusal_numbers_fields_from_one(conn: sqlite3.Connection) -> None:
    assert "Поле 1" in refusal(conn, fields=[YESNO | {"label": ""}, YESNO])


def test_create_refusal_names_the_third_field(conn: sqlite3.Connection) -> None:
    assert "Поле 3" in refusal(conn, fields=[YESNO, YESNO, YESNO | {"label": ""}])


@pytest.mark.parametrize(
    "extra",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "т" * 25},
        {"title": None},
        {"title": 5},
        {"fields": []},
        {"fields": [YESNO] * 9},
        {"fields": None},
        {"fields": "поле"},
    ],
)
def test_create_form_refusal_has_no_inner_words(
    conn: sqlite3.Connection, extra: dict[str, Any]
) -> None:
    text = refusal(conn, **extra)
    assert text
    assert not INNER_WORDS.search(text)


def test_create_without_title_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.form_edit import apply_form

    with pytest.raises(MarkError):
        apply_form(conn, {"action": "create", "fields": [YESNO]}, NOW)
    assert table(conn) == []


def test_create_without_fields_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.form_edit import apply_form

    with pytest.raises(MarkError):
        apply_form(conn, {"action": "create", "title": "Форма"}, NOW)
    assert table(conn) == []


def test_create_title_refusal_does_not_name_a_field(conn: sqlite3.Connection) -> None:
    assert "Поле" not in refusal(conn, title="")


def test_create_with_taken_title_says_so_and_stores_nothing(conn: sqlite3.Connection) -> None:
    create(conn)
    assert refusal(conn) == "Форма с таким названием уже есть"


def test_create_with_taken_title_compares_trimmed(conn: sqlite3.Connection) -> None:
    create(conn)
    assert refusal(conn, title="  Утро  ") == "Форма с таким названием уже есть"


def test_create_with_title_of_archived_form_is_stored(conn: sqlite3.Connection) -> None:
    create(conn)
    archive(conn, "my1")
    assert create(conn) == {"name": "my2"}


def test_create_refusal_after_some_forms_leaves_table_as_is(conn: sqlite3.Connection) -> None:
    create(conn)
    assert refusal(conn, title="Другая", fields=[])


# archive


def test_archive_answers_name_and_removes_from_list(conn: sqlite3.Connection) -> None:
    create(conn)
    assert archive(conn, "my1") == {"archived": "my1"}
    assert forms_of(conn) == []


def test_archive_sets_archived_at_to_now(conn: sqlite3.Connection) -> None:
    create(conn)
    archive(conn, "my1")
    row = get_form(conn, "my1")
    assert row is not None
    assert row["archived_at"] == "2026-12-05 09:30:15"


def test_archive_leaves_other_forms_active(conn: sqlite3.Connection) -> None:
    create(conn)
    create(conn, title="Другая")
    archive(conn, "my1")
    assert [form["name"] for form in forms_of(conn)] == ["my2"]


def test_archive_works_on_coach_form_too(conn: sqlite3.Connection) -> None:
    put(conn, "temp", "Температура")
    assert archive(conn, "temp") == {"archived": "temp"}


@pytest.mark.parametrize("name", ["nope", "", None, 5])
def test_archive_unknown_form_is_refused(conn: sqlite3.Connection, name: Any) -> None:
    create(conn)
    before = table(conn)
    with pytest.raises(MarkError, match="Такой активной формы нет"):
        archive(conn, name)
    assert table(conn) == before


def test_archive_already_archived_is_refused_and_keeps_stamp(conn: sqlite3.Connection) -> None:
    from ai_coach.web.form_edit import apply_form

    create(conn)
    archive_form(conn, "my1", "2026-12-02 07:00:00")
    with pytest.raises(MarkError, match="Такой активной формы нет"):
        apply_form(conn, {"action": "archive", "name": "my1"}, NOW)
    row = get_form(conn, "my1")
    assert row is not None
    assert row["archived_at"] == "2026-12-02 07:00:00"


def test_archive_without_name_is_refused(conn: sqlite3.Connection) -> None:
    from ai_coach.web.form_edit import apply_form

    with pytest.raises(MarkError):
        apply_form(conn, {"action": "archive"}, NOW)


# action


@pytest.mark.parametrize("payload", [{"action": "rename", "name": "my1"}, {"action": 5}, {}])
def test_unknown_action_is_refused_with_list(
    conn: sqlite3.Connection, payload: dict[str, Any]
) -> None:
    from ai_coach.web.form_edit import apply_form

    before = table(conn)
    with pytest.raises(MarkError) as caught:
        apply_form(conn, payload, NOW)
    assert "create" in str(caught.value) and "archive" in str(caught.value)
    assert table(conn) == before


# forms_list


def test_forms_list_without_forms_is_empty(conn: sqlite3.Connection) -> None:
    from ai_coach.web.form_edit import forms_list

    assert forms_list(conn, DAY, NOW) == {"forms": []}


def test_forms_list_item_has_name_title_fields_created_at(conn: sqlite3.Connection) -> None:
    create(conn)
    assert forms_of(conn) == [
        {
            "name": "my1",
            "title": "Утро",
            "fields": [NUMBER | {"key": "f1"}, SCALE | {"key": "f2"}],
            "created_at": "2026-12-05 09:30:15",
        }
    ]


def test_forms_list_fields_are_objects_not_json_text(conn: sqlite3.Connection) -> None:
    create(conn)
    assert isinstance(forms_of(conn)[0]["fields"], list)


def test_forms_list_is_in_creation_order(conn: sqlite3.Connection) -> None:
    create(conn, now=NOW + timedelta(hours=1), title="Поздняя")
    create(conn, now=NOW, title="Ранняя")
    assert [form["title"] for form in forms_of(conn)] == ["Ранняя", "Поздняя"]


def test_forms_list_skips_archived(conn: sqlite3.Connection) -> None:
    create(conn)
    create(conn, title="Другая")
    archive(conn, "my1")
    assert [form["name"] for form in forms_of(conn)] == ["my2"]


def test_forms_list_includes_coach_form(conn: sqlite3.Connection) -> None:
    put(conn, "temp", "Температура")
    assert [form["name"] for form in forms_of(conn)] == ["temp"]


# после мутантов: пределы, смысл текстов, время без долей секунды

SENTENCE = r"^Поле 2: [а-яё0-9 ,:—-]+[.]$"
MICRO = datetime(2026, 12, 5, 9, 30, 15, 123456)


def test_create_accepts_choice_with_six_and_multi_with_eight_options(
    conn: sqlite3.Connection,
) -> None:
    choice = CHOICE | {"options": [str(n) for n in range(6)]}
    multi = MULTI | {"options": [str(n) for n in range(8)]}
    assert create(conn, fields=[choice, multi]) == {"name": "my1"}


def test_create_accepts_multi_with_seven_options(conn: sqlite3.Connection) -> None:
    multi = MULTI | {"options": [str(n) for n in range(7)]}
    assert create(conn, fields=[multi]) == {"name": "my1"}


def test_create_accepts_equal_bounds(conn: sqlite3.Connection) -> None:
    assert create(conn, fields=[NUMBER | {"min": 40, "max": 40}]) == {"name": "my1"}


@pytest.mark.parametrize("bound", ["5", True, [1]])
def test_create_refuses_non_number_bound_as_field_problem(
    conn: sqlite3.Connection, bound: Any
) -> None:
    text = refusal(conn, fields=[YESNO, NUMBER | {"min": bound}])
    assert re.match(SENTENCE, text)
    assert "границ" in text


def test_create_refuses_min_above_max_in_words(conn: sqlite3.Connection) -> None:
    text = refusal(conn, fields=[YESNO, NUMBER | {"min": 50, "max": 40}])
    assert re.match(SENTENCE, text)
    assert "нижняя граница больше верхней" in text


def test_create_refuses_repeated_options_in_words(conn: sqlite3.Connection) -> None:
    text = refusal(conn, fields=[YESNO, CHOICE | {"options": ["а", "а"]}])
    assert re.match(SENTENCE, text)
    assert "повторя" in text


@pytest.mark.parametrize(
    ("field", "word"),
    [
        (YESNO | {"key": "f2"}, "ключ"),
        ({"type": "date", "label": "Дата"}, "тип"),
        (YESNO | {"required": "yes"}, "обязательность"),
        ("поле", "нужно поле"),
    ],
)
def test_create_refusal_says_what_is_wrong_in_words(
    conn: sqlite3.Connection, field: Any, word: str
) -> None:
    text = refusal(conn, fields=[YESNO, field])
    assert re.match(SENTENCE, text)
    assert word in text


def test_create_refusal_for_extra_properties_names_them_with_comma(
    conn: sqlite3.Connection,
) -> None:
    text = refusal(conn, fields=[YESNO, YESNO | {"unit": "кг", "min": 1}])
    assert re.match(SENTENCE, text)
    assert "граница, единица" in text


@pytest.mark.parametrize("bound", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("side", ["min", "max"])
def test_create_refuses_non_finite_bound_in_words(
    conn: sqlite3.Connection, side: str, bound: float
) -> None:
    text = refusal(conn, fields=[YESNO, NUMBER | {side: bound}])
    assert re.match(SENTENCE, text)
    assert "границы — числа" in text


@pytest.mark.parametrize("other", ["утро", "УТРО", " Утро\t"])
def test_create_with_title_differing_by_case_or_spaces_is_taken(
    conn: sqlite3.Connection, other: str
) -> None:
    create(conn)
    assert refusal(conn, title=other) == "Форма с таким названием уже есть"


def test_create_with_title_differing_by_inner_spaces_is_taken(conn: sqlite3.Connection) -> None:
    create(conn, title="Сон утро")
    assert refusal(conn, title="Сон  утро") == "Форма с таким названием уже есть"


def test_create_refusal_names_bound_once_for_scale_with_min_and_max(
    conn: sqlite3.Connection,
) -> None:
    text = refusal(conn, fields=[YESNO, SCALE | {"min": 1, "max": 5}])
    assert text.count("граница") == 1


def test_create_refusal_names_pole_once_for_number_with_low_and_high(
    conn: sqlite3.Connection,
) -> None:
    text = refusal(conn, fields=[YESNO, NUMBER | {"low": "а", "high": "б"}])
    assert text.count("полюс") == 1


def test_create_refusal_for_unknown_property_says_property(conn: sqlite3.Connection) -> None:
    text = refusal(conn, fields=[YESNO, YESNO | {"color": "red"}])
    assert re.match(SENTENCE, text)
    assert "свойство" in text


def test_create_accepts_huge_int_bound(conn: sqlite3.Connection) -> None:
    field = {"type": "number", "label": "Пульс", "min": 10**400}
    assert create(conn, fields=[field]) == {"name": "my1"}


@pytest.mark.parametrize("title", ["вечер", "Самочувствие", " ФОКУС ", "напоминание", "who-5"])
def test_create_with_title_of_ready_survey_is_taken(conn: sqlite3.Connection, title: str) -> None:
    assert refusal(conn, title=title) == "Форма с таким названием уже есть"


def test_create_busy_database_says_so_and_stores_nothing(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai_coach.web import form_edit

    def busy(*_: Any) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(form_edit, "begin_write", busy)
    assert refusal(conn) == "База занята, попробуй ещё раз через минуту."


def test_create_accepts_title_with_spaces_that_is_24_after_trim(
    conn: sqlite3.Connection,
) -> None:
    assert create(conn, title="  " + "т" * 24) == {"name": "my1"}
    assert forms_of(conn)[0]["title"] == "т" * 24


def test_name_skips_archived_gap_and_takes_next(conn: sqlite3.Connection) -> None:
    put(conn, "my1", "Первая")
    put(conn, "my2", "Вторая")
    put(conn, "my3", "Третья")
    archive(conn, "my2")
    assert create(conn) == {"name": "my4"}


def test_name_ignores_foreign_name_with_my_prefix(conn: sqlite3.Connection) -> None:
    put(conn, "myform", "Своя")
    assert create(conn) == {"name": "my1"}


def test_create_refusal_for_title_names_the_limit(conn: sqlite3.Connection) -> None:
    text = refusal(conn, title="")
    assert "Название" in text
    assert "24" in text


def test_create_refusal_for_field_count_names_the_limit(conn: sqlite3.Connection) -> None:
    text = refusal(conn, fields=[])
    assert "полей" in text
    assert "8" in text


def test_create_hides_inner_text_when_common_check_refuses(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ai_coach.agenda.draft import AgendaError
    from ai_coach.web import form_edit

    def refuse(*_: Any) -> None:
        raise AgendaError("f1: label — внутренний текст")

    monkeypatch.setattr(form_edit, "new_form", refuse)
    assert refusal(conn) == "Форма не принята."


def test_apply_form_unknown_action_lists_actions_with_comma(conn: sqlite3.Connection) -> None:
    from ai_coach.web.form_edit import apply_form

    with pytest.raises(MarkError, match="create, archive"):
        apply_form(conn, {"action": "rename"}, NOW)


def test_archive_stamp_has_no_fraction_of_second(conn: sqlite3.Connection) -> None:
    from ai_coach.web.form_edit import apply_form

    create(conn)
    apply_form(conn, {"action": "archive", "name": "my1"}, MICRO)
    row = get_form(conn, "my1")
    assert row is not None
    assert row["archived_at"] == "2026-12-05 09:30:15"


def test_create_created_at_has_no_fraction_of_second(conn: sqlite3.Connection) -> None:
    create(conn, now=MICRO)
    assert forms_of(conn)[0]["created_at"] == "2026-12-05 09:30:15"
