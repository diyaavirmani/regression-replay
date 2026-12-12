"""Hybrid retrieval: a lexical arm and a semantic arm fused by reciprocal rank, with one deterministic tie-break.

Fusion rule (reciprocal rank fusion, Cormack, Clarke and Buettcher, SIGIR 2009)::

    fused(d) = sum over the arms a that rank d of 1 / (FUSION_K + rank_a(d)),   FUSION_K = 60

``rank_a(d)`` is d's 1-based position in arm a, ordered by (-raw score, id). Raw scores are never added across arms:
they have different scales (BM25 is an unbounded term-match score, a dense score is a cosine similarity, a reranker
returns a raw relevance value that is not a probability), so only positions are combined. K = 60 is the constant from
the paper, not tuned on any case here.

Evidence rule: a lexical arm ranks only documents with a positive score. A document that shares no term with the query
(BM25 score 0) gets no lexical rank, so it can never enter the fused list, or a top-k, on the lexical arm's account,
however small the pool.

Tie-break, in order: higher fused score (compared at 12 decimal places); more arms that ranked the document; better
(smaller) best rank in any arm; then the id (numeric ids numerically, other ids as text).

Explicit links (closing keywords, cross-references) are not an arm and get no bonus here. Callers treat them the same
way whichever arms they use; the V2 discovery pipeline relates every explicit reference whatever its rank.

Identifiers: the shipped BM25 tokenizer splits ``IllegalArgumentException`` into three words and drops the ``$`` of
``$date``. The lexical arm used for fusion (:func:`match_terms`) keeps those tokens and adds each engineering
identifier whole (camel case, snake case, ``$``-prefixed keys, dotted names, ``--options``, exception names), so an
exact identifier or error name counts as one rare term. Text sent for embedding is never normalised.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .text import words

FUSION_K = 60
FUSION_RULE = (f"reciprocal rank fusion: sum of 1/({FUSION_K} + rank) over the arms that rank a candidate; lexical "
               "arm ranks only positive BM25 scores; ties: more arms, then best single rank, then id")
LEXICAL_MODEL = "bm25(k1=1.5,b=0.75)+identifiers"

_IDENT = re.compile(
    r"(?<![\w$.-])("
    r"--?[A-Za-z][\w-]*"                                   # --name, -v
    r"|\$[A-Za-z_][\w$]*"                                  # $date, $numberLong
    r"|[A-Za-z_][\w$]*(?:\.[A-Za-z_][\w$]*)+"              # click.option, IllegalArgumentException.class
    r"|[A-Za-z_$][\w$]*"                                   # any other word; kept only if it is an identifier
    r")")
_CAMEL = re.compile(r"[a-z0-9][A-Z]|[A-Z]{2}[a-z]")


class RetrievalError(RuntimeError):
    """A hybrid ranking could not be produced; it is never replaced by one of its arms silently."""


def _is_identifier(token: str) -> bool:
    if token.startswith(("-", "$")) or "." in token:
        return True
    return "_" in token.strip("_") or bool(_CAMEL.search(token)) or token.endswith(("Error", "Exception", "Warning"))


def identifiers(text: str) -> list[str]:
    """Engineering identifiers kept whole and lower-cased, in order of appearance, without repeats. A dotted name
    also yields its identifier parts (``IllegalArgumentException.class`` gives ``illegalargumentexception``)."""
    out: list[str] = []
    for match in _IDENT.finditer(text or ""):
        token = match.group(1).rstrip(".-")
        if not token or not _is_identifier(token):
            continue
        parts = [token] + ([p for p in token.split(".") if p and _is_identifier(p)] if "." in token else [])
        for p in parts:
            low = p.lower()
            if len(low) > 2 and low not in out:
                out.append(low)
    return out


def match_terms(text: str) -> list[str]:
    """Tokens for the fusion's lexical arm: every token of the shipped tokenizer plus whole identifiers."""
    return words(text) + identifiers(text)


def lexical_text(body: str, limit: int) -> str:
    """``body[:limit]`` plus the identifiers that occur only after the limit, so an exception name or option quoted
    late in a long report still matches. Used only for the lexical arm; embedded text is not changed."""
    head, tail = (body or "")[:limit], (body or "")[limit:]
    seen = set(identifiers(head))
    late = [m.group(1).rstrip(".-") for m in _IDENT.finditer(tail)]
    extra = list(dict.fromkeys(t for t in late if t and _is_identifier(t) and t.lower() not in seen))
    return head + ("\nIdentifiers later in the text: " + " ".join(extra[:60]) if extra else "")


def lexical_scores(query: str, docs: dict[str, str]) -> list[tuple[str, float]]:
    """BM25 (k1 = 1.5, b = 0.75) over :func:`match_terms` tokens."""
    from .ranking import bm25_scores
    return bm25_scores(query, docs, tokenize=match_terms)


def _id_key(cid: str) -> tuple:
    return (0, int(cid), "") if cid.isdigit() else (1, 0, cid)


def positions(scores, positive_only: bool = False) -> dict[str, int]:
    """1-based positions by (-score, id). With ``positive_only``, documents scoring 0 or less get no position."""
    items = scores.items() if isinstance(scores, dict) else scores
    kept = [(cid, s) for cid, s in items if not positive_only or s > 0]
    ordered = sorted(kept, key=lambda kv: (-kv[1], _id_key(kv[0])))
    return {cid: i for i, (cid, _) in enumerate(ordered, 1)}


@dataclass(frozen=True)
class Fused:
    id: str
    score: float
    ranks: dict[str, int] = field(default_factory=dict)

    @property
    def arms(self) -> int:
        return len(self.ranks)

    @property
    def best(self) -> int:
        return min(self.ranks.values())


LEXICAL_ARMS = frozenset({"lexical", "bm25"})


def fuse(arms: dict[str, dict[str, float]], k: int = FUSION_K,
         positive_only: frozenset[str] | set[str] = LEXICAL_ARMS) -> list[Fused]:
    """Reciprocal rank fusion of named arms (raw scores per id), with the module's tie-break. Arms named in
    ``positive_only`` (the lexical arm by default) rank only documents with a positive score."""
    ranked = {name: positions(scores, positive_only=name in positive_only) for name, scores in arms.items()}
    ids = sorted({cid for r in ranked.values() for cid in r}, key=_id_key)
    out = []
    for cid in ids:
        mine = {name: r[cid] for name, r in sorted(ranked.items()) if cid in r}
        out.append(Fused(cid, sum(1.0 / (k + rank) for rank in mine.values()), mine))
    return sorted(out, key=lambda f: (-round(f.score, 12), -f.arms, f.best, _id_key(f.id)))


def hybrid_scores(query: str, docs: dict[str, str], semantic: dict[str, float] | None,
                  semantic_name: str = "dense") -> list[Fused]:
    """Fuse the lexical arm over ``docs`` with precomputed semantic scores. Without semantic scores there is no
    hybrid: the caller gets an error, never a BM25 ranking under the hybrid name."""
    if not semantic:
        raise RetrievalError("hybrid retrieval needs the semantic arm's scores; none were given, so no hybrid ranking "
                             "was produced (it is never replaced by BM25 alone)")
    lexical = dict(lexical_scores(query, docs))
    return fuse({"lexical": lexical, semantic_name: semantic})
