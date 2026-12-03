# Known deviations: fab-test

fab-test's commands against `conventions.md` Version 1, surveyed 2026-12-03 on `origin/dev`
(1.10.0b6). Backlog, not precedent: don't copy them into a new command. Remove an entry when
it's fixed. The fixes for `skill` are planned in `tasks/skill-command-parity-epic.md`.
fab-test's own authoring grammar and its gaps are in `aidd-command-grammar`.

## `skill`

| Rule | What fab-test does | Fix |
|---|---|---|
| C1.2 | `fab-test skills` fails: `unknown analyzer 'skills' -- did you mean 'fab-test skill'?` | Hidden alias (the parser's `aliases=[...]`, as `pql_test` and `pql_lint` use) |
| C6.1.1 | No `--list`; `--uninstall` alone exits 2 (`needs --install <harness>`) | `--list`; bare `--uninstall` removes every harness |
| C6.1.6 (D2) | Harnesses are `claude` and `copilot` only; `copilot` writes `.github/instructions/fab-test/fab-test.instructions.md` with `applyTo`, and `fab_test_skill.py` says "Copilot has no skill concept", which is no longer true | `claude` stays; `agents` → `.agents/skills/fab-test/SKILL.md` plus `references/`, with `copilot`, `cursor`, `windsurf`, `devin` as hidden aliases; the instructions folder becomes legacy (C6.1.7) |
| C6.1.8 | The version is `(fab-test X)` inside the frontmatter `description`, so the description an agent reads changes each release, and ownership is that description text | The shared HTML-comment marker; `--show` still reads the old form so old installs show `outdated`, not `foreign` |
| C6.1.4 | `--show` states are `found`, `missing`, `version_mismatch` | The C6.1.4 states |
| C6.1.5 | Install statuses `created`, `updated`, `unchanged`, `differs`, `would_create`, `would_update`; uninstall `removed`, `missing`, `not_fab_test_managed` | The C6.1.5 actions, with `dry_run` |
| C3.3, C6.1.3 | JSON for list (an array), `--show` (a map by harness), install and uninstall has no `version` and other shapes | The C6.1.3 shapes |

Conforms: JSON in every mode (C3.2), an unknown name exits 2 listing the names (C6.1.2), a differing file exits 1 without `--force` (C5.3), refuses to delete an unmarked folder (C5.2), the Claude location is flat (`.claude/skills/fab-test/`), the skill is named after the product (C6.1.9).

## Other commands

Conforms: `--version` (`fab-test 1.10.0b6`, C2.2); an unknown command exits 2 and names a close one (C1.3); exit codes 0, 1, 2, 127, 130 (C4, also in `aidd-command-grammar`).

Not yet reviewed against this standard: `doctor`, `auth`, `init`, `config`, `list`, `explain`, and the analyzers (run `/cli-command-review audit`).
