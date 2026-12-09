import json
import re
import sqlite3
from pathlib import Path

import pytest
from mcp_fakes import tool_names
from text_limits import EVENING_SKILL_LIMIT, RESERVE, SIDE_FILE_LIMIT, SKILL_LIMIT

ROOT = Path(__file__).resolve().parent.parent / ".claude"
SKILLS = ROOT / "skills"
ALLOW = json.loads((ROOT / "settings.json").read_text())["permissions"]["allow"]


def skill_files() -> list[Path]:
    return sorted(SKILLS.glob("*/SKILL.md"))


def extra_files(skill: str) -> list[Path]:
    return sorted(p for p in (SKILLS / skill).iterdir() if p.is_file() and p.name != "SKILL.md")


@pytest.mark.parametrize("path", skill_files(), ids=lambda p: p.parent.name)
def test_skill_is_within_its_limit(path: Path) -> None:
    limit = EVENING_SKILL_LIMIT if path.parent.name == "coach-evening" else SKILL_LIMIT
    assert len(path.read_bytes()) <= limit


def test_evening_skill_keeps_reserve_below_limit() -> None:
    evening = SKILLS / "coach-evening" / "SKILL.md"
    assert EVENING_SKILL_LIMIT - len(evening.read_bytes()) >= RESERVE


def test_skills_are_found() -> None:
    assert len(skill_files()) >= 4


def side_files() -> list[Path]:
    return sorted(
        (p for p in SKILLS.glob("*/*.md") if p.name != "SKILL.md"),
        key=lambda p: (p.parent.name, p.name),
    )


@pytest.mark.parametrize(
    "path",
    side_files(),
    ids=lambda p: f"{p.parent.name}/{p.name}",
)
def test_skill_side_file_is_within_its_limit(path: Path) -> None:
    assert len(path.read_bytes()) <= SIDE_FILE_LIMIT


def test_skill_side_files_are_found() -> None:
    assert len(side_files()) >= 11


# --- coach-morning: ядро + файлы-опции ---


def test_morning_has_at_least_three_option_files() -> None:
    assert len([p for p in extra_files("coach-morning") if p.suffix == ".md"]) >= 3


def test_morning_skill_references_every_option_file() -> None:
    text = (SKILLS / "coach-morning" / "SKILL.md").read_text()
    for path in extra_files("coach-morning"):
        assert path.name in text


def test_morning_option_files_are_not_empty() -> None:
    for path in extra_files("coach-morning"):
        assert path.read_text().strip()


def test_morning_has_sport_nutrition_option_with_mcp_tool() -> None:
    texts = [p.read_text() for p in extra_files("coach-morning")]
    assert any("get_sport_nutrition_for" in t for t in texts)


def test_morning_option_files_can_be_read_without_prompt() -> None:
    for path in extra_files("coach-morning"):
        assert f"Bash(cat .claude/skills/coach-morning/{path.name})" in ALLOW


def test_morning_core_depends_on_time_of_day() -> None:
    text = (SKILLS / "coach-morning" / "SKILL.md").read_text().lower()
    assert "утр" in text
    assert "днём" in text or "днем" in text or "вечер" in text


# --- coach-meal: питание к тренировке отдельным файлом ---


def test_meal_has_separate_training_nutrition_file() -> None:
    files = [p for p in extra_files("coach-meal") if p.suffix == ".md"]
    assert len(files) >= 1
    assert any("get_sport_nutrition_for" in p.read_text() for p in files)


def test_meal_skill_references_its_extra_files() -> None:
    text = (SKILLS / "coach-meal" / "SKILL.md").read_text()
    for path in extra_files("coach-meal"):
        assert path.name in text


def test_meal_extra_files_can_be_read_without_prompt() -> None:
    for path in extra_files("coach-meal"):
        assert f"Bash(cat .claude/skills/coach-meal/{path.name})" in ALLOW


def test_meal_skill_has_sport_nutrition_tool_in_allowed_tools() -> None:
    head = (SKILLS / "coach-meal" / "SKILL.md").read_text().split("---")[1]
    assert "mcp__ai-coach__get_sport_nutrition_for" in head


def test_meal_skill_keeps_other_allowed_tools() -> None:
    head = (SKILLS / "coach-meal" / "SKILL.md").read_text().split("---")[1]
    for tool in ["get_profile", "get_pantry", "get_plan", "get_recipes"]:
        assert f"mcp__ai-coach__{tool}" in head


# --- agent coach.md ---


def test_agent_describes_supplements_with_limits() -> None:
    text = agent_text()
    assert "uv run coach supplement add" in text
    assert "uv run coach protocol add" in text
    assert "не медицинский совет" in text.lower()
    assert "кофеин" in text.lower()


