"""Find artifact folders by suffix, at any depth (Discover From CWD §3).

Discovery used to ask two narrow questions -- what sits directly under
`--artifact-dir`, and what is paired with a `.pbip` -- so a committed
`deployed/Sales.SemanticModel` with no `.pbip` beside it was invisible.
That is exactly the shape of artifacts checked in for CI. The signal that
identifies an artifact is its folder suffix; `.pbip` pairing enriches the
result but no longer decides whether it exists.

Scanning from the working directory makes the exclusion list load-bearing
rather than a nicety. Measured on this repository: a naive recursive scan
returns eight artifacts where three are real, the other five being copies
inside `.claude/worktrees/`. Without pruning, this feature would have
reported every artifact three times on the author's own machine the day
it shipped.

Directories are pruned rather than filtered, so an excluded tree costs
one `stat`, not a walk. `os.walk` is used over `Path.rglob` for exactly
that: `rglob` has no way to say "do not descend".
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NamedTuple

# Never worth walking, and expensive when walked: a virtualenv or a
# node_modules can hold tens of thousands of directories and cannot hold a
# Fabric artifact anyone meant to test. .github and .claude are a different
# reason for the same rule: they hold agent tooling -- skill instructions,
# worked examples, worktrees, scratch config -- not this project's own
# artifacts, so anything suffix-matching found there is documentation about
# the project, never the project itself. fab-test-results is fab-test's own
# default output: its kept exports (`--keep-export`) are copies of deployed
# items, so a run with a different --output-dir rediscovered them and tested
# the same report twice. Only a directory found during the walk is pruned,
# never the walk's root, so `--artifact-dir fab-test-results/export/...`
# still analyzes a kept export on purpose.
EXCLUDED_DIR_NAMES: frozenset[str] = frozenset(
    {
        "fab-test-results",
        ".git",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        "dist",
        "build",
        ".fab-test-tools",
        ".github",
        ".claude",
    }
)


class ScanError(OSError):
    """The scan's root could not be listed."""


def _walk(root: Path):
    """``os.walk`` that raises when ``root`` itself cannot be listed.

    `os.walk` skips an unreadable directory silently. Below the root that is
    right -- one locked folder should not stop discovery -- but at the root
    it turned a failed listing into "no artifacts found" for a tree that has
    them.
    """

    def _onerror(error: OSError) -> None:
        if error.filename is not None and Path(error.filename).resolve() == root:
            raise ScanError(f"could not list {root}: {error.strerror or error}") from error

    return os.walk(root, onerror=_onerror)


def _is_nested_checkout(directory: Path, root: Path) -> bool:
    """Whether ``directory`` is a separate git checkout below ``root``.

    A worktree or a vendored clone holds a `.git` entry -- a directory for
    a clone, a file for a worktree -- and holds its own copy of whatever
    the outer repository contains. Generalised from the guard
    `_pbip_discovery` already applied to `.pbip` files, for the same
    reason and now for every artifact.
    """
    return directory != root and (directory / ".git").exists()


class ScanResult(NamedTuple):
    """What one walk found, and what it refused to walk into.

    `skipped_checkouts` exists because pruning silently makes an empty
    result ambiguous: a caller cannot tell a repository with no artifacts
    from a directory of sibling repositories, every one of which was
    pruned. Only nested checkouts are reported -- `EXCLUDED_DIR_NAMES`
    and caller-supplied `excluded_paths` are not, since naming `.venv`
    tells the caller nothing they can act on.
    """

    artifacts: list[Path]
    skipped_checkouts: list[Path]


def scan(
    root: Path,
    suffixes: Iterable[str],
    *,
    excluded_paths: Iterable[Path] = (),
) -> ScanResult:
    """Walk ``root`` once for directories whose name ends in a suffix.

    ``excluded_paths`` prunes specific trees the caller owns -- the run's
    output directory above all, since analyzer results land in folders
    named after the artifacts that produced them and would otherwise be
    rediscovered as artifacts on the next run.

    A matched directory is not descended into. Fabric artifacts do not
    nest, and `Sales.SemanticModel/definition` is a matched artifact's
    contents rather than another artifact.

    Both lists come from the same walk. Counting the pruned checkouts
    separately would walk twice and give the prune rules a second home to
    drift from.
    """
    root = root.resolve()
    if not root.is_dir():
        return ScanResult([], [])
    suffix_tuple = tuple(suffixes)
    pruned = {path.resolve() for path in excluded_paths}
    artifacts: list[Path] = []
    checkouts: list[Path] = []

    for dirpath, dirnames, _filenames in _walk(root):
        current = Path(dirpath)
        keep: list[str] = []
        for name in sorted(dirnames):
            child = current / name
            if name in EXCLUDED_DIR_NAMES or child in pruned:
                continue
            if _is_nested_checkout(child, root):
                checkouts.append(child)
                continue
            if name.endswith(suffix_tuple):
                artifacts.append(child)
                continue
            keep.append(name)
        dirnames[:] = keep

    return ScanResult(sorted(set(artifacts)), sorted(set(checkouts)))


