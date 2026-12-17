"""The ``fab-test fabric-app`` subparser, registered while its feature flag is on."""

from __future__ import annotations

import argparse
from collections.abc import Callable

from ._fabric_app_checks import CHECK_ENV, CHECKS
from .fab_test_registry import _DEFAULT_FABRIC_APP_RULES


class _RefuseWorkspace(argparse.Action):
    """``--workspace`` is refused with the reason, not as an unrecognized argument."""

    def __call__(self, parser, namespace, values, option_string=None):  # noqa: ARG002 -- argparse's signature
        parser.error(
            f"{option_string} isn't supported yet: fabric-app reads files on disk, not a deployed app. "
            "Run it on the Rayfin source project, or on the .AppBackend folder Git integration commits"
        )


def add_fabric_app_parser(subs: argparse._SubParsersAction, add_common_flags: Callable) -> None:
    """Add ``fabric-app``. Its other spellings work, but help and errors name only this one."""
    app = subs.add_parser("fabric-app", help="Fabric App static analysis — rayfin.yml settings and connectors (Rayfin)")
    for alias in ("fabric_app", "app", "rayfin"):
        subs.choices[alias] = app
    add_common_flags(app, track_artifact_dir_explicit=True)
    app.add_argument("--workspace", "--workspace-id", "--from-workspace", action=_RefuseWorkspace,
                     metavar="NAME_OR_ID", help=argparse.SUPPRESS)
    # dest isn't rules_path: `fab-test all` already uses that for pbir's rules file.
    app.add_argument("--rules-path", default=_DEFAULT_FABRIC_APP_RULES, dest="fabric_app_rules_path",
                     metavar="PATH", help=f"Fabric App rules JSON [default: {_DEFAULT_FABRIC_APP_RULES}]")
    app.add_argument("--base-ref", default=None, metavar="REF",
                     help="Git ref to compare with: VER-03 fails when source changed since REF and package.json's "
                          "version didn't go up (such as origin/main; CI must fetch it). Skipped without it")
    app.add_argument("--check", default=None, metavar="CHECKS",
                     help=f"Comma list of checks to run, replacing the default: {', '.join(CHECKS)} "
                          f"[default: {CHECK_ENV}, then fabric_app.check in fab-test.yml, then every check]")
