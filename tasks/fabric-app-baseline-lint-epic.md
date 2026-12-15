# Fabric App Baseline Lint Epic

**Status**: 📋 PLANNED — split from [Fabric App Static Analysis](fabric-app-static-analysis-epic.md) 2026-12-15 (its decision 5); starts after it ships. All decisions recorded 2026-12-15.
**Goal**: `fab-test fabric-app` adds fab-test's own pinned ESLint pass for accessibility, React correctness and XSS, unsafe DOM and security, so every Fabric App gets those checks whether or not its own linter has them.
**Version Bump**: the next public beta, per vision.md's beta rule.

## Overview

Rayfin's template enables 83 ESLint rules, 16 of them `react-hooks`, and none for accessibility, `dangerouslySetInnerHTML`, `javascript:` URLs, unsanitized DOM sinks, `eval` or the `security` plugin (core epic, fixture proof). The project's own lint (core decision 4) obeys the project, so it can't close that gap; this baseline is fab-test's own, pinned, and independent of it. It adds `baseline` to the `--check` names and to the default set, and installs into the core epic's `.fab-test-tools/fabric-app-toolchain/` lockfile.

Decisions:

1. **Baseline lint** (carried over, decided 2026-10-12): one ESLint pass from fab-test's cached toolchain, independent of the project's linter, with `jsx-a11y` recommended, `@eslint-react` recommended and `react/no-danger`/`jsx-no-script-url`/`jsx-no-target-blank` equivalents (only when `react` is a dependency), `no-unsanitized`, `eslint-plugin-security` recommended, and core `no-eval`/`no-implied-eval`/`no-new-func`. A rule family the project already enables (ESLint `--print-config`, or Biome `recommended` for its `a11y` and React rules) is left out to avoid duplicate findings. Angular and static projects get the security families only.
2. **The baseline loads the project's ESLint config** (decided 2026-12-15, user): `--print-config` detects the families the project already enables, and the project's `ignores` are honored. Both execute `eslint.config.*`, but the core epic's `lint` check already runs the same file in the same job (core decision 4), so no new trust is extended. Rejected: reading only `.eslintignore` and `biome.json` statically, which would duplicate findings for every ESLint project.
3. **Overrides**: `baseline:` rules are fab-test's own, so `rules.fabric_app.severity` and `disable` take a rule (`baseline:jsx-a11y/alt-text`) or a family (`baseline:security/*`).
4. **Default set**: `baseline` joins the default (`rules,types,lint,baseline,secrets`). A run that passed on the core epic's version can gain findings; the CHANGELOG says so, and every baseline rule ships as a warning unless the upstream plugin's recommended config marks it an error.

Tool findings are prefixed `baseline:` with the plugin's own rule id: `baseline:jsx-a11y/alt-text`.

---

## Baseline toolchain

ESLint and the baseline plugins added to the core epic's pinned toolchain.

**Requirements**:
- Given the core epic's `fabric-app-toolchain` lockfile, should add ESLint and the baseline plugins at pinned versions, installed by the same `npm ci` path with the same failure sentence and cleanup
- Given `analyzers.json`, should give each package `release_source` so `tools/check_tool_updates.py` sees it
- Given `THIRD-PARTY.md`, should list each plugin with its license, guarded by `tests/test_third_party_notices.py`
- Given `doctor --analyzer fabric-app`, should report the baseline's install state beside the helper's

---

## Baseline lint

fab-test's pinned ESLint pass per decision 1.

**Requirements**:
- Given `<img src={x} />` in an ESLint project without `jsx-a11y`, should fire `baseline:jsx-a11y/alt-text`; given a project whose config already enables `jsx-a11y`, should not duplicate it
- Given a Biome project with `recommended: true`, should skip the a11y and React families and still run the security families
- Given `dangerouslySetInnerHTML`, `href="javascript:…"`, `target="_blank"` without `rel`, or a component declared inside another component, should fire the matching React rule only when `react` is a dependency; given the same source without `react` in `package.json`, should not (control)
- Given `el.innerHTML = userInput`, `eval(x)` or `new Function(x)`, should fire `no-unsanitized` or the core rule in every project, React or not
- Given a project with its own `.eslintignore` or `ignores`, should honor the same ignores so generated and vendored files stay out (decision 2)
- Given the files ESLint reports it linted, should write one `test_results` row per rule family run, and none after a tool error
- Given no Node, should add `APP.unapplied` for `baseline` (core decision 12)

---

## Baseline overrides

Decision 3 through the core epic's `rules.fabric_app` overlay.

**Requirements**:
- Given `disable: {"baseline:jsx-a11y/*": "design system handles alt text"}`, should skip every baseline rule in that family with the reason; given `baseline:security/detect-object-injection: info`, should apply to that rule only
- Given `baseline:jsx-a11y/no-such-rule` or `baseline:nofamily/*`, should exit 2 naming the valid families
- Given `fab-test init`, should mention the `baseline:` forms in the `rules.fabric_app` comments

---

## Documentation

All three callers, per vision.md's Definition of Done.

**Requirements**:
- Given `docs/FABRIC-APP-RULES.md`, should add the baseline families, why each matters for an app running under the user's identity, how duplicates are avoided, and the override forms
- Given the README, QUICK-VALIDATION, the fab-test skill in SudoLang and its byte-identical packaged copy, `fab-test.schema.json`, THIRD-PARTY.md and the CHANGELOG (noting the default-set change, decision 4), should be updated; `fab-test skill --show` should report an installed copy `current` after reinstalling
- Given the version, should bump to the next beta and re-stamp the skill's frontmatter

---

## Quality gates

Always last; nothing follows it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, `tests/test_quality_ratchets.py`, `tests/test_analyzer_contract_parity.py`, the coverage floor on the full suite, and the CI-environment run with `GITHUB_ACTIONS=true CI=true` (vision.md, Definition of Done)
- Given the `rayfin-*` fixtures, should run `fab-test fabric-app` through the installed CLI and match each `FIXTURE.md`, updated with the baseline findings the templates trip
