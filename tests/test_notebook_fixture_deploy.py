"""tools/deploy_notebook_fixtures.py: a fixture is committed only as Fabric's own
Git-source export of its table entry (Notebook Hygiene epic, Notebook fixtures).
Runs against an in-memory workspace.

    pytest tests/test_notebook_fixture_deploy.py
"""

import base64
import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.notebook

_REPO = Path(__file__).resolve().parent.parent
_WS = "ws-1"
_STARS = "*" * 20


def _load_tool():
    spec = importlib.util.spec_from_file_location(
        "deploy_notebook_fixtures", _REPO / "tools" / "deploy_notebook_fixtures.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_TOOL = _load_tool()


def _git_source(notebook: dict) -> str:
    """What Fabric's fabricGitSource export of an uploaded ipynb looks like, cell markers and all."""
    lines = ["# Fabric notebook source", ""]
    for cell in notebook["cells"]:
        source = "".join(cell["source"]).splitlines()
        if cell["cell_type"] == "markdown":
            lines += [f"# MARKDOWN {_STARS}", "", *(f"# {line}".rstrip() for line in source)]
        else:
            lines += [f"# CELL {_STARS}", "", *source]
        lines.append("")
    return "\n".join(lines)


# A nested folder of the same name comes first, so only the top-level one may match.
_FOLDERS = (
    {"id": "f-nested", "displayName": "notebook", "parentFolderId": "f-sql"},
    {"id": "f-sql", "displayName": "sql"},
    {"id": "f-notebook", "displayName": "notebook"},
)


class FakeWorkspace:
    """Fabric's items API for one workspace's notebooks, held in memory."""

    def __init__(self, *, rewrite=(), parts=None, folders=_FOLDERS):
        self.items: dict[str, dict] = {}
        self.rewrite, self.parts, self.folders = set(rewrite), parts, folders
        self.created: list[str] = []

    def call(self, method: str, path: str, body: dict | None = None):
        base = f"/workspaces/{_WS}/items"
        if method == "GET" and path == f"/workspaces/{_WS}/folders":
            return {"value": self.folders}
        if method == "GET" and path == f"{base}?type=Notebook":
            return {"value": [{"id": i, "displayName": item["name"], "folderId": item.get("folder")}
                              for i, item in self.items.items()]}
        if method == "POST" and path == base:
            assert body["type"] == "Notebook"
            self.created.append(body["displayName"])
            self._store(f"id-{len(self.items)}", body["displayName"], body["definition"])
            self.items[f"id-{len(self.items) - 1}"]["folder"] = body.get("folderId")
            return None
        item_id, _, action = path.removeprefix(base + "/").partition("/")
        if method == "POST" and action == "updateDefinition":
            folder = self.items[item_id].get("folder")
            self._store(item_id, self.items[item_id]["name"], body["definition"])
            self.items[item_id]["folder"] = folder
            return None
        if method == "POST" and action == "move":
            self.items[item_id]["folder"] = body["targetFolderId"]
            return None
        if method == "POST" and action == "getDefinition?format=fabricGitSource":
            item = self.items[item_id]
            platform = {"metadata": {"type": "Notebook", "displayName": item["name"]}}
            parts = self.parts or {
                "notebook-content.py": item["text"].encode(), ".platform": json.dumps(platform).encode()
            }
            return {"definition": {"parts": [{"path": p, "payload": base64.b64encode(b).decode()}
                                             for p, b in parts.items()]}}
        raise AssertionError(f"unexpected call {method} {path}")

    def _store(self, item_id, name, definition):
        assert definition["format"] == "ipynb"
        text = _git_source(json.loads(base64.b64decode(definition["parts"][0]["payload"])))
        self.items[item_id] = {"name": name, "text": text + "extra = 1\n" if name in self.rewrite else text}


def _exported(root: Path, name: str) -> Path:
    return root / "notebook" / f"{name}.Notebook" / "notebook-content.py"


def test_given_a_new_fixture_should_create_it_and_commit_the_export_and_platform(tmp_path):
    fabric = FakeWorkspace()

    assert _TOOL.round_trip(["NB-10-Pass"], tmp_path, _WS, fabric.call) == 0

    assert fabric.created == ["NB-10-Pass"] and fabric.items["id-0"]["folder"] == "f-notebook"
    platform = json.loads((tmp_path / "notebook" / "NB-10-Pass.Notebook" / ".platform").read_text())
    assert _TOOL.cells_of(_exported(tmp_path, "NB-10-Pass")) == [
        ("markdown", "# Service principal"),
        ("code", 'client_secret = notebookutils.credentials.getSecret("https://kv.vault.azure.net/", "sp")')]
    assert platform["metadata"]["displayName"] == "NB-10-Pass"


def test_given_an_existing_item_should_update_it_not_create_another(tmp_path):
    fabric = FakeWorkspace()
    fabric.items["id-9"] = {"name": "NB-06", "text": "old"}

    assert _TOOL.round_trip(["NB-06"], tmp_path, _WS, fabric.call) == 0

    assert fabric.created == [] and list(fabric.items) == ["id-9"]
    assert "eval(expression)" in fabric.items["id-9"]["text"]
    assert fabric.items["id-9"]["folder"] == "f-notebook"


def test_given_no_top_level_folder_of_that_name_should_fail_before_deploying_anything(tmp_path, capsys):
    fabric = FakeWorkspace(folders=_FOLDERS[:2])

    assert _TOOL.round_trip(["NB-06"], tmp_path, _WS, fabric.call) == 1

    assert fabric.items == {}
    assert "no top-level folder 'notebook'" in capsys.readouterr().out


def test_given_a_committed_export_in_another_language_should_replace_it(tmp_path):
    stale = tmp_path / "notebook" / "NB-06.Notebook" / "notebook-content.sql"
    stale.parent.mkdir(parents=True)
    stale.write_text("-- CELL", encoding="utf-8")

    assert _TOOL.round_trip(["NB-06"], tmp_path, _WS, FakeWorkspace().call) == 0

    assert sorted(path.name for path in stale.parent.iterdir()) == [".platform", "notebook-content.py"]


@pytest.mark.parametrize(
    ("committed", "kept"),
    [('{"config": {"logicalId": "11111111-2222-4333-8444-555555555555"}}', True),
     ('{"config": {"logicalId": "00000000-0000-0000-0000-000000000000"}}', False)],
    ids=["git-identity", "zero-identity"],
)
def test_given_a_committed_platform_should_keep_its_git_identity_over_the_exports_zero_one(
    tmp_path, committed, kept
):
    """The workspace's Git sync gives a fixture a real logicalId; getDefinition always returns zeros."""
    platform = tmp_path / "notebook" / "NB-06.Notebook" / ".platform"
    platform.parent.mkdir(parents=True)
    platform.write_text(committed, encoding="utf-8")

    assert _TOOL.round_trip(["NB-06"], tmp_path, _WS, FakeWorkspace().call) == 0

    assert (platform.read_text(encoding="utf-8") == committed) is kept


def test_given_a_pass_fixture_should_leave_it_deployed(tmp_path):
    fabric = FakeWorkspace()

    assert _TOOL.round_trip(["NB-06", "NB-06-Pass"], tmp_path, _WS, fabric.call) == 0

    assert sorted(item["name"] for item in fabric.items.values()) == ["NB-06", "NB-06-Pass"]


def test_given_an_export_that_differs_from_the_table_should_fail_and_keep_the_committed_one(tmp_path):
    committed = _exported(tmp_path, "NB-06")
    committed.parent.mkdir(parents=True)
    committed.write_text("kept", encoding="utf-8")
    fabric = FakeWorkspace(rewrite={"NB-06"})

    assert _TOOL.round_trip(["NB-06", "NB-02"], tmp_path, _WS, fabric.call) == 1

    assert committed.read_text(encoding="utf-8") == "kept"
    assert _exported(tmp_path, "NB-02").exists()


@pytest.mark.parametrize(
    "paths",
    [[".platform"], ["notebook-content.py"], [".platform", "notebook-content.py", "notebook-content.sql"]],
    ids=["no-content", "no-platform", "two-contents"],
)
def test_given_an_export_not_shaped_like_one_notebook_should_fail_naming_what_came_back(tmp_path, capsys, paths):
    fabric = FakeWorkspace(parts=dict.fromkeys(paths, b"{}"))

    assert _TOOL.round_trip(["NB-06"], tmp_path, _WS, fabric.call) == 1

    expected = f"NB-06: FAILED: NB-06: expected one notebook-content file and a .platform, got {sorted(paths)}"
    assert expected in capsys.readouterr().out
    assert not (tmp_path / "notebook" / "NB-06.Notebook").exists()


def test_given_a_table_cell_should_upload_it_with_its_own_language_and_parameters_tag():
    notebook = json.loads(_TOOL.ipynb(_TOOL.FIXTURES["NB-07-Pass"] + _TOOL.FIXTURES["NB-03"]))

    parameters, lookup, sql = notebook["cells"]
    assert parameters["metadata"]["tags"] == ["parameters"] and "tags" not in lookup["metadata"]
    assert sql["metadata"]["microsoft"]["language"] == "sparksql"
    assert notebook["metadata"]["kernel_info"] == {"name": "synapse_pyspark"}


@pytest.mark.parametrize("argv", [["NOPE-01"], []], ids=["unknown", "none"])
def test_given_no_known_fixture_should_exit_2_before_signing_in(tmp_path, monkeypatch, argv):
    """A tenant ID alone is a half-set service principal, refused without a network call,
    so signing in before the names are checked fails this test instead of reaching Fabric."""
    for name in ("FABRIC_TENANT_ID", "FABRIC_CLIENT_ID", "FABRIC_CLIENT_SECRET",
                 "FABRIC_SERVICE_PRINCIPAL_ID", "FABRIC_SERVICE_PRINCIPAL_SECRET"):
        monkeypatch.delenv(name, raising=False)
    half_set = tmp_path / ".env"
    half_set.write_text("FABRIC_TENANT_ID=not-a-tenant\n", encoding="utf-8")
    flags = ["--workspace", "fab-test-working-area", "--artifact-dir", str(tmp_path), "--env-file", str(half_set)]

    assert _TOOL.main([*flags, *argv]) == 2
