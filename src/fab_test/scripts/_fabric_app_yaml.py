"""Read ``rayfin.yml`` with the line each key is on (Fabric App Static Analysis epic).

PyYAML keeps the last of two equal keys without a word, and drops line
numbers. Rayfin's own parser refuses a duplicate key, so a duplicate is kept
here for the rules to report.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, NamedTuple

import yaml

KeyPath = tuple[str | int, ...]


class RayfinYamlError(ValueError):
    """``rayfin.yml`` can't be read; the message says why and, when known, on which line."""


class RayfinYaml(NamedTuple):
    data: dict[str, Any]
    lines: dict[KeyPath, int]
    duplicates: list[tuple[KeyPath, int, int]]  # (key path, first line, repeated line)

    def get(self, *path: str | int) -> Any:
        """The value at ``path``, or None when any step is missing or isn't a mapping."""
        value: Any = self.data
        for step in path:
            if not isinstance(value, dict):
                return None
            value = value.get(step)
        return value

    def line(self, *path: str | int) -> int:
        """The line of ``path``, or of its nearest ancestor the file has; 1 when none does."""
        while path:
            if path in self.lines:
                return self.lines[path]
            path = path[:-1]
        return 1


class _Builder:
    def __init__(self, loader: yaml.SafeLoader):
        self._loader = loader
        self._built: dict[int, Any] = {}
        self._open: set[int] = set()
        self.lines: dict[KeyPath, int] = {}
        self.duplicates: list[tuple[KeyPath, int, int]] = []

    def build(self, node: yaml.Node, path: KeyPath = ()) -> Any:
        """The node's value. An alias returns the value already built, so nested aliases can't blow up."""
        if id(node) in self._open:
            raise RayfinYamlError(f"line {node.start_mark.line + 1}: an alias refers to itself")
        if id(node) in self._built:
            return self._built[id(node)]
        self._open.add(id(node))
        if isinstance(node, yaml.MappingNode):
            value: Any = self._mapping(node, path)
        elif isinstance(node, yaml.SequenceNode):
            value = []
            for index, item in enumerate(node.value):
                self.lines[(*path, index)] = item.start_mark.line + 1
                value.append(self.build(item, (*path, index)))
        else:
            value = self._loader.construct_object(node)
        self._open.discard(id(node))
        self._built[id(node)] = value
        return value

    def _mapping(self, node: yaml.MappingNode, path: KeyPath) -> dict[str, Any]:
        value: dict[str, Any] = {}
        first_line: dict[str, int] = {}
        for key_node, value_node in node.value:
            key = str(key_node.value) if isinstance(key_node, yaml.ScalarNode) else "?"
            line = key_node.start_mark.line + 1
            if key in first_line:
                self.duplicates.append(((*path, key), first_line[key], line))
            first_line.setdefault(key, line)
            self.lines[(*path, key)] = line
            value[key] = self.build(value_node, (*path, key))
        return value


def _problem(exc: Exception) -> str:
    """One sentence, without PyYAML's excerpt of the file, which could hold a secret."""
    if isinstance(exc, yaml.MarkedYAMLError):
        where = f"line {exc.problem_mark.line + 1}: " if exc.problem_mark else ""
        return f"{where}isn't valid YAML"
    if isinstance(exc, RecursionError):
        return "is nested too deeply to read"
    return "isn't valid YAML, or holds a value YAML can't represent"


def _parse(text: str) -> tuple[Any, _Builder | None]:
    loader = yaml.SafeLoader(text)
    try:
        node = loader.get_single_node()
        if node is None:
            return None, None
        builder = _Builder(loader)
        return builder.build(node), builder
    finally:
        loader.dispose()


def load_rayfin_yaml(path: Path) -> RayfinYaml:
    """Parse ``path``, or raise `RayfinYamlError` naming the line and the problem."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise RayfinYamlError("isn't UTF-8 text") from exc
    except OSError as exc:
        raise RayfinYamlError(f"could not be read: {exc.strerror or type(exc).__name__}") from exc
    try:
        data, builder = _parse(text)
    except RayfinYamlError:
        raise
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        raise RayfinYamlError(_problem(exc)) from exc
    if not isinstance(data, dict) or builder is None:
        raise RayfinYamlError("line 1: isn't a mapping of settings")
    return RayfinYaml(data, builder.lines, builder.duplicates)
