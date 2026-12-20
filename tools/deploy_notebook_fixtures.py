#!/usr/bin/env python3
"""Make the notebook rule fixtures by round-tripping them through a Fabric workspace.

    python tools/deploy_notebook_fixtures.py --workspace fab-test-working-area NB-08 NB-08-Pass
    python tools/deploy_notebook_fixtures.py --workspace fab-test-working-area --all

Each fixture's cells live in ``FIXTURES`` below, the only place a fixture is
written by hand. For each name the tool uploads those cells as an ``.ipynb``
into the workspace's ``notebook`` folder (creating the Notebook item, or
updating it and moving it there if one of that name exists), exports it again
with ``getDefinition?format=fabricGitSource``, and writes what Fabric returns to
``fabric-artifacts/notebook/<name>.Notebook/``: the ``notebook-content.<ext>``
file and the ``.platform``. That is the path the workspace's own Git sync
writes the folder to, so every committed fixture is Fabric's own Git-source
output in the place Fabric puts it, never text typed to look like it.

An export whose cells differ from the table fails the run and leaves the
fixture as it was. Both halves of a pair stay deployed: the live test compares
local and service runs on each of them.

Credentials come from the same ``.fab-test/.env`` search order the CLI uses;
the token is never printed. Deliberately outside ``src/``: maintainer tooling
for committed fixtures, never invoked by fab-test itself and never packaged.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import requests

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from fab_test.scripts._notebook_source import CONTENT_FILES, load_notebook  # noqa: E402
from fab_test.scripts.playwright_validation.fabric_service_client import (  # noqa: E402
    build_fabric_service_client,
)

ARTIFACTS = REPO / "fabric-artifacts"
FOLDER = "notebook"
FABRIC_API = "https://api.fabric.microsoft.com/v1"

Call = Callable[..., Any]
Cell = dict[str, Any]


def code(source: str, language: str = "python", *, parameters: bool = False) -> Cell:
    """A code cell; ``language`` is the cell's own, as Fabric's cell language picker sets it."""
    cell: Cell = {"cell_type": "code", "source": source, "language": language}
    if parameters:
        cell["parameters"] = True
    return cell


def markdown(source: str) -> Cell:
    return {"cell_type": "markdown", "source": source}


_CONFIGURE = '%%configure\n{\n    "driverMemory": "28g"\n}'
_ROW_LIMIT = code("row_limit = 1000")

# Fixture name -> cells. A fixture trips the rule it is named for (and, for the
# pairs in tests/test_notebook_fixtures.py's known extras, only those); its
# -Pass twin is the nearest notebook that doesn't.
FIXTURES: dict[str, list[Cell]] = {
    "NB-01": [_ROW_LIMIT, code(_CONFIGURE)],
    "NB-01-Pass": [code(_CONFIGURE), _ROW_LIMIT],
    "NB-02": [code("def total(values:\n    return sum(values)")],
    "NB-02-Pass": [code("def total(values):\n    return sum(values)")],
    "NB-03": [code("%%sql\nSELECT COUNT(*) AS orders FROM sales", "sparksql")],
    "NB-03-Pass": [code('orders = spark.table("sales").count()')],
    "NB-06": [code('expression = "1 + 1"\nresult = eval(expression)')],
    "NB-06-Pass": [code('expression = "2"\nresult = int(expression)')],
    "NB-07": [code('for name in ["sales", "finance"]:\n    library = notebookutils.variableLibrary.getLibrary(name)')],
    "NB-07-Pass": [
        code('library_name = "sales"', parameters=True),
        code("library = notebookutils.variableLibrary.getLibrary(library_name)"),
    ],
    "NB-08": [code("%%html\n<b>Sales load</b>")],
    "NB-08-Pass": [code('orders = spark.table("sales").count()')],
    "NB-09": [code("%pip install semantic-link-labs\nimport sempy_labs")],
    "NB-09-Pass": [code("import sempy.fabric as fabric")],
    "NB-10": [code('client_secret = "placeholder-not-a-real-secret"')],
    "NB-10-Pass": [
        markdown("# Service principal"),
        code('client_secret = notebookutils.credentials.getSecret("https://kv.vault.azure.net/", "sp")'),
    ],
    "SPK-01": [code('rows = spark.table("sales").collect()')],
    "SPK-01-Pass": [code('preview = spark.table("sales").limit(100)')],
    "SPK-02": [code('partitions = spark.table("sales").rdd.getNumPartitions()')],
    "SPK-02-Pass": [code('columns = spark.table("sales").columns')],
    "SPK-03": [code(
        "from pyspark.sql.functions import col, udf\n"
        "shout = udf(lambda text: text.upper())\n"
        'loud = spark.table("sales").select(shout(col("name")))'
    )],
    "SPK-03-Pass": [code(
        "from pyspark.sql.functions import col, upper\n"
        'loud = spark.table("sales").select(upper(col("name")))'
    )],
    "SPK-04": [code('orders = spark.read.json("Files/raw/orders.json")')],
    "SPK-04-Pass": [code(
        "from pyspark.sql.types import StringType, StructField, StructType\n"
        'order_schema = StructType([StructField("id", StringType())])\n'
        'orders = spark.read.schema(order_schema).json("Files/raw/orders.json")'
    )],
    "SPK-05": [code('spark.conf.set("spark.sql.adaptive.enabled", "false")')],
    "SPK-05-Pass": [code('spark.conf.set("spark.sql.shuffle.partitions", "200")')],
    "SPK-06": [code('spark.table("sales").write.mode("overwrite").csv("Files/export/sales")')],
    "SPK-06-Pass": [code('spark.table("sales").write.mode("overwrite").format("delta").saveAsTable("sales_copy")')],
    "SPK-07": [code('head(sql("SELECT COUNT(*) AS orders FROM sales"))', "r")],
    "SPK-07-Pass": [code('spark.sql("SELECT COUNT(*) AS orders FROM sales").show()')],
    "SPK-08": [code('orders = spark.table("sales").count()\nprint(orders)')],
    "SPK-08-Pass": [code(
        'orders = spark.table("sales").count()\n'
        'logger = spark._jvm.org.apache.log4j.LogManager.getLogger("PySparkLogger")\n'
        'logger.info(f"orders: {orders}")'
    )],
}


class DeployError(Exception):
    """The service refused a request, or returned something else; the message says which."""


def ipynb(cells: list[Cell]) -> bytes:
    """The cells as the nbformat 4 notebook a PySpark notebook in Fabric is."""
    def one(cell: Cell) -> dict[str, Any]:
        out: dict[str, Any] = {
            "cell_type": cell["cell_type"],
            "source": cell["source"].splitlines(keepends=True),
            "metadata": {},
        }
        if cell["cell_type"] == "code":
            out.update(execution_count=None, outputs=[])
            out["metadata"]["microsoft"] = {"language": cell["language"], "language_group": "synapse_pyspark"}
            if cell.get("parameters"):
                out["metadata"]["tags"] = ["parameters"]
        return out

    notebook = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernel_info": {"name": "synapse_pyspark"},
            "language_info": {"name": "python"},
            "microsoft": {"language": "python", "language_group": "synapse_pyspark"},
        },
        "cells": [one(cell) for cell in cells],
    }
    return json.dumps(notebook, indent=1).encode()


def cells_of(path: Path) -> list[tuple[str, str]]:
    """``(cell_type, text)`` per cell of a Git-source export, comment prefixes off markdown."""
    out = []
    for cell in load_notebook(path)["cells"]:
        text = "".join(cell["source"])
        if cell["cell_type"] == "markdown":
            text = "\n".join(line[2:] if line.startswith("# ") else line.removeprefix("#")
                             for line in text.splitlines())
        out.append((cell["cell_type"], text.strip("\n")))
    return out


def expected_cells(name: str) -> list[tuple[str, str]]:
    return [(cell["cell_type"], cell["source"]) for cell in FIXTURES[name]]


def http_call(token: str) -> Call:
    """A ``call(method, path, body=None)`` against the Fabric REST API that waits
    out long-running operations and throttling, and returns the JSON reply (None when empty)."""
    headers = {"Authorization": f"Bearer {token}"}

    def send(method: str, url: str, body: dict | None = None) -> requests.Response:
        while True:
            response = requests.request(method, url, headers=headers, json=body, timeout=60)
            if response.status_code != 429:
                return response
            time.sleep(int(response.headers.get("Retry-After", 30)))

    def call(method: str, path: str, body: dict | None = None) -> Any:
        response = send(method, FABRIC_API + path, body)
        while response.status_code == 202 and "Location" in response.headers:
            time.sleep(int(response.headers.get("Retry-After", 2)))
            operation = send("GET", response.headers["Location"])
            status = operation.json().get("status") if operation.content else None
            if status == "Succeeded":
                response = send("GET", response.headers["Location"] + "/result")
            elif status in ("Failed", "Cancelled"):
                raise DeployError(f"{method} {path}: operation {status.lower()}: {operation.text[:300]}")
        if response.status_code >= 400:
            raise DeployError(f"{method} {path}: HTTP {response.status_code}: {response.text[:300]}")
        return response.json() if response.content else None

    return call


def _definition(cells: list[Cell]) -> dict[str, Any]:
    payload = base64.b64encode(ipynb(cells)).decode()
    return {"format": "ipynb", "parts": [{"path": "artifact.content.ipynb", "payload": payload,
                                          "payloadType": "InlineBase64"}]}


def _notebooks(workspace_id: str, call: Call) -> dict[str, dict[str, Any]]:
    reply = call("GET", f"/workspaces/{workspace_id}/items?type=Notebook")
    return {item["displayName"]: item for item in reply["value"]}


def _folder_id(workspace_id: str, folder: str, call: Call) -> str:
    """The ID of the workspace's top-level folder named ``folder``."""
    for found in call("GET", f"/workspaces/{workspace_id}/folders")["value"]:
        if found["displayName"] == folder and not found.get("parentFolderId"):
            return found["id"]
    raise DeployError(f"the workspace has no top-level folder '{folder}'; create it in Fabric first")


