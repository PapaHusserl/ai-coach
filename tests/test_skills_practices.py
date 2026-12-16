"""Тексты и лимиты шага v2.4: размеры промптов, allow для practice/habit, подсказки агенту."""

import json
import re
from pathlib import Path

import pytest
from text_limits import AGENT_LIMITS, SIDE_FILE_LIMIT

ROOT = Path(__file__).resolve().parent.parent
CLAUDE = ROOT / ".claude"
AGENTS = CLAUDE / "agents"
EVENING = CLAUDE / "skills" / "coach-evening" / "SKILL.md"


def allow() -> list[str]:
    return json.loads((CLAUDE / "settings.json").read_text())["permissions"]["allow"]


def test_agent_files_within_their_limits() -> None:
    for name, limit in AGENT_LIMITS.items():
        assert len((AGENTS / name).read_bytes()) <= limit, name


@pytest.mark.parametrize("name", sorted(AGENT_LIMITS))
def test_agent_file_keeps_reserve_below_limit(name: str) -> None:
    from text_limits import RESERVE

    size = len((AGENTS / name).read_bytes())
    assert AGENT_LIMITS[name] - size >= RESERVE, name


def test_every_agent_file_has_a_limit() -> None:
    assert {p.name for p in AGENTS.glob("*.md")} <= set(AGENT_LIMITS)


def agent_side_files() -> list[Path]:
    return sorted(
        (p for p in AGENTS.glob("*/*.md") if p.parent.name != "coach-help"),
        key=lambda p: (p.parent.name, p.name),
    )


