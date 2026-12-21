# Flags

## Global Flags (all subcommands)

| Flag | Default | Description |
|------|---------|-------------|
| `TARGET` (positional) | (discover all) | What to test — see [Targeting](targeting-and-discovery.md#targeting) for the grammar |
| `--artifact STEM` | (all) | Deprecated alias for `TARGET`; passing both exits `2` |
| `--artifact-dir DIR` | `artifact_dir` in `fab-test.yml`, else the working directory | Root to discover artifacts under, recursively |
| `--output-dir DIR` | `fab-test-results` | Root directory for result envelopes |
| `--dry-run` | off | List matching artifacts without running any analyzer |
| `--telemetry` / `--no-telemetry` | config-driven | Force/suppress Eventhouse telemetry. A configured destination already enables it; `--telemetry` with none configured exits `2` — see [Telemetry](configuration.md#telemetry) |
| `--report` / `--no-report` | off | Write a readable HTML report beside each envelope [env: `ANALYZER_REPORT`] |
| `--open-report` | off | Open the produced report/index in the default browser after the run; implies `--report`; a no-op under CI [env: `ANALYZER_OPEN_REPORT`] — see [Reports](reports.md#open-report) |
| `--format {text,json}` | `text` | Aggregate summary output format (see the main SKILL.md's Agent Contract section for the stdout guarantee) |
| `-v`, `--verbose` | off | Increase output verbosity (one `-v` = per-finding detail, two `-v` = command + stdout/stderr). Cannot be combined with `-q` (exit `2`) |
| `-q`, `--quiet` | off | Print one line per artifact and nothing else on a passing run — see [Output Verbosity](operations.md#output-verbosity) [env: `ANALYZER_VERBOSITY=summary`, config: `verbosity: summary`] |
| `--timeout SECONDS` | `200` | Per-artifact subprocess timeout [env: `ANALYZER_TIMEOUT`] |
| `--jobs N` | `1` | Run up to N artifacts in parallel for the same analyzer |

### Isolating a single artifact

```bash
fab-test pql-test SampleModel-PQLAssert
fab-test bpa SampleModel-PQLAssert.SemanticModel   # name and type
fab-test all SampleModel-PQLAssert
```

The stem is the artifact folder name without its extension (`.SemanticModel`, `.Report`). Adding the type makes the selection explicit, which matters under `all`: `fab-test all Sales.SemanticModel` never picks up `Sales.Report`.

The older spelling still works: `fab-test bpa --artifact SampleModel-PQLAssert`.

## Subcommand-Specific Flags

### data-agent

On by default (`FAB_TEST_ENABLE_DATA_AGENT=0` turns it off); aliases: `agent`, `data_agent`.
Runs against deployed agents only. Suites live in `fab-tests/data-agent/`, outside
the Git-connected folder (`--tests-dir` moves it). `tests init` writes your questions, one-key match
types and follow-ups (`--answers FILE` without a person); `tests lint` checks
the suite offline.

| Flag | Default | Description |
|------|---------|-------------|
| `TARGET` | local items with paired suites | Item name/path or `WORKSPACE.Workspace/NAME.DataAgent` |
| `--workspace NAME_OR_ID` | `FABRIC_WORKSPACE_ID`, then config `workspace:` | Select the workspace; without TARGET, enumerate its deployed agents |
| `--tests FILE` | logicalId-paired `*.DataAgent.promptfoo.yaml` | Override pairing; required for a service target without a local item |
| `--env-file PATH` | existing credential-file search | Passed through as `PLAYWRIGHT_ENV_FILE` to the Python provider |
| `--auth az\|service-principal` | the principal if set, else `az login` | `az`: ask as your `az login` even when a principal is set; `service-principal`: never fall back |
| `--all` | off | Allow live enumeration over five agents |

Common run flags (`--artifact-dir`, `--output-dir`, `--timeout`, `--jobs`,
`--dry-run`, verbosity, JSON, reports, telemetry) keep their usual meanings.
Dry runs show local suite denominators, not a live workspace inventory.
Node.js >=22.22.0, pinned promptfoo 0.124.0, and an identity (a full service
principal, or `az login`) are required. Results live under `data_agent/<results_stem>/`; telemetry uses
`fabric_dynamic_analysis` with artifact type `DataAgent`.
`--timeout` bounds the whole run. When Fabric throttles the agent, the envelope's
`retry_after` (UTC, ISO 8601) says when to run again, and its `message` names the
cause once for every question it stopped.

`fab-test data-agent tests init [TARGET]` and `fab-test data-agent tests lint [TARGET]`, flag by flag
(the [walkthrough](https://github.com/clientfirsttech/fab-test/blob/main/docs/DATA-AGENT-TESTS-WALKTHROUGH.md) has the same table):

| Flag | `tests init` | `tests lint` | `fab-test data-agent` |
|---|---|---|---|
| `TARGET` / `--artifact STEM` | the item to write tests for | the item to check; none checks every suite | the item to ask; none runs every item (no suite → skipped) |
| `--artifact-dir DIR` | where items are found (`artifact_dir:`) | same | same |
| `--tests FILE` | write or extend this suite | check this suite | ask with this suite |
| `--tests-dir DIR` | where a new suite goes (`fab-tests/`) | where suites are found | same |
| `--format text\|json` | ✓ (`next` in JSON) | ✓ (`{ok, suites, next}`) | ✓ |
| `-q` / `-v` | `tests written added=N replaced=N kept=N unchanged=N removed=N PATH` / details | `tests passed\|failed e=N w=N PATH` per suite / each finding | one line per item / per-test detail |
| `--questions` | suggestions, `decline`, the agent's `instructions`, the answers shape | — | — |
| `--answers FILE` | `{"tests": [{query, expect, match, follow_ups, id?, replace?}], "replace_all"?, "remove"?: [ids]}` (`"tests"` optional with `"remove"`) | — | — |
| `--force` | replace tests with matching ids; rewrite comments | — | — |
| `--dry-run` | show the suite, write nothing | — | list items and suites; no token |
| `--workspace`, `--env-file`, `--auth`, `--all`, `--report`, `--open-report`, `--telemetry`, `--timeout`, `--jobs`, `--output-dir` | exit 2 naming the run | exit 2 naming the run | the run's own flags |

Exit codes: init 0, 2 (refusal, unreadable suite, no answers off a terminal), 130; lint 0, 1 (findings),
2 (nothing pairs), 127 (promptfoo can't be installed); the run as every analyzer.

### sqldb-test

Off by default (`FAB_TEST_ENABLE_SQLDB_TEST=1` turns it on); aliases: `t-test`, `sqldb_test`. Needs the SQL
driver: `pip install "cft-fab-test[sqldb]"`, and on Linux `sudo apt-get install libltdl7 libkrb5-3 libgssapi-krb5-2`. Runs T-TEST tests in deployed Fabric SQL databases only; local
`*.SQLDatabase` folders name which databases to test (repository mode). Rules, modes and verdicts:
[sqldb-test.md](sqldb-test.md).

| Flag | Default | Description |
|------|---------|-------------|
| `TARGET` | local `*.SQLDatabase` folders | `Sales`, `./src/Sales.SQLDatabase`, or `WORKSPACE.Workspace/Sales.SQLDatabase` (name or GUID) |
| `--workspace NAME_OR_ID` | `FABRIC_WORKSPACE_ID`, then config `workspace:` | Select the workspace; without TARGET or local folders, test every SQL database in it (aliases `--workspace-id`, `--from-workspace`) |
| `--all` | off | Allow a workspace enumeration over 50 databases |
| `--env-file PATH` | existing credential-file search | The service principal's `.env` |
| `--auth az\|service-principal` | config `sqldb_test.auth`, else the principal if set, else `az login` | `az`: connect as your `az login` even when a principal is set; `service-principal`: never fall back |
| `--interactive` | off | Sign in through the browser, in memory only; never in CI |
| `--test-names NAMES` | all tests in the selected schemas | `\|`-separated exact `[schema].[procedure]` names or SQL LIKE patterns on `schema.procedure` |
| `--exclude-test-names NAMES` | none | The same, to leave out |
| `--schemas SCHEMAS` | config `sqldb_test.schemas`, else `tests` | Comma-separated test-procedure schemas (any schema once `--test-names` is given) |
| `--exclude-schemas SCHEMAS` | none | Comma-separated schemas to leave out |
| `--limit-failed N` | config `sqldb_test.limit_failed`, else 0 (run all) | Stop after N failed or erroring tests; the rest are skipped |

Common run flags (`--artifact-dir`, `--output-dir`, `--timeout` (one database's budget), `--dry-run`,
verbosity, JSON, reports, telemetry) keep their usual meanings. Results live under
`sqldb_test/<database>/` with `native.txt` beside the envelope; telemetry uses `fabric_dynamic_analysis` with
artifact type `SQLDatabase`.

`fab-test sqldb-test procedures init [TARGET]` installs or upgrades T-TEST and writes starter tests:

| Flag | Meaning |
|------|---------|
| `TARGET` / `--artifact STEM`, `--artifact-dir DIR` | the databases to set up, as for the run |
| `--workspace`, `--all`, `--env-file`, `--auth`, `--interactive` | as for the run |
| `--questions` | print `<Database>.install` and `<Database>.starters` with suggested answers; change nothing |
| `--answers FILE` | JSON by question id, e.g. `{"Sales.install": "no", "Sales.starters": ["dbo.Orders"]}` |
| `--force` | rewrite starter tests fab-test wrote before |
| `--dry-run` | connect and plan the install (`would install`, `would upgrade`, `unchanged`); write nothing |
| `--format text\|json`, `-q`/`--quiet`, `-v`/`--verbose` | `procedures installed added=N kept=N FOLDER` per database / each starter file |

A flag of the run (`--test-names`, `--report`, ...) on `procedures init` exits 2 naming the run.
`fab-test sqldb-test procedures lint [TARGET]` checks the local test procedures with no database call: `TARGET` /
`--artifact STEM` and `--artifact-dir DIR` as for the run (none checks every database folder),
`--format text|json` (`{ok, procedures, next}`), `-q`/`--quiet` (`procedures passed|failed e=N FOLDER`;
findings on stderr), `-v`/`--verbose`. Findings: `PROC-PARSE`, `PROC-NAME`, `PROC-OBJECT`
([sqldb-test.md](sqldb-test.md)). It writes nothing.

Exit codes: init 0, 1 (a database failed), 2 (refusal), 127 (no driver or identity); lint 0, 1 (findings),
2 (no database folder), 127 (upstream's install.sql can't be had); the run 0 (passed or skipped), 1 (a test
failed or erred), 2 (T-TEST missing), 127.

### local

Runs BPA, PBIR Inspector, and Desktop-bound `pql-test` against every `.pbip` project discovered under `--artifact-dir` — no `fabric-artifacts` layout required, no Fabric workspace, no service principal. Its subparser doesn't expose `--workspace-id` or `--env` at all, so the remote XMLA path is unreachable from `local`.

| Flag | Default | Description |
|------|---------|-------------|
| `--artifact-dir DIR` | the working directory | Root to discover `.pbip` projects — the same default every subcommand now uses |
| `--tabular-editor-path`, `--bpa-rules-path`, `--inspector-path`, `--rules-path` | same as `bpa`/`pbir` | Passed straight through to those two analyzers |

```bash
fab-test local --dry-run    # see which projects were found and which analyzers would run
fab-test local              # run it
fab-test local --format json
```

`--format json` prints exactly one document: `{"analyzer": "local", "results": [...], "exit_code": N}`, where each analyzer that ran has an `artifacts` list with one row per artifact (`artifact`, `status`, `errors`, `warnings`, `output_path`, `report_path`) -- the same rows a single-analyzer run prints. `fab-test all --format json` likewise prints only its aggregate.

A missing prerequisite (`pqlint` not installed, Tabular Editor/PBIR Inspector not resolved) is reported as **skipped** with a remediation hint — it never fails the run. Exit code `1` only means a real finding, never a missing tool. `pql-test` is always ready (it's a pinned `fab-test` dependency); if a Desktop instance has the project's `.pbip` open, `pql-test`'s envelope records a `desktop` field naming the port and model it bound to (see `pql-test` below and the run manifest section in the main SKILL.md's Agent Contract for the full shape).

Discovery walks `--artifact-dir` recursively — see [Discovery](targeting-and-discovery.md#discovery) for the rules, which are the same for every subcommand.

### bpa

| Flag | Env var | Default |
|------|---------|---------|
| `--tabular-editor-path PATH` | `TABULAR_EDITOR_PATH` | the pinned download, cached in the per-user tool cache |
| `--bpa-rules-path PATH` | — | resolved via the metadata layers (`.fab-test/metadata/rules/BPARules.json` > `.github/metadata/...` > packaged) |

```bash
fab-test bpa --tabular-editor-path "C:\Program Files (x86)\Tabular Editor\TabularEditor.exe"
# or set env var:
$env:TABULAR_EDITOR_PATH = "C:\..."
fab-test bpa
```

### pbir

| Flag | Env var | Default |
|------|---------|---------|
| `--inspector-path PATH` | `PBIR_INSPECTOR_PATH` | the pinned download, cached in the per-user tool cache |
| `--rules-path PATH` | — | resolved via the metadata layers (`.fab-test/metadata/rules/pbi-inspector-custom-rules.json` > `.github/metadata/...` > packaged) |
| `--contract FILE` | — | none: each report pairs with the `*.odcs.yaml` under `--artifact-dir` whose `fabTestReport` is its `.platform` logicalId. A named file applies to every report in the run |
| `--as-of YYYY-MM-DD` | — | today; the date calendar-driven slicer defaults resolve against |

`fab-test pbir contract init [TARGET]` builds or extends `<Report>.Report.odcs.yaml`. TARGET is the report as `fab-test pbir` takes it: a path, or a name (`Sales`, `Sales.Report`) found under `--artifact-dir` (`--artifact` is its deprecated alias); `--artifact-dir` and `--format` default from `fab-test.yml` as the run's do. Flags: `--questions` (print them, then stop), `--answers FILE`, `--as-of`, `--dry-run` (show the contract, write nothing), `--force`, `--format text|json`, `-q` (one result line, `contract written|unchanged added=N replaced=N kept=N unchanged=N PATH`), `-v` (every rule and what happened to it).
`fab-test pbir contract lint [TARGET]` checks a contract before a run, or with no TARGET every contract under `--artifact-dir`: `--contract FILE`, `--as-of`, `-q` (`contract lint passed|failed problems=N PATH`), `-v`, `--format json`. Exit 0 clean, 1 problems, 2 nothing to check. See [Slicer contracts](slicer-contracts.md#linting-a-contract), which also has the init / lint / run flag table.

**Requires the .NET 10 runtime.** The `fab-inspector` release (4.0 and later) is a framework-dependent build (`Requires the .NET 10.0 runtime (not included)`, per its release notes; it will not start on an older runtime) — the binary can be present, executable, and correctly versioned and still be unable to run. `fab-test doctor --analyzer pbir` checks for an installed .NET 10+ runtime (via `dotnet --list-runtimes`) rather than reporting the binary alone as sufficient. **Temporary .NET 8 fallback:** on a machine with .NET 8 but not .NET 10, fab-test downloads and runs fab-inspector `3.4.0`, the last release that runs on .NET 8 (same findings; its native JSON lacks `TagsFilter`/`Tags`). Every such run prints `pbir_inspector: using fallback version 3.4.0; .NET 10+ runtime not found (installed: 8.x)` with the .NET 10 link (a `::warning::` annotation in CI), and `doctor` shows pbir as ⚠ with the same remedy, which `doctor --strict` fails on. The fallback is declared as `runtime_fallback` in `analyzers.json` and will be removed by 2027-02-10, since .NET 8 is past end of support; install .NET 10. With neither runtime, `doctor` reports not-ready with the .NET 10 download link. If the runtime check somehow passes on a machine where the tool still can't run, the wrapper's own exit code and stderr are surfaced as an `error` envelope status (never a silent `passed` with zero findings) — see [Envelope schema keys](operations.md) for how `error` differs from `passed`.

### a11y

Accessibility checks for `.Report` artifacts — contrast, alt text, tab order, target size, page/visual titles, font scaling, and more — via [pbir-a11y](https://github.com/Juls-BI/pbir-a11y), a Node CLI built from source at a pinned ref rather than downloaded pre-built (see [Node toolchain and the pbir-a11y build cache](#node-toolchain-and-the-pbir-a11y-build-cache) below). **Requires Node.js >= 18 and npm** the first time it runs; `fab-test doctor --analyzer a11y` reports whether both are present before anything is built.

**Deliberately not run by `fab-test all`** — it is not in the default `fab_test_all` list in `analyzers.json`, so an existing pipeline's behavior is unchanged by this analyzer's existence. Opting in is a one-line metadata edit: add `"a11y"` to `fab_test_all` in `analyzers.json`.

| Flag | Env var | Default |
|------|---------|---------|
| `--a11y-path PATH` | `PBIR_A11Y_PATH` | the pinned build, cached in the per-user tool cache |
| `--fail-on SEVERITY` | — | Forwarded to pbir-a11y's own `--fail-on` (`warn`\|`fail`; pbir-a11y's own default is `fail`, so a warning is reported but does not fail the run unless tightened) |

```bash
fab-test a11y                          # every discovered .Report artifact
fab-test a11y SalesReport               # one artifact by name
fab-test a11y --fail-on warn            # tighten: a warn-level finding now fails the run
fab-test a11y --format json             # machine-readable
```

**Envelope status and exit code**: `pbir-a11y`'s own exit code decides the envelope's `status`, not a re-derivation from severities alone — `2` (a bad or unreadable project path) is a **tool error** (`status: "error"`), always distinct from `1` (a real accessibility finding at or above `--fail-on`'s threshold, `status: "failed"`) or `0` with findings still present below that threshold (`status: "warning"`). Under `--fail-on warn`, each warning finding is recorded with severity `error` and `tool_severity: "warning"`, since fab-test's exit code comes from finding severity: the run exits `1`. Findings carry the same four-column shape every analyzer's envelope does (`rule`/`severity`/`object`/`message`). The `rule` is pbir-a11y's category (`altText`, `contrast`, `tabOrder`, ...), since its own issue ids are per instance (`7dd92b68db890cebe277-alt-missing`, `...-noncontrast-#41A4FF`); `object` is `Page / visual`, an untitled visual named by type and id (`Page 2 / tableEx 7dd92b68db890cebe277`); and `message` is pbir-a11y's title and detail followed by its fix (`Missing alt text: ... Fix: ...`). Additive keys for a caller reading the raw envelope: `issue_id` (pbir-a11y's own id), `category`, `page`, `visual` (`null` for a page-level finding) and `why`. The envelope's `test_results` lists every issue plus a `pass` row for each category pbir-a11y checked and found nothing in (its own pass counts are always 0, so a pass means no issue in that category), so `--report` shows the same filterable, searchable, sortable list every analyzer's report does; a `warn` or `info` issue is a `warning` row. A tool error lists nothing as checked. pbir-a11y's review notes (its `notes`: tab order vs layout, overlapping visuals, groups, default group names, bookmarks, hidden visuals no bookmark shows) are unscored and never change its exit code, so they stay in `native.json` and are not findings.

### Node toolchain and the pbir-a11y build cache

Every other bootstrapped analyzer (`bpa`, `pbir`) downloads a pre-built binary and caches it. `a11y` is the one exception: pbir-a11y ships no pre-built release artifact, only source, so the first run clones its pinned tag, runs `npm install` and `npm run build` inside the per-user tool cache (`pbir_a11y/<platform>/<version>/`, see operations.md), and caches the resulting `dist/cli.js` — after that, resolution is instant and touches no network, exactly like the other two. A version bump in `analyzers.json` forces a fresh build the same way it forces a fresh download for `bpa`/`pbir`; nothing has to be cleared by hand (`fab-test clean-tools` still works if you want to).

If `npm` or `node` is missing before the first build, `doctor` says which one distinctly (Node absent vs. npm absent are different remediations) rather than a generic "tool not found." `doctor` also checks for Node.js >= 18 on every run, not only the first — a cache copied from elsewhere, or Node uninstalled after the fact, is reported as not-ready by `doctor` itself rather than only surfacing once `fab-test a11y` is actually run. If it somehow still runs without Node present, the wrapper reports a clear envelope error rather than a traceback, the same way a missing binary is handled for every other analyzer.

### rdl

Static analysis for paginated (`.rdl`) reports: the active rules (a rule is enabled once a real fixture verifies it; `status` in the catalog, listed in `docs/RDL-RULES.md`) covering structure/schema, data sources, query pushdown, parameters, layout/subreports, and accessibility — see [plan/rdl-rule-set.md](../../../../plan/rdl-rule-set.md) for what each rule ID checks. Pure Python on the standard library; **no external tool, no install step** — `doctor` always reports it ready. Every finding and `test_results` row carries `source_urls`, the guidance links for its rule (`docs/RDL-RULES.md` lists them all). A finding's `object` is a path (`Dataset › Field`, `Tablix › Textbox`) and its `message` quotes the offending query or expression, so the message alone identifies the offender; a rule that fires on several elements has one `test_results` row per hit. `--verbose` prints a Rule/Severity/Object/Message findings table.

| Flag | Default |
|------|---------|
| `--rules-path PATH` | resolved via the metadata layers (`.fab-test/metadata/rules/rdl-rules.json` > `.github/metadata/...` > packaged) |

```bash
fab-test rdl                     # every discovered .rdl file
fab-test rdl Sales                # one artifact by name (a flat .rdl file, not a folder)
fab-test rdl Sales.rdl            # name and type, explicit
fab-test rdl --format json
```

A `.rdl` file is discovered the same way a folder artifact is — by suffix, recursively under `--artifact-dir` — except the suffix is a file extension, not a folder name, so `discover_artifacts` matches it with `find_files_by_suffix` instead of the directory-suffix scan every other analyzer uses (see [Discovery](targeting-and-discovery.md#discovery)). Every finding carries `rule`/`severity`/`object`/`message`; `test_results` (in the same rule shape as `pbir`, see [Reports](reports.md)) covers every active rule, passed or fired (one row per hit) — `status` is `pass`, `skip` (disabled in the overlay), `warning`, or `error` per row; planned rules never appear. Tune a rule with a `rules.rdl` overlay in `fab-test.yml` — see [Rule Overlays](configuration.md#rule-overlays).

`LAY-03` and `SUB-01` both name "a Subreport nested in a Tablix" — the same check produces one finding tagged `"LAY-03/SUB-01"` rather than two separate findings for the same gap; both catalog rows in `test_results` show that one finding.

### notebook

Static analysis for Fabric notebooks against Fabric's Spark best practices. Pure Python, **no external tool, no install step**: `doctor` always reports it ready. Rules, their Microsoft Learn links, the Ruff rule each overlaps, and what isn't checked: `docs/NOTEBOOK-RULES.md`. `FAB_TEST_ENABLE_NOTEBOOK=0` turns the command off until release.

```
NotebookLint {
  input: a *.Notebook folder (notebook-content.py | .sql | .scala | .r), a bare notebook-content.* file, or an .ipynb
  service: WS.Workspace/NAME or --workspace => each deployed notebook exported as fabricGitSource, checked like a local folder
  rules: NB-01 NB-02 NB-03 NB-06 NB-07 NB-08 NB-09 NB-10 SPK-01 SPK-02 SPK-03 SPK-04 SPK-05 SPK-06 SPK-07 SPK-08  // NB-04, NB-05 retired 2026-12-09
  SPK-* except SPK-07 => only when a cell imports pyspark or names spark/sc (a heuristic)
  finding: {rule, severity, object: "cell 2, line 1 (notebook-content.py:9)", message: "<what> -- <why>; <fix>", source_urls}
  test_results: one row per catalog rule => pass | skip (with its reason: not applicable, couldn't be checked, or disabled) | the finding's severity
  (an error finding) => exit 1, ::error::
  (only warning or info findings) => exit 0, status warning, ::warning::
  (a local notebook or the rules file can't be read) => one PARSE or RULES error finding, exit 1
  (an export can't be read) => PARSE warning locally, error under CI; never a pass
  (a rules.notebook overlay names an unknown rule ID or severity) => exit 2 before any notebook is read
}
```

| Flag | Default |
|------|---------|
| `--rules-path PATH` | resolved via the metadata layers (`.fab-test/metadata/rules/notebook-rules.json` > `.github/metadata/...` > packaged) |
| `--workspace`, `--keep-export`, `--all`, `--interactive` | see [Service-mode flags](#service-mode-flags-bpa-pbir-a11y-rdl-notebook-all) |

```bash
fab-test notebook                          # every discovered *.Notebook folder
fab-test notebook Sales                    # one notebook by name
fab-test notebook -q                       # notebook warning e=0 w=1 <envelope>
fab-test notebook -v                       # adds a Rule/Severity/Where/Message findings table
fab-test notebook "Dev.Workspace/Sales"    # one deployed notebook
fab-test notebook --workspace Dev --format json
```

Tune a rule with a `rules.notebook` overlay in `fab-test.yml` (`disable`, optionally with a reason, and `severity`; nothing else): see [Rule Overlays](configuration.md#rule-overlays). Under `fab-test all` the notebook catalog resolves through the metadata layers; `all` has no notebook rules-path flag.

### fabric-app

Checks a Fabric App (Rayfin) project before it deploys. A preview: `FAB_TEST_ENABLE_FABRIC_APP=1` turns it on, and it is not in `fab-test all`'s default list. Every rule, its fix and its source, what the checks can't judge, and why there's no allowlist: `docs/FABRIC-APP-RULES.md`. Linux, macOS and Windows; Node.js 20 or later for the helper-based rules.

**Acting on a result.** A Fabric App runs as the signed-in user, so a leaked secret, an XSS sink or a compromised package acts with that user's access to workspace data. `fab-test fabric-app` checks the project before it deploys, with no sign-in or workspace, and catches what deploys cleanly then shows an empty page. A pass is necessary, not sufficient: static checks can't judge business logic, authorization design, row-level security, test coverage or performance.

```
FabricApp {
  (status passed) => say "no fabric-app check found a problem"; never "the app is safe" or "ready to ship"
  (APP.unapplied) => a check didn't run: name it and its fix (npm ci, install Node.js); never report the run as a pass
  (types or lint selected) => the project's own tsc, ESLint and Biome run, with its config: as trusting as npm run lint
  (an untrusted pull request) => run it with no secrets and a read-only token, or --check rules,secrets
  (an eslint:, biome: or tsc: finding) => fix the code or the project's own lint/tsconfig, never rules.fabric_app
  (asked to silence a rule) => fix the file; there is no allowlist; rules.fabric_app.disable only with a reason the person gives
  (the person asks whether the app is done) => the gate is a floor: tests first, a person's review (AI-generated code included), threat modeling of auth and data paths
}
```

```
FabricAppLint {
  input: a project root (the parent of rayfin/rayfin.yml with a package.json beside it); *.AppBackend folders are listed, never checked as source
  checks: rules (CFG CON AUTH SEC-01 SEC-02 DEP VER TS BUD) | types (the project's tsc) | lint (the project's ESLint and/or Biome) | secrets (gitleaks, SEC-03)
  default: every check; --check, then FAB_TEST_FABRIC_APP_CHECK, then fabric_app.check in fab-test.yml narrow it
  types | lint => run from the project's node_modules with its own config: project code runs, as with npm run lint
  finding: {rule, severity, object: "src/App.tsx:42" | "src/App.tsx:42:7" (tsc, ESLint, Biome), message: "<what> -- <why>; <fix>", source_urls}
  rule ids: catalog IDs | tsc:TSnnnn | eslint:<rule> | biome:<rule> | APP.unapplied
  test_results: one row per catalog rule, plus tsc and lint rows => pass | skip (reason) | the finding's severity
  (a selected check can't run: no node_modules, no Node.js, no gitleaks) => APP.unapplied: warning locally, error under CI; its rows skip
  (fab-test all --workspace, fabric-app on) => one APP.unapplied for the workspace; local folders are not analyzed as its apps
  (an error finding, or APP.unapplied under CI) => exit 1
  (no --base-ref) => VER-03 skips
  (rules.fabric_app names an unknown rule ID, including eslint:/biome:/tsc: ones) => exit 2 before any project is read
}
```

| Flag | Default |
|------|---------|
| `--check CHECKS` | `FAB_TEST_FABRIC_APP_CHECK`, then `fabric_app.check` in `fab-test.yml`, then `rules,types,lint,secrets` |
| `--base-ref REF` | none: VER-03 skips. CI must fetch the ref (`fetch-depth: 0`) |
| `--rules-path PATH` | resolved via the metadata layers (`.fab-test/metadata/rules/fabric-app-rules.json` > `.github/metadata/...` > packaged) |

```bash
export FAB_TEST_ENABLE_FABRIC_APP=1
npm ci --ignore-scripts                         # types and lint need the project's own tools
fab-test fabric-app                             # every Rayfin project under the working directory
fab-test fabric-app my-app --format json        # one project by folder name
fab-test fabric-app --check rules,secrets       # run no project code
fab-test fabric-app --base-ref origin/main -v   # VER-03, and a findings table
```

Tune catalog rules with a `rules.fabric_app` overlay (`disable` with a reason, `severity`): see [Rule Overlays](configuration.md#rule-overlays). `eslint:` and `biome:` findings are tuned in the project's own lint config, `tsc:` ones in its `tsconfig.json`, and a SEC-03 finding by its fingerprint in `.gitleaksignore`. Pull-request snippets that give the job no secrets and a read-only token: `docs/examples/github-actions/fabric-app.yml`, `docs/examples/azure-devops/fabric-app.yml`.

### pql-test

| Flag | Env var | Description |
|------|---------|-------------|
| `--env ENV` | `FABRIC_ENVIRONMENT` | Filter to a single environment label (e.g. `DEV`, `PROD`, `ANY`) |
| `--workspace-id ID` | `FABRIC_WORKSPACE_ID` | Fabric workspace GUID for remote XMLA |

```bash
fab-test pql-test --env DEV
fab-test pql-test --env PROD --workspace-id <guid>
```

`pql-test` is resolved in order: `PATH` → `.venv/Scripts/pql-test.exe` (Windows) / `.venv/bin/pql-test` (Unix) → `python -m pql_test`.

For local runs, `pql-test` connects to a locally-open Power BI Desktop instance automatically when given the artifact's filesystem path — no `--workspace-id` needed. When exactly one Desktop instance has the artifact's `.pbip` open, `fab-test` resolves its local XMLA port and adds it to the envelope as a `desktop` field:

```json
"desktop": {"port": 51234, "model_name": "SampleModel-PQLAssert"}
```

`desktop` is absent from the envelope when nothing is bound (no Desktop instance running, or more than one running — `fab-test` never guesses which one). Passing `--workspace-id` skips this Desktop-matching step entirely and uses the remote XMLA path instead.

`pql-test` requires Windows because its XMLA driver, `pyadomd`, is Windows-only.
Other platforms refuse before running with exit code 126. When a local model is
unreachable outside CI, nothing ran; `fab-test` reports a warning instead of a
pass or failure. `pql-test` enumerates tests from TMDL and `DAXQueries`, so it
may report a test count even when every test fails with an ADOMD connection
error. A deployed-model run in CI fails when discovery returns no tests or all
discovered tests fail to connect. Explicitly skipped tests retain their
`skipped` status. CI is detected from active `CI`, `GITHUB_ACTIONS`, or
`TF_BUILD` values:

```
Constraints {
  (platform != win32) => preflight refusal, exit 126, remediation names Windows
  (deployed-model run in CI, zero tests discovered) => "failed", exit 1
  (deployed-model run in CI, every failure is a connection error) => "failed", exit 1
  (other zero-test run) => "warning", "pql-test found no tests to run in this model"
  (other run where every failure is a connection error) => "warning", "pql-test ran no tests: could not connect to the model"
  (any failure is a real assertion)        => "failed"   // never hidden behind a platform skip
  (every test reported skipped)            => "skipped"
  (tests ran, none failed)                 => "passed"
}
```

Warnings report `0 tests, 0 passed, 0 failed, 0 skipped` in the envelope's
`test_summary` — the statically-discovered count would overstate what happened.
They render as `⚠️` in the per-artifact line and aggregate table and emit
`::warning::` on stderr. A deployed-model run in CI with no discovered tests
or only connection failures instead emits an error and exits 1. `native.json`
keeps `pql-test`'s own unmodified numbers. One genuine assertion failure among
connection errors still fails the run.

### playwright

Playwright validation can run in three modes: static `.env` mode, service-resolved mode, or changed-since mode.

| Flag | Description |
|------|-------------|
| `--env-file PATH` | Path to `.env` file with service-principal credentials and optional behavior settings |
| `--artifact NAME` | Resolve the deployed report from this artifact name and the target environment |
| `--env ENV` | Target environment label (e.g. `dev`, `test`, `prod`) [env: `FABRIC_ENVIRONMENT`] |
| `--workspace NAME_OR_ID` | Explicit workspace override, a name or a GUID. `--workspace-id` and `--from-workspace` are accepted aliases for the same value; prefer `--workspace` [env: `FABRIC_WORKSPACE_ID`] |
| `--dataset-id ID` | Dataset / semantic-model ID. With `--artifact`, overrides that report's binding; with no report named, tests every report built on this dataset (see below) |
| `--dataset-workspace-id ID` | Workspace ID the dataset lives in, when different from the report's own workspace [env: `PLAYWRIGHT_DATASET_WORKSPACE_ID`] |
| `--report-type {report,paginated}` | Force the report type instead of auto-detecting it [env: `PLAYWRIGHT_REPORT_TYPE`] |
| `--changed-since REF` | With `--workspace`, validate only the deployed reports built on a semantic model changed since this Git branch, tag or commit, or themselves changed (interactive, or paginated via a `.PaginatedReport` folder or loose `.rdl`) — committed, uncommitted or new. Needs Git only when used |
| `--pages {auto,none}` | Discover every report page and its own bookmarks (default: `auto`); `none` tests only the default page |
| `--roles {auto,none}` | Discover RLS/OLS roles from the semantic model and test the page matrix under each one whenever RLS is in play — `PLAYWRIGHT_USE_RLS`, **or** an effective-identity user being configured at all (default: `auto`); `none` tests only `PLAYWRIGHT_ROLE` |
| `--user-name UPN` | Effective-identity user for RLS embed tokens. Outranks `PLAYWRIGHT_USER_NAME`, which outranks `playwright_user_name` in `fab-test.yml` |
| `--plan-only` | Discover the matrix, write `test-cases.csv`/`.json`, and stop — no embed token, no browser. Unlike `--dry-run`, which only lists matching artifacts, this resolves each one |


**Cloud.** Every command that calls Power BI, Fabric or Entra reads the cloud from `FABRIC_CLOUD` (`public`, `usgov`, `usgovhigh`, `usgovdod`, `china`; `PLAYWRIGHT_CLOUD` is the older spelling) and exits `2` on a value it doesn't know. `auth login --cloud` is a separate setting for sign-in only. The hosts, what each cloud lacks and which are confirmed live are in the `credentials` reference. Telemetry destinations and the Data Agent are public-cloud only.
| `--workers N` | Max `pytest-xdist` workers for running generated cases concurrently (default: `4`) [env: `PLAYWRIGHT_XDIST_WORKERS`] |
| `--playwright-config PATH` | Optional validated local/Azure browser YAML [env: `PLAYWRIGHT_CONFIG_PATH`; config: `playwright_config`]. Not the global `--config` flag |
| `--headed` | Show the local browser windows; off by default. Overrides `launch.headless` in the YAML and `PLAYWRIGHT_HEADLESS`. Ignored with a warning on Azure-hosted browsers |
| `--slow-mo MS` | Pause MS milliseconds between browser actions (nonnegative; local browsers only; overrides `launch.slow_mo`). A negative value exits `2` |

The execution selector resolves flag > process environment > fab-test config >
local default. Flag/environment paths are relative to the invocation directory;
`playwright_config` paths are relative to their owning YAML or pyproject file.
`config --show` reports the selection and origin; dry-run makes no browser
connection. Worker limits resolve `--workers` > `PLAYWRIGHT_XDIST_WORKERS` >
execution YAML > `4` and are bounded by the current report's case count. Concurrent
reports resolve `--jobs` > execution YAML `jobs` > `jobs` in fab-test config > `1`.

Execution YAML permits only `backend` (`local`/`azure`), positive `workers`, positive `jobs`,
`launch` (`headless`, string-list `args`, nonnegative `slow_mo`), `context`
(`viewport` width/height, `locale`, `timezone_id`, `color_scheme`,
`ignore_https_errors`), and Azure `connection` (`os` linux/windows,
positive `timeout_ms`, `expose_network`). Defaults are Linux, 30000 ms,
and `<loopback>`. Report-render timeout remains `PLAYWRIGHT_TIMEOUT_SECONDS`.

Browser visibility resolves `--headed` > YAML `launch.headless` > `PLAYWRIGHT_HEADLESS=false` > headless
(default). `PLAYWRIGHT_HEADLESS=false` applies to local browsers only and is ignored with a warning on Azure.
No custom tests, plugins, reporters, or executable config are accepted.

Azure requires `PLAYWRIGHT_SERVICE_URL` and `PLAYWRIGHT_SERVICE_ACCESS_TOKEN`
in process environment or the selected env file; process values win. Fabric
credentials remain separate. Never put tokens or credential-bearing URLs in
YAML. Invalid YAML exits `2`; missing service prerequisites exit `127`;
connection failure writes an `error` envelope with `playwright_execution_error`,
not a visual finding, and never falls back locally. Plan-only needs no Azure
token. For selected YAML, native pytest HTML/JUnit are under each report's
`report/` directory alongside the unchanged facade envelope and case evidence.
See `docs/PLAYWRIGHT-CI.md` for authentication and Python-only CI examples.

**By default, `playwright` tests every page, every page's own bookmarks, and every
RLS role — not just the default tab.** `--pages none`/`--roles none` (or `PLAYWRIGHT_PAGE_IDS`/
`--page-ids`, which skip discovery entirely as an explicit override) fall back to the
one-case shape every prior release had. Discovery needs the full permission set
in `docs/PLAYWRIGHT-CI.md` ("Register the service principal") on the service
principal beyond what embedding already required; a missing grant logs a
warning and falls back to the single-case shape rather than failing the run.
Each role gets its own embed token —
a token carries its RLS identity, so one token cannot cover two roles — and
discovered roles with no effective-identity user (`PLAYWRIGHT_USER_NAME`, or
`playwright_user_name` in `fab-test.yml`) abort before any token is minted
rather than silently testing no role at all (`GenerateToken` drops the identity
entry with an empty username). Case ids and `test_results` rows now carry page,
bookmark, and role, so two roles of the same page write to different evidence
directories instead of overwriting each other's `screenshot.png`.

**The matrix a report expands into**: one case per page, plus one case per that
page's *own* bookmark (never a page paired with another page's bookmark), and
the whole set repeated once per discovered role. A report with 2 pages, 1
bookmark on the first and 2 on the second, under 2 roles, is 10 cases.
Bookmarks are found in the PBIR `definition/bookmarks/` parts, a flat
`definition/bookmarks.json`, **or** a legacy `report.json`'s embedded config —
the shape every report in a classic (non-PBIR) workspace still has. A bookmark
*group* is expanded into its children, which carry the state; the group itself
is not a case. `user_name` is emitted only on a case that carries a role: an
embed token for a model with no RLS is rejected outright when it carries an
identity.

See what a report would test, without rendering it:

```bash
fab-test playwright --artifact "Sales Report" --plan-only
```

This writes the same `test-cases.csv`/`test-cases.json` a real run writes and an
envelope with status `skipped`, then exits `0` — no embed token is minted and no
browser is launched, so it works on a machine where `playwright install` has
never run. Passing `--dry-run` as well takes the cheaper path: `--dry-run` wins
and no discovery call is made.

**`playwright` always needs a full service principal — unlike every other analyzer.**
`get_embed_context` calls MSAL with a client secret to generate the embed token; an
ambient `az login` (which `pql-test` and workspace discovery both accept) cannot do
that. With `FABRIC_TENANT_ID`, `FABRIC_CLIENT_ID`/`FABRIC_SERVICE_PRINCIPAL_ID`, or
`FABRIC_CLIENT_SECRET`/`FABRIC_SERVICE_PRINCIPAL_SECRET` incomplete, the command
refuses **before** building a client or making any network call, exits `127` (a
missing prerequisite, not a run failure), and names every missing variable and where
to set it:

```
::error::Playwright needs a full service principal to generate an embed token;
missing: FABRIC_TENANT_ID, FABRIC_CLIENT_ID (or FABRIC_SERVICE_PRINCIPAL_ID),
FABRIC_CLIENT_SECRET (or FABRIC_SERVICE_PRINCIPAL_SECRET). Set them in the
environment, in a .env file, or pass --env-file.
```

`fab-test doctor` reports `playwright` as not ready for the same reason rather than
a false green when only an ambient credential is available — `dependencies`, which never calls the embed-token API, are unaffected and accept
ambient auth like every other cloud-backed analyzer.

**Exit `127` is a setup problem, exit `1` is a report failure.** A run that never
reached a case (missing credential, unresolved workspace, unknown report name)
exits `127` and names what's missing; a run that opened the report and found a
real problem (a broken visual, a render timeout, an RLS token that couldn't be
minted) exits `1`. Don't retry a `127` — fix the named prerequisite first.

**Setting this up in CI** (service principal registration, tenant settings,
workspace role, XMLA endpoint, GitHub Environment/secrets) is a one-time,
outside-the-CLI prerequisite covered in `docs/PLAYWRIGHT-CI.md`, not here. A
copy-ready workflow lives at
`docs/examples/github-actions/playwright-live.yml`; this repository's own
`.github/workflows/playwright-demo.yml` (manually dispatched, gated behind
the `fabric-demo` Environment) is the working reference for what a real
dispatch looks like.

**Generated cases run concurrently, up to a bounded worker cap.** A report's
page/bookmark/role matrix can generate many cases; they run across `pytest-xdist`
workers (`-n`) rather than one after another, and the outer subprocess timeout scales
with the real generated count instead of a flat number sized for one case (both
transparent — nothing to configure to get them). The worker count itself defaults to
`4` (each worker opens its own browser instance, so it isn't unconditionally maximal
the way `pytest-xdist`'s own `-n auto` would be) and is the one part of this that is
configurable: `--workers N` on the CLI, or `PLAYWRIGHT_XDIST_WORKERS` as an env var
when you'd rather not pass a flag on every invocation — raise it on a machine (e.g. a
CI runner or VM) that can safely hold more concurrent browser instances than a
laptop.

Any other exception while acquiring the embed context (a malformed tenant, an
unreachable API) is also caught: it never reaches the console as a traceback. It
writes an error envelope, emits `::error::` to stderr, and returns `1` — and in a
multi-report run (`--workspace`, `--changed-since`), one report's failure does not stop the others.

**`environments.yml` is optional once a workspace is already resolved.** When
`--workspace` (or its `--workspace-id`/`--from-workspace` aliases), `FABRIC_WORKSPACE_ID`,
or `workspace:` in `fab-test.yml` already supplies a workspace, `environments.yml` is never opened — a missing file or an
absent `dev:` entry no longer fails a run whose workspace was never in question. It
is read exactly as before only when no workspace resolves from any of those sources;
a repository that already pins its workspace there is unaffected. `workspace:` is
discoverable: `fab-test init` scaffolds a commented line for it, and
`fab-test config --show` lists its effective value and origin (`fab-test.yml:workspace`,
`env:FABRIC_WORKSPACE_ID`, etc.) alongside every other setting.

**Every generated case gets its own accurate result, not the run's outcome copy-pasted.**
Beside it, `timing.json` (written by the always-loaded `timing_plugin`) records the case's
`setup_ms` (fixture setup, including the browser launch or Azure connection on a worker's first
case) and `duration_ms` (the render itself); each `test_results` row carries both, absent rather
than zero for a case that never ran. `report.html` shows the phase timing, the three slowest
cases, and a sortable Duration column.

`fab-test-results/playwright/<report>/test-cases/<case>/result.json` (written by the pytest
spec itself, per case) records that case's real `status` (`pass`/`error`) and, on
failure, the actual detail -- the embed error, a render timeout, or an RDL error
modal -- rather than the fixed string every case used to share. The envelope's
`test_results` carries one row per case built from that file (falling back to the
run's overall outcome only for a case the process never reached), so `findings`
now names only the case that actually failed, with its own message -- a report
with 5 pages and 1 real failure reports 1 finding, not 5 identical ones. Each row
also carries an `evidence` map (`screenshot`/`console`/`network`, whichever files
exist for that case) and a `report_link` (`{label, href}` back to the exact
report page/bookmark/report the case validated, on `app.powerbi.com` -- omitted
for paginated reports and for a case that never resolved a workspace/report id);
`--report`'s generated `report.html` renders both as an Evidence column and a
Report Page column (present only when at least one row actually carries that
field), and `--output-path`'s `envelope.json` -- what `output_path` in
`--format json` output already points an agent at -- carries the same paths and
link, so nothing beyond reading that one file is needed to reach either.

**Paginated (RDL) reports are validated with a different check than interactive
reports, and fab-test determines which kind a target is itself.** You never
need to declare `--report-type`/`PLAYWRIGHT_REPORT_TYPE` up front:

- A local `NAME.Report`/`NAME.PaginatedReport` folder's own suffix tells the
  per-artifact subprocess its type directly -- a batch run with no `--artifact`
  discovers and correctly validates both kinds in the same repository, and a
  local `.PaginatedReport` folder (which previously wasn't discoverable at
  all) is found alongside `.Report` folders.
- `--artifact NAME --env ENV` with no matching local folder resolves the type
  live: `resolve_report` tries Fabric item type `Report` first, then
  `PaginatedReport`, and uses whichever actually matches the name.
- `--report-type {report,paginated}` (or `PLAYWRIGHT_REPORT_TYPE`) is an
  explicit override for the rare case you want to force it, mirroring
  `--dataset-id`'s override pattern -- never required for either path above.
  A single global value could never correctly describe a workspace with both
  report types in it, which is exactly why detection, not declaration, is the
  default. Static `.env`-only mode (workspace/report/dataset IDs supplied
  directly, no artifact name at all) is the one exception that still requires
  it -- there's no name to detect a type from there.

A paginated report is resolved against Fabric item type `PaginatedReport`
instead of `Report`. Page/bookmark/role discovery is skipped entirely (RDL
reports have neither dimension). One baseline case is generated with no
parameters, plus -- when the report declares parameters -- one case with a
parameter set applied at embed time as `parameterValues` (see below). Both
have no `page_name`/`bookmark_name` and a `report_link` that stays `{}` (RDL
reports use a different URL shape in the Fabric portal, not yet linked). The
embed configuration itself carries no `pageName`/`bookmark` key at all, rather
than empty values that would mimic a real page or bookmark. Because a
paginated report never fires the interactive embed SDK's `rendered`/`error`
events, the pytest spec does not race them for this case: it embeds, waits
`PLAYWRIGHT_RENDER_WAIT_SECONDS` (default `20`; also settable per case via
`render_wait_seconds` if you generate test cases yourself), lets in-flight
network activity settle (`networkidle`, bounded to 5s, best-effort), and then
scans the page and every iframe for Power BI's own `ms-Dialog-content`
error-modal marker -- found means the case fails, absent means it passes.
Evidence (screenshot, console, network) is captured the same way as an
interactive-report failure either way.

```bash
# Auto-detected -- no PLAYWRIGHT_REPORT_TYPE needed
fab-test playwright --artifact "Invoice RDL" --env dev --env-file .env

# Forced explicitly, if you ever need to
fab-test playwright --artifact "Invoice RDL" --env dev --report-type paginated
```

**A parameterized paginated report gets a second case with real values.** A
render with no parameters says nothing about a parameter's own
`FilterExpression`, which only breaks once a value is applied. The parameter
set holds the first valid value of each single-value parameter and the first
two of each multi-value one (a multi-value parameter repeats its name once per
value, the embed SDK's `parameterValues` shape). Declared parameters come from
the local `.rdl` when there is one, else the report's deployed definition
(Fabric `getDefinition`). Valid values come from a static `<ParameterValues>`
list, or from the parameter's own `<DataSetReference>` query run through
`executeQueries` against the report's dataset -- which needs the tenant's
**Dataset Execute Queries REST API** setting for the service principal. A
free-text parameter, or a query that fails, leaves only the baseline case and
logs a warning naming the parameter and the setting; it never fails the run.
Each `test_results` row carries `parameters` (`[{name, value}, ...]`, empty on
the baseline) so the two cases can be told apart:

```json
{"test_name": "Invoice_params-Region-East", "status": "error",
 "actual": "RDL error modal detected",
 "parameters": [{"name": "Region", "value": "East"}]}
```

A case that never rendered because its embed token failed records that failure
as `actual`, never `rendered`.

A paginated report renders only on a capacity (Fabric, Premium or Premium Per
User). In a workspace without one, the report opens with "Query execution failed
for dataset ...", so when a case fails with an RDL error, the workspace is
checked once and, if it has no capacity, `actual` says so with the fix:
`RDL error modal detected: the workspace isn't on a capacity, ...; assign one in
the workspace's settings, under License info`. The check is best-effort; when
it can't be made, `actual` stays `RDL error modal detected`.

**A paginated report bound to a Power BI dataset resolves that binding
automatically -- from the report's own local `.rdl` file, when one exists.**
Power BI's `GET /reports/{id}` metadata lookup that resolves an interactive
report's dataset commonly comes back empty for an RDL report even when it
queries one or more Power BI datasets as data sources (confirmed live), so
`fab-test` reads a local `NAME.rdl` file's own `<DataSources>` block instead:
a `PBIDATASET` data source's `ConnectString` embeds the dataset's own GUID
(`Initial Catalog=sobe_wowvirtualserver-<GUID>`) and `rd:PowerBIWorkspaceName`
names the workspace it lives in, which commonly differs from the report's own
workspace -- a shared dataset commonly does. Nothing needs supplying by hand
for a report checked in this way. A report with no local `.rdl` resolves it
from its own data sources (`GET /reports/{id}/datasources`, whose Power BI
connection names the dataset as `sobe_wowvirtualserver-<GUID>`) -- without
this, `GenerateToken` refuses the token with *At least one dataset is
required*. `--dataset-id`/`PLAYWRIGHT_DATASET_ID` and
`--dataset-workspace-id`/`PLAYWRIGHT_DATASET_WORKSPACE_ID` remain available as
explicit overrides (a display name there resolves the same way
`WORKSPACE.Workspace/NAME.Type` targets resolve a workspace name).

A paginated report's `GenerateToken` payload is otherwise minimal --
`reports`/`datasets` only, no `targetWorkspaces`/`accessLevel` -- matching a
validated reference implementation, but its dataset entry carries one field
an interactive report's never does: `xmlaPermissions: "ReadOnly"`. Without it,
`GenerateToken` itself succeeds but the resulting token cannot connect to the
dataset, and embedding fails with `"Cannot connect to dataset ... because XMLA
permissions are off"` -- a genuinely misleading message: it has nothing to do
with any workspace, tenant, or capacity-tier XMLA setting (all changed and
tested live, no effect); only this one field, confirmed live and matching
[Microsoft's own paginated-report embedding
documentation](https://learn.microsoft.com/en-us/power-bi/developer/embedded/embed-paginated-reports),
clears it. An interactive report's dataset entry is unaffected.

**`--dataset-id` with no report named tests the reports built on that
dataset -- not every local report.** `fab-test playwright --dataset-id ID`
with no `--artifact`, target, or `--changed-since` looks the dataset's
dependent reports up live -- in `--dataset-workspace-id`'s workspace and, when
set and different, the `--workspace-id`/`FABRIC_WORKSPACE_ID`/`PLAYWRIGHT_WORKSPACE_ID` workspace --
and runs one per-report validation for each, embedded against that dataset.
With neither workspace given it refuses (exit `2`) before any network call;
a dataset nothing depends on exits `0` with a notice. `PLAYWRIGHT_DATASET_ID`
in a `.env` never switches this on -- only the flag does.

```bash
fab-test playwright --dataset-id 11111111-2222-3333-4444-555555555555 \
  --dataset-workspace-id aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee
```

**A bare `--workspace` (no `--artifact`/target, no explicit `--artifact-dir`, and
no dataset selector) tests every deployed Report and PaginatedReport in that
workspace, listed live from Fabric instead of scanned from the repository --
so the run needs no checkout at all.** `--workspace-id` and `--from-workspace`
trigger the identical behavior; they are the same flag under three names, not
three separate modes. A workspace *name* resolves the same way a
`WORKSPACE.Workspace/NAME.Type` target's workspace half does -- a GUID is used
directly, a name is looked up and must be unambiguous. Naming a report
(`--artifact`/a target), passing an explicit `--artifact-dir` (even `.`), or
giving `--dataset-id`/`--dataset-workspace-id` all keep their own narrower
selection instead -- a bare `--workspace` only applies when nothing else
names what to run. An ambient `FABRIC_WORKSPACE_ID` or a `workspace:` in
`fab-test.yml`, with no `--workspace` on the command line, is unaffected and
keeps today's repository discovery -- only the explicit flag switches the
denominator.

```bash
# Every Report/PaginatedReport deployed in this workspace -- no checkout needed
fab-test playwright --workspace "Sales Dev"

# Equivalent -- same shared flag
fab-test playwright --workspace-id 2aea22b0-2e68-485a-8902-e8e5da32e3ef

# A real --artifact-dir keeps the repository as the denominator instead
fab-test playwright --workspace "Sales Dev" --artifact-dir .
```

**What a workspace run discovers without a checkout.** Pages and bookmarks
come from the deployed report, RLS roles from the semantic model over XMLA,
and a paginated report's parameters from its deployed definition (valid
values through the model's `executeQueries`) -- the same matrix a checkout
produces. Each lookup is best-effort: when one fails, the report is still
rendered with one role or no parameters, and its envelope gains a
warning-level `coverage_limited` finding naming the fix (`--roles none` or
`SemanticModel.Read.All`; `--artifact-dir` with the local `.rdl`; the
"Dataset Execute Queries REST API" tenant setting). The status is `warning`
instead of `passed`; the exit code is unchanged.

**`--dataset-workspace-id` alone -- no `--dataset-id`, `--artifact`, target, or
`--changed-since` -- means every dataset in that workspace.** Every
semantic model in the workspace is listed live, and each one's own dependent
reports (including paginated/RDL reports) are run, embedded against that
model -- the same per-report resolution `--dataset-id` mode uses, just for
every dataset the workspace has rather than one named explicitly. `--env`
works in place of (or alongside) `--dataset-workspace-id`: with neither
`--dataset-workspace-id` nor `--workspace-id`/`FABRIC_WORKSPACE_ID` set, the
workspace resolves from `--env` via `environments.yml` instead. With no
workspace from any of those sources it refuses (exit `2`) before any network
call; a workspace with no semantic models, or none with dependent reports,
exits `0` with a notice.

```bash
fab-test playwright --dataset-workspace-id aaaaaaaa-bbbb-cccc-dddd-ffffffffffff
```

**`--dataset-workspace-id` with a bare `--artifact NAME` (or a target) and no
`--dataset-id` refines by what `NAME` turns out to be.** With no local match
under `--artifact-dir`, `NAME` is resolved against Fabric in that workspace:
a `SemanticModel` runs that one dataset's dependents (dataset-targeted mode,
above, named by display name instead of `--dataset-id`); anything else
resolves as a normal single-report target, with the workspace stashed as a
fallback so nothing else needs to name it. A report that *does* exist
locally is left alone -- this Fabric-side lookup is a last resort, never run
ahead of ordinary discovery.

```bash
# "Sales Model" is a dataset in this workspace: runs its dependent reports
fab-test playwright --dataset-workspace-id aaaaaaaa-bbbb-cccc-dddd-ffffffffffff \
  --artifact "Sales Model"

# "Invoice RDL" is not a dataset: refines to that one report
fab-test playwright --dataset-workspace-id aaaaaaaa-bbbb-cccc-dddd-ffffffffffff \
  --artifact "Invoice RDL"
```

Pairing `--dataset-workspace-id` with `--dataset-id`, `--changed-since`, or
a report that already has a local folder is unaffected by either of the two
behaviors above:

```bash
# A checked-in .rdl file resolves both the dataset and its workspace on its own
fab-test playwright --artifact "Invoice RDL" --env dev

# Forced explicitly, for a report with nothing checked in locally
fab-test playwright --artifact "Invoice RDL" --env dev \
  --dataset-id 66666666-7777-8888-9999-000000000000 \
  --dataset-workspace-id "Sales Dev"
```

**A paginated report is a flat `NAME.rdl` file, discovered the same way
`NAME.Report` folders are.** `fab-test playwright` with no `--artifact` scans
for both, so a repository with a mix of interactive and paginated reports
validates all of them in one batch run, and each subprocess is told its type
directly from the file/folder actually found -- never a global setting, which
could never correctly describe a repository containing both.

**`--artifact NAME --env ENV` also resolves live even with no matching local
file at all.** The local file/folder is never read for playwright's own
validation (it validates the *deployed* report, never local content) --
discovery only used it to find something to dispatch against, so a purely
remote report with nothing checked in locally used to be silently
undiscoverable through the real CLI (previously working only by coincidence
when a same-named local folder happened to exist). `fab-test playwright` now
falls back to resolving the named target live whenever local discovery finds
nothing and an environment was given; a real filesystem path
(`./src/Sales.Report`) is unaffected -- naming a specific location and finding
nothing there is still a real miss, not a service-resolution signal.

**A render timeout or a broken visual names the real cause, not just a bare
timeout.** The spec races `rendered` against `error` by listening on
`document.body` (not `report.on(...)` on the embed object, which never sees a
per-visual error event) -- an `error` is always authoritative, and a `rendered`
that arrives first still waits out a `PLAYWRIGHT_VISUAL_ERROR_GRACE_MS`
(default `5000`) grace window in case a delayed per-visual `error` overwrites
it. Every SDK event seen is written to that case's `event_log.json` regardless
of outcome. When neither event ever fires (`result is None`), the spec makes a
best-effort scan of every frame for Power BI's own "Something went wrong"
panel, clicks "Show details" if present, and folds any text found into both
the failure message and a new `embed_error_details.txt` -- with no such panel,
it falls back to the plain "did not render within Xms" message and writes no
extra file. The render-wait budget itself is `PLAYWRIGHT_TIMEOUT_SECONDS`
(default `180`), sized under the per-artifact subprocess timeout (`--timeout`/
`ANALYZER_TIMEOUT`, default `200`) so a genuinely slow render is not killed by
the outer timeout before its own budget expires.

Static `.env` mode uses workspace, report, dataset IDs directly from the env file:

```bash
fab-test playwright --env-file .env
fab-test playwright --env-file .env --dry-run
```

Service-resolved mode resolves the deployed report from the artifact name and an
already-known workspace (`workspace:` in `fab-test.yml`, `FABRIC_WORKSPACE_ID`, or
`--workspace-id`), falling back to `environments.yml` only when none of those
resolve one:

```bash
fab-test playwright --artifact "Not Working Visuals" --env dev --env-file .env
fab-test playwright --artifact SalesReport --env test --env-file .env
```

When [`resolve_item`](../../../../src/fab_test/scripts/playwright_validation/resolver.py)
finds no match, the message names the closest candidates the workspace actually has
(capped for an 80-column terminal), says plainly when the workspace has no items of
that type at all, and lists the workspace once rather than twice:

```
No Report matching 'ThinReport' in workspace 33333333-3333-3333-3333-333333333333.
Closest candidates: Sales Report, Marketing Report, and 3 more.
```

Changed-since mode validates only the deployed reports a change touches. Git lists the Fabric artifacts changed since REF (against the merge base, so the working tree's uncommitted and untracked changes count too); Fabric lists the deployed reports in the workspace built on those semantic models, or that are those reports. A changed `.PaginatedReport` folder or loose `.rdl` file is that deployed paginated report, rendered as paginated. Only those run:

```bash
fab-test playwright --workspace "Sales Dev" --changed-since main
```

It prints `mode=service workspace=Sales Dev source=flag`. Without `--workspace`, or with a ref Git cannot resolve, it exits `2` before any network call. When nothing changed, or no deployed report uses what changed, it says so and exits `0`. A changed artifact is matched to the deployed item by display name, so a renamed item shows no impact.

Browser setup -- the pytest packages a run launches (`pytest`, `pytest-playwright`, `pytest-html`, `pytest-xdist`) are the `playwright` extra, not base dependencies. A run without them stops before any embed token is minted and exits `127` -- a setup problem, like any missing tool, never a failed render -- naming the missing packages and the install command; `doctor` reports playwright not ready for the same reason, and `--plan-only` still works without them:

```bash
pip install "cft-fab-test[playwright]"
playwright install chromium
```

### dependencies

Discover reports that depend on a deployed semantic model. The command queries the Power BI / Fabric REST APIs directly with service-principal authentication.

| Flag | Description |
|------|-------------|
| `--semantic-model NAME` | Name of the deployed semantic model (required) |
| `--env-file PATH` | Path to `.env` file with service-principal credentials |
| `--output PATH` | Path to write the JSON dependency manifest |
| `--env ENV` | Target environment label [env: `FABRIC_ENVIRONMENT`] |
| `--workspace-id ID` | Explicit workspace ID override [env: `FABRIC_WORKSPACE_ID`] |

```bash
fab-test dependencies --semantic-model SalesModel --env dev --env-file .env
fab-test dependencies --semantic-model "Working Visuals" --env dev --env-file .env --output deps.json
```

### all

Runs the analyzer names listed in `analyzers.json` (resolved via the metadata layers) under the `fab_test_all` key. This keeps the local command aligned with the same metadata that drives CI.

Current default list:

```json
{
  "fab_test_all": ["bpa", "pbir", "pql_test", "rdl", "notebook"]
}
```

`playwright` and `a11y` are excluded from `fab-test all` by default but remain available as direct subcommands.

Accepts the union of flags from `bpa`, `pbir`, `pql-test`, and `rdl`, plus `--playwright-env-file` for Playwright support.

```bash
fab-test all \
  --tabular-editor-path "C:\..." \
  --env DEV \
  --playwright-env-file .env
```

After all analyzers finish, `fab-test all` prints an aggregate summary table showing analyzer, artifact, status, errors, warnings, and output path, plus total errors and warnings across the run.

### skill

`fab-test skill` lists, prints and installs this skill; `skills` is a hidden alias. It is the same command as `pql-test skill` and `pql-lint skill` (shared CLI conventions, C6.1). How to install it for an agent, and remove an old Copilot copy, is in [Installing the skill for an agent](operations.md#installing-the-skill-for-an-agent).

| Form / flag | Does |
|---|---|
| `fab-test skill` | Lists `fab-test` and each reference topic with its description |
| `--list` | Names only, one per line |
| `NAME` | Prints `fab-test` (the main file) or one topic (`flags`, `credentials`, ...); an unknown NAME exits `2` listing the valid ones |
| `--install HARNESS` | Installs for `claude` (`.claude/skills/fab-test/`) or `agents` (`.agents/skills/fab-test/`, read by Copilot, Cursor and Devin). `copilot`, `cursor`, `windsurf`, `devin` are hidden aliases of `agents`; an unknown HARNESS exits `2` listing `claude, agents` |
| `--show` | One state per harness: `not-installed`, `current`, `outdated`, `foreign` (no fab-test marker), `legacy` (the old `.github/instructions/fab-test/`) |
| `--uninstall` | Removes what fab-test installed, for every harness; with `--install HARNESS`, only that one (`agents` includes the legacy folder) |
| `--dry-run` | With `--install`/`--uninstall`: reports the same actions and changes nothing |
| `--force` | With `--install`: overwrites a file that differs from what this version writes |
| `--format {text,json}` | `text` |

Install actions: `create`, `update` (an older fab-test wrote it), `unchanged`, `preserve` (differs and wasn't written by an older fab-test; exit `1`, `--force` overwrites). Uninstall actions: `remove`, `refuse` (no marker; never removed; exit `1`). Nothing to remove exits `0`. `--show` combined with another flag, a NAME with `--list`/`--install`/`--uninstall`, or `--dry-run`/`--force` without `--install`/`--uninstall` exits `2` naming why.

`--format json`, one document per form, each with `version`:

```text
list (bare or --list): {"version", "skills": [{"name", "description", "source_path"}]}
NAME:                  {"version", "name", "source_path", "content"}  (+ "reference_paths" for fab-test)
--show:                {"version", "harnesses": [{"harness", "path", "state"}]}
--install/--uninstall: {"version", "dry_run", "files": [{"harness", "path", "action"}]}
```

## Service-mode flags (`bpa`, `pbir`, `a11y`, `rdl`, `notebook`, `all`)

| Flag | Meaning |
|------|---------|
| `--workspace NAME_OR_ID` (aliases `--workspace-id`, `--from-workspace`) | With no TARGET, pure service mode over every deployed item of the analyzer's type |
| `--keep-export` | Keep exported definitions under `fab-test-results/export/<first 8 characters of the item ID>/<Item>.<Type>/` (redacted), shared by every analyzer that read them; default is delete after the run |
| `--all` | Proceed when a workspace enumeration matches more than 50 items |
| `--interactive` | Browser sign-in, in memory only; never in CI; gated by the `interactive_auth` flag |