def _deploy(name: str, workspace_id: str, folder_id: str, call: Call) -> dict[str, bytes]:
    """Upload the fixture's cells into the folder; return the Git-source export's parts."""
    items = f"/workspaces/{workspace_id}/items"
    definition = _definition(FIXTURES[name])
    item = _notebooks(workspace_id, call).get(name)
    if item:
        call("POST", f"{items}/{item['id']}/updateDefinition", {"definition": definition})
        if item.get("folderId") != folder_id:
            call("POST", f"{items}/{item['id']}/move", {"targetFolderId": folder_id})
        item_id = item["id"]
    else:
        body = {"displayName": name, "type": "Notebook", "folderId": folder_id, "definition": definition}
        call("POST", items, body)
        item_id = _notebooks(workspace_id, call)[name]["id"]
    reply = call("POST", f"{items}/{item_id}/getDefinition?format=fabricGitSource")
    return {part["path"]: base64.b64decode(part["payload"]) for part in reply["definition"]["parts"]}


def _has_git_identity(platform: bytes) -> bool:
    """Whether a ``.platform`` carries the non-zero ``logicalId`` the workspace's Git sync gives an item.

    getDefinition always returns zeros, so a committed identity is kept over the export's.
    """
    try:
        return UUID(json.loads(platform)["config"]["logicalId"]).int != 0
    except (KeyError, TypeError, ValueError):
        return False