def find_artifact_dirs(
    root: Path,
    suffixes: Iterable[str],
    *,
    excluded_paths: Iterable[Path] = (),
) -> list[Path]:
    """Return just the artifacts `scan` found, sorted and deduplicated."""
    return scan(root, suffixes, excluded_paths=excluded_paths).artifacts


def find_files_by_suffix(
    root: Path,
    suffix: str,
    *,
    excluded_paths: Iterable[Path] = (),
) -> list[Path]:
    """Walk ``root`` once for files ending in ``suffix``, pruned the same way
    `scan` prunes directories.

    Some file shapes aren't a folder with a Fabric type suffix -- a
    paginated (RDL) report is a flat ``NAME.rdl`` file, a `.pbip` project
    file sits beside its paired folders rather than being one -- so
    `scan`'s directory-suffix matching can't find them. This mirrors
    `scan`'s own pruning (nested checkouts, `EXCLUDED_DIR_NAMES`,
    caller-supplied ``excluded_paths``) rather than walking unfiltered, at
    the cost of a second small walk alongside a suffix-based one -- files
    and directories are different enough shapes of "artifact" that forcing
    them through one walk would obscure both.
    """
    root = root.resolve()
    if not root.is_dir():
        return []
    pruned = {path.resolve() for path in excluded_paths}
    files: list[Path] = []

    for dirpath, dirnames, filenames in _walk(root):
        current = Path(dirpath)
        keep: list[str] = []
        for name in sorted(dirnames):
            child = current / name
            if name in EXCLUDED_DIR_NAMES or child in pruned:
                continue
            if _is_nested_checkout(child, root):
                continue
            keep.append(name)
        dirnames[:] = keep
        files.extend(current / name for name in filenames if name.endswith(suffix))

    return sorted(set(files))


def find_matching_dirs(
    root: Path, matches: Callable[[Path], bool], *, excluded_paths: Iterable[Path] = ()
) -> list[Path]:
    """Return the folders ``matches`` accepts, ``root`` included, pruned like `scan`.

    For an artifact known by the files it holds instead of its name: a Rayfin
    project is often the repository itself. A match is not descended into. Also
    prunes ``.agents``, where Rayfin keeps example projects.
    """
    root = root.resolve()
    if not root.is_dir():
        return []
    if matches(root):
        return [root]
    pruned = {path.resolve() for path in excluded_paths}
    found: list[Path] = []
    for dirpath, dirnames, _filenames in _walk(root):
        children = [Path(dirpath) / name for name in sorted(dirnames)
                    if name not in EXCLUDED_DIR_NAMES and name != ".agents"]
        children = [child for child in children if child not in pruned and not _is_nested_checkout(child, root)]
        matched = [child for child in children if matches(child)]
        found += matched
        dirnames[:] = [child.name for child in children if child not in matched]
    return found


def find_rdl_files(
    root: Path,
    *,
    excluded_paths: Iterable[Path] = (),
) -> list[Path]:
    """Return every ``.rdl`` file under ``root``, pruned like `scan`."""
    return find_files_by_suffix(root, ".rdl", excluded_paths=excluded_paths)


def find_skipped_checkouts(root: Path) -> list[Path]:
    """The nested git checkouts a scan of ``root`` refuses to walk into.

    A second walk, run only when a caller has to explain a result that
    came back empty. It shares `scan` rather than restating the prune
    rule, so the explanation cannot drift from the behaviour it
    describes. No suffix is passed, so nothing is collected but the
    checkouts themselves.
    """
    return scan(root, ()).skipped_checkouts
