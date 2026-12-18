"""The ``lint`` check: the project's own ESLint and Biome (Project lint task, decision 4).

Each package (the root and every npm workspace) is linted from its own folder with its own config:
ESLint when ``eslint.config.*`` is there, Biome when ``biome.json`` or ``biome.jsonc`` is, both when both
are. ESLint reports ``--format json``; Biome reports SARIF, since it marks its JSON reporter experimental.
A project that configures neither linter chose not to lint: a ``skip`` row, not a finding (decision 12).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ._fabric_app_node import (
    ToolCheck,
    node,
    project_tool,
    quoted_output,
    relative,
    run_node,
    skip_rows,
    tool_unapplied,
    worst,
)
from ._fabric_app_package_rules import read_packages

CHECK = "lint"
_ESLINT_CONFIGS = tuple(f"eslint.config.{ext}" for ext in ("js", "mjs", "cjs", "ts", "mts", "cts"))
_BIOME_CONFIGS = ("biome.json", "biome.jsonc")
_LINTERS = {  # name: (config files, its script in node_modules, arguments)
    "eslint": (_ESLINT_CONFIGS, "eslint/bin/eslint.js", ["--format", "json", "."]),
    "biome": (_BIOME_CONFIGS, "@biomejs/biome/bin/biome", ["lint", "--reporter=sarif", "."]),
}
_ESLINT_SEVERITY = {2: "error", 1: "warning"}
_SARIF_SEVERITY = {"error": "error", "warning": "warning", "note": "info", "none": "info"}
NEITHER = ("no eslint.config.* or biome.json in the project or its workspaces, so it configures no linter "
           "(the project's choice)")


def _packages(folder: Path) -> list[Path]:
    found = [folder, *((folder / f.relative).parent for f in read_packages(folder).files)]
    return list(dict.fromkeys(path.resolve() for path in found))


def _configured(package: Path) -> list[str]:
    return [name for name, (configs, _, _) in _LINTERS.items() if any((package / c).is_file() for c in configs)]


def _eslint_findings(stdout: str, folder: Path) -> list[dict[str, Any]]:
    findings = []
    for result in json.loads(stdout):
        file = relative(result["filePath"], folder)
        for message in result.get("messages", []):
            rule = message.get("ruleId") or ("parse" if message.get("fatal") else "eslint")
            severity = "error" if message.get("fatal") else _ESLINT_SEVERITY.get(message.get("severity"), "warning")
            where = f"{file}:{message.get('line', 0)}:{message.get('column', 0)}" if message.get("line") else file
            findings.append({"rule": f"eslint:{rule}", "severity": severity, "object": where,
                             "message": message.get("message", "").strip(), "check": CHECK})
    return findings


def _biome_findings(stdout: str, folder: Path) -> list[dict[str, Any]]:
    findings = []
    for run in json.loads(stdout).get("runs", []):
        for result in run.get("results", []):
            location = (result.get("locations") or [{}])[0].get("physicalLocation", {})
            file = relative(location.get("artifactLocation", {}).get("uri", ""), folder) or "."
            region = location.get("region", {})
            rule = result.get("ruleId") or "biome"
            parse = rule == "parse" or rule.endswith("/parse")
            severity = "error" if parse else _SARIF_SEVERITY.get(result.get("level", "warning"), "warning")
            where = f"{file}:{region['startLine']}:{region.get('startColumn', 0)}" if region.get("startLine") else file
            findings.append({"rule": f"biome:{rule}", "severity": severity, "object": where,
                             "message": result.get("message", {}).get("text", "").strip(), "check": CHECK})
    return findings


_PARSERS = {"eslint": _eslint_findings, "biome": _biome_findings}


def _lint(linter: str, script: Path, package: Path, folder: Path, node_path: str) -> list[dict[str, Any]]:
    """One linter over one package; a config that won't load, or output that isn't the report, is one error."""
    process = run_node(node_path, script, _LINTERS[linter][2], package)
    try:
        return _PARSERS[linter](process.stdout, folder)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        name = relative(str(package), folder)
        return [{"rule": f"{linter}:config", "severity": "error", "object": name if name != "." else "package.json",
                 "check": CHECK, "message": f"{linter} didn't report (exit {process.returncode}): "
                                            f"{quoted_output(process)}"}]


def lint_check(folder: Path) -> ToolCheck:
    """Every configured linter over every package: one finding per diagnostic, one row per package and linter."""
    targets = [(package, linter) for package in _packages(folder) for linter in _configured(package)]
    if not targets:
        return ToolCheck([], skip_rows("lint", ["."], NEITHER, CHECK))
    node_path = node()
    scripts = {(package, linter): project_tool(package, folder, _LINTERS[linter][1]) for package, linter in targets}
    missing = sorted({linter for (_, linter), script in scripts.items() if script is None})
    reason = ("Node isn't installed, so the project's linter can't run; install Node (https://nodejs.org)"
              if node_path is None else
              f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} configured but not in the project's "
              f"node_modules; run npm ci in {folder}" if missing else "")
    if reason:
        objects = [f"{linter} {relative(str(p), folder)}" for p, linter in targets]
        return ToolCheck([tool_unapplied(["the lint check"], " and ".join(missing) or "linter", reason, CHECK)],
                         skip_rows("lint", objects, reason, CHECK))
    findings: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for (package, linter), script in scripts.items():
        found = _lint(linter, script, package, folder, node_path)
        findings += found
        rows.append({"rule": linter, "severity": "", "object": relative(str(package), folder) or ".",
                     "message": f"linted: {len(found)} finding(s)", "status": worst(found), "check": CHECK})
    return ToolCheck(findings, rows)
