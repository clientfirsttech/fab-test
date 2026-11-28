# Service Mode Parity Epic

**Status**: 🔄 IN PROGRESS 2026-11-28 on `feature/service-mode-parity`. The user asked for this epic to be built while away (2026-11-28), so decisions 1-3 are applied **provisionally** and still await the user's review. All tasks done, AIDD-reviewed (no blocking; 8 should-fix, fixed below), gates passed.
**Goal**: a run against the workspace (`--workspace`, `WS.Workspace/NAME`) applies every check the same run applies to the local folder, or refuses saying which check it can't apply. The skills that plan and review commands require this, so the next gap is caught before it ships.

**Decisions** (proposed 2026-11-23; applied provisionally 2026-11-28, awaiting review):

1. **A silently skipped check is a defect, not a limitation.** When a run mode can't apply a check (a contract, a rules overlay, a paired suite), it says so in the output and the envelope, and fails under CI rather than passing.
2. **Pair a deployed item with its authored file the way a local item pairs**: by logicalId when the export carries `.platform`, else by display name, the way `data-agent` already pairs a deployed agent (`test_service_target_pairs_local_item_by_display_name`).
3. **The skills own the rule; a test enforces it.** `aidd-analyzer-contract` and `aidd-command-grammar` gain the rule and a plan/review step; a parity test (local vs `--workspace` on the same items) is what proves it.

## Overview

WHY: the first live run of `pbir` locally and with `--workspace fab-test-working-area` (Live Integration Per Command epic, 2026-11-23) found `SampleModel-DefaultState` failing its slicer contract locally and passing against the service. `pbir --workspace` never applies a slicer contract: a contract pairs with a report by its `.platform` logicalId, and `_service_export.py` doesn't write one, so nothing pairs and nothing says so. The docstring in `_slicer_contract_run.py` records this as intended (`--contract` is "meant for a single report target"). A person who wrote a contract and runs against the workspace gets a green result for a report that breaks it.

The skills that plan and review commands didn't catch it. `aidd-analyzer-contract`'s Proof section verifies a run "alone, via `all`, and via `local`", never via `--workspace`, and asks for no live test. `aidd-command-grammar` says how an authored file pairs with a local item, not with a deployed one. `aidd-review` doesn't ask whether every mode applies the same checks.

Known instance of the same class to check while here: `rdl`'s settings and rule overlays, `pql_test` contracts (ODCS), and `data-agent` suites under `--workspace`.

---

## What getDefinition Returns

**Requirements**:
- Given a deployed report, should record whether Fabric's `getDefinition` returns a `.platform` part (with `logicalId`) for Report, SemanticModel, PaginatedReport and DataAgent. This decides between decision 2's two pairings.

**Done 2026-11-28.** Exporting `SampleModel-DefaultState` from `fab-test-working-area` (Git-connected, local logicalId `b3cba6e7-…`) returns a `.platform` part whose `metadata.displayName` is right but whose `config.logicalId` is `00000000-0000-0000-0000-000000000000`. So the logicalId can't pair a deployed item; display name is the pairing (decision 2's second branch). Only Report was probed: SemanticModel and PaginatedReport have no authored file that pairs today, and `data-agent` already pairs by display name.

## Contracts Pair Under --workspace

**Requirements**:
- Given `pbir --workspace` and a contract in `fab-tests/pbir/` for a deployed report, should apply the contract and report its findings exactly as the local run does.
- Given a deployed report no contract pairs with, should run as today.
- Given a contract that names a report the workspace doesn't have, should say so once (the local run's behaviour).
- Given the live analyzer test, should remove `pbir: SampleModel-DefaultState` from `_KNOWN_GAPS` in `tests/test_analyzers_live.py`; the agreement test fails until it does.

