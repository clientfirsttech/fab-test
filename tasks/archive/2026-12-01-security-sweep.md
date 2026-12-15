# Security Sweep Epic

**Status**: ✅ COMPLETED (2026-12-01). Merged to `dev` in #84 and to `main` in #85; the first live run passed with the GitHub App. Decisions 1-6 were applied provisionally on 2026-11-29 and accepted when the user merged and closed the epic.
**Goal**: a vulnerability in a pinned dependency is found within a day, fixed on `dev` by a bot, and offered to `main` as a PR for the user's review.

**Decisions** (applied provisionally 2026-11-29; accepted 2026-12-01):

1. **A scheduled workflow, not Dependabot security updates.** Dependabot's security PRs always target the default branch (`main`), which skips `dev`. `security-sweep.yml` runs `pip-audit` on `dev`'s `uv.lock` every day and fixes on `dev`.
2. **Daily at 05:00 UTC, plus by hand.** A schedule only fires from the default branch's copy of the workflow, so the sweep starts once this reaches `main`, and it checks out `dev` explicitly.
3. **The smallest fix:** each vulnerable package moves to the lowest version that fixes all of its advisories (`uv lock -P pkg==version`), not to the latest release. Anything still vulnerable after the lock, or without a fixed version, goes in one `security` issue, which each run updates rather than duplicates.
4. **The fix PR into `dev` merges itself only when `dev` requires checks.** The sweep enables auto-merge only if `dev`'s branch rules require status checks. Today `dev` has no rules and auto-merge is off for the repo, so the PR waits for review. Protecting `dev` and allowing auto-merge makes it automatic with no code change.
5. **A GitHub App token, not `GITHUB_TOKEN`.** PRs opened with `GITHUB_TOKEN` trigger no workflows, so `build.yml` would never run on the bot's PR. The App gets Contents, Pull requests and Issues write on `fab-test` only. Without it, the sweep fails red and names the variable and secret to add, since a security check that quietly stops running is worse than a red one.
6. **Dependabot version updates target `dev`** (`target-branch: dev`), still weekly. Routine bumps are not urgent; the daily sweep covers security.

Repo settings the user turns on, not code: Dependabot alerts, secret scanning with push protection, CodeQL default setup (all free on a public repo).

## Overview

WHY: `pip-audit` runs only on a push or PR (`build.yml`), so an advisory published against an unchanged `uv.lock` stays unseen until someone pushes. Dependabot alerts are off, and its version updates go to `main`, past `dev`. The user wants vulnerabilities found sooner, fixed on `dev`, and promoted to `main` only after their review.

---

## Fix Planner

`tools/security_sweep.py plan`: from `pip-audit --format json`, the `uv lock -P` arguments that fix each package with the smallest move.

**Requirements**:
- Given a package with several advisories, should pick the lowest version that fixes every one of them, above the installed version.
- Given an advisory with no fixed version, should leave the package out of the plan and list it as unfixable.
- Given an audit with no vulnerabilities, should print nothing, so the workflow stops early.
- Given audit output that isn't pip-audit JSON, should exit 2 naming the file, never report "nothing to fix".

**Done 2026-11-29.** `tools/security_sweep.py plan`, tested on real pip-audit output (`tests/fixtures/security-sweep/audit-before.json`: requests, urllib3 and idna at old pins, 16 advisories). An advisory can list fixes on several release lines (urllib3: `1.26.17, 2.0.6`), so the planner stays on the installed major version when one of its fixes is there, and flags a move to a new major in the PR. `uv lock --upgrade-package=pkg==version` sets that exact version (checked with uv 0.10.9).

---

## Sweep Report

`tools/security_sweep.py report`: compares the audits before and after the lock and writes the PR and issue text.

**Requirements**:
- Given a fixed package, should show it in the PR body with its old and new version and each advisory ID it closes.
- Given a vulnerability still present after the lock, should name it in the issue body, with the fixed versions if there are any, and leave the issue title stable so a re-run updates the same issue.
- Given `dev`'s branch rules, should allow auto-merge only when a rule requires status checks.

**Done 2026-11-29.** `report` and `auto-merge`, same file. The issue closes itself when a run finds `dev` clean.

---

## Sweep Workflow

`.github/workflows/security-sweep.yml`: audit `dev`, lock the fix, re-audit, push `security/sweep`, open or update its PR to `dev`, and open or update the issue.

**Requirements**:
- Given the schedule, should check out `dev`, not the default branch it runs from.
- Given no App configured, should fail naming `SECURITY_BOT_APP_ID` and `SECURITY_BOT_PRIVATE_KEY`.
- Given a fix PR already open, should force-push the branch and edit that PR, never open a second one.
- Given a pull request that changes the sweep, should run it as a dry run (audit, plan, lock, report, no push), so the workflow is proven on every change to it.
- Given the workflow, should ask only for the token permissions it uses.

**Done 2026-11-29.** If locking every fix at once fails, each is retried alone, so one conflicting fix doesn't block the rest. Structure tests in `tests/test_security_sweep_workflow.py`; one was checked by removing a write step's PR guard and watching it fail. actionlint couldn't run here (installing it was refused), so the dry run on this PR is its first real check.

---

## Promote To Main

When a `security/sweep` PR merges into `dev`, open a `dev` → `main` PR for review, or comment on the one already open.