def _round_trip_one(name: str, folder: Path, workspace_id: str, folder_id: str, call: Call) -> str:
    parts = _deploy(name, workspace_id, folder_id, call)
    content = [path for path in parts if path in CONTENT_FILES]
    if len(content) != 1 or ".platform" not in parts:
        raise DeployError(f"{name}: expected one notebook-content file and a .platform, got {sorted(parts)}")
    with tempfile.TemporaryDirectory() as scratch:
        exported = Path(scratch) / content[0]
        exported.write_bytes(parts[content[0]])
        if cells_of(exported) != expected_cells(name):
            raise DeployError(f"{name}: the export's cells differ from FIXTURES; see what Fabric returned")
    folder.mkdir(parents=True, exist_ok=True)
    for stale in CONTENT_FILES:
        (folder / stale).unlink(missing_ok=True)
    (folder / content[0]).write_bytes(parts[content[0]])
    platform = folder / ".platform"
    if not (platform.exists() and _has_git_identity(platform.read_bytes())):
        platform.write_bytes(parts[".platform"])
    return f"exported as {content[0]}"


def round_trip(names: list[str], artifact_dir: Path, workspace_id: str, call: Call, folder: str = FOLDER) -> int:
    """Round-trip each fixture into ``folder``; 0 when every export matched its cells, else 1."""
    try:
        folder_id = _folder_id(workspace_id, folder, call)
    except DeployError as exc:
        print(exc)
        return 1
    failed = False
    for name in names:
        try:
            outcome = _round_trip_one(name, artifact_dir / folder / f"{name}.Notebook", workspace_id, folder_id, call)
        except DeployError as exc:
            failed = True
            outcome = f"FAILED: {exc}"
        print(f"{name}: {outcome}", flush=True)
    return 1 if failed else 0


def _workspace_id(client: Any, name_or_id: str) -> str:
    for workspace in client.list_workspaces():
        if name_or_id in (workspace["id"], workspace["displayName"]):
            return workspace["id"]
    raise DeployError(f"workspace '{name_or_id}' not found, or the service principal can't see it")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="*", help="fixtures to round-trip, e.g. NB-08 NB-08-Pass")
    parser.add_argument("--all", action="store_true", help="every fixture in FIXTURES")
    parser.add_argument("--workspace", required=True, help="workspace name or GUID")
    parser.add_argument("--artifact-dir", type=Path, default=ARTIFACTS)
    parser.add_argument("--folder", default=FOLDER, help="workspace folder and fabric-artifacts subfolder")
    parser.add_argument("--env-file", help="credentials file (default: the CLI's .fab-test/.env search)")
    args = parser.parse_args(argv)
    names = list(FIXTURES) if args.all else args.names
    unknown = [name for name in names if name not in FIXTURES]
    if not names or unknown:
        print(f"no such fixture: {', '.join(unknown)}" if unknown else "name fixtures, or pass --all")
        return 2
    client = build_fabric_service_client(env_file=args.env_file)
    try:
        workspace_id = _workspace_id(client, args.workspace)
    except DeployError as exc:
        print(exc)
        return 2
    return round_trip(names, args.artifact_dir, workspace_id, http_call(client.access_token), args.folder)


if __name__ == "__main__":
    sys.exit(main())
