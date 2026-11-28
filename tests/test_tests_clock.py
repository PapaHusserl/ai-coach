"""Сторож часов: в tests/*.py нет date.today() и datetime.now() на уровне модуля.

Такое значение считается при импорте, до автофикстуры freeze, и расходится с замороженным днём."""

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parent
CLOCK_CALLS = {"today", "now"}


def _is_clock_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in CLOCK_CALLS
    )


def _import_time_nodes(node: ast.AST) -> list[ast.AST]:
    """Узлы, выполняемые при импорте: без тел функций и lambda, с декораторами и умолчаниями."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        args = node.args
        parts: list[ast.AST] = [*args.defaults, *(d for d in args.kw_defaults if d is not None)]
        if not isinstance(node, ast.Lambda):
            parts.extend(node.decorator_list)
        return parts
    return list(ast.iter_child_nodes(node))


def _module_level_clock_lines(source: str) -> list[int]:
    lines: list[int] = []
    stack: list[ast.AST] = [ast.parse(source)]
    while stack:
        node = stack.pop()
        if _is_clock_call(node):
            lines.append(node.lineno)  # type: ignore[attr-defined]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            stack.extend(_import_time_nodes(node))
        else:
            stack.extend(ast.iter_child_nodes(node))
    return sorted(lines)


def test_tests_have_no_clock_calls_at_module_level() -> None:
    found = []
    for path in sorted(TESTS.glob("*.py")):
        for line in _module_level_clock_lines(path.read_text(encoding="utf-8")):
            found.append(f"{path.name}:{line}")
    assert found == [], f"date.today()/datetime.now() на уровне модуля: {found}"


def test_assignment_with_today_is_found() -> None:
    assert _module_level_clock_lines("from datetime import date\nX = date.today()\n") == [2]


def test_nested_today_with_timedelta_is_found() -> None:
    src = "X = (date.today() + timedelta(days=1)).isoformat()\n"
    assert _module_level_clock_lines(src) == [1]


def test_datetime_now_is_found() -> None:
    assert _module_level_clock_lines("X = datetime.now()\n") == [1]


def test_call_inside_function_is_not_found() -> None:
    assert _module_level_clock_lines("def f():\n    return date.today()\n") == []


def test_call_inside_fixture_is_not_found() -> None:
    src = "import pytest\n\n@pytest.fixture\ndef day():\n    return date.today()\n"
    assert _module_level_clock_lines(src) == []


def test_call_inside_lambda_is_not_found() -> None:
    assert _module_level_clock_lines("f = lambda: datetime.now()\n") == []


def test_call_in_parameter_default_is_found() -> None:
    assert _module_level_clock_lines("def f(d=date.today()):\n    return d\n") == [1]


def test_call_in_module_level_parametrize_is_found() -> None:
    src = (
        "import pytest\n\n@pytest.mark.parametrize('d', [date.today()])\ndef test_x(d):\n    pass\n"
    )
    assert _module_level_clock_lines(src) == [3]


def test_fake_clock_and_conftest_are_scanned() -> None:
    names = {p.name for p in TESTS.glob("*.py")}
    assert {"fake_clock.py", "conftest.py"} <= names
