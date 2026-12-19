# Notebook Hygiene Epic

**Status**: 🚧 IN PROGRESS — approved 2026-12-08. Execution: agent self-review per task, local commits every ~3 tasks, no push.
**Goal**: `fab-test notebook` statically checks Fabric notebooks, locally and against a workspace, with the 16 rules in [plan/notebook-rule-set.md](../plan/notebook-rule-set.md).

## Overview

Notebooks are a Fabric type fab-test discovers (`analyzers.json` lists `Notebook` with no analyzers) but never checks, so a `%%configure` cell that runs too late, a cell that won't parse, or a driver-heavy `collect()` reaches the workspace unreviewed. No upstream tool reads Fabric's Git-source notebook format, so this is an in-house, pure-Python analyzer with no install step. It ports a standalone checker the user wrote (`fabric_notebook_hygiene.py` and its tests, supplied separately; see the rule set for their checksums), renamed to `NB-`/`SPK-` category IDs (user decision), and fixes what the handoff misses in Fabric's real format: per-cell `# METADATA` blocks, and `.sql`/`.scala`/`.r` notebooks. Ruff over Python cells is out of scope (user decision), left for a follow-up epic.

---

## Handoff port and rule catalog

Port the handoff checker and its tests into fab-test modules, driven by a JSON rule catalog. Blocked until the user supplies the two `.py` files (email blocked them, 2026-12-08).

**Progress (2026-12-08)**: done. Both files matched their checksums. `_notebook_checks.py` (cell loop, NB-01–05) and `_notebook_python_checks.py` (NB-06, NB-07, SPK-) return raw hits; `_notebook_applicability.py` decides each status from what the scan saw, so a disabled rule never changes another's; `_notebook_lint.analyze` applies `notebook-rules.json`. `_notebook_catalog.py` loads and validates the catalog; no other analyzer's code is involved. 56 tests in `test_notebook_checks.py` and `test_notebook_lint.py`, failing first against an empty catalog; 14 hand mutations caught. Adaptations: per-cell `language` replaces kernel names, and NB-04/NB-05 use the file's comment prefix (`//` for `.scala`), to confirm on a real export in the fixtures task.

