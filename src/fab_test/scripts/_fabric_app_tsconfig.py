"""TS-01 and TS-02 over the project's tsconfig files.

The checks start at the root ``tsconfig.json`` and follow its ``references``,
as ``tsc -b`` does. Each project's options are merged along its ``extends``
chain, so a finding names the file that decides the value: the one that sets
it, or, when none does, the base every file in the chain inherits from.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, NamedTuple

from ._fabric_app_config_rules import Hit

_RULES = ("TS-01", "TS-02")
_LEGACY_DECORATORS = ("experimentalDecorators", "emitDecoratorMetadata")


class TsconfigError(ValueError):
    """A tsconfig can't be read or followed; the message says which and why."""


class _Setting(NamedTuple):
    value: Any
    file: str
    line: int


class _Project(NamedTuple):
    options: dict[str, _Setting]
    base: str  # the file at the top of the extends chain
    compiles: bool  # False for a solution file (``"files": []``) that only lists references


def strip_jsonc(text: str) -> str:
    """JSON from tsconfig's JSONC: comments become spaces, so line numbers hold; trailing commas go."""
    out: list[str] = []
    position, length = 0, len(text)
    while position < length:
        char = text[position]
        if char == '"':
            end = position + 1
            while end < length and text[end] != '"':
                end += 2 if text[end] == "\\" else 1
            out.append(text[position:end + 1])
            position = end + 1
        elif text.startswith("//", position):
            end = text.find("\n", position)
            position = length if end < 0 else end
        elif text.startswith("/*", position):
            end = text.find("*/", position + 2)
            end = length if end < 0 else end + 2
            out.append(re.sub(r"[^\n]", " ", text[position:end]))
            position = end
        elif char == ",":
            following = re.match(r"\s*([}\]])", text[position + 1:])
            out.append(" " if following else ",")
            position += 1
        else:
            out.append(char)
            position += 1
    return "".join(out)


