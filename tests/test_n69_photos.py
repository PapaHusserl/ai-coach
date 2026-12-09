"""Н69: тренер читает фото Джарвиса через Read, только из папки фото."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / ".claude" / "agents"
PHOTOS = "~/.config/jarvis/photos"


def role_text() -> str:
    parts = [(AGENTS / "coach.md").read_text()]
    parts += [p.read_text() for p in sorted((AGENTS / "coach").glob("*.md"))]
    return "\n".join(parts)


def help_text() -> str:
    parts = [(AGENTS / "coach-help.md").read_text()]
    parts += [p.read_text() for p in sorted((AGENTS / "coach-help").glob("*.md"))]
    return "\n".join(parts)


def test_role_tools_have_read():
    line = next(
        ln for ln in (AGENTS / "coach.md").read_text().splitlines() if ln.startswith("tools:")
    )
    tools = [t.strip() for t in line.removeprefix("tools:").split(",")]
    assert "Read" in tools


def test_role_names_photos_folder():
    assert PHOTOS in role_text()


def test_role_forbids_reading_other_files():
    lines = [ln for ln in role_text().splitlines() if "Read" in ln]
    pattern = re.compile(r"друг|кроме|только|не читать|не чита", re.IGNORECASE)
    assert any(
        pattern.search(ln) and re.search(r"\bне\b|только|кроме", ln, re.IGNORECASE) for ln in lines
    )


def test_help_names_photos_via_jarvis():
    text = help_text()
    assert re.search(r"фото", text, re.IGNORECASE)
    assert re.search(r"фото[^\n]{0,200}Джарвис|Джарвис[^\n]{0,200}фото", text)


def test_help_index_points_to_photo_topic():
    index = (AGENTS / "coach-help.md").read_text()
    assert re.search(r"фото", index, re.IGNORECASE)
