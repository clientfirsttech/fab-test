---
name: fab-test-pytest
description: How to write and review pytest tests in fab-test so each one would fail on a wrong answer. Use with aidd-tdd and aidd-review whenever a task writes, changes, or reviews a Python test.
---

# fab-test pytest

`aidd-tdd` is written for JavaScript (Riteway, Vitest). This is what it and
`aidd-review` defer to for Python tests here. Line coverage says a test ran
the code, not that it would notice the code being wrong; a test that can't
fail is worse than none, because it reads as proof.

Machines check part of this: `tests/test_quality_ratchets.py` counts weak
assertions (a `raises` whose catch is never read, no assert, or only
`is not None`/`isinstance`/truthiness/`"word" in` checks; calls named `assert*`, `check*`, `expect*`,
`verify*` count as checks) and mocks per file against `tests/test_quality_budgets.json`
(`FAB_TEST_RECORD_BUDGETS=1` lowers; `=raise`, with a reason in the commit, raises),
and under `FAB_TEST_REQUIRE_TOOLS=1` (live CI) a skip fails unless the
runner can't run the test (`tests/_skip_policy.py`). The rest is review.

## Constraints

Constraints {
  // Would it fail?
  Every new test names the one-line change in the source that makes it fail; apply that change and watch it fail where that's cheap (a mutation of one operator, constant, or branch)
  (asserts X is absent: `not in`, `== []`, no finding) => put X in the input, or add a positive control that finds X in a near-miss, so the test can't pass on an input that never had it
  (code has a boundary: `<=`, `<`, a range, a date) => a case on each side of it, and on it
  (a rejection: exit 2, ValueError, a refusal) => assert the reason, `pytest.raises(E, match=...)` or the message text, never only that it failed
  (equality where Python hides type: `3 == 3.0`, `True == 1`, `"1"` vs `1` after JSON) => compare `(type(v), v)` or the serialized form
  (the test edits a fixture before acting: a file, a JSON field, a setting) => assert the edit took first, or a typo in the edit makes it test the untouched fixture
  (a compiled artifact: JSON Logic, SQL, YAML, a ruleset) => one fast test that evaluates or snapshots it, not only the live run that consumes it
  ("does not raise" or "accepts") => paired with a test that the same call rejects bad input
  `x is not None`, `isinstance(x, T)` or `"word" in output` alone proves almost nothing; assert the value, the shape, or the exact line

  // What it touches
  Prefer a real file under `tmp_path`, a real subprocess of the CLI, or a recording over a mock; mock only a network, a clock, or a tool that can't run here
  (it mocks) => say in the test which live test covers the real path, or that none does (every command has one: tests/test_*_live.py)
  (a skip) => give a reason a person can act on; a missing tool or credential is never a reason live CI may skip
  (a structural check finds nothing to check: a file gone, an empty list) => fail; absence is the bug it guards
  Monkeypatch the environment with `monkeypatch.setenv`/`delenv`, clearing `CI`, `GITHUB_ACTIONS` and `TF_BUILD` where the code reads them, so the test means the same locally and in CI

  // How it reads
  Name it `test_given_<situation>_should_<outcome>`, and match what it asserts
  Parametrize near-misses beside the case (`[ok, off-by-one, empty, wrong type]`) rather than writing one test per value
  One behaviour per test; a helper that asserts is named `_assert_*` so the ratchet sees the check
}

## Process

writeTest(change) {
  1. Write the Given/should line, then the test; run it and watch it fail for the right reason
  2. Name the mutation that would make it pass wrongly; add the near-miss or control that stops it
  3. Make it pass; run `pytest -q tests/test_quality_ratchets.py`
}

reviewTests(diff) {
  For each test the diff adds or changes:
    check every Constraint |> report each unmet one at aidd-review's levels:
      blocking: a test that can't fail, or passes on a wrong answer
      should-fix: a missing near-miss, boundary side, reason, or live-test pointer
      nit: naming
  (the ratchet's budget rose) => the commit message says why, or it's blocking
}

Commands {
  /pytest-review [diff | file] - check tests against these constraints; review-only
}
