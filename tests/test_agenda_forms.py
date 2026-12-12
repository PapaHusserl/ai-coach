"""Шаг П12, партия 2: agenda/forms.py — check_form (определение формы) и check_answers (ответы).
Шаг П16д: new_form — общая функция заведения формы (тренер и пульт)."""

import json
import sqlite3
from datetime import datetime
from typing import Any

import pytest

from ai_coach.agenda.draft import AgendaError
from ai_coach.agenda.forms import check_answers, check_form
from ai_coach.store.forms import add_form, archive_form, get_form, list_forms

SCORE = {"key": "score", "type": "scale", "label": "Самочувствие"}
TEMPERATURE = {
    "key": "temperature",
    "type": "number",
    "label": "Температура",
    "unit": "°C",
    "min": 34,
    "max": 43,
}
STOOL = {
    "key": "stool",
    "type": "choice",
    "label": "Стул",
    "options": ["норма", "жидкий", "твёрдый"],
}


def form(**extra: Any) -> dict[str, Any]:
    base = {"name": "temp", "title": "Температура", "fields": [SCORE, TEMPERATURE]}
    return base | extra


def with_field(**extra: Any) -> dict[str, Any]:
    """Форма с одним полем «Стул» (выбор), у которого правятся значения."""
    return form(fields=[STOOL | extra])


# check_form


def test_form_with_scale_and_number_is_accepted() -> None:
    check_form(form())


@pytest.mark.parametrize("name", ["my temp", "темп", "feel", "1temp", "a" * 25, ""])
def test_bad_form_name_is_refused(name: str) -> None:
    with pytest.raises(AgendaError):
        check_form(form(name=name))


def test_empty_title_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(title=" "))


def test_two_fields_with_one_key_are_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[TEMPERATURE, TEMPERATURE]))


def test_unknown_field_type_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[SCORE | {"type": "text"}]))


def test_form_without_fields_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[]))


def test_form_with_too_many_fields_is_refused() -> None:
    fields = [{"key": f"n{i}", "type": "yesno", "label": f"Вопрос {i}"} for i in range(9)]
    with pytest.raises(AgendaError):
        check_form(form(fields=fields))


def test_form_with_eight_fields_is_accepted() -> None:
    fields = [{"key": f"n{i}", "type": "yesno", "label": f"Вопрос {i}"} for i in range(8)]
    check_form(form(fields=fields))


def test_number_with_min_above_max_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[TEMPERATURE | {"min": 43, "max": 34}]))


def test_choice_with_three_options_is_accepted() -> None:
    check_form(with_field())


def test_choice_with_two_and_six_options_is_accepted() -> None:
    check_form(with_field(options=["да", "нет"]))
    check_form(with_field(options=[f"вариант {i}" for i in range(6)]))


@pytest.mark.parametrize(
    "options",
    [
        ["один"],
        [f"вариант {i}" for i in range(7)],
        ["норма", "норма"],
        ["норма", ""],
        ["норма", "в" * 25],
        [],
    ],
)
def test_bad_choice_options_are_refused(options: list[str]) -> None:
    with pytest.raises(AgendaError):
        check_form(with_field(options=options))


def test_choice_without_options_key_is_refused() -> None:
    field = {"key": "stool", "type": "choice", "label": "Стул"}
    with pytest.raises(AgendaError):
        check_form(form(fields=[field]))


SYMPTOMS = {
    "key": "symptoms",
    "type": "multi",
    "label": "Симптомы",
    "options": ["кашель", "насморк", "боль в горле"],
}


def test_multi_with_three_options_is_accepted() -> None:
    check_form(form(fields=[SYMPTOMS]))


def test_multi_with_two_and_eight_options_is_accepted() -> None:
    check_form(form(fields=[SYMPTOMS | {"options": ["да", "нет"]}]))
    check_form(form(fields=[SYMPTOMS | {"options": [f"вариант {i}" for i in range(8)]}]))


