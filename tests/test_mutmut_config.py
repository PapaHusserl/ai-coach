"""Сторож копий mutmut: каждый каталог src/ с не-py файлами покрыт also_copy."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = "src/ai_coach/web/static/"


def _also_copy() -> list[str]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return list(data["tool"]["mutmut"]["also_copy"])


def _uncovered(root: Path, also_copy: list[str]) -> list[str]:
    """Каталоги src/ с не-py файлами, которых нет ни в also_copy, ни под его путём."""
    covered = [entry.rstrip("/") for entry in also_copy]
    found: set[str] = set()
    for path in (root / "src").rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.suffix in (".py", ".pyc") or path.name.endswith((".py.meta", ".py.spans")):
            continue
        found.add(path.parent.relative_to(root).as_posix())
    return sorted(d for d in found if not any(d == c or d.startswith(c + "/") for c in covered))


def test_current_tree_has_all_non_py_dirs_in_also_copy() -> None:
    missing = _uncovered(ROOT, _also_copy())
    assert missing == [], f"каталоги с не-py файлами вне also_copy: {missing}"


def test_removed_static_entry_is_reported_with_path() -> None:
    without = [e for e in _also_copy() if e != STATIC]
    assert "src/ai_coach/web/static" in _uncovered(ROOT, without)


def test_new_dir_with_non_py_file_outside_also_copy_is_reported(tmp_path: Path) -> None:
    (tmp_path / "src" / "ai_coach" / "assets").mkdir(parents=True)
    (tmp_path / "src" / "ai_coach" / "assets" / "a.txt").write_text("x")
    assert _uncovered(tmp_path, []) == ["src/ai_coach/assets"]


def test_pycache_and_pyc_are_ignored(tmp_path: Path) -> None:
    pkg = tmp_path / "src" / "ai_coach"
    (pkg / "__pycache__").mkdir(parents=True)
    (pkg / "__pycache__" / "m.cpython-312.pyc").write_bytes(b"")
    (pkg / "m.pyc").write_bytes(b"")
    (pkg / "m.py").write_text("")
    assert _uncovered(tmp_path, []) == []


def test_dir_covered_by_parent_path_is_not_reported(tmp_path: Path) -> None:
    nested = tmp_path / "src" / "ai_coach" / "web" / "static" / "deep"
    nested.mkdir(parents=True)
    (nested / "a.js").write_text("x")
    assert _uncovered(tmp_path, [STATIC]) == []


def test_mutmut_service_files_next_to_py_are_ignored(tmp_path: Path) -> None:
    pkg = tmp_path / "src" / "ai_coach"
    pkg.mkdir(parents=True)
    (pkg / "m.py").write_text("")
    (pkg / "m.py.meta").write_text("{}")
    (pkg / "m.py.spans").write_text("{}")
    assert _uncovered(tmp_path, []) == []


def test_other_meta_file_is_still_reported(tmp_path: Path) -> None:
    pkg = tmp_path / "src" / "ai_coach"
    pkg.mkdir(parents=True)
    (pkg / "m.py").write_text("")
    (pkg / "notes.meta").write_text("x")
    assert _uncovered(tmp_path, []) == ["src/ai_coach"]
