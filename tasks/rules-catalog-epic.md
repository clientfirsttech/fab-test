# Rules Catalog Epic

**Status**: ✅ IMPLEMENTED on `feature/rules-catalog`; all six decisions approved 2026-12-17; all tasks done, AIDD-reviewed 2026-12-17 (no blocking, four should-fix fixed); quality gates passed 2026-12-17
**Goal**: `fab-test rules` lists every rule fab-test checks, for every artifact type, as this project's config leaves them, in the console or as a page that can be searched and filtered.

## Overview

fab-test ships 144 rules in four catalogs: 72 for semantic models (`BPARules.json`), 21 for reports (`pbi-inspector-custom-rules.json`), 35 for paginated reports (`rdl-rules.json`) and 16 for notebooks (`notebook-rules.json`). To see them today, a person opens the JSON files or the RDL and notebook docs, and none of these shows what the project's config changes: `rules.<analyzer>.disable`, `.severity` and `.extend`, which `_rule_overlay.py` applies at run time. A rule turned off in `pyproject.toml` still looks active in the JSON file.

`fab-test rules` reads the same catalogs and applies the same overlays a run would. It runs no check and reads no artifact. Only the a11y rows need a tool: they come from the installed pbir-a11y, and the rest of the list prints without it.

```
fab-test rules                        # every enabled rule, every analyzer, in the console
fab-test rules rdl                    # one analyzer
fab-test rules --search visual        # ID, name or description contains "visual"
fab-test rules --severity error       # only errors
fab-test rules --all                  # disabled and planned rules too
fab-test rules --format json          # for scripts
fab-test rules --open-report          # write rules.html under --output-dir, then open it
```

The positional analyzer has the same form as `fab-test explain bpa` and `fab-test help bpa`. `rules` is a read-only reference command like `list` and `explain`, not an authoring command, so the `<analyzer> <noun> <verb>` grammar doesn't apply (`aidd-command-grammar`).

### Columns

| Column | Source | Console |
|--------|--------|---------|
| Analyzer | `bpa`, `pbir`, `a11y`, `rdl`, `notebook` | ✓ |
| Artifact type | Semantic model, Report, Paginated report, Notebook | |
| ID | rule ID (`NO_R_VISUALS`, `ACC-01`, `NB-08`) | ✓ |
| Name | rule name | ✓ (wrapped, never cut) |
| Category | BPA's `Category`; empty elsewhere | |
| Severity | after config, with the packaged value when config changed it: `error (was warning)` | ✓ |
| State | On, Off (config), Off (packaged), Planned (RDL and notebook `status`) | ✓ |
| Origin | Packaged, or the path of the `extend` file it came from | |
| Description | rule description | |
| Learn more | `source_urls` (RDL, notebook) | |

The console table uses `_table_style.py` like every other fab-test table: `TABLE_FORMAT`, `table_padding` to fit the terminal, and `wrap` for Name, as `findings_table` does. The console prints a count line first ("144 rules: 128 on, 12 off, 4 planned") and the config file it read, so a reader knows which settings it applied.

The page reuses `_filterable_table`, so search and column sort work as they do in every report. Its filter buttons are All, Errors, Warnings, Info and Off. Today's buttons are fixed to Errors, Warnings and Passed, so the table takes the filter set as an argument.

## Decisions

Approved by the user 2026-12-17; decision 2 after the a11y probe the same day.

1. **Show rules as this project's config leaves them.** Packaged values show only where config changed them, as `(was …)`. A bad overlay, such as an unknown rule ID, exits 2 with the same message a run prints, since a run would fail the same way.
2. **a11y: ask pbir-a11y at run time.** When the tool is installed, `fab-test rules` runs `pbir-a11y explain` for the category names and `explain <category>` for each summary and WCAG reference, and lists them with Severity "per finding" and State On. When it isn't installed, or its output can't be read, it prints one line pointing to `fab-test doctor` and the tool's link, and still exits 0. Requested `explain --json` upstream ([Juls-BI/pbir-a11y#3](https://github.com/Juls-BI/pbir-a11y/issues/3)); switch to it once a pinned release has it.
3. **Test-based analyzers are out of scope.** playwright, pql-test and data-agent run tests the user writes, so there is nothing packaged to list.
4. **Console shows enabled rules by default; `--all` adds Off and Planned.** The page always contains every rule, starting on All, with Off as one of the filter buttons.
5. **`rules.html` goes under `--output-dir`** (`fab-test-results/` by default), beside run results, so a CI job can upload it the same way. `--open-report` writes and opens it; `--report` writes it without opening.
6. **Exit 0 whenever the list prints**, even if it's empty after filters.

