# Fabric App Service Mode Epic

**Status**: 📋 PLANNED — added 2026-12-15 (user: cover the command in every mode); starts after [Fabric App Static Analysis](fabric-app-static-analysis-epic.md). Task 1 is a live probe that needs a Rayfin app deployed to a test workspace; every later task depends on what it finds.
**Goal**: `fab-test fabric-app --workspace` and `WS.Workspace/NAME` check a deployed Fabric App's live configuration, its data API permissions and the website users actually download, and say plainly which source checks a deployed app can't get.
**Version Bump**: the next public beta, per vision.md's beta rule.

## Overview

A deployed Fabric App (`AppBackend`) has a download, but not of its source. Per the core epic's discovery (2026-10-10, not yet confirmed live), Fabric's `getDefinition` returns `rayfin.yml`, `dab-config.json`, `static-app.zip` (the built website) and `.platform`. There's no TypeScript, `package.json`, lockfile or `node_modules`, so the type check, lint, supply chain, versions, budgets and the AUTH and DAX source rules can't run. Three checks can, and they matter most on what is actually deployed: the live `rayfin.yml`, who can read data through the deployed data API, and secrets in the bundle every user's browser receives (Vite copies each `VITE_*` value into it). Without this epic, `--workspace` gives a Fabric App nothing; the core epic only says so honestly.

This follows the Service Targeting pattern (`_service_export.py`): export the item through `getDefinition` into the shape the analyzer reads, run the same checks, delete the export unless `--keep-export`. It follows `aidd-analyzer-contract`'s Modes constraints and Service Mode Parity decision 1: every check applies in each mode, or a finding names it.

Decisions to approve:

1. **Same rules, both modes.** A rule that can read the exported files runs on them with the same id, severity and overlay as on source: CFG-01 to CFG-08 on the exported `rayfin.yml`, SEC-03 on the unzipped `static-app.zip`. New DAB rules read `dab-config.json` in both modes, if the probe finds it, or something that builds it, in the source project too; a DAB rule that can only run on the deployed app is marked so in the catalog.
2. **What can't apply is one finding, not silence.** A service run adds one `APP.unapplied` finding (core decision 12) listing the checks a deployed app has no input for (`types`, `lint`, DEP, VER, TS, BUD, AUTH, DAX, `baseline`, `audit`, `churn`), naming the fix: run `fabric-app` on the source project. A warning locally, an error under CI, as for every other unapplied check. Proposed alternative for the user: under CI, an error only when the run was asked for one of those checks by `--check`, since a service run never can; decided with task 1's result.
3. **Pairing a deployed app with its source** (analyzer contract, Modes): by display name through the local project, as `pbir` pairs a deployed report, because an export carries no stable identity. The local project's name is the one `rayfin.yml` deploys under, which the probe confirms. A deployed app with no local project still gets the service checks; a name two local projects share is a finding.
4. **The bundle is scanned, never executed.** `static-app.zip` is unzipped into the run's temporary export folder with path-traversal and size limits (a zip slip or a zip bomb is refused with a finding, not followed), and only gitleaks reads it.

