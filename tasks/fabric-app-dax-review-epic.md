# Fabric App DAX Review Epic

**Status**: 📋 PLANNED — split from [Fabric App Static Analysis](fabric-app-static-analysis-epic.md) 2026-12-15; starts after it ships. Decisions 1–3 were recorded there on 2026-10-12 (as its decision 11) and carry over.
**Goal**: `fab-test fabric-app` reviews every DAX query a Fabric App sends to a semantic model, so business logic lives in model measures and a query can't be injected.
**Version Bump**: the next public beta, per vision.md's beta rule.

## Overview

A Fabric App that computes a KPI in its own DAX holds a second, untested copy of logic that belongs in the semantic model, where Power BI reports share it, `fab-test bpa` reviews it and `fab-test pql-test` tests it. The copies drift, and nobody sees it until the app and the report disagree. And because Rayfin's connector has no query parameters, a value spliced into DAX text is an injection. This epic adds DAX-01 to DAX-18 to the core epic's catalog (DAX-17 `planned`), run by the `rules` check, reusing its overlay, `APP.unapplied`, report and pinned Node helper.

Decisions (carried over):

1. **A pure-Python DAX tokenizer** (strings, `""` escapes, `//` `--` `/* */` comments, `'Table'[Column]`, `[Measure]`, function calls; no network, no model needed) lints every query. Queries are found in `*.dax` files (Rayfin's convention: one `EVALUATE` per file under `src/queries/`) and in TypeScript string and template literals that begin with `EVALUATE` or `DEFINE`, or are passed as `query` to `executeQuery`, extracted by the core epic's pinned Node helper using the TypeScript compiler API.
2. **The principle**: an app query selects grain, filters and **references model measures**; calculations, KPIs, time intelligence and filter-context changes belong in the model. Rayfin's own `query-design` skill supplies seven anti-patterns, checked as DAX-07 to DAX-12. Business-logic rules are warnings by default (some queries legitimately compute; decided 2026-10-12), except where the result is wrong or unsafe.
3. **Model-free** (decided 2026-10-12): the review never reads the semantic model, so it cannot say whether a referenced `[Measure]` exists — that belongs to running the query, or to `fab-test pql-test` against the model. **Open question for the user (2026-12-15): DAX-17 reverses this.** Proposed: keep every other rule model-free, and let DAX-17 read TMDL only when the repository holds the model. A renamed measure breaks an app's query only at run time, and Microsoft's troubleshooting steps for a failed query include checking that its tables, columns and measures exist. DAX-17 stays `planned` until you decide.
4. **Without Node**, `.dax` files are still reviewed; TypeScript extraction and DAX-15/16 add `APP.unapplied` (core decision 12), never a silent pass over literals it couldn't read.

| ID | Rule | Sev | Reads |
|---|---|---|---|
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
| DAX-14 | No `ORDER BY` (Rayfin's "Must": stable, diffable results), unless the whole query is `EVALUATE ROW(…)`, which returns one row | warning | DAX |
| DAX-15 | A query built by splicing a non-literal value into DAX text (template `${}`, `+`, `.replace`, `.concat`) without passing it through an escape helper (setting; default names `escapeDaxString`, `daxString`, `daxNumber`): the connector has no query parameters, so this is DAX injection | error | source (helper) |
| DAX-16 | DAX outside a `.dax` file (an inline literal in a component or hook), or a raw `fetch` to the Power BI `executeQueries` REST endpoint bypassing the connector | warning | source (helper) |
| DAX-17 | *`planned`, needs decision 3 changed.* Every table, column and measure a query references exists in the model, when the model's TMDL is in the repository | error | DAX, TMDL |
| DAX-18 | A result column the code reads (`'Region[Name]'`, `'[Revenue]'`) is returned by one of the app's queries | warning | source (helper), DAX |

---

## DAX catalog entries

DAX-01 to DAX-18 in `metadata/rules/fabric-app-rules.json`, through the core epic's overlay.

**Requirements**:
- Given the catalog, should add the eighteen rules (DAX-17 `planned`) with `source_urls` to Rayfin's `query-design` skill where they come from, validated as the core rules are
- Given `rules.fabric_app.severity: {DAX-02: error}` and a query that trips DAX-02, should fail the run with exit 1; given the same override and a query that doesn't, should exit 0
- Given `rules.fabric_app.settings.DAX-06.max_calls` of `"15"` or `0`, should exit 2 before any analyzer starts

---

## DAX query discovery

Find every query the app sends to a semantic model, per decision 1, before any DAX rule runs.

**Requirements**:
- Given `src/queries/sales/revenue-by-region.dax`, should lint it as one query with paths and lines relative to the project
- Given a TypeScript literal starting with `EVALUATE` or `DEFINE` (after whitespace and comments), or a literal passed as `query` to `executeQuery`, should extract it with its file, line and column, and map DAX line numbers back to the TypeScript file; given a literal starting `EVALUATED` or a comment mentioning `EVALUATE`, should extract nothing (near miss)
- Given a template literal with `${…}` parts, should lint its static text with each placeholder replaced by a neutral token, and hand the placeholders to DAX-15
- Given a `.dax` file imported with `?raw` and modified in a factory, should lint the `.dax` file and check the factory with DAX-15
- Given `.agents/`, `node_modules` and `dist` each holding a query, should never extract from them (Rayfin's skill kits are full of example DAX); given the same query in `src/`, should extract it (control)
- Given no Node, should review `.dax` files and add `APP.unapplied` for TypeScript extraction (decision 4)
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
- Given queries with 15 and 16 function calls, nesting depth 6 and 7, and 3 and 4 `VAR`s, should fire DAX-06 only for the second of each pair, with the counts and thresholds; given `rules.fabric_app.settings.DAX-06`, should apply the new thresholds
- Given a `// fab-test: allow DAX-02 reason` comment on the line before a query that trips DAX-02, should still fire DAX-02: suppression is `rules.fabric_app.disable` with a reason, as for every rule

---

## DAX anti-pattern and injection rules

DAX-07 to DAX-14 from Rayfin's `query-design` skill, and DAX-15/16 over the code that builds and sends queries.

**Requirements**:
- Given each of the seven anti-pattern examples in Rayfin's `query-design/references/anti-patterns.md` (the ❌ blocks), should fire exactly its rule; given each ✅ block, should fire nothing — both copied into test fixtures with a link to the source
- Given `FORMAT('Calendar'[Date], "MMM YYYY")` or `FORMAT([Revenue], "$#,##0")`, should fire DAX-07
- Given `IF(ISBLANK([Total Sales]), 0, [Total Sales])` or `DIVIDE(a, b, 0)`, should fire DAX-12 as an error; given `DIVIDE(a, b)`, should pass
- Given a `.dax` file with one and with two `EVALUATE`s, should fire DAX-13 only for the second; given one with no `ORDER BY`, should fire DAX-14; given `EVALUATE ROW("Characters", [Number of Characters])`, should pass; given `EVALUATE TOPN(1, …)` (ties return more rows) or `EVALUATE UNION(ROW(…), ROW(…))` with no `ORDER BY`, should still fire
- Given ``query = baseQuery.replace("{categories}", params.categories.join('","'))`` or a template literal with `${region}` inside a DAX string, should fire DAX-15 naming the variable; given ``${escapeDaxString(region)}`` or a `number` passed through `daxNumber`, should pass
- Given `escapeDaxString` defined in the project, should not judge its body; the rule checks that values go through a configured helper, and the docs show a correct one (doubling `"`, rejecting control characters)
- Given an inline `EVALUATE …` literal in a `.tsx` component, should fire DAX-16; given `fetch(…/executeQueries)`, should fire DAX-16 naming the connector to use instead

---

## Result column names

DAX-18, and DAX-17 once decided: the names that tie a query to the code around it. A wrong name compiles, and the visual is empty, unformatted or throws.

**Requirements**:
- Given `SUMMARIZECOLUMNS('Region'[Name], "Revenue", [Total Revenue])`, should derive the output columns `Region[Name]` and `[Revenue]`; also from `ROW`, `SELECTCOLUMNS`, `ADDCOLUMNS` over a derivable table, `TOPN` and `CALCULATETABLE` around one
- Given a `columnMetadata` key or a whole string literal `'[Revenu]'` in source that no query in the project returns, should fire DAX-18 with `did you mean '[Revenue]'`; given `'[Revenue]'`, or `'region[name]'` (names ignore case), should pass
- Given any query whose output columns can't be derived (`EVALUATE Sales`, a `DEFINE TABLE`), should show DAX-18 as `skip` naming that query, since the name could be one of its columns
- Near misses: given a string that only contains brackets (`'Total [USD]'`, a CSS selector `[data-x]`, a regex), or a name in a test file, should not fire. The rule compares with every query in the project, not the one behind the visual, because a name usually reaches a chart through props; so it misses a name that belongs to another query, and the docs say so
- Given DAX-17 approved, should read the model only from a `*.SemanticModel` folder in the repository, paired by `rules.fabric_app.settings.DAX-17.models` (connector name to model folder), else by the model's display name equal to the connector's name ignoring case; never by GUID, since the connector's `itemId` is a workspace item ID and `.platform` holds a different `logicalId` (checked 2026-12-15 on `SampleModel-PQLAssert`)
- Given DAX-17 approved and no matching model, or two, should show `skip` naming how to set the pairing; given `[Number of Characterz]` with the model in the repository, should fire with `did you mean`; given a measure or column the query defines itself, an output column used in `ORDER BY`, or a different case, should pass

---

## Documentation

All three callers, per vision.md's Definition of Done.

**Requirements**:
- Given `docs/FABRIC-APP-RULES.md`, should add a DAX section explaining the principle with a before/after for each rule: logic in a model measure is defined once, shared with every Power BI report on the model, reviewed by `fab-test bpa` and tested by `fab-test pql-test`, while logic in an app query is a second, untested copy that drifts
- Given the same section, should explain why DAX-15 matters even under RLS: RLS limits what a user can see, not what an injected query does to the app's intended filters or to capacity
- Given the README, QUICK-VALIDATION, the fab-test skill in SudoLang and its byte-identical packaged copy, `fab-test.schema.json` (the DAX settings) and the CHANGELOG, should list the DAX rules; `fab-test skill --show` should report an installed copy `current` after reinstalling
- Given the version, should bump to the next beta and re-stamp the skill's frontmatter

---

## Quality gates

Always last; nothing follows it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, `tests/test_quality_ratchets.py`, `tests/test_analyzer_contract_parity.py`, the coverage floor on the full suite, and the CI-environment run with `GITHUB_ACTIONS=true CI=true` (vision.md, Definition of Done)
- Given the `rayfin-*` fixtures, should run `fab-test fabric-app` through the installed CLI and match each `FIXTURE.md`, updated with any DAX findings the templates trip
