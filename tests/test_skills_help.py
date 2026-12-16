"""Справка тренера (шаг Н14): оглавление, файлы тем, allow, триггер, содержимое тем."""

import json
import re
import sqlite3
from pathlib import Path

import pytest
import typer
from mcp_fakes import tool_names
from text_limits import (
    HELP_INDEX_LIMIT,
    HELP_TOPIC_LIMIT,
    PULT_TODO_LINK_LIMIT,
    SIDE_FILE_LIMIT,
)

from ai_coach import pvt, pvt_remind
from ai_coach.cli import main
from ai_coach.load import deviations, illness, overload, sleep, training, who5
from ai_coach.workload.claude import CLAUDE_COUNTERS
from ai_coach.workload.config import DEMANDS

ROOT = Path(__file__).resolve().parent.parent
CLAUDE = ROOT / ".claude"
AGENTS = CLAUDE / "agents"
HELP = AGENTS / "coach-help.md"
TOPICS = AGENTS / "coach-help"


def topic_files() -> list[Path]:
    return sorted(TOPICS.glob("*.md"))


def topic(name: str) -> str:
    return (TOPICS / name).read_text()


def allow() -> list[str]:
    return json.loads((CLAUDE / "settings.json").read_text())["permissions"]["allow"]


@pytest.mark.parametrize("path", topic_files(), ids=lambda p: p.name)
def test_topic_file_keeps_reserve_below_limit(path: Path) -> None:
    from text_limits import HELP_TOPIC_LIMIT, RESERVE

    assert HELP_TOPIC_LIMIT - len(path.read_bytes()) >= RESERVE, path.name


def test_index_within_limit() -> None:
    assert len(HELP.read_bytes()) <= HELP_INDEX_LIMIT


def test_topic_files_exist() -> None:
    assert topic_files()


def test_topic_files_within_limit_and_not_empty() -> None:
    for path in topic_files():
        size = len(path.read_bytes())
        assert 0 < size <= HELP_TOPIC_LIMIT, path.name


def test_index_mentions_every_topic_file() -> None:
    text = HELP.read_text()
    assert [p.name for p in topic_files() if p.name not in text] == []


def test_index_mentions_no_missing_topic_file() -> None:
    mentioned = set(re.findall(r"coach-help/([\w.-]+\.md)", HELP.read_text()))
    assert mentioned <= {p.name for p in topic_files()}


def test_allow_has_index() -> None:
    assert "Bash(cat .claude/agents/coach-help.md)" in allow()


def test_allow_has_every_topic_file() -> None:
    rules = allow()
    missing = [
        p.name
        for p in topic_files()
        if f"Bash(cat .claude/agents/coach-help/{p.name})" not in rules
    ]
    assert missing == []


def test_coach_points_to_help_with_triggers() -> None:
    text = (AGENTS / "coach.md").read_text()
    assert "coach-help.md" in text
    for trigger in ("справка", "что значит", "что умеешь"):
        assert trigger in text, trigger


def test_wellbeing_topic_has_commands_and_flags() -> None:
    text = topic("wellbeing.md")
    for needle in (
        "coach focus",
        "coach log focus",
        "coach feel",
        "--mood",
        "--stress",
        "get_focus_log",
        "get_wellbeing",
        "04:00",
    ):
        assert needle in text, needle


def test_evening_checkin_section_lives_in_evening_signals_with_flags() -> None:
    text = topic("evening-signals.md")
    assert "Вечерний чек-ин - `тренер вечер`" in text
    for needle in ("--thoughts", "--flow", "--hindrance", "--valuable", "--rest"):
        assert needle in text, needle


def test_wellbeing_topic_points_to_evening_checkin_in_evening_signals() -> None:
    text = topic("wellbeing.md")
    assert "## Вечерний чек-ин" not in text
    assert "--thoughts" not in text
    assert "cat .claude/agents/coach-help/evening-signals.md" in text


def test_wellbeing_topic_has_scale_poles() -> None:
    text = (topic("wellbeing.md") + topic("evening-signals.md")).lower()
    for pole in (
        "рассеян",
        "собран",
        "свеж",
        "выжат",
        "легко",
        "через силу",
        "плохо",
        "отлично",
        "сильный",
        "не думал",
        "всё время",
        "почти не было",
        "весь день",
        "почти ничего",
        "всё ценное",
    ):
        assert pole in text, pole


def test_pult_topic_describes_pult_marks() -> None:
    text = topic("pult-marks.md")
    for needle in ("окно", "сделал", "дозаполн", "истори", "чек-ин"):
        assert needle in text, needle
    for needle in ("coach web", "в сети"):
        assert needle in topic("pult.md"), needle


def test_pult_marks_topic_mentions_screen_fill_button() -> None:
    assert "подставить" in topic("pult-marks.md")


def test_pult_marks_topic_has_the_moved_sections() -> None:
    text = topic("pult-marks.md")
    for needle in ("Окно пункта", "Куда пишется", "Красное и дозаполнение"):
        assert needle in text, needle


def test_pult_topic_has_no_moved_sections_and_one_link_to_marks() -> None:
    text = topic("pult.md")
    for needle in ("Окно пункта:", "Куда пишется:", "Красное и дозаполнение:"):
        assert needle not in text, needle
    lines = [ln for ln in text.splitlines() if "pult-marks.md" in ln]
    assert len(lines) == 1
    assert "cat .claude/agents/coach-help/pult-marks.md" in lines[0]


def test_help_index_mentions_pult_marks_overload_deviations() -> None:
    text = HELP.read_text(encoding="utf-8")
    for name in ("pult-marks.md", "overload.md", "deviations.md"):
        assert f"coach-help/{name}" in text or f"`{name}`" in text, name


def test_pult_topic_points_pult_windows_to_food_and_training() -> None:
    text = topic("pult.md")
    assert "Еда - окно в `food-pult.md`, тренировка - `training.md`" in text
    assert "тренировок в окнах пока нет" not in text


def test_coach_help_index_mentions_pult_food_and_training() -> None:
    text = (ROOT / ".claude" / "agents" / "coach-help.md").read_text(encoding="utf-8")
    assert "еда и тренировки" in text


def test_pult_topic_has_the_sections_of_the_pult() -> None:
    text = topic("pult.md")
    for heading in ("Еда: кладовая и КБЖУ", "Шапка", "Состояние"):
        assert heading in text, heading


def test_pult_scale_topic_exists_and_holds_the_moved_section() -> None:
    assert (TOPICS / "pult-scale.md").is_file()
    assert "Шкала и правка плана" in topic("pult-scale.md")


def test_pult_topic_has_no_scale_section_and_one_link_to_scale() -> None:
    text = topic("pult.md")
    assert "## Шкала и правка плана" not in text
    lines = [ln for ln in text.splitlines() if "pult-scale.md" in ln]
    assert len(lines) == 1
    assert "cat .claude/agents/coach-help/pult-scale.md" in lines[0]


def test_pult_scale_topic_says_without_form_row() -> None:
    assert "без формы" in topic("pult-scale.md")


def test_forms_topic_lists_focus_and_meal_kinds() -> None:
    lines = [ln for ln in topic("forms.md").splitlines() if "задача, фокус, отдых, еда" in ln]
    assert len(lines) >= 1


def test_forms_topic_mentions_forms_block_and_archive() -> None:
    text = topic("forms.md")
    assert "блок «Формы»" in text
    assert "«Состояние»" in text
    assert "«Снять»" in text


def test_pult_todo_calendar_paragraph_mentions_without_form() -> None:
    lines = [ln for ln in topic("pult-todo.md").splitlines() if "«в календарь»" in ln]
    assert lines
    assert "без формы" in lines[0]


def test_allow_has_pult_scale_file() -> None:
    assert "Bash(cat .claude/agents/coach-help/pult-scale.md)" in allow()


def test_pult_topic_describes_state_signals_and_charts() -> None:
    text = topic("pult-state.md").lower()
    for needle in ("сигнал", "график", "короткая ночь", "долг сна", "пульс покоя", "готовность"):
        assert needle in text, needle


def test_pult_state_topic_has_the_moved_section() -> None:
    text = topic("pult-state.md")
    for needle in ("Состояние", "сигналов нет", "Пять графиков"):
        assert needle in text, needle


