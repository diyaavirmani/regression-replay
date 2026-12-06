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


# Characters that let untrusted text become structure in Markdown: raw HTML and autolinks (< >), table cells (|),
# code spans (`), escapes (\\) and the "](", "][" and "]:" that turn brackets into links, images or link definitions.
# Line breaks are folded so text cannot start a heading, list or block quote. Plain brackets and emphasis characters
# are left alone: without those sequences they change nothing but appearance.
_MD_STRUCTURE = re.compile(r"([\\`<>|]|\](?=[(\[:]))")


def md_text(value, limit: int | None = None) -> str:
    """Untrusted text as one line of inert inline Markdown."""
    text = " ".join(str(value if value is not None else "").split())
    if limit is not None and len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return _MD_STRUCTURE.sub(r"\\\1", text)


def md_code(value, limit: int | None = None) -> str:
    """Untrusted text as an inline code span whose fence cannot be closed early by the text itself."""
    text = " ".join(str(value if value is not None else "").split())
    if limit is not None and len(text) > limit:
        text = text[:limit].rstrip() + "…"
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") or not text else ""
    return f"{fence}{pad}{text}{pad}{fence}"


_SAFE_URL = re.compile(r"^https://[A-Za-z0-9.-]+(?::\d{1,5})?(/[^\s<>\"'`]*)?$")


def safe_url(value) -> str | None:
    """An absolute https URL without spaces, quotes or angle brackets, or None. Never javascript:, data: or file:."""
    url = str(value or "").strip()
    return url if _SAFE_URL.match(url) else None
