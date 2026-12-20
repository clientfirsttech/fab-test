# Skill Command Parity Epic

**Status**: ✅ IMPLEMENTED (2026-12-03) on `docs/cli-command-review` (#93), awaiting one check: a real VS Code Copilot session listing the skill installed by `--install agents`. Ships in `1.10.0b6` (unpublished, so no further bump). Decisions approved 2026-12-03 for all three CLIs (pql-test's twin epic lists them); pql-test goes first. The conventions' D1 (no install-everything flag), D2 (two harnesses: `claude` and `agents`) and D3 (skills named after the product; `fab-test` already is) apply.

**Archived 2026-12-10** at the user's request. Open items in the status above were not verified at archive time.
**Goal**: `fab-test skill` matches the shared `skill` contract, so it works like `pql-test skill` and `pql-lint skill`.

## Overview

WHY: a person or agent moving between fab-test, pql-test and pql-lint meets three versions of the same command. `fab-test skills` fails, Copilot gets an instructions file instead of a skill, and the install, show and uninstall output differs from the other two.

The contract is `.github/skills/cli-command-review/references/conventions.md`, rule C6.1, shared byte-for-byte with pql-test and pq-lint. fab-test's deviations, with the rule each breaks, are in `references/known-gaps.md` next to it. Where fab-test already conforms (JSON in every mode, exit 2 for an unknown name, refusing to delete a folder it didn't write), the others copy fab-test.

This changes where `--install copilot` writes and the installed files' marker, so the release that ships it needs a CHANGELOG note and a version bump.

---

## The `skills` alias

C1.2.

**Requirements**:
- Given `fab-test skills <args>`, should behave exactly as `fab-test skill <args>` (a sub-parser alias, as `pql_test` and `pql_lint` use).
- Given `fab-test --help` and an unknown command's "choose from" list, should name `skill` only.

## Shared flags

C6.1.1, C6.1.2.

**Requirements**:
- Given `--list`, should print the skill and topic names, one per line.
- Given `--uninstall` alone, should remove every harness's marked install; with `--install HARNESS`, only that one.

## The `agents` harness

C6.1.6, C6.1.7; D2.

**Requirements**:
- Given `--install agents`, or its hidden aliases `copilot`, `cursor`, `windsurf` and `devin`, should write `.agents/skills/fab-test/SKILL.md` and `references/*.md`, unchanged from the Claude copy apart from the marker.
- Given an old `.github/instructions/fab-test/` install, should report it as `legacy` in `--show`, name it in `--install`, and remove it in `--uninstall`.
- Given the code comment that says Copilot has no skill concept, should remove it with the instructions adaptation it explains.

## Marker, states and actions

C6.1.3, C6.1.4, C6.1.5, C6.1.8.

**Requirements**:
- Given an install, should write the shared HTML-comment marker and keep the version out of the frontmatter `description`.
- Given an install with the old `(fab-test X)` description, should read it as fab-test's, reported `outdated`, never `foreign`.
- Given `--show`, install or uninstall, should use the C6.1.4 states and C6.1.5 actions, and the C6.1.3 JSON shapes with `version`.

## Documentation

C7.

**Requirements**:
- Given the README, the fab-test skill's `flags` and `operations` references (both copies), and the CHANGELOG, should describe the shared flags, the new Copilot path, and how to remove the old one.

## Contract test

**Requirements**:
- Given the C6.1.1 forms, the alias, and the C4 exit codes for an unknown NAME and HARNESS, should be pinned by one test that runs the console script, matching the twin tests in pql-test and pq-lint.

## Quality Gates

Whole-repo `ruff check .`; the complexity and module-budget ratchets (`_skill` already splits helpers to stay under the branch ratchet, so add new flags as helpers rather than raise it); coverage on the full suite; the CI-env run; `/aidd-command-grammar` and `/cli-command-review skill` with no finding left outside known-gaps.md; the fixed entries removed from known-gaps.md; a real Claude Code session and a real VS Code Copilot session that each list the installed skill.

**Outcome (2026-12-03)**: `ruff check .` clean; complexity ratchet at 0 (`_skill` split into `_skill_from_resource`); the parser's module-budget exemption tightened 1131 → 1088 now that the sub-parser lives in `_skill_parser.py`; full suite 4278 passed (4055 + 223 playwright), coverage 89.74%; the affected tests pass under `GITHUB_ACTIONS=true CI=true`. `/cli-command-review skill`, run through the console script: C1.2, C3.2, C3.3, C5.1–C5.3 and C6.1.1–C6.1.9 conform; the seven fixed rows are gone from known-gaps.md. One finding was there before this epic, and every admin command shares it: `-q`/`--verbose` get argparse's "unrecognized arguments". It's recorded there. `/aidd-command-grammar` doesn't apply: `skill` authors no test file. The conventions match pql-test's `dev` copy (line endings aside); pq-lint has no copy on `dev` yet. Claude Code (headless `claude -p` in a scratch repo) listed `fab-test` after `--install claude` and `NONE` without it. The VS Code Copilot session is still to do.