def test_pult_topic_has_no_state_section_and_one_link_to_state() -> None:
    text = topic("pult.md")
    for needle in ("## Состояние", "сигналов нет", "Пять графиков"):
        assert needle not in text, needle
    lines = [ln for ln in text.splitlines() if "pult-state.md" in ln]
    assert len(lines) == 1
    assert "cat .claude/agents/coach-help/pult-state.md" in lines[0]


def test_food_pult_topic_has_the_moved_section() -> None:
    text = topic("food-pult.md")
    for needle in ("Съел вариант", "Добавки к приёму"):
        assert needle in text, needle


def test_food_topic_has_no_pult_section_and_one_link_to_it() -> None:
    text = topic("food.md")
    for needle in ("## Еда в пульте", "Съел вариант", "Добавки к приёму"):
        assert needle not in text, needle
    lines = [ln for ln in text.splitlines() if "food-pult.md" in ln]
    assert len(lines) == 1
    assert "cat .claude/agents/coach-help/food-pult.md" in lines[0]


def test_pult_topic_names_food_pult_topic_for_food_window() -> None:
    assert "food-pult.md" in topic("pult.md")


def test_pult_topic_says_event_note_is_shown_under_the_item() -> None:
    assert "заметк" in topic("pult.md")


def test_pult_topic_describes_weather_lines() -> None:
    assert "погода" in topic("pult.md").lower()


def test_pult_topic_names_weather_service_in_caution() -> None:
    lines = [ln for ln in topic("pult.md").splitlines() if ln.startswith("- Осторожно")]
    assert len(lines) == 1
    assert "Open-Meteo" in lines[0]


def test_pult_topic_describes_weight_and_sync_button() -> None:
    text = topic("pult.md")
    for needle in ("вес", "обновить", "coach sync"):
        assert needle in text, needle


def test_day_plan_topic_points_pult_to_pult_md() -> None:
    text = topic("day-plan.md")
    assert "pult.md" in text
    assert "## Пульт: план дня в браузере" not in text
    assert "Правки плана в пульте пока нет" not in text


def test_help_index_mentions_pult_topic_and_state() -> None:
    text = HELP.read_text(encoding="utf-8")
    assert "`pult.md`" in text
    assert "правка плана, кладовая, состояние" in text


def test_pult_todo_topic_describes_todo_card() -> None:
    text = topic("pult-todo.md")
    needles = ("Туду", "coach todo list --all", "coach todo reopen", "отбросить", "в календарь")
    for needle in needles:
        assert needle in text, needle


def test_pult_todo_topic_describes_foreign_meetings() -> None:
    text = topic("pult-todo.md")
    for needle in ("точно удалить", "только этот день", "только просмотр", "пароля"):
        assert needle in text, needle


def test_pult_topic_links_pult_todo_within_limit() -> None:
    lines = [ln for ln in topic("pult.md").splitlines() if "pult-todo.md" in ln]
    assert len(lines) == 1
    assert len(lines[0].encode()) <= PULT_TODO_LINK_LIMIT


def test_help_index_mentions_pult_todo_topic() -> None:
    assert "`pult-todo.md`" in HELP.read_text(encoding="utf-8")


def test_help_index_names_coach_report() -> None:
    assert "`coach report`" in HELP.read_text(encoding="utf-8")


def test_start_topic_describes_report_commands() -> None:
    text = topic("start.md")
    assert all(f"coach report {sub}" in text for sub in ("add", "list", "done"))


def test_todo_topic_points_to_pult_todo() -> None:
    assert "pult-todo.md" in topic("todo.md")


def test_calendar_topic_points_foreign_edits_to_pult_todo() -> None:
    assert "pult-todo.md" in topic("calendar.md")


def test_training_topic_describes_pult_window() -> None:
    text = topic("training.md")
    for needle in ("пульт", "Сделал", "зон", "coach sync"):
        assert needle in text, needle


def test_wellbeing_topic_names_fatigue_and_irritability() -> None:
    text = topic("wellbeing.md")
    for needle in (
        "--fatigue",
        "--irritability",
        "1 - спокоен, 5 - всё бесит",
        "1 - свеж, 5 - выжат",
    ):
        assert needle in text, needle


def test_pult_marks_topic_names_new_evening_scales() -> None:
    text = topic("pult-marks.md")
    assert "усталость, часы работы" in text
    assert "стресс и раздражительность обязательны" in text


def test_pult_marks_scale_poles_match_wellbeing_topic() -> None:
    model = ROOT / "src" / "ai_coach" / "web" / "static" / "marks-model.js"
    script = model.read_text(encoding="utf-8")
    poles = re.findall(r'low: "([^"]+)", high: "([^"]+)"', script)
    assert len(poles) == 10
    text = topic("wellbeing.md") + topic("evening-signals.md")
    for low, high in poles:
        assert f"1 - {low}, 5 - {high}" in text, (low, high)


def test_deviations_topic_thresholds_match_deviations() -> None:
    text = topic("deviations.md")
    for needle in (
        f"самочувствие {deviations.WELLBEING_MAX} и ниже",
        f"настроение {deviations.MOOD_MAX} и ниже",
        f"стресс {deviations.STRESS_MIN} и выше",
        f"readiness ниже {deviations.READINESS_MIN}",
        *(f"{status}" for status in deviations.BAD_HRV_STATUSES),
        f"ATL минус CTL больше {deviations.ATL_OVER_CTL_MAX}",
        f"сон меньше {deviations.SLEEP_MIN_HOURS} часов",
    ):
        assert needle in text, needle


def test_evening_signals_topic_thresholds_match_deviations() -> None:
    text = topic("evening-signals.md")
    for needle in (
        f"усталость {deviations.FATIGUE_MIN} и выше",
        f"раздражительность {deviations.IRRITABILITY_MIN} и выше",
    ):
        assert needle in text, needle


def test_evening_signals_topic_tells_about_yesterday_evening_in_the_morning() -> None:
    text = topic("evening-signals.md")
    assert "вчера вечером" in text
    assert "довод в пересчёте" in text


def test_evening_signals_topic_asks_about_illness() -> None:
    assert "не заболеваете ли" in topic("evening-signals.md")


def test_wellbeing_topic_links_evening_signals_topic() -> None:
    text = topic("wellbeing.md")
    assert "cat .claude/agents/coach-help/evening-signals.md" in text
    assert "усталость и раздражительность берутся последние заданные" in text


def test_help_index_names_evening_signals_topic() -> None:
    assert "evening-signals.md" in HELP.read_text()


def test_evening_signals_topic_is_within_limit() -> None:
    assert len((TOPICS / "evening-signals.md").read_bytes()) <= HELP_TOPIC_LIMIT


def test_wellbeing_topic_tells_evening_checkin_from_2200() -> None:
    text = topic("evening-signals.md")
    assert "не раньше 22:00 - командой (до 04:00 - за вчера) или анкетой вечера пульта" in text
    assert "запись раньше 22:00 - нет" in text


def test_wellbeing_topic_has_no_old_repeat_phrase() -> None:
    assert "Уже сделанный сегодня чек-ин заново не повторяется" not in topic("wellbeing.md")


def test_pult_marks_topic_tells_recorded_hours_line() -> None:
    text = topic("pult-marks.md")
    assert "записано: работа N ч · хобби M ч · отдых K ч" in text


def test_pult_marks_topic_names_required_scales() -> None:
    text = topic("pult-marks.md")
    assert (
        "В анкете вечера самочувствие, настроение, стресс и раздражительность обязательны, "
        "остальное по желанию (усталость, часы работы, хобби, отдыха, мысли о работе, погружение, "
        "помехи, ценность;"
    ) in text
    assert "у обязательной - нет" in text


def test_pult_marks_topic_has_no_old_required_phrases() -> None:
    text = topic("pult-marks.md")
    assert "самочувствие, настроение и стресс обязательны" not in text
    assert "самочувствие обязательно, остальное" not in text
    assert "у самочувствия - нет" not in text


def test_pult_marks_topic_tells_when_evening_survey_closes_the_evening() -> None:
    text = topic("pult-marks.md")
    assert "считается вечерним чек-ином, если записана не раньше 22:00" in text
    assert (
        "Записанная раньше вечер не закрывает, но свой пункт гасит: пункт с анкетой вечера "
        "красный, пока нет ни его анкеты, ни вечернего чек-ина."
    ) in text


def test_pult_marks_topic_has_no_old_checkin_phrases() -> None:
    text = topic("pult-marks.md")
    assert "считается вечерним чек-ином: скил вечера" not in text
    assert "остаётся красным" not in text