**Done 2026-11-28.** `report_logical_id` treats the zeroed ID as none; such a report pairs with the contract whose local report (under `--artifact-dir`/`fab-tests/`, never `--output-dir`'s exports) has the same display name, case-folded. A contract that no report used in a whole run is named once (`⚠ … paired with no report in this run`), in both modes; a run narrowed by `--artifact`, a target or `--contract` stays quiet. `_KNOWN_GAPS` is empty and `pbir.json`'s service recording now holds the contract failure the local run already had (live: 3 passed).

## No Silent Skips

**Requirements**:
- Given any analyzer run where an authored file or overlay exists but can't apply in this mode, should name it in the output and the envelope, and exit non-zero under `CI`.

**Done 2026-11-28.** Audit: rule overlays come from `fab-test.yml` and apply identically in every mode; `data-agent` suites pair by display name already; pql-test ODCS contracts aren't exposed (ODCS epic). The one case left is a deployed report whose name matches two local reports with contracts: it gets a `CONTRACT.unapplied` finding (warning; error under `CI`/`GITHUB_ACTIONS`/`TF_BUILD`, so exit 1), unless the tool itself never ran.

## aidd-analyzer-contract: Mode Parity

**Requirements**:
- Given a plan for an analyzer that supports `--workspace`, should list, for every check and authored file, how it applies in each mode (local, `local/NAME`, `WS.Workspace/NAME`, `--workspace`).
- Given its Proof section, should require the run through the real CLI with `--workspace`, not only alone, `all` and `local`, and a live integration test (`tests/test_analyzers_live.py` or a `*_live.py` file run by a `fabric-demo` workflow) comparing local and service findings.
- Given `/analyzer-contract review`, should flag a check, overlay or pairing that only one mode applies.

**Done 2026-11-28.** A `Modes` constraint group, the `--workspace` run and a live comparison test in Proof, the per-mode line in `addAnalyzer` step 3, a review rule, and a checklist row pointing at `_KNOWN_GAPS`.

## aidd-command-grammar: Pairing A Deployed Target

**Requirements**:
- Given its Files section, should say how an authored file pairs with a deployed item (decision 2), not only with a local folder.
- Given `/command-grammar review` of a run that reads authored files, should ask what happens to each under `--workspace`.

**Done 2026-11-28.** Files says a deployed item pairs by display name through the local item; `reviewCommand` asks what happens to each authored file under `--workspace` and which live test shows it.

## aidd-review: Mode Question

**Requirements**:
- Given a diff touching an analyzer or its authored files, should ask whether each run mode applies the change, and whether a live test shows it.

**Done 2026-11-28.** A Criteria line: each run mode, and a live test; a silent skip in one mode is blocking.

## Quality gates

Whole-repo `ruff check .`, the complexity and module-budget ratchets, the full suite with `--cov-fail-under=80` in CI's two halves, the environment-dependent tests with `GITHUB_ACTIONS=true CI=true`, and `tests/test_analyzers_live.py` with `FAB_TEST_LIVE_WORKSPACE` set.

**Done 2026-11-28.** ruff clean; complexity and module-budget ratchets pass; fast half 3889 passed / 21 skipped, playwright half 223 passed, coverage 91.17%; CI-env run 3888 passed, 1 failed: `test_data_agent_wrapper.py::test_real_console_script_output_modes_and_service_mode`, a timeout test outside this diff that passes alone (the machine was also running a mutation measurement); `test_analyzers_live.py -k pbir` 3 passed, before and after the review fixes; dependency audit clean (reviewer).

## Review (2026-11-28)

An independent AIDD review found no blocking issue and these should-fix items, all fixed:

1. The header and report page said "no local report … has a *.odcs.yaml" while the envelope said one couldn't apply: `contract_line`/`unpaired_reason` now take the unapplied reason (`not applied: …`), so the page states it too.
2. `count_line` hid a `CONTRACT.unapplied` finding on an unpaired report; it now counts contract findings whenever there are any.
3. The advice "pass --contract FILE" would apply one contract to every deployed report in a `--workspace` run; it now says to give the reports different display names, or to test the one alone with `WORKSPACE.Workspace/NAME` and `--contract FILE`.
4. A name shared by a local report with a contract and one without (dev/prod copies) silently got the contract; pairing now counts every local report of the name, and two different logicalIds are ambiguous (`unapplied`). One report found twice (same logicalId, e.g. a worktree copy) still pairs.
5. `--contract-unapplied` had no test through the builder or `main()`; both added.
6. `init`/`lint` on a service export said to save the report from Desktop; they now say it's a service export and to run on the local report (`is_service_export`).
7. `CI=false` counted as CI; `false`, `0`, `no` and empty are now off.
8. Module budgets: `invoke_pbir_inspector.py` grew 704 → 711 (soft 400, hard 800) for the `--contract-unapplied` flag and its three lines in `run_inspector`; `tests/test_invoke_pbir_inspector_run.py` 654 → 729 (soft 500, hard 900) for the wrapper's unapplied cases. Both stay under their hard budgets; the wrapper's flag belongs beside its siblings.

Nits taken: the help text and epilog say how a deployed report pairs; the unused-contract notice says what to check; the analyzer-contract skill says only Report was probed; the test banner names the behaviour, not the epic; the `--contract` narrowing case is tested. Not taken: a test of the `--output-dir` exclusion (an export's zeroed logicalId already keeps it out of pairing), and putting the unused-contract notice in the `--format json` payload (it goes to stderr like the run's other warnings; worth deciding with the user).
