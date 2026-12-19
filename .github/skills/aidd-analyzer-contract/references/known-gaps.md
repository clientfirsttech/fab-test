# Known contract deviations

Existing analyzers that break the contract, surveyed 2026-09-26. These are
backlog, not precedent: don't copy them into a new analyzer. Remove an entry
when it's fixed.

- **a11y**: missing from `artifact_analyzers.Report.static`,
  `_LOCAL_ANALYZERS`, the conftest marker maps, and has no `release_source`.
- **pqlint**: no `attach_report`, `test_results` or `started_at`, so no report; writes a non-standard
  `"timeout"` status; missing from `artifact_analyzers.SemanticModel.static`.
- **prompt_lint**: in `analyzers.json` but not `ANALYZER_REGISTRY`, so no
  subcommand; no `attach_report`, `--verbose`, or JSON-mode logging; findings
  carry no severity; records a `native.json` it never writes.
- **playwright**: dynamic, but its telemetry lands in `fabric_static_analysis`.
- **Envelope `analyzer` field vs registry key**: `pbir_a11y`/`a11y`,
  `pbir_inspector`/`pbir`, `tabular_editor_bpa`/`bpa`, `pqlint`/`pql_lint`. This
  is the name telemetry and annotations show; a report's title maps it to the
  command (`_report_html._COMMAND_NAMES`).
- **All wrappers**: `native_output_path` resolves from the working directory, not
  beside `--output-path`, so `--output-dir` doesn't move `native.*` (only bpa
  takes `--native-output-path`).
- **Rule wording** (2026-12-18): `notebook-rules.json` and `rdl-rules.json` predate
  the Rules constraints. Most names state the passing state ("Python cells parse",
  "No unused datasets"), and neither catalog has wording tests yet.
- **dependencies**: no `analyzers.json` entry, no pytest marker, and no
  `test_results` or `started_at`.

Registration parity (`_COMMAND_BUILDERS`, the subparsers, `analyzers.json`,
`_LOCAL_ANALYZERS`, `_TOOL_DISPLAY_NAMES`, the marker maps) is checked against
`ANALYZER_REGISTRY` by `tests/test_analyzer_contract_parity.py`. Its
`_KNOWN_GAPS` must match the registration entries above: fixing one fails the
test until it's removed there too.