@pytest.mark.parametrize(
    "options",
    [
        ["один"],
        [f"вариант {i}" for i in range(9)],
        ["кашель", "кашель"],
        ["кашель", ""],
        ["кашель", "в" * 25],
        [],
    ],
)
def test_bad_multi_options_are_refused(options: list[str]) -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[SYMPTOMS | {"options": options}]))


def test_multi_option_of_24_chars_is_accepted() -> None:
    check_form(form(fields=[SYMPTOMS | {"options": ["кашель", "в" * 24]}]))


@pytest.mark.parametrize("kind", ["choice", "multi"])
def test_options_equal_after_strip_are_refused(kind: str) -> None:
    field = SYMPTOMS | {"type": kind, "options": ["кашель", "кашель "]}
    with pytest.raises(AgendaError, match="не должны повторяться"):
        check_form(form(fields=[field]))


def test_multi_without_options_key_is_refused() -> None:
    field = {"key": "symptoms", "type": "multi", "label": "Симптомы"}
    with pytest.raises(AgendaError):
        check_form(form(fields=[field]))


def test_choice_with_seven_options_is_still_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(with_field(options=[f"вариант {i}" for i in range(7)]))


def test_options_on_number_field_are_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[TEMPERATURE | {"options": ["а", "б"]}]))


# полюса шкалы, unit, required

MOOD = {"key": "energy", "type": "scale", "label": "Энергия", "low": "плохо", "high": "хорошо"}


def test_scale_with_poles_is_accepted() -> None:
    check_form(form(fields=[MOOD]))


def test_score_scale_without_poles_is_accepted() -> None:
    check_form(form(fields=[SCORE]))


@pytest.mark.parametrize("missing", ["low", "high"])
def test_scale_without_a_pole_is_refused(missing: str) -> None:
    field = {k: v for k, v in MOOD.items() if k != missing}
    with pytest.raises(AgendaError):
        check_form(form(fields=[field]))


def test_scale_without_poles_is_refused() -> None:
    field = {"key": "energy", "type": "scale", "label": "Энергия"}
    with pytest.raises(AgendaError):
        check_form(form(fields=[field]))


@pytest.mark.parametrize("pole", [{"low": ""}, {"high": " "}])
def test_scale_with_empty_pole_is_refused(pole: dict[str, str]) -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[MOOD | pole]))


@pytest.mark.parametrize("pole", ["low", "high"])
def test_score_with_a_pole_is_refused(pole: str) -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[SCORE | {pole: "как-то"}]))


@pytest.mark.parametrize(
    "field",
    [
        TEMPERATURE | {"low": "холодно"},
        TEMPERATURE | {"high": "жарко"},
        STOOL | {"low": "а"},
        {"key": "cough", "type": "yesno", "label": "Кашель", "high": "сильный"},
    ],
)
def test_poles_on_other_types_are_refused(field: dict[str, Any]) -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[field]))


@pytest.mark.parametrize(
    "field",
    [
        MOOD | {"unit": "балл"},
        STOOL | {"unit": "шт"},
        {"key": "cough", "type": "yesno", "label": "Кашель", "unit": "раз"},
        SCORE | {"unit": "балл"},
    ],
)
def test_unit_outside_number_is_refused(field: dict[str, Any]) -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[field]))


@pytest.mark.parametrize("required", [True, False])
def test_required_boolean_is_accepted(required: bool) -> None:
    check_form(form(fields=[TEMPERATURE | {"required": required}]))


# пределы длины: название 24, подпись поля 40, полюс 24, единица 8


def test_title_of_24_chars_is_accepted() -> None:
    check_form(form(title="н" * 24))


def test_title_of_25_chars_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(title="н" * 25))


def test_label_of_40_chars_is_accepted() -> None:
    check_form(form(fields=[TEMPERATURE | {"label": "п" * 40}]))


def test_label_of_41_chars_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[TEMPERATURE | {"label": "п" * 41}]))


@pytest.mark.parametrize("pole", ["low", "high"])
def test_pole_of_24_chars_is_accepted(pole: str) -> None:
    check_form(form(fields=[MOOD | {pole: "п" * 24}]))