**Requirements**:
- Given an open `dev` → `main` PR, should comment that it now carries the security fix, not open a second.
- Given no open `dev` → `main` PR, should open one labelled `security`, asking for review.

**Done 2026-11-29.** The `promote` job in the same workflow, run on each `uv.lock` push to `dev` and daily. It finds the sweep's own commits in `main..dev` by their title, and comments once per set of fixes (a hash marker in the comment).

---

## Dependabot Into Dev

Point both Dependabot ecosystems at `dev`.

**Requirements**:
- Given `dependabot.yml`, should give every ecosystem `target-branch: dev`.

**Done 2026-11-29.** Follow-up: Dependabot's `pip` ecosystem reads `pyproject.toml`, not `uv.lock`; its `uv` ecosystem would bump the lock too.

---

## Documentation

`docs/SECURITY-SWEEP.md` (creating the App, the repo settings, what each run does), linked from the README; `aidd-review` points to it.

**Requirements**:
- Given a maintainer with no context, should get from the doc to a working sweep without reading the workflow.

**Done 2026-11-29.** Human: `docs/SECURITY-SWEEP.md` (the App, the repo settings, auto-merge, a table of what goes wrong), linked from the README. Pipeline: the workflow itself. Agent: `aidd-review` names the sweep next to its own audit. No `src/` change, so no version bump.

---

## Live Proof

Run the sweep by hand once it is on `main` (`gh workflow run security-sweep.yml`) and record the run.

**Requirements**:
- Given a real run, should audit, report and leave no duplicate PR or issue on a second run.

**Done 2026-12-01.** Dry run on #84 (no token, PR head checked out without credentials): `pip-audit` found nothing, and every write step and the App token step were skipped. First live run after #85 reached `main` ([run 46735137827](https://github.com/clientfirsttech/fab-test/actions/runs/46735137827), `workflow_dispatch`): the App token was issued in both jobs, `sweep` audited `dev` ("No known vulnerabilities found", "Nothing to fix by locking; no PR."), `promote` found no fix waiting for `main`, and the run left no `security` PR, issue or `security/sweep` branch. `dev` had nothing to fix, so the write path (push, PR, auto-merge against the `dev` ruleset, issue, `dev` → `main` PR) first runs on a real advisory; whether an App push needs the Workflows permission after `dev` changes a workflow is settled then (`docs/SECURITY-SWEEP.md`, troubleshooting).

Repository settings done by the user: the App (owned by the org, installed on `fab-test` only), Dependabot alerts, secret scanning with push protection, CodeQL default setup, auto-merge, auto-deleted head branches, and a `dev` ruleset requiring `build`, `Tests` and `Lint (ruff)`. CodeQL's first scan found 22 alerts in existing code; #83 fixed the five real ones, and the rest are for triage in the Security tab.

---

## Quality Gates

Whole-repo `ruff check .`, the complexity and module-budget ratchets, the quality ratchets, coverage on the full suite, and the CI-env run.

## Review (2026-11-29)

An independent AIDD review found no security issue (no `${{ }}` in a `run:`, every write and the App token unreachable from a pull request, the default token read-only), one blocking and six should-fix; all fixed:

1. **Blocking:** the planner took the highest of each advisory's lowest fix, which can sit on another release line: django 4.1.5 with A = `4.1.13, 4.2.7` and B = `4.2.5` got 4.2.5, still open to A. It now tries each candidate, lowest first and the installed major before the next, and takes the first that is past every advisory's fix on its own major.minor line. Tests: that case and urllib3's `2.0.3` near-miss.
2. The one-at-a-time retry restored HEAD's `uv.lock` after a failure, discarding fixes that had locked; it now keeps the last good lock.
3. A lock that changed but fixed nothing (a package dropped) gave an empty title and failed `git commit`; the PR step now goes by what the report counts fixed, and a dropped package counts as fixed ("removed").
4. Every run force-pushed a new commit, rerunning `build.yml` on the open PR; it now pushes only when the tree differs from the branch.
5. The promote job's new PR had no marker, so the next day's run commented the same list; the marker is in the body too.
6. A push resetting `security/sweep` past a workflow change may be refused without the Workflows permission (unverified); the doc says what to do.
7. Rulesets only: classic branch protection isn't read; the doc says so.

Nits taken: tools pinned (`pip-audit==2.9.0`, `uv==0.10.9`) and no token left in `.git/config` for a package build (the push passes it); pip-audit fails the step on any exit but 1; a stale fix PR closes when `dev` is clean; the auto-merge notice says it couldn't be enabled rather than guessing why; a package held back by one unfixed advisory is explained in the issue; the doc says the script's command line must reach `main` with the workflow. Not taken: SHA-pinning `create-github-app-token` (the repo pins actions by tag; Dependabot updates them).

Run locally on this branch's `uv.lock`: pip-audit finds nothing, `plan` prints nothing, `report` opens no issue, as the PR's dry run should.

## Quality Gates (2026-11-29)

- `ruff check .`: clean.
- Fast half (`-n auto -m "not playwright" --cov`): 3986 passed, 25 skipped. Playwright half (`--cov-append --cov-fail-under=80`): 207 passed, 16 skipped (no credentials in the worktree); coverage 89.79%. The sweep lives in `tools/`, outside the measured `src/fab_test`.
- CI env (`GITHUB_ACTIONS=true CI=true`): 3986 passed.
- Complexity, module-budget and quality ratchets: pass (in the fast half).

All tasks done.
