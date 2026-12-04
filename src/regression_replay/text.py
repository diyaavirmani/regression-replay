"""Text normalisation shared by discovery and ranking."""
from __future__ import annotations

import re

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_STOP = frozenset("a an and are as at be by for from if in into is it its of on or should that the then this to was were when which with".split())


def split_identifier(name: str) -> list[str]:
    """``shouldFailWhenNullSitsNextToWrapper`` -> ['should', 'fail', 'when', 'null', ...]."""
    spaced = _CAMEL.sub(" ", name.replace("_", " ").replace("$", " "))
    return re.findall(r"[a-z]+|[0-9]+(?:\.[0-9]+)?", spaced.lower())


def words(text: str) -> list[str]:
    """Tokens for keyword ranking: camel case split, lower case, numbers kept, stop words removed."""
    tokens: list[str] = []
    # a minus sign belongs to a number when it does not follow a word or another number (2.99 vs -2.99)
    for raw in re.findall(r"[A-Za-z_$][A-Za-z0-9_$]*|(?<![\w.])-?[0-9][0-9_,.]*[0-9]|(?<![\w.])-?[0-9]|[0-9]", text):
        if raw.lstrip("-")[:1].isdigit():
            tokens.append(raw.replace(",", "").replace("_", "").rstrip("."))
        else:
            tokens.extend(split_identifier(raw))
    return [t for t in tokens if t not in _STOP and len(t) > 1 or t.lstrip("-").isdigit()]
