"""The folder name an artifact's results go under.

Results live in ``<output-dir>/<analyzer>/<stem>/``, and a stem is only unique
by luck: ``ACC-03.rdl`` beside ``ACC-03.PaginatedReport/ACC-03.rdl`` share one.
Discovery records the artifacts whose stem collides with another's anywhere in
the scan (not only in the narrowed selection, so it cannot differ between
analyzers), and everything that builds or reads a results path asks ``results_stem``
instead of reading ``.stem``. A stem nobody else shares keeps the plain name,
so every path that worked before still does.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from ._fabric_app_project import app_stem, is_source_project

_SUFFIXED: dict[Path, str] = {}


def artifact_stem(artifact: Path) -> str:
    """The artifact's name without its type. A Rayfin project folder has no type, so ``my.app`` stays whole."""
    return app_stem(artifact) if is_source_project(artifact) else artifact.stem


def _disambiguator(artifact: Path, root: Path) -> str:
    """Eight hex digits from the path relative to ``root``: the same in CI as on a laptop."""
    try:
        relative = artifact.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        relative = artifact.resolve().as_posix()
    return hashlib.sha1(relative.encode("utf-8")).hexdigest()[:8]  # noqa: S324 -- a label, not security


def register_stems(artifacts: Iterable[Path], root: Path) -> None:
    """Record which of ``artifacts`` share a stem. Pass the whole scan, never a narrowed subset."""
    found = list(artifacts)
    counts = Counter(artifact_stem(a) for a in found)
    for artifact in found:
        key = artifact.resolve()
        stem = artifact_stem(artifact)
        if counts[stem] > 1:
            _SUFFIXED[key] = f"{stem}-{_disambiguator(artifact, root)}"
        else:
            _SUFFIXED.pop(key, None)


def results_stem(artifact: Path) -> str:
    """The results folder name for ``artifact``: its stem, suffixed only on a collision."""
    return _SUFFIXED.get(artifact.resolve()) or artifact_stem(artifact)
