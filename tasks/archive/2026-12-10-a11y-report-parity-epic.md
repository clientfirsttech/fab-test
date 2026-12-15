# A11y Report Parity Epic

**Status**: ✅ COMPLETE (implemented 2026-12-08; confirmed complete by the user 2026-12-10)

**Archived 2026-12-10** at the user's request. No open items.
**Goal**: `fab-test a11y --report` reads like every other analyzer's report, and the contract stops the next analyzer from drifting the same way.

## Overview

A person opening an a11y report gets the older findings-only table: no Status column, no All/Errors/Warnings/Passed filter, no search or sort, no run time, and "No findings." on a clean run with no sign of what was checked. Every other analyzer gives the full list. Its Rule column holds a per-instance id (`4ef1c6d50103a322676b-alt-missing`) rather than a rule, visuals show as hex ids, and pbir-a11y's own fix text is thrown away. Every report's title names the envelope's internal analyzer (`fab-test pbir_a11y`, `fab-test tabular_editor_bpa`) instead of the command a person typed. The analyzer contract already asks for a stable rule ID and `started_at` but marks `test_results` optional and enforces none of it, which is how a11y slipped through.

---

## Report Titles Name the Command

Each report's `<h1>` and `<title>` name the command a person types, not the envelope's analyzer field.

**Requirements**:
- Given an envelope whose analyzer is `pbir_a11y`, `tabular_editor_bpa`, `pbir_inspector`, `pql_test`, `pqlint` or `data_agent`, should title the report `fab-test a11y`, `bpa`, `pbir`, `pql-test`, `pql-lint` or `data-agent`
- Given an analyzer name with no command mapping, should title it with the name unchanged
- Given any envelope, should leave the envelope's own `analyzer` field unchanged, since telemetry and annotations read it

---

## A11y Findings Read Like Rules

Each a11y finding's rule is its pbir-a11y category, its object names the visual readably, and its message says how to fix it.

**Requirements**:
- Given an issue id prefixed with its page or visual id, or one embedding a value (`noncontrast-#41A4FF`), should report the issue's category as the rule and keep the original id as `issue_id`
- Given a visual whose displayName is only its id, should name it by type and id (`tableEx 7dd92b68…`); given a real title, should use the title
- Given an issue with `fix` text, should end the message with it, and keep `why` as an additive key
- Given an `info` issue, should keep severity `info` and never count it as an error

---

## A11y Full Results List

The a11y envelope carries `test_results` and `started_at`, so the shared renderer gives it the full filterable list and the run time.

**Requirements**:
- Given a clean run, should list one `pass` row per pbir-a11y category instead of "No findings."
- Given issues, should list one row per issue, with status `error` for a fail and `warning` for a warn or an info, and a `pass` row only for categories with none
- Given pbir-a11y's own `pass` counts are always 0, should derive a pass from "no issues in this category", never from those counts
- Given native output naming a category fab-test has not seen, should still give it a row
- Given a tool error (exit 2) or a run that never produced output, should write no `pass` rows

---

## Contract Requires the Full List

`aidd-analyzer-contract` requires `test_results` and `started_at`, and a parity test fails a wrapper that never wires either.

**Requirements**:
- Given a wrapper that never writes `test_results` into its envelope or never takes `started_at` from its clock, should fail the parity test unless that wrapper is listed in its known gaps
- Given pbir's page also had no run time, should keep pbir's `started_at` too
- Given a known-gap entry that has since been fixed, should fail until it is removed
- Given known-gaps.md, should list exactly the gaps the test ratchets, and drop the stale pbir `attach_report` entry

---

## Documentation

People, pipelines and agents see the a11y report's new shape and the command-named titles.

**Requirements**:
- Given the fab-test skill's reports reference, should say a11y lists every category and how its rows are derived, in both the authored and packaged copies
- Given the version and changelog, should record the change in the next unpublished beta

---

## Quality gates

Whole-repo ruff, complexity and module-budget ratchets, coverage floor, CI-env run, and every `render_report` caller exercised through the real CLI.

**Requirements**:
- Given `render_report` serves every analyzer, should run `a11y`, `bpa`, `pbir`, `rdl` and `pql-test` with `--report` and open each title and table
