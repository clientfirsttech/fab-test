"""fabric-app's flags at the CLI: ``--base-ref`` and ``--check`` checked before any analyzer starts (decision 3).

Another command given either flag is refused naming ``fab-test fabric-app``,
not with argparse's "unrecognized arguments".
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from ._fabric_app_base_ref import BaseRefError, resolve_base_ref
from ._fabric_app_checks import CheckError, resolve_checks
from ._feature_flags import is_enabled

FABRIC_APP_ONLY = {"--base-ref": "REF", "--check": "CHECKS"}  # flags no other command takes
_RUNS_FABRIC_APP = ("fabric_app", "all", "local")


def refused_flag(unknown: list[str]) -> str | None:
    """Why another command can't take a ``fabric-app`` flag, or None: argparse's own message stays for the rest."""
    if not is_enabled("fabric_app"):
        return None
    for token in unknown:
        flag = token.split("=", 1)[0]
        if flag in FABRIC_APP_ONLY:
            usage = f"fab-test fabric-app {flag} {FABRIC_APP_ONLY[flag]}"
            return f"{flag} belongs to fab-test fabric-app alone; run {usage}"
    return None


def _refuse(message: str) -> int:
    print(f"  ✗ fab-test: {message}", file=sys.stderr)
    return 2


def prepare_checks(args: argparse.Namespace) -> int | None:
    """Resolve fabric-app's checks onto ``args.fabric_app_checks``: the flag, the variable, fab-test.yml, then every
    check. ``all`` and ``local`` take the variable and the file but not the flag."""
    if args.analyzer not in _RUNS_FABRIC_APP or not is_enabled("fabric_app"):
        return None
    block = getattr(args, "file_config", {}).get("fabric_app", {})
    try:
        args.fabric_app_checks = resolve_checks(getattr(args, "check", None), dict(os.environ), block)
    except CheckError as exc:
        return _refuse(str(exc))
    return None


def prepare_base_ref(args: argparse.Namespace) -> int | None:
    """Exit 2 before any check runs when ``--base-ref`` names nothing git can compare with."""
    ref = getattr(args, "base_ref", None)
    if ref is None:
        return None
    target = getattr(args, "resolved_target", None)
    where = target.path if target is not None and target.path is not None else Path(args.artifact_dir)
    if not where.is_dir():
        where = where.parent if where.parent.is_dir() else Path(args.artifact_dir)
    try:
        resolve_base_ref(where, ref)
    except BaseRefError as exc:
        return _refuse(f"--base-ref: {exc}")
    return None