# --- шаг 18: курсы витаминов и средств ---


def coach_only_text() -> str:
    return (ROOT / "agents" / "coach.md").read_text()


def agent_text() -> str:
    return coach_only_text() + "\n" + (ROOT / "agents" / "coach-nutrition.md").read_text()


def agent_tools() -> str:
    return agent_text().split("---")[1]


def test_coach_md_knows_slip() -> None:
    text = (ROOT / "agents" / "coach.md").read_text()
    assert "slip" in text
    assert "get_slip_log" in text.split("---", 2)[1]


def test_coach_md_has_one_window_rule() -> None:
    text = coach_only_text()
    assert "оценки 1-5) задавай окном" not in text
    assert "одно окно" in text
    assert "до 4" in text


def test_coach_md_window_rule_excludes_yes_no_before_write() -> None:
    text = coach_only_text()
    assert "чек-ин, задачи плана дня и WHO-5" in text
    assert "«да/нет» перед записью и остальное - текстом" in text


def test_week_agent_reads_slip_log() -> None:
    assert "get_slip_log" in (ROOT / "agents" / "coach-week.md").read_text()


def test_morning_core_mentions_meds_today() -> None:
    text = (SKILLS / "coach-morning" / "SKILL.md").read_text()
    assert "meds_today" in text


def test_agent_has_get_meds_in_tools() -> None:
    assert "mcp__ai-coach__get_meds" in agent_tools()


def test_agent_keeps_sport_nutrition_tools() -> None:
    for tool in ["get_sport_nutrition", "get_sport_nutrition_for", "cancel_draft_workout"]:
        assert f"mcp__ai-coach__{tool}" in agent_tools()


def test_agent_allows_med_in_bash_list() -> None:
    assert "`med`" in agent_text()


def test_agent_describes_med_add_after_yes() -> None:
    text = agent_text()
    assert "uv run coach med add" in text
    assert "--kind" in text
    assert "после «да»" in text


def test_agent_advises_only_otc_and_sends_prescription_to_doctor() -> None:
    text = agent_text().lower()
    assert "безрецептурн" in text
    assert "рецептурное" in text
    assert "к врачу" in text
    assert "инструкц" in text


def test_agent_lists_all_red_flags() -> None:
    text = agent_text().lower()
    for flag in ["боль в груди", "обморок", "одышк", "пульса в покое", "травм", "температур"]:
        assert flag in text


def red_flags_line() -> str:
    lines = coach_only_text().splitlines()
    return next(ln for ln in lines if ln.startswith("8б. Красные флаги")).lower()


RED_FLAG_STEMS = ("боль в груди", "обморок", "одышк", "пульс", "травм", "температур")


def test_coach_red_flags_line_has_new_flags_and_temperature_threshold() -> None:
    line = red_flags_line()
    for stem in ("боль в груди", "обморок", "одышк", "пульса в покое", "травм", "температур"):
        assert stem in line, stem
    assert "выше 39" in line


def test_evening_skill_red_flags_line_lists_every_flag_of_step_8b() -> None:
    text = (SKILLS / "coach-evening" / "SKILL.md").read_text().lower()
    line = next(ln for ln in text.splitlines() if "красные флаги" in ln)
    for stem in RED_FLAG_STEMS:
        assert stem in line, stem


def test_deviations_help_red_flags_line_lists_every_flag_of_step_8b() -> None:
    text = (ROOT / "agents" / "coach-help" / "deviations.md").read_text().lower()
    line = next(ln for ln in text.splitlines() if "боль в груди" in ln)
    for stem in RED_FLAG_STEMS:
        assert stem in line, stem


def test_agent_red_flag_cancels_workout_and_records_feel() -> None:
    text = agent_text()
    assert "cancel_draft_workout" in text
    assert "uv run coach cancel" in text
    assert "uv run coach feel" in text


def test_agent_keeps_vitamins_in_med_not_supplement() -> None:
    text = agent_text().lower()
    assert "`med`" in text
    assert "`supplement`" in text
    assert "спортпит" in text


def test_agent_does_not_give_med_edit_delete_to_itself() -> None:
    text = agent_text()
    assert "med edit" in text
    assert "пользователь сам" in text


def test_agent_keeps_step_17_texts() -> None:
    text = agent_text()
    assert "uv run coach supplement add" in text
    assert "кофеин" in text.lower()


# --- шаг 19в: журнал приёма ---


def morning_text() -> str:
    parts = [(SKILLS / "coach-morning" / "SKILL.md").read_text()]
    parts += [p.read_text() for p in extra_files("coach-morning")]
    return "\n".join(parts)


