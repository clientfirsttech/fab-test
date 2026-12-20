"""Find a program on PATH, never in the current folder.

On Windows, unless ``NoDefaultCurrentDirectoryInExePath`` is set, both
``shutil.which`` and ``CreateProcess`` look in the current folder before
PATH, so a ``node.cmd`` or ``git.exe`` in the checkout fab-test checks would
run in place of the real one (Fabric App Static Analysis epic, decision 4).
:func:`find_executable` searches only PATH's absolute folders and always
returns an absolute path, which ``subprocess`` then runs as given.

:func:`run_bounded` is ``subprocess.run`` for a program that starts others,
such as ``npm.cmd`` (``cmd.exe``, then ``node``): on a timeout it stops the
whole tree. ``subprocess.run`` stops only the first program and then, on
Windows, waits with no limit for output pipes the rest still hold open.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

_STOP_GRACE = 10  # seconds to collect what a stopped tree wrote


def _names(name: str, environ: Mapping[str, str], windows: bool) -> list[str]:
    if not windows:
        return [name]
    extensions = [ext for ext in environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if ext]
    if Path(name).suffix.upper() in {ext.upper() for ext in extensions}:
        return [name]
    return [name + ext for ext in extensions]


def find_executable(name: str, environ: Mapping[str, str] = os.environ, windows: bool | None = None) -> str | None:
    """The absolute path of ``name`` in PATH's absolute folders, or None; relative entries such as ``.`` are skipped."""
    windows = sys.platform == "win32" if windows is None else windows
    for folder in environ.get("PATH", "").split(os.pathsep):
        if not folder or not os.path.isabs(folder):
            continue
        for candidate in _names(name, environ, windows):
            path = os.path.join(folder, candidate)
            if os.path.isfile(path) and (windows or os.access(path, os.X_OK)):
                return path
    return None


def _stop_tree(process: subprocess.Popen[str]) -> None:
    if sys.platform == "win32":
        taskkill = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "taskkill.exe")
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run([taskkill, "/F", "/T", "/PID", str(process.pid)], capture_output=True, timeout=30,
                           check=False)
    else:
        with contextlib.suppress(OSError):
            os.killpg(process.pid, signal.SIGKILL)  # type: ignore[attr-defined]  # POSIX only
    process.kill()


def run_bounded(argv: Sequence[str], *, timeout: float, input: str | None = None, cwd: Path | str | None = None,
                env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run ``argv`` with text output captured; past ``timeout``, stop it and everything it started, then raise
    ``subprocess.TimeoutExpired``. stdin is ``input``, or nothing: no program waits on a prompt."""
    with subprocess.Popen(list(argv), stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                          errors="replace", cwd=cwd, env=None if env is None else dict(env),
                          start_new_session=sys.platform != "win32") as process:
        try:
            stdout, stderr = process.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            _stop_tree(process)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.communicate(timeout=_STOP_GRACE)
            raise subprocess.TimeoutExpired(list(argv), timeout) from None
    return subprocess.CompletedProcess(list(argv), process.returncode, stdout, stderr)
