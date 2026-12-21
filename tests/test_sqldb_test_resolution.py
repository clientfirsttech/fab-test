"""Resolve sqldb-test's targets to deployed SQL databases (sqldb-t-test epic, Resolve Targets).

The Fabric client and the GET are stubbed; no token is acquired and no SQL
connection is opened. The live path is tests/test_sqldb_test_live.py (Live
Test task, blocked on the example repository).
"""

import json
from pathlib import Path

import pytest

from fab_test.scripts import _feature_flags as flags
from fab_test.scripts import _sqldb_run
from fab_test.scripts._fabric_get import FabricGetError
from fab_test.scripts._service_export import ServiceExportError
from fab_test.scripts._target import select_target
from fab_test.scripts.fab_test_parser import build_parser
from fab_test.scripts.playwright_validation.fabric_service_client import FabricServiceClientError

pytestmark = pytest.mark.sqldb_test

_WS = "11111111-1111-1111-1111-111111111111"
_ORDERS = "22222222-2222-2222-2222-222222222222"
_ORDERS_TWIN = "33333333-3333-3333-3333-333333333333"
_BILLING = "44444444-4444-4444-4444-444444444444"


class _Client:
    access_token = "tok"

    def __init__(self, items, workspaces=None):
        self.items = items
        self.workspaces = [{"id": _WS, "displayName": "Dev"}] if workspaces is None else workspaces

    def list_workspaces(self):
        if isinstance(self.workspaces, Exception):
            raise self.workspaces
        return self.workspaces

    def list_items(self, workspace_id, item_type):
        assert (workspace_id, item_type) == (_WS, "SQLDatabase")
        return [{"id": i, "displayName": n, "type": item_type} for n, i in self.items]


@pytest.fixture
def fabric(monkeypatch, tmp_path):
    """A workspace with Orders and Billing; ``state`` records each GET and serves each answer."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(flags.env_var("sqldb_test"), "1")
    for var in ("FABRIC_WORKSPACE_ID", "CI", "GITHUB_ACTIONS", "TF_BUILD"):
        monkeypatch.delenv(var, raising=False)
    state = {"items": [("Orders", _ORDERS), ("Billing", _BILLING)], "gets": [], "answers": {}, "clients": 0}

    def _client(_args):
        state["clients"] += 1
        return _Client(state["items"], state.get("workspaces"))

    def _get_json(url, token, *, budget):
        state["gets"].append(url)
        item_id = url.rsplit("/", 1)[1]
        answer = state["answers"].get(item_id, {"properties": {"serverFqdn": f"{item_id}.database.fabric.microsoft.com",
                                                                "databaseName": f"db-{item_id}"}})
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(_sqldb_run, "_client", _client)
    monkeypatch.setattr(_sqldb_run, "get_json", _get_json)
    return state


def _folder(root: Path, folder: str, display: str | None = None) -> Path:
    path = root / f"{folder}.SQLDatabase"
    path.mkdir(parents=True)
    if display is not None:
        (path / ".platform").write_text(json.dumps({"metadata": {"type": "SQLDatabase", "displayName": display}}),
                                        encoding="utf-8")
    return path


def _discover(root: Path, *argv: str) -> dict:
    """Run discovery from ``root`` (the working directory); pass --artifact-dir to make it explicit."""
    args = build_parser().parse_args(["sqldb-test", "--output-dir", str(root / "out"), *argv])
    args.analyzer = "sqldb_test"
    args.resolved_target = select_target(args.target, args.artifact, default_type="SQLDatabase")
    args.resolved_mode = _sqldb_run.resolve_sqldb_mode(args)
    paths = _sqldb_run.discover_sqldb_databases(args)
    return {path.name: args.sqldb_test_databases[path] for path in paths}


def test_given_a_local_folder_should_resolve_its_deployed_database_by_display_name(tmp_path, fabric):
    _folder(tmp_path, "orders-folder", display="Orders")

    found = _discover(tmp_path, "--workspace", "Dev", "--artifact-dir", str(tmp_path))

    assert found == {"orders-folder.SQLDatabase": _sqldb_run.Database(
        "Orders", _ORDERS, f"{_ORDERS}.database.fabric.microsoft.com", f"db-{_ORDERS}", workspace="Dev")}


@pytest.mark.parametrize(("listing", "label"), [([{"id": _WS, "displayName": "Dev"}], "Dev"),
                                                 ([], _WS), (FabricServiceClientError("403"), _WS)])
def test_given_a_workspace_guid_should_label_it_by_display_name_when_fabric_lists_it(tmp_path, fabric, listing,
                                                                                    label):
    """The report heading names the workspace; a GUID stands in when Fabric can't say its name."""
    fabric["workspaces"] = listing

    found = _discover(tmp_path, f"{_WS}.Workspace/Orders.SQLDatabase")

    assert found["Orders.SQLDatabase"].workspace == label


def test_given_no_platform_file_should_pair_by_the_folder_name(tmp_path, fabric):
    _folder(tmp_path, "Billing")

    found = _discover(tmp_path, "--workspace", "Dev", "--artifact-dir", str(tmp_path))

    assert found["Billing.SQLDatabase"].item_id == _BILLING


def test_given_a_local_folder_with_no_deployed_match_should_say_so_naming_the_workspace(tmp_path, fabric):
    _folder(tmp_path, "Ledger", display="Ledger")

    found = _discover(tmp_path, "--workspace", "Dev", "--artifact-dir", str(tmp_path))

    assert found["Ledger.SQLDatabase"].problem == (
        f"No SQL database named 'Ledger' in workspace {_WS}. Closest candidates: Orders, Billing.")
    assert fabric["gets"] == []


