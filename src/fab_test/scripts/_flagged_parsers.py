"""Subparsers for feature-flagged analyzers, registered only while their flag is on.

``fab_test_parser.build_parser`` calls ``add_flagged_parsers`` once; a feature
that is off gets ``_feature_flags``' stub instead. Each builder lives with its
feature, so adding one here costs ``fab_test_parser.py`` (at its size ceiling)
nothing.
"""

import argparse
from collections.abc import Callable

from ._feature_flags import is_enabled
from ._service_flags import add_service_flags, add_workspace_flag
from .fab_test_registry import _DEFAULT_NOTEBOOK_RULES


def _add_notebook_parser(subs: argparse._SubParsersAction, add_common_flags: Callable) -> None:
    notebook = subs.add_parser(
        "notebook", help="Fabric notebook static analysis — structure, coverage and Spark rules (.Notebook)"
    )
    add_common_flags(notebook, track_artifact_dir_explicit=True)
    add_workspace_flag(notebook)
    add_service_flags(notebook)
    # dest is notebook_rules_path, not rules_path: `fab-test all` already uses rules_path for pbir's rules file.
    notebook.add_argument("--rules-path", default=_DEFAULT_NOTEBOOK_RULES, dest="notebook_rules_path",
                          metavar="PATH", help=f"Notebook rules JSON [default: {_DEFAULT_NOTEBOOK_RULES}]")


def _add_data_agent_parser(subs: argparse._SubParsersAction, add_common_flags: Callable) -> None:
    from ._data_agent_authoring import add_data_agent_parser  # imported only when enabled

    add_data_agent_parser(subs, add_common_flags)


def _add_fabric_app_parser(subs: argparse._SubParsersAction, add_common_flags: Callable) -> None:
    from ._fabric_app_parser import add_fabric_app_parser  # imported only when enabled

    add_fabric_app_parser(subs, add_common_flags)


def _add_sqldb_test_parser(subs: argparse._SubParsersAction, add_common_flags: Callable) -> None:
    from ._sqldb_parser import add_sqldb_test_parser  # imported only when enabled

    add_sqldb_test_parser(subs, add_common_flags)


_BUILDERS = {
    "data_agent": _add_data_agent_parser, "notebook": _add_notebook_parser, "fabric_app": _add_fabric_app_parser,
    "sqldb_test": _add_sqldb_test_parser,
}


def add_flagged_parsers(subs: argparse._SubParsersAction, add_common_flags: Callable) -> None:
    """Register each flagged analyzer's subparser whose flag is on."""
    for name, build in _BUILDERS.items():
        if is_enabled(name):
            build(subs, add_common_flags)
