"""Stand-in tsc, ESLint and Biome for the ``types`` and ``lint`` tests: real Node processes, no mocks.

``install(project, tool)`` writes a script where the project's ``node_modules`` keeps that tool. It
records how it was started (``calls``) and answers as ``answer`` says: stdout, stderr, an exit code,
and files to write relative to the folder it was started in (to prove the copy isolates the project).
The real tools run in tests/test_fabric_app_live.py against `npm ci`-installed fixtures.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

NO_NODE = shutil.which("node") is None
SCRIPTS = {"tsc": "typescript/bin/tsc", "eslint": "eslint/bin/eslint.js", "biome": "@biomejs/biome/bin/biome"}

_SCRIPT = """
const fs = require("fs"), path = require("path");
const tool = %s;
fs.appendFileSync(process.env.FAKE_TOOLS_LOG,
  JSON.stringify({tool, argv: process.argv.slice(2), cwd: process.cwd()}) + "\\n");
const all = JSON.parse(fs.readFileSync(process.env.FAKE_TOOLS_SPEC, "utf8"));
const spec = all[tool] || {};
for (const file of spec.write || []) {
  fs.mkdirSync(path.dirname(path.join(process.cwd(), file)), {recursive: true});
  fs.writeFileSync(path.join(process.cwd(), file), "written by the stand-in");
}
process.stdout.write(spec.stdout || "");
process.stderr.write(spec.stderr || "");
process.exitCode = spec.exit || 0;
"""


def install(project: Path, tool: str, under: Path | None = None) -> Path:
    """The stand-in ``tool`` in ``under``'s node_modules (default: the project root's)."""
    script = (under or project) / "node_modules" / SCRIPTS[tool]
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(_SCRIPT % json.dumps(tool), encoding="utf-8")
    return script


def answer(monkeypatch, tmp_path: Path, **tools: dict) -> Path:
    """What each stand-in prints, exits with and writes; returns the call log."""
    spec, log = tmp_path / "fake-tools.json", tmp_path / "fake-tools.log"
    spec.write_text(json.dumps(tools), encoding="utf-8")
    log.write_text("", encoding="utf-8")
    monkeypatch.setenv("FAKE_TOOLS_SPEC", str(spec))
    monkeypatch.setenv("FAKE_TOOLS_LOG", str(log))
    return log


def calls(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]


def tree_hash(folder: Path) -> str:
    """Every file's path and bytes under ``folder``, node_modules excluded: what a run must not change."""
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in sorted(os.walk(folder)):
        dirnames[:] = sorted(d for d in dirnames if d != "node_modules")
        for name in sorted(filenames):
            path = Path(dirpath, name)
            digest.update(path.relative_to(folder).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()