@pytest.mark.parametrize("path", agent_side_files(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_agent_side_file_is_within_its_limit(path: Path) -> None:
    assert len(path.read_bytes()) <= SIDE_FILE_LIMIT


@pytest.mark.parametrize("path", agent_side_files(), ids=lambda p: f"{p.parent.name}/{p.name}")
def test_agent_side_file_keeps_reserve_below_limit(path: Path) -> None:
    from text_limits import RESERVE

    assert SIDE_FILE_LIMIT - len(path.read_bytes()) >= RESERVE, path.name


def test_agent_side_files_are_found() -> None:
    assert len(agent_side_files()) >= 2


# Лимит файла проверяет один общий тест.
LIMIT_TESTS = {
    "test_skills_practices.py",
    "test_skills_text.py",
    "test_skills_help.py",
}


def test_text_limits_imported_only_by_shared_limit_tests() -> None:
    importers = {
        path.name
        for path in Path(__file__).parent.glob("*.py")
        if re.search(r"^\s*(from text_limits import|import text_limits)", path.read_text(), re.M)
    }
    assert importers <= LIMIT_TESTS


def test_evening_skill_asks_about_habits() -> None:
    text = EVENING.read_text()
    assert "habits_today" in text
    assert "coach habit done" in text


def test_prompts_know_get_practices() -> None:
    texts = (AGENTS / "coach.md").read_text() + (AGENTS / "coach-wellbeing.md").read_text()
    assert "get_practices" in texts


def test_allow_practice_add_list_show() -> None:
    for command in ("add", "list", "show"):
        assert f"Bash(uv run coach practice {command}:*)" in allow()


def test_allow_has_no_practice_delete_or_wildcard() -> None:
    rules = allow()
    assert not [r for r in rules if "practice delete" in r]
    assert "Bash(uv run coach practice:*)" not in rules


def test_allow_habit_add_list_done_undo() -> None:
    for command in ("add", "list", "done", "undo"):
        assert f"Bash(uv run coach habit {command}:*)" in allow()


def test_allow_has_no_habit_wildcard() -> None:
    rules = allow()
    assert "Bash(uv run coach habit:*)" not in rules
    assert "Bash(uv run coach:*)" not in rules


def test_allow_has_no_habit_edit_or_delete() -> None:
    assert not [r for r in allow() if "habit edit" in r or "habit delete" in r]


FOCUS_LINE = (
    "Дневная оценка: «фокус 4 2 3» (фокус, усталость, усилие, 1-5) - "
    "выполни `uv run coach focus 4 2 3`, больше ничего."
)
SLIP_LINE = (
    'Срыв: «срыв: <текст>» - выполни `uv run coach slip "<текст как есть>"`, '
    "не комментируй, не уточняй, окон не открывай."
)


def test_coach_names_report_add_in_bash_list() -> None:
    assert "`report add`" in (AGENTS / "coach.md").read_text()


def test_coach_reads_report_side_file() -> None:
    text = (AGENTS / "coach.md").read_text()
    assert "cat .claude/agents/coach/report.md" in text


def test_report_side_file_is_not_empty() -> None:
    assert (AGENTS / "coach" / "report.md").read_text().strip()


def test_report_side_file_within_limit() -> None:
    assert len((AGENTS / "coach" / "report.md").read_bytes()) <= SIDE_FILE_LIMIT


@pytest.mark.parametrize(
    "needle",
    ["uv run coach report add", "без чисел", "пульс", "HRV", "координат", "записал для техагента:"],
)
def test_report_side_file_has_needle(needle: str) -> None:
    assert needle in (AGENTS / "coach" / "report.md").read_text()


def test_records_file_has_focus_line_verbatim() -> None:
    assert FOCUS_LINE in (AGENTS / "coach" / "records.md").read_text().splitlines()


def test_records_file_has_slip_line_verbatim() -> None:
    assert SLIP_LINE in (AGENTS / "coach" / "records.md").read_text().splitlines()


def test_coach_no_longer_has_focus_line() -> None:
    assert FOCUS_LINE not in (AGENTS / "coach.md").read_text().splitlines()


def test_coach_no_longer_has_slip_line() -> None:
    assert SLIP_LINE not in (AGENTS / "coach.md").read_text().splitlines()


def test_coach_links_to_records_for_focus_and_slip() -> None:
    lines = (AGENTS / "coach.md").read_text().splitlines()
    linked = [ln for ln in lines if "coach/records.md" in ln and "фокус" in ln and "срыв" in ln]
    assert len(linked) == 1


def test_allow_has_report_command_and_side_file() -> None:
    rules = allow()
    assert "Bash(uv run coach report:*)" in rules
    assert "Bash(cat .claude/agents/coach/report.md)" in rules


def test_pult_side_file_has_missing_line_verbatim() -> None:
    assert "Не отмечено: " in (AGENTS / "coach" / "pult.md").read_text()


def test_pult_side_file_names_pvt_by_wake_from_pult_day() -> None:
    text = (AGENTS / "coach" / "pult.md").read_text()
    assert "`wake` не null" in text
    assert "wake_at" not in text


def test_pult_side_file_has_watch_phrase_verbatim() -> None:
    text = (AGENTS / "coach" / "pult.md").read_text() + (AGENTS / "coach-wellbeing.md").read_text()
    assert "По часам сигнала нет, но ты отметил:" in text


def test_pult_side_file_forbids_no_illness_signs_phrase() -> None:
    assert "признаков болезни нет" in (AGENTS / "coach" / "pult.md").read_text()


def test_pult_side_file_rereads_pult_before_summary_not_once_per_talk() -> None:
    text = (AGENTS / "coach" / "pult.md").read_text()
    assert "заново перед итогом" in text
    assert "один раз за разговор" not in text


def test_pult_side_file_is_within_limit_with_reserve() -> None:
    from text_limits import RESERVE

    size = len((AGENTS / "coach" / "pult.md").read_bytes())
    assert SIDE_FILE_LIMIT - size >= RESERVE


def test_allow_can_read_pult_side_file() -> None:
    assert "Bash(cat .claude/agents/coach/pult.md)" in allow()


def test_agents_md_local_rules_name_report_list_and_done() -> None:
    text = (ROOT / "AGENTS.md").read_text()
    assert "coach report list" in text
    assert "coach report done" in text


# Шаг Н57ж: привычка с практикой, раздражение до и после (Р6-Р8, Р11, Р12).
IRRITATION_ROLE = AGENTS / "coach-wellbeing" / "irritation.md"
HABIT_QUESTION = "Раздражение до и после, 0 - спокоен, 10 - всё бесит? Можно пропустить."
MARK_WITH_NUMBERS = r"coach habit done [^\n]*--before[^\n]*--after"


def irritation_text() -> str:
    """Роль раздражения и её боковые файлы irritation*.md в coach-wellbeing/."""
    parts = sorted(IRRITATION_ROLE.parent.glob("irritation*.md"))
    return "\n".join(p.read_text(encoding="utf-8") for p in parts).replace("—", "-")


def evening_text() -> str:
    parts = [EVENING, *sorted(EVENING.parent.glob("*.md"))]
    return "\n".join(p.read_text(encoding="utf-8") for p in dict.fromkeys(parts)).replace("—", "-")


def test_irritation_habit_on_anchor_after_lunch_without_nagging_about_ten_weeks() -> None:
    text = irritation_text()
    line = next(ln for ln in text.splitlines() if "после обеда" in ln and "десят" in ln)
    assert "не напоминай" in line


def test_irritation_cyclic_sigh_is_the_first_breathing_practice() -> None:
    line = next(ln for ln in irritation_text().splitlines() if "Циклический вздох" in ln)
    assert "перв" in line


def test_irritation_478_only_before_sleep() -> None:
    line = next(ln for ln in irritation_text().splitlines() if "4-7-8" in ln)
    assert "только" in line
    assert "перед сном" in line


def test_irritation_has_no_pause_credit_into_habit() -> None:
    text = irritation_text()
    assert "Зачёт" not in text
    assert "Отошёл - засчитано." not in text
    assert 'coach habit done "<привычка практики из habits_today>" [минуты]' not in text


def test_irritation_habit_mark_question_is_verbatim() -> None:
    assert HABIT_QUESTION in irritation_text()


def test_irritation_habit_mark_uses_before_after() -> None:
    assert re.search(MARK_WITH_NUMBERS, irritation_text())


def test_irritation_habit_mark_without_numbers_is_mark_without_measure() -> None:
    line = next(ln for ln in irritation_text().splitlines() if "без цифр" in ln)
    assert "без замера" in line


def test_evening_skill_asks_habit_with_practice_with_the_same_question() -> None:
    assert HABIT_QUESTION in evening_text()


def test_evening_skill_marks_habit_with_practice_with_before_after() -> None:
    assert re.search(MARK_WITH_NUMBERS, evening_text())


def test_side_files_of_practice_habit_are_linked() -> None:
    practice = "cat .claude/agents/coach-wellbeing/irritation-practice.md"
    assert "cat .claude/skills/coach-evening/habits.md" in EVENING.read_text()
    assert practice in IRRITATION_ROLE.read_text()
    assert practice in (AGENTS / "coach.md").read_text()
    assert practice in (EVENING.parent / "habits.md").read_text()


def test_evening_habits_one_number_asks_second_once() -> None:
    line = next(ln for ln in evening_text().splitlines() if HABIT_QUESTION in ln)
    assert "одну - переспроси вторую один раз" in line
