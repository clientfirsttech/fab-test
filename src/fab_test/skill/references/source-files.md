# Source Files

| File | Purpose |
|------|---------|
| `scripts/fab_test.py` | CLI entry point — argument parser, artifact discovery, subprocess dispatch |
| `scripts/fab_test_registry.py` | Analyzer registry tables, scopes, and artifact discovery |
| `scripts/_run_targets.py` | Target resolution for a run: workspace and `WS.Workspace/NAME` targets, `--from-workspace` reports, and the target recorded in `run.json` |
| `scripts/_readiness.py` | Tool resolution and readiness: `resolve_tool`, `preflight_error`, `check_readiness` (what `doctor`, `explain` and every run consult) |
| `scripts/_slicer_contract.py` | Reads a slicer contract (ODCS `engine: fab-test` rules), reporting every mistake by JSON path; `dax_literal` |
| `scripts/_slicer_calendar.py` | Resolves calendar-driven expected values from `--as-of` and the contract's `fabTestCalendar`; nothing is evaluated |
| `scripts/_slicer_rules.py` | Compiles slicer expectations into page-scoped PBIR Inspector JSON Logic rules |
| `scripts/_slicer_contract_run.py` | `--contract`/`--as-of`, the exit-2 prepare step, and pairing a report with its contract by logicalId |
| `scripts/_slicer_contract_init.py` | `fab-test pbir contract init`: questions as data, `--answers`, create-or-append |
| `scripts/_slicer_contract_lint.py` | `fab-test pbir contract lint`: pairs each contract with its report, then fab-test's read and `pql-test contract lint` |
| `scripts/_slicer_init_output.py` | The input and output flags `init` and `lint` share with the run, and their printing |
| `scripts/_pbir_slicers.py` | Reads a PBIR report's slicers and decodes what each opens with |
| `scripts/_command_builders.py` | Per-analyzer command builders (`build_<name>_command`, `_COMMAND_BUILDERS`, `build_command`) and the rule-overlay path resolvers |
| `scripts/invoke_tabular_editor_bpa.py` | BPA subprocess wrapper |
| `scripts/invoke_pbir_inspector.py` | PBIR Inspector subprocess wrapper |
| `scripts/invoke_pql_test.py` | pql-test subprocess wrapper (venv-aware lookup, native JSON parsing) |
| `scripts/invoke_pqlint.py` | pqlint subprocess wrapper |
| `scripts/invoke_rdl_lint.py` | `rdl` CLI wrapper — envelope, `attach_report`, malformed-file handling; the pure rule logic lives in `_rdl_lint.py` |
| `scripts/_rdl_lint.py` | `rdl`'s rule engine — namespace-agnostic XML parsing, the catalog loader and its validation, the `CHECKS` dispatch table, `run_checks`, the `test_results` builder |
| `scripts/_rdl_checks_query.py`, `scripts/_rdl_checks_report.py`, `scripts/_rdl_common.py` | `rdl`'s check functions by family (schema/data source/query; parameters/layout/subreports/accessibility) and the helpers they share |
| `scripts/invoke_notebook.py` | `notebook` CLI wrapper: envelope, cell and file-line locations, `PARSE`/`RULES` failures; the checks live in `_notebook_*.py` |
| `scripts/_notebook_source.py`, `scripts/_notebook_catalog.py`, `scripts/_notebook_lint.py` | `notebook`'s reader (Git-source and `.ipynb`), its catalog loader and `rules.notebook` overlay, and `analyze` |
| `scripts/_notebook_checks.py`, `scripts/_notebook_python_checks.py`, `scripts/_notebook_spark_checks.py`, `scripts/_notebook_ast.py`, `scripts/_notebook_applicability.py` | `notebook`'s checks: the cell loop (NB-01–NB-03, NB-08, NB-09, SPK-07), parsed Python (NB-06, NB-07, NB-10), Spark (the other SPK- rules), their shared AST helpers, and each rule's pass/skip status |
| `scripts/invoke_playwright.py` | Playwright validation wrapper |
| `scripts/_playwright_changed.py` | `playwright --changed-since`: the deployed reports a Git change touches |
| `scripts/invoke_playwright_dependencies.py` | Semantic-model dependency discovery wrapper |
| `scripts/playwright_validation/config.py` | `.env` / environment configuration loader |
| `scripts/playwright_validation/test_cases.py` | Report × page × bookmark case expansion |
| `scripts/playwright_validation/embed_config.py` | Power BI JavaScript embed config builder |
| `scripts/playwright_validation/power_bi_api.py` | Power BI REST API token helpers |
| `scripts/playwright_validation/fabric_service_client.py` | Azure Identity service client for Fabric/Power BI REST APIs |
| `scripts/playwright_validation/resolver.py` | Environment/workspace/report resolution |
| `scripts/playwright_validation/render_spec.py` | pytest-playwright spec that embeds reports (ships in the package; `tests/test_playwright_visual.py` holds its unit tests) |
| `scripts/playwright_validation/execution_config.py` | Optional execution YAML: selector (`--playwright-config` > `PLAYWRIGHT_CONFIG_PATH` > `playwright_config`), validation, and the shared `--playwright-config`/`--workers`/`--headed`/`--slow-mo` flags |
| `scripts/playwright_validation/execution_runtime.py` | Credential-safe preparation: service credentials, worker precedence, launch overrides, native-report placement, redaction, and the unexecuted-case check |
| `scripts/playwright_validation/execution_plugin.py` | pytest plugin loaded only for a selected YAML or a visibility override; registers fixtures after pytest-playwright so Azure/launch settings take effect |
| `scripts/_analyzer_envelope.py` | Shared envelope schema builder |
