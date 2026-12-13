"""П16ж: сторож пределов конструктора форм: JS (forms-model.js) равен Python (agenda/forms.py)."""

import re
from pathlib import Path

from ai_coach.agenda import forms

STATIC = Path(__file__).parent.parent / "src" / "ai_coach" / "web" / "static"

# ключ в JS -> имя предела в agenda/forms.py
LIMITS = {
    "title": "MAX_TITLE",
    "label": "MAX_LABEL",
    "pole": "MAX_POLE",
    "unit": "MAX_UNIT",
    "option": "OPTION_MAX",
    "fields": "MAX_FIELDS",
    "optionsMin": "OPTIONS_MIN",
    "optionsMax": "OPTIONS_MAX",
    "multiMax": "MULTI_MAX",
}


def _js_limits() -> dict[str, int]:
    script = (STATIC / "forms-model.js").read_text(encoding="utf-8")
    block = script.split("export const FORM_LIMITS = {", 1)[1].split("};", 1)[0]
    return {key: int(value) for key, value in re.findall(r"(\w+):\s*(\d+)", block)}


def test_form_limits_in_js_have_exactly_the_python_keys() -> None:
    assert set(_js_limits()) == set(LIMITS)


def test_form_limits_in_js_equal_python_limits() -> None:
    expected = {key: getattr(forms, name) for key, name in LIMITS.items()}
    assert _js_limits() == expected


def test_field_types_in_js_equal_python_field_types() -> None:
    script = (STATIC / "forms-model.js").read_text(encoding="utf-8")
    block = script.split("export const FIELD_TYPES = [", 1)[1].split("]", 1)[0]
    assert tuple(re.findall(r'"([^"]+)"', block)) == tuple(forms.FIELD_TYPES)
