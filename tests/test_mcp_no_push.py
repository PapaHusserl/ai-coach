import ast
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from mcp_fakes import tool_names

import ai_coach.mcp_server as package

FORBIDDEN_WORDS = ["push", "send", "delete", "remove", "schedule", "upload", "garmin", "approve"]
FORBIDDEN_MODULES = [
    "garminconnect",
    "ai_coach.garmin",
    "ai_coach.plan",
    "ai_coach.sync",
    "ai_coach.agenda.calendar_write",
]
SOURCES = sorted(Path(package.__file__ or "").parent.glob("*.py"))


def imported_modules(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


EXPECTED_TOOLS = {
    "get_morning_snapshot",
    "get_daily_metrics",
    "get_activities",
    "get_strength_sets",
    "get_goals",
    "get_goals_on",
    "get_phases",
    "get_plan",
    "get_plan_actual",
    "get_done_log",
    "get_pult_day",
    "get_load",
    "get_weights",
    "get_food",
    "get_food_pending",
    "get_wellbeing",
    "get_focus_log",
    "get_slip_log",
    "get_pvt_log",
    "get_who5",
    "get_deviations",
    "get_sleep",
    "get_illness",
    "save_food_nutrition",
    "get_food_without_groups",
    "save_food_groups",
    "create_draft_workout",
    "cancel_draft_workout",
    "propose_phase",
    "propose_habit",
    "get_profile",
    "get_pantry",
    "get_recipes",
    "get_sport_nutrition",
    "get_sport_nutrition_for",
    "get_meds",
    "get_supplement_log",
    "get_food_variety",
    "get_nutrient_norms",
    "get_workout_link",
    "get_workload",
    "get_weather",
    "get_overload",
    "get_practices",
    "get_habits",
    "get_habit_log",
    "get_weekly_review",
    "create_draft_event",
    "cancel_draft_event",
    "move_draft_event",
    "create_day_plan",
    "get_agenda",
    "create_meal_offers",
    "cancel_meal_offers",
    "get_decisions",
    "create_form",
    "archive_form",
    "get_forms",
    "get_form_log",
}


def test_server_has_only_expected_tools(conn: sqlite3.Connection) -> None:
    assert tool_names(conn) == EXPECTED_TOOLS


def test_no_tool_can_push_or_delete(conn: sqlite3.Connection) -> None:
    names = tool_names(conn)
    assert names
    bad = [name for name in names if any(word in name.lower() for word in FORBIDDEN_WORDS)]
    assert bad == []


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_source_does_not_import_sending_code(path: Path) -> None:
    for name in imported_modules(path):
        for forbidden in FORBIDDEN_MODULES:
            assert name != forbidden
            assert not name.startswith(forbidden + ".")


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_source_does_not_mention_activitywatch_reader(path: Path) -> None:
    text = path.read_text()
    for word in ("AwReader", "read_screen", "ai_coach.workload.screen"):
        assert word not in text


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_source_does_not_import_screen_reader_module(path: Path) -> None:
    for name in imported_modules(path):
        assert name != "ai_coach.workload.screen"


def test_garmin_client_is_not_loaded_with_server() -> None:
    code = (
        "import sys; import ai_coach.mcp_server.server;"
        "bad = [m for m in sys.modules if m == 'garminconnect' or m.startswith('ai_coach.garmin')];"
        "print(bad); sys.exit(1 if bad else 0)"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout


def test_event_kit_and_calendar_writer_are_not_loaded_with_server() -> None:
    code = (
        "import sys; import ai_coach.mcp_server.server;"
        "names = ('EventKit', 'ai_coach.agenda.calendar_write');"
        "bad = [m for m in sys.modules if m in names];"
        "print(bad); sys.exit(1 if bad else 0)"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
