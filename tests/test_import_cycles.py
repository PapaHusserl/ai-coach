"""Модули импортируются в свежем процессе в любом порядке: циклов нет."""

import subprocess
import sys

import pytest

ENTRIES = ("ai_coach.cli.main", "ai_coach.web.server", "ai_coach.mcp_server", "ai_coach.web.day")


@pytest.mark.parametrize("module", ENTRIES)
def test_module_imports_in_fresh_process(module: str) -> None:
    done = subprocess.run(
        [sys.executable, "-c", f"import {module}"], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