def test_given_two_local_folders_with_one_display_name_should_pair_neither(tmp_path, fabric):
    _folder(tmp_path, "a", display="Orders")
    _folder(tmp_path, "b", display="orders")

    found = _discover(tmp_path, "--workspace", "Dev", "--artifact-dir", str(tmp_path))

    assert {name: db.problem.split(":")[0] for name, db in found.items()} == {
        "a.SQLDatabase": "2 local folders are named 'Orders'", "b.SQLDatabase": "2 local folders are named 'orders'"}
    assert fabric["gets"] == []


def test_given_two_deployed_databases_with_one_name_should_ask_for_the_guid(tmp_path, fabric):
    fabric["items"].append(("orders", _ORDERS_TWIN))
    _folder(tmp_path, "Orders", display="Orders")

    found = _discover(tmp_path, "--workspace", "Dev", "--artifact-dir", str(tmp_path))

    assert found["Orders.SQLDatabase"].problem == (
        f"2 SQL databases are named 'Orders' in workspace {_WS}: {_ORDERS}, {_ORDERS_TWIN}. "
        "Pass the database's GUID as the target.")


def test_given_workspace_alone_should_test_every_deployed_database_and_ignore_local_folders(tmp_path, fabric):
    _folder(tmp_path, "Ledger", display="Ledger")

    found = _discover(tmp_path, "--workspace", "Dev")

    assert sorted((db.name, db.item_id) for db in found.values()) == [("Billing", _BILLING), ("Orders", _ORDERS)]


@pytest.mark.parametrize(("count", "flags_", "refused"), [(50, (), False), (51, (), True), (51, ("--all",), False)])
def test_given_more_than_50_deployed_databases_should_need_all(tmp_path, fabric, count, flags_, refused):
    fabric["items"] = [(f"db{n}", f"{n:08d}-0000-0000-0000-000000000000") for n in range(count)]

    if refused:
        with pytest.raises(ServiceExportError) as exc:
            _discover(tmp_path, "--workspace", "Dev", "--dry-run", *flags_)
        assert (exc.value.code, str(exc.value)) == (
            2, f"Workspace {_WS} has 51 SQL databases; pass --all to test every one, or name one as the target.")
    else:
        assert len(_discover(tmp_path, "--workspace", "Dev", "--dry-run", *flags_)) == count


def test_given_a_workspace_target_by_guid_should_test_only_that_database(tmp_path, fabric):
    _folder(tmp_path, "Orders", display="Orders")

    found = _discover(tmp_path, f"Dev.Workspace/{_BILLING}.SQLDatabase")

    assert [(db.name, db.item_id) for db in found.values()] == [("Billing", _BILLING)]
    assert list(found) == ["Billing.SQLDatabase"]  # results and the summary name the database, not its GUID


def test_given_an_answer_without_the_server_should_say_what_came_back(tmp_path, fabric):
    fabric["answers"][_ORDERS] = {"properties": {"databaseName": "x"}, "id": _ORDERS}

    found = _discover(tmp_path, "Dev.Workspace/Orders.SQLDatabase")

    assert found["Orders.SQLDatabase"].problem == (
        "Fabric answered without properties.serverFqdn for SQL database 'Orders' (it sent: id, properties); "
        "its API may have changed.")


def test_given_a_failed_lookup_should_carry_the_services_sentence(tmp_path, fabric):
    fabric["answers"][_ORDERS] = FabricGetError("api.fabric.microsoft.com answered HTTP 403: Forbidden.")

    found = _discover(tmp_path, "Dev.Workspace/Orders.SQLDatabase")

    assert found["Orders.SQLDatabase"].problem == "api.fabric.microsoft.com answered HTTP 403: Forbidden."


def test_given_dry_run_on_local_folders_should_name_them_without_calling_fabric(tmp_path, fabric):
    _folder(tmp_path, "Orders", display="Orders")

    found = _discover(tmp_path, "--workspace", "Dev", "--artifact-dir", str(tmp_path), "--dry-run")

    assert [db.name for db in found.values()] == ["Orders"]
    assert (fabric["clients"], fabric["gets"]) == (0, [])


def test_given_dry_run_with_workspace_alone_should_list_without_resolving_connections(tmp_path, fabric):
    found = _discover(tmp_path, "--workspace", "Dev", "--dry-run")

    assert sorted(db.name for db in found.values()) == ["Billing", "Orders"]
    assert fabric["gets"] == []


def test_given_an_empty_workspace_should_say_the_workspace_has_none_not_that_a_folder_is_empty(tmp_path, fabric,
                                                                                                 capsys):
    from fab_test.scripts.fab_test_execution import _report_no_artifacts

    fabric["items"] = []
    args = build_parser().parse_args(["sqldb-test", "--workspace", "Dev", "--output-dir", str(tmp_path / "out")])
    args.analyzer, args.resolved_target = "sqldb_test", None
    args.resolved_mode = _sqldb_run.resolve_sqldb_mode(args)

    assert _sqldb_run.discover_sqldb_databases(args) == []
    _report_no_artifacts("sqldb_test", "*.SQLDatabase", args, emit_own_json=False)

    assert capsys.readouterr().out.strip() == f"⚠ fab-test sqldb_test: workspace {_WS} has no SQL databases to test"


def test_given_no_workspace_anywhere_should_refuse_naming_where_to_set_one(tmp_path, fabric):
    with pytest.raises(_sqldb_run.ModeError, match=r"^sqldb-test needs --workspace NAME_OR_ID, FABRIC_WORKSPACE_ID"):
        _discover(tmp_path)