def test_morning_describes_taken_and_evening_reminder() -> None:
    text = morning_text()
    assert "taken" in text
    assert "непринят" in text.lower() or "не принят" in text.lower()
    assert "вечер" in text.lower()


def test_morning_training_nutrition_offers_to_mark_after_intake() -> None:
    text = (SKILLS / "coach-morning" / "training-nutrition.md").read_text()
    assert "uv run coach supplement take" in text
    assert "after" in text


def test_agent_has_get_supplement_log_in_tools() -> None:
    assert "mcp__ai-coach__get_supplement_log" in agent_tools()


INTAKE_FILE = ROOT / "agents" / "coach-nutrition" / "intake.md"
# Утренняя сводка команды отметки курса не получает (П19, Р3): фраза про пульт прежняя.
COURSE_PHRASE = "Курс отмечается в пульте: окно приёма пищи, блок „Добавки к приёму“."


@pytest.mark.parametrize("phrase", ["uv run coach med pvt", "--pvt-after"])
def test_intake_names_med_pvt_commands(phrase: str) -> None:
    assert phrase in INTAKE_FILE.read_text()


def test_agent_describes_supplement_take_after_yes() -> None:
    text = agent_text() + "\n" + INTAKE_FILE.read_text()
    assert "uv run coach supplement take" in text
    assert "get_supplement_log" in text
    assert "после «да»" in text


def test_agent_keeps_step_18_tools() -> None:
    for tool in ["get_meds", "get_sport_nutrition_for", "cancel_draft_workout"]:
        assert f"mcp__ai-coach__{tool}" in agent_tools()


# --- шаг 19в, решения пользователя ---


@pytest.mark.parametrize("path", skill_files(), ids=lambda p: p.parent.name)
def test_skill_tools_mentioned_in_files_are_in_allowed_tools(
    path: Path, conn: sqlite3.Connection
) -> None:
    head = path.read_text().split("---")[1]
    allowed = set(re.findall(r"mcp__ai-coach__(\w+)", head))
    texts = [p.read_text() for p in path.parent.iterdir() if p.suffix == ".md"]
    mentioned = {n for n in tool_names(conn) if any(re.search(rf"\b{n}\b", t) for t in texts)}
    assert mentioned - allowed == set()


def test_every_mcp_tool_is_in_coach_md_tools(conn: sqlite3.Connection) -> None:
    allowed = set(re.findall(r"mcp__ai-coach__(\w+)", agent_tools()))
    assert tool_names(conn) - allowed == set()


def test_coach_md_has_get_pult_day_in_tools() -> None:
    assert "mcp__ai-coach__get_pult_day" in coach_only_text().split("---")[1]


@pytest.mark.parametrize("skill", ["coach-evening", "coach-morning"])
def test_skill_has_get_pult_day_in_allowed_tools(skill: str) -> None:
    head = (SKILLS / skill / "SKILL.md").read_text().split("---")[1]
    assert "mcp__ai-coach__get_pult_day" in head


def test_morning_has_get_supplement_log_in_allowed_tools() -> None:
    head = (SKILLS / "coach-morning" / "SKILL.md").read_text().split("---")[1]
    assert "mcp__ai-coach__get_supplement_log" in head


def test_meal_training_nutrition_mentions_taken() -> None:
    text = (SKILLS / "coach-meal" / "training-nutrition.md").read_text()
    assert "taken" in text


def test_meal_training_nutrition_has_no_mark_after_rule() -> None:
    text = (SKILLS / "coach-meal" / "training-nutrition.md").read_text()
    assert "supplement take" not in text


# --- шаг 20: проактивность тренера ---


def test_coach_nutrition_can_be_read_without_prompt() -> None:
    assert "Bash(cat .claude/agents/coach-nutrition.md)" in ALLOW


def test_coach_references_nutrition_file() -> None:
    assert "coach-nutrition.md" in coach_only_text()


def test_coach_summary_mentions_meds_today_and_sport_nutrition_today() -> None:
    text = coach_only_text()
    assert "meds_today" in text
    assert "sport_nutrition_today" in text


def test_coach_summary_calls_unaccepted_supplements() -> None:
    text = coach_only_text()
    assert "sport_nutrition_today" in text
    assert "(принято)" in text


def test_coach_uses_catalog_triggers() -> None:
    text = coach_only_text()
    assert "catalog" in text
    assert "catalog.protocols" in text
    assert "catalog.meds" in text


def test_coach_offers_training_nutrition_without_request() -> None:
    text = coach_only_text()
    assert "sport_nutrition_today.workouts" in text
    assert "оценк" in text.lower()


def test_coach_has_what_i_can_line() -> None:
    assert "что умею" in coach_only_text()