def weekly_review_lines() -> list[str]:
    section = topic("workload.md").split("## Недельный обзор", 1)[1].split("\n## ", 1)[0]
    return section.splitlines()


def test_workload_weekly_review_lists_fatigue_and_irritability_after_stress() -> None:
    line = next(ln for ln in weekly_review_lines() if ln.startswith("- Что это"))
    assert "стресс, усталость, раздражительность" in line


def test_workload_weekly_review_result_names_burnout_with_fatigue_and_irritability() -> None:
    line = next(ln for ln in weekly_review_lines() if ln.startswith("- Что получу"))
    assert "ход к выгоранию" in line
    assert "усталост" in line
    assert "раздражительност" in line


def test_workload_weekly_review_names_irritation_mean_difference() -> None:
    # Н57е
    line = next(ln for ln in weekly_review_lines() if "раздражение" in ln and "до и после" in ln)
    assert "средн" in line
    assert "практик" in line


def test_workload_topic_stays_within_limit() -> None:
    assert len((TOPICS / "workload.md").read_bytes()) <= HELP_TOPIC_LIMIT


def test_deviations_topic_keeps_first_day_of_symptoms_in_weakness_line() -> None:
    assert "строка о сне и первом дне симптомов" in topic("deviations.md")


def test_deviations_topic_points_scales_to_wellbeing_topic() -> None:
    text = topic("deviations.md")
    assert "wellbeing.md" in text
    assert "кодом не ищутся" in text


def test_pult_topic_describes_yesterday_evening_rows() -> None:
    text = topic("pult-state.md")
    assert "вчера вечером" in text
    assert "усталость" in text
    assert "раздражительность" in text


def test_deviations_topic_lists_every_symptom_word() -> None:
    text = topic("deviations.md")
    words = set(dict(deviations.SYMPTOMS).values())
    assert len(words) == 12
    for word in words:
        assert word in text, word


def test_deviations_topic_says_poor_is_not_a_deviation() -> None:
    text = topic("deviations.md")
    sentences = [s for s in re.split(r"[.;\n]", text) if "POOR" in s]
    assert sentences
    assert any("не счита" in s for s in sentences)


def test_deviations_topic_says_unbalanced_above_corridor_is_not_a_deviation() -> None:
    assert "UNBALANCED выше коридора" in topic("deviations.md")


@pytest.mark.parametrize("name", ["sleep_debt_ref", "ref_debt_7_h", "ref_debt_14_h", "против 7 ч"])
def test_sleep_topic_names_second_debt_line(name: str) -> None:
    assert name in topic("sleep.md")


def test_sleep_topic_says_unbalanced_above_corridor_is_not_bad_for_hrv_streak() -> None:
    lines = [ln for ln in topic("sleep.md").splitlines() if "`hrv_streak`" in ln]
    assert any("UNBALANCED" in ln and "выше коридора" in ln for ln in lines)


def test_sleep_topic_debt_what_i_get_names_ref_fields_and_three_signals() -> None:
    section = topic("sleep.md").split("## Долг сна", 1)[1].split("\n## ", 1)[0]
    lines = [ln for ln in section.splitlines() if ln.startswith("- Что получу:")]
    assert len(lines) == 1
    for needle in (
        "ref_debt_7_h",
        "ref_debt_14_h",
        "сигналы `short_night`, `sleep_debt` и `sleep_debt_ref`",
    ):
        assert needle in lines[0], needle


def test_wellbeing_role_names_ref_debt_signal() -> None:
    text = (AGENTS / "coach-wellbeing.md").read_text(encoding="utf-8")
    assert "sleep_debt_ref" in text


def test_deviations_topic_names_fever_and_its_limit() -> None:
    text = topic("deviations.md")
    assert "fever" in text
    assert f"{deviations.FEVER_FROM:g}".replace(".", ",") in text.replace(".", ",")


def test_deviations_topic_says_abbreviation_is_not_read_and_names_both_ways() -> None:
    text = topic("deviations.md")
    lines = [ln for ln in text.splitlines() if "темп." in ln]
    assert lines
    line = lines[0]
    assert "не читает" in line
    assert "температура" in line
    assert "форм" in line


def negation_words_missing(line: str) -> list[str]:
    def norm(value: str) -> str:
        return value.lower().replace("ё", "е")

    wanted = [" ".join(p) for p in (*deviations.NEGATIONS_BEFORE, *deviations.NEGATIONS_AFTER)]
    return [phrase for phrase in wanted if norm(phrase) not in norm(line)]


def test_deviations_topic_negation_line_has_every_negation_word() -> None:
    lines = [ln for ln in topic("deviations.md").splitlines() if "Отрицания" in ln]
    assert len(lines) == 1
    assert negation_words_missing(lines[0]) == []


def test_negation_check_notices_a_missing_word() -> None:
    lines = [ln for ln in topic("deviations.md").splitlines() if "Отрицания" in ln]
    assert negation_words_missing(lines[0].replace("не болит", "")) == ["не болит"]


def test_deviations_topic_no_longer_says_negations_are_not_parsed() -> None:
    assert "Отрицания код не разбирает" not in topic("deviations.md")


def below_section() -> str:
    text = topic("deviations.md")
    heads = [m for m in re.finditer(r"^#+ .*Ниже своей нормы.*$", text, re.MULTILINE)]
    assert len(heads) == 1
    rest = text[heads[0].end() :]
    nxt = re.search(r"^#", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def test_deviations_topic_below_norm_constants_match_deviations() -> None:
    section = below_section()
    for needle in (
        f"на {deviations.BELOW_DROP} и больше ниже",
        f"за {deviations.BELOW_DAYS} предыдущих дней",
        f"нужно {deviations.BELOW_MIN_DAYS} дней",
        "wellbeing_below",
        "mood_below",
    ):
        assert needle in section, needle


def test_deviations_topic_below_norm_says_trainer_offers_to_drop_intensity() -> None:
    assert "снять интенсивное" in below_section()


def test_deviations_topic_new_section_headings_name_get_deviations() -> None:
    text = topic("deviations.md")
    for title in ("Симптомы в самочувствии", "Ниже своей нормы"):
        heads = re.findall(rf"^#+ .*{title}.*$", text, re.MULTILINE)
        assert len(heads) == 1, title
        assert "`get_deviations`" in heads[0], title


def test_deviations_topic_below_norm_checked_note_is_in_what_is_it_item() -> None:
    lines = [ln for ln in below_section().splitlines() if "Порог проверен" in ln]
    assert len(lines) == 1
    assert lines[0].startswith("- Что это:")
    assert "на данных 2026-10-12…11-17" in lines[0]


def test_sleep_topic_debt_section_says_thresholds_checked_on_data() -> None:
    text = topic("sleep.md")
    section = text.split("## Долг сна", 1)[1].split("\n## ", 1)[0]
    assert "проверены на данных 2026-10-12…11-17" in section
    assert "догадка" not in section


def test_guess_word_is_gone_from_load_docs_and_help_except_known_lines() -> None:
    paths = [
        *sorted((ROOT / "src" / "ai_coach" / "load").glob("*.py")),
        ROOT / "docs" / "architecture.md",
        ROOT / "README.md",
        *sorted(AGENTS.rglob("*.md")),
    ]
    found = sorted(
        f"{path.relative_to(ROOT)}"
        for path in paths
        for line in path.read_text(encoding="utf-8").splitlines()
        if "догадк" in line.lower()
    )
    assert found == ["src/ai_coach/load/stress.py"]


def test_architecture_total_load_weights_end_with_grooming_weight() -> None:
    text = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.lstrip().startswith("с весами 0.05 / 1.0")]
    assert len(lines) == 1
    assert f"/ {overload.W_GROOMING} (" in lines[0]


def test_deviations_topic_thresholds_line_does_not_point_to_sleep() -> None:
    lines = [ln for ln in topic("deviations.md").splitlines() if "Пороги" in ln]
    assert lines
    assert all("sleep.md" not in ln for ln in lines)


def test_sleep_topic_keeps_one_link_to_deviations() -> None:
    text = topic("sleep.md")
    assert "Симптомы в самочувствии" not in text
    assert "Ниже своей нормы" not in text
    lines = [ln for ln in text.splitlines() if "deviations.md" in ln]
    assert len(lines) == 1
    assert "cat .claude/agents/coach-help/deviations.md" in lines[0]