**Requirements**:
- Given the supplied files, should match the handoff's SHA-256 values (UTF-8, LF) in the rule set before any is ported, so the port starts from what was reviewed
- Given the handoff's tests, should port each rule's positive example with its clean near-miss under the new IDs, failing first against an empty catalog (aidd-tdd)
- Given the 11 rules, should read each one's ID, severity, former `FAB###` ID and source from `metadata/rules/notebook-rules.json`, refusing a catalog with a duplicate ID or an unknown severity or status, so no severity is hard-coded
- Given the module budget, should split parsing, checks and applicability along their seams rather than land one ~400-line module
- Given `notebook-rules.json`, should name every rule, planned ones included, as an instruction starting with Disallow, Require or Enforce, and open each description with why the practice helps, then the fix, with no mention of AIDD (aidd-analyzer-contract's Rules constraints; user, 2026-12-18)
- Given the handoff's publisher-notebook test, should drop it; fab-test's own fixtures take its place

---

## Fabric notebook formats

Read every format Fabric writes for a notebook, from a `.Notebook` folder or a bare file.

**Progress (2026-12-08)**: reader done in `_notebook_source.py` (38 tests, 3 mutations caught). It gives each cell a `language` and raises `NotebookParseError`; NB-03 for non-Python cells and files landed with the port; the error envelope and exit 0 land with the subcommand. The cell's own `language` decides Python, so a Python notebook's undocumented kernel name doesn't matter for Git-source; confirm it and the `# PARAMETERS CELL` marker on a real export in the fixtures task.

**Requirements**:
- Given a Git-source cell followed by `# METADATA` and `# META` lines, should parse them as that cell's metadata, never as its source, and report a cell whose `language` isn't Python as NB-03
- Given `notebook-content.sql`, `.scala` or `.r`, should report NB-03 and exit 0, not the handoff's exit 2 for an unsupported suffix
- Given a Python (non-Spark) notebook, should analyze it as Python; take its `kernel_info` name from a real Fabric export before adding it to the accepted set, which today holds only Spark and Jupyter names
- Given a notebook that can't be read (no cells, bad header JSON, not nbformat 4), should write an error envelope with one finding naming the failure, never raise

---

## `fab-test notebook` subcommand and wiring

Register the analyzer everywhere its siblings are, behind a feature flag (aidd-analyzer-contract checklist).

**Progress (2026-12-08)**: done. `invoke_notebook.py` writes the envelope; findings are located as `cell 2, line 1 (notebook-content.py:9)`, and an unreadable notebook or rules file is an error envelope (`PARSE`/`RULES`). `notebook` is off by default (`_feature_flags`), in the registry (scope `path` until service mode), command builders, `analyzers.json` (`fab_test_all`, `Notebook.static`), `local` (filtered by the flag at call time), `config --show`, the schema and `_config` (`rules.notebook`: `disable` with reasons and `severity`, applied by `_notebook_catalog.apply_overlay`), markers and telemetry. Flagged subparsers moved to `_flagged_parsers.py`, so `fab_test_parser.py` shrank by one line instead of growing. 23 tests in `test_invoke_notebook.py` and `test_notebook_command.py`, the latter through the installed console script; 10 hand mutations caught, one survivor turned out to be dead code and was removed. The commented `rules.notebook` block in `fab-test init`'s template landed with the flag flip (Service mode).

**Requirements**:
- Given `FAB_TEST_ENABLE_NOTEBOOK` unset, should keep the command a stub that exits 2 naming the flag, until the live run passes
- Given the registry key, results folder, envelope `analyzer` and pytest marker, should all be `notebook`, with telemetry `artifact_type` `Notebook`
- Given `--report`, should list every rule in `test_results`: `passed` when it applied with no finding, `skipped` with its reason when `not_applicable` or `unknown`, never `passed` for a rule that couldn't be checked
- Given a `rules.notebook` overlay in `fab-test.yml`, should disable rules (optionally with a one-line reason shown in the rule's skip row) or override their severity, refusing an unknown rule ID or severity before anything runs
- Given `-q`, the default, `-v`, `--format json`, `--report` and `--open-report`, should be run through the installed console script alone, via `all`, via `local`, and seen in `list`, `explain` and `doctor` (ready, no install)

---

## Notebook fixtures

Add a failing and a passing `.Notebook` per rule to `fabric-artifacts/`, named by rule ID (`NB-01`, `NB-01-Pass`).

**Progress (2026-12-08)**:
- `tools/deploy_notebook_fixtures.py` holds each fixture's cells in its `FIXTURES` table. It uploads them into the `notebook` folder of `fab-test-working-area` as an `.ipynb`, exports `fabricGitSource`, and commits only an export whose cells match the table. Both halves of each pair stay deployed for the live test.
- The workspace's Git sync writes to `dev` under `fabric-artifacts/<folder>/`. So the fixtures live in `fabric-artifacts/notebook/`, beside the user's `nb-article-publisher-dev` and `nb-verified-backups` once those sync.
- `nb-verified-backups` showed a false NB-02: Fabric writes its parameters cell indented as a whole, and IPython strips that indent before running it. The checks now do the same (`_dedent_as_ipython`).
- The real exports confirm `# PARAMETERS CELL`, `# MAGIC` before magic lines, a `%%sql` cell's `"language": "sparksql"`, and the kernel `synapse_pyspark`.
- Every `%%configure` cell is NB-03, so both NB-01 fixtures also report NB-03. That is a known extra in `tests/test_notebook_fixtures.py`, which may shrink but never grow.
- A Scala export's prefix is still unconfirmed: no rule needs a Scala fixture.

**Requirements**:
- Given a rule's failing fixture, should report that rule and no unrelated error; given its `-Pass` twin, should not report it
- Given a fixture Fabric can hold (all but invalid-format cases), should be real Git-source output synced from `fab-test-working-area`, so the live test can compare it

---

## Service mode

Run the same checks on a deployed notebook via `--workspace` and `WS.Workspace/NAME`.

**Progress (2026-12-08)**:
- `notebook` accepts the `workspace` and `desktop` (`local/NAME`) scopes, takes `--workspace`/`--keep-export`/`--all`/`--interactive`, and is a `SERVICE_ITEM_TYPES` entry whose export asks for `fabricGitSource` by name. The export lands as `<name>.Notebook`, so results pair with the local item by display name.
- The builder passes `--service-export`; an export the reader can't read is a `PARSE` warning, and an error under CI. A local file or rules file that can't be read stays an error.
- 15 tests in `test_notebook_service.py`, 10 hand mutations caught.
- A live run against `fab-test-working-area` exported and checked all 24 notebooks in 86 s.
- The workspace now Git-syncs to the `working-area` branch (ruleset 29044331: no deletion, no force-push), since `dev`'s required checks keep workspace commits off it. Its first commit gave the fixtures real logicalIds and added the user's two notebooks; merged into this branch.
- `tests/test_analyzers_live.py` records all 24 notebooks in both modes; local and service agree, line numbers included.
- The flag defaulted on 2026-12-08 (`FAB_TEST_ENABLE_NOTEBOOK=0` turns it off; the row is deleted at release). `fab-test init` now writes a commented `rules.notebook` block, tested valid once uncommented; `config --show` lists `rules.notebook` by default.

**Requirements**:
- Given a deployed notebook, should export it with getDefinition (`fabricGitSource`) and apply every check, overlay and rule the local run does, pairing with the local item by display name
- Given an export the checker can't read, should report a finding that is a warning locally and an error under CI, never a silent pass
- Given the fixtures in `fab-test-working-area`, should prove local == service per item in `tests/test_analyzers_live.py`, against a recording, run by the live CI workflow
- Given the live run passes, should flip the `notebook` flag default on

---

## Rule review against Fabric's Spark best practices

**Progress (2026-12-09)**: done.
- The catalog holds 16 rules. NB-03 is `info`; NB-08, NB-09, NB-10 and SPK-05 to SPK-08 are new; NB-04 and NB-05 are gone from the catalog, the repo and the workspace.
- Every Learn URL and anchor was checked live, and the Ruff URLs return 200. The report labels Ruff links `Ruff: …`.
- The Python checks split into `_notebook_ast.py` (helpers and cross-cell context), `_notebook_python_checks.py` (NB-06, NB-07, NB-10) and `_notebook_spark_checks.py`.
- All 14 new fixtures are round-tripped through `fab-test-working-area`. Real exports confirm an R cell is `"language": "r"` with no magic line, and `%%html` lands in a Python cell behind `# MAGIC`.
- `_KNOWN_EXTRA` swapped the two NB-01 entries for NB-08 and SPK-07, which can't avoid NB-03: their cells aren't Python.
- The live recording holds 34 notebooks; local and service agree.
- 23 hand mutations, all caught.

Approved 2026-12-09 after a review of every rule against Fabric's Spark best practices series. Each rule must point to a real problem, match a stated best practice, cross-reference Ruff where Ruff has the same check, and link a page that explains it. Learn comes first. NB-06 links Ruff's rule docs, because no Learn page explains eval or exec. Never cite Databricks or Palantir. Every message says what was found, why it matters and the fix.

**Requirements**:
- Given NB-04 (empty Markdown) and NB-05 (MAGIC in Markdown), should be gone from the catalog, the checks, the fixtures and the workspace, since no best practice backs them
- Given code fab-test can't read, should report NB-03 at `info`, never for a `%%configure` cell (NB-01 covers it), and never for an inline install line (NB-09 covers it)
- Given NB-06, should link Ruff's S307 and S102 docs, and every rule that has a Ruff equivalent should name it in a `ruff` field
- Given `gc.collect()` or a collect/toPandas after `agg`, `groupBy`, `limit`, `describe` or `summary`, should not report SPK-01
- Given a bare `@udf` decorator or `spark.udf.register` with a lambda or plain function, should report SPK-03
- Given `schema=`, a positional schema or a `samplingRatio` option, should not report SPK-04; given `spark.read.format("json").load(...)`, should report it
- Given `sc.parallelize`/`textFile` or `sparkContext.<creator>`, should report SPK-02
- Given any inline `variableLibrary.get()` in a condition or branch that isn't a plain assignment, or a property read of a `getLibrary` object in a loop, should report NB-07
- Given a cell magic outside `%%pyspark`, `%%spark`, `%%csharp`, `%%sql`, `%%configure` (and `%%sparkr`, left to SPK-07), should report NB-08: Fabric pipelines support only those
- Given `%pip install`, `%conda install` or `!pip install`, should report NB-09: off by default in pipeline runs, results vary run to run, `!pip` reaches the driver only
- Given a string literal assigned or passed to a password-like name (Ruff S105/S106's pattern, minus names ending `_name`, `_url`, `_id` and similar), should report NB-10
- Given AQE turned off (SPK-05), a CSV, JSON or text write (SPK-06, info), an R cell (SPK-07, once per notebook) or `print()` in a Spark notebook (SPK-08, info), should report each with the Spark best practices section behind it
- Given each new rule, should have a failing and a `-Pass` fixture round-tripped through `fab-test-working-area` and recorded by the live test

---

## Documentation

Document all three callers per vision.md's Definition of Done.

**Progress (2026-12-09)**: done.
- **Rule reference:** `docs/NOTEBOOK-RULES.md` is generated from the catalog (`tools/generate_notebook_rules_doc.py`). It covers every rule with its Ruff overlap and links, how to read a finding, the `rules.notebook` overlay, what isn't checked, the retired NB-04/NB-05, and the fixtures.
- **README:** the command, `-q` output and service mode.
- **QUICK-VALIDATION.md:** a pipeline snippet with its `::error::`/`::warning::` annotations.
- **Skill:**
  - the router;
  - a `NotebookLint` SudoLang block with every rule ID, input, finding shape and exit path in `references/flags.md`;
  - the overlay in `configuration.md`, the results layout in `operations.md`, scopes in `targeting-and-discovery.md`, and modules in `source-files.md`.
- **Packaging:** the packaged skill copy is identical. The version stays `1.10.0b7`, which the skill already names: this ships in that beta.
- **Tests:** 13 in `tests/test_notebook_documentation.py`.
- **Fixes along the way:** configuration.md's metadata table said "Five files" with six listed; it now says seven, with `notebook-rules.json` added.

**Requirements**:
- Given a human, should find usage and the rule reference (including what isn't checked) in README and `docs/`
- Given a pipeline, should copy a workflow snippet that runs `fab-test notebook` and annotates findings
- Given an agent, should find the command, flags, exit codes and rule IDs in the fab-test skill in SudoLang, with the packaged copy identical and the version re-stamped

---

## Quality gates

Whole-repo `ruff check .`, the complexity and module-budget ratchets with ruff installed, the full suite with `--cov-fail-under=80` in CI's two halves, and the environment-dependent tests under `GITHUB_ACTIONS=true CI=true`.

**Progress (2026-12-09)**: done. `ruff check .` (0.16.10) clean; `test_quality_ratchets.py` 42 passed, none skipped. First half (`-n auto -m "not playwright" --cov`) 4,574 passed, 24 skipped; Playwright half (serial, `--cov-append --cov-fail-under=80`) 223 passed, total coverage 90.18%. Under `GITHUB_ACTIONS=true CI=true` one real leak: `test_given_ci_set_to_false_should_not_count_as_ci` cleared only `CI`, so on a GitHub runner `GITHUB_ACTIONS` still made it count as CI; it now clears all three CI variables first. `test_real_promptfoo_validates_the_same_effective_config` failed once under load and passed alone and on the re-run (Data Agent, untouched here). Re-run: 4,574 passed, 0 failed.
