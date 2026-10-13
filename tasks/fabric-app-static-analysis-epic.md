# Fabric App Static Analysis Epic

**Status**: 🔄 IN PROGRESS — fixtures and tool proof done (2026-10-11); all decisions recorded (2026-10-12); registration starts after Core Module Split.
**Goal**: `fab-test app` gives a Fabric App (Rayfin project) a local, deterministic quality and security gate on AIDD's conventions — Rayfin configuration and source rules, a review of the DAX the app sends to semantic models (business logic belongs in model measures, not in app queries), secrets, supply chain, versioning, TypeScript, the project's own linter, a pinned React/accessibility/security lint baseline, and file and complexity budgets — with `npm audit` and `aidd churn` as opt-in, time-dependent checks.
**Version Bump**: next public beta (`1.9.0bN`), per vision.md's beta rule; MINOR once the beta series ends.

## Overview

Fabric Apps (REST type `AppBackend`, portal "App (preview)") have no Fabric-side validation, and each repository hand-rolls lint, budget, audit and versioning scripts that drift: clientfirsttech/pq-lint has `check-file-budget.ts` (800 lines, no allowlist), `npx aidd churn` and an `npmAuditBeforeLog` gate; pqer-website has only Biome's recommended rules; Rayfin's own template ships ESLint with `react-hooks` but no accessibility, XSS, security, secret or supply-chain checks. Rayfin has no `check`/`validate` command (`rayfin up --dry-run` resolves the workspace, so it is not offline), yet its agent rules are statically checkable. `AppBackend` is not in Fabric Git integration and its exported definition (`rayfin.yml`, `dab-config.json`, `static-app.zip`, `.platform`) is built output, so source is found by Rayfin project markers. Every default check reads only the commit, the lockfile and `node_modules`: same input, same verdict. Journey: [plan/story-map/fabric-app-static-analysis.yaml](../plan/story-map/fabric-app-static-analysis.yaml). Registration touches `fab_test_registry.py` (973/973), `fab_test_execution.py` (919/919) and `fab_test_parser.py` (19 lines of headroom), so Core Module Split lands first; everything new lives in new modules (`invoke_app.py`, `_app_rules.py`, `_app_checks_*.py`, `_app_toolchain.py`), and bootstrap logic sits beside `_npm_toolchain.py`, not in `_analyzer_tool_bootstrap.py` (798/800).

Decisions to approve:

