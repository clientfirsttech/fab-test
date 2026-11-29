#!/usr/bin/env python3
"""Plan and describe the daily security sweep's fix (Security Sweep epic).

    pip-audit ... --format json -o before.json
    uv lock $(python tools/security_sweep.py plan before.json)
    pip-audit ... --format json -o after.json
    python tools/security_sweep.py report before.json after.json --out report.json
    python tools/security_sweep.py auto-merge rules.json     # prints true|false

Maintainer tooling outside ``src/``, never packaged. Its only caller is
``.github/workflows/security-sweep.yml``; delete this script if that
workflow goes.

Exit codes: 0 done (including "nothing to fix"), 2 an input isn't what it
should be -- never "nothing to fix" on output we couldn't read.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from packaging.version import InvalidVersion, Version

ISSUE_TITLE = "Security sweep: known vulnerabilities without an automatic fix"


class SweepError(Exception):
    pass


@dataclass
class Plan:
    upgrades: dict[str, tuple[str, str]] = field(default_factory=dict)  # name -> (installed, target)
    unfixable: list[tuple[str, str, str]] = field(default_factory=list)  # (name, version, advisory id)


def load_audit(path: Path) -> dict:
    try:
        audit = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SweepError(f"{path} is not pip-audit JSON (--format json): {exc}") from exc
    if not isinstance(audit, dict) or not isinstance(audit.get("dependencies"), list):
        raise SweepError(f"{path} is not pip-audit JSON (--format json): no 'dependencies' list")
    return audit


def _audited(audit: dict) -> list[dict]:
    return [dep for dep in audit["dependencies"] if "skip_reason" not in dep]


def _version(text: str) -> Version | None:
    try:
        return Version(text)
    except InvalidVersion:
        return None


def fixes(version: Version, fixed_in: list[Version]) -> bool:
    """Whether `version` is past an advisory fixed in each of `fixed_in` (one per release line).

    pip-audit gives only the fixed versions, not where each line's flaw
    began, so a release line is major.minor: 2.0.3 is below the 2.0 line's
    fix 2.0.7 even though it is above 1.26.18. The second audit checks the
    guess.
    """
    if not any(f <= version for f in fixed_in):
        return False
    later = [f for f in fixed_in if f > version]
    return not later or min(later).release[:2] != version.release[:2]


def _parsed(versions: list[str]) -> list[Version]:
    return [v for v in map(_version, versions) if v is not None]


def plan(audit: dict) -> Plan:
    result = Plan()
    for dep in _audited(audit):
        installed = _version(dep["version"])
        advisories = {v["id"]: _parsed(v.get("fix_versions", [])) for v in dep.get("vulns", [])}
        if not advisories or installed is None:
            continue
        # Lowest first, the installed major version before the next.
        candidates = sorted({f for fs in advisories.values() for f in fs if f > installed},
                            key=lambda v: (v.major != installed.major, v))
        target = next((c for c in candidates if all(fixes(c, fs) for fs in advisories.values())), None)
        if target is None:
            best = max(candidates, default=installed)
            result.unfixable += [(dep["name"], dep["version"], vid)
                                 for vid, fs in advisories.items() if not fixes(best, fs)]
        else:
            result.upgrades[dep["name"]] = (dep["version"], str(target))
    return result


def upgrade_args(fix: Plan) -> list[str]:
    return [f"--upgrade-package={name}=={target}" for name, (_, target) in sorted(fix.upgrades.items())]


def _vulns(audit: dict) -> dict[str, tuple[str, dict[str, dict]]]:
    """{name: (version, {advisory id: advisory})} for every audited package."""
    return {dep["name"]: (dep["version"], {v["id"]: v for v in dep.get("vulns", [])}) for dep in _audited(audit)}


def _label(vuln: dict) -> str:
    aliases = vuln.get("aliases") or []
    return f"{vuln['id']} ({', '.join(aliases)})" if aliases else vuln["id"]


def _major(text: str) -> int | None:
    version = _version(text)
    return version.major if version else None


def report(before: dict, after: dict) -> dict:
    old, new = _vulns(before), _vulns(after)
    fixed = []
    for name, (version, vulns) in sorted(old.items()):
        new_version, still = new.get(name, ("removed", {}))  # the lock dropped it
        closes = sorted(set(vulns) - set(still))
        if closes and new_version != version:
            fixed.append({"name": name, "from": version, "to": new_version, "closes": closes})
    remaining = [(name, version, vuln) for name, (version, vulns) in sorted(new.items()) for vuln in vulns.values()]
    skipped = [f"`{dep['name']}` ({dep['skip_reason']})" for dep in after["dependencies"] if "skip_reason" in dep]

    rows = ["| Package | From | To | Closes |", "|---|---|---|---|"]
    for fix in fixed:
        moved = fix["to"] != "removed" and _major(fix["to"]) != _major(fix["from"])
        major = " **(new major version)**" if moved else ""
        labels = "<br>".join(_label(old[fix["name"]][1][vid]) for vid in fix["closes"])
        rows.append(f"| `{fix['name']}` | {fix['from']} | {fix['to']}{major} | {labels} |")
    closed = sum(len(f["closes"]) for f in fixed)
    names = ", ".join(f["name"] for f in fixed)
    pr_body = "\n".join([
        ("The daily security sweep found known vulnerabilities in versions `uv.lock` pins on `dev`, "
         "and moved each package to the lowest version that fixes them."), "", *rows, "",
        f"Still open after this lock: {len(remaining)} (see the issue \"{ISSUE_TITLE}\")." if remaining
        else "Nothing known is left open.",
        *([f"Not audited: {'; '.join(skipped)}"] if skipped else []), "",
        "`build.yml` runs on this PR. A new major version can break the package; read its changelog before merging.",
    ])

    issue_body = None
    if remaining:
        lines = ["| Package | Installed | Advisory | Fixed in |", "|---|---|---|---|"]
        lines += [f"| `{name}` | {version} | {vuln['id']} | {', '.join(vuln.get('fix_versions') or []) or 'none yet'} |"
                  for name, version, vuln in remaining]
        issue_body = "\n".join([
            ("The daily security sweep couldn't fix these by locking a newer version: no release fixes them yet, "
             "or a constraint in `pyproject.toml` or another package holds the version back. A package with "
             "one advisory nobody has fixed yet keeps its version, so its other advisories wait too."), "", *lines, "",
            "The sweep updates this issue on each run, and closes it once `dev`'s `uv.lock` has none left.",
        ])

    return {
        "fixed": fixed,
        "remaining": [{"name": n, "version": v, "id": vuln["id"]} for n, v, vuln in remaining],
        "pr_title": (f"fix(deps): patch {closed} known vulnerabilit{'y' if closed == 1 else 'ies'} in {names}"
                     if fixed else ""),
        "pr_body": pr_body,
        "issue_title": ISSUE_TITLE,
        "issue_body": issue_body,
    }


def auto_merge_allowed(rules: list[dict]) -> bool:
    """True only when dev's rules require status checks, so auto-merge waits for build.yml."""
    return any(rule.get("type") == "required_status_checks" for rule in rules)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("plan", help="print the uv lock arguments, one per line").add_argument("audit", type=Path)
    rep = sub.add_parser("report", help="write the PR and issue text as JSON")
    rep.add_argument("before", type=Path)
    rep.add_argument("after", type=Path)
    rep.add_argument("--out", type=Path, required=True)
    sub.add_parser("auto-merge", help="print true if dev's rules require checks").add_argument("rules", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            for arg in upgrade_args(plan(load_audit(args.audit))):
                print(arg)
        elif args.command == "report":
            result = report(load_audit(args.before), load_audit(args.after))
            args.out.write_text(json.dumps(result, indent=1), encoding="utf-8")
        else:
            rules = json.loads(args.rules.read_text(encoding="utf-8"))
            print("true" if auto_merge_allowed(rules) else "false")
    except SweepError as exc:
        print(f"security_sweep: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
