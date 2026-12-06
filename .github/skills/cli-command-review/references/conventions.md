# CLI conventions

**Version 1 (2026-12-03).** Shared by pql-test, fab-test and pql-lint. Change it only
through `changeConventions` in this skill's SKILL.md, in all three repositories at once.

These rules cover what a person types and what a command prints, across products.
They grew from what the three CLIs already agreed on (pql-lint's entry point says it
follows "fab-test and pql-test: `doctor`, `skill`, `-q` / `--verbose`, `--format json`,
and exit codes 0, 1, 2"). Each rule has a stable id; findings cite it.

## C1 Command names

- **C1.1** A command's canonical name is a lowercase word or kebab-case phrase, singular for a noun (`skill`, not `skills`).
- **C1.2** A plural spelling may be accepted as an alias. It runs the same code with the same flags, and is hidden: `--help`, `help`, error messages and docs name only the canonical name.
- **C1.3** An unknown command exits 2 (C4). When a close canonical name exists, the message names it (`did you mean 'fab-test skill'?`).
- **C1.4** Two products that offer the same job use the same command name and the same flags for it (C6).

## C2 Help and version

- **C2.1** `-h` and `--help` work on the root and on every command, and exit 0.
- **C2.2** The root `--version` prints one line that starts `<product> <version>` (`fab-test 1.10.0b6`). Words after it are allowed (`pql-lint 1.4.1 (FREE)`); a `v` prefix or other text between the two is not.
- **C2.3** A command does not repeat the root's `--version`.

## C3 Output

- **C3.1** Every command that prints a result takes `--format text|json`, default `text`. `--json` may be accepted as an alias for `--format json`.
- **C3.2** With `--format json`, stdout is exactly one JSON document and nothing else, in every mode of the command: listing, printing, reporting, writing and errors that are a result (a refused file), not usage errors. Progress, warnings and hints go to stderr.
- **C3.3** Every JSON document carries the product's `version`.
- **C3.4** `-q` / `--quiet` prints a summary, one line per item; `--verbose` adds detail (`-v` may be its short form); they cannot be combined.
- **C3.5** Credentials, tokens, secrets and license keys never reach stdout, a written file, or JSON output.

## C4 Exit codes

| Code | Meaning |
|---|---|
| 0 | done; a check found nothing |
| 1 | findings, or the operation failed or refused (a differing file it won't overwrite, a file it won't delete) |
| 2 | usage: unknown command, flag, name or harness; a bad value; a combination the command refuses; nothing to do |
| 127 | a tool the command wraps is missing |
| 130 | interrupted (Ctrl-C), with no traceback |

## C5 Writing files

- **C5.1** `--dry-run` writes nothing and prints the same report the real run would, with the same keys in JSON and `dry_run: true`.
- **C5.2** A file a command writes into a person's repository carries an ownership marker (C6.1.8). Nothing a command does removes a file without it.
- **C5.3** An install never overwrites a file that differs from what it would write, unless `--force`. Without `--force` it exits 1 and names the file.

## C6 Commands the products share

### C6.1 `skill`

Prints a product's packaged agent skills and installs them for an agent harness, so the
skills always match the installed CLI version. pql-test ships several skills; fab-test and
pql-lint ship one skill with reference topics. The command is the same; the content isn't.

- **C6.1.1 Forms.**

  | Form | Does |
  |---|---|
  | `<p> skill` | lists every skill (and topic) with its description |
  | `<p> skill --list` | names only, one per line |
  | `<p> skill NAME` | prints one skill or topic |
  | `<p> skill --install HARNESS` | installs every skill for one harness |
  | `<p> skill --show` | install state per harness |
  | `<p> skill --uninstall` | removes what this product installed, for every harness |
  | `<p> skill --uninstall --install HARNESS` | the same, for one harness |

  `skills` is a hidden alias (C1.2). `--dry-run` and `--force` apply to install and uninstall (C5).
  There is no shared flag that installs every harness (D1): a product that already has one (pql-test's `--all`) keeps it, hidden, for existing scripts, and no product adds one.
- **C6.1.2** An unknown NAME or HARNESS exits 2 and lists the valid ones.
- **C6.1.3 JSON** (C3.2, C3.3), one document per mode:
  - list: `{"version", "skills": [{"name", "description", "source_path"}]}`
  - print: `{"version", "name", "source_path", "content"}`
  - show: `{"version", "harnesses": [{"harness", "path", "state"}]}`
  - install and uninstall: `{"version", "dry_run", "files": [{"harness", "path", "action"}]}`
- **C6.1.4 States** (`--show`): `not-installed`, `current` (marker present, content equals what this version writes), `outdated` (marker present, content differs), `foreign` (no marker), `legacy` (an old install location, C6.1.7).
- **C6.1.5 Actions** (install, uninstall): `create`, `update`, `unchanged`, `preserve` (differs, no `--force`; exit 1), `remove`, `refuse` (no marker; never removed; exit 1).
- **C6.1.6 Harnesses and layout.** Two harness names, one folder each (D2). Every install is the flat layout `<dir>/<name>/SKILL.md`, plus `<dir>/<name>/references/*.md` when the skill has topics. The folder name equals the frontmatter `name` (lowercase letters, digits and hyphens, at most 64 characters).

  | Harness | `<dir>` | Loaded by | Evidence (checked 2026-12-03) |
  |---|---|---|---|
  | `claude` | `.claude/skills` | Claude Code (also read by Copilot and Cursor) | Claude Code docs show `.claude/skills/<skill-name>/SKILL.md` only; Claude Code 2.1.319 loaded a flat skill and ignored one under `.claude/skills/<group>/<name>/`. |
  | `agents` | `.agents/skills` | GitHub Copilot, Cursor, Devin Local (formerly Windsurf) | GitHub Docs list `.agents/skills` for Copilot CLI and the cloud agent; VS Code's migration guide names it a "native Copilot folder" for workspace skills (its skills reference doesn't say so in prose, so check in a real VS Code session); Cursor's Agents Window and Devin Local load it by default. |

  `copilot`, `cursor`, `windsurf` and `devin` are accepted as hidden aliases of `agents`, so an existing `--install copilot` keeps working.
  A person who uses Claude Code and one of the others installs both; Copilot and Cursor then read each skill twice, because they read `.claude/skills` too. That is the documented cost of covering four agents with two folders.
- **C6.1.7 Legacy locations.** An earlier install location is reported as `legacy` by `--show`, removed by `--uninstall` when it carries the product's marker, and named by `--install`. It is never left as a silent second copy. Known ones: an instructions file or folder (`.github/copilot-instructions.md`, `.github/instructions/<product>/`), a grouped folder (`<dir>/<product>/<name>/`), and the per-harness folders `.github/skills/`, `.cursor/skills/` and `.windsurf/skills/`.
- **C6.1.8 Marker.** `<!-- Installed by <product> skill v<version> -->` on the line after the frontmatter of each installed `SKILL.md`, and as the first line of each installed reference file. Its text is identical across products except the product name and version.
- **C6.1.9 Names.** Every skill a product installs is named after the product: the product name itself (`fab-test`, `pql-lint`) or `<product>-<topic>` (`pql-test-run-tests`) (D3). An installed folder can't then collide with a person's own skill or another product's. A product that renames a skill keeps accepting the old NAME, hidden, when printing it.

### C6.2 `doctor`

To be specified. fab-test and pql-lint have `doctor`; pql-test's `check-prereqs` does the same job (C1.4).

### C6.3 `auth`

To be specified. pql-test and fab-test both have `auth`.

### C6.4 `init`

To be specified. fab-test's `init` scaffolds its config; pql-test's `contract init` writes a contract.

## C7 Documentation

- **C7.1** The README's command reference and the product's own skill describe the flags `--help` shows, with the same names and values; where a test can compare them, one does.
- **C7.2** A change to a command's flags, output shape or exit codes updates its README section, its skill reference and the changelog in the same change.

## Decisions

Recorded here, in all three copies, so a later review doesn't reopen them.

- **D1 No install-everything flag (2026-12-03).** Installing every harness shows some skills twice, because Copilot and Cursor read `.claude/skills` as well as their own folder. pql-test's `--all` stays, hidden, for existing scripts (C6.1.1).
- **D2 Two harnesses (2026-12-03).** `claude` → `.claude/skills` for Claude Code, and `agents` → `.agents/skills` for Copilot, Cursor and Devin (formerly Windsurf), instead of one folder per agent (C6.1.6).
- **D3 Product-prefixed skill names (2026-12-03).** A flat layout puts every skill straight under the agent's skills folder, so a generic name (`run-tests`) could meet a person's own skill (C6.1.9).
