"""SEC-03: gitleaks over the project's files (decision 7).

gitleaks runs in ``dir`` mode from the project folder, never over git
history, so a run is deterministic and each fingerprint is a relative
``path:rule:line`` that a ``.gitleaksignore`` in the project can name on any
machine. It uses its built-in rules plus fab-test's config, which allows
Rayfin's ``pk-`` publishable keys and skips dependencies, build output,
lockfiles and fab-test's own folders. ``--redact`` is always on, and the
report's ``Secret`` and ``Match`` fields are never read, so no value can
reach a finding even if redaction failed.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ._fabric_app_gitleaks import GitleaksUnavailableError

CONFIG = r"""# fab-test's gitleaks config for fabric-app (SEC-03): gitleaks' own rules, plus these allowlists.
[extend]
useDefault = true

[[allowlists]]
description = "Rayfin publishable keys are public by design"
regexTarget = "secret"
regexes = ['''^pk-[A-Za-z0-9]{16,}$''']

[[allowlists]]
description = "Dependencies, build output, lockfiles and fab-test's own folders"
paths = [
  '''(^|[\\/])(node_modules|dist|build|\.output|coverage|\.temp|\.vite|\.agents|\.git|fab-test-results|\.fab-test-[^\\/]*)[\\/]''',
  '''(^|[\\/])(package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb?)$''',
]
"""
_TIMEOUT = 300
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _failure(run: subprocess.CompletedProcess[str]) -> GitleaksUnavailableError:
    lines = [_ANSI.sub("", line).strip() for line in run.stderr.splitlines() if line.strip()]
    detail = f": {lines[-1][:200]}" if lines else ""
    return GitleaksUnavailableError(f"gitleaks stopped with exit {run.returncode}{detail}")


def scan(root: Path, gitleaks: Path) -> list[dict[str, Any]]:
    """Each leak as ``file``, ``line``, ``tool_rule``, ``description`` and ``fingerprint``; never its value."""
    with tempfile.TemporaryDirectory(prefix="fab-test-gitleaks-") as work:
        config, report = Path(work) / "gitleaks.toml", Path(work) / "report.json"
        config.write_text(CONFIG, encoding="utf-8")
        command = [str(gitleaks), "dir", ".", "--config", str(config), "--gitleaks-ignore-path", ".", "--redact",
                   "--no-banner", "--log-level", "error", "--exit-code", "0", "--report-format", "json",
                   "--report-path", str(report)]
        try:
            run = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=_TIMEOUT, check=False)
        except subprocess.TimeoutExpired as exc:
            raise GitleaksUnavailableError(f"gitleaks took over {_TIMEOUT}s on this project") from exc
        except OSError as exc:
            raise GitleaksUnavailableError(f"gitleaks couldn't start ({exc.strerror or type(exc).__name__})") from exc
        if run.returncode != 0 or not report.is_file():
            raise _failure(run)
        leaks = json.loads(report.read_text(encoding="utf-8") or "[]")
    found = [{"file": leak["File"].replace("\\", "/"), "line": leak["StartLine"], "tool_rule": leak["RuleID"],
              "description": leak["Description"], "fingerprint": leak["Fingerprint"].replace("\\", "/")}
             for leak in leaks]
    return sorted(found, key=lambda leak: (leak["file"], leak["line"], leak["tool_rule"]))


def finding(leak: dict[str, Any], severity: str) -> dict[str, Any]:
    """A SEC-03 finding: where, and which gitleaks rule in ``tool_rule``; the value is never included."""
    return {"rule": "SEC-03", "severity": severity, "object": f"{leak['file']}:{leak['line']}",
            "message": f"{leak['description'].rstrip('.')} (gitleaks {leak['tool_rule']}; the value is redacted). "
                       f"Remove it and rotate it; if it isn't a secret, add {leak['fingerprint']} to .gitleaksignore",
            "tool_rule": leak["tool_rule"], "check": "secrets"}
