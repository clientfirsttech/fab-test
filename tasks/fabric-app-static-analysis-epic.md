# Fabric App Static Analysis Epic

**Status**: 🔄 IN PROGRESS — fixtures and tool proof done for Rayfin 1.x (2026-10-11); decisions recorded (2026-10-12); AIDD-reviewed against `main`'s skills and split into this core epic plus four follow-ups (2026-12-15); a real deployed app (`fabric-app-1`, Rayfin 2.1.0) showed `AppBackend` is in Git integration and that the deployed `rayfin.yml` differs from the source one, so a 2.x fixture comes before the CFG rules (2026-12-15); proposals A–E reviewed against Rayfin 2.1.0 and a second real app, adding CON-01 to CON-09 and VER-05 and correcting CFG-03, CFG-06, AUTH-01, AUTH-05 and VER-02 (2026-12-15). First code slice built 2026-12-16, off by default behind `FAB_TEST_ENABLE_FABRIC_APP`: discovery, the rule catalog and its overlay, CFG-01 to CFG-08, and CON-01, 02, 03, 05 and 09.
**Goal**: `fab-test fabric-app` gives a Fabric App (Rayfin project) a local, deterministic quality and security gate on AIDD's conventions — Rayfin configuration and source rules, secrets, supply chain, versioning, TypeScript, the project's own linter, and file and complexity budgets.
**Version Bump**: the next public beta in the `1.10.0bN` series (`dev` is at `1.10.0b10`), per vision.md's beta rule; MINOR once the beta series ends.
**Follow-ups**, each after this epic ships: [Fabric App DAX Review](fabric-app-dax-review-epic.md), [Fabric App Baseline Lint](fabric-app-baseline-lint-epic.md), [Fabric App Time-Dependent Checks](fabric-app-time-dependent-checks-epic.md) (`audit`, `churn` and the Rayfin drift check), [Fabric App Service Mode](fabric-app-service-mode-epic.md) (`--workspace` on a deployed app).

## Overview

Fabric Apps (REST type `AppBackend`, portal "App (preview)") have no Fabric-side validation, and each repository hand-rolls lint, budget, audit and versioning scripts that drift: clientfirsttech/pq-lint has `check-file-budget.ts` (800 lines, no allowlist), `npx aidd churn` and an `npmAuditBeforeLog` gate; pqer-website has only Biome's recommended rules; Rayfin's own template ships ESLint with `react-hooks` but no accessibility, XSS, security, secret or supply-chain checks. Rayfin has no `check`/`validate` command (`rayfin up --dry-run` resolves the workspace, so it is not offline), yet its agent rules are statically checkable. **Correction (2026-12-15):** `AppBackend` *is* in Fabric Git integration. The `fab-test-working-area` workspace commits `fabric-artifacts/rayfin/fabric-app-1.AppBackend/` to the `working-area` branch with `.platform` (a real `logicalId`), `.fabric-app-metadata.json` (Rayfin `packageVersions`), `rayfin.yml` and `frontend/static-app.zip`. That folder is the deployed definition, built output, not source; there's no `dab-config.json` while `data.enabled` is false. So a repository can hold two shapes of the same app: the **source project**, found by `rayfin/rayfin.yml`, which this epic checks, and the **item folder** `*.AppBackend`, found by its suffix like every other Fabric item. The two hold different `rayfin.yml` files: Microsoft's docs say the exported one "represents runtime configuration, not a copy" of the source. The item folder is what the [Service Mode](fabric-app-service-mode-epic.md) epic checks the same way it checks a `--workspace` export (decision 2). Every default check reads only the commit, the lockfile and `node_modules`: same input, same verdict. Journey: [plan/story-map/fabric-app-static-analysis.yaml](../plan/story-map/fabric-app-static-analysis.yaml).

