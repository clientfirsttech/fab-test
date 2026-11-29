# Test Quality Epic

**Status**: 🔄 IN PROGRESS 2026-11-28 on `feature/test-quality`. The user asked for this epic to be built while away (2026-11-28), so decisions 1-4 are applied **provisionally** and still await the user's review. All tasks done and AIDD-reviewed (1 blocking and 7 should-fix fixed); Quality gates below.
**Goal**: a test that can't fail, or passes on a wrong answer, is caught before merge: by a gate where a machine can tell, and by a pytest-specific skill where only review can.

**Decisions** (proposed 2026-11-15; applied provisionally 2026-11-28, awaiting review):

1. **A new project skill, `fab-test-pytest`, not edits to `aidd-tdd` or `aidd-python`.** Those are vendored from the upstream AIDD framework; `aidd-tdd` is written for JavaScript (Riteway, Vitest, `vi.fn`) and says nothing about `parametrize`, `tmp_path`, `capsys` or markers. Editing them would fork upstream. The new skill is what `aidd-tdd` and `aidd-review` defer to for Python tests in this repo.
2. **Mechanical gates are ratchets, as for complexity**: they record today's count and fail only when it grows, so they land without a cleanup first.
3. **Mutation testing runs on changed modules only**, not the whole suite, and starts as a report rather than a gate until its runtime and noise are measured (task 1).
4. **Live tests in CI fail instead of skipping** when their tool is missing, behind one env var CI sets; on a laptop they still skip.

## Overview

WHY: a second-model review of the PBIR slicer and navigator tests (2026-11-15) found two tests that couldn't fail, calendar boundaries no test pinned, type-blind number comparisons, untested `init` error branches, and assertions that accepted any rejection reason. Each fix was checked by applying the mutation it should catch. None of these is caught by the gates we have: 80% line coverage and the complexity and module-size ratchets measure how much code runs, not whether a test would notice it being wrong. A repo-wide scan of 2,628 tests found the same shapes elsewhere: 101 of 182 `pytest.raises` without `match=`, 18 tests with no assertion, `is not None` as a test's only check, and about 810 mock or monkeypatch sites.

---

## Measure Mutation Testing

Run `mutmut` (or `cosmic-ray`) over the modules changed on `feature/pbir-slicer-default-state` and record runtime and survivors.

**Requirements**:
- Given the slicer and navigator modules, should report runtime, mutants and survivors, and say whether each survivor is a missing test or an equivalent mutant.
- Given the result, should decide between a CI gate, a PR report, or a local `aidd-review` step.


**Done 2026-11-28.** mutmut 3 needs `fork`, so it doesn't run on Windows; cosmic-ray 8.9.0 does (installed in a scratch venv only, not a dependency). Run serially in a throwaway worktree over `_slicer_calendar.py`, `_slicer_rules.py` and `_navigator_contract.py` (377 lines), with their six fast test files (`-x`, the two pql-test lint tests deselected): **594 mutants in 39 minutes, 146 survived (24.6%)**.

| Module | Mutants | Survived | What survived |
|---|---|---|---|
| `_slicer_calendar.py` | 349 | 30 (9%) | Missing tests: `_MAX_SPEC_NUMBER`'s boundary (99 vs 100, `>` vs `>=`), `continue` → `break` in the format-field loop, the fiscal-start/`named_by` comparisons. A few equivalent (number swaps in defaults the tests never reach). |
| `_navigator_contract.py` | 41 | 14 | Mostly equivalent: annotation operators (`X | None` → `X + None`, never evaluated under `from __future__ import annotations`), `frozen=True` → `False` (nothing mutates it). One real: `len(errors) > before` → `is not`. |
| `_slicer_rules.py` | 204 | 102 (50%) | Missing tests: it compiles JSON Logic for PBIR Inspector, and no fast test evaluates the compiled rules; only the live runs do. Every number, operator and `not` in the compiled rule survives. Plus ~9 equivalent `==` → `is` on interned strings. |

**Decision (provisional):** not a CI gate and not a PR report. 39 minutes for 377 lines, serially, would be hours for a typical PR, and a third of survivors need a person to call them equivalent. It becomes a local `aidd-review` step for a changed module whose logic is the product (a compiler, a calendar), run by hand as above; `fab-test-pytest` already asks for the one-line mutation on each new test. The survivors are the follow-up below.

---

## Assertion Ratchet