def test_index_names_symptoms_with_deviations_not_with_sleep() -> None:
    lines = HELP.read_text().splitlines()
    sleep_lines = [ln for ln in lines if "`sleep.md`" in ln]
    dev_lines = [ln for ln in lines if "deviations.md" in ln]
    assert sleep_lines
    assert dev_lines
    assert all("симптомы в тексте" not in ln for ln in sleep_lines)
    assert any("симптомы" in ln for ln in dev_lines)
    assert all("симптомы в тексте" not in ln for ln in dev_lines)


def test_pvt_topic_has_commands_and_flags() -> None:
    text = topic("pvt.md")
    for needle in ("coach pvt", "coach log pvt", "get_pvt_log", "04:00", "Esc"):
        assert needle in text, needle
    for label, word in pvt.DEVICES.items():
        assert f"`{label}`" in text, label
        assert word in text, word


def test_pvt_topic_has_wake_command() -> None:
    text = topic("pvt.md")
    assert "coach wake" in text
    assert "--at" in text


def test_pvt_topic_has_intake_link() -> None:
    text = topic("pvt.md")
    assert "после приёма" in text
    assert "связывается с приёмом" in text


def test_coach_role_has_wake_command() -> None:
    assert "coach wake" in (AGENTS / "coach.md").read_text()


def test_pvt_topic_thresholds_match_constants() -> None:
    text = topic("pvt.md")
    for needle in (
        f"{pvt.DURATION_S // 60} минуты",
        f"{pvt.ISI_MIN_MS // 1000}-{pvt.ISI_MAX_MS // 1000} с",
        f"дольше {pvt.LAPSE_MS} мс",
        f"быстрее {pvt.FALSE_START_MS} мс",
        f"нет ответа {pvt.NO_RESPONSE_MS // 1000} с",
        f"{round(pvt.SLOW_SHARE * 100)} %",
    ):
        assert needle in text, needle


def test_sleep_topic_has_fields() -> None:
    text = topic("sleep.md")
    for needle in (
        "get_sleep",
        "debt_7_h",
        "debt_14_h",
        "awake_h",
        "caution_from",
        "short_night",
        "nap_h",
    ):
        assert needle in text, needle


def test_sleep_topic_names_efficiency_field() -> None:
    assert "efficiency" in topic("sleep.md")


def test_sleep_topic_thresholds_match_constants() -> None:
    text = topic("sleep.md")
    for needle in (
        f"{sleep.NORM_DAYS} дней",
        f"{sleep.NORM_MIN_NIGHTS} ночей",
        f"{sleep.SHORT_NIGHT_H:g} ч",
        f"{sleep.AWAKE_LIMIT_H} ч от подъёма",
        f"{sleep.DEBT_7_H:g}",
        f"{sleep.DEBT_14_H:g}",
    ):
        assert needle in text, needle


def test_sleep_topic_describes_illness_tool() -> None:
    text = topic("sleep.md")
    for needle in (
        "get_illness",
        "illness_risk",
        "rhr_high_from",
        "hrv_low_from",
        "streak",
        "confounders",
        "trained_yesterday",
        f"{illness.MIN_BASELINE_DAYS} дней",
        f"{illness.BASELINE_DAYS} дней",
        f"{illness.CENTER_DAYS} дней",
        f"{illness.STREAK_DAYS} дня подряд",
    ):
        assert needle in text, needle


def illness_section() -> str:
    return topic("sleep.md").split("## Возможно, заболеваешь", 1)[1].split("\n## ", 1)[0]


def test_sleep_topic_illness_corridor_width_matches_constant() -> None:
    swc = f"{illness.SWC_K:g}".replace(".", ",")
    assert f"± {swc} разброса" in illness_section()


def test_sleep_topic_illness_day_is_out_when_rhr_high_or_hrv_low() -> None:
    section = illness_section()
    assert "выше или HRV ниже" in section
    assert "выше и HRV ниже" not in section


def test_sleep_topic_illness_names_first_day_signal() -> None:
    section = illness_section()
    assert "corridor_out" in section
    assert "пульс или HRV вне нормы" in section


def test_sleep_topic_illness_thresholds_checked_on_data() -> None:
    section = illness_section()
    assert "пороги проверены на данных 2026-10-12…11-17" in section
    assert "догадка" not in section


def return_topic() -> str:
    return topic("illness-return.md")


def test_sleep_topic_illness_names_episode() -> None:
    assert "`episode`" in illness_section()


def test_illness_return_topic_names_phase_signals() -> None:
    text = return_topic()
    for needle in ("`illness_rest`", "`illness_return`", "`illness_light`"):
        assert needle in text, needle


def test_illness_return_topic_names_every_reason_code() -> None:
    text = return_topic()
    for code in ("no_record", "no_night", "corridor", "skin_temp", "respiration", "spo2"):
        assert f"`{code}`" in text, code


def test_illness_return_topic_rest_days_match_constants() -> None:
    from ai_coach.load.episode import REST_DAYS

    assert f"{REST_DAYS} чистых дня" in return_topic()


def test_illness_return_topic_rest_ceiling_matches_constant() -> None:
    from ai_coach.load.episode import REST_MAX_DAYS

    assert f"потолок покоя {REST_MAX_DAYS} дня" in return_topic()


def test_illness_return_topic_return_days_match_constant() -> None:
    from ai_coach.load.episode import RETURN_DAYS

    lines = [ln for ln in return_topic().splitlines() if "возврат" in ln]
    assert any(f"{RETURN_DAYS} дней" in ln for ln in lines)


def test_illness_return_topic_covid_days_match_constants() -> None:
    from ai_coach.load.covid import COVID_LIGHT_DAYS, COVID_REST_DAYS

    text = return_topic()
    rest_lines = [ln for ln in text.splitlines() if "покой после COVID" in ln]
    light_lines = [ln for ln in text.splitlines() if "лёгк" in ln]
    assert f"не раньше {COVID_REST_DAYS + 1}-го дня" in text
    assert any(f"из {COVID_REST_DAYS}" in ln for ln in rest_lines)
    assert any(f"{COVID_LIGHT_DAYS} дней" in ln for ln in light_lines)


def test_illness_return_topic_covid_return_and_normal_plan_days_say_illness_day() -> None:
    from ai_coach.load.covid import COVID_REST_DAYS
    from ai_coach.load.episode import RETURN_DAYS

    text = return_topic()
    assert f"не раньше {COVID_REST_DAYS + 1}-го дня болезни" in text
    assert f"не раньше {COVID_REST_DAYS + RETURN_DAYS + 1}-го дня болезни" in text


def test_illness_return_topic_reminder_line_is_verbatim() -> None:
    from ai_coach.load.covid import COVID_LIGHT_DAYS

    phrase = (
        "если тест на COVID положительный — скажи: отмечу, "
        f"будет {COVID_LIGHT_DAYS} дней лёгкого режима"
    )
    assert phrase in return_topic()


def test_illness_return_topic_zones_belong_to_light_mode() -> None:
    lines = [ln for ln in return_topic().splitlines() if "зоны 1-2" in ln]
    assert lines
    assert all("в лёгком режиме" in ln for ln in lines)


def test_illness_return_topic_names_covid_command_and_undo() -> None:
    text = return_topic()
    assert "coach covid" in text
    assert "coach covid --undo" in text
    assert "--date" in text


def test_illness_return_topic_names_three_pult_rows() -> None:
    text = return_topic()
    for row in ("покой после COVID", "возврат после COVID", "лёгкий режим при COVID"):
        assert row in text, row


def test_illness_return_topic_says_when_coach_asks_and_reminds() -> None:
    text = return_topic()
    assert "тест на COVID" in text
    assert "до 5-го дня" in text
    assert "напомин" in text
    assert "лёгк" in text


def test_illness_return_topic_names_covid_keys() -> None:
    text = return_topic()
    for needle in ("`covid`", "`series_day`", "`light`"):
        assert needle in text, needle


def test_sleep_topic_links_illness_return_topic() -> None:
    assert "coach-help/illness-return.md" in topic("sleep.md")


def test_sleep_topic_has_no_rest_and_return_paragraph() -> None:
    assert "потолок покоя" not in topic("sleep.md")


def test_sleep_topic_phase_list_has_light() -> None:
    lines = [ln for ln in illness_section().splitlines() if "`phase`" in ln]
    assert any("`light`" in ln for ln in lines)


def test_illness_return_topic_is_in_index() -> None:
    assert "illness-return.md" in HELP.read_text()