@pytest.mark.parametrize("pole", ["low", "high"])
def test_pole_of_25_chars_is_refused(pole: str) -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[MOOD | {pole: "п" * 25}]))


def test_unit_of_8_chars_is_accepted() -> None:
    check_form(form(fields=[TEMPERATURE | {"unit": "е" * 8}]))


def test_unit_of_9_chars_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[TEMPERATURE | {"unit": "е" * 9}]))


@pytest.mark.parametrize("required", ["да", 1, 0, None, "false"])
def test_required_not_boolean_is_refused(required: Any) -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[TEMPERATURE | {"required": required}]))


# тексты отказов: какое правило и в каком поле сработало (Н48, выжившие мутанты)

NO_TYPE = {"key": "mood", "type": "text", "label": "Настроение"}


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        (form(name="my temp"), "name формы: латиница"),
        (form(name="feel"), "готового опросника"),
        (form(title=" "), "title формы: непустой текст до 24 знаков"),
        (form(fields=[]), "В форме от 1 до 8 полей"),
        (form(fields=None), "В форме от 1 до 8 полей"),
        (form(fields=[TEMPERATURE, TEMPERATURE]), "^Ключи полей не должны повторяться[.]$"),
        (form(fields=["temp"]), "Поле формы - объект"),
        (form(fields=[SCORE | {"key": "1"}]), "key поля: латиница"),
        (form(fields=[NO_TYPE]), r"mood: type из \['number'.*получено: 'text'"),
        (form(fields=[SCORE | {"type": "number"}]), "score: готовый вопрос, только type=scale"),
        (form(fields=[TEMPERATURE | {"label": " "}]), "temperature: label: непустой текст до 40"),
        (form(fields=[TEMPERATURE | {"required": "да"}]), "temperature: required - true или false"),
        (form(fields=[TEMPERATURE | {"unit": " "}]), "temperature: unit: непустой текст до 8"),
        (form(fields=[STOOL | {"unit": "шт"}]), "stool: unit только у number"),
        (
            form(fields=[SCORE | {"low": "а"}]),
            "score: low и high только у своей шкалы, не у готовой[.]",
        ),
        (
            form(fields=[{"key": "energy", "type": "scale", "label": "Энергия"}]),
            "energy: у шкалы нужны полюса low и high",
        ),
        (form(fields=[MOOD | {"low": " "}]), "energy: low: непустой текст до 24"),
    ],
)
def test_refusal_names_the_broken_rule(bad: dict[str, Any], message: str) -> None:
    with pytest.raises(AgendaError, match=message):
        check_form(bad)


# options и границы number: тексты отказов и границы (П3 Г3, выжившие мутанты)


@pytest.mark.parametrize(
    ("field", "message"),
    [
        (TEMPERATURE | {"options": ["а", "б"]}, "temperature: options только у choice"),
        (STOOL | {"options": ["один"]}, "stool: у choice от 2 до 6 вариантов"),
        (STOOL | {"options": ["норма", ""]}, "stool: вариант: непустой текст до 24"),
        (STOOL | {"options": ["норма", "норма"]}, "stool: варианты не должны повторяться"),
        (TEMPERATURE | {"min": "34"}, "temperature: min и max - числа, получено: '34'"),
        (TEMPERATURE | {"max": "43"}, "temperature: min и max - числа, получено: '43'"),
        (TEMPERATURE | {"min": True}, "temperature: min и max - числа, получено: True"),
        (TEMPERATURE | {"min": 43, "max": 34}, "temperature: min больше max"),
    ],
)
def test_field_refusal_names_the_field_and_rule(field: dict[str, Any], message: str) -> None:
    with pytest.raises(AgendaError, match=message):
        check_form(form(fields=[field]))


def test_number_with_min_equal_to_max_is_accepted() -> None:
    check_form(form(fields=[TEMPERATURE | {"min": 37, "max": 37}]))


# П15: готовые шкалы журналов


