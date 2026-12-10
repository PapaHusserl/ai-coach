"""Ключи готовых шкал пульта в форме тренера (П15) и раскладка ответа по журналам; без
зависимостей - его читают и store, и agenda."""

from typing import Any

# журнал самочувствия (только вместе с score) и журнал фокуса (все три)
WELLBEING_FIELDS = (
    "score",
    "mood",
    "stress",
    "irritability",
    "thoughts",
    "hindrance",
    "valuable",
    "fatigue",
)
FOCUS_FIELDS = ("focus", "fatigue", "effort")
KNOWN_FIELDS = tuple(dict.fromkeys(WELLBEING_FIELDS + FOCUS_FIELDS))
COLUMNS = {"thoughts": "work_thoughts"}  # ключ шкалы пульта -> колонка журнала, если другая


def column(key: str) -> str:
    """Колонка журнала для готовой шкалы."""
    return COLUMNS.get(key, key)


def _ready_keys(fields: list[dict[str, Any]]) -> set[str]:
    """Готовые шкалы определения формы: известный ключ, type=scale и без своих полюсов (своя
    шкала с таким ключом из формы до П15 остаётся своей)."""
    return {
        f["key"]
        for f in fields
        if f["key"] in KNOWN_FIELDS and f["type"] == "scale" and "low" not in f
    }


def split(
    fields: list[dict[str, Any]], answers: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Ответы формы по журналам: (фокус - тройка целиком, самочувствие - при score, остальное).
    fatigue при полной тройке - в фокус, иначе - в самочувствие; ключи - колонки журналов."""
    ready = _ready_keys(fields) & set(answers)
    rest = dict(answers)
    focus: dict[str, Any] = {}
    if ready >= set(FOCUS_FIELDS):
        focus = {key: rest.pop(key) for key in FOCUS_FIELDS}
    wellbeing: dict[str, Any] = {}
    if "score" in ready:
        wellbeing = {column(k): rest.pop(k) for k in WELLBEING_FIELDS if k in ready and k in rest}
    return focus, wellbeing, rest