def test_covid_command_is_allowed() -> None:
    assert "Bash(uv run coach covid:*)" in allow()


def test_sleep_topic_illness_names_hrv_streak_with_days_from_constant() -> None:
    from ai_coach.load.episode import HRV_STREAK_DAYS

    lines = [ln for ln in illness_section().splitlines() if "`hrv_streak`" in ln]
    assert any(f"{HRV_STREAK_DAYS} дня подряд" in ln for ln in lines)


def test_sleep_topic_illness_names_vitals() -> None:
    assert "`vitals`" in illness_section()


def test_illness_return_topic_spo2_limit_matches_constant() -> None:
    from ai_coach.load.episode import SPO2_MIN

    assert f"не ниже {SPO2_MIN}" in return_topic()


def test_sleep_topic_illness_says_metric_without_value_is_not_checked() -> None:
    assert "не проверяется" in illness_section()


def test_pult_topic_state_tab_shows_rest_row_with_reason() -> None:
    text = topic("pult-state.md")
    assert "покой после болезни · день 1 из 2 — нет записи" in text


def test_pult_topic_says_tail_after_dash_is_reason_day_not_counted() -> None:
    lines = [ln for ln in topic("pult-state.md").splitlines() if "покой после болезни" in ln]
    assert lines
    assert any("причин" in ln and "не засчитан" in ln for ln in lines)


def test_wellbeing_role_names_first_day_signal() -> None:
    text = (AGENTS / "coach-wellbeing.md").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if "corridor_out" in ln]
    assert lines
    assert any("план дня и тренировок не трогай" in ln and "симптом" in ln for ln in lines)


def test_sleep_topic_illness_what_i_get_names_both_signals() -> None:
    lines = [ln for ln in illness_section().splitlines() if ln.startswith("- Что получу:")]
    assert len(lines) == 1
    assert "`illness_risk`" in lines[0]
    assert "`corridor_out`" in lines[0]


def test_readme_illness_line_ties_reaction_to_risk_and_corridor_out_changes_nothing() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if ln.startswith("- Возможно, заболеваешь:")]
    assert len(lines) == 1
    assert "При `illness_risk`" in lines[0]
    assert "не меняет" in lines[0].split("`corridor_out`", 1)[1]


def test_sleep_topic_illness_trainer_line_says_corridor_out_changes_nothing() -> None:
    lines = [ln for ln in illness_section().splitlines() if "При `corridor_out`" in ln]
    assert len(lines) == 1
    assert "не меняет" in lines[0]


def test_help_index_lists_illness_tool() -> None:
    assert "get_illness" in HELP.read_text()


def test_who5_topic_has_commands_and_fields() -> None:
    text = topic("who5.md")
    for needle in ("coach who5", "coach log who5", "get_who5", "who5.due", "04:00"):
        assert needle in text, needle


def test_who5_topic_has_items_and_scale() -> None:
    text = topic("who5.md")
    for needle in (
        "бодрой",
        "спокойной",
        "активной",
        "просыпаюсь",
        "интерес",
        "всё время",
        "большую часть времени",
        "более половины времени",
        "менее половины времени",
        "некоторое время",
        "никогда",
    ):
        assert needle in text, needle


def test_who5_topic_thresholds_match_constants() -> None:
    text = topic("who5.md")
    for needle in (
        f"{who5.LOW_SCORE} и ниже",
        f"{who5.REDUCED_SCORE} и ниже",
        f"{who5.DROP_POINTS} баллов",
        f"{who5.PERIOD_DAYS} дней",
        "Topp и др., 2015",
    ):
        assert needle in text, needle


def test_help_index_lists_who5() -> None:
    text = HELP.read_text()
    for needle in ("who5.md", "coach who5", "get_who5"):
        assert needle in text, needle


def test_claude_topic_is_renamed_to_claude_code() -> None:
    assert not any(p.name.lower() == "claude.md" for p in topic_files())
    assert (TOPICS / "claude-code.md").is_file()
    assert "claude-code.md" in HELP.read_text()
    assert "Bash(cat .claude/agents/coach-help/claude-code.md)" in allow()


def test_claude_topic_has_commands_and_fields() -> None:
    text = topic("claude-code.md")
    needles = ("coach sync", "uv run coach claude", "--days", "04:00", "30 дней")
    for needle in (*needles, *CLAUDE_COUNTERS):
        assert needle in text, needle


def test_claude_topic_describes_mcp_access() -> None:
    text = topic("claude-code.md")
    for needle in ("get_workload", "events=true", "claude_repos_names", "`claude`"):
        assert needle in text, needle


def test_claude_topic_says_what_is_not_counted() -> None:
    text = topic("claude-code.md")
    for needle in ("субагент", "коммит", "не попадают"):
        assert needle in text, needle


def test_help_index_lists_claude() -> None:
    assert "claude-code.md" in HELP.read_text()


def test_pvt_topic_has_metric_poles() -> None:
    text = topic("pvt.md")
    for pole in ("медленные 10 %", "скорость", "больше - быстрее"):
        assert pole in text, pole


def test_calendar_topic_points_pvt_reminder_to_jarvis() -> None:
    text = topic("calendar.md")
    assert "09:30" not in text
    assert "Джарвис" in text
    assert "pvt.md" in text


def test_pvt_topic_reminder_matches_constants() -> None:
    text = topic("pvt.md")
    for needle in (
        f"{pvt_remind.WAKE_FIRST_MIN} минут после подъёма",
        f"повтор через {pvt_remind.WAKE_SECOND_MIN} минут",
        "уведомления Джарвиса",
        "через N минут после отметки приёма",
    ):
        assert needle in text, needle


def test_training_topic_load_numbers_match_training() -> None:
    text = topic("training.md")
    for needle in (
        f"примерно {training.CTL_DAYS} дня",
        f"примерно {training.ATL_DAYS} дней",
        f"Силовая - {training.STRENGTH_TSS_PER_HOUR} в час",
        f"больше {deviations.ATL_OVER_CTL_MAX}",
    ):
        assert needle in text, needle


def test_start_topic() -> None:
    text = topic("start.md")
    for needle in ("тренер", "тренер вечер", "coach sync", "coach login"):
        assert needle in text, needle


def test_start_topic_names_weather_in_sync_result() -> None:
    lines = [ln for ln in topic("start.md").splitlines() if ln.startswith("- Что получу")]
    assert any("погод" in ln and "нагрузк" in ln for ln in lines)


def test_weather_topic_has_needles() -> None:
    text = topic("weather.md")
    for needle in (
        "погода",
        "Open-Meteo",
        "get_weather",
        "геолокаци",
        "history",
        "observed_at",
        "hourly",
        "архив",
        "[weather]",
        "терминал",
    ):
        assert needle in text, needle


def test_weather_topic_place_unknown_line_names_ten_seconds() -> None:
    lines = [ln for ln in topic("weather.md").splitlines() if "место не определено" in ln]
    assert any("10 секунд" in ln for ln in lines)


def test_weather_topic_storm_paragraph_has_needles() -> None:
    text = topic("weather.md")
    for needle in ("Kp", "NOAA"):
        assert needle in text, needle


def test_weather_topic_signal_paragraph_has_needles() -> None:
    text = topic("weather.md")
    for needle in ("сигнал", "план не", "порог", "не проверен", "прогрев", "4 гПа"):
        assert needle in text, needle
    assert re.search(r"10\s?°", text)


def test_pult_topic_state_section_names_weather_signal_lines() -> None:
    text = topic("pult-state.md")
    assert "перепад давления" in text
    assert "перепад температуры" in text


def test_pult_topic_state_section_names_jetlag_line() -> None:
    assert "джетлаг · день 2 из 5" in topic("pult-state.md")


def test_help_index_names_weather_tool_and_topic() -> None:
    text = HELP.read_text()
    assert "get_weather" in text
    assert "weather.md" in text


def test_training_topic() -> None:
    text = topic("training.md")
    for needle in ("coach approve", "coach push", "coach cancel", "coach link", "CTL", "ATL"):
        assert needle in text, needle


def test_workload_topic() -> None:
    text = topic("workload.md")
    for needle in (
        "coach screen",
        "coach review done",
        "workload.toml",
        "challenge",
        "hindrance",
        "screen_challenge_hours",
        "screen_hindrance_hours",
        "coach screen --days",
        "предложи разметку",
    ):
        assert needle in text, needle


