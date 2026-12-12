"""Тексты шага v2.6: роль coach-agenda.md, триггер в coach.md, allow для event list/cancel."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / ".claude"
AGENTS = ROOT / "agents"
ALLOW = json.loads((ROOT / "settings.json").read_text())["permissions"]["allow"]
AGENDA = AGENTS / "coach-agenda.md"
EVENING = ROOT / "skills" / "coach-evening" / "SKILL.md"
CHECKINS = AGENTS / "coach-agenda" / "checkins.md"
CHECKINS_CAT = "cat .claude/agents/coach-agenda/checkins.md"
FORMS = AGENTS / "coach-agenda" / "forms.md"
FORMS_CAT = "cat .claude/agents/coach-agenda/forms.md"
FORM_TOOLS = ("create_form", "archive_form", "get_forms", "get_form_log")


def coach_text() -> str:
    return (AGENTS / "coach.md").read_text()


def test_agenda_file_exists_and_not_empty() -> None:
    assert AGENDA.is_file()
    assert len(AGENDA.read_bytes()) > 0


def test_coach_md_reads_agenda_file_by_cat_and_it_is_allowed() -> None:
    assert "cat .claude/agents/coach-agenda.md" in coach_text()
    assert "Bash(cat .claude/agents/coach-agenda.md)" in ALLOW


def test_coach_md_has_agenda_tools() -> None:
    head = coach_text().split("---")[1]
    for name in ("create_draft_event", "cancel_draft_event", "get_agenda"):
        assert f"mcp__ai-coach__{name}" in head


def test_agenda_file_mentions_tools_and_commands() -> None:
    text = AGENDA.read_text()
    for word in ("create_draft_event", "cancel_draft_event", "get_agenda"):
        assert word in text
    assert "uv run coach event write" in text
    assert "uv run coach event remove" in text


def test_agenda_file_names_once_limit_366_and_repeat_limit_14() -> None:
    lines = [x for x in AGENDA.read_text().splitlines() if "Поля `create_draft_event`" in x]
    assert len(lines) == 1
    assert "366" in lines[0]
    assert "14" in lines[0]


def reminder_line(text: str, needle: str) -> str:
    lines = [line for line in text.splitlines() if needle in line]
    assert len(lines) == 1, needle
    return lines[0]


def test_agenda_focus_reminder_line_has_survey_and_empty_note_without_command() -> None:
    line = reminder_line(CHECKINS.read_text(), "Фокус 1–5?")
    assert "survey=focus" in line
    assert "заметка пустая" in line
    assert "coach focus" not in line
    assert "uv run coach" not in line


def test_agenda_who5_reminder_line_has_empty_note_without_command() -> None:
    line = reminder_line(CHECKINS.read_text(), "survey=who5")
    assert "заметка пустая" in line
    assert "coach who5" not in line


def test_event_texts_do_not_say_one_for_all() -> None:
    src = ROOT.parent / "src" / "ai_coach" / "mcp_server"
    for name in ("server.py", "agenda.py"):
        assert "один на всех" not in (src / name).read_text()


def test_agenda_file_requires_user_confirmation() -> None:
    assert "да" in AGENDA.read_text()


def test_event_list_and_cancel_are_allowed() -> None:
    assert "Bash(uv run coach event list:*)" in ALLOW
    assert "Bash(uv run coach event cancel:*)" in ALLOW


def test_event_write_and_remove_are_not_allowed() -> None:
    for entry in ALLOW:
        assert "coach event write" not in entry
        assert "coach event remove" not in entry
        assert "coach event:*" not in entry
        assert "coach event *" not in entry


def test_side_roles_point_to_agenda_file() -> None:
    for name in ("coach-wellbeing.md", "coach-week.md"):
        assert "coach-agenda.md" in (AGENTS / name).read_text(), name


ERRORS = AGENTS / "coach-agenda" / "errors.md"
ERRORS_CAT = "cat .claude/agents/coach-agenda/errors.md"


def test_agenda_errors_side_file_is_not_empty() -> None:
    assert ERRORS.is_file()
    assert len(ERRORS.read_bytes()) > 0


def test_agenda_file_names_errors_side_file_with_cat() -> None:
    assert ERRORS_CAT in AGENDA.read_text()


def test_agenda_errors_side_file_is_allowed() -> None:
    assert f"Bash({ERRORS_CAT})" in ALLOW


def test_calendar_not_set_text_lives_in_errors_side_file_only() -> None:
    assert "Календарь коуча не задан" in ERRORS.read_text()
    assert "Календарь коуча не задан" not in AGENDA.read_text()


def test_agenda_file_names_done_log_tool() -> None:
    assert "get_done_log" in AGENDA.read_text()


def test_coach_md_has_form_tools() -> None:
    head = coach_text().split("---")[1]
    for name in FORM_TOOLS:
        assert f"mcp__ai-coach__{name}" in head


def test_agenda_checkins_side_file_is_not_empty() -> None:
    assert CHECKINS.is_file()
    assert len(CHECKINS.read_bytes()) > 0


def test_agenda_file_names_checkins_side_file_with_cat() -> None:
    assert CHECKINS_CAT in AGENDA.read_text()


def test_agenda_checkins_side_file_is_allowed() -> None:
    assert f"Bash({CHECKINS_CAT})" in ALLOW


def test_checkins_side_file_keeps_the_three_reminders() -> None:
    text = CHECKINS.read_text()
    for needle in ("Обзор недели", "WHO-5", "Фокус 1–5?"):
        assert needle in text, needle


def test_reminders_moved_out_of_agenda_file() -> None:
    text = AGENDA.read_text()
    for needle in ("Обзор недели", "Фокус 1–5?"):
        assert needle not in text, needle


def test_forms_side_file_describes_forms() -> None:
    text = FORMS.read_text()
    for needle in (*FORM_TOOLS, "form:<имя>"):
        assert needle in text, needle


def test_forms_side_file_tells_to_make_symptom_list_optional() -> None:
    text = " ".join(FORMS.read_text().split())
    assert "список симптомов делай необязательным" in text


def test_forms_side_file_says_archive_old_form_first_then_new_with_same_title() -> None:
    text = " ".join(FORMS.read_text().split())
    assert "сначала `archive_form` старой, затем новая форма (тем же названием можно)" in text


def test_agenda_forms_side_file_is_not_empty() -> None:
    assert FORMS.is_file()
    assert len(FORMS.read_bytes()) > 0


def test_agenda_file_names_forms_side_file_with_cat() -> None:
    assert FORMS_CAT in AGENDA.read_text()


def test_agenda_forms_side_file_is_allowed() -> None:
    assert f"Bash({FORMS_CAT})" in ALLOW


def test_agenda_forms_side_file_names_multi_type_and_limit_8() -> None:
    text = " ".join(FORMS.read_text().split())
    assert "multi" in text
    assert "несколько из списка" in text
    assert "от 2 до 8 вариантов" in text


def test_agenda_file_says_form_survey_fits_any_kind() -> None:
    assert "survey=form:<имя>" in AGENDA.read_text()


def test_evening_role_does_not_mention_agenda() -> None:
    assert "coach-agenda" not in EVENING.read_text()
