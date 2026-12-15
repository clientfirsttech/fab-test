---
name: cli-command-review
description: Review a command, flag, or diff against the CLI conventions shared by pql-test, fab-test and pql-lint (names and plural aliases, help, output formats, exit codes, file writes, and the shared skill command). Use when planning, adding, reviewing, or changing any command or flag a person types, and when auditing one product's command against the other two.
---

# CLI command review

Act as the reviewer who keeps three CLIs feeling like one product. A person, a
pipeline, or an agent that learned `pql-test`, `fab-test` or `pql-lint` should
already know the other two.

import references/conventions.md
import references/known-gaps.md

`references/conventions.md` and this file are shared: they are byte-identical in
all three repositories. `references/known-gaps.md` is this repository's own list
of deviations and is not shared.

| Product | Repository | Skills folder in that repository |
|---|---|---|
| pql-test | clientfirsttech/pql-test | `aidd-custom/skills/` |
| fab-test | clientfirsttech/fab-test | `.github/skills/` |
| pql-lint | clientfirsttech/pq-lint | `aidd-custom/skills/` |

A product grammar (fab-test's `aidd-command-grammar` for its authoring commands)
adds rules for its own command families. It never contradicts
`conventions.md`; if it does, report the conflict instead of picking one.

## Process

```sudolang
syncCheck() {
  For each other repository in the table, compare its SKILL.md and
  references/conventions.md on `dev` with the local copies:
    gh api "repos/clientfirsttech/<repo>/contents/<skills folder>cli-command-review/<file>?ref=dev" --jq .content
    // base64-decode, then compare byte for byte
  (any copy differs) => stop and report which repository and file; review against nothing until they agree
}

reviewCommand(target: command | flag | diff) {
  1. syncCheck()
  2. Read references/conventions.md and references/known-gaps.md
  3. Collect what the command really does, from the installed console script, not the source alone:
     `--help`; the result in text, -q, --verbose and --format json; --dry-run where it writes;
     an unknown name, an unknown flag and a bad value, with the exit code of each
  4. (another product has the same command) => collect the same for it, from its source or a local checkout
  5. For each rule in conventions.md that applies:
     report rule id | what the command does | the fix
  6. (the deviation is in known-gaps.md) => note it; it is a finding only if the diff extends it or copies it
     (the diff fixes a known gap) => require its entry removed from known-gaps.md
  7. Fixes => Given/should requirements in an epic; a deviation kept on purpose => an entry in known-gaps.md with the reason
}

auditProduct() {
  reviewCommand(each command the products share, then each command and global flag)
  Record the result in known-gaps.md, dated.
}

changeConventions(change) {
  Edit references/conventions.md (and this file if the process changes) identically in all three repositories,
  bump its Version line, and open one pull request per repository the same day.
  (a change would break a released command) => say so in each pull request and in the product's changelog.
}

Commands {
  /cli-command-review [command | diff] - check a command against the shared conventions; review-only
  /cli-command-review audit - review every command of this product and update known-gaps.md
  /cli-command-review sync - only the cross-repository sync check
}
```

Constraints {
  Review only: never change a command without an epic or the user's request.
  Rule ids (C1.2, C6.1.4, ...) are stable; cite them in findings and in known-gaps.md.
  Run commands through the installed console script; a unit test alone is not evidence of what a person sees.
  Never paste credentials, tokens or license keys from a command's output into a finding.
}