def test_overload_topic_names_every_signal() -> None:
    text = topic("overload.md")
    signals = ("total_streak", "evening_streak", "weekend_work", "recovery_drop", "todo_growth")
    for needle in signals:
        assert needle in text, needle


def test_overload_topic_evening_signal_has_work_min_and_source() -> None:
    text = topic("overload.md")
    assert overload.EVENING_WORK_MIN == 1.0  # «часа» в тексте - от этой константы
    assert overload.EVENING_STREAK_DAYS == 3  # «три» в тексте - от этой константы
    assert "не меньше часа работы после 19:00 три вечера подряд (экран, без него календарь)" in text


def test_workload_topic_screen_line_names_work_evening() -> None:
    assert "работа вечером" in topic("workload.md")


def test_workload_topic_describes_calendar_demand() -> None:
    text = topic("workload.md")
    for needle in (
        "[calendar.demand]",
        "challenge_hours",
        "hindrance_hours",
        "coach sync --days 30",
    ):
        assert needle in text, needle


def test_workload_topic_names_every_demand_key() -> None:
    text = topic("workload.md")
    for key in DEMANDS:
        assert key in text, key


def num(value: float) -> str:
    """Число как в русском тексте: 0.05 -> «0,05», 10.0 -> «10»."""
    return f"{value:g}".replace(".", ",")


def test_overload_topic_total_formula_matches_overload_weights() -> None:
    text = topic("overload.md")
    for needle in (
        f"TSS × {num(overload.W_TSS)}",
        f"часы хобби × {num(overload.W_HOBBY)}",
        f"после 19:00 × {num(overload.W_EVENING)}",
        f"работа × {num(overload.W_WEEKEND)}",
        f"туду × {num(overload.W_TODO)}",
        f"груминг × {num(overload.W_GROOMING)}",
    ):
        assert needle in text, needle
    assert overload.W_WORK == 1.0  # «часы работы» без множителя


def test_overload_topic_signal_thresholds_match_overload() -> None:
    text = topic("overload.md")
    days = {3: "три"}
    for needle in (
        f"не меньше {num(overload.TOTAL_HIGH)} {days[overload.TOTAL_STREAK_DAYS]} дня подряд",
        f"{days[overload.EVENING_STREAK_DAYS]} вечера подряд",
        f"за {overload.RECOVERY_RECENT_DAYS} последних дня",
        f"за {overload.RECOVERY_BASELINE_DAYS} предыдущих",
        f"ниже на {overload.READINESS_DROP} и больше",
        f"настроение ниже на {num(overload.MOOD_DROP)}",
        f"стресс выше на {num(overload.STRESS_RISE)}",
        f"больше на {overload.TODO_GROWTH_MIN} и более",
        f"за последние {overload.OVERLOAD_DAYS} дней",
        f"не меньше {num(overload.WEEKEND_WORK_MIN)} часов работы",
    ):
        assert needle in text, needle
    weekend = next(line for line in text.splitlines() if "`weekend_work`" in line)
    assert "не меньше часа" not in weekend


def test_overload_topic_says_weights_are_checked_on_data() -> None:
    text = topic("overload.md")
    assert "проверены на данных 2026-10-12…11-17" in text
    assert "стартовые" not in text


def test_workload_topic_keeps_one_link_to_overload() -> None:
    text = topic("workload.md")
    assert "## Общая нагрузка и сигналы перегруза" not in text
    lines = [ln for ln in text.splitlines() if "overload.md" in ln]
    assert len(lines) == 1
    assert "cat .claude/agents/coach-help/overload.md" in lines[0]


def test_wellbeing_topic_keeps_one_link_to_deviations() -> None:
    assert "## Отклонения" not in topic("wellbeing.md")
    text = topic("evening-signals.md")
    lines = [ln for ln in text.splitlines() if "deviations.md" in ln]
    assert len(lines) == 1
    assert "cat .claude/agents/coach-help/deviations.md" in lines[0]


def test_wellbeing_topic_has_exactly_one_deviations_cat_line() -> None:
    lines = [
        ln
        for ln in topic("wellbeing.md").splitlines()
        if "cat .claude/agents/coach-help/deviations.md" in ln
    ]
    assert len(lines) == 1


def test_start_topic_names_evening_signals_for_evening_checkin() -> None:
    assert "evening-signals.md" in topic("start.md")


def test_overload_and_deviations_topics_have_their_headings() -> None:
    assert "Общая нагрузка и сигналы перегруза" in topic("overload.md")
    assert "Отклонения" in topic("deviations.md")


def cli_commands(app: typer.Typer, prefix: str = "") -> set[str]:
    """Имена всех команд CLI вида «med add» (обход вложенных групп typer)."""
    names = set()
    for cmd in app.registered_commands:
        assert cmd.callback is not None
        name = cmd.name or cmd.callback.__name__.replace("_", "-")
        names.add(f"{prefix}{name}")
    for group in app.registered_groups:
        assert group.typer_instance is not None
        names |= cli_commands(group.typer_instance, f"{prefix}{group.name} ")
    return names


def help_text() -> str:
    return HELP.read_text() + "".join(p.read_text() for p in topic_files())


def test_cli_commands_walk_finds_commands() -> None:
    names = cli_commands(main.app)
    assert {"food", "med add", "pantry use"} <= names
    assert len(names) > 60


def test_every_cli_command_is_in_help() -> None:
    text = help_text()
    missing = {
        name
        for name in cli_commands(main.app)
        if not re.search(rf"coach {re.escape(name)}(?![\w-])", text)
    }
    assert missing == set(), missing


def test_every_mcp_tool_is_in_help(conn: sqlite3.Connection) -> None:
    text = help_text()
    missing = {name for name in tool_names(conn) if not re.search(rf"\b{name}\b", text)}
    assert missing == set(), missing


def test_every_skill_is_in_help() -> None:
    text = help_text()
    names = [p.parent.name for p in (CLAUDE / "skills").glob("*/SKILL.md")]
    assert names
    missing = {name for name in names if not re.search(rf"(?<![\w-]){name}(?![\w-])", text)}
    assert missing == set(), missing


def test_agents_md_has_help_rule() -> None:
    assert "coach-help" in (ROOT / "AGENTS.md").read_text()


def test_readme_mentions_help() -> None:
    assert "coach-help.md" in (ROOT / "README.md").read_text()


def test_agenda_focus_note_points_to_pult_and_has_no_poles() -> None:
    text = (AGENTS / "coach-agenda" / "checkins.md").read_text()
    lines = [line for line in text.splitlines() if "Фокус 1–5?" in line]
    assert len(lines) == 1
    assert "в пульте" in lines[0]
    for pole in ("рассеян", "собран", "свеж", "выжат", "легко", "через силу"):
        assert pole not in lines[0], pole


def test_calendar_focus_reminder_points_to_pult_without_coach_focus_command() -> None:
    text = topic("calendar.md")
    lines = [line for line in text.splitlines() if "Фокус 1–5?" in line]
    assert len(lines) == 1
    assert "coach focus" not in lines[0]
    assert "в пульте" in lines[0]


def test_agenda_note_names_survey_field_and_every_survey() -> None:
    text = (AGENTS / "coach-agenda.md").read_text()
    assert "`survey`" in text
    for name in ("evening", "feel", "focus", "none"):
        assert f"`{name}`" in text, name


def test_agenda_note_says_survey_is_required_and_changed_in_pult() -> None:
    text = " ".join((AGENTS / "coach-agenda.md").read_text().split())
    assert "обязателен" in text
    assert "в пульте под пунктом" in text
    assert "снять и поставить заново" not in text


def test_agenda_note_maps_reminders_to_surveys() -> None:
    text = (AGENTS / "coach-agenda.md").read_text()
    text += (AGENTS / "coach-agenda" / "checkins.md").read_text()
    for needle in ("survey=evening", "survey=focus", "survey=none"):
        assert needle in text, needle


def test_pult_marks_topic_describes_surveys_of_checkin() -> None:
    text = topic("pult-marks.md")
    for needle in ("опросник", "без анкеты", "Сделал / Пропустил / Снять отметку"):
        assert needle in text, needle


def test_pult_marks_topic_has_pult_reading_section_with_tool_name() -> None:
    text = topic("pult-marks.md")
    assert "## Что тренер читает из пульта" in text
    assert "get_pult_day" in text


def test_pult_topic_describes_creating_checkin_with_survey() -> None:
    text = topic("pult.md")
    for needle in ("чек-ин", "опросник"):
        assert needle in text, needle


