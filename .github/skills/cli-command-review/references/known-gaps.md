# Known deviations: fab-test

fab-test's commands against `conventions.md` Version 1, surveyed 2026-12-03 on `origin/dev`
(1.10.0b6). Backlog, not precedent: don't copy them into a new command. Remove an entry when
it's fixed. fab-test's own authoring grammar and its gaps are in `aidd-command-grammar`.

## `skill`

Brought to C6.1 by `tasks/archive/2026-12-10-skill-command-parity-epic.md` (2026-12-03): the `skills` alias, `--list`, bare `--uninstall`, the `claude` and `agents` harnesses with hidden aliases, the old `.github/instructions/fab-test/` as `legacy`, the HTML-comment marker (an install with the old `(fab-test X)` description reads `outdated`), and the C6.1.3 to C6.1.5 shapes, states and actions.

| Rule | What fab-test does | Fix |
|---|---|---|
| C3.4 | `skill -q` and `skill --verbose` exit 2 with argparse's `unrecognized arguments`, as `doctor`, `list`, `config` and `init` do; vision.md's output-modes rule asks for a refusal naming the command that takes the flag | One shared refusal for the admin commands, planned with them, not per command |

Conforms: C1.2, C3.2, C3.3, C5.1 to C5.3, and C6.1.1 to C6.1.9.

## Other commands

Conforms: `--version` (`fab-test 1.10.0b6`, C2.2); an unknown command exits 2 and names a close one (C1.3); exit codes 0, 1, 2, 127, 130 (C4, also in `aidd-command-grammar`).

Not yet reviewed against this standard: `doctor`, `auth`, `init`, `config`, `list`, `explain`, and the analyzers (run `/cli-command-review audit`).
