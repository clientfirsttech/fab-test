"""Find the test shapes `test_quality_ratchets.py` counts (Test Quality epic).

Pure `ast`, no imports of the code under test: each function takes a test
file's source and returns where each shape occurs. A file that doesn't parse
counts nothing; collecting it fails on its own.
"""

from __future__ import annotations

import ast
import re
from typing import NamedTuple


class Occurrence(NamedTuple):
    line: int
    kind: str


# A call that checks something even though it isn't `assert`: mock.assert_called_once_with,
# unittest's assertEqual, and this suite's own _assert_*/_check_* helpers.
_CHECKING_CALL = re.compile(r"^_?(assert|check|expect|verify)", re.IGNORECASE)
_MOCK_CLASSES = {"Mock", "MagicMock", "AsyncMock", "NonCallableMock", "create_autospec"}


def _parse(source: str) -> ast.Module | None:
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


def _name(func: ast.expr) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _dotted(func: ast.expr) -> list[str]:
    parts = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return parts[::-1]


def _is_raises(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and _name(node.func) == "raises" and _dotted(node.func)[0] in ("pytest", "raises")


def _has_match(call: ast.Call) -> bool:
    return any(keyword.arg == "match" for keyword in call.keywords)


def _tests(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    found = [n for n in tree.body if isinstance(n, functions)]
    found += [m for c in tree.body if isinstance(c, ast.ClassDef) for m in c.body if isinstance(m, functions)]
    return [f for f in found if f.name.startswith("test")]


def _asserted_names(function: ast.AST) -> set[str]:
    asserts = [a for a in ast.walk(function) if isinstance(a, ast.Assert)]
    return {n.id for a in asserts for n in ast.walk(a) if isinstance(n, ast.Name)}


def _unmatched_raises(function: ast.AST) -> list[Occurrence]:
    """`pytest.raises` with no `match=`, unless what it caught (`as exc`) is asserted on."""
    asserted = _asserted_names(function)
    bound = {id(item.context_expr) for w in ast.walk(function) if isinstance(w, (ast.With, ast.AsyncWith))
             for item in w.items if isinstance(item.optional_vars, ast.Name) and item.optional_vars.id in asserted}
    return [Occurrence(n.lineno, "raises-without-match") for n in ast.walk(function)
            if _is_raises(n) and not _has_match(n) and id(n) not in bound]


def _checks_by_call(function: ast.AST) -> bool:
    return any(isinstance(n, ast.Call) and (_is_raises(n) or _name(n.func) in ("warns", "fail")
                                            or _CHECKING_CALL.match(_name(n.func)))
               for n in ast.walk(function))


def _is_weak(test: ast.expr) -> bool:
    """`x is not None`, or `"literal" in x`: true of most wrong answers too."""
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return False
    op, right = test.ops[0], test.comparators[0]
    if isinstance(op, ast.IsNot):
        return isinstance(right, ast.Constant) and right.value is None
    return isinstance(op, ast.In) and isinstance(test.left, ast.Constant) and isinstance(test.left.value, str)


def weak_assertions(source: str) -> list[Occurrence]:
    """Each `pytest.raises` without `match=`, and each test with no check or only weak ones."""
    tree = _parse(source)
    if tree is None:
        return []
    found: list[Occurrence] = []
    for test in _tests(tree):
        found += _unmatched_raises(test)
        asserts = [n for n in ast.walk(test) if isinstance(n, ast.Assert)]
        if _checks_by_call(test):
            continue
        if not asserts:
            found.append(Occurrence(test.lineno, "no-assertion"))
        elif all(_is_weak(a.test) for a in asserts):
            found.append(Occurrence(test.lineno, "only-weak-assertion"))
    return sorted(found)


def _is_mock(call: ast.Call) -> bool:
    parts = _dotted(call.func)
    if not parts:
        return False
    if "patch" in parts:  # patch(...), mock.patch(...), patch.object(...), mocker.patch.dict(...)
        return True
    if parts[-1] == "setattr" and parts[0] == "monkeypatch":
        return True
    return parts[-1] in _MOCK_CLASSES


def mock_sites(source: str) -> list[Occurrence]:
    """Each `patch(...)`, `monkeypatch.setattr(...)` and hand-built mock."""
    tree = _parse(source)
    if tree is None:
        return []
    return sorted(Occurrence(n.lineno, "mock") for n in ast.walk(tree) if isinstance(n, ast.Call) and _is_mock(n))
