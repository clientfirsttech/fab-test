"""Whether this run is in CI, where a check that couldn't run is an error instead of a warning."""

import os

_CI_VARIABLES = ("CI", "GITHUB_ACTIONS", "TF_BUILD")


def under_ci() -> bool:
    """A CI variable that is on: ``CI=false`` and ``CI=0`` are not CI."""
    return any(os.environ.get(name, "").strip().lower() not in ("", "0", "false", "no") for name in _CI_VARIABLES)