def test_agenda_note_maps_who5_reminder_to_who5_survey() -> None:
    text = (AGENTS / "coach-agenda.md").read_text()
    text += (AGENTS / "coach-agenda" / "checkins.md").read_text()
    assert "survey=who5" in text
    assert "`who5`" in text


def test_pult_marks_topic_names_who5_survey() -> None:
    assert "WHO-5" in topic("pult-marks.md")


def test_calendar_topic_names_who5_reminder_in_pult() -> None:
    text = topic("calendar.md")
    assert "WHO-5" in text[text.index("есть опросник") :]


def test_who5_topic_describes_pult_survey_and_skips_repeat_when_measured() -> None:
    text = topic("who5.md")
    assert "в пульте" in text
    assert "из пульта" in text


def test_help_index_mentions_checkin_surveys() -> None:
    assert "чек-ин и его опросники" in HELP.read_text()


def test_wellbeing_help_describes_slip() -> None:
    text = (TOPICS / "wellbeing.md").read_text()
    for needle in ("coach slip", "coach log slip", "get_slip_log"):
        assert needle in text


def test_help_index_mentions_coach_slip() -> None:
    assert "coach slip" in HELP.read_text()


def test_slip_command_is_allowed() -> None:
    assert "Bash(uv run coach slip:*)" in allow()


def test_forms_topic_exists_and_names_form_tools() -> None:
    text = topic("forms.md")
    for name in ("create_form", "archive_form", "get_forms", "get_form_log"):
        assert re.search(rf"\b{name}\b", text), name


def test_forms_topic_names_field_types() -> None:
    text = topic("forms.md")
    for needle in ("число", "шкала", "да/нет", "выбор"):
        assert needle in text, needle


def test_agenda_checkins_form_rule_only_on_explicit_request() -> None:
    text = " ".join((AGENTS / "coach-agenda" / "forms.md").read_text().split())
    assert "только по явной просьбе" in text


def test_forms_topic_change_form_in_pult_not_remove_event() -> None:
    text = " ".join(topic("forms.md").split())
    assert "снять событие и поставить заново" not in text
    assert "в пульте под пунктом" in text


def test_forms_topic_names_multi_type_and_limit_8() -> None:
    text = " ".join(topic("forms.md").split())
    assert "несколько из списка" in text
    assert "от 2 до 8" in text


def test_forms_topic_says_optional_multi_shows_none_and_symptom_word_option() -> None:
    text = " ".join(topic("forms.md").split())
    assert "у необязательного поля ничего не отмечено - «симптомы: нет»" in text
    assert "вариант со словом симптома" in text


def test_forms_topic_says_recurring_item_turns_red_every_past_day() -> None:
    text = " ".join(topic("forms.md").split())
    assert "каждый прошедший день" in text


def test_forms_topic_says_archive_old_form_then_new_with_same_title() -> None:
    text = " ".join(topic("forms.md").split())
    assert "старую снимают (`archive_form`), затем заводят новую - можно с тем же названием" in text


def test_help_index_points_to_forms_topic() -> None:
    assert "coach-help/forms.md" in HELP.read_text()


def advice_section() -> str:
    text = topic("deviations.md")
    return text.split("## Советы при сигнале болезни и красные флаги", 1)[1].split("\n## ", 1)[0]


def test_deviations_topic_has_advice_section_with_research_and_threshold() -> None:
    text = advice_section()
    assert "не назначение" in text
    assert "39" in text


def test_deviations_advice_section_names_three_kinds_of_day() -> None:
    text = advice_section()
    for needle in ("illness_risk", "советы прежние", "слабост"):
        assert needle in text, needle


def test_deviations_topic_says_eight_hours_and_more() -> None:
    assert "8 ч и больше" in topic("deviations.md")


def test_deviations_advice_section_says_weakness_words_are_not_searched_by_code() -> None:
    assert "кодом не ищутся" in advice_section()


def test_deviations_trainer_line_for_symptoms_gives_first_days_advice() -> None:
    lines = [ln for ln in topic("deviations.md").splitlines() if "Что делает тренер" in ln]
    assert any("советы первых дней" in ln for ln in lines)


def test_deviations_weakness_without_symptoms_line_mentions_sleep_line() -> None:
    lines = [ln for ln in topic("deviations.md").splitlines() if "кодом не ищутся" in ln]
    assert any("строк" in ln and "сне" in ln for ln in lines)


def test_deviations_below_norm_section_mentions_the_weakness_line() -> None:
    text = topic("deviations.md")
    section = text.split("## Ниже своей нормы", 1)[1].split("\n## ", 1)[0]
    assert "строк" in section and "сне" in section


def test_deviations_below_norm_weakness_line_excludes_mood() -> None:
    text = topic("deviations.md")
    section = text.split("## Ниже своей нормы", 1)[1].split("\n## ", 1)[0]
    line = next(ln for ln in section.splitlines() if "строк" in ln and "сне" in ln)
    assert "не настроения" in line


def index_topic_lines() -> list[str]:
    block = HELP.read_text().split("Оглавление (тема - о чём - файл):\n", 1)[1]
    return [ln for ln in block.split("\n\n", 1)[0].splitlines() if ln.strip()]


def test_help_index_every_line_starts_with_dash() -> None:
    assert [ln for ln in index_topic_lines() if not ln.startswith("- ")] == []


def test_help_index_has_no_glued_topics() -> None:
    assert [ln for ln in index_topic_lines() if re.search(r"\.md`- ", ln)] == []


def test_help_index_has_twenty_one_topic_lines() -> None:
    assert len(index_topic_lines()) == 21


JETLAG_LINE = (
    "- Джетлаг - перелёт через 3 и больше часовых поясов: как тренер его замечает, дни адаптации, "
    "план, сон, советы и мелатонин - `jetlag.md`"
)


def test_help_index_has_exactly_one_jetlag_line_equal_to_decided_text() -> None:
    found = [ln for ln in index_topic_lines() if ln.startswith("- Джетлаг - ")]
    assert found == [JETLAG_LINE]


def test_help_index_jetlag_line_goes_right_after_sleep_before_weather() -> None:
    lines = index_topic_lines()
    sleep = next(i for i, ln in enumerate(lines) if ln.startswith("- Сон и восстановление"))
    weather = next(i for i, ln in enumerate(lines) if ln.startswith("- Погода"))
    assert lines[sleep + 1] == JETLAG_LINE
    assert weather == sleep + 2


def test_help_index_sleep_line_does_not_name_jetlag_topic() -> None:
    line = next(ln for ln in index_topic_lines() if ln.startswith("- Сон и восстановление"))
    assert "jetlag.md" not in line


def test_jetlag_topic_is_not_empty() -> None:
    assert topic("jetlag.md").strip()


def test_allow_has_jetlag_files() -> None:
    rules = allow()
    for path in (
        "coach-help/jetlag.md",
        "coach-wellbeing/jetlag.md",
        "coach-wellbeing/jetlag-advice.md",
        "../skills/coach-morning/signals.md",
    ):
        name = path.removeprefix("../")
        base = "" if path.startswith("../") else "agents/"
        assert f"Bash(cat .claude/{base}{name})" in rules, path


@pytest.mark.parametrize(
    "needle",
    [
        "от 3",
        "на восток",
        "на запад",
        "полдня",
        "правило грубое",
        "Cochrane 2002",
        "от 0,5 до 5 мг",
        "по инструкции к препарату",
        "не назначение",
        "Принимаешь сейчас лекарства по рецепту?",
        "спроси врача",
        "джетлаг · день 2 из 5",
        "pult-state.md",
    ],
)
def test_jetlag_topic_names(needle: str) -> None:
    assert needle in topic("jetlag.md")


@pytest.mark.parametrize(
    "needle",
    [
        "После окна адаптации",
        "с 22:00 до полуночи",
        "рано днём",
        "число поясов",
        "Когда прилетел",
        "перед планом на сегодня",
        "уже лёгкий - менять нечего",
        "спроси врача",
        "Советы по сну и мелатонину при перелёте уже слышал?",
    ],
)
def test_jetlag_topic_names_round_one_words(needle: str) -> None:
    assert needle in topic("jetlag.md")


@pytest.mark.parametrize("needle", ["плохого дня", "это дом", "по словам до вылета"])
def test_jetlag_topic_has_no_old_words(needle: str) -> None:
    assert needle not in topic("jetlag.md")


