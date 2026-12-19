---
name: aidd-analyzer-contract
description: Minimum requirements every fab-test analyzer subcommand and invoke_*.py wrapper must meet so the facade stays one contract. Use when planning, adding, reviewing, or changing an analyzer, its wrapper, its registration, or a rule in its catalog.
---

# Analyzer Contract

fab-test's value is one contract across every tool it wraps (vision.md). That
contract is spread over roughly twenty registration points, and most of them are
not checked against each other: an analyzer can pass its own tests and still
produce no HTML report, send the wrong telemetry type, or be missing from
`fab-test local`. This skill is the list of what "behaves like the other
checks" means, so parity is planned up front instead of found in review.

Its scope is the run (`fab-test <analyzer> [TARGET]`). Commands that author
the files a run reads (`fab-test <analyzer> <noun> init|lint`) follow
`aidd-command-grammar`.

import references/checklist.md
import references/known-gaps.md

## Contract

Finding {
  rule: String          // stable rule ID, e.g. "DS-02"; never a per-instance id (a tool's
                        // id carrying a page, visual or value): keep that as an additive key
  severity: "error" | "warning" | "info"   // missing or unknown counts as error
  object: String        // the offending item's name, or its path when unnamed
  message: String       // what is wrong and how to fix it: the flag, key, or edit
}

Envelope {
  ...ENVELOPE_REQUIRED_KEYS   // _analyzer_envelope.py, via build_envelope(EnvelopeIdentity)
  status: "passed" | "warning" | "failed" | "error" | "skipped"
  findings: Finding[]
  test_results              // every rule or test evaluated, passes included: rule shape
                            // (rule/severity/object/message/status pass|error|warning|skip)
                            // or test shape (suite_name/test_name/passed/expected/actual)
  duration_ms, started_at   // from Timer; keep started_at, don't discard it
  native_output_path?       // only if native.<ext> was actually written
}