def ready(key: str, **extra: Any) -> dict[str, Any]:
    return {"key": key, "type": "scale", "label": key} | extra


def test_score_with_stress_is_accepted() -> None:
    check_form(form(fields=[SCORE, ready("stress")]))


def test_wellbeing_scale_without_score_is_refused() -> None:
    with pytest.raises(AgendaError, match="score"):
        check_form(form(fields=[ready("stress")]))


def test_focus_scales_without_the_third_are_refused() -> None:
    with pytest.raises(AgendaError, match="все три"):
        check_form(form(fields=[ready("focus"), ready("effort")]))


def test_three_focus_scales_are_accepted() -> None:
    check_form(form(fields=[ready("focus"), ready("fatigue"), ready("effort")]))


def test_ready_scale_with_pole_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[SCORE, ready("mood", low="плохо", high="хорошо")]))


def test_ready_scale_not_required_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[SCORE, ready("mood", required=False)]))


def test_ready_scale_not_required_refusal_names_the_rule() -> None:
    with pytest.raises(AgendaError, match="^mood: готовая шкала всегда обязательна[.]$"):
        check_form(form(fields=[SCORE, ready("mood", required=False)]))


def test_fatigue_alone_is_refused_as_wellbeing_scale() -> None:
    with pytest.raises(AgendaError, match="^Шкалы самочувствия - только вместе с полем score[.]$"):
        check_form(form(fields=[ready("fatigue")]))


def test_partial_focus_refusal_names_all_three() -> None:
    with pytest.raises(AgendaError, match=r"^Шкалы фокуса .* - нужны все три[.]$"):
        check_form(form(fields=[ready("focus"), ready("fatigue")]))


def test_score_mood_and_focus_triple_are_accepted() -> None:
    triple = [ready("focus"), ready("fatigue"), ready("effort")]
    check_form(form(fields=[SCORE, ready("mood"), *triple]))


def test_mood_with_focus_triple_without_score_is_refused() -> None:
    triple = [ready("focus"), ready("fatigue"), ready("effort")]
    with pytest.raises(AgendaError, match="^Шкалы самочувствия - только вместе с полем score[.]$"):
        check_form(form(fields=[ready("mood"), *triple]))


def test_ready_key_with_other_type_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_form(form(fields=[SCORE, ready("mood", type="number")]))


# check_answers


FIELDS = [SCORE, TEMPERATURE, STOOL | {"required": False}]


def test_valid_answers_are_returned() -> None:
    answers = {"score": 4, "temperature": 37.2, "stool": "жидкий"}
    assert check_answers(FIELDS, answers) == answers


def test_integer_in_number_field_is_accepted() -> None:
    assert check_answers(FIELDS, {"score": 4, "temperature": 37})["temperature"] == 37


def test_optional_field_may_be_skipped() -> None:
    assert "stool" not in check_answers(FIELDS, {"score": 4, "temperature": 37.2})


@pytest.mark.parametrize("temperature", ["37.2", True, 33.9, 43.1, None])
def test_bad_number_is_refused(temperature: Any) -> None:
    with pytest.raises(AgendaError):
        check_answers(FIELDS, {"score": 4, "temperature": temperature})


@pytest.mark.parametrize("score", [0, 6, 4.5, "4", True])
def test_bad_scale_value_is_refused(score: Any) -> None:
    with pytest.raises(AgendaError):
        check_answers(FIELDS, {"score": score, "temperature": 37.2})


def test_missing_required_field_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_answers(FIELDS, {"score": 4})


def test_extra_key_is_refused() -> None:
    with pytest.raises(AgendaError):
        check_answers(FIELDS, {"score": 4, "temperature": 37.2, "pulse": 60})


@pytest.mark.parametrize("stool", ["иной", 1, ["норма", "жидкий"]])
def test_choice_outside_list_is_refused(stool: Any) -> None:
    with pytest.raises(AgendaError):
        check_answers(FIELDS, {"score": 4, "temperature": 37.2, "stool": stool})


