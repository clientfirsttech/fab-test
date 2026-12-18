# Fabric App Time-Dependent Checks Epic

**Status**: 📋 PLANNED — split from [Fabric App Static Analysis](fabric-app-static-analysis-epic.md) 2026-12-15 (its decision 9, and its Rayfin drift check task); starts after it ships. All decisions recorded 2026-12-15.
**Goal**: `fab-test fabric-app --check audit` and `--check churn` give a Fabric App AIDD's `npmAuditBeforeLog` gate and `aidd churn` hotspots, marked as verdicts that change with the date; a weekly drift check catches a Rayfin release that silently changes what the rules report.
**Version Bump**: the next public beta, per vision.md's beta rule.

## Overview

The core epic's checks give the same verdict for the same commit. `npm audit` and `aidd churn` don't: a new advisory or another month of history changes the answer without a code change. So they run only when named, and say so. The drift check is the same idea applied to fab-test itself: Rayfin moves fast (its older templates already break its current agent rules), and a rule that silently stops firing on a new template is only found by re-scaffolding on a schedule.

Decisions:

1. **Audit** (carried over): `--check audit` runs `npm audit --json` and fails on any vulnerability (AIDD's `npmAuditBeforeLog`; threshold in `rules.fabric_app.settings.audit.level`). Each finding is rule `audit:vulnerability` with the advisory id (`GHSA-…`) in its own `advisory` key: a rule id is stable, never per instance (analyzer contract; review 2026-12-15).
2. **Churn** (carried over): `--check churn` runs `aidd churn --json` from fab-test's pinned toolchain and reports hotspots over the review thresholds as `churn:hotspot` warnings. Both checks stamp `time_dependent: true` on the envelope, and the summary says so.
3. **`default` is a name in the `--check` list** (decided 2026-12-15, user): `--check default,audit` runs the default set plus `audit`, documented with one example. It needs no new syntax, and an agent reads it as written. Rejected: `--check +audit` (new syntax) and names only (the caller would copy the default set, and miss checks added later).
4. **When the registry can't be reached**, `--check audit` writes an error envelope and exits 1, naming the host and the fix: a tool failure, not a usage error (exit 2 is usage; CLI convention C4, analyzer contract; review 2026-12-15).
5. **One retry layer**: npm retries its own registry requests, so fab-test doesn't wrap `npm audit` in a retry; it maps npm's error code to one sentence (`aidd-polite-http`).

---

## Time-dependent checks

`--check audit` and `--check churn` per decisions 1–5.

**Requirements**:
- Given any advisory, should fail with an `audit:vulnerability` finding naming package, severity, advisory id and URL, and the fixed version; given `rules.fabric_app.settings.audit.level: high`, should fail at high and critical, and report a moderate advisory as a warning
- Given npm `ENOTFOUND`, `ECONNRESET`, a registry 5xx or `E401`, each from a stubbed `npm audit`, should write an error envelope and exit 1 with one sentence naming the registry host, npm's code and the fix (proxy, `npm login`, `npm config get registry`); never npm's JSON, the command line, or a token from `.npmrc`; and fab-test makes exactly one `npm audit` call
- Given `npm audit` still running at the run's `--timeout`, should stop it and say so, not wait past the budget
- Given a shallow clone, `--check churn` should add `APP.unapplied` for `churn` naming `fetch-depth: 0` (core decision 12) rather than score a truncated history
- Given files at and over `aidd churn`'s review thresholds (Cx 9 and 10, LoC 400 and 401, density 35% and 34%), should produce a `churn:hotspot` warning only over them, with its score and the dominant signal
- Given the core epic's no-network, no-history test, should extend its control: the same detector catches `--check audit` contacting the registry and `--check churn` reading git history
- Given either check, should stamp `time_dependent: true` on the envelope, and the summary should mark the verdict as date-dependent; given neither, the key should be absent or `false`
- Given `--check default,audit`, should run the default set plus `audit`; given `--check defualt,audit`, should exit 2 with `did you mean 'default'`

---

## Rayfin drift check

`tools/refresh_rayfin_fixtures.py`, modelled on `tools/generate_rdl_fixtures.py`: re-scaffold each fixture's template with the latest `create-rayfin` and compare what the rules report, so a Rayfin change that silently breaks a rule is caught on a schedule, never in PR CI.

**Requirements**:
- Given each fixture's `FIXTURE.md` command, should scaffold the same template with the latest `create-rayfin` into a temporary folder (never into `fabric-artifacts/`), with `RAYFIN_TELEMETRY_OPTOUT=1`, then run `fab-test fabric-app` on it
- Given the findings, should diff them by rule and file against the fixture's "Expected findings" table and print each added or vanished rule, plus the old and new Rayfin versions
- Given no difference, should exit 0; given one, should exit 1 and name the two fixes: update the rule, or refresh the fixture with `--write`
- Given the same Rayfin release, should compare its connector catalog with the core epic's connector table (types, auth, operations, required fields, packages) and report each difference, since a new type would otherwise only show as an `info` finding in users' runs
- Given `--write`, should replace the committed fixture with the new scaffold (keeping `FIXTURE.md`, with its command, date and versions updated) so the change lands as one reviewable commit
- Given a GitHub Actions workflow, should run the check weekly and on manual dispatch on Node 24, open no PR itself, and fail the run so a maintainer sees it
- Given a Rayfin version that refuses the current Node (create-rayfin 1.36.2 supports 20/22/24 only), should report that as the drift, not crash
- Given `npm create` failing to reach the registry, should say so in one sentence and exit 2 (the check couldn't run), distinct from drift's exit 1

---

## Documentation

All three callers, per vision.md's Definition of Done, plus the maintainer.

**Requirements**:
- Given `docs/FABRIC-APP-RULES.md`, should explain why `audit` and `churn` are opt-in and what `time_dependent` means for a verdict
- Given the pipeline caller, should ship GitHub Actions and Azure DevOps snippets for a nightly job running `--check default,audit,churn` with `fetch-depth: 0`, read-only permissions and no secrets
- Given the maintainer caller, should document the drift check in `docs/RELEASE.md`: when it runs, how to read its diff, and when to `--write`
- Given the README, QUICK-VALIDATION, the fab-test skill in SudoLang and its byte-identical packaged copy, `fab-test.schema.json` (`settings.audit.level`) and the CHANGELOG, should be updated; `fab-test skill --show` should report an installed copy `current` after reinstalling
- Given the version, should bump to the next beta and re-stamp the skill's frontmatter

---

## Quality gates

Always last; nothing follows it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, `tests/test_quality_ratchets.py`, `tests/test_analyzer_contract_parity.py`, the coverage floor on the full suite, and the CI-environment run with `GITHUB_ACTIONS=true CI=true` (vision.md, Definition of Done)
- Given a fixture, should run `fab-test fabric-app --check audit,churn` through the installed CLI, and the drift check once by hand, recording both outcomes here