class _Reader:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self._cache: dict[Path, tuple[dict[str, Any], str]] = {}

    def name(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else path.name

    def read(self, path: Path) -> tuple[dict[str, Any], str]:
        if path not in self._cache:
            try:
                text = path.read_text(encoding="utf-8-sig")
                data = json.loads(strip_jsonc(text))
            except OSError as exc:
                raise TsconfigError(f"{self.name(path)} could not be read") from exc
            except ValueError as exc:
                raise TsconfigError(f"{self.name(path)} isn't valid JSON") from exc
            if not isinstance(data, dict):
                raise TsconfigError(f"{self.name(path)} isn't a JSON object")
            self._cache[path] = (data, text)
        return self._cache[path]

    def extends(self, path: Path, spec: Any) -> Path:
        if not isinstance(spec, str) or not spec:
            raise TsconfigError(f"{self.name(path)} has an extends that isn't a path")
        if spec.startswith(".") or Path(spec).is_absolute():
            target = (path.parent / spec).resolve()
            target = target if target.suffix == ".json" or target.is_file() else target.with_name(target.name + ".json")
            if not target.is_file():
                raise TsconfigError(f"{self.name(path)} extends {spec!r}, which doesn't exist")
            return target
        for folder in (path.parent, *path.parent.parents):
            candidate = folder / "node_modules" / spec
            for target in (candidate, candidate.with_name(candidate.name + ".json"), candidate / "tsconfig.json"):
                if target.is_file():
                    return target.resolve()
            if folder == self.root:
                break
        raise TsconfigError(f"{self.name(path)} extends {spec!r}, which isn't installed; run npm ci in the project")

    def project(self, path: Path) -> _Project:
        chain, seen = [path.resolve()], {path.resolve()}
        while True:
            data, _text = self.read(chain[-1])
            parents = data.get("extends")
            parents = parents if isinstance(parents, list) else [parents] if parents is not None else []
            if not parents:
                break
            if len(parents) > 1:  # TypeScript 5's array form: later entries win, as later files in a chain do
                raise TsconfigError(f"{self.name(chain[-1])} extends several files, which fab-test doesn't follow yet")
            parent = self.extends(chain[-1], parents[0])
            if parent in seen:
                raise TsconfigError(f"{self.name(parent)} extends itself through {self.name(chain[-1])}")
            seen.add(parent)
            chain.append(parent)
        options: dict[str, _Setting] = {}
        for file in reversed(chain):
            data, text = self.read(file)
            compiler = data.get("compilerOptions")
            for key, value in (compiler if isinstance(compiler, dict) else {}).items():
                match = re.search(rf'"{re.escape(key)}"\s*:', text)
                options[key] = _Setting(value, self.name(file), text.count("\n", 0, match.start()) + 1 if match else 1)
        data, _text = self.read(path)
        compiles = not (data.get("files") == [] and "include" not in data)
        return _Project(options, self.name(chain[-1]), compiles)

    def projects(self) -> list[_Project]:
        """The root tsconfig and every project its references reach."""
        return [self.project(path) for path in self.paths()]

    def paths(self) -> list[Path]:
        """The root tsconfig's path and every tsconfig its references reach, root first."""
        start = self.root / "tsconfig.json"
        if not start.is_file():
            raise TsconfigError("the project has no tsconfig.json at its root")
        waiting, seen, found = [start.resolve()], set(), []
        while waiting:
            path = waiting.pop(0)
            if path in seen:
                continue
            seen.add(path)
            found.append(path)
            data, _text = self.read(path)
            references = data.get("references")
            for reference in references if isinstance(references, list) else []:
                target = (path.parent / str(reference.get("path", "") if isinstance(reference, dict) else "")).resolve()
                target = target / "tsconfig.json" if target.is_dir() else target
                if target.is_file():
                    waiting.append(target)
        return found


def _strict(project: _Project) -> Hit | None:
    setting = project.options.get("strict")
    if setting is None:
        return Hit("TS-01", 1, "strict mode is never turned on; add \"strict\": true to compilerOptions", project.base)
    if setting.value is not True:
        return Hit("TS-01", setting.line, f"compilerOptions.strict is {json.dumps(setting.value)}; set it to true",
                   setting.file)
    return None


def _decorators(project: _Project, uses_rayfin_core: bool) -> list[Hit]:
    hits = [
        Hit("TS-02", setting.line, f"compilerOptions.{key} is on; Rayfin uses standard decorators, so remove it",
            setting.file)
        for key in _LEGACY_DECORATORS
        if (setting := project.options.get(key)) is not None and setting.value is True
    ]
    lib = project.options.get("lib")
    libraries = {str(entry).lower() for entry in lib.value} if lib and isinstance(lib.value, list) else set()
    if uses_rayfin_core and "esnext.decorators" not in libraries:
        hits.append(Hit("TS-02", lib.line if lib else 1, "@microsoft/rayfin-core's decorators need "
                        "\"ESNext.Decorators\" in compilerOptions.lib", lib.file if lib else project.base))
    return hits


def tsconfig_hits(root: Path, *, uses_rayfin_core: bool) -> tuple[list[Hit], dict[str, str]]:
    """``(hits, {rule: why it was skipped})`` for TS-01 and TS-02, one hit per deciding line."""
    try:
        projects = [project for project in _Reader(root).projects() if project.compiles]
    except (TsconfigError, RecursionError) as exc:
        return [], dict.fromkeys(_RULES, str(exc) if isinstance(exc, TsconfigError) else "tsconfig nests too deeply")
    hits = [hit for project in projects for hit in [_strict(project), *_decorators(project, uses_rayfin_core)] if hit]
    return list(dict.fromkeys(hits)), {}


def reference_graph(root: Path) -> list[Path]:
    """``root``'s tsconfig.json and every tsconfig its ``references`` reach, root first.

    Raises TsconfigError when the root has none or one of them can't be read."""
    return _Reader(root).paths()