A test like `test_complexity_budget.py` counting weak assertion shapes per file.

**Requirements**:
- Given a `pytest.raises` without `match=`, a test with no `assert` or `raises`, or a test whose only assertion is `is not None` or `"<literal>" in`, should count it against its file's recorded budget.
- Given a file over its budget, should fail naming the new occurrences.
- Given a file under its budget, should tell you to lower the recorded number.

**Done 2026-11-28.** `tests/test_quality_ratchets.py` with an AST scanner in `tests/_quality_scan.py`, budgets in `tests/test_quality_budgets.json` (re-record with `FAB_TEST_RECORD_BUDGETS=1`). Two refinements: a `pytest.raises` whose caught exception (`as exc`) is asserted on counts as specific, and a test that checks by calling `assert_*`/`_assert_*`/`check_*` helpers or `mock.assert_*` counts as asserting. First count: 213 in 94 files (154 weak-only, 44 `raises` without `match`, 15 with no assertion; the 2026-11-15 scan's 18 counted helper-asserting tests too).

---

## Mock Ratchet

Count `patch(`, `monkeypatch.setattr` and `MagicMock` per test file against a recorded budget, so mocking stops growing.

**Done 2026-11-28.** Same test, kind `mocks`: every `patch` spelling, `monkeypatch.setattr`, and `Mock`/`MagicMock`/`AsyncMock`/`NonCallableMock`/`create_autospec`. First count: 1038 sites in 111 files (`test_invoke_playwright.py` leads with 57).

---

## Branch Coverage On Changed Lines

`--cov-branch` plus `diff-cover` on the PR diff, so an error branch that never runs is visible even when line coverage is 80%.

**Requirements**:
- Given a PR, should report uncovered branches on changed lines; whether it fails the build is decided after a week of reports.

**Done 2026-11-28.** `build.yml` runs both halves with `--cov-branch` and `-rs`, and on a PR writes `tools/changed_branch_coverage.py`'s table (changed lines never run, branches out of changed lines never taken) to the step summary, non-gating. diff-cover was not used: it reads line hits only, so it can't show a branch never taken; the script reads `coverage json`, which records `missing_branches`. `fetch-depth: 0` so the base branch is there to diff.

---

## Skips Fail In CI

**Requirements**:
- Given `FAB_TEST_REQUIRE_TOOLS=1`, should fail rather than skip a live test whose tool (PBIR Inspector, Tabular Editor) is missing, so `CONTRACT.*` rules can't go unverified in CI while the run stays green.
- Given a structural check that skips because a file is absent (`test_module_layering.py`), should fail instead; absence is the bug it guards.
- Given the CI run, should print skips (`pytest -rs`) and fail on any not on an allow-list.

**Done 2026-11-28.** `tests/_skip_policy.py`, loaded by `conftest.py`: under `FAB_TEST_REQUIRE_TOOLS=1` a skip fails unless its reason is on `ALLOWED_SKIPS` (today only `Windows only`, a limit of the runner). This one switch covers the first and third requirements: a missing PBIR Inspector, promptfoo, Node or credential is a skip like any other, so it fails. `live-ci.yml` sets it on both jobs, whose runners install every tool; `build.yml` doesn't (it installs no .NET or Node, so its tool skips are expected) and gains `-rs`. `test_module_layering.py` fails instead of skipping when a wrapper is gone.

---

## fab-test-pytest Skill

A short skill for writing and reviewing pytest tests here, used by `aidd-tdd` and `aidd-review` for Python.

**Requirements**:
- Given a new test, should name the one-line change in the source that would make it fail, and check it where cheap.
- Given a "does not contain X" assertion, should put X in the input or add a positive control.
- Given a boundary (`<=`, `<`, a range), should test a sample on each side.
- Given a rejection, should assert the reason (`match=`, or the message), not only that it failed.
- Given Python equality that hides type (`3 == 3.0`, `True == 1`), should compare `(type(v), v)`.
- Given a test that edits a fixture, should assert the edit took before acting on it.
- Given a compiled artifact (JSON Logic, SQL, YAML), should have one fast test that evaluates or snapshots it, not only a live run.
- Given a "does not raise" test, should have a paired test that it rejects bad input.
- Given a test name, should match what it asserts (`test_given_X_should_Y`).
- Given a mock, should prefer a real fixture under `tmp_path`; mocking is the exception, as `aidd-tdd` already says.

**Done 2026-11-28.** `.github/skills/fab-test-pytest/SKILL.md` (61 lines): the requirements as Constraints, `writeTest` and `reviewTests`. `aidd-workflow` loads it for any Python test work (Pre-Flight, the task and review rows), `aidd-review` names it as the Python test checklist, and `aidd.agent.md` lists it.

---

## Apply It To The Suite

Use the ratchets' first counts to fix the worst files outside PBIR, starting with the 18 tests with no assertion and the `is not None`-only tests.

**Done 2026-11-28.** All 15 tests with no assertion and the 3 whose only check was `is not None` now assert something that fails on a wrong answer: each "accepts" config test is paired with the near-miss it must reject (a typo'd key, the wrong type, the wrong case), with the reason matched, and their sibling `pytest.raises` gained `match=`; each "missing file doesn't raise" test checks no report was invented. Weak assertions 213 → 192. Two gaps found and left for a fix: `validate_config` accepts `format: xml` and an RDL overlay severity of `"loud"`. Review 2026-11-28: three of these ("missing report file doesn't raise") got an `assert not missing.exists()` that no plausible bug breaks; reverted, since each already fails by raising, and they stay in the budget.

---

## Quality Gates

Whole-repo ruff, every ratchet, the coverage floor, and the CI-env run.

## Review (2026-11-28)

An independent AIDD review found one blocking issue and seven should-fix; all fixed:

1. **Blocking:** `conftest.py` importing `tests._skip_policy` broke `test_conftest_zero_artifact.py`, which copies `conftest.py` into a sandbox; it now copies the policy and an `__init__.py` too.
2. About a third of the first baseline were false positives: a caught exception checked through a name (`m = str(exc.value)`) and exact sentences (`"exit 2 naming …" in out`). A `raises` now counts as specific when what it caught is read (`exc.value`, `str(exc)`), never a bare `assert exc`; a `"literal" in` check is weak only for a single word. Weak assertions 192 → 105.
3. Gaming: `isinstance`, `assert x` and `assert True` are now weak; `FAB_TEST_RECORD_BUDGETS=1` only lowers budgets, and raising one needs `=raise`, so a cleanup can't hide growth elsewhere in the JSON diff.
4. The summary step could still go red (`coverage json` with no data); it is `continue-on-error`.
5. The summary said "every changed line ran" for a PR touching only `tests/` and `tools/`; it now names changed files coverage doesn't measure, and drops branches out of lines that never ran.
6. `--cov-branch` in CI only meant a local review measured a different number: `branch = true` in `pyproject.toml` instead, and vision.md says branches count. Measured: fast half 87.06% with branches (88.69% lines only), so the 80% floor holds.
7. A module skipped whole (`importorskip`) bypassed the policy; `pytest_make_collect_report` now enforces it too, with a test.
8. Three near-vacuous asserts reverted (above).

Nits taken: the allow-list is anchored (`runs on Windows only$`); the tool prints `->`, not `→`, so a cp1252 console doesn't fail; a `+++` line inside a hunk no longer resets the file; the skill now says exactly what the ratchet counts. Not taken: `FAB_TEST_REQUIRE_TOOLS` with `FAB_TEST_LIVE_RECORD` (recording is a local act); `test_config_loader.py` is 703 lines (695 before this epic, already over its soft budget of 500; +8 here), under its hard one.

## Follow-ups

- `_slicer_rules.py`: one fast test that evaluates the compiled JSON Logic against a sample visual, so its 102 surviving mutants die without a live run (the skill's "compiled artifact" rule).
- `_slicer_calendar.py`: `_MAX_SPEC_NUMBER`'s boundary and the format loop's `continue`.
- `validate_config` accepts `format: xml` and an RDL overlay severity of `"loud"`.
- After a week of PR summaries, decide whether changed-line coverage gates.
- Enforce `FAB_TEST_REQUIRE_TOOLS` in `build.yml` once its Linux skips (no .NET, no Node, no credentials) are each on the allow-list or fixed.

**Quality gates, done 2026-11-28.** ruff clean; complexity and module-budget ratchets pass; fast half 3928 passed / 25 skipped (coverage with branches 87%); playwright half 207 passed / 16 skipped, total **89.79%** with branches (floor 80%); CI-env run 3928 passed. The 16 playwright skips are the live parity tests, which need `.fab-test/.env` credentials this worktree doesn't have (live CI runs them). No dependency changes, so the audit is unchanged.