DAB rules (to confirm against the probe's `dab-config.json`; names provisional):

| ID | Rule | Sev | Reads |
|---|---|---|---|
| DAB-01 | No entity grants any action to the `anonymous` role | error | dab-config.json |
| DAB-02 | No entity grants `*` (every action) to `authenticated` | warning | dab-config.json |
| DAB-03 | Development mode is off (`runtime.host.mode` is `production`) | error | dab-config.json |
| DAB-04 | No connection string with a literal secret; it comes from an environment variable | error | dab-config.json |

---

## Live probe

Deploy each `rayfin-*` fixture to a test workspace with `rayfin up`, export it, and record what comes back, before any code. This is the step that needs a Rayfin app in the workspace. The test workspace already holds `fabric-app-1`, an app built from a Power BI Desktop report, not a Rayfin project (user, 2026-12-15): the probe uses it as the near miss that service mode must never pick up.

**Requirements**:
- Given the test workspace, should list its items with their REST `type` and record the types of `fabric-app-1` and of each deployed Rayfin app, so service mode exports by type (`AppBackend` only), never by "app" in a name or portal label
- Given `fabric-app-1`, should record whether `getDefinition` works on it and what it returns, and `fabric-app --workspace` must not export or check it; a test with a stubbed item list holding both kinds should select only the `AppBackend` one
- Given `fabric-app-1` targeted by name (`WS.Workspace/fabric-app-1`), should exit 2 naming its type and saying it isn't a Rayfin Fabric App, never report a pass for an item it didn't check
- Given each fixture deployed with `rayfin up` (`RAYFIN_TELEMETRY_OPTOUT=1`), should call `getDefinition` on the `AppBackend` item and record every part's path and size in this epic, confirming or correcting the core epic's list
- Given the exported `rayfin.yml`, should record whether it equals the source file, and which CFG rules give the same verdict on both
- Given `dab-config.json`, should record its roles and permissions for the template's entities, and whether the source project has it or builds it (which decides decision 1 for DAB rules)
- Given `static-app.zip`, should record its layout, and whether a `VITE_*` value set at build time appears in it (a planted, generated value, never a real secret)
- Given the deployed item's display name, should record how it relates to the local project (folder name, `rayfin.yml` name), for decision 3
- Given a service principal with Viewer, Contributor and no access, should record which can call `getDefinition`, for the readiness message
- Given the probe's results, should settle decisions 1–3 and rewrite the DAB rules from what was found; delete the deployed items afterwards

---

## Export

`AppBackend` through `_service_export.py`, as Service Targeting exports the other types.

**Requirements**:
- Given `SERVICE_ITEM_TYPES`, should map `fabric_app` to `AppBackend`, and `ANALYZER_SCOPES` should let `fabric_app` take `workspace` (`tests/test_target_scopes.py`)
- Given `fabric-app --workspace X`, should export every `AppBackend` item in X (refusing over `ENUMERATION_LIMIT`, as the others do); given `X.Workspace/Sales`, only that one
- Given `static-app.zip` with an entry outside the export folder (`../x`) or expanding past the size limit, should refuse it with a finding naming the item, and extract nothing from it
- Given the run ends, should delete the export unless `--keep-export`, and a kept export should be redacted in place as the others are
- Given `getDefinition` 401 once, 403, 404, 429 `RequestBlocked` with `Retry-After`, a 5xx, a DNS failure and a non-JSON 200, each from a stubbed transport, should behave as `aidd-polite-http`'s classes say: one token refresh, final 4xx after one request, `Retry-After` as a floor, one sentence naming the host, the `errorCode` and the fix; reuse `_http_policy.py`, and don't extend `fabric_service_client.py`'s known gaps (one request, no retry, no `errorCode` in the message)
- Given `doctor --analyzer fabric-app` with a workspace configured, should report credentials and workspace access as the other service analyzers do, and never call `getDefinition`

---

## Service checks

CFG on the exported `rayfin.yml`, SEC-03 on the bundle, and the DAB rules, per decision 1.

**Requirements**:
- Given a deployed app with `password.enabled: true`, should fire CFG-01 with the same id, severity and message as the source run, naming the deployed item
- Given a bundle holding a planted token (generated at test time), should fire SEC-03 naming the file inside the zip and the item, redacted in every output; given the same bundle without it, nothing (control)
- Given the probe's `dab-config.json` with `anonymous` granted `read`, should fire DAB-01; given `authenticated` only, should pass
- Given `rules.fabric_app` disabling CFG-03 with a reason, should apply in the service run exactly as locally
- Given a service run, should add one `APP.unapplied` finding per decision 2, listing the checks a deployed app can't get and naming the source-project run as the fix

---

## Pairing and mode parity

Decision 3, and proof that each mode applies every check it can.

**Requirements**:
- Given a deployed app whose name matches one local project, should pair them, and the summary should name both
- Given a name two local projects share, should add a finding naming both, as `pbir`'s `CONTRACT.unapplied` does
- Given `tests/test_analyzers_live.py`, should run `fabric-app` on a fixture locally and with `--workspace` against the deployed copy, comparing CFG, SEC-03 and DAB findings item by item, with any difference recorded in `_KNOWN_GAPS` (empty when this epic closes)
- Given `live-ci.yml`, should deploy nothing itself: the fixtures stay deployed in the `fabric-demo` workspace, opted in by a workspace variable as other paid-capacity tests are (Live Integration Per Command decision 3)
- Given `--workspace` with `all`, should run `fabric-app` in service mode and drop the core epic's `all --workspace` unapplied finding

---

## Documentation

All three callers, per vision.md's Definition of Done.

**Requirements**:
- Given `docs/FABRIC-APP-RULES.md`, should add a "Deployed apps" section: what the download holds, which checks run on it and why the others can't, and that a passing service run is not a passing source run
- Given the README, QUICK-VALIDATION, the fab-test skill in SudoLang and its byte-identical packaged copy, `targeting-and-discovery.md`, `fab-test.schema.json` (DAB settings) and the CHANGELOG, should be updated; `fab-test skill --show` should report an installed copy `current` after reinstalling
- Given the pipeline caller, should ship a snippet for a post-deploy job running `fabric-app --workspace` with a service principal from secrets, separate from the pull-request job, which has none (core decision 4)
- Given the version, should bump to the next beta and re-stamp the skill's frontmatter

---

## Quality gates

Always last; nothing follows it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, `tests/test_quality_ratchets.py`, `tests/test_analyzer_contract_parity.py`, the coverage floor on the full suite, and the CI-environment run with `GITHUB_ACTIONS=true CI=true` (vision.md, Definition of Done)
- Given the deployed fixtures, should run `fabric-app` through the installed CLI locally, with `--workspace`, with `WS.Workspace/NAME` and via `all --workspace`, and the live parity test in `live-ci.yml`, recording each outcome here