def test_multi_answer_list_is_returned() -> None:
    answers = {"symptoms": ["кашель", "боль в горле"]}
    assert check_answers([SYMPTOMS], answers) == answers


def test_multi_single_option_is_accepted() -> None:
    assert check_answers([SYMPTOMS], {"symptoms": ["насморк"]}) == {"symptoms": ["насморк"]}


def test_multi_empty_list_of_optional_field_is_accepted() -> None:
    check_answers([SYMPTOMS | {"required": False}], {"symptoms": []})


def test_multi_empty_list_of_required_field_is_refused() -> None:
    message = "^symptoms: обязательное поле, нужен хотя бы один вариант[.]$"
    with pytest.raises(AgendaError, match=message):
        check_answers([SYMPTOMS], {"symptoms": []})


@pytest.mark.parametrize(
    "value",
    [
        "кашель",
        None,
        1,
        True,
        {"кашель": 1},
        ["иной"],
        ["кашель", "иной"],
        ["кашель", "кашель"],
        [1],
    ],
)
def test_bad_multi_answer_is_refused(value: Any) -> None:
    with pytest.raises(AgendaError):
        check_answers([SYMPTOMS | {"required": False}], {"symptoms": value})


def test_choice_still_takes_one_string_and_refuses_list() -> None:
    assert check_answers([STOOL], {"stool": "жидкий"}) == {"stool": "жидкий"}
    with pytest.raises(AgendaError):
        check_answers([STOOL], {"stool": ["жидкий"]})


def test_yesno_takes_boolean_only() -> None:
    fields = [{"key": "cough", "type": "yesno", "label": "Кашель"}]
    assert check_answers(fields, {"cough": False}) == {"cough": False}
    with pytest.raises(AgendaError):
        check_answers(fields, {"cough": "да"})


@pytest.mark.parametrize("score", [1, 5])
def test_scale_bounds_are_accepted(score: int) -> None:
    assert check_answers([SCORE], {"score": score}) == {"score": score}


@pytest.mark.parametrize(
    ("fields", "answers", "message"),
    [
        (
            [SCORE],
            {"score": 9},
            r"^score: ответ не подходит полю \(scale\), получено: 9$",
        ),
        ([SCORE], {"score": 4, "pulse": 60}, r"^В форме нет полей: \['pulse'\][.]$"),
        ([SCORE], {}, "^score: обязательное поле[.]$"),
    ],
)
def test_answer_refusal_names_the_rule(
    fields: list[dict[str, Any]], answers: dict[str, Any], message: str
) -> None:
    with pytest.raises(AgendaError, match=message):
        check_answers(fields, answers)


# new_form (П16д)

NOW = datetime(2026, 12, 5, 9, 30, 15)


def make(conn: sqlite3.Connection, **extra: Any) -> None:
    from ai_coach.agenda.forms import new_form

    new_form(conn, form(**extra), NOW)


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM forms").fetchone()[0]


def test_new_form_stores_trimmed_title_and_created_at(conn: sqlite3.Connection) -> None:
    make(conn, title="  Температура  ")
    row = get_form(conn, "temp")
    assert row is not None
    assert (row["title"], row["created_at"]) == ("Температура", "2026-12-05 09:30:15")


def test_new_form_created_at_has_no_fraction_of_second(conn: sqlite3.Connection) -> None:
    from ai_coach.agenda.forms import new_form

    new_form(conn, form(), datetime(2026, 12, 5, 9, 30, 15, 123456))
    row = get_form(conn, "temp")
    assert row is not None
    assert row["created_at"] == "2026-12-05 09:30:15"


def test_new_form_stores_name(conn: sqlite3.Connection) -> None:
    make(conn)
    assert [row["name"] for row in list_forms(conn)] == ["temp"]


def test_new_form_stores_fields_as_json(conn: sqlite3.Connection) -> None:
    make(conn)
    row = get_form(conn, "temp")
    assert row is not None
    assert json.loads(row["fields_json"]) == [SCORE, TEMPERATURE]


