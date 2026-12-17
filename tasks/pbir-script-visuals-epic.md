# PBIR R and Python Visuals Epic

**Status**: 🔄 IN PROGRESS on `feature/pbir-script-visuals`: rules, fixture, recordings and docs done 2026-12-16; quality gates last
**Goal**: `fab-test pbir` names every R and Python visual in a report, so teams replace them before Microsoft retires them in May 2027.

## Overview

Report owners need to find these visuals before their readers do: in May 2027 R and Python visuals [stop working in the Power BI service](https://learn.microsoft.com/power-bi/create-reports/script-visuals-overview#retirement-of-r-and-python-visuals), including in reports already published, and nothing converts them automatically. They have already rendered blank in "Embed for your customers" and Publish to web [since May 2026](https://learn.microsoft.com/power-bi/fundamentals/desktop-latest-update-archive#november-2025-update). Microsoft's advice is to search PBIP files for two `visualType` values, `pythonVisual` and `scriptVisual` (R); no packaged rule does that today. Two more rules in `pbi-inspector-custom-rules.json` do, and every `fab-test pbir` run, local or `--workspace`, picks them up with no new flag. Python and R scripts in Power Query are not affected by the retirement and are out of scope.

**Probed 2026-12-16** through `fab-test pbir --rules-path` on copies of `ThinReport`: a page-level rule named a `pythonVisual` on one page and a hidden `scriptVisual` on the other, one warning per page, and passed the unedited report. The visuals were made by editing `visualType`, not saved by Desktop.

```json
[{"map": [{"filter": [{"part": "Visuals"},
                      {"in": [{"var": "visual.visualType"}, ["pythonVisual", "scriptVisual"]]}]},
          {"var": "name"}]},
 {}, []]
```

## Decisions

Decided by the user 2026-12-16.

1. **Severity: `error` from the start.** Teams should replace the visuals now. One that needs time sets `rules.pbir.severity` to `warning` for the two IDs.
2. **Two rules, `NO_PYTHON_VISUALS` and `NO_R_VISUALS`**, so each language can be tuned or disabled on its own.
3. **R-powered custom visuals: documented gap, not checked.** They retire too, but their `visualType` is the custom visual's own ID, which doesn't say it uses R. Only privately uploaded visuals keep their files in the report's `CustomVisuals/` folder; AppSource and organizational visuals leave just the ID.

---

## Script visual rules

Add both rules to the packaged ruleset, test first.

**Requirements**:
- Given a report with a `pythonVisual` and a `scriptVisual` on different pages, should report one finding per rule and page, naming exactly those visuals
- Given a script visual that is hidden, should still name it, since a bookmark can show it
- Given a report with no script visuals, including one with an AppSource custom visual (`ThinReport`), should pass
- Given a finding, should say in the rule's name, the only rule text a finding shows, that the visual stops working in the service in May 2027, and in its description what can replace it: a built-in visual, a custom visual that doesn't use R, or a Fabric notebook
- Given the live test, should run the packaged rules with no `--rules-path`, proving a plain `fab-test pbir` runs both rules
- Given Live CI, should list the new `*_live.py` file beside `tests/test_pbir_filter_pane_rules_live.py`, so it runs where .NET 10 is set up

---

## Desktop-saved fixture

Confirm the rules against a file Power BI Desktop wrote: `R and Python Visuals.Report`, saved by the user 2026-12-16.

**Requirements**:
- Given a report saved by Desktop with one visual of each kind, should name both, confirming the `visualType` values and their place in `visual.json`
- Given that report committed under `fabric-artifacts/` and synced to `fab-test-working-area`, should report the same visuals with `--workspace` as locally

---

## Recordings and documentation

Bring recorded results and docs in line with the new rule.

**Requirements**:
- Given a new rule adds a result to every report, should re-record `pbir.json` and `a11y.json` in `tests/fixtures/analyzers-live/` and find no difference except the new fixture's entries
- Given a project with its own copy of `pbi-inspector-custom-rules.json`, should say in CHANGELOG that the copy replaces the packaged rules, so both rules must be added to it
- Given the fab-test skill's configuration reference, should say that a pass does not rule out R-powered custom visuals, and keep both skill copies identical
- Given `1.10.0b9` is already published when this ships, should bump the prerelease version

---

## Quality gates

Always last; nothing follows it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, and the coverage floor on the full suite, run as CI runs them (vision.md, Definition of Done)
- Given the installed console script, should run `fab-test pbir` on the Desktop-saved fixture and on `ThinReport` and see the same visuals named as the tests assert