def test_jetlag_topic_rough_rule_stands_in_the_term_line() -> None:
    lines = [ln for ln in topic("jetlag.md").splitlines() if "день на пояс" in ln]
    assert lines
    assert "правило грубое" in lines[0]


def test_help_index_has_no_separate_pult_todo_line() -> None:
    assert [ln for ln in index_topic_lines() if ln.startswith("- Пульт: туду")] == []


def test_recovery_side_file_is_within_side_limit() -> None:
    assert len((AGENTS / "coach-wellbeing" / "recovery.md").read_bytes()) <= SIDE_FILE_LIMIT


# шаг Н7, партия 2: справка об отдыхе и выходных


def test_rest_side_file_is_within_side_limit() -> None:
    assert len((AGENTS / "coach-wellbeing" / "rest.md").read_bytes()) <= SIDE_FILE_LIMIT


def test_fields_side_file_is_within_side_limit() -> None:
    assert len((AGENTS / "coach-wellbeing" / "fields.md").read_bytes()) <= SIDE_FILE_LIMIT


def test_overload_topic_names_no_day_off_signal() -> None:
    from ai_coach.load import rest

    text = topic("overload.md")
    assert "no_day_off" in text
    assert rest.DAY_OFF_LIMIT == 7  # «7 дней» в тексте - от этой константы
    assert rest.DAY_OFF_WORK_MAX == 0.5  # «0,5 ч» в тексте - от этой константы
    assert "7 дней" in text
    assert "0,5 ч" in text


def test_overload_topic_says_no_day_off_is_offered_a_day_without_work() -> None:
    line = next(ln for ln in topic("overload.md").splitlines() if "no_day_off" in ln)
    assert "выходн" in line


def test_overload_topic_pair_gives_one_offer_day_without_work() -> None:
    text = topic("overload.md")
    assert "оба вместе - одно предложение: день без работы" in text


def test_workload_topic_weekly_review_names_rest_and_days_off() -> None:
    text = topic("workload.md").split("## Недельный обзор", 1)[1].split("\n## ", 1)[0]
    assert "отдых" in text
    assert "выходн" in text
    assert "данных мало" in text


def test_wellbeing_topic_says_rest_hours_are_asked_even_with_screen() -> None:
    text = topic("evening-signals.md")
    assert "часы отдыха" in text
    assert "экран" in text


def test_overload_topic_names_attention_signals() -> None:
    text = topic("overload.md")
    assert "switching_high" in text
    assert "long_stretch" in text


def test_overload_topic_has_switching_and_stretch_section() -> None:
    assert "## Переключения и длинные отрезки" in topic("overload.md")


def test_workload_topic_names_new_screen_fields() -> None:
    text = topic("workload.md")
    assert "screen_switches_hour" in text
    assert "screen_stretch_hours" in text


def test_sleep_topic_names_new_confounders() -> None:
    text = topic("sleep.md")
    assert "`evening_work`" in text
    assert "`heavy_day`" in text


def test_overload_topic_has_recovery_response_card() -> None:
    assert "Личный отклик ночи на нагрузку" in topic("overload.md")


def test_overload_recovery_card_names_ways_to_ask() -> None:
    text = topic("overload.md")
    assert "итоги недели" in text
    assert "как я восстанавливаюсь после рабочих вечеров" in text


def test_overload_recovery_card_says_observation_and_few_data() -> None:
    text = topic("overload.md").split("Личный отклик ночи на нагрузку", 1)[1]
    assert "наблюдение, не причина" in text
    assert "данных мало" in text


def recovery_card() -> str:
    return topic("overload.md").split("Личный отклик ночи на нагрузку", 1)[1]


def test_overload_recovery_card_says_line_per_factor() -> None:
    text = recovery_card()
    assert "по строке на фактор" in text
    assert "ночей из 10" in text
    assert "одну строку" not in text


def test_overload_recovery_card_keeps_plan_and_offers_trial() -> None:
    text = recovery_card()
    assert "План по отклику тренер не меняет" in text
    assert "освободить вечер как пробу" in text


def test_overload_recovery_card_confounders_do_not_name_sleep() -> None:
    text = recovery_card()
    assert "сон, погода и болезнь" not in text
    assert "время года" in text


def test_supplements_topic_sends_course_marks_to_pult() -> None:
    text = topic("supplements.md")
    assert "Добавки к приёму" in text
    assert "coach supplement take" in text


def test_food_topic_mentions_intake_block() -> None:
    assert "Добавки к приёму" in topic("food-pult.md")


@pytest.mark.parametrize("word", ["есть", "кончается", "под вопросом"])
def test_pantry_topic_names_the_statuses(word: str) -> None:
    assert word in topic("pantry.md")


def test_pantry_topic_describes_buy_block_and_return() -> None:
    text = topic("pantry.md")
    assert "Купить" in text
    assert "coach delete food" in text
    assert "Вернул в кладовую" in text


def test_food_pult_topic_describes_pantry_statuses_and_buy_block() -> None:
    text = topic("food-pult.md")
    assert "Купить" in text
    assert "кончается" in text
    assert "под вопросом" in text


IRRITATION_QUESTION = "Что сегодня вывело из себя? Что бы ты сказал другу, с которым это случилось?"


def test_evening_signals_topic_has_irritation_question_same_as_role_file() -> None:
    role = (AGENTS / "coach-wellbeing" / "irritation.md").read_text()
    text = topic("evening-signals.md")
    assert "Вопрос о раздражении" in text
    assert IRRITATION_QUESTION in text
    assert IRRITATION_QUESTION in role


def test_evening_signals_irritation_line_names_marker_and_same_score() -> None:
    line = next(
        ln for ln in topic("evening-signals.md").splitlines() if "Вопрос о раздражении" in ln
    )
    assert "вывело:" in line
    assert "той же оценкой" in line


def test_overload_topic_has_pause_section() -> None:
    text = topic("overload.md")
    assert "## Пауза на сильном" in text
    for needle in ("напоминаний", "на месте"):
        assert needle in text, needle
    assert "привычка практики отмечается" not in text
    assert "не засчитывается" in text


def test_habits_topic_gives_phrase_that_marks_habit_with_numbers() -> None:
    text = topic("habits.md")
    assert re.search(r"«[^»]*до \d+[^»]*после \d+[^»]*»", text)


def test_wellbeing_topic_names_zero_to_ten_scale_next_to_one_to_five() -> None:
    text = topic("wellbeing.md")
    assert "1-5" in text
    line = next(ln for ln in text.splitlines() if "0-10" in ln)
    assert "раздражение" in line.lower()


def test_habits_topic_points_to_overload_topic() -> None:
    assert "overload.md" in topic("habits.md")


def test_habits_topic_describes_pult_habits_block() -> None:
    text = topic("habits.md")
    assert "пульт" in text
    assert "«План»" in text
    for button in ("«да»", "«нет»", "«снять»", "«принять»", "«отклонить»"):
        assert button in text, button


def test_pult_marks_topic_points_to_habits_topic() -> None:
    assert "habits.md" in topic("pult-marks.md")


def test_calendar_topic_tells_one_off_reminder_up_to_366_days_ahead() -> None:
    text = topic("calendar.md")
    assert "366" in text
    assert "`coach event list --to" in text


def test_decisions_topic_lists_habit_kind_next_to_phase() -> None:
    line = next(
        ln for ln in topic("decisions.md").splitlines() if "`phase`" in ln and "`habit`" in ln
    )
    assert "`workout`" in line


def test_decisions_topic_declines_habit_with_no_flag() -> None:
    text = topic("decisions.md")
    assert "привыч" in text
    assert "decide done <id> --no" in text and "`habit`" in text
    habit_lines = [ln for ln in text.splitlines() if "`habit`" in ln and "--no" in ln]
    assert habit_lines


def test_coach_what_is_allowed_line_mentions_habit_proposals() -> None:
    line = next(
        ln for ln in (AGENTS / "coach.md").read_text().splitlines() if ln.startswith("Что можно:")
    )
    assert "предложения привычек" in line


def test_help_index_forms_and_weight_food_are_separate_lines() -> None:
    lines = index_topic_lines()
    forms = [ln for ln in lines if ln.startswith("- Формы - ")]
    weight = [ln for ln in lines if ln.startswith("- Вес и еда - ")]
    assert len(forms) == 1 and len(weight) == 1
    assert "Вес и еда" not in forms[0]