def test_new_form_refuses_bad_definition_and_stores_nothing(conn: sqlite3.Connection) -> None:
    with pytest.raises(AgendaError):
        make(conn, name="my temp")
    assert count(conn) == 0


def test_new_form_refuses_taken_name(conn: sqlite3.Connection) -> None:
    make(conn)
    with pytest.raises(AgendaError):
        make(conn, title="Другая")
    assert count(conn) == 1


def test_new_form_refuses_name_of_archived_form(conn: sqlite3.Connection) -> None:
    make(conn)
    archive_form(conn, "temp", "2026-12-05 10:00:00")
    with pytest.raises(AgendaError):
        make(conn, title="Другая")
    assert count(conn) == 1


def test_new_form_refuses_title_of_active_form(conn: sqlite3.Connection) -> None:
    make(conn)
    with pytest.raises(AgendaError):
        make(conn, name="other")
    assert [row["name"] for row in list_forms(conn)] == ["temp"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (5, True),
        (5.5, True),
        (0, True),
        (True, False),
        (float("nan"), False),
        (float("inf"), False),
        (float("-inf"), False),
        ("5", False),
        (None, False),
    ],
)
def test_finite_number(value: Any, expected: bool) -> None:
    from ai_coach.agenda.bounds import finite_number

    assert finite_number(value) is expected


def test_finite_number_accepts_huge_int_without_overflow() -> None:
    from ai_coach.agenda.bounds import finite_number

    assert finite_number(10**400) is True


def test_check_form_accepts_huge_int_bound() -> None:
    field = {"key": "temperature", "type": "number", "label": "Температура", "min": 10**400}
    check_form(form(fields=[field]))


@pytest.mark.parametrize("title", ["вечер", "Самочувствие", " ФОКУС ", "напоминание", "who-5"])
def test_new_form_refuses_title_of_ready_survey(conn: sqlite3.Connection, title: str) -> None:
    from ai_coach.agenda.forms import new_form

    with pytest.raises(AgendaError, match="Форма с таким названием уже есть"):
        new_form(conn, form(title=title), NOW)
    assert count(conn) == 0


@pytest.mark.parametrize("bound", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("side", ["min", "max"])
def test_check_form_refuses_non_finite_bound(side: str, bound: float) -> None:
    field = {"key": "temperature", "type": "number", "label": "Температура", side: bound}
    with pytest.raises(AgendaError, match="min и max - числа"):
        check_form(form(fields=[field]))


@pytest.mark.parametrize("other", ["сон", "СОН", " Сон ", "Сон\t"])
def test_new_form_refuses_title_differing_by_case_or_spaces(
    conn: sqlite3.Connection, other: str
) -> None:
    make(conn, title="Сон")
    with pytest.raises(AgendaError):
        make(conn, name="other", title=other)
    assert count(conn) == 1


def test_new_form_refuses_title_differing_by_inner_spaces(conn: sqlite3.Connection) -> None:
    make(conn, title="Сон утро")
    with pytest.raises(AgendaError):
        make(conn, name="other", title="Сон  утро")
    assert count(conn) == 1


def test_new_form_compares_titles_trimmed(conn: sqlite3.Connection) -> None:
    make(conn)
    with pytest.raises(AgendaError):
        make(conn, name="other", title="  Температура ")
    assert count(conn) == 1


def test_new_form_allows_title_of_archived_form(conn: sqlite3.Connection) -> None:
    make(conn)
    archive_form(conn, "temp", "2026-12-05 10:00:00")
    make(conn, name="other")
    assert [row["name"] for row in list_forms(conn)] == ["other"]


def test_new_form_does_not_commit(conn: sqlite3.Connection) -> None:
    make(conn)
    conn.rollback()
    assert count(conn) == 0


def test_new_form_leaves_other_forms_alone(conn: sqlite3.Connection) -> None:
    add_form(
        conn,
        {
            "name": "old",
            "title": "Старая",
            "fields_json": [SCORE],
            "created_at": "2026-12-01 08:00:00",
        },
    )
    make(conn)
    assert count(conn) == 2