---

## a11y probe

✅ Done 2026-12-17: read the source of the pinned release, `v0.6.0`, downloaded from `install_url`. The local clone in `~/Git/pbir-a11y` is at `v0.4.0` and wasn't used.

**Result**: pbir-a11y can list its checks without a report, but only as plain text.
- `pbir-a11y explain` with no argument prints the 11 category names: contrast, colourblind, altText, clutter, pageTitles, visualTitles, axisTitles, fontScaling, tabOrder, targetSize, customVisuals.
- `pbir-a11y explain <category>` prints a one-paragraph summary and, for 8 of them, the WCAG criteria (e.g. `WCAG 1.4.3, 1.4.11`).
- Both read a static table in `src/commands/explain.ts` (`RULE_DOCS`), not the rules engine. There is no `--json`.
- A category has no fixed severity: each issue carries its own (fail or warn), and `--fail-on` decides what fails. Nothing in fab-test's config turns a category off.
- The lists in the tool don't quite agree: `explain` lists `colourblind`, which `check --category` doesn't accept; the engine's `Category` type has `other` and no `customVisuals`.

So listing a11y means running Node and parsing text: one call for the names, then one per category for its summary (12 Node starts).

**Requirements**:
- Given the pinned pbir-a11y, should record whether it lists its categories without a report, and how ✅
- Given the answer, should update decision 2 with the evidence ✅

---

## a11y categories

✅ Done 2026-12-17: `a11y_rules()` in `_a11y_rules.py`, 13 tests in `tests/test_a11y_rules.py` against output recorded from v0.6.0. The WCAG reference goes in Category, not Learn more: it's text (`WCAG 1.4.3, 1.4.11`), not a link. Each `explain` call loads pbir-a11y in a fresh Node, 1-1.7 s on Windows; the 11 run at once, about 4 s cold and 1 s warm. A guard (`RULE_SOURCES`) makes every analyzer command say where its rules come from; `pql_lint` is marked as having nothing to list (pqlint keeps its rules), at the user's request 2026-12-17: no warning line.

Read pbir-a11y's categories at run time (decision 2).

**Requirements**:
- Given the pinned pbir-a11y installed, should list each category `explain` names, with its summary as Description and its WCAG reference as Category
- Given a category row, should show Analyzer `a11y`, Artifact type Report, Severity "per finding", State On and Origin pbir-a11y
- Given pbir-a11y not installed, or `explain` failing, timing out or printing text that can't be parsed, should print one line pointing to `fab-test doctor`, list the other analyzers' rules and exit 0
- Given recorded `explain` output from v0.6.0, should parse it in a unit test, and a live test should run the real tool where Live CI has Node

---

## Effective catalog

✅ Done 2026-12-17: `effective_catalog()` in `_rules_catalog.py`, 22 tests in `tests/test_rules_catalog.py`. On the packaged catalogs with no config: 144 rules, 142 on, 1 off (packaged, a PBIR rule), 1 planned (RDL).

A pure function returns every rule from the four catalogs with the config overlay applied.

**Requirements**:
- Given the packaged catalogs and no config, should return 144 rules from the four catalogs, each with analyzer, artifact type, ID, name, severity, state, origin and description
- Given BPA's numeric severity (1/2/3) and PBIR's `logType`, should report `info`/`warning`/`error`, the labels config already uses
- Given `rules.bpa.disable` naming a rule, should mark that rule Off (config), not drop it
- Given `rules.pbir.severity` changing a rule, should show the new severity and the packaged one
- Given `rules.rdl.extend` naming a file, should add its rules with that file as their origin
- Given an overlay naming an unknown rule, should raise the same `RuleOverlayError` a run raises
- Given an RDL or notebook rule with `status: planned`, should mark it Planned

---

## fab-test rules command

✅ Done 2026-12-17: `_rules_command.py` (logic) and `_rules_parser.py` (flags; `fab_test_parser.py` stays at its 1087-line ceiling), 22 tests in `tests/test_rules_command.py`. A bad overlay is refused by the existing config step before the command runs. Tool problems go to stderr in text mode and under `problems` in JSON. Full suite: 4637 passed; the two other failures (a data-agent timeout and a live PBIR Inspector test) passed when rerun alone and came from machine load.

