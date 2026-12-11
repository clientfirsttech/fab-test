# Security Release Automation Epic

**Status**: ✅ IMPLEMENTED (2026-12-06) -- live proof pending: the first scheduled sweep that fixes a shipped package

**Archived 2026-12-10** at the user's request. Open items in the status above were not verified at archive time.
**Goal**: A security fix that reaches what PyPI users install ships to PyPI without anyone bumping or tagging by hand.

## Overview

The daily sweep fixes `uv.lock`, but a PyPI install never reads `uv.lock`: a fix to a package users install changes nothing for them until `pyproject.toml` requires the fixed version and a release carries it, and today a person has to notice, bump and tag. A fix that only reaches the dev tools (#95, `filelock` via `pre-commit`) needs no release, and nobody should have to work out which is which. Decisions (2026-12-06): a transitive package users install gets its own floor in `pyproject.toml`; publishing is automatic only when nothing but sweep fixes has changed since the last release; the merge of the dev -> main PR stays the one human review.

---

## Decide what ships

The sweep finds which fixed packages a PyPI install pulls in, and from where: the base dependencies or a named extra, never `dev`.

**Requirements**:
- Given a fixed package that only the `dev` extra pulls in, should mark it as not shipped and say so in the PR body
- Given a fixed package that only a non-`dev` extra pulls in, should place its floor in that extra, never the base dependencies (an extra exists so most installs don't get it)
- Given a fixed package that the base dependencies pull in, should place its floor in `dependencies` even when an extra pulls it in too

---

## Raise the floor

For each shipped fix, `pyproject.toml` excludes the vulnerable version, then `uv lock` re-locks without moving anything.

**Requirements**:
- Given a direct requirement that still allows the vulnerable version, should require `>=` the fixed version and drop a lower `>=` or `>`, keeping extras and markers
- Given a requirement that already excludes the vulnerable version (such as an exact pin above it), should leave it alone
- Given a transitive package, should add it as its own requirement with the fixed floor

---

## Bump the version

When a shipped fix lands, the sweep commit also moves `__version__` if PyPI already has the current one.

**Requirements**:
- Given the current version is unpublished, should leave it so the fix ships in it (vision.md, Version Bump)
- Given the current version is published, should move a beta or rc to the next number and a final to the next patch
- Given a `.devN` version, should refuse rather than guess
- Given PyPI can't be reached, should fail the step rather than assume either answer

---

## Publish from main

A workflow on each push to `main` dispatches `publish.yml` when a sweep release is waiting, and the dev -> main PR says in advance whether merging it publishes.

**Requirements**:
- Given every non-merge commit since the last `v*` tag is a sweep commit by a `[bot]` author, and `__version__` is neither on PyPI nor tagged, should dispatch `publish.yml` for that version
- Given any other commit since the last tag, should not publish and should say which commit held it back
- Given the version is already on PyPI or tagged, should do nothing (a rerun is harmless)
- Given the dev -> main PR, should say "merging publishes vX" or why it won't

---

## Document

Update `docs/SECURITY-SWEEP.md`, `docs/RELEASE.md` and the workflow header comments.

**Requirements**:
- Given a maintainer reading the sweep docs, should learn when a fix releases itself, when it waits for a hand release, and why a dev-only fix never does

---

## Quality gates

Always the last task of every epic -- nothing is planned after it.

**Requirements**:
- Given the finished epic, should pass `ruff check .` over the whole repo, the complexity and module-budget ratchets, and the coverage floor on the full suite, run as CI runs them (vision.md, Definition of Done)