Since Core Module Split (archived 2026-11-05), `fab_test_registry.py` (346 lines), `fab_test_execution.py` (740) and `_command_builders.py` (542) have room for the registration, though `fab_test_execution.py` is close to the 800-line hard budget (counts updated 2026-12-16, after merging `dev`'s notebook analyzer). `fab_test_parser.py` sits at its 1087-line exemption ceiling, whose note says the next addition extracts its subparser builder, so `fabric-app`'s lives in a new `_fabric_app_parser.py`, as `skill`'s lives in `_skill_parser.py`. Everything new lives in new modules (`invoke_fabric_app.py`, `_fabric_app_parser.py`, `_fabric_app_rules.py`, `_fabric_app_checks_*.py`, `_fabric_app_toolchain.py`), each under the 400-line soft budget, and bootstrap logic sits beside `_npm_toolchain.py` (135), not in `_analyzer_tool_bootstrap.py` (746).

**Split (2026-12-15).** The plan had grown to 22 tasks and 52 rules. Per vision.md's simplicity constraint, this epic ships the gate a Fabric App needs first; the DAX review (DAX-01 to DAX-18), fab-test's pinned baseline lint, and the time-dependent checks with the Rayfin drift check follow as their own epics, reusing this one's catalog, overlay, toolchain and report. Decisions keep their numbers; 5, 9 and 11 moved with their checks.

**AIDD review (2026-12-17)**, of everything from the Node helper to `--check`, by three reviewers (security, CLI, rules and tests). Fixed, test first: fabric-app's tools (gitleaks, the Node helper) moved from the checkout's `.fab-test-tools` to a per-user cache (`_tool_cache.py`; `FAB_TEST_TOOL_CACHE` overrides it, `clean-tools` clears it), since a pull request could force-add a planted helper there and a fresh CI checkout would run it (decision 4; a CLI test proved the planted helper ran); node, npm and git are found on PATH's absolute folders only and run by absolute path (`_executables.py`), since Windows otherwise runs a `node.cmd` or `git.exe` from the working folder first; npm runs under `run_bounded`, which stops the whole process tree on a timeout, since `subprocess.run` on Windows then waits with no limit on pipes npm's `node` still holds; `--base-ref` is checked after `--check`, only when `rules` is selected, and never exits 2 for a folder outside a repository; VER-03 compares with the merge base; CON-08 counts a `connection` key only in query options (`{ connection, query }` or `useSemanticModelQuery`'s argument), so an HTTP `connection: keep-alive` header no longer fails a run; a `@generated` comment line counts wherever it is (Rayfin's banner is on line 15); AUTH-03 judges the nearest function (a listener set up in an effect passes; a promise step or immediately-called function at top level, and a component's own body, fire); CON-04 passes with no connectors whatever the wiring holds; an unreadable file or one over 2 MB is never read; a file the helper can't parse makes BUD-03, AUTH and CON-04/07/08 `skip` rather than `pass` (decision 12; user, 2026-12-17); the analyzer script refuses a bad `--check` with exit 2; `pbir contract lint --check` and `all`/`local --check` get the fabric-app refusal, the latter naming the variable and `fab-test.yml` key; the fixture test checks each rule's count, severity and the place `FIXTURE.md` names. A bad `FAB_TEST_FABRIC_APP_CHECK` still stops `all` with exit 2 when no app exists (user, 2026-12-17: fail fast, the same way every time). Left for later: the Tabular Editor/PBIR Inspector/pbir-a11y cache in `.fab-test-tools` has the same planted-tool risk (its marker even names any path) and needs its own change on `dev`; `doctor` names only BUD-03 for Node; the deployed-item message under `--check secrets`; duplicated helpers and the unused `budget_files`; AUTH-01 on `vitest.config.ts` and AUTH-05 on destructuring; abbreviated flags (`--base`).

**AIDD review (2026-12-15)**, against `aidd-analyzer-contract`, `aidd-command-grammar`, `cli-command-review`, `aidd-polite-http`, `fab-test-pytest` and Service Mode Parity: decision 4 now states which project code runs; a check that can't run is a finding (decision 12); `--check` and `--base-ref` follow the command grammar (decision 3); registration, toolchain, report and gate requirements are folded into the tasks below.

**Proposal review (2026-12-15)**, each claim checked against Rayfin 2.1.0's packages and docs, Microsoft Learn, and two real apps (`fab_app_capacity` source and deployed, `fabric-app-1` deployed). No existing rule's severity changed.

| Proposal | Verdict | Why |
|---|---|---|
| CFG-03 by source or item | accepted | `rayfin up` reads `assetAccess` and writes `anonymousAccess` for the service; it was never a 1.x/2.x difference |
| Parse both connector shapes | accepted | one reader, one record |
| AUTH-05 allows `resolveRayfinConfig()` | accepted | the 2.1.0 template passes `VITE_FABRIC_*` to it, and it's what survives promotion |
| DAX-14 exempts `EVALUATE ROW(…)` | accepted | one row has no order ([DAX Review](fabric-app-dax-review-epic.md)) |
| CON-01, CON-05 | accepted | Rayfin rejects the same input, but only at deploy time |
| CON-02 | changed | Rayfin accepts a missing `operations`; the SQL-write warning became CON-09, since a rule has one severity |
| CON-03 | changed | some types take no IDs, so required fields come from the type |
| CON-04 | changed | only types with a runtime need one, and `import.meta.glob` wiring is valid |
| CON-06 | changed | compares locked versions; VER-02 owns the specs |
| CON-07 | changed: warning, with an exemption | Rayfin tells apps to put the model's ID in `semanticModelId`, so an error would fail its own pattern |
| CON-08 | changed | a literal-only rule would have missed both real apps, which pass a constant |
| CFG-09 | `planned` | waits for the Service Mode probe |
| DAX-17, DAX-18 | DAX-17 accepted (approved 2026-12-16, user: the one rule that reads the model); DAX-18 accepted | [DAX Review](fabric-app-dax-review-epic.md) |
| VER-05 | accepted | the 2.1.0 template's own range includes Node versions its CLI excludes |
| Uppercase drive letter | accepted as a requirement | tsc, ESLint and Biome gave the same findings either way; only paths differ (Type check, Project lint) |
| Release checks | accepted as a checklist | not offline; [Service Mode](fabric-app-service-mode-epic.md) documentation |

Found by the same review: CFG-06 rejected `postgresql`, which Rayfin supports; AUTH-01 would have fired on the 2.1.0 template's own `vite.config.ts` and tests; VER-02 read only the root `package.json`, where the 2.1.0 template keeps almost none of its Rayfin packages; AUTH rules need a TypeScript parser, so they come after the Node helper task and need Node. Build order: the connector reader with **CON-01** first, then **CON-04** and **CON-08**, because a wrong auth mode fails the deployment, and the other two deploy cleanly and leave a page with no data.

Decisions to approve:

1. **Name and scope**: a person types `fabric-app` (renamed from `app` 2026-12-15, user: `app` could be read as a Power BI workspace or org app, and a `fab` prefix would repeat the product name). Following `data-agent`/`data_agent` and `pql-test`/`pql_test`, the internal key is `fabric_app`: the registry key, results folder (`fab-test-results/fabric_app/`), envelope `analyzer`, pytest marker, `rules.fabric_app` overlay, `FAB_TEST_FABRIC_APP_*` variables and `invoke_fabric_app.py` all use it (not the `pbir_inspector`/`pbir` split recorded as a known gap), mapped in `_CANONICAL_TO_REGISTRY_KEY`. `fabric_app`, `app` and `rayfin` are hidden aliases in `_SUBCOMMAND_ALIASES` (`--help`, `help`, error messages and docs name only `fabric-app`, per CLI convention C1.2). Telemetry `artifact_type` `AppBackend`, in `fabric_static_analysis`. In `fab-test local`; opt-in for `fab-test all` (not in the packaged `fab_test_all`), but registered at every touch point a11y's known gaps skip (`artifact_analyzers`, `_LOCAL_ANALYZERS`, the conftest marker maps, `release_source`). Source only in this epic: `fabric-app --workspace` exits 2 naming the reason and the [Fabric App Service Mode](fabric-app-service-mode-epic.md) epic that adds it; `all --workspace` with `fabric-app` selected adds an `APP.unapplied` finding to `fabric-app`'s envelope and summary row (a warning locally, an error under CI, decision 12), never a bare skip and never leaving it out (Service Mode Parity decision 1; changed 2026-12-15, user). The Service Mode epic replaces both refusals with a deployed-app run. No authoring verbs: a person authors nothing for `fabric-app` beyond `rules.fabric_app` in `fab-test.yml`, which `fab-test init` writes, so `aidd-command-grammar`'s `<analyzer> <noun> init|lint` doesn't apply (recorded 2026-12-15, aidd-workflow's discovery question).
2. **Discovery**: a project root is the parent of a `rayfin/rayfin.yml` that has a `package.json` beside it. A `*.AppBackend` item folder (Git integration) is not a source project: this epic lists it as `AppBackend` and adds `APP.unapplied` naming the Service Mode epic until that epic checks it; it is never mistaken for source. Never scanned: `node_modules`, `dist`, `.output`, `coverage`, `.agents`, `rayfin/.temp`, `.fab-test-*`. `--artifact NAME` matches the root folder's name. Results go under `results_stem(project)` (`_results_stem.py`), so two projects with the same folder name get separate folders. In npm workspaces, each package with its own `eslint.config.*` or `biome.json` is linted from its own directory; VER-02 and CON-06 read every workspace's `package.json`, and the other version and supply-chain rules read the root and its lockfile.
3. **Checks and selection**: `--check` takes a comma list and replaces the default set. This epic's default is `rules,types,lint,secrets`; `baseline`, `audit` and `churn` arrive with their epics. `--check` and `--base-ref` belong to `fabric-app` alone: every other analyzer, `all` and `local` refuse them with exit 2 naming `fab-test fabric-app`, never argparse's "unrecognized arguments" (vision.md, output modes); `all` and `local` run the default set. The set resolves `--check` → `FAB_TEST_FABRIC_APP_CHECK` → `fabric_app.check` in `fab-test.yml` → the default, as every input default does (command grammar). An unknown name exits 2 listing the valid ones, with `did you mean` for a near miss (C1.3). One envelope per project; each finding carries a `check` field and a `rule` id; catalog rules get one `test_results` row each (pass/fail/skip), as `rdl` does, and tool checks get rows for what the tool says it checked.
4. **Project toolchain**: tsc and the project's linter run from the project's `node_modules` with its config (AIDD: obey the project's lint rules) — ESLint when `eslint.config.*` exists, Biome when `biome.json` exists, both when both do. fab-test never runs `npm install`, a build, or a `package.json` script, **but it does run project code**: the `typescript`, `eslint` and `@biomejs/biome` binaries come from the project's `node_modules`, `eslint.config.*` is JavaScript, and ESLint imports the plugins it names. A run is as trusting as `npm run lint`. On an untrusted pull request, run `fabric-app` only in a job with no secrets and a read-only token (`pull_request`, never `pull_request_target`); the shipped CI snippets do, and `docs/FABRIC-APP-RULES.md` says why (review 2026-12-15). The pure-Python rules, gitleaks and the pinned Node helper never execute project code: the helper parses source, it doesn't import it.
5. *Moved to [Fabric App Baseline Lint](fabric-app-baseline-lint-epic.md).*
6. **Budgets** (AIDD module budgets, identical to fab-test's own and pq-lint's): source file > 400 lines warning, > 800 a second warning (was an error; user, 2026-12-17), lines counted as `aidd churn` counts them; function complexity > 9 warning, computed as `aidd churn` computes Cx (max per-function cyclomatic complexity via `tsmetrics-core`) by a pinned helper with a parity test. No allowlist: tests (`*.test.*`, `*.spec.*`, `__tests__/`), `.d.ts`, `*.gen.ts` and files with a `// @generated` banner are excluded by rule. Bundle size is out of scope.
7. **Secret scanning**: gitleaks, pinned release verified by sha256 and cached like Tabular Editor, run in `dir` mode from the project root (never git history, so it is deterministic, and fingerprints stay stable for `.gitleaksignore`), with its built-in rules and a fab-test config that allowlists Rayfin `pk-` publishable keys and excludes dependencies, build output and lockfiles; `--redact` on every run. Each finding is rule SEC-03, with the gitleaks rule (`github-pat`) in its own `tool_rule` key: a rule id is stable, never per instance (analyzer contract).
8. **Supply chain from the lockfile only**: npm `package-lock.json` v2/v3 is fully supported; `pnpm-lock.yaml` gets DEP-01, DEP-02 and DEP-05; other lockfiles get DEP-01 only, with a `skip` row naming the gap.
9. *Moved to [Fabric App Time-Dependent Checks](fabric-app-time-dependent-checks-epic.md).*
10. **Configuration**: `rules.fabric_app` in `fab-test.yml` with `settings`, `disable` (`{RULE-ID: reason}`) and `severity`, validated like `rules.rdl` (typed, ranged, never coerced; `extend` refused); `init` writes the block from the catalog. Tool findings follow their owner: `eslint:`/`biome:` are tuned in the project's own lint config (AIDD: obey the project's rules), so `rules.fabric_app` naming one exits 2 naming that file; `tsc:` is never overridable; SEC-03 findings are silenced per finding only by the project's `.gitleaksignore`. `baseline:` and `audit:` overrides arrive with their epics.
11. *Moved to [Fabric App DAX Review](fabric-app-dax-review-epic.md).*
12. **A check that can't run says so** (Service Mode Parity decision 1; review 2026-12-15): when a selected check can't run here — no `node_modules` for `types` or `lint`, no Node for BUD-03, the AUTH rules and CON-04/07/08, no gitleaks build for the platform — the run adds an `APP.unapplied` finding naming the check, why, and the fix (`npm ci`, install Node, …): a warning locally, an error under CI, by the same CI test the slicer contract's `unapplied_finding` uses (`_pbir_rule_sources.py`), moved to a shared module rather than copied. Its rows show `skip` with the same reason. Not findings: a skip the caller chose (`--check` without the check, VER-03 without `--base-ref`, a `disable` with a reason), the project's own choice (no linter configured), and a gap in fab-test's own support (DEP rules on pnpm), which is a `skip` row plus one `info` finding, since the caller can't fix it.
13. **Discovery lives in the shared search** (decided 2026-12-15, user): `discover_artifacts` gains a third rule beside "a folder whose name ends in a Fabric type" and "a file with a suffix": "a folder that contains a marker file". The run, `list`, `explain`, `local` and the summary all call `discover_artifacts`, so they find the same projects with no `fabric-app` branch of their own, as `pbir` and `bpa` do. Rejected: a search of its own like `data-agent`'s, or a special case in `_discover_for` like playwright's `.rdl` lookup, which `list` and `explain` don't see (standalone task in plan.md, 2026-12-15). Four behaviours still need code, because a Rayfin folder has no type suffix: matching a typed target (`my-app.AppBackend`), matching a dotted folder name by its whole name, `applicable_analyzers` for a path, and `--workspace` (refused, decision 1). The registration task lists each as a requirement, so none is assumed to come for free.

Rule catalog (`metadata/rules/fabric-app-rules.json`; 42 rules, plus CFG-09 `planned`; default severity; pure Python unless marked helper). The DAX Review epic adds DAX-01 to DAX-18.

| ID | Rule | Sev | Reads |
|---|---|---|---|
| CFG-01 | Password auth is disabled (`services.auth.password.enabled` not true) — deployed apps use Fabric SSO only; a warning, since Rayfin's own `todoapp` and `static-blankapp` templates enable it (decided 2026-10-12) | warning | rayfin.yml |
| CFG-02 | When auth is enabled, Fabric SSO is enabled (`services.auth.fabric.enabled`) | error | rayfin.yml |
| CFG-03 | When static hosting is on, asset access is set explicitly and isn't public: `staticHosting.assetAccess` (`protected` or `public`) in a source project, `staticHosting.anonymousAccess` (a boolean) in a deployed item; the message says APIs stay protected | warning | rayfin.yml |
| CFG-04 | `allowedRedirectUris` has no wildcard and no `http://` other than loopback (`localhost`, `127.0.0.1`, `[::1]`) | error | rayfin.yml |
| CFG-05 | No literal secret value: `smtp.password` and any key named like password/secret/token/key must be `${VAR}` | error | rayfin.yml |
| CFG-06 | `auth` and `data` declared explicitly; `data.enabled` requires `dialect: mssql` or `postgresql` | error | rayfin.yml |
| CFG-07 | Functions use `auth.type: application` | error | rayfin.yml |
| CFG-08 | No deprecated keys (`services.connectors.enabled`, `frontend`, `publishable_key`) | warning | rayfin.yml |
| CFG-09 | *`planned`.* A connector's `workspaceId` and `itemId` come from the environment (`${VAR}`), so test and production don't query the development model | warning or info, set by the probe | rayfin.yml (source only) |
| CON-01 | A connector's `auth.type` is set and allowed for its type | error | rayfin.yml |
| CON-02 | Listed operations are `{name}` objects, unique, and allowed for the type | error | rayfin.yml |
| CON-03 | A connector has a valid `name` and the fields its type requires, well formed: `workspaceId` and `itemId` are a GUID or `${VAR}`, `version` is a quoted whole number | error | rayfin.yml |
| CON-04 | Each connector is wired into the client: its `rayfin/connectors/<name>/schema.ts`, its keys in `AppConnectorsSchema` and `connectorConfigs`, and in `connectorRuntimes` for a type with a runtime | error | source (helper) |
| CON-05 | No two connectors have the same name, ignoring case | error | rayfin.yml |
| CON-06 | Each connector's packages are declared and locked to the same version as `@microsoft/rayfin-cli` | error | package.json, lockfile |
| CON-07 | A connector's `itemId` isn't repeated in client source, except as `semanticModelId` | warning | source (helper) |
| CON-08 | A connection name the code queries is declared in `rayfin.yml` | error | source (helper) |
| CON-09 | A SQL connector grants no write (`create`, `update`, `delete`), and lists its operations | warning | rayfin.yml |
| AUTH-01 | `@microsoft/rayfin-local-dev` reaches app code only as a dynamic import inside `import.meta.env.DEV`; tests, and `/vite` in a Vite config, may import it statically; a warning, since Rayfin's 1.x and 2.1.0 `todoapp` templates both import it statically (decided 2026-12-17) | warning | source (helper) |
| AUTH-02 | An app using Rayfin auth renders `AuthGate` | warning | source (helper) |
| AUTH-03 | `ensureSignedInWithFabric()` only inside an event handler | warning | source (helper) |
| AUTH-04 | No superseded APIs: `onAuthStateChange`, `findByPk`, `getToken`/`getSecret` in functions | warning | source (helper) |
| AUTH-05 | The client's settings come from `resolveRayfinConfig()`: no `new RayfinClient` or `RayfinClient.create` from raw `VITE_RAYFIN_*`, and no `VITE_FABRIC_*` read except as an argument to `resolveRayfinConfig()` | warning | source (helper) |
| AUTH-06 | No raw `fetch` to a `/graphql` endpoint; data goes through the Rayfin client | warning | source (helper) |
| SEC-01 | No secret-bearing file tracked by git: `rayfin/.env`, `rayfin/.env.secrets`, `.env.local`, `local.settings.json`, `rayfin/.deployments.json` | error | git index |
| SEC-02 | No `VITE_*` variable named like a secret (`SECRET`, `PASSWORD`, `TOKEN`, `PRIVATE`, `API_KEY`) in client source or committed `.env*`; `PUBLISHABLE` and `pk-*` allowed | error | source |
| SEC-03 | Secret-scanner finding (gitleaks, decision 7) | error | files (gitleaks) |
| DEP-01 | A lockfile exists | error | lockfile |
| DEP-02 | Lockfile root specs equal `package.json` specs | error | lockfile |
| DEP-03 | Every package resolves over `https` from an allowed registry (setting; default npmjs and `npm.pkg.github.com`) | error | lockfile |
| DEP-04 | Every registry package has an `integrity` hash | error | lockfile |
| DEP-05 | No `git:`, URL, tarball, `*` or `latest` specs (`workspace:` and in-repo `file:` allowed) | error | package.json |
| DEP-06 | Packages with install scripts are on the allow-list (setting; default: what Rayfin's own toolchain needs — `esbuild`, `@swc/core`, `fsevents`, `keytar`, `protobufjs`, `@azure/msal-node-extensions`, `@azure/msal-node-runtime`, `@vscode/deviceid`) | warning | lockfile |
| VER-01 | `package.json` `version` is valid semver | error | package.json |
| VER-02 | `@microsoft/rayfin-*` share one exact version across the root and every workspace `package.json` (Rayfin's rule; templates ship caret ranges) | warning | package.json |
| VER-03 | Version bumped against `--base-ref` when source changed; skipped without `--base-ref` | error | git |
| VER-04 | `engines.node` is declared | warning | package.json |
| VER-05 | `engines.node` allows no Node version that the locked `@microsoft/rayfin-cli` excludes | warning | package.json, lockfile |
| TS-01 | `strict: true` in the app's tsconfig; a warning, since Rayfin's `todoapp` (1.x and 2.1.0) and `static-blankapp` templates set `strictNullChecks` but never `strict: true` (decided 2026-12-17) | warning | tsconfig |
| TS-02 | No `experimentalDecorators`/`emitDecoratorMetadata`; `lib` includes `ESNext.Decorators` when `@microsoft/rayfin-core` is used | error | tsconfig |
| BUD-01 | Source file over the soft budget (400) | warning | source |
| BUD-02 | Source file over the hard budget (800); a warning, since Rayfin's universal-app template ships a 1,378-line `scripts/scaffold.mjs` (its `npm run pack:add` tool), so an error would fail every new app (decided 2026-12-17; a team can make it an error once `rules.fabric_app.severity` exists) | warning | source |
| BUD-03 | Function complexity over the threshold (9) | warning | source (helper) |

Tool findings carry the tool's own rule id, prefixed: `tsc:TS2322`, `eslint:react-hooks/rules-of-hooks`, `biome:lint/a11y/useAltText`. A check that can't run is `APP.unapplied` (decision 12).

---

## Fixture projects and tool proof

Proof gate before any wrapper: scaffold fixtures with `npm create @microsoft/rayfin`, commit them under `fabric-artifacts/`, and confirm every tool this epic wraps behaves as planned on them. ✅ Done 2026-10-11; Rayfin 2.1.0 fixtures (`rayfin-todo-2x-app`, `rayfin-semantic-app`) added 2026-12-16.

> **AUTH-01 is a warning** (user, 2026-12-17). It was kept an error on the belief that only Rayfin's 1.x `todoapp` trips it; the current 2.1.0 template trips it too (`src/services/bootstrap.ts:1` imports `resolveRayfinFunctionsBaseUrl` from `@microsoft/rayfin-local-dev` statically), so an error would fail every new to-do app.

**Requirements**:
- Given `universal-app` (React, ESLint), `static-blankapp` (no React, from awesome-rayfin) and `todoapp` (flat layout), should commit each with its `package-lock.json` and record the exact create command, Rayfin version and Node version in a `FIXTURE.md` — ✅ `rayfin-blank-app` (universal-app), `rayfin-todo-app` (flat, React) and `rayfin-static-app` (flat, no React; `--template-name "Blank App"`) committed on Node 24.21.0; create-rayfin 1.36.2 supports Node 20/22/24 only, and runs with `RAYFIN_TELEMETRY_OPTOUT=1`
- Given Rayfin's own templates, should record which rules they trip — `todoapp` and `static-blankapp` ship `password.enabled: true` (CFG-01), `todoapp` imports `@microsoft/rayfin-local-dev` statically (AUTH-01) and builds its client from `VITE_*` (AUTH-05), `static-blankapp` has no `assetAccess` (CFG-03) and a deprecated `publishable_key` (CFG-08): Rayfin's older templates break its current agent rules, so CFG-01 is a warning (decided 2026-10-12: an error would fail these templates out of the box, and Rayfin's docs don't say what `password.enabled` does once deployed)
- Given a copy of `universal-app` with `biome.json` replacing `eslint.config.js`, should commit it as the Biome fixture — ✅ `rayfin-biome-app` (Biome 2.5.15, `preset: recommended`); it reports two a11y errors in Rayfin's template code that the template's ESLint config misses
- Given each fixture, should confirm the type check runs without writing into the project, and record the decision in this epic — ❌ `tsc -b --noEmit` fails on `rayfin-blank-app` with TS6310 ("Referenced project … may not disable emit") and writes `.tsbuildinfo` into three packages; the Type check task now runs the project's own `tsc -b` in a temporary copy instead
- Given each fixture, should confirm `eslint --format json`, `eslint --print-config` and Biome emit parseable output from the project's `node_modules` — ESLint ✅ on three fixtures; Biome ✅ with `--reporter=sarif` (SARIF 2.1.0, byte-identical across runs), not `json`, which Biome marks experimental; a Biome config error is plain text on stderr with exit 1; `--print-config` ✅ (the template enables 83 rules: 16 `react-hooks`, and no `jsx-a11y`, `react/`, `security`, `no-unsanitized` or `no-eval` — the gap the Baseline Lint epic fills)
- Given the `universal-app` fixture, should confirm the complexity helper's per-file Cx equals `aidd churn --json`'s `complexity` for every file, and record any mismatch as a blocker — ✅ a 40-line helper over aidd 3.1.0's own `tsmetrics-core` matches `aidd churn` on all 157 fixture files, 0 Cx and 0 LoC mismatches; it needs no git history
- Given Rayfin's template code, should record how loud the budgets are — BUD-03 fires 2–6 times per fixture (Cx 75 `Welcome.tsx`, 61 `auth-gate.component.tsx`) and BUD-01 once (`Welcome.tsx`, 477 lines): a React component is one function to `tsmetrics-core`, so every JSX conditional counts; they stay warnings, and the output and docs say why
- Given the same fixture scanned twice by gitleaks in `dir` mode, should produce byte-identical JSON, and confirm redaction hides values — ✅ gitleaks 8.30.1 (sha256 checked; `windows_arm64` exists): identical on all four fixtures; a planted GitHub token is caught as `github-pat` with `Secret` and `Match` both `REDACTED` and the value absent from the report; default rules flag Rayfin's `pk-` publishable key as `generic-api-key`, so fab-test's config allowlists `^pk-[A-Za-z0-9]{16,}$`, and excludes `node_modules`, `dist` and lockfiles
- Given the npm lockfile, should confirm `integrity`, `resolved`, `license` and `hasInstallScript` are present where DEP-03/04/06 expect them (`license` too, for the dropped DEP-07) — ✅ all four are lockfile v3, https-only `registry.npmjs.org`, with `integrity` and `license` on every registry package and root specs equal to `package.json`; workspace links have no `resolved`, so DEP-03/04 skip them; every template carries install-script packages through `@microsoft/rayfin-cli`
- Given a rule, its failing case is written by the task that implements the rule, test first, as a small fixture or a generated copy of a template fixture (never committed secrets: SEC fixtures are generated at test time), so no `-Fail` fixtures are built ahead of their rules
- Given a clean fixture, should trip only the findings listed in its `FIXTURE.md` — the unmodified template trips VER-02 (caret `^1.36.0-alpha` ranges) and VER-04 (no `engines.node`), both warnings, so a new Rayfin app passes with two warnings on day one
- Given Rayfin 2.x (`fabric-app-1` was built with `@microsoft/rayfin-cli` 2.1.0; the fixtures are 1.34.0–1.36.2), should scaffold a 2.x fixture with the latest `create-rayfin`, record its `FIXTURE.md`, and re-derive every CFG, CON and AUTH rule against both generations before writing them. Known so far from two 2.1.0 apps: a source `rayfin.yml` keeps `assetAccess`, and only the deployed copy has `anonymousAccess`; connectors are a list in source and a map in the deployed copy; `data.dialect` is `''` while data is off; redirect URIs include `http://127.0.0.1:5173` and the relative `/auth/callback`; clients are built with `RayfinClient.create`; Rayfin packages sit in the workspace packages, not the root; and the root declares `engines.node`. A rule that reads a key only one generation or one shape has says which, and the other gets a `skip` row, not a false finding
- Given `fab_app_capacity` (the Rayfin 2.1.0 source project at `fabric-artifacts/fab_app_capacity/` in the `working-area` worktree, uncommitted as of 2026-12-16; the branch itself holds only its deployed `*.AppBackend` copies), should add a source-project fixture, `rayfin-semantic-app`, with a `fabric-semanticmodel` connector (`executeQuery`, delegated auth) added by `rayfin connector add`, its generated `lib/connectors.ts`, and `.dax` files passed through a constant connection name, so the Connector rules and the DAX Review epic have a real target; its IDs replaced by made-up GUIDs, and `rayfin/.env`, `packages/frontend/.env.local` and `rayfin/.deployments.json` never copied

---

## Analyzer registration and discovery

Register `fabric-app` through every touch point in the analyzer-contract checklist and discover Rayfin projects.

**Progress (2026-12-16)**: registered behind the feature flag; found the same way by the run, `list`, `local` and `--dry-run`. `fabric-app` takes a path or a name; `local/NAME` is refused, since an app is never open in Power BI Desktop. `--base-ref` built 2026-12-17 with VER-03, and `--check` with its settings the same day. Still open: the `APP.unapplied` finding under `all --workspace`; the no-network and Linux proofs; `--artifact my.app` (the shared target parser reads the part after a dot as a Fabric type; `fabric-app ./my.app` works).

**Requirements**:
- Given `ANALYZER_REGISTRY`, should register `fabric-app` so `tests/test_target.py` and `tests/test_target_scopes.py` pass, with discovery in the shared search (decision 13), not a search of its own
- Given `discover_artifacts` taught a marker rule (a folder that contains `rayfin/rayfin.yml` with a `package.json` beside it), should find the same projects from the run, `list`, `explain`, `local` and `--dry-run`, proven by one test that runs all five through the CLI and requires the same set
- Given a target naming a type (`my-app.AppBackend`), should match the project folder `my-app`, although the folder has no type suffix
- Given a project folder named `my.app`, should match `--artifact my.app` by the whole folder name, never `my` (the stem the suffix rule would take)
- Given a path passed to fab-test, `applicable_analyzers` should name `fabric_app` for a Rayfin project folder, and for no other folder
- Given a repository with two Rayfin projects, a `node_modules` holding a third `rayfin/rayfin.yml`, and a `rayfin.yml` with no `package.json` beside it, should discover exactly the two
- Given a universal-app, should resolve the root for config, versioning and supply chain, and each workspace package with a linter config for lint
- Given `fab-test list`, `explain fabric-app`, `local` and the summary, should show each project by folder name with type `AppBackend`
- Given `--artifact NAME`, should match the project folder name as other analyzers match stems
- Given two projects named `web` in different folders, should write two results folders via `results_stem`, and the summary, run index, manifest, `explain`, telemetry's `artifact_name` and PR comment headings should each name the folder its envelope is in (vision.md, Blast Radius)
- Given a lockfile, should record the resolved `@microsoft/rayfin-*` version as `rayfin_version` (`1.36.2` for `rayfin-blank-app`, `1.34.0` for `rayfin-static-app`); given mixed versions, the highest, with VER-02 naming the spread; given no lockfile, `null`
- Given `fabric-app --workspace X`, should exit 2 naming that this version checks source only and the epic that adds deployed apps; given `all --workspace X` with `fabric-app` selected, should add one `APP.unapplied` finding naming every check it couldn't apply, a warning locally and an error with `CI=true` (exit 1), and run every other analyzer — ✅ 2026-12-18: `_fabric_app_service.py`. Under `all` in service mode, fabric-app writes one envelope for the workspace (stem: its name, made path-safe) with one `APP.unapplied` naming the selected checks and what to run instead, and never discovers local projects; `--dry-run` says so and writes nothing; `--report` renders it; the run manifest records it. `tests/test_fabric_app_workspace.py` (in-process, since resolving a workspace needs Fabric) and two live cases in `tests/test_fabric_app_live.py` (a real `all --workspace` from a project whose `fab_test_all` lists fabric-app, error under CI; a dry run still plans notebook)
- Given `--check rules,lint`, should run exactly those; given `--check rule`, should exit 2 listing the valid names with `did you mean 'rules'`
- Given `FAB_TEST_FABRIC_APP_CHECK=rules`, or `fabric_app.check: [rules]` in `fab-test.yml`, should run only `rules`; given `--check types` as well, the flag wins; given `fabric_app.check: rules` (a string) or an unknown name, should exit 2 before any analyzer starts
- Given `bpa --check rules`, `all --check rules` or `local --base-ref main`, should exit 2 naming `fab-test fabric-app`, never argparse's "unrecognized arguments"

**Progress (2026-12-17, `--check`)**: built. The names are the checks that exist: `rules` (every catalog rule but SEC-03) and `secrets` (gitleaks, SEC-03); `types` and `lint` become names with the Type check and Project lint tasks, so nobody can select a check that would pass with nothing checked. The set resolves `--check` → `FAB_TEST_FABRIC_APP_CHECK` → `fabric_app.check` in `fab-test.yml` (a list, in the schema) → every check; an unknown name from any of the three exits 2 before an analyzer starts, with `did you mean`. `all` and `local` refuse the flag but take the variable and the file, which are the project's own default. A check not selected never starts its tool (no Node helper, git or gitleaks); its rules show `skip` with "not selected: this run's checks are …", and no finding (decision 12). The envelope records `checks`.
- Given `fab-test fabric_app`, `fab-test app` or `fab-test rayfin`, should run the same code as `fab-test fabric-app`; `--help`, `help`, `list` and error messages should name only `fabric-app`, and results should go under `fab-test-results/fabric_app/`
- Given `pytest.ini` and conftest's `_ANALYZER_MARKERS`/`_MARKER_SUFFIX`, should add a `fabric_app` marker to both
- Given a default `fabric-app` run with the toolchain cached, should neither open a network connection nor run `git log`, proven by a test whose detector catches a planted `urlopen` and a planted `git log` (positive control)
- Given `build.yml`, should set up Node and run `tests/test_fabric_app_cli.py`, which runs the installed CLI on the `rayfin-*` fixtures and compares each verdict with its `FIXTURE.md`; whether that is enough as its real-CLI test under Live Integration Per Command decision 4 is not assumed: the user asked for it to be probed and verified first (2026-12-16; next requirement)
- Given the claim that `fabric-app` never calls Fabric, should verify it before relying on `build.yml` alone: run the installed CLI on every `rayfin-*` fixture on a Linux runner, with no `FABRIC_*` credentials and outbound network blocked in Python and in every child process after setup, and require the verdicts in each `FIXTURE.md`; a planted request to `api.fabric.microsoft.com` should be caught (positive control). If anything needs Fabric, add a `fabric-demo` live test instead. Record the result here and ask the user to confirm before closing this epic. Partly probed 2026-12-16 on Windows, Node 26.1.0, on a copy of `fab_app_capacity`: the project's own `tsc -b` and ESLint (46 files) both exit 0 with no credentials and Node's network calls blocked, and the control was blocked. Not yet probed: Linux, gitleaks, Biome, the Node helper and the CLI itself, which doesn't exist yet

**Probe result (2026-12-18, Linux)**: passed; confirmed by the user 2026-12-18. GitHub Actions `ubuntu-latest`, Node 22, Python 3.12, fab-test installed from commit 72ae092 (`pip install .`), run 50400786699 on a temporary branch (`probe/fabric-app-network-isolation`, deleted after). Setup with the network on: the six `rayfin-*` fixtures copied and installed with `npm ci --ignore-scripts`, and one `fabric-app` run to fill the tool cache (gitleaks, the Node helper). Then the installed CLI ran inside `sudo unshare --net` (a network namespace whose only interface is `lo`, DOWN, inherited by every child process: Node, the helper, tsc, ESLint, Biome, gitleaks) under `env -i`, so no `FABRIC_*` variable existed (counted: 0). Results: all six projects analyzed with every default check (`rules,types,lint,secrets`), no `APP.unapplied`, and status, Rayfin version and every finding (rule, severity, object) equal to `tests/fixtures/analyzers-live/fabric_app.json`, which matches each `FIXTURE.md`. Controls in the same namespace: Python's `urlopen` and Node's `fetch` to `api.fabric.microsoft.com` both failed (`EAI_AGAIN`); a copy of `rayfin-todo-app` whose `eslint.config.js` starts with `await fetch("https://api.fabric.microsoft.com/v1/workspaces")` loaded cleanly with the network on and, isolated, failed with `TypeError: fetch failed` as one `eslint:config` error, so a request from a child process of the run is caught. Conclusion: with its tools cached, `fabric-app` needs no network and no Fabric credentials, so `build.yml` with Node is enough as its real-CLI test and no `fabric-demo` live test is needed. The first run does download gitleaks and `npm ci` the helper, from GitHub and the npm registry, not Fabric.
- Given the registration, should pass `tests/test_analyzer_contract_parity.py` with no new known gap, keep `fab_test_parser.py` at or below its 1087-line ceiling by adding the subparser in `_fabric_app_parser.py`, and keep every new module under 400 lines

---

## Rule catalog and engine

`metadata/rules/fabric-app-rules.json`, its loader, the `rules.fabric_app` overlay and the `test_results` rows, with no checks yet.

**Progress (2026-12-16)**: the catalog, `disable` and `severity` work, sharing the notebook catalog's loader. Still open: `settings` (needed first by BUD), the `eslint:`/`biome:`/`tsc:` refusals, and the `fab-test init` block (added when the flag's default turns on).

**Requirements**:
- Given the catalog, should validate the same way `rdl-rules.json` does (ids, severities, `status`, `source_urls`, typed and ranged `settings`), and fail at load on a duplicate id
- Given `rules.fabric_app.disable: {CFG-03: "public kiosk app"}`, should show CFG-03 as `skip` with the escaped reason
- Given `rules.fabric_app.settings.BUD-02.max_lines` of `"800"` (a string), `0` or `800.0`, should exit 2 before any analyzer starts, quoting the bad value safely; given `1`, should accept it (the range's lower bound)
- Given `rules.fabric_app.extend`, should be refused as `rules.rdl.extend` is
- Given `rules.fabric_app.severity: {VER-04: error}` and a `package.json` with no `engines.node`, should fail the run with exit 1; given `{BUD-03: info}`, should report BUD-03 findings as `info` and exit 0
- Given `severity: {VER-04: fatal}` or an ID that isn't in the catalog, should exit 2 before any check runs, naming the label or ID and the valid ones
- Given `severity` or `disable` naming `eslint:no-console` or `biome:lint/style/useTemplate`, should exit 2 naming the project's lint config file as the place to change it
- Given any override naming a `tsc:` code, should exit 2: type errors are not tunable
- Given `fab-test init`, should write a `rules.fabric_app` block that is valid as written and changes nothing; `config --show` should list overlay deltas
- Given a rule marked `planned`, should never run and never show a row
- Given a rule's name, should state the practice as an instruction starting with Disallow, Require or Enforce, ESLint's convention for rule descriptions, so a failing row doesn't read as though it passed
- Given a rule's description, should say first why the practice helps (what goes wrong without it), then what to do, in plain words a Fabric App developer who has never used AI-driven development understands
- Given a rule's name or description, should not mention AIDD (fix, 2026-12-18)
- Given `docs/FABRIC-APP-RULES.md`, should not mention AIDD anywhere, sources included: it is fab-test's own process, not the reader's; BUD-01 to 03 cite Microsoft Learn's cyclomatic complexity page and ESLint's `max-lines` and `complexity` rules (user, 2026-12-18)
- Given the same page, should say how its rules are written (a name starting Disallow, Require or Enforce; a description giving why, then the fix), so a reader knows how to read a row and a contributor how to write one
- Given `aidd-analyzer-contract`, should hold the rule-writing convention as a constraint, and `aidd-workflow` should load it for any task that plans, adds, changes or reviews a catalog rule, so the convention applies to every catalog fab-test writes

---

## Rayfin configuration rules

CFG-01 to CFG-08 over `rayfin/rayfin.yml`, with line numbers. ✅ Built 2026-12-16; verdicts match every fixture's `FIXTURE.md`. An unreadable file is a `PARSE` error, and the rules that need it show `skip`.

**Requirements**:
- Given `services.auth.password.enabled: true`, should fire CFG-01 as a warning at that line, citing Rayfin's rule that deployed apps support Fabric SSO only; given `false`, should pass
- Given `auth.enabled: true` with `fabric.enabled` false or missing, should fire CFG-02
- Given a source project with static hosting on and `assetAccess` missing, or only `anonymousAccess` (the service's key, which `rayfin up` replaces), should fire CFG-03 naming `assetAccess: protected`; given `public` or any other value, should fire naming the API protection that remains; given `protected`, should pass
- Given `allowedRedirectUris` with `https://*.example.com` and `http://app.example.com`, should fire CFG-04 once per entry, and not for `http://localhost:5173`, `http://127.0.0.1:5173` or the relative `/auth/callback`
- Given a deployed item (Service Mode) with `anonymousAccess: false`, should pass CFG-03; given `true` or neither key, should warn; given either shape with `staticHosting.enabled` not `true`, should pass
- Given `smtp.password: hunter2`, should fire CFG-05 without echoing the value anywhere (stdout, envelope, report, telemetry); given `${SMTP_PASSWORD}`, should pass
- Given `data.enabled: true` with `dialect: ''` or `sqlite`, should fire CFG-06; given `mssql` or `postgresql`, or `dialect: ''` with data off, should pass; given functions with no `auth.type: application`, should fire CFG-07
- Given unparseable YAML, should produce one CFG error naming the line, and run every non-CFG check anyway

---

## Node helper and gitleaks toolchain

fab-test's own pinned Node helper (`tsmetrics-core` for BUD-03, and the TypeScript compiler API for the AUTH rules and CON-04/07/08; the DAX Review epic reuses it) and the gitleaks binary, bootstrapped and cached like pbir-a11y and Tabular Editor. The Baseline Lint epic adds ESLint and its plugins to the same lockfile.

**Progress (2026-12-17)**: the helper is built (`fab_test/node/fabric-app-helper/`: `package.json`, `package-lock.json`, `helper.mjs`; `_fabric_app_helper.py`). It pins `tsmetrics-core` 1.4.1 and `typescript` 4.9.5, exactly what `aidd` 3.1.0 resolves, and its per-function scores equal aidd's own `collectFileMetrics` on all 199 JS/TS files of the six fixtures (`tests/fixtures/fabric_app_churn_golden.json`). First use runs `npm ci --ignore-scripts` (about 2 s) into `<per-user tool cache>/fabric-app-toolchain/<hash of the shipped files>/` (moved out of the checkout's `.fab-test-tools` by the 2026-12-17 review), in a temporary folder renamed into place, so a failure or a parallel run leaves nothing half-installed. Node 20 or later. The request goes on stdin as JSON, so no command line grows with the project. Whether TypeScript 4.9.5 parses every fixture well enough for the AUTH rules and CON-04/07/08 is checked when they are built; if not, a newer TypeScript goes beside it as an npm alias, and BUD-03 keeps 4.9.5 for parity. gitleaks 8.30.1 is built too (`_fabric_app_gitleaks.py`): six builds (Windows, Linux, macOS; x64 and arm64), each with its sha256 from the release's own checksums file, pinned in `analyzers.json` under `fabric_app.toolchain`, not `tool_install`: `tool_install` is one tool per analyzer, and readiness and `doctor` would then treat gitleaks as fabric-app's own executable, when decision 12 says a missing gitleaks only skips the secret scan. `tools/check_tool_updates.py` now reads `toolchain` too (`fabric_app/gitleaks`, `fabric_app/tsmetrics-core`; TypeScript follows tsmetrics-core's `^4.9.4` peer range, so it isn't watched on its own). `doctor --analyzer fabric-app` (`_fabric_app_doctor.py`) reports Node.js, npm, the helper and gitleaks on one line each under the analyzer's row (`details`), never installs or downloads, and is never an error: the pure-Python rules always run. The per-project `node_modules` line waits for the Type check and Project lint tasks, the first checks that need it. ❓ **Open (2026-12-17): TLS on Windows.** Downloads from GitHub fail in bursts with `CERTIFICATE_VERIFY_FAILED: unable to get issuer certificate` (10 of 10 failed, then 6 of 6 worked a minute later). Python on Windows trusts only the roots already in the Windows store, and Windows installs roots on demand for its own programs only; `ISRG Root YR` (Let's Encrypt's new hierarchy, which `release-assets.githubusercontent.com` uses) and `Sectigo Public Server Authentication Root E46` (github.com) are not in it, so an edge that omits the cross-signed certificate fails. It affects every tool fab-test downloads from GitHub, not only gitleaks. Decided (user, 2026-12-17): no `truststore`; the tests use one pinned gitleaks from the repository's own `.fab-test-tools/` (`tests/_fabric_app_tools.py`), downloaded and sha256-checked by `ensure_gitleaks` only when missing, and named as each CLI test's tool cache through `FAB_TEST_TOOL_CACHE`, so no test calls GitHub as it runs. A real first run on an affected Windows machine still reports SEC-03 as `APP.unapplied` with the certificate message. gitleaks stays pinned (user asked, 2026-12-17): the sha256 check needs a known version, each release changes its rule set (decision 7 wants identical results), and `tools/check_tool_updates.py` reports new releases.

**Requirements**:
- Given a first run, should install the helper with `npm ci` from a lockfile shipped inside the fab-test package, into `.fab-test-tools/fabric-app-toolchain/<version>/`, and remove the partial directory on any failure — ✅ 2026-12-17
- Given the gitleaks release, should verify its sha256 per platform from `analyzers.json`, and refuse to run a mismatch, naming the file and both hashes — ✅ 2026-12-17
- Given `analyzers.json`, should give gitleaks and the helper `tool_install.release_source`, so `tools/check_tool_updates.py` sees them rather than silently skipping them — ✅ 2026-12-17, as `fabric_app.toolchain.<tool>.release_source` (see Progress)
- Given the gitleaks download, should not extend `_analyzer_tool_bootstrap.py`'s known polite-http gaps (`_download`: one attempt, `URLError` uncaught): either adopt `_http_policy.py` for it, or fix `_download` for every bootstrapped analyzer, remove its `aidd-polite-http` known-gaps entry, and run each of their bootstraps afterwards (vision.md, Blast Radius) — ✅ 2026-12-17: gitleaks adopts `_http_policy.py` in its own small loop (3 attempts; DNS, TLS and 404 final; reset and 5xx retried; Retry-After a floor, over 60 s reported); `_download` and its known gap are unchanged
- Given `npm ci` for the helper, should leave retries to npm (one retry layer) and report a failure as one sentence naming the registry host, npm's error code and the fix (proxy, `npm config get registry`), never npm's JSON or the command line; a token from `.npmrc` never reaches a message or log — ✅ 2026-12-17 (only the registry URL's host is named)
- Given a stubbed transport, should have one test per failure class each download can meet (DNS, TLS verification, reset, 5xx, 404, a sha256 mismatch), asserting the request count and the message — ✅ 2026-12-17 for gitleaks (an injected transport and clock, no mocks); the helper's `npm ci` has npm's own retries
- Given `doctor --analyzer fabric-app`, should report Node (version floor), npm, the toolchain cache, gitleaks, and per discovered project whether `node_modules` exists, using ✅/⚠/❌ as doctor does, and never download
- Given win32-arm64, should resolve gitleaks' arm64 build or report ⚠ naming the check it disables, not ❌ for the whole analyzer — ✅ 2026-12-17: gitleaks publishes `windows_arm64`, pinned like the others
- Given `THIRD-PARTY.md`, should list gitleaks and the helper's packages with their licenses, guarded by `tests/test_third_party_notices.py` — ✅ 2026-12-17 (guarded in `test_fabric_app_helper.py` and `test_fabric_app_gitleaks.py`)

---

## Connector rules

CON-01 to CON-09 and CFG-09 over `connectors:` in `rayfin.yml`, and the generated `lib/connectors.ts` and `rayfin/connectors/`. Rayfin checks part of this, but only inside `rayfin up` and `rayfin dev`, both of which need a sign-in and a workspace; nothing checks it in a pull request. CON-01, 02, 03, 05, 06 and 09 are pure Python; CON-04, 07 and 08 read TypeScript through the pinned helper.

**Progress (2026-12-16)**: CON-01, 02, 03, 05 and 09 built, on one reader for both shapes. CON-06 waits for the package rules; CON-04, 07 and 08 wait for the Node helper.

**Progress (2026-12-17)**: CON-04, 07 and 08 built (`_fabric_app_connector_source.py`), from facts the Node helper reports in the same run as BUD-03 and the AUTH rules: the keys of `AppConnectorsSchema`, `connectorConfigs` and `connectorRuntimes` (type alias, interface or object literal, through `as`/`satisfies`), `import.meta.glob` calls, GUIDs in string literals with the key they're the value of, connection names, and module-level `export const` strings. The helper now parses `@generated` files too, since `rayfin connector add` writes the wiring under that banner (line 15 of `lib/connectors.ts`); BUD and AUTH still ignore them, and CON-07 skips them. Decided:

- CON-04: `needs_runtime` in `rayfin-connectors.json` picks the types that need a `connectorRuntimes` key (semantic model, Eventhouse, data agent, Fabric IQ). With no file defining a wiring name, each connector fires saying so: Rayfin's CLI uses these names even for an app that owns the file. A spread or a computed key makes CON-04 `skip` at that file and line. A `rayfin/connectors/<name>/` folder with no connector is never read.
- CON-07: only a literal GUID `itemId` counts (`${VAR}` never does); the match ignores case and finds a GUID inside a URL; only `semanticModelId:` is exempt.
- CON-08: a name is judged when it's a literal, a module-level `const` (`as const` too), or a constant imported from a relative path or Rayfin's `@/` alias (the package's `src/`); a prop, a call, a template with substitutions or a package import isn't judged. The `connection` property counts in any object literal, which covers the hook and the query factory the template uses.
- `test_fabric_app_rules.py` runs its rayfin.yml cases with these three disabled, since its projects have no wiring; their own tests are in `test_fabric_app_connector_source.py`.

**Requirements**:
- Given a source `rayfin.yml` (a list with `name` and `type`) and a deployed item's (a map keyed by name, with `connector` for the type), should read both through one function into the same records, proven by one connector written both ways giving the same CON findings; given a map with the same key twice, should report it rather than keep the last one, as YAML loaders do
- Given the connector table (type, allowed auth, allowed operations, whether IDs and `version` are required, packages, whether it needs a runtime), should ship it as data in `metadata/` with the Rayfin version it was read from, and take it from the CLI package's own catalog, not only `rayfin connector types`, which hides types that existing projects may still use (`eventhouse`, `fabric-dataagent` and the Microsoft 365 types)
- Given a connector type the table doesn't have, should show the type-dependent rules as `skip` for it and add one `info` finding naming the type and the table's Rayfin version (decision 12: a gap in fab-test, not in the app), never a CON error
- **CON-01**: Given `fabric-semanticmodel` with `auth.type: application`, or no `auth.type`, should fire naming the allowed values; given `delegated`, or `fabric-warehouse` with either value, should pass
- **CON-02**: Given `operations: [executeQuery]` (strings, not `{name}` objects), the same operation twice, `read` on a semantic model, or the preview-era `all` on `fabriciqmcp`, should fire naming the operations the type allows; given no `operations` key, should not fire: Rayfin accepts it, and CON-09 covers it where it matters
- **CON-03**: Given a semantic model with no `itemId`, `itemId: samplemodel`, an unquoted `version: 1` in a source project, a name with a space, or no `name`, should fire once per field; given a GUID, `${ITEM_ID}` or `${ITEM_ID:-<guid>}`, should pass; given `fabriciqmcp` with `config: {}`, should pass, since that type takes no IDs; given a deployed item's `version: 1` (a number), should pass
- **CON-04**: Given a connector named `sales` in `rayfin.yml` whose `rayfin/connectors/sales/schema.ts` is missing, or that has no `sales` key in `AppConnectorsSchema` or `connectorConfigs`, should fire naming the missing place; given a semantic model with no `connectorRuntimes` key, should fire naming the symptom (the query never returns data); given a SQL or Microsoft 365 connector with no runtime, should pass
- CON-04 near misses: given `import.meta.glob` over `rayfin/connectors/*`, should pass, since names are then found at build time; given wiring the helper can't resolve, should show CON-04 as `skip` naming the file, never an error; given a `rayfin/connectors/old/` folder with no connector, should not fire (`rayfin connector remove` keeps it on purpose); given the `// @generated by rayfin connector add` banner, should read the file anyway, since it's the file under test (control: the AUTH rules still skip it)
- **CON-05**: Given `Sales` and `sales`, or `sales` twice, should fire once naming both lines; given `sales` and `sales-eu`, should pass
- **CON-06**: Given a semantic model connector with `@microsoft/rayfin-connector-fabric-semanticmodel` (name from the table) declared in no workspace's `package.json`, should fire naming the install command; given it declared at `^2.1.0` and locked to 2.1.0 beside `rayfin-cli` 2.1.0, should pass, since specs are VER-02's; given it locked to 2.0.3, should fire; given no lockfile, should show `skip` (DEP-01 reports it)
- **CON-07**: Given a connector's literal `itemId` in client source, should warn naming the file and the connector; given the same GUID as the value of `semanticModelId`, should pass, since Rayfin's interaction manager requires it there; given a `${VAR}` in `rayfin.yml`, or the connector's `workspaceId` in source, should never fire
- **CON-08**: Given `useSemanticModelQuery({ connection: 'salse' })` with only `sales` declared, should fire with `did you mean 'sales'`; given `const CONNECTION = 'salse'` in the same file or imported from one in the project, and `querySemanticModel('salse', q)`, and a query factory returning `{ connection: CONNECTION }`, should fire on each, since real apps pass a constant, not a literal; given `'SALES'`, should pass (Rayfin looks names up without case); given a name from a prop or a function call, should not judge it
- **CON-09**: Given `fabric-warehouse` with `create`, `update` or `delete`, or with no `operations`, should warn naming each write granted; given `read` only, or a semantic model, should pass
- **CFG-09** stays `planned` (never runs, no row) until the Service Mode probe's two questions are answered. CON-03 asks whether a target is well formed; CFG-09 asks whether it's portable between environments, so a literal GUID passes CON-03 and only CFG-09 will name it. It reads source projects only: a deployed item always holds real IDs
- Given `rayfin-semantic-app` (the connector fixture) unmodified, should fire no CON rule; given each failing case above generated from a copy of it, should fire exactly the named rule

---

## Rayfin source rules

AUTH-01 to AUTH-06 over TypeScript and JavaScript source, parsed by the pinned Node helper, since each depends on scope, imports or JSX that a regex can't see. Tests (`*.test.*`, `*.spec.*`) and `.d.ts` files are never read, and a name inside a comment or string is never a use.

**Requirements**:
- Given a static `import … from '@microsoft/rayfin-local-dev'`, or a dynamic one outside an `import.meta.env.DEV` branch, should fire AUTH-01 with file and line; given the template's `if (import.meta.env.DEV) { await import(…) }`, a static import in `auth.spec.ts`, or `@microsoft/rayfin-local-dev/vite` in `vite.config.ts`, should pass; given the `/vite` import in `src/main.tsx`, should fire.
- Given an app importing Rayfin auth with no `<AuthGate` anywhere in its JSX, should fire AUTH-02; given the hook-based gate Microsoft's docs show (`if (!isAuthenticated) return <button onClick={signIn}>`), should decide from the fixture whether the rule can recognise it, and if not, name that pattern in the message and docs as a reason to `disable`
- Given `ensureSignedInWithFabric()` at module top level or inside `useEffect`, should fire AUTH-03; inside an `onClick` handler, should pass
- Given `onAuthStateChange`, `findByPk`, or `getToken`/`getSecret` in a functions package, should fire AUTH-04 naming the replacement API
- Given `new RayfinClient({ url: import.meta.env.VITE_RAYFIN_URL })`, the same through `RayfinClient.create(…)`, or `const ws = import.meta.env.VITE_FABRIC_WORKSPACE_ID` used as an API argument, should fire AUTH-05 saying the value is fixed at build time and is wrong after promotion; given the 2.1.0 template's `resolveRayfinConfig({ … import.meta.env.VITE_FABRIC_WORKSPACE_ID … })`, the name in a comment, or its declaration in `vite-env.d.ts`, should pass
- Given `fetch('/graphql', …)` or `fetch(\`${base}/graphql\`)`, should fire AUTH-06
- Given a file with a `// @generated` banner that trips an AUTH rule, should skip it for every AUTH rule; given the same file without the banner, should fire (control)
- Given no Node, should add one `APP.unapplied` naming the AUTH rules and CON-04/07/08, while the other rules still run

**Progress (2026-12-17)**: AUTH-01 to AUTH-06 built, all warnings. The helper parses each file with its pinned TypeScript 4.9.5 (the one tsmetrics-core uses; it parses all 199 fixture files without error) and reports facts per file: imports of `@microsoft/rayfin-local-dev` and Rayfin auth, gate-like JSX, `ensureSignedInWithFabric()` calls and where they sit, superseded calls, `VITE_RAYFIN_*`/`VITE_FABRIC_*` reads and whether they're `resolveRayfinConfig()` arguments, and `fetch` calls on a literal `/graphql` URL. `_fabric_app_auth.py` decides which fire. BUD-03 and the AUTH rules share one helper run over the same files, and with no Node one `APP.unapplied` names every rule it stopped. Decided from the fixtures and Microsoft Learn:

- AUTH-01: `vite.config.*` may import anything, since it runs only in Node; a type-only import is erased, so it passes; `DEV && import(…)` and `DEV ? import(…) : …` count as guarded. An early `if (!import.meta.env.DEV) return` isn't recognised.
- AUTH-02: the to-do templates gate with their own `<AuthGuard>`, so any JSX element named `…Gate` or `…Guard` (or `RequireAuth`, `ProtectedRoute`, `PrivateRoute`) is a gate. The hook-based gate Learn shows (`if (!isAuthenticated) return <button …>`) isn't recognised: the message names it as a reason to disable the rule. An app with no `.tsx`/`.jsx` (`static-blankapp`) shows AUTH-02 as `skip`, not `pass`.
- AUTH-03: fires at module top level or inside any function passed to `useEffect`/`useLayoutEffect`, however deeply nested; anywhere else (a method, a handler) passes. Learn: the pop-up "must be called from a synchronous user-gesture handler"; the message points to `initEmbeddedAuth()` for page load.
- AUTH-04: replacements from Rayfin's skills and Learn: `client.auth.onSessionChange()`, `findById()`, `ctx.Tokens`, `ctx.Secrets`. `getToken`/`getSecret` count only when the nearest `package.json` depends on `@microsoft/fabric-user-data-functions`.
- AUTH-05: one finding per file, at its first raw read, naming each variable; `static-blankapp` trips it too (its `FIXTURE.md` now says so).
- AUTH-06: the URL must be a literal or template whose text has a `/graphql` path; a URL held in a variable isn't followed.

---

## Package and compiler rules

VER-01 to VER-05 and TS-01 to TS-02.

**Progress (2026-12-17)**: VER-01, 02, 04 and 05, and TS-01 and 02, built, with verdicts matching every fixture. TS-01 fires on three of Rayfin's own templates (`todoapp` 1.x and 2.1.0, `static-blankapp`), which set `strictNullChecks` but never `strict: true`; each fixture's `FIXTURE.md` now lists it. TS-01 is a warning (user, 2026-12-17), so a new app made from these templates does not fail.

**Progress (2026-12-17, VER-03)**: `fabric-app --base-ref REF` built with VER-03. Git runs only with the flag, and never fetches. "Source" is every project file git sees as changed against REF (committed, staged, unstaged or untracked) except Markdown, tests (`*.test.*`, `*.spec.*`, `__tests__/`) and folders fab-test never scans; the lockfile counts, since a dependency change ships. VER-03 fires when source changed and the version is the same by semver precedence (build metadata ignored), and whenever the version went down. Like a pull request's diff, both are judged against where the branch left REF (their merge base), so commits REF gained since are never the branch's (review, 2026-12-17). It skips when REF's `package.json` has no readable version (user, 2026-12-17: never a pass for a comparison not made), when the project has no `package.json` at REF (new project), or when its version isn't semver (VER-01's). An unknown REF exits 2 before any check, with the `git fetch` hint for shallow CI checkouts (`git fetch origin main` for `origin/main` too), but only when the `rules` check is selected; a project outside any repository gets `APP.unapplied` (`git`), never exit 2. `bpa`, `all` and `local` refuse `--base-ref` with exit 2 naming `fab-test fabric-app` (only while the flag is on; otherwise argparse's message stands). No `FAB_TEST_FABRIC_APP_BASE_REF` or `fab-test.yml` key: a base ref is per run, not a project setting.

**Requirements**:
- Given `version: "1.2"` or no `version`, should fire VER-01; given `"1.2.0"`, should pass
- Given `@microsoft/rayfin-client` at `^1.36.0` and `@microsoft/rayfin-core` at `1.36.2`, should fire VER-02 once naming every package, spec and `package.json`; given all at `1.36.2`, should pass; given the 2.1.0 template's split (exact `2.1.0` connector packages and `^2.1.0` others, in `packages/frontend`), should fire although the root alone looks consistent. Evidence that this drifts by itself: adding the `analytics` pack rewrote exact `2.1.0` pins to `^2.1.0` (seen by the user 2026-12-15, not re-run; consistent with the pack script, which copies the range of a neighbouring package)
- Given `--base-ref main`, a changed source file and an unchanged `version`, should fire VER-03; given no `--base-ref`, should show VER-03 as `skip` and never run git; given an unknown ref, should exit 2 naming it
- Given no `engines.node`, should fire VER-04 and show VER-05 as `skip`
- Given `engines.node: >=22.13.0` and a locked `rayfin-cli` 2.1.0 (`>=20.0.0 <21 || >=22 <23 || >=24 <25`), should fire VER-05 naming a version that only the app allows (23, 25 or later) and the range to use; given `>=22.13.0 <23 || >=24 <25`, should pass; given no lockfile, or a range fab-test can't parse, should show `skip`. Expected on every new 2.1.0 app, since the template ships the wider range, and only a warning: the CLI's `connector types` ran on Node 26 (2026-12-15), so "excluded" means unsupported, not broken
- Given a tsconfig whose `extends` chain sets `strict: false`, or never sets it, should fire TS-01 at the file that decides it
- Given `experimentalDecorators: true`, or `@microsoft/rayfin-core` with no `ESNext.Decorators` in `lib`, should fire TS-02

---

## Secret rules

SEC-01 and SEC-02, pure Python.

**Progress (2026-12-17)**: built. SEC-01 runs `git ls-files` with `core.fsmonitor` off, since a repository's own config could otherwise make that command run a program; it skips Rayfin's `.agents` kits, whose template `local.settings.json` holds no secrets. SEC-02 reads every `.env*` file present, not only committed ones: Vite builds from whatever is on disk, so a secret-named `VITE_` variable is shipped either way.

**Requirements**:
- Given `rayfin/.env.secrets` tracked in git, should fire SEC-01 naming the file and the `.gitignore` line to add; given it present but untracked, should pass
- Given a project that is not a git repository, should show SEC-01 as `skip` naming why
- Given `import.meta.env.VITE_API_SECRET` in client source or `VITE_CLIENT_SECRET=` in a committed `.env`, should fire SEC-02 naming the variable but never its value
- Given `VITE_RAYFIN_PUBLISHABLE_KEY` or a `pk-` value, should pass SEC-02

---

## Supply-chain rules

DEP-01 to DEP-06 from `package.json` and the lockfile, per decision 8.

**Progress (2026-12-17)**: DEP-01 to DEP-06 built; no fixture trips them. A dependency named like one of the project's own workspaces passes DEP-05 whatever its spec, since the 2.1.0 template uses `"@rayfin-app/shared": "*"` and npm links it locally. The allow-lists live in each rule's `settings` in the catalog; changing them from `fab-test.yml` waits for `rules.fabric_app.settings`. > **No license rule** (user, 2026-12-17). DEP-07 (licenses on an allow-list) was built and then removed: which licenses an organization accepts is a legal policy, not a quality check, and dependency-review and SCA tools already enforce it. This matches `THIRD-PARTY.md`, which states each license as written and never says what it permits.

**Requirements**:
- Given no lockfile, should fire DEP-01 and show DEP-02 to DEP-06 as `skip`
- Given `package.json` with `react: ^19.2.7` and the lockfile root with `^19.2.0`, should fire DEP-02 naming both specs
- Given a package resolved from `http://` or an unlisted registry, should fire DEP-03; given `rules.fabric_app.settings.DEP-03.registries` naming that registry, should pass
- Given a registry package with no `integrity`, should fire DEP-04
- Given `"lib": "github:org/lib"`, `"x": "*"` or `"y": "latest"`, should fire DEP-05; given `workspace:*` or `file:./packages/shared`, should pass
- Given a dependency with `hasInstallScript: true` not on the allow-list, should fire DEP-06 naming the package and its path in the tree
- Given a `pnpm-lock.yaml`, should run DEP-01, DEP-02 and DEP-05, show the rest as `skip` naming npm-lockfile support, and add one `info` finding saying so (decision 12)

---

## File and complexity budgets

BUD-01 to BUD-03 per decision 6.

**Progress (2026-12-17)**: built. BUD-01/02 count lines in Python as aidd does (`text.split("\n").length`, so a trailing newline counts), and run without Node; BUD-03 runs the helper only when it is enabled and the project has files to score, and with no Node adds one `APP.unapplied` and a `skip` row. One finding per function over the budget, at the function's line. The React note goes on the first `.tsx`/`.jsx` BUD-03 finding of each project; its `docs/FABRIC-APP-RULES.md` link waits for the Documentation task, and the budgets from `fab-test.yml` wait for `rules.fabric_app.settings` (the catalog's `settings` work now). > **BUD-02 is a warning** (user, 2026-12-17). Rayfin's universal-app template (`rayfin-blank-app`, `-biome-app`, `-semantic-app`) ships `scripts/scaffold.mjs`, its capability-pack tool (`npm run pack:add`), at 1,378 to 1,481 lines, so an error would fail every new universal app; 13 to 14 of each fixture's BUD-03 findings are in that folder too. The October proof measured `packages/frontend/src` only, so it missed this. Rejected: a third, higher error ceiling (AIDD gives no number for it, and the file grew 103 lines between template versions), and skipping `scripts/` (decision 6: no allowlist). Settings keys: `max_lines` (BUD-01/02) and `max_complexity` (BUD-03).

**Requirements**:
- Given source files of 400, 401, 800 and 801 lines, should fire nothing, BUD-01, BUD-01, and BUD-02 (not also BUD-01), each naming the file, its lines and the budget
- Given an 801-line `*.test.tsx`, `.d.ts`, `routeTree.gen.ts` or `// @generated` file, should not fire; given the same 801 lines in a plain `.ts`, should fire BUD-02 (control)
- Given functions with complexity 9 and 10, should fire BUD-03 only for the 10, naming the file, the function's line and its score
- Given no Node, should add `APP.unapplied` for BUD-03 (decision 12) while BUD-01/02 still run
- Given a BUD-03 finding in a `.tsx` component, should say once per run, in the default output, that a React component is one function to `tsmetrics-core`, so each JSX conditional counts, linking `docs/FABRIC-APP-RULES.md`
- Given the same commit on Windows and Linux, should report identical counts (CRLF and LF count alike)
- Given `rules.fabric_app.settings` raising the hard budget, should apply it, and `config --show` should list it as a delta from AIDD's default

---

## Type check

**Progress (2026-12-18)**: built (`_fabric_app_types.py`, shared runner `_fabric_app_node.py`). Every requirement below has a test in `tests/test_fabric_app_types.py` (a stand-in tsc that is a real Node process; the tree-hash test and its planted-write control included). The copy's `node_modules` is mirrored, not linked whole: npm links workspace packages by absolute path, so a wholesale link made `@rayfin-app/shared` resolve to the real package, whose `dist` doesn't exist, and `tsc -b` failed with TS2307 on `rayfin-blank-app`; each entry now links back except workspace packages, which link to their copies (Windows: junctions for folders, a copy for loose files, since file symlinks need a privilege). Links are removed before the copy is, so cleanup can't reach the project's packages. Real tsc on all six installed fixtures: no diagnostics, nothing written into them (`tests/test_fabric_app_live.py`).

Run the project's own `tsc -b` in a temporary copy of the project (its `node_modules` linked, not copied), since build mode rejects `--noEmit` on Rayfin's template (TS6310) and otherwise writes `.tsbuildinfo` into the project.

**Requirements**:
- Given a type error, should produce one error finding with file, line, column and `tsc:TSnnnn`
- Given a project reference graph, should report each referenced project's errors once, and write one `test_results` row per project in the graph; given a tool error, no rows claiming a pass
- Given no `typescript` in the project's `node_modules`, should add `APP.unapplied` for `types` naming `npm ci` (decision 12)
- Given a clean fixture, should leave the project byte-for-byte unchanged (no `.tsbuildinfo`, `dist` or emitted `.d.ts`), proven by hashing the tree before and after; and the same hash check should catch a planted write (control)
- Given a project without project references, should run `tsc --noEmit -p` in place, since nothing is emitted there
- Given a finding from the temporary copy, should report the path relative to the real project, never the temporary one
- Given a project opened as `c:\app` or `C:\app` on Windows, should start the tool with an uppercase drive letter and give identical findings for both. Measured 2026-12-15: `tsc` gave the same result either way; Vitest is reported to fail on a lowercase drive, so this costs one line and prevents a class of surprises

---

## Project lint

**Progress (2026-12-18)**: built (`_fabric_app_project_lint.py`); every requirement below has a test in `tests/test_fabric_app_project_lint.py`. Packages are the root and each npm workspace (`read_packages`); a linter binary is looked up from the package's folder up to the project root, as Node resolves it. Real linters on the installed fixtures match each `FIXTURE.md`: `rayfin-biome-app`'s two Biome a11y errors and 26 warnings and notes, and the to-do apps' one `react-refresh/only-export-components` warning.

Wrap the project's ESLint (`--format json`) and Biome (`--reporter=sarif`) per decision 4.

**Requirements**:
- Given an ESLint error and a warning, should map them to error and warning findings prefixed `eslint:`
- Given a Biome SARIF result, should map `error`/`warning`/`note` to error/warning/info and prefix `biome:`; given a Biome `parse` diagnostic, should report it as an error naming the file, not drop it
- Given a universal-app, should lint `packages/frontend` from its own directory with its own config, and write one `test_results` row per package linted
- Given neither linter configured, should show `lint` as `skip` naming both config files (the project's choice, decision 12)
- Given a linter configured but not in `node_modules`, should add `APP.unapplied` for `lint` naming `npm ci`
- Given an ESLint config that throws on load, should produce one error finding quoting the tool's message, not a crash
- Given a project opened as `c:\app` or `C:\app` on Windows, should start ESLint and Biome with an uppercase drive letter and compare returned paths without regard to case: both tools gave the same findings either way but echo the drive letter they were given (measured 2026-12-15), so a case-sensitive prefix strip would leave absolute paths in the report

---

## Secret scanning

SEC-03 via gitleaks per decision 7.

**Progress (2026-12-17)**: built. gitleaks runs from the project folder on `.`, so fingerprints are relative (`src/a.ts:github-pat:2`, forward slashes on Windows too) and a `.gitleaksignore` works on every machine. The config is fab-test's constant (`_fabric_app_secret_scan.py`): gitleaks' default rules, `pk-` keys allowed by secret, and dependencies, build output, lockfiles, `.agents`, `.git` and fab-test's own folders skipped by path. The report's `Secret` and `Match` are never read. Findings carry `tool_rule` and `check: secrets`. No fixture trips SEC-03. The count of ignored fingerprints in the summary waits for the Report task.

**Requirements**:
- Given a committed Azure client secret or GitHub token in source (generated at test time), should fire SEC-03 naming file, line and the gitleaks rule in `tool_rule`, with the value redacted in every output
- Given `node_modules`, `dist` and lockfiles each holding a planted token, should exclude them from the scan; given the same token in `src/`, should fire (control)
- Given a `.gitleaksignore` in the project, should honor it and list the ignored fingerprints count in the summary
- Given the same tree scanned twice, should produce identical findings
- Given a platform with no gitleaks build, should add `APP.unapplied` for `secrets` (decision 12) and still run SEC-01/02

---

## Checks that can't run

Decision 12, shared by every check above.

**Progress (2026-12-18)**: the `types` and `lint` cases built with those checks: `tests/test_fabric_app_command.py` runs an uninstalled `rayfin-todo-app` copy through the CLI (one warning each naming `npm ci`, the pure-Python rules still run; an error and exit 1 under `CI`, `GITHUB_ACTIONS` or `TF_BUILD`; local under `CI=false` or `CI=0`; nothing for either under `--check rules`). The shared CI test is `_ci.under_ci`.

**Requirements**:
- Given a project without `node_modules` and the default checks, should add one `APP.unapplied` warning each for `types` and `lint`, naming `npm ci` in the project folder, and run every pure-Python rule
- Given the same project with `CI=true`, `GITHUB_ACTIONS=true` or `TF_BUILD=True`, should make each `APP.unapplied` an error and exit 1; given `CI=false` or `CI=0`, should treat it as local
- Given `--check rules`, should add no finding for `types` or `lint`: a check not asked for is not unapplied
- Given the CI test moved out of `_pbir_rule_sources.py` into a shared module, should keep the slicer contract's `unapplied` finding unchanged, proven by its existing tests and a `pbir` run through the CLI

---

## Report, summary and telemetry

The `fabric-app` envelope through every output surface.

**Requirements**:
- Given a run, should call `attach_report` before `write_envelope`, with one row per catalog rule, rows for what each tool checked, and a findings table grouped by `check`
- Given a passing and a failing fixture, should run `fabric-app` through the installed console script under `-q`, the default, `-v`, `--format json`, `--report` and `--open-report` (vision.md, output modes): `-q` prints fab-test's one result line per project and the wrapper adds nothing; the default adds each finding and the next step; `-v` adds per-check detail (tool versions, files counted); `--format json` keeps stdout one document carrying `version`, with logs on stderr; the HTML report shows what the terminal shows
- Given a run, should show `rayfin_version` in the envelope, the summary row and the report header, so a finding that appears after an upgrade is traceable to the Rayfin generation checked
- Given telemetry enabled, should ship `artifact_type: AppBackend`, `analyzer: fabric_app`, `rayfin_version` and per-check counts, and never a secret, a file's content, or a redacted value
- Given a secret planted in a fixture (CFG-05 and SEC-03), should find it in none of stdout, stderr, the envelope, the report, the run manifest or the telemetry payload, by a search that finds it in the fixture file itself (control)

---

## Documentation

All three callers, per vision.md's Definition of Done, plus a page on why the checks matter and what they cannot do.

**Progress (2026-12-18)**: built; every requirement below has a test in `tests/test_fabric_app_documentation.py`. `docs/FABRIC-APP-RULES.md` is generated (`tools/generate_fabric_app_rules_doc.py`) from the catalog and a prose template, `tools/fabric-app-rules.template.md`, so the rule tables can't drift; the test fails on a hand edit. Every catalog rule now has `source_urls` (27 added, each page and anchor checked live): Microsoft Learn's Fabric Apps pages first, then npm, Vite, TypeScript and semver for what Learn doesn't cover, and AIDD's `aidd-churn` skill (v3.1.0) for the budgets. AIDD gives only the 400-line and complexity-9 thresholds; the page says BUD-02's 800 is fab-test's own. The BUD-03 React note links the page's `#react-components-and-bud-03` section. Pipeline snippets: `docs/examples/github-actions/fabric-app.yml` (`pull_request`, `permissions: contents: read`, `persist-credentials: false`, no secrets) and `docs/examples/azure-devops/fabric-app.yml` (PR validation, no variable groups, no `System.AccessToken`), both `npm ci --ignore-scripts` then the default checks with `--base-ref`. THIRD-PARTY now says the helper installs into the per-user tool cache (it still said `.fab-test-tools/`) and that `types` and `lint` run the project's own tools, which fab-test doesn't ship. **Version: no bump.** `1.10.0b11` is neither tagged nor on PyPI (b10 is), and vision.md ships changes in the current beta while it is unpublished; the skill frontmatter already names b11. `skill --show`: an install written by b10 shows `outdated`, `--install claude` updates every file, then `current` (checked in a scratch repo). An install written by this same unpublished b11 is kept, not updated, by design: same-version files that differ are treated as the user's edits. Not done here, recorded for Configuration: `rules.fabric_app` naming an `eslint:` rule exits 2 with "not in fabric-app-rules.json", not a line naming the project's lint config as decision 10 says; the page documents what happens today.

**Requirements**:
- Given `docs/FABRIC-APP-RULES.md`, should open with "Why these checks matter": a Fabric App runs inside Fabric under the signed-in user's identity, so a leaked secret, an XSS sink or a compromised dependency acts with that user's access to workspace data; each check family gets one paragraph naming the concrete failure it prevents (for example, Vite inlines every `VITE_*` variable into every user's browser)
- Given the same page, should follow with "What `fabric-app` gives you" (user, 2026-12-16), in these terms: a check before deployment, with no sign-in or workspace, where Rayfin has no offline check of its own; the same commit gets the same verdict; failures that deploy cleanly and then show a page with no data are caught (CON-04, CON-08); leaked secrets, unsafe redirects and risky packages are caught in an app that runs as the signed-in user; and a check that can't run says so, as a warning locally and an error in CI, never a false pass
- Given the same page, should state plainly that a passing run is a floor, not a verdict: static checks cannot judge business logic, authorization design, data exposure through the data API's row-level security, test coverage, UX or performance, and an app can pass every rule and still be wrong
- Given the same page, should name the practices still required alongside the gate, in plain terms that don't name fab-test's own development process: tests written first, small reviewable modules, code review by a person (including of AI-generated code, which writes plausible code that passes lint), threat modeling for auth and data paths, and dependency upgrades on a schedule
- Given the same page, should explain why a rule is never silenced by an allowlist (fix the file, don't excuse it), and that `disable` exists for a documented reason recorded in `fab-test.yml`, visible in every report
- Given the same page, should say what project code `fabric-app` runs (decision 4) and why a pull-request job runs it with no secrets and a read-only token; and what `APP.unapplied` means and why it fails CI (decision 12)
- Given the README and the fab-test skill, should carry a short version of all three messages (why it matters, what it gives you, and that it doesn't replace good practice) linking to `docs/FABRIC-APP-RULES.md`, so an agent reading the skill treats a pass as necessary, not sufficient
- Given the shipped analyzer, should add `docs/FABRIC-APP-RULES.md` (every rule, its fix, its source link), and update README, QUICK-VALIDATION, the fab-test skill in SudoLang and its byte-identical packaged copy, `fab-test.schema.json`, THIRD-PARTY.md and the CHANGELOG; `fab-test skill --show` should report an installed harness copy as `outdated` before and `current` after reinstalling
- Given the pipeline caller, should ship GitHub Actions and Azure DevOps snippets for a PR job running the default checks after `npm ci`, on `pull_request` with `permissions: contents: read` and no secrets
- Given the version, should bump to the next `1.10.0bN` beta and re-stamp the skill's frontmatter, per vision.md's Versioning section

---

## Quality gates

Always last; nothing follows it.

**Progress (2026-12-18, interim run, not closed)**: run on `dev-rayfin-app` after merging `dev`, on Windows. Passed: `ruff check .`; the non-Playwright suite with coverage (5207 passed, 87%) and the Playwright half appended (229 passed, 89.66%, floor 80%), the ratchets and `test_analyzer_contract_parity.py` among them; the same suite with `GITHUB_ACTIONS=true CI=true` (5207 passed); every `tests/test_fabric_app_*.py` with `FAB_TEST_REQUIRE_TOOLS=1` (490 passed, none skipped). Through the CLI: all six `rayfin-*` fixtures match their `FIXTURE.md` for every built rule (the ESLint and Biome rows wait for Project lint); a failing copy with a planted `client_secret` in `rayfin.yml` and a `ghp_` token in `src/` fails with CFG-05 and SEC-03, and neither value appears in any output (control: both found in the copy). `local` runs fabric-app on all six; `all` does with `fabric_app` added to a project's `fab_test_all`. New `tests/test_fabric_app_live.py` (Live CI, Linux job) runs the real helper and gitleaks on the fixtures against a recording and pins the `--workspace` refusal.
Still open before this section can close (`all --workspace`, `types`, `lint` and Documentation built since, 2026-12-18): nothing; the network-isolation probe passed on Linux and the user confirmed it (2026-12-18, see Analyzer registration). The section closes with a final run of the requirements below on the branch's last commit. Seen on Windows: Python's TLS can't verify github.com until Windows' own TLS has fetched the USERTrust ECC root, so a first gitleaks download can fail with "certificate is not trusted" (`SEC-03` reported `APP.unapplied`, as designed); each project process also downloads gitleaks separately when the cache is empty.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets (with `ruff` installed), `tests/test_quality_ratchets.py`, `tests/test_analyzer_contract_parity.py`, the coverage floor on the full suite (`-n auto -m "not playwright" --cov`, then `-m playwright --cov --cov-append --cov-fail-under=80`), and the CI-environment run with `GITHUB_ACTIONS=true CI=true` (vision.md, Definition of Done)
- Given a runner with Node and gitleaks, should run the `fabric-app` tests once with `FAB_TEST_REQUIRE_TOOLS=1`, so none skips for a tool the runner has
- Given the fixtures, should run `fab-test fabric-app` through the installed CLI on each `rayfin-*` fixture and on a failing copy generated as the rule tasks' tests generate them, then `local`, `all` with `fabric-app` opted in, and `all --workspace`, comparing each verdict with the Expected findings in its `FIXTURE.md`
