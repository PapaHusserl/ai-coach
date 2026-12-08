"""Тексты джетлага (Н60, партия 2): боковые файлы роли, отсылки, скил утра. Числа выдуманные."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CLAUDE = ROOT / ".claude"
AGENTS = CLAUDE / "agents"
JETLAG = AGENTS / "coach-wellbeing" / "jetlag.md"
ADVICE = AGENTS / "coach-wellbeing" / "jetlag-advice.md"
MORNING = CLAUDE / "skills" / "coach-morning"
BASE_COMMIT = "1709bfa"

WEATHER_LINE = (
    "Утром (до 12:00), после плана на сегодня: если в snapshot есть `weather.signals` - строки "
    "`kind`, `value`, `at` (час), `limit`, `next_day`: число, час и порог из строки («Давление к "
    "19:00 упадёт на 7 гПа (порог 5) - возможно ухудшение самочувствия. Как сейчас?»; при "
    "`next_day` - «завтра к 03:00»); температура, два сигнала - `cat "
    ".claude/agents/coach-wellbeing/precursors.md`; план не трогай."
)
ADVICE_LINE = (
    "По консенсусу спортивных врачей 2021 (мнение экспертов, данных мало): ложись и вставай по "
    "местному времени; дневной сон - короткий и как можно раньше днём; кофе - утром по местному, "
    "не во второй половине дня."
)
DOSE_RANGE = "от 0,5 до 5 мг"
DOSE_CAP = "больше 5 мг - не лучше"


@pytest.mark.parametrize(
    "needle",
    [
        "сон, пульс и HRV могут быть сбиты сменой пояса. Как спал?",
        "Перелёт на",
        "интенсивность низкая или умеренная, длинное заменю коротким. Показать, что уберу?",
        "Сдвиг мог быть и от перелёта.",
        "Когда вылет, сколько поясов и в какую сторону - на восток или на запад?",
        "cat .claude/agents/coach-wellbeing/jetlag-advice.md",
        "jetlag.signals",
        "zones",
        "direction",
        "day_n",
        "days",
        "until",
    ],
)
def test_jetlag_side_file_has(needle: str) -> None:
    assert needle in JETLAG.read_text()


@pytest.mark.parametrize(
    "needle",
    [
        ADVICE_LINE,
        "при перелёте через 5 и больше поясов",
        "Cochrane 2002",
        DOSE_RANGE,
        DOSE_CAP,
        "свою дозу бери по инструкции к препарату",
        "с 22:00 до полуночи",
        "рано днём",
        "эпилепсии и варфарине",
        "Это пересказ исследований, не назначение.",
        "Принимаешь сейчас лекарства по рецепту?",
        "спроси врача",
        "дозу и часы не называй",
        "советы прежние",
        "8б",
        "только мелатонин",
    ],
)
def test_advice_file_has(needle: str) -> None:
    assert needle in ADVICE.read_text()


def test_advice_instruction_words_stand_after_dose_words_before_hours() -> None:
    text = ADVICE.read_text()
    assert (
        text.index(DOSE_CAP)
        < text.index("по инструкции к препарату")
        < text.index("с 22:00 до полуночи")
    )


def test_advice_asks_about_prescription_drugs_before_dose_phrase() -> None:
    text = ADVICE.read_text()
    assert text.index("Принимаешь сейчас лекарства по рецепту?") < text.index(DOSE_RANGE)


@pytest.mark.parametrize("needle", ["`zones`", "без мелатонина", "меньше 5"])
def test_advice_has_no_condition_on_zones_for_melatonin(needle: str) -> None:
    assert needle not in ADVICE.read_text()


def test_advice_names_no_single_dose_outside_range_phrase() -> None:
    rest = ADVICE.read_text().replace(DOSE_RANGE, "").replace(DOSE_CAP, "")
    assert "мг" not in rest


def test_jetlag_and_advice_are_separate_files() -> None:
    assert JETLAG.exists()
    assert ADVICE.exists()


def test_wellbeing_role_points_to_jetlag_side_file() -> None:
    lines = (AGENTS / "coach-wellbeing.md").read_text().splitlines()
    found = [ln for ln in lines if "cat .claude/agents/coach-wellbeing/jetlag.md" in ln]
    assert found
    assert "jetlag" in found[0]


def test_coach_md_lists_jetlag_signals() -> None:
    assert "jetlag.signals" in (AGENTS / "coach.md").read_text()


def test_recalc_has_jetlag_reason_with_consent() -> None:
    text = (CLAUDE / "skills" / "coach-plan" / "recalc.md").read_text()
    assert "jetlag.signals" in text
    assert "согласился" in text


@pytest.mark.parametrize(
    "path",
    [
        AGENTS / "coach-nutrition.md",
        AGENTS / "coach-help" / "supplements.md",
    ],
    ids=lambda p: p.name,
)
def test_file_changed_since_partition_one_commit_only_in_course_lines(path: Path) -> None:
    """Шаг jetlag файл не трогал; позже его законно правил П19 - только строки про курсы (med)."""
    rel = path.relative_to(ROOT).as_posix()
    done = subprocess.run(
        ["git", "diff", "-U0", BASE_COMMIT, "--", rel],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    changed = [
        ln[1:] for ln in done.stdout.splitlines() if ln[:1] in "+-" and ln[:3] not in ("+++", "---")
    ]
    assert all("курс" in ln.lower() or "get_meds" in ln for ln in changed), rel
    assert not [ln for ln in changed if "jetlag" in ln.lower()], rel


def test_morning_skill_points_to_signals_file_and_names_jetlag() -> None:
    text = (MORNING / "SKILL.md").read_text()
    assert "coach-morning/signals.md" in text
    assert "jetlag.signals" in text


def morning_lines() -> list[str]:
    return (MORNING / "SKILL.md").read_text().splitlines()


def test_morning_jetlag_line_stands_before_plan_for_today_line() -> None:
    lines = morning_lines()
    jetlag = next(
        i
        for i, ln in enumerate(lines)
        if "jetlag.signals" in ln and "coach-wellbeing/jetlag.md" in ln
    )
    plan = next(i for i, ln in enumerate(lines) if "план на сегодня - что стоит" in ln)
    assert jetlag < plan


def test_morning_signals_pointer_stands_after_plan_for_today_line() -> None:
    lines = morning_lines()
    plan = next(i for i, ln in enumerate(lines) if "план на сегодня - что стоит" in ln)
    pointer = next(i for i, ln in enumerate(lines) if "coach-morning/signals.md" in ln)
    assert plan < pointer


def test_morning_signals_file_has_no_jetlag() -> None:
    assert "jetlag" not in (MORNING / "signals.md").read_text()


def test_jetlag_file_says_plan_is_already_light_with_until_template() -> None:
    text = JETLAG.read_text()
    assert "План до <until> уже лёгкий - менять нечего." in text
    assert "план в окне уже лёгкий" not in text
    assert "До 12 декабря" in text


MELATONIN_REFERRAL = "Тогда про мелатонин при джетлаге спроси врача: дозу и часы не называю."


def test_advice_has_fixed_referral_phrase_on_yes() -> None:
    assert MELATONIN_REFERRAL in ADVICE.read_text()


def test_advice_repeats_same_answer_on_further_melatonin_questions() -> None:
    assert "тот же ответ" in ADVICE.read_text()


def test_advice_does_not_say_stop_discussing_melatonin() -> None:
    assert "не обсуждай дальше" not in ADVICE.read_text()


ARRIVED_QUESTION = "Когда прилетел, сколько поясов и в какую сторону?"
DEPARTURE_QUESTION = "Когда вылет, сколько поясов и в какую сторону - на восток или на запад?"


def test_arrived_question_and_day_ban_stand_in_same_file_as_departure_question() -> None:
    texts = {path: path.read_text() for path in (JETLAG, ADVICE)}
    [home] = [p for p, text in texts.items() if DEPARTURE_QUESTION in text]
    assert ARRIVED_QUESTION in texts[home]
    assert "день N из M" in texts[home]


def test_jetlag_file_says_term_rule_is_rough_not_a_norm() -> None:
    assert "Срок - правило грубое, не норма." in JETLAG.read_text()


def test_jetlag_file_has_no_section_named_before_departure() -> None:
    assert "## Слова до вылета" not in JETLAG.read_text()


HEARD_QUESTION = "Советы по сну и мелатонину при перелёте уже слышал?"


@pytest.mark.parametrize("path", [JETLAG, ADVICE], ids=lambda p: p.name)
def test_side_file_has_already_heard_question(path: Path) -> None:
    assert HEARD_QUESTION in path.read_text()


def test_morning_signals_file_keeps_weather_line_verbatim() -> None:
    assert WEATHER_LINE in (MORNING / "signals.md").read_text()


def test_morning_skill_no_longer_holds_weather_line() -> None:
    assert WEATHER_LINE not in (MORNING / "SKILL.md").read_text()
