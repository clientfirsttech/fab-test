"""npm version ranges, enough to compare two ``engines.node`` ranges (VER-05).

Follows node-semver's grammar: ``||`` between sets, spaces between
comparators, ``^``, ``~``, x-ranges and hyphen ranges. A prerelease tag is
ignored: these ranges name Node releases, which have none.
"""

from __future__ import annotations

import re

Version = tuple[int, int, int]
Comparator = tuple[str, Version]  # (">=" | "<", version): every form reduces to these two
Range = list[list[Comparator]]  # any set may match; every comparator in a set must

_PART = r"(?:0|[1-9]\d*|[xX*])"
_PARTIAL = re.compile(rf"v?({_PART})(?:\.({_PART})(?:\.({_PART})(?:-[0-9A-Za-z.-]+)?)?)?(?:\+[0-9A-Za-z.-]+)?")
_COMPARATOR = re.compile(r"(<=|>=|<|>|=|\^|~>?|)\s*(\S+)")
_HYPHEN = re.compile(r"^(\S+)\s+-\s+(\S+)$")


class NpmRangeError(ValueError):
    """npm would reject the range."""


def _partial(text: str) -> list[int | None]:
    """``1.2`` -> [1, 2, None]; a wildcard part, and every part after it, is None."""
    match = _PARTIAL.fullmatch(text)
    if not match:
        raise NpmRangeError(f"{text!r} isn't a version")
    parts: list[int | None] = []
    for part in match.groups():
        parts.append(None if part is None or part in "xX*" or (parts and parts[-1] is None) else int(part))
    return parts


def _bump(parts: list[int | None]) -> Version:
    """The first version past an x-range: ``1.2.x`` -> 1.3.0."""
    known = [p for p in parts if p is not None]
    if not known:
        raise NpmRangeError("nothing to bump")
    known[-1] += 1
    return (*known, 0, 0, 0)[:3]  # type: ignore[return-value]


def _floor(parts: list[int | None]) -> Version:
    return tuple(p or 0 for p in parts)  # type: ignore[return-value]


def _caret(parts: list[int | None]) -> list[Comparator]:
    major, minor, patch = parts
    if major is None:
        return [(">=", (0, 0, 0))]
    if major or minor is None:
        upper: Version = (major + 1, 0, 0)
    elif minor or patch is None:
        upper = (0, minor + 1, 0)
    else:
        upper = (0, 0, patch + 1)
    return [(">=", _floor(parts)), ("<", upper)]


def _tilde(parts: list[int | None]) -> list[Comparator]:
    return [(">=", _floor(parts)), ("<", _bump(parts[:2] if parts[1] is not None else parts[:1]))]


# Each operator on a partial version (``1.2`` is [1, 2, None]) as ">=" and "<" bounds.
_OPERATORS = {
    "^": _caret,
    "~": _tilde,
    "~>": _tilde,
    "": lambda parts: [(">=", _floor(parts)), ("<", _bump(parts))],
    ">=": lambda parts: [(">=", _floor(parts))],
    "<": lambda parts: [("<", _floor(parts))],
    ">": lambda parts: [(">=", _bump(parts))],
    "<=": lambda parts: [("<", _bump(parts))],
}
_OPERATORS["="] = _OPERATORS[""]


def _comparators(operator: str, text: str) -> list[Comparator]:
    parts = _partial(text)
    if parts[0] is None:  # "*": everything, except "<*" and ">*", which match nothing
        return [("<", (0, 0, 0))] if operator in ("<", ">") else [(">=", (0, 0, 0))]
    return _OPERATORS[operator](parts)


def _set(text: str) -> list[Comparator]:
    text = text.strip()
    if not text:
        return [(">=", (0, 0, 0))]
    hyphen = _HYPHEN.match(text)
    if hyphen:
        upper = _partial(hyphen.group(2))
        high = [("<", _bump(upper))] if upper[0] is not None else []
        return [(">=", _floor(_partial(hyphen.group(1)))), *high]
    comparators: list[Comparator] = []
    position = 0
    while position < len(text):
        match = _COMPARATOR.match(text, position)
        if not match:
            raise NpmRangeError(f"{text!r} isn't a range")
        comparators += _comparators(*match.groups())
        position = match.end()
        while position < len(text) and text[position] == " ":
            position += 1
    return comparators


def parse_range(text: str) -> Range:
    """The range as sets of comparators, or `NpmRangeError` for text npm would reject."""
    if not isinstance(text, str):
        raise NpmRangeError("a range is text")
    return [_set(part) for part in text.split("||")]


def allows(npm_range: Range, version: Version) -> bool:
    """Whether ``version`` satisfies ``npm_range``."""
    return any(
        all(version >= bound if operator == ">=" else version < bound for operator, bound in comparators)
        for comparators in npm_range
    )


def _candidates(*ranges: Range) -> list[Version]:
    """Every version where either range can change its answer, so no gap between them is missed."""
    bounds = {bound for npm_range in ranges for comparators in npm_range for _op, bound in comparators}
    return sorted({(0, 0, 0), *bounds})


def first_allowed_outside(wide: Range, narrow: Range) -> Version | None:
    """The lowest version ``wide`` allows and ``narrow`` doesn't, or None when ``wide`` fits inside."""
    return next((v for v in _candidates(wide, narrow) if allows(wide, v) and not allows(narrow, v)), None)
