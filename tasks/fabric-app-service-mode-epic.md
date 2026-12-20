# Fabric App Service Mode Epic

**Status**: 📋 PLANNED — added 2026-12-15 (user: cover the command in every mode); starts after [Fabric App Static Analysis](fabric-app-static-analysis-epic.md). Partly probed 2026-12-15 from `fabric-app-1`, committed by Git integration to `working-area`; the probe still needs a full Rayfin app (data, auth, functions) deployed to `fab-test-working-area`.
**Goal**: `fab-test fabric-app` checks a deployed Fabric App's definition — its live configuration, its data API permissions and the website users actually download — the same way whether the definition comes from `--workspace`/`WS.Workspace/NAME` or from a `*.AppBackend` folder committed by Git integration, and says plainly which source checks a deployed app can't get.
**Version Bump**: the next public beta, per vision.md's beta rule.

## Overview

A deployed Fabric App (`AppBackend`) has a download, but not of its source. `fabric-app-1` in `fab-test-working-area` (Rayfin 2.1.0, an app over the `SampleModel-PQLAssert` semantic model through a `fabric-semanticmodel` connector) is committed by Git integration as `fabric-artifacts/rayfin/fabric-app-1.AppBackend/` holding `.platform` (type `AppBackend`, a real `logicalId`), `.fabric-app-metadata.json` (`packageVersions` for `@microsoft/rayfin-auth` and `@microsoft/rayfin-cli`), `rayfin.yml` and `frontend/static-app.zip` (the built website: `index.html`, one 3 MB `index-*.js`, CSS, locale chunks and `THIRD_PARTY_NOTICES.txt`). There's no `dab-config.json`, since its `data.enabled` is false; [Microsoft's docs](https://learn.microsoft.com/fabric/apps/source-control#fabric-app-structure-in-git) put it at `data/dab-config.json`, with one more per entity connector at `connectors/<name>/dab-config.json`, and say the export leaves out data connection settings. There's no TypeScript, `package.json`, lockfile or `node_modules`, so the type check, lint, supply chain, versions, budgets and the AUTH source rules can't run. Three checks can, and they matter most on what is actually deployed: the live `rayfin.yml`, who can read data through the deployed data API, and secrets in the bundle every user's browser receives (Vite copies each `VITE_*` value into it; `fabric-app-1`'s bundle carries a `pk-` publishable key, which SEC-03's allowlist must pass, and two `EVALUATE` queries, which the DAX Review epic could read here too). Without this epic, a deployed app gets nothing; the core epic only says so honestly.

Because a committed `*.AppBackend` folder and a `getDefinition` export are the same shape, one set of checks serves both, as `pbir` serves a committed `.Report` folder and an exported one. This follows the Service Targeting pattern (`_service_export.py`): export the item through `getDefinition` into the shape the analyzer reads, run the same checks, delete the export unless `--keep-export`. It follows `aidd-analyzer-contract`'s Modes constraints and Service Mode Parity decision 1: every check applies in each mode, or a finding names it.

Decisions to approve:

1. **Same rules, both modes.** A rule that can read the exported files runs on them with the same id, severity and overlay as on source: CFG-01 to CFG-08, CON-01, CON-02, CON-03, CON-05 and CON-09 on the exported `rayfin.yml`, read through the core epic's two-shape reader, SEC-03 on the unzipped `static-app.zip`. New DAB rules read every `dab-config.json` (`data/` and each `connectors/<name>/`) in both modes, if the probe finds it, or something that builds it, in the source project too; a DAB rule that can only run on the deployed app is marked so in the catalog.
2. **What can't apply is one finding, not silence.** A service run adds one `APP.unapplied` finding (core decision 12) listing the checks a deployed app has no input for (`types`, `lint`, DEP, VER, TS, BUD, AUTH, DAX, CON-04, CON-06 to CON-08, `baseline`, `audit`, `churn`), naming the fix: run `fabric-app` on the source project. A warning locally, an error under CI, as for every other unapplied check. Proposed alternative for the user: under CI, an error only when the run was asked for one of those checks by `--check`, since a service run never can; decided with task 1's result.
3. **Pairing a deployed app with its source** (analyzer contract, Modes): a committed `*.AppBackend` folder carries a real `logicalId` in `.platform`; a `getDefinition` export may zero it, as it does for a Report (probe 2026-11-28), so a `--workspace` app pairs by display name through the local item folder that records the identity, as `pbir` pairs a deployed report. How a source project records the name it deploys under is still open for the probe. A deployed app with no local project still gets the service checks; a name two local projects share is a finding.
4. **The bundle is scanned, never executed.** `static-app.zip` is unzipped into the run's temporary export folder with path-traversal and size limits (a zip slip or a zip bomb is refused with a finding, not followed), and only gitleaks reads it.

5. **Three ways in, one set of checks.** A `*.AppBackend` folder found by the shared search (core decision 13: an ordinary suffix, like `.Report`), `--workspace`, and `WS.Workspace/NAME` all run decision 1's checks on the same shape. `rayfin_version` comes from `.fabric-app-metadata.json`'s `packageVersions`; that file is optional (Microsoft's docs say so, and one of the two deployed `fab_app_capacity` items has none), so without it the version is `null`, never a finding.

DAB rules (to confirm against the probe's `dab-config.json`; names provisional). **Anonymous access has two severities** (decided 2026-12-16, user): Microsoft documents anonymous data access as a supported feature, off by default behind a tenant setting, with `read` for public reference data and `create` for feedback forms, so those two only warn (DAB-05); `update`, `delete` and `*` stay an error (DAB-01). Two rules, since a rule has one severity. DAB-03 and DAB-04 may never fire on an export, since it leaves out connection settings; drop whichever the probe shows can't.

| ID | Rule | Sev | Reads |
|---|---|---|---|
| DAB-01 | No entity grants `update`, `delete` or `*` to the `anonymous` role | error | dab-config.json |
| DAB-02 | No entity grants `*` (every action) to `authenticated` | warning | dab-config.json |
| DAB-03 | Development mode is off (`runtime.host.mode` is `production`) | error | dab-config.json |
| DAB-04 | No connection string with a literal secret; it comes from an environment variable | error | dab-config.json |
| DAB-05 | An entity grants `read` or `create` to the `anonymous` role: anyone with the URL can use it, so confirm it is meant to be public | warning | dab-config.json |

---

## Live probe

Record what a deployed app's definition holds, before any code. `fabric-app-1` (Rayfin 2.1.0, data off) is probed from its Git-integration commit (`working-area` branch, 3bbe461, 2026-12-15): the Overview records it. Still needed (user, 2026-12-15): a full Rayfin app with data, auth and functions, deployed to `fab-test-working-area` and committed the same way, so `dab-config.json` and the functions definition can be seen.

**Requirements**:
- Given `fabric-artifacts/rayfin/fabric-app-1.AppBackend/` on `working-area`, should record its parts (done 2026-12-15: `.platform`, `.fabric-app-metadata.json`, `rayfin.yml`, `frontend/static-app.zip`; no `dab-config.json`), and run every CFG rule against its `rayfin.yml` once the core epic's 2.x rules exist
- Given a full Rayfin app (the 2.x `todoapp` or `universal-app` template, data and auth on) deployed with `rayfin up` (`RAYFIN_TELEMETRY_OPTOUT=1`) and committed by Git integration, should record every part's path and size, and the same from `getDefinition`, and whether the two are byte-identical apart from `.platform`'s `logicalId`
- Given that app's `dab-config.json`, should record its roles and permissions for the template's entities, and whether the source project has it or builds it (which decides decision 1 for DAB rules)
- Given its `static-app.zip`, should record whether a `VITE_*` value set at build time appears in it (a planted, generated value, never a real secret)
- Given the deployed item's display name, should record how it relates to the source project (folder name, any name in `rayfin.yml` or `package.json`), for decision 3
- Given a source project with `workspaceId: ${WS_ID}` and `itemId: ${ITEM_ID}` in a connector, deployed with `rayfin up --env-file`, should record whether the deployed `rayfin.yml` holds the substituted GUIDs. Expected yes: Microsoft's docs say every string value is interpolated, and `rayfin up` 2.1.0 does so before it validates connectors. A yes makes CFG-09 a warning naming `${VAR}` and `--env-file`; a no makes it `info`
- Given that app promoted from a development to a test workspace by a deployment pipeline, should record which model its connector targets afterwards. Expected the development one: Microsoft's docs warn that copying a definition "doesn't guarantee that external dependencies are remapped"
- Given the workspace's item list, should select by REST `type` `AppBackend` only, never by "app" in a name or portal label; a test with a stubbed list holding an `AppBackend` and a Power BI report should select only the first, and `WS.Workspace/NAME` naming a non-`AppBackend` item should exit 2 naming its type
- Given a service principal with Viewer, Contributor and no access, should record which can call `getDefinition`, for the readiness message
- Given the probe's results, should settle decisions 1–3 and rewrite the DAB rules from what was found; delete any items deployed only for the probe afterwards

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
- Given a deployed app whose semantic model connector has `auth.type: application`, should fire CON-01 as the source run does; given its `version: 1` as a number, should not fire CON-03
- Given a deployed connector with literal GUIDs, should never fire CFG-09, which reads source only
- Given a bundle holding a planted token (generated at test time), should fire SEC-03 naming the file inside the zip and the item, redacted in every output; given the same bundle without it, nothing (control)
- Given the probe's `dab-config.json` with `anonymous` granted `read` or `create`, should fire DAB-05 as a warning and not DAB-01, and exit 0; given `update`, `delete` or `*`, should fire DAB-01 and exit 1; given `read` and `delete` on one entity, should fire each rule once, naming its action; given `authenticated` only, should fire neither
- Given `rules.fabric_app` disabling CFG-03 with a reason, should apply in the service run exactly as locally
- Given a service run, should add one `APP.unapplied` finding per decision 2, listing the checks a deployed app can't get and naming the source-project run as the fix

---

## Pairing and mode parity

Decision 3, and proof that each mode applies every check it can.

**Requirements**:
- Given `fabric-artifacts/rayfin/fabric-app-1.AppBackend/` checked locally and `fab-test-working-area.Workspace/fabric-app-1` checked via the service, should give the same CFG and SEC-03 findings (decision 5)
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
- Given the same section, should carry a "Before you release" checklist of what no offline rule can prove, each with how to check it: the deployed URL returns 401 when signed out, unless the app is meant to be public; a connector that `rayfin up --json` reports as `skipped` is checked by a real query as a signed-in user, since a skip isn't a pass; the signed-in tenant can see the target workspace before deploying; each connector targets this environment's item after a promotion; and breakdown totals equal the overall total, as a `fab-test pql-test` test on the model
- Given the README, QUICK-VALIDATION, the fab-test skill in SudoLang and its byte-identical packaged copy, `targeting-and-discovery.md`, `fab-test.schema.json` (DAB settings) and the CHANGELOG, should be updated; `fab-test skill --show` should report an installed copy `current` after reinstalling
- Given the pipeline caller, should ship a snippet for a post-deploy job running `fabric-app --workspace` with a service principal from secrets, separate from the pull-request job, which has none (core decision 4)
- Given the version, should bump to the next beta and re-stamp the skill's frontmatter

---

## Quality gates

Always last; nothing follows it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, `tests/test_quality_ratchets.py`, `tests/test_analyzer_contract_parity.py`, the coverage floor on the full suite, and the CI-environment run with `GITHUB_ACTIONS=true CI=true` (vision.md, Definition of Done)
- Given the deployed fixtures, should run `fabric-app` through the installed CLI locally, with `--workspace`, with `WS.Workspace/NAME` and via `all --workspace`, and the live parity test in `live-ci.yml`, recording each outcome here
