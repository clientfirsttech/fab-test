"""Ratchets on weak assertions and mocking (Test Quality epic, decision 2).

Line coverage and the complexity and module-size ratchets measure how much
code runs, not whether a test would notice it being wrong. These count the
shapes that let a test pass on a wrong answer, per test file, against
`tests/test_quality_budgets.json`:

- weak assertions: `pytest.raises` without `match=` (unless what it caught,
  `as exc`, is read: `exc.value`, `str(exc)`), a test with no assertion at all,
  and a test whose only checks are `is not None`, `isinstance`, truthiness, or
  `"<word>" in ...` (a literal with a space in it is a phrase, and counts as a check);
- mocks: `patch(...)` in any spelling, `monkeypatch.setattr`, and
  `Mock`/`MagicMock`/`AsyncMock`/`create_autospec` built by hand.

A file may fall below its budget but not rise above it, like
`test_complexity_budget.py`. After a cleanup, rerun with
`FAB_TEST_RECORD_BUDGETS=1`, which only lowers budgets. A deliberate increase is
`FAB_TEST_RECORD_BUDGETS=raise`, with the reason in the commit message.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from ._quality_scan import mock_sites, weak_assertions

pytestmark = pytest.mark.fab_test

_TESTS = Path(__file__).resolve().parent
_ROOT = _TESTS.parent
_BUDGETS = _TESTS / "test_quality_budgets.json"
_RECORD = os.environ.get("FAB_TEST_RECORD_BUDGETS", "")
_KINDS = {"weak_assertions": weak_assertions, "mocks": mock_sites}


# --------------------------------------------------------------------------- #
# The scanner: each shape it counts, and the near-miss it must not count
# --------------------------------------------------------------------------- #


def _kinds(source: str) -> list[str]:
    return [occurrence.kind for occurrence in weak_assertions(source)]


@pytest.mark.parametrize("source, expected", [
    ("def test_a():\n    with pytest.raises(ValueError):\n        f()\n", ["raises-without-match"]),
    ("def test_a():\n    pytest.raises(ValueError, f)\n", ["raises-without-match"]),
    ("def test_a():\n    with raises(ValueError):\n        f()\n", ["raises-without-match"]),
    ("def test_a():\n    with pytest.raises(ValueError, match='bad'):\n        f()\n", []),
    # the caught exception asserted on is as specific as match=
    ("def test_a():\n    with pytest.raises(SystemExit) as exc:\n        f()\n    assert exc.value.code == 2\n", []),
    ("def test_a():\n    with pytest.raises(SystemExit) as exc:\n        f()\n", ["raises-without-match"]),
    # what it caught, checked through a name: as specific as match=
    ("def test_a():\n    with pytest.raises(E) as e:\n        f()\n    m = str(e.value)\n    assert m == 'x'\n", []),
    # but `assert exc` only says something was raised
    ("def test_a():\n    with pytest.raises(E) as exc:\n        f()\n    assert exc\n", ["raises-without-match"]),
])
def test_given_pytest_raises_should_count_it_only_without_match_or_a_check_on_what_it_caught(source, expected):
    assert _kinds(source) == expected


@pytest.mark.parametrize("source, expected", [
    ("def test_a():\n    f()\n", ["no-assertion"]),
    ("async def test_a():\n    await f()\n", ["no-assertion"]),
    ("class TestX:\n    def test_a(self):\n        f()\n", ["no-assertion"]),
    ("def test_a():\n    assert f() == 1\n", []),
    ("def test_a():\n    m.assert_called_once_with(1)\n", []),
    ("def test_a():\n    _assert_envelope(f())\n", []),
    ("def test_a():\n    pytest.fail('unreachable') if f() else None\n", []),
    ("def helper():\n    f()\n", []),  # not a test
])
def test_given_a_test_should_count_it_when_nothing_in_it_checks_a_result(source, expected):
    assert _kinds(source) == expected


@pytest.mark.parametrize("source, expected", [
    ("def test_a():\n    assert f() is not None\n", ["only-weak-assertion"]),
    ("def test_a():\n    assert 'ok' in f()\n", ["only-weak-assertion"]),
    ("def test_a():\n    out = f()\n    assert out is not None\n    assert 'ok' in out\n", ["only-weak-assertion"]),
    ("def test_a():\n    out = f()\n    assert out is not None\n    assert out.code == 0\n", []),
    ("def test_a():\n    assert 'ok' not in f()\n", []),  # a negative check; the skill asks for a control
    ("def test_a():\n    assert x in f()\n", []),  # not a literal
    ("def test_a():\n    assert f() is None\n", []),
    ("def test_a():\n    assert isinstance(f(), dict)\n", ["only-weak-assertion"]),
    ("def test_a():\n    result = f()\n    assert result\n", ["only-weak-assertion"]),
    ("def test_a():\n    assert path.exists()\n", []),  # a call's truth is a claim about something
    ("def test_a():\n    assert True\n", ["only-weak-assertion"]),
    # an exact sentence or phrase is a real check; a bare word is true of most wrong output too
    ("def test_a():\n    assert 'exit 2 naming the report' in f()\n", []),
    ("def test_a():\n    assert 'error' in f()\n", ["only-weak-assertion"]),
])
def test_given_only_weak_checks_should_count_the_test_once(source, expected):
    assert _kinds(source) == expected


@pytest.mark.parametrize("source, count", [
    ("@mock.patch('a.b')\ndef test_a(m):\n    pass\n", 1),
    ("def test_a():\n    with patch('a.b'), patch.object(A, 'b'), mock.patch.dict(D, {}):\n        pass\n", 3),
    ("def test_a(mocker):\n    mocker.patch('a.b')\n", 1),
    ("def test_a(monkeypatch):\n    monkeypatch.setattr(m, 'f', g)\n    monkeypatch.setenv('X', '1')\n", 1),
    ("def test_a():\n    m = MagicMock()\n    n = mock.Mock(return_value=1)\n    o = AsyncMock()\n", 3),
    ("def test_a():\n    s = create_autospec(f)\n", 1),
    ("def test_a(tmp_path):\n    (tmp_path / 'x').write_text('y')\n", 0),
])
def test_given_mocking_should_count_each_site(source, count):
    assert len(mock_sites(source)) == count


def test_given_a_file_that_does_not_parse_should_count_nothing():
    assert weak_assertions("def test_a(:\n") == [] and mock_sites("def (") == []


# --------------------------------------------------------------------------- #
# The ratchets over the real suite
# --------------------------------------------------------------------------- #


def _test_files() -> list[Path]:
    return sorted(_TESTS.rglob("test_*.py"))


def _relative(path: Path) -> str:
    return path.relative_to(_ROOT).as_posix()


@pytest.fixture(scope="module")
def counts() -> dict[str, dict[str, list]]:
    found: dict[str, dict[str, list]] = {kind: {} for kind in _KINDS}
    for path in _test_files():
        source = path.read_text(encoding="utf-8")
        for kind, scan in _KINDS.items():
            occurrences = scan(source)
            if occurrences:
                found[kind][_relative(path)] = occurrences
    return found


def recorded(old: dict[str, dict[str, int]], counts: dict[str, dict[str, list]], raise_: bool) -> dict:
    """New budgets: each lowered to its count, and raised only when asked (`FAB_TEST_RECORD_BUDGETS=raise`)."""
    result = {}
    for kind, files in counts.items():
        budget = {}
        for path in sorted(set(old.get(kind, {})) | set(files)):
            now, before = len(files.get(path, [])), old.get(kind, {}).get(path, 0)
            if keep := (now if raise_ else min(now, before)):
                budget[path] = keep
        result[kind] = budget
    return result


def test_given_record_mode_should_lower_budgets_and_raise_only_when_asked():
    old = {"mocks": {"a.py": 3, "b.py": 1}}
    counts = {"mocks": {"a.py": [1, 2], "b.py": [1, 2, 3], "c.py": [1]}}

    assert recorded(old, counts, raise_=False) == {"mocks": {"a.py": 2, "b.py": 1}}
    assert recorded(old, counts, raise_=True) == {"mocks": {"a.py": 2, "b.py": 3, "c.py": 1}}


@pytest.fixture(scope="module")
def budgets(counts) -> dict[str, dict[str, int]]:
    old = json.loads(_BUDGETS.read_text(encoding="utf-8"))
    if _RECORD not in ("1", "raise"):
        return old
    new = recorded(old, counts, raise_=_RECORD == "raise")
    _BUDGETS.write_text(json.dumps(new, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return new


@pytest.mark.parametrize("kind", list(_KINDS))
def test_no_test_file_grows_past_its_budget(kind, counts, budgets):
    over = []
    for path, occurrences in sorted(counts[kind].items()):
        budget = budgets[kind].get(path, 0)
        if len(occurrences) > budget:
            lines = ", ".join(f"line {o.line} {o.kind}" for o in occurrences)
            over.append(f"  {path}: {len(occurrences)} > budget {budget} ({lines})")
    assert not over, (f"{kind} grew. Strengthen the new test (see .github/skills/fab-test-pytest/SKILL.md), "
                      "or record a deliberate increase with FAB_TEST_RECORD_BUDGETS=raise and say why in the "
                      "commit message:\n" + "\n".join(over))


@pytest.mark.parametrize("kind", list(_KINDS))
def test_a_budget_is_lowered_after_a_cleanup(kind, counts, budgets):
    slack = [f"  {path}: budget {budget}, now {len(counts[kind].get(path, []))}"
             for path, budget in sorted(budgets[kind].items()) if len(counts[kind].get(path, [])) < budget]
    assert not slack, (f"{kind} fell below its budget; lower it with FAB_TEST_RECORD_BUDGETS=1 so the "
                       "ratchet holds the gain:\n" + "\n".join(slack))