1. **Name and scope**: analyzer `app` (alias `rayfin`); envelope `analyzer` `app`; telemetry `artifact_type` `AppBackend`. In `fab-test local`; opt-in for `fab-test all` via `fab_test_all`, as a11y is. Source only: `app --workspace` exits 2 naming the reason, and `all --workspace` skips it.
2. **Discovery**: a project root is the parent of a `rayfin/rayfin.yml` that has a `package.json` beside it. Never scanned: `node_modules`, `dist`, `.output`, `coverage`, `.agents`, `rayfin/.temp`, `.fab-test-*`. `--artifact NAME` matches the root folder's name. In npm workspaces, each package with its own `eslint.config.*` or `biome.json` is linted from its own directory; versioning and supply chain read the root.
3. **Checks and selection**: `--check` takes a comma list and replaces the default set. `default` = `rules,types,lint,baseline,secrets`; the time-dependent `audit` and `churn` run only when named (`--check default,audit`). One envelope per project; each finding carries a `check` field and a `rule` id; catalog rules get one `test_results` row each (pass/fail/skip), as `rdl` does.
4. **Project toolchain**: tsc and the project's linter run from the project's `node_modules` with its config (AIDD: obey the project's lint rules) — ESLint when `eslint.config.*` exists, Biome when `biome.json` exists, both when both do. fab-test never runs `npm install`, a build, or a project script. Missing `node_modules` makes `types` and `lint` `skip` naming `npm ci`; pure-Python rules still run.
5. **Baseline lint** (fab-test's own, pinned): one ESLint pass from fab-test's cached toolchain, independent of the project's linter, with `jsx-a11y` recommended, `@eslint-react` recommended and `react/no-danger`/`jsx-no-script-url`/`jsx-no-target-blank` equivalents (only when `react` is a dependency), `no-unsanitized`, `eslint-plugin-security` recommended, and core `no-eval`/`no-implied-eval`/`no-new-func`. A rule family the project already enables (ESLint `--print-config`, or Biome `recommended` for its `a11y` and React rules) is left out to avoid duplicate findings. Angular and static projects get the security families only.
6. **Budgets** (AIDD module budgets, identical to fab-test's own and pq-lint's): source file > 400 lines warning, > 800 error, lines counted as `aidd churn` counts them; function complexity > 9 warning, computed as `aidd churn` computes Cx (max per-function cyclomatic complexity via `tsmetrics-core`) by a pinned helper with a parity test. No allowlist: tests (`*.test.*`, `*.spec.*`, `__tests__/`), `.d.ts`, `*.gen.ts` and files with a `// @generated` banner are excluded by rule. Bundle size is out of scope.
7. **Secret scanning**: gitleaks, pinned release verified by sha256 and cached like Tabular Editor, run in `dir` mode from the project root (never git history, so it is deterministic, and fingerprints stay stable for `.gitleaksignore`), with its built-in rules and a fab-test config that allowlists Rayfin `pk-` publishable keys and excludes dependencies, build output and lockfiles; `--redact` on every run.
8. **Supply chain from the lockfile only**: npm `package-lock.json` v2/v3 is fully supported; `pnpm-lock.yaml` gets DEP-01, DEP-02 and DEP-05; other lockfiles get DEP-01 only, with a `skip` row naming the gap.
9. **Time-dependent checks**: `--check audit` runs `npm audit --json` and fails on any vulnerability (AIDD's `npmAuditBeforeLog`; threshold in settings); `--check churn` runs `aidd churn --json` from fab-test's pinned toolchain and reports hotspots over the review thresholds as warnings. Both stamp `time_dependent: true` on the envelope, and the summary says so.
10. **Configuration**: `rules.app` in `fab-test.yml` with `settings`, `disable` (`{RULE-ID: reason}`) and `severity`, validated like `rules.rdl` (typed, ranged, never coerced; `extend` refused); `init` writes the block from the catalog. Tool findings follow their owner: `eslint:`/`biome:` are tuned in the project's own lint config (AIDD: obey the project's rules), so `rules.app` naming one exits 2 naming that file; `baseline:` rules are fab-test's own, so `severity` and `disable` take a rule (`baseline:jsx-a11y/alt-text`) or a family (`baseline:security/*`); `tsc:` is never overridable; SEC-03 findings are silenced per finding only by the project's `.gitleaksignore`; `audit:` is tuned by `settings.audit.level`.
11. **DAX review**: every DAX query the app sends to a semantic model is linted by a pure-Python DAX tokenizer (strings, `""` escapes, `//` `--` `/* */` comments, `'Table'[Column]`, `[Measure]`, function calls; no network, no model needed). Queries are found in `*.dax` files (Rayfin's convention: one `EVALUATE` per file under `src/queries/`) and in TypeScript string and template literals that begin with `EVALUATE` or `DEFINE`, or are passed as `query` to `executeQuery`, extracted by the same pinned Node helper as BUD-03 using the TypeScript compiler API. The principle: an app query should select grain, filter and **reference model measures**; calculations, KPIs, time intelligence and filter-context changes belong in the semantic model, where Power BI reports share them, BPA reviews them and `fab-test pql-test` tests them. Rayfin's own `query-design` skill supplies seven anti-patterns, checked as DAX-07 to DAX-12. Business-logic rules are warnings by default (some queries legitimately compute; decided 2026-10-12), except where the result is wrong or unsafe. The review stays model-free (decided 2026-10-12): it never reads the semantic model, so it cannot say whether a referenced `[Measure]` exists — that belongs to running the query, or to `fab-test pql-test` against the model.

Rule catalog (`metadata/rules/app-rules.json`; default severity; all pure Python unless noted):

| ID | Rule | Sev | Reads |
|---|---|---|---|
| CFG-01 | Password auth is disabled (`services.auth.password.enabled` not true) — deployed apps use Fabric SSO only; a warning, since Rayfin's own `todoapp` and `static-blankapp` templates enable it (decided 2026-10-12) | warning | rayfin.yml |
| CFG-02 | When auth is enabled, Fabric SSO is enabled (`services.auth.fabric.enabled`) | error | rayfin.yml |
| CFG-03 | `staticHosting.assetAccess` is set explicitly; `public` is a warning naming that APIs stay protected | warning | rayfin.yml |
| CFG-04 | `allowedRedirectUris` has no wildcard and no `http://` other than localhost | error | rayfin.yml |
| CFG-05 | No literal secret value: `smtp.password` and any key named like password/secret/token/key must be `${VAR}` | error | rayfin.yml |
| CFG-06 | `auth` and `data` declared explicitly; `data.enabled` requires `dialect: mssql` | error | rayfin.yml |
| CFG-07 | Functions use `auth.type: application` | error | rayfin.yml |
| CFG-08 | No deprecated keys (`services.connectors.enabled`, `frontend`, `publishable_key`) | warning | rayfin.yml |
| AUTH-01 | `@microsoft/rayfin-local-dev` only as a dynamic import inside `import.meta.env.DEV` | error | source |
| AUTH-02 | An app using Rayfin auth renders `AuthGate` | warning | source |
| AUTH-03 | `ensureSignedInWithFabric()` only inside an event handler | warning | source |
| AUTH-04 | No superseded APIs: `onAuthStateChange`, `findByPk`, `getToken`/`getSecret` in functions | warning | source |
| AUTH-05 | Client built with `resolveRayfinConfig()`, not `new RayfinClient` from `VITE_RAYFIN_*`; no `VITE_FABRIC_*` reads | warning | source |
| AUTH-06 | No raw `fetch` to a `/graphql` endpoint; data goes through the Rayfin client | warning | source |
| SEC-01 | No secret-bearing file tracked by git: `rayfin/.env`, `rayfin/.env.secrets`, `.env.local`, `local.settings.json`, `rayfin/.deployments.json` | error | git index |
| SEC-02 | No `VITE_*` variable named like a secret (`SECRET`, `PASSWORD`, `TOKEN`, `PRIVATE`, `API_KEY`) in client source or committed `.env*`; `PUBLISHABLE` and `pk-*` allowed | error | source |
| SEC-03 | Secret-scanner finding (gitleaks, decision 7) | error | files (gitleaks) |
| DEP-01 | A lockfile exists | error | lockfile |
| DEP-02 | Lockfile root specs equal `package.json` specs | error | lockfile |
| DEP-03 | Every package resolves over `https` from an allowed registry (setting; default npmjs and `npm.pkg.github.com`) | error | lockfile |
| DEP-04 | Every registry package has an `integrity` hash | error | lockfile |
| DEP-05 | No `git:`, URL, tarball, `*` or `latest` specs (`workspace:` and in-repo `file:` allowed) | error | package.json |
| DEP-06 | Packages with install scripts are on the allow-list (setting; default: what Rayfin's own toolchain needs — `esbuild`, `@swc/core`, `fsevents`, `keytar`, `protobufjs`, `@azure/msal-node-extensions`, `@azure/msal-node-runtime`, `@vscode/deviceid`) | warning | lockfile |
| DEP-07 | Every package's license is on the allow-list (setting; MIT, ISC, Apache-2.0, BSD-2/3-Clause, 0BSD, BlueOak-1.0.0, CC0-1.0, Unlicense, Python-2.0, CC-BY-4.0) | warning | lockfile |
| VER-01 | `package.json` `version` is valid semver | error | package.json |
| VER-02 | `@microsoft/rayfin-*` share one exact version (Rayfin's rule; templates ship caret ranges) | warning | package.json |
| VER-03 | Version bumped against `--base-ref` when source changed; skipped without `--base-ref` | error | git |
| VER-04 | `engines.node` is declared | warning | package.json |
| TS-01 | `strict: true` in the app's tsconfig | error | tsconfig |
| TS-02 | No `experimentalDecorators`/`emitDecoratorMetadata`; `lib` includes `ESNext.Decorators` when `@microsoft/rayfin-core` is used | error | tsconfig |
| DAX-01 | Query defines its own measures, columns or tables (`DEFINE MEASURE`/`COLUMN`/`TABLE`): define them in the model | warning | DAX |
| DAX-02 | Query aggregates model columns itself (`SUM`, `AVERAGE`, `COUNTROWS`, `DISTINCTCOUNT`, any `…X` iterator) instead of referencing a measure | warning | DAX |
| DAX-03 | Query changes filter context (`ALL`, `ALLEXCEPT`, `ALLSELECTED`, `REMOVEFILTERS`, `USERELATIONSHIP`, `CROSSFILTER` inside `CALCULATE`/`CALCULATETABLE`); slicer filters through `TREATAS`/`KEEPFILTERS`, Rayfin's highlight-query pattern, pass | warning | DAX |
| DAX-04 | Output column derives a KPI: arithmetic between measures, `DIVIDE`, `IF`/`SWITCH` over measures (e.g. a YoY %): make it a measure | warning | DAX |
| DAX-05 | Time intelligence in the query (`DATESYTD`, `TOTALYTD`, `SAMEPERIODLASTYEAR`, `DATEADD`, `PARALLELPERIOD`, `DATESINPERIOD`, …) | warning | DAX |
| DAX-06 | Query complexity over threshold: function calls (default 15), nesting depth (default 6) or `VAR`s (default 3) | warning | DAX |
| DAX-07 | `FORMAT()` in a query (Rayfin anti-patterns 2–3: text breaks sorting and charting) | warning | DAX |
| DAX-08 | `UNION` mixing grains (anti-pattern 1) | warning | DAX |
| DAX-09 | `GENERATE`/`CROSSJOIN`/`NATURALLEFTOUTERJOIN`/`ADDMISSINGITEMS` for dimension completeness (anti-pattern 4) | warning | DAX |
| DAX-10 | Decorative text: `&` with a string literal in an output column (anti-pattern 5) | warning | DAX |
| DAX-11 | `SELECTCOLUMNS` whose every argument is a bare column or measure, i.e. renaming only (anti-pattern 6) | warning | DAX |
| DAX-12 | BLANK replaced with a placeholder: `IF(ISBLANK(…))`, `COALESCE(…, 0)`, a third `DIVIDE` argument (anti-pattern 7: defeats BLANK elimination, explodes the result set) | error | DAX |
| DAX-13 | More than one `EVALUATE` in a `.dax` file (Rayfin's "Must": one grain per file) | error | DAX |
| DAX-14 | No `ORDER BY` (Rayfin's "Must": stable, diffable results) | warning | DAX |
| DAX-15 | A query built by splicing a non-literal value into DAX text (template `${}`, `+`, `.replace`, `.concat`) without passing it through an escape helper (setting; default names `escapeDaxString`, `daxString`, `daxNumber`): the connector has no query parameters, so this is DAX injection | error | source (helper) |
| DAX-16 | DAX outside a `.dax` file (an inline literal in a component or hook), or a raw `fetch` to the Power BI `executeQueries` REST endpoint bypassing the connector | warning | source (helper) |
| BUD-01 | Source file over the soft budget (400) | warning | source |
| BUD-02 | Source file over the hard budget (800) | error | source |
| BUD-03 | Function complexity over the threshold (9) | warning | source (helper) |

Tool findings carry the tool's own rule id, prefixed: `tsc:TS2322`, `eslint:react-hooks/rules-of-hooks`, `biome:lint/a11y/useAltText`, `baseline:jsx-a11y/alt-text`, `audit:GHSA-…`, `churn:hotspot`.

---

## Fixture projects and tool proof

Proof gate before any wrapper: scaffold fixtures with `npm create @microsoft/rayfin`, commit them under `fabric-artifacts/`, and confirm every tool this epic wraps behaves as planned on them.

**Requirements**:
- Given `universal-app` (React, ESLint), `static-blankapp` (no React, from awesome-rayfin) and `todoapp` (flat layout), should commit each with its `package-lock.json` and record the exact create command, Rayfin version and Node version in a `FIXTURE.md` — ✅ `rayfin-blank-app` (universal-app), `rayfin-todo-app` (flat, React) and `rayfin-static-app` (flat, no React; `--template-name "Blank App"`) committed on Node 24.21.0; create-rayfin 1.36.2 supports Node 20/22/24 only, and runs with `RAYFIN_TELEMETRY_OPTOUT=1`
- Given Rayfin's own templates, should record which rules they trip — `todoapp` and `static-blankapp` ship `password.enabled: true` (CFG-01), `todoapp` imports `@microsoft/rayfin-local-dev` statically (AUTH-01) and builds its client from `VITE_*` (AUTH-05), `static-blankapp` has no `assetAccess` (CFG-03) and a deprecated `publishable_key` (CFG-08): Rayfin's older templates break its current agent rules, so CFG-01 is a warning (decided 2026-10-12: an error would fail these templates out of the box, and Rayfin's docs don't say what `password.enabled` does once deployed)
- Given a copy of `universal-app` with `biome.json` replacing `eslint.config.js`, should commit it as the Biome fixture — ✅ `rayfin-biome-app` (Biome 2.5.15, `preset: recommended`); it reports two a11y errors in Rayfin's template code that the template's ESLint config misses
- Given each fixture, should confirm the type check runs without writing into the project, and record the decision in this epic — ❌ `tsc -b --noEmit` fails on `rayfin-blank-app` with TS6310 ("Referenced project … may not disable emit") and writes `.tsbuildinfo` into three packages; the Type check task now runs the project's own `tsc -b` in a temporary copy instead
- Given each fixture, should confirm `eslint --format json`, `eslint --print-config` and Biome emit parseable output from the project's `node_modules` — ESLint ✅ on three fixtures; Biome ✅ with `--reporter=sarif` (SARIF 2.1.0, byte-identical across runs), not `json`, which Biome marks experimental; a Biome config error is plain text on stderr with exit 1; `--print-config` ✅ (the template enables 83 rules: 16 `react-hooks`, and no `jsx-a11y`, `react/`, `security`, `no-unsanitized` or `no-eval` — the gap the baseline fills)
- Given the `universal-app` fixture, should confirm the complexity helper's per-file Cx equals `aidd churn --json`'s `complexity` for every file, and record any mismatch as a blocker — ✅ a 40-line helper over aidd 3.1.0's own `tsmetrics-core` matches `aidd churn` on all 157 fixture files, 0 Cx and 0 LoC mismatches; it needs no git history
- Given Rayfin's template code, should record how loud the budgets are — BUD-03 fires 2–6 times per fixture (Cx 75 `Welcome.tsx`, 61 `auth-gate.component.tsx`) and BUD-01 once (`Welcome.tsx`, 477 lines): a React component is one function to `tsmetrics-core`, so every JSX conditional counts; they stay warnings, and the docs say why
- Given the same fixture scanned twice by gitleaks in `dir` mode, should produce byte-identical JSON, and confirm redaction hides values — ✅ gitleaks 8.30.1 (sha256 checked; `windows_arm64` exists): identical on all four fixtures; a planted GitHub token is caught as `github-pat` with `Secret` and `Match` both `REDACTED` and the value absent from the report; default rules flag Rayfin's `pk-` publishable key as `generic-api-key`, so fab-test's config allowlists `^pk-[A-Za-z0-9]{16,}$`, and excludes `node_modules`, `dist` and lockfiles
- Given the npm lockfile, should confirm `integrity`, `resolved`, `license` and `hasInstallScript` are present where DEP-03/04/06/07 expect them — ✅ all four are lockfile v3, https-only `registry.npmjs.org`, with `integrity` and `license` on every registry package and root specs equal to `package.json`; workspace links have no `resolved`, so DEP-03/04 skip them; every template carries install-script packages through `@microsoft/rayfin-cli`
- Given a rule, its failing case is written by the task that implements the rule, test first, as a small fixture or a generated copy of a template fixture (never committed secrets: SEC fixtures are generated at test time), so no `-Fail` fixtures are built ahead of their rules
- Given a clean fixture, should trip only the findings listed in its `FIXTURE.md` — the unmodified template trips VER-02 (caret `^1.36.0-alpha` ranges) and VER-04 (no `engines.node`), both warnings, so a new Rayfin app passes with two warnings on day one

---

## Analyzer registration and discovery

Register `app` through every touch point in the analyzer-contract checklist and discover Rayfin projects.

**Requirements**:
- Given a repository with two Rayfin projects, a `node_modules` holding a third `rayfin/rayfin.yml`, and a `rayfin.yml` with no `package.json` beside it, should discover exactly the two
- Given a universal-app, should resolve the root for config, versioning and supply chain, and each workspace package with a linter config for lint
- Given `fab-test list`, `explain app`, `local` and the summary, should show each project by folder name with type `AppBackend`
- Given `--artifact NAME`, should match the project folder name as other analyzers match stems
- Given a lockfile, should record the resolved `@microsoft/rayfin-*` version as `rayfin_version` (`1.36.2` for `rayfin-blank-app`, `1.34.0` for `rayfin-static-app`); given mixed versions, the highest, with VER-02 naming the spread; given no lockfile, `null`
- Given `app --workspace X`, should exit 2 naming that `app` checks source only; given `all --workspace X`, should skip `app` without failing the run
- Given `--check rules,lint`, should run exactly those; given an unknown check name, should exit 2 listing the valid names
- Given the registration, should pass `tests/test_analyzer_contract_parity.py` with no new known gap, and keep `fab_test_registry.py`, `fab_test_execution.py` and `fab_test_parser.py` within their budgets

---

## Rule catalog and engine

`metadata/rules/app-rules.json`, its loader, the `rules.app` overlay and the `test_results` rows, with no checks yet.

**Requirements**:
- Given the catalog, should validate the same way `rdl-rules.json` does (ids, severities, `status`, `source_urls`, typed and ranged `settings`), and fail at load on a duplicate id
- Given `rules.app.disable: {CFG-03: "public kiosk app"}`, should show CFG-03 as `skip` with the escaped reason
- Given `rules.app.settings.BUD-02.max_lines: "800"` (a string) or `0`, should exit 2 before any analyzer starts, quoting the bad value safely
- Given `rules.app.extend`, should be refused as `rules.rdl.extend` is
- Given `rules.app.severity: {DAX-02: error}` and a query that trips DAX-02, should fail the run with exit 1; given `{BUD-03: info}`, should report BUD-03 findings as `info` and not fail
- Given `severity: {DAX-02: fatal}` or an ID that isn't in the catalog, should exit 2 before any check runs, naming the label or ID and the valid ones
- Given `severity` or `disable` naming `eslint:no-console` or `biome:lint/style/useTemplate`, should exit 2 naming the project's lint config file as the place to change it
- Given `disable: {"baseline:jsx-a11y/*": "design system handles alt text"}`, should skip every baseline rule in that family with the reason; given `baseline:security/detect-object-injection: info`, should apply to that rule only
- Given any override naming a `tsc:` code, should exit 2: type errors are not tunable
- Given `fab-test init`, should write a `rules.app` block that is valid as written and changes nothing; `config --show` should list overlay deltas
- Given a rule marked `planned`, should never run and never show a row

---

## Rayfin configuration rules

CFG-01 to CFG-08 over `rayfin/rayfin.yml`, with line numbers.

**Requirements**:
- Given `services.auth.password.enabled: true`, should fire CFG-01 as a warning at that line, citing Rayfin's rule that deployed apps support Fabric SSO only
- Given `auth.enabled: true` with `fabric.enabled` false or missing, should fire CFG-02
- Given `assetAccess` missing, should fire CFG-03; given `public`, should fire CFG-03 as a warning that names the API protection that remains
- Given `allowedRedirectUris` with `https://*.example.com` and `http://app.example.com`, should fire CFG-04 once per entry, and not for `http://localhost:5173`
- Given `smtp.password: hunter2`, should fire CFG-05 without echoing the value anywhere (stdout, envelope, report, telemetry); given `${SMTP_PASSWORD}`, should pass
- Given `data.enabled: true` without `dialect: mssql`, should fire CFG-06; given functions with no `auth.type: application`, should fire CFG-07
- Given unparseable YAML, should produce one CFG error naming the line, and run every non-CFG check anyway

---

## Rayfin source rules

AUTH-01 to AUTH-06 over TypeScript and JavaScript source, using a parser rather than regex where scope matters.

**Requirements**:
- Given a static `import … from '@microsoft/rayfin-local-dev'`, or a dynamic one outside an `import.meta.env.DEV` branch, should fire AUTH-01 with file and line; given the template's `if (import.meta.env.DEV) { await import(…) }`, should pass
- Given an app importing Rayfin auth with no `<AuthGate` anywhere in its JSX, should fire AUTH-02
- Given `ensureSignedInWithFabric()` at module top level or inside `useEffect`, should fire AUTH-03; inside an `onClick` handler, should pass
- Given `onAuthStateChange`, `findByPk`, or `getToken`/`getSecret` in a functions package, should fire AUTH-04 naming the replacement API
- Given `new RayfinClient({ url: import.meta.env.VITE_RAYFIN_URL })` or a read of `VITE_FABRIC_WORKSPACE_ID`, should fire AUTH-05
- Given `fetch('/graphql', …)` or `fetch(\`${base}/graphql\`)`, should fire AUTH-06
- Given a file with a `// @generated` banner, should skip it for every AUTH rule

---

## Package and compiler rules

VER-01 to VER-04 and TS-01 to TS-02.

**Requirements**:
- Given `version: "1.2"` or no `version`, should fire VER-01
- Given `@microsoft/rayfin-client` at `^1.36.0` and `@microsoft/rayfin-core` at `1.36.2`, should fire VER-02 once naming every package and spec; given all at `1.36.2`, should pass
- Given `--base-ref main`, a changed source file and an unchanged `version`, should fire VER-03; given no `--base-ref`, should show VER-03 as `skip` and never run git; given an unknown ref, should exit 2
- Given no `engines.node`, should fire VER-04
- Given a tsconfig whose `extends` chain sets `strict: false`, or never sets it, should fire TS-01 at the file that decides it
- Given `experimentalDecorators: true`, or `@microsoft/rayfin-core` with no `ESNext.Decorators` in `lib`, should fire TS-02

---

## Secret rules

SEC-01 and SEC-02, pure Python.

**Requirements**:
- Given `rayfin/.env.secrets` tracked in git, should fire SEC-01 naming the file and the `.gitignore` line to add; given it present but untracked, should pass
- Given a project that is not a git repository, should show SEC-01 as `skip` naming why
- Given `import.meta.env.VITE_API_SECRET` in client source or `VITE_CLIENT_SECRET=` in a committed `.env`, should fire SEC-02 naming the variable but never its value
- Given `VITE_RAYFIN_PUBLISHABLE_KEY` or a `pk-` value, should pass SEC-02

---

## Supply-chain rules

DEP-01 to DEP-07 from `package.json` and the lockfile, per decision 8.

**Requirements**:
- Given no lockfile, should fire DEP-01 and show DEP-02 to DEP-07 as `skip`
- Given `package.json` with `react: ^19.2.7` and the lockfile root with `^19.2.0`, should fire DEP-02 naming both specs
- Given a package resolved from `http://` or an unlisted registry, should fire DEP-03; given `rules.app.settings.DEP-03.registries` naming that registry, should pass
- Given a registry package with no `integrity`, should fire DEP-04
- Given `"lib": "github:org/lib"`, `"x": "*"` or `"y": "latest"`, should fire DEP-05; given `workspace:*` or `file:./packages/shared`, should pass
- Given a dependency with `hasInstallScript: true` not on the allow-list, should fire DEP-06 naming the package and its path in the tree
- Given a `GPL-3.0` dependency, should fire DEP-07; given an `(MIT OR GPL-3.0)` expression, should pass when any alternative is allowed
- Given a `pnpm-lock.yaml`, should run DEP-01, DEP-02 and DEP-05 and show the rest as `skip` naming npm-lockfile support

---

## DAX query discovery

Find every query the app sends to a semantic model, per decision 11, before any DAX rule runs.

**Requirements**:
- Given `src/queries/sales/revenue-by-region.dax`, should lint it as one query with paths and lines relative to the project
- Given a TypeScript literal starting with `EVALUATE` or `DEFINE` (after whitespace and comments), or a literal passed as `query` to `executeQuery`, should extract it with its file, line and column, and map DAX line numbers back to the TypeScript file
- Given a template literal with `${…}` parts, should lint its static text with each placeholder replaced by a neutral token, and hand the placeholders to DAX-15
- Given a `.dax` file imported with `?raw` and modified in a factory, should lint the `.dax` file and check the factory with DAX-15
- Given `.agents/`, `node_modules` and `dist`, should never extract from them (Rayfin's skill kits are full of example DAX)
- Given the same tree, should extract the same queries in the same order on every platform

---

## DAX business-logic rules

DAX-01 to DAX-06: a query should pick grain, filter and reference measures, not compute.

**Requirements**:
- Given `EVALUATE SUMMARIZECOLUMNS('Region'[Name], "Revenue", [Total Revenue]) ORDER BY 'Region'[Name]`, should pass every DAX rule: this is the shape the rules steer towards
- Given `DEFINE MEASURE Sales[Margin %] = DIVIDE([Profit], [Revenue])`, should fire DAX-01 naming the measure, and DAX-04 should not fire twice for the same expression
- Given `"Sales", SUM(Sales[Amount])` or `SUMX(Sales, Sales[Qty] * Sales[Price])`, should fire DAX-02 naming the column and suggesting a model measure
- Given `CALCULATE([Total Sales], ALL('Region'))`, should fire DAX-03; given Rayfin's highlight query `CALCULATETABLE(SUMMARIZECOLUMNS(…), TREATAS({"West"}, 'Region'[Name]))`, should pass
- Given `"YoY %", DIVIDE([Sales] - [Sales LY], [Sales LY])`, should fire DAX-04 once for the column
- Given `CALCULATE([Sales], SAMEPERIODLASTYEAR('Date'[Date]))`, should fire DAX-05 and not also DAX-03
- Given a query with 16 function calls, should fire DAX-06 with the counts and thresholds; given `rules.app.settings.DAX-06`, should apply the new thresholds
- Given a `// fab-test: allow DAX-02 reason` comment on the line before a query, should not exist: suppression is `rules.app.disable` with a reason, as for every rule

---

## DAX anti-pattern and injection rules

DAX-07 to DAX-14 from Rayfin's `query-design` skill, and DAX-15/16 over the code that builds and sends queries.

**Requirements**:
- Given each of the seven anti-pattern examples in Rayfin's `query-design/references/anti-patterns.md` (the ❌ blocks), should fire exactly its rule; given each ✅ block, should fire nothing — both copied into test fixtures with a link to the source
- Given `FORMAT('Calendar'[Date], "MMM YYYY")` or `FORMAT([Revenue], "$#,##0")`, should fire DAX-07
- Given `IF(ISBLANK([Total Sales]), 0, [Total Sales])` or `DIVIDE(a, b, 0)`, should fire DAX-12 as an error; given `DIVIDE(a, b)`, should pass
- Given a `.dax` file with two `EVALUATE`s, should fire DAX-13; given one with no `ORDER BY`, should fire DAX-14
- Given ``query = baseQuery.replace("{categories}", params.categories.join('","'))`` or a template literal with `${region}` inside a DAX string, should fire DAX-15 naming the variable; given ``${escapeDaxString(region)}`` or a `number` passed through `daxNumber`, should pass
- Given `escapeDaxString` defined in the project, should not judge its body; the rule checks that values go through a configured helper, and the docs show a correct one (doubling `"`, rejecting control characters)
- Given an inline `EVALUATE …` literal in a `.tsx` component, should fire DAX-16; given `fetch(…/executeQueries)`, should fire DAX-16 naming the connector to use instead

---

## File and complexity budgets

BUD-01 to BUD-03 per decision 6.

**Requirements**:
- Given a 401-line and an 801-line source file, should fire BUD-01 and BUD-02 naming each file, its lines and the budget
- Given an 801-line `*.test.tsx`, `.d.ts`, `routeTree.gen.ts` or `// @generated` file, should not fire
- Given a function with complexity 10, should fire BUD-03 naming the file, the function's line and its score; given no Node, should show BUD-03 as `skip` while BUD-01/02 still run
- Given the same commit on Windows and Linux, should report identical counts (CRLF and LF count alike)
- Given `rules.app.settings` raising the hard budget, should apply it, and `config --show` should list it as a delta from AIDD's default

---

## Baseline toolchain

fab-test's own pinned Node toolchain (ESLint, the baseline plugins, `tsmetrics-core`, `aidd`) and the gitleaks binary, bootstrapped and cached like pbir-a11y and Tabular Editor.

**Requirements**:
- Given a first run, should install the baseline with `npm ci` from a lockfile shipped inside the fab-test package, into `.fab-test-tools/app-baseline/<version>/`, and remove the partial directory on any failure
- Given the gitleaks release, should verify its sha256 per platform from `analyzers.json`, and refuse to run a mismatch
- Given `doctor --analyzer app`, should report Node (version floor), npm, the baseline cache, gitleaks, and per discovered project whether `node_modules` exists, using ✅/⚠/❌ as doctor does, and never download
- Given win32-arm64, should resolve gitleaks' arm64 build or report ⚠ with the check it disables, not ❌ for the whole analyzer
- Given `THIRD-PARTY.md`, should list every wrapped tool and baseline plugin with its license, guarded by `tests/test_third_party_notices.py`

---

## Type check

Run the project's own `tsc -b` in a temporary copy of the project (its `node_modules` linked, not copied), since build mode rejects `--noEmit` on Rayfin's template (TS6310) and otherwise writes `.tsbuildinfo` into the project.

**Requirements**:
- Given a type error, should produce one error finding with file, line, column and `tsc:TSnnnn`
- Given a project reference graph, should report each referenced project's errors once
- Given no `typescript` in the project's `node_modules`, should show `types` as `skip` naming `npm ci`
- Given a clean fixture, should leave the project byte-for-byte unchanged (no `.tsbuildinfo`, `dist` or emitted `.d.ts`), proven by hashing the tree before and after
- Given a project without project references, should run `tsc --noEmit -p` in place, since nothing is emitted there
- Given a finding from the temporary copy, should report the path relative to the real project, never the temporary one

---

## Project lint

Wrap the project's ESLint (`--format json`) and Biome (`--reporter=sarif`) per decision 4.

**Requirements**:
- Given an ESLint error and a warning, should map them to error and warning findings prefixed `eslint:`
- Given a Biome SARIF result, should map `error`/`warning`/`note` to error/warning/info and prefix `biome:`; given a Biome `parse` diagnostic, should report it as an error naming the file, not drop it
- Given a universal-app, should lint `packages/frontend` from its own directory with its own config
- Given neither linter configured, should show `lint` as `skip` naming both config files; the baseline still runs
- Given an ESLint config that throws on load, should produce one error finding quoting the tool's message, not a crash

---

## Baseline lint

fab-test's pinned ESLint pass per decision 5: accessibility, React correctness and XSS, unsafe DOM and security rules.

**Requirements**:
- Given `<img src={x} />` in an ESLint project without `jsx-a11y`, should fire `baseline:jsx-a11y/alt-text`; given a project whose config already enables `jsx-a11y`, should not duplicate it
- Given a Biome project with `recommended: true`, should skip the a11y and React families and still run the security families
- Given `dangerouslySetInnerHTML`, `href="javascript:…"`, `target="_blank"` without `rel`, or a component declared inside another component, should fire the matching React rule only when `react` is a dependency
- Given `el.innerHTML = userInput`, `eval(x)` or `new Function(x)`, should fire `no-unsanitized` or the core rule in every project, React or not
- Given a project with its own `.eslintignore` or `ignores`, should honor the same ignores so generated and vendored files stay out

---

## Secret scanning

SEC-03 via gitleaks per decision 7.

**Requirements**:
- Given a committed Azure client secret or GitHub token in source, should fire SEC-03 naming file, line and gitleaks rule, with the value redacted in every output
- Given `node_modules`, `dist` and lockfiles, should exclude them from the scan
- Given a `.gitleaksignore` in the project, should honor it and list the ignored fingerprints count in the summary
- Given the same tree scanned twice, should produce identical findings

---

## Time-dependent checks

`--check audit` and `--check churn` per decision 9.

**Requirements**:
- Given any advisory, should fail and name package, severity, advisory URL and the fixed version; given `rules.app.settings.audit.level: high`, should fail only at high or critical
- Given no network under `--check audit`, should exit 2 with an error envelope, not report a pass
- Given a shallow clone, `--check churn` should `skip` naming `fetch-depth: 0` rather than score a truncated history
- Given a file over `aidd churn`'s review thresholds (Cx > 9, LoC > 400, density < 35%), should produce a `churn:hotspot` warning with its score and the dominant signal
- Given a default `fab-test app` run, should neither contact the registry nor read git history, proven by a test that fails on either
- Given either check, should stamp `time_dependent: true` on the envelope, and the summary should mark the verdict as date-dependent

---

## Report, summary and telemetry

The `app` envelope through every output surface.

**Requirements**:
- Given a run, should call `attach_report` before `write_envelope`, with one row per catalog rule and a findings table grouped by `check`
- Given `-q`/`ANALYZER_VERBOSITY=summary` and a pass, should print nothing; given `ANALYZER_OUTPUT_MODE=json`, should keep stdout parseable and logs on stderr
- Given a run, should show `rayfin_version` in the envelope, the summary row and the report header, so a finding that appears after an upgrade is traceable to the Rayfin generation checked
- Given telemetry enabled, should ship `artifact_type: AppBackend`, `analyzer: app`, `rayfin_version` and per-check counts, and never a secret, a file's content, or a redacted value
- Given two projects with the same folder name, should follow the outcome of the "same-named artifacts" standalone task rather than overwrite one envelope with the other

---

## Rayfin drift check

`tools/refresh_rayfin_fixtures.py`, modelled on `tools/generate_rdl_fixtures.py`: re-scaffold each fixture's template with the latest `create-rayfin` and compare what the rules report, so a Rayfin change that silently breaks a rule is caught on a schedule, never in PR CI.

**Requirements**:
- Given each fixture's `FIXTURE.md` command, should scaffold the same template with the latest `create-rayfin` into a temporary folder (never into `fabric-artifacts/`), with `RAYFIN_TELEMETRY_OPTOUT=1`, then run `fab-test app` on it
- Given the findings, should diff them by rule and file against the fixture's "Expected findings" table and print each added or vanished rule, plus the old and new Rayfin versions
- Given no difference, should exit 0; given one, should exit 1 and name the two fixes: update the rule, or refresh the fixture with `--write`
- Given `--write`, should replace the committed fixture with the new scaffold (keeping `FIXTURE.md`, with its command, date and versions updated) so the change lands as one reviewable commit
- Given a GitHub Actions workflow, should run the check weekly and on manual dispatch on Node 24, open no PR itself, and fail the run so a maintainer sees it
- Given a Rayfin version that refuses the current Node (create-rayfin 1.36.2 supports 20/22/24 only), should report that as the drift, not crash

---

## Documentation

All three callers, per vision.md's Definition of Done, plus a page on why the checks matter and what they cannot do.

**Requirements**:
- Given `docs/APP-RULES.md`, should open with "Why these checks matter": a Fabric App runs inside Fabric under the signed-in user's identity, so a leaked secret, an XSS sink or a compromised dependency acts with that user's access to workspace data; each check family gets one paragraph naming the concrete failure it prevents (for example, Vite inlines every `VITE_*` variable into every user's browser)
- Given the same page, should state plainly that a passing run is a floor, not a verdict: static checks cannot judge business logic, authorization design, data exposure through the data API's row-level security, test coverage, UX or performance, and an app can pass every rule and still be wrong
- Given the same page, should name the practices still required alongside the gate, in AIDD's terms: tests written first, small reviewable modules, code review by a person (including of AI-generated code, which writes plausible code that passes lint), threat modeling for auth and data paths, and dependency upgrades on a schedule, not only when `--check audit` fails
- Given the same page, should explain why a rule is never silenced by an allowlist (AIDD's "fix the file"), and that `disable` exists for a documented reason recorded in `fab-test.yml`, visible in every report
- Given `docs/APP-RULES.md`, should explain the DAX rules' principle with a before/after for each: logic in a model measure is defined once, shared with every Power BI report on the model, reviewed by `fab-test bpa` and tested by `fab-test pql-test`, while logic in an app query is a second, untested copy that drifts; and explain why DAX-15 matters even under RLS (RLS limits what a user can see, not what an injected query does to the app's intended filters or to capacity)
- Given the README and the fab-test skill, should carry a short version of both messages (why it matters, and that it doesn't replace good practice) linking to `docs/APP-RULES.md`, so an agent reading the skill treats a pass as necessary, not sufficient
- Given the shipped analyzer, should add `docs/APP-RULES.md` (every rule, its fix, its Rayfin or AIDD source link), and update README, QUICK-VALIDATION, the fab-test skill in SudoLang and its byte-identical packaged copy, `fab-test.schema.json`, THIRD-PARTY.md and the CHANGELOG
- Given the pipeline caller, should ship GitHub Actions and Azure DevOps snippets: a PR job running the default checks after `npm ci`, and a nightly job running `--check audit,churn` with `fetch-depth: 0`
- Given the maintainer caller, should document the drift check in `docs/RELEASE.md` (when it runs, how to read its diff, and when to `--write`)
- Given the version, should bump to the next public beta and re-stamp the skill's frontmatter, per vision.md's Versioning section

---

## Quality gates

Always last; nothing follows it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, `tests/test_analyzer_contract_parity.py`, the coverage floor on the full suite (`-n auto -m "not playwright"` then `-m playwright --cov-append --cov-fail-under=80`), and the CI-environment run with `GITHUB_ACTIONS=true CI=true` (vision.md, Definition of Done)
- Given the fixtures, should run `fab-test app` through the installed CLI on each clean and `-Fail` fixture and on `local`, and compare each verdict with the rule list in the fixture README