Constraints {
  // Output — what every caller reads
  Write the envelope to <output_dir>/<registry key>/<artifact stem>/envelope.json with write_envelope
  The <artifact stem> is results_stem(artifact) from _results_stem.py, never artifact.stem: two artifacts that share a stem get a suffixed folder, and every builder, reader, name in telemetry or a PR comment, and summary row must agree on it
  (the run fails for any reason) => still write an error envelope before exiting 1
  Exit 0 for pass or warnings only; exit 1 for any error finding or tool failure
  (a wrapper-level threshold like --fail-on) => express it as finding severity, since
    _artifact_exit_code decides from findings, not from the wrapper's exit code
  Call attach_report(envelope, output_path) before write_envelope, so --report/--open-report work
  The report is render_report's, never the wrapper's own HTML: it shows test_results as the full list (status filter, search, sort) and started_at as the run time, so a wrapper missing either renders a page unlike every other analyzer's
  (the tool reports only violations) => derive the passes from what it says it checked (BPA's rules, rdl's catalog, pbir-a11y's categories), never claim a pass for something it did not check, and list nothing as checked after a tool error
  (a failed check below the error line: warn, info, low severity) => status "warning", as BPA's rows do
  (ANALYZER_OUTPUT_MODE=json) => log() goes to stderr; stdout stays pure JSON
  Honor ANALYZER_VERBOSITY and --verbose; verbosity never changes files on disk
  (ANALYZER_VERBOSITY=summary) => print nothing to stdout on a passing run: `-q` prints its one line per artifact from the envelope, so any banner, path, or result line the wrapper adds is a token the caller pays for twice
  (default verbosity) => name each fact once: the envelope and native paths in the banner or after the run, never both; the rules and tool paths only at verbose, since they are the same for every artifact and already in the envelope
  (the wrapper explains a failure) => write it to stderr, and write an envelope whenever findings exist: `-q` hides stderr when findings account for the exit code and shows it when they do not
  Never write credentials to stdout, the envelope, the manifest, or telemetry

  // Identity — one name everywhere
  The registry key, the results folder, and the envelope's analyzer field agree
  Telemetry artifact_type is the Fabric type name (Report, PaginatedReport), not a file suffix
  (analyzer is dynamic) => route it to fabric_dynamic_analysis in _telemetry_table

  // Rules — how a rule in a catalog fab-test writes reads (metadata/rules/*.json); a tool's own catalog, such as BPA's or PBIR Inspector's, keeps its wording
  A rule's name is an instruction that starts with Disallow, Require or Enforce (ESLint's convention), never the passing state: "Require a lockfile", not "A lockfile exists", which reads as a pass on a failing row
  A rule's description says why first, what goes wrong without the practice, then the fix, as Tabular Editor's BPA rules do: "Without a committed lockfile, two installs of the same commit can resolve different packages. Commit the lockfile."
  Ground the why in a page the rule cites in source_urls, Microsoft Learn first, checked live; never invent a consequence
  No rule's name, description or source link, and no rule reference page, names AIDD or another part of fab-test's own process: a reader needn't know how fab-test is built
  (rewording a shipped rule) => keep its id, so overlays and telemetry still match; change name and description only
  (the catalog has wording tests, as fabric-app-rules.json does in tests/test_fabric_app_documentation.py) => keep them passing; (it has none) => a new or reworded rule still follows these constraints, and the rest stay a known gap (references/known-gaps.md) until that catalog is reworded as a whole

  // Reach — discoverable like its siblings
  Register in ANALYZER_REGISTRY, ANALYZER_SCOPES, _COMMAND_BUILDERS, the parser, and analyzers.json
  (static and needs no service) => add to artifact_analyzers.<Type>.static and _LOCAL_ANALYZERS
  (should run by default) => add to fab_test_all
  (has rules) => rules.<name> overlay in _config.py, fab-test.schema.json, and _rule_overlay.py
  (wraps an external tool) => tool_install with release_source, a THIRD-PARTY.md row,
    _WRAPPED_TOOLS, and doctor readiness via requires_runtime/requires_platform
  (in-house, pure Python) => doctor reports it ready with no install step

  // Modes — the same checks wherever it runs (Service Mode Parity)
  (supports --workspace or WS.Workspace/NAME) => every check, rules overlay and authored file applies in each mode: the local folder, local/NAME, WS.Workspace/NAME and --workspace
  An export carries no stable identity (getDefinition zeroed a Report's .platform logicalId, probed 2026-11-28; probe other types before relying on theirs), so an authored file pairs with a deployed item by display name, through the local item that records the identity
  (a check or authored file can't apply in a mode) => a finding naming it, a warning that is an error under CI; never a silent pass

  // Proof
  Add a pytest marker in pytest.ini and in conftest's _ANALYZER_MARKERS/_MARKER_SUFFIX
  (the change grows a file at its test_module_budget ceiling) => split on the module's seam
    or record the growth in its exemption; never let the suite fail on it
  Run the analyzer alone, via `all`, via `local`, and (supports it) with `--workspace`, through the installed console script
  (supports --workspace) => a live test compares local and service findings item by item: tests/test_analyzers_live.py, or a *_live.py a fabric-demo workflow runs
  Document all three callers with the `document` skill before the epic is done
}

## Process

addAnalyzer(name) {
  1. Read references/checklist.md and list every touch point this analyzer needs
  2. Read references/known-gaps.md; do not copy a sibling's known deviation
  3. Write the requirements into the epic as Given/should lines (one per contract
     group above that applies), including the module-budget plan and, for every
     check and authored file, how it applies in each mode
  4. TDD the wrapper first (aidd-tdd), then registration, then aggregate wiring
  5. Verify through the real CLI: `fab-test <name>`, `all`, `local`, `list`,
     `explain`, `doctor`, `--report`, `--open-report`, `--output-format json`,
     `--telemetry --dry-run`
  6. Close with the vision's Definition of Done: ruff, document, skill sync
}

addRule(catalog, rule) {
  1. Write the rule into its epic as Given/should lines, its name and description
     already in the form the Rules constraints above give
  2. Find the page that explains why (Microsoft Learn first) and check it live
  3. TDD the check (aidd-tdd): a failing case, then the check, then a near miss that passes
  4. Regenerate the catalog's reference page, if it has one, and update the CHANGELOG
  (rewording or changing an existing rule) => the same steps; keep its id
}

reviewAnalyzer(diff) {
  Check the diff against every Constraint above |> report each unmet one with its checklist row
  (a check, overlay or pairing that only one mode applies, or that no live test runs in both) => a finding
}

Commands {
  /analyzer-contract plan [name] — produce the touch-point list and epic requirements for a new analyzer
  /analyzer-contract review [name] — check an existing analyzer against the contract
  /analyzer-contract rule [catalog] [id] — plan a new rule, or reword an existing one, in the Rules form
}
