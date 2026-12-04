"""Register the real subcommand of each enabled feature flag.

Apart from `_feature_flags` so the flag table stays a leaf: the data-agent
run imports it, and its live workflow's path filter follows every import.
"""

import argparse

from ._feature_flags import is_enabled


def add_enabled_parsers(subs: argparse._SubParsersAction, add_common_flags) -> None:
    """Register each enabled feature's subcommand; `add_disabled_stubs` answers for the rest."""
    if is_enabled("data_agent"):
        from ._data_agent_authoring import add_data_agent_parser
        add_data_agent_parser(subs, add_common_flags)
    if is_enabled("sqldb_test"):
        from ._sqldb_parser import add_sqldb_test_parser
        add_sqldb_test_parser(subs, add_common_flags)
