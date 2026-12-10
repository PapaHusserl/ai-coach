"""Готовые шкалы пульта в форме тренера (П15): тип и обязательность, группы журналов."""

from typing import Any

from ai_coach.agenda.draft import AgendaError
from ai_coach.store.scale_keys import FOCUS_FIELDS, KNOWN_FIELDS, WELLBEING_FIELDS


def check_ready(field: dict[str, Any]) -> None:
    """Готовая шкала - только type=scale и всегда обязательна; своё поле не проверяется."""
    key = field["key"]
    if key not in KNOWN_FIELDS:
        return
    if field["type"] != "scale":
        raise AgendaError(f"{key}: готовый вопрос, только type=scale.")
    if field.get("required", True) is not True:
        raise AgendaError(f"{key}: готовая шкала всегда обязательна.")


def check_groups(keys: set[str]) -> None:
    """Готовые шкалы - группами журналов: тройка фокуса целиком или ни одной (fatigue без
    focus и effort - шкала самочувствия); шкалы самочувствия - только вместе с score."""
    focus = keys & set(FOCUS_FIELDS)
    if focus - {"fatigue"} and focus != set(FOCUS_FIELDS):
        raise AgendaError(f"Шкалы фокуса {list(FOCUS_FIELDS)} - нужны все три.")
    wellbeing = keys & set(WELLBEING_FIELDS) - (focus if focus == set(FOCUS_FIELDS) else set())
    if wellbeing and "score" not in wellbeing:
        raise AgendaError("Шкалы самочувствия - только вместе с полем score.")