**Requirements**:
- Given `fab-test rules`, should print enabled rules sorted by analyzer, then ID, with a count line and the config path first
- Given an analyzer name, `--search`, `--severity` or `--all`, should narrow or widen the list; `--search` matches ID, name and description, ignoring case
- Given an unknown analyzer name, should exit 2 and list the valid ones
- Given `--format json`, should print the full rows, every column, with no console decoration
- Given `-q`, should print only the count line, as other commands do under `-q`
- Given an overlay error, should exit 2 with the run's message
- Given `fab-test help`, should list `rules` (the README list moved to the Documentation task, 2026-12-17 review)
- Given a rule ID wider than its column, should break it only after `_` or `-`, as the page does, never mid-word (fix 2026-12-18)
- Given an 80-column terminal and rules with plain severities, should fit the table within the terminal (fix 2026-12-18)
- Given consecutive rules of one analyzer, should name the analyzer on the first row of its group only (fix 2026-12-18)

---

## rules.html page

✅ Done 2026-12-17: `_rules_page.py`, 17 tests in `tests/test_rules_page.py` (3 in a real browser). `report_table` takes optional filters and per-row buckets; every other report keeps All, Errors, Warnings and Passed. The page holds every rule in scope, whatever `--search`, `--severity` or `--all` show in the console. IDs break only after `_` and `-` (`<wbr>`), at least 16 characters wide: the longest BPA ID is 84 characters with no spaces. Real run: 155 rules, 92 KB, 1.3 s. Full suite: 4653 passed. Added at the user's request the same day: Analyzer and Artifact type dropdowns (`TableFilters.columns`), applied in the same pass as search so neither undoes the other; 22 page tests. `_report_html.py` is at 787 of its 800-line hard budget.

**Requirements**:
- Given the catalog, should render every rule with all ten columns, self-contained: no external stylesheet, script, font or fetch
- Given the filter bar, should offer All, Errors, Warnings, Info and Off, and every existing report should still show All, Errors, Warnings and Passed
- Given `--open-report`, should write `rules.html` under `--output-dir` and open it, unless running under CI, as other reports do
- Given a write failure, should warn and exit 2, since writing the page was the command's whole job
- Given a real browser, should narrow to one rule when its ID is typed, combine search with the Off filter, and sort by Analyzer when its header is clicked

---

## Documentation

✅ Done 2026-12-17: README (command examples), QUICK-VALIDATION (*List the rules fab-test checks*), both skill copies (discoverability block and subcommand list, identical), RDL-RULES and NOTEBOOK-RULES via their generators (*Tune the rules* points to `fab-test rules NAME --all`), CHANGELOG, and version `1.10.0b11` (`1.10.0b10` is on PyPI) in every file that names it. 381 doc, skill and version tests pass.

**Requirements**:
- Given README and QUICK-VALIDATION, should show `fab-test rules` and `--open-report` with one example search, and README's command list should name `rules`
- Given `docs/RDL-RULES.md` and `docs/NOTEBOOK-RULES.md`, should point to `fab-test rules` for the rules as configured in a project
- Given the fab-test skill, should mention the command, keeping both skill copies identical
- Given CHANGELOG, should record the command under the next prerelease

---

## Quality gates

✅ Done 2026-12-17 on `bda6c6e`: ruff clean, complexity ratchet, dependency audit (no known vulnerabilities), suite 4661 passed, Playwright 229 passed, coverage 89.82%. Installed `fab-test 1.10.0b11`: `rules --all --format json` lists bpa 72, pbir 21, rdl 35 and notebook 16, matching the four catalogs, plus 11 a11y categories, no problems; this repo has no config, so rules are as packaged. `rules rdl --all` shows 35 (1 planned); `--open-report` under CI prints the path once; `rules pql-lint` exits 2 with its reason. The render-time measurement in decision 4 is moot at 155 rules (92 KB page).

Always last; nothing follows it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, and the coverage floor on the full suite, run as CI runs them (vision.md, Definition of Done)
- Given the installed console script in this repo, should run `fab-test rules`, `fab-test rules rdl --all` and `fab-test rules --open-report`, and confirm the counts match the four catalogs and the repo's own config