def test_coach_has_red_flags_and_doctor_itself() -> None:
    text = coach_only_text().lower()
    assert "красные флаги" in text
    assert "к врачу" in text


def test_coach_does_not_store_supplements_intake() -> None:
    assert "supplements_intake" not in agent_text()
    assert "supplements_intake" not in (ROOT / "agents" / "coach-onboarding.md").read_text()


def test_coach_asks_what_he_takes_on_first_run_of_the_day() -> None:
    text = coach_only_text()
    assert "catalog.meds" in text
    assert "meal_plan_today" in text
    assert "med add" in text


def test_onboarding_asks_about_vitamins_and_offers_courses_after_yes() -> None:
    text = (ROOT / "agents" / "coach-onboarding.md").read_text()
    assert "витамин" in text.lower()
    assert "med add" in text
    assert "supplement add" in text


def test_coach_keeps_red_flags_commands() -> None:
    text = coach_only_text()
    assert "cancel_draft_workout" in text
    assert "uv run coach feel" in text


def test_server_describes_catalog_in_snapshot() -> None:
    text = (ROOT.parent / "src" / "ai_coach" / "mcp_server" / "server.py").read_text()
    assert "catalog (" in text


# --- шаг 22: first_run_today ---


def coach_item(prefix: str) -> str:
    lines = [x for x in coach_only_text().splitlines() if x.startswith(prefix)]
    assert len(lines) == 1
    return lines[0]


def test_coach_8a_uses_first_run_today() -> None:
    assert "first_run_today" in coach_item("8а.")


def test_coach_8a_has_no_meal_plan_today() -> None:
    assert "meal_plan_today" not in coach_item("8а.")


def test_coach_4a_keeps_meal_plan_today_without_first_run_note() -> None:
    item = coach_item("4а.")
    assert "meal_plan_today" in item
    assert "(первый запуск за день)" not in item


def test_coach_4a_has_no_pantry_write_off_offer() -> None:
    item = coach_item("4а.")
    assert "предложи списать" not in item
    assert "Кладовая и рецепты" in item


def test_food_skill_item_5_keeps_pantry_use_after_yes() -> None:
    text = (SKILLS / "coach-food" / "SKILL.md").read_text()
    lines = [x for x in text.splitlines() if x.startswith("5. ")]
    assert len(lines) == 1
    assert "pantry use" in lines[0]
    assert "после «да»" in lines[0]


def test_meal_skill_allows_get_food_and_get_pantry() -> None:
    head = (SKILLS / "coach-meal" / "SKILL.md").read_text().split("---")[1]
    allowed = next(line for line in head.splitlines() if line.startswith("allowed-tools:"))
    assert "mcp__ai-coach__get_food," in allowed
    assert "mcp__ai-coach__get_pantry" in allowed


def test_food_skill_allows_get_pantry() -> None:
    head = (SKILLS / "coach-food" / "SKILL.md").read_text().split("---")[1]
    assert "mcp__ai-coach__get_pantry" in head


# --- П8, партия 2: вынос приёма добавок и правило про курсы (Р15 = 1) ---


def test_nutrition_points_to_intake_file() -> None:
    text = (ROOT / "agents" / "coach-nutrition.md").read_text()
    assert "coach-nutrition/intake.md" in text


def test_intake_file_sends_course_marks_to_pult() -> None:
    text = INTAKE_FILE.read_text()
    assert "блок «Добавки к приёму»" in text
    assert "блок «Курсы»" in text
    assert "get_meds" in text
    assert "uv run coach med take" in text


def test_intake_file_keeps_supplement_rules() -> None:
    text = INTAKE_FILE.read_text()
    assert "uv run coach supplement take" in text
    assert "после «да»" in text
    assert "get_supplement_log" in text


def test_intake_file_is_within_side_limit() -> None:
    assert len(INTAKE_FILE.read_bytes()) <= SIDE_FILE_LIMIT


def test_allow_can_read_intake_file() -> None:
    assert "Bash(cat .claude/agents/coach-nutrition/intake.md)" in ALLOW


def test_morning_texts_have_course_phrase() -> None:
    texts = [(SKILLS / "coach-morning" / "SKILL.md").read_text()]
    texts += [p.read_text() for p in extra_files("coach-morning")]
    assert any(COURSE_PHRASE in text for text in texts)


def test_morning_skill_names_untaken_course() -> None:
    text = (SKILLS / "coach-morning" / "SKILL.md").read_text()
    assert "taken" in text


def test_server_describes_first_run_today_in_snapshot() -> None:
    text = (ROOT.parent / "src" / "ai_coach" / "mcp_server" / "server.py").read_text()
    assert "first_run_today (" in text
