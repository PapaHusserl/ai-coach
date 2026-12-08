"""Шаг П19, сценарий С6: справка и роли называют слот, приём курса и счёт пропусков.

Размеры файлов и полноту справки держат test_skills_help.py и test_skills_text.py."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / ".claude"
AGENTS = ROOT / "agents"
HELP_TOPICS = AGENTS / "coach-help"
MISS_FIELDS = ("planned_days", "taken_days", "missed_days", "missed_dates")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def help_text() -> str:
    """Все файлы справки: темы и боковые файлы ролей, в которых может жить описание."""
    return "\n".join(read(p) for p in sorted(HELP_TOPICS.glob("*.md")))


def test_supplements_topic_names_slot_option_and_values() -> None:
    text = read(HELP_TOPICS / "supplements.md")
    assert "--slot" in text
    assert "--clear-slot" in text
    for slot in ("breakfast", "snack", "dinner", "morning", "evening"):
        assert slot in text


def test_supplements_topic_names_med_take_untake_log() -> None:
    text = read(HELP_TOPICS / "supplements.md")
    for command in ("coach med take", "coach med untake", "coach med log"):
        assert command in text


def test_supplements_topic_names_miss_fields() -> None:
    text = read(HELP_TOPICS / "supplements.md")
    for field in MISS_FIELDS:
        assert field in text


def test_supplements_topic_no_longer_says_course_has_no_mark_command() -> None:
    assert "Команд отметки у курса нет" not in read(HELP_TOPICS / "supplements.md")


def test_help_describes_courses_block_of_routine() -> None:
    text = help_text()
    assert "Курсы" in text
    assert "Утренняя рутина" in text
    assert "Вечерняя рутина" in text


def test_role_texts_name_miss_fields() -> None:
    coach = read(AGENTS / "coach.md") + read(AGENTS / "coach-nutrition.md")
    nutrition_side = "".join(read(p) for p in sorted((AGENTS / "coach-nutrition").glob("*.md")))
    side = "".join(read(p) for p in sorted((AGENTS / "coach").glob("*.md")))
    text = coach + nutrition_side + side
    assert "missed_days" in text
    assert "missed_dates" in text


def test_nutrition_role_names_slot_option() -> None:
    nutrition = read(AGENTS / "coach-nutrition.md")
    side = "".join(read(p) for p in sorted((AGENTS / "coach-nutrition").glob("*.md")))
    assert "--slot" in nutrition + side


def test_evening_skill_asks_about_untaken_courses_and_marks_them() -> None:
    text = read(ROOT / "skills" / "coach-evening" / "SKILL.md")
    assert "get_meds" in text
    assert "taken" in text
    assert "coach med take" in text
