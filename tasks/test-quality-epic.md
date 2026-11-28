# Test Quality Epic

**Status**: 🔄 IN PROGRESS 2026-11-28 on `feature/test-quality`. The user asked for this epic to be built while away (2026-11-28), so decisions 1-4 are applied **provisionally** and still await the user's review.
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

**Done 2026-11-28.** All 15 tests with no assertion and the 3 whose only check was `is not None` now assert something that fails on a wrong answer: each "accepts" config test is paired with the near-miss it must reject (a typo'd key, the wrong type, the wrong case), with the reason matched, and their sibling `pytest.raises` gained `match=`; each "missing file doesn't raise" test checks no report was invented. Weak assertions 213 → 192. Two gaps found and left for a fix: `validate_config` accepts `format: xml` and an RDL overlay severity of `"loud"`.

---

## Quality Gates

Whole-repo ruff, every ratchet, the coverage floor, and the CI-env run.
