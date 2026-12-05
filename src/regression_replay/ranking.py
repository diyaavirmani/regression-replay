"""Three ranking strategies over one frozen pool and one query.

* ``changed_first``  tests the diff added or modified, in diff order, then the rest by ID.
* ``bm25``           keyword ranking over the shared candidate text.
* ``sie``            Superlinked Inference Engine ``/v1/score`` with a reranker model.

Every strategy receives exactly the same ``Candidate.rank_text()`` and the same query text.
"""
from __future__ import annotations

import json
import math
import os
import time
from collections import Counter
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .models import Candidate, CandidatePool, RankedEntry, Ranking, digest
from .text import words

SIE_BASE_URL = "https://api.superlinked.com"
DEFAULT_MODEL = "Qwen/Qwen3-Reranker-4B"
SIE_INSTRUCTION = ("Given a bug report about a code change, judge whether this existing automated test "
                   "exercises the reported behaviour and would fail on the buggy code.")
MAX_ITEMS = 400


class RankingError(RuntimeError):
    """The ranking could not be produced. Never replaced by another strategy silently."""


def _entries(scored: list[tuple[str, float]]) -> list[RankedEntry]:
    ordered = sorted(scored, key=lambda item: (-item[1], item[0]))
    return [RankedEntry(candidate_id=cid, score=round(score, 8), rank=i) for i, (cid, score) in enumerate(ordered)]


def _eligible(pool: CandidatePool, exclude: set[str]) -> list[Candidate]:
    cands = [c for c in pool.candidates if c.id not in exclude]
    if not cands:
        raise RankingError("no candidates left to rank")
    return cands


def changed_first(query: str, pool: CandidatePool, exclude: set[str] = frozenset()) -> Ranking:
    start = time.perf_counter()
    cands = _eligible(pool, set(exclude))
    changed = sorted((c for c in cands if c.diff_order is not None), key=lambda c: c.diff_order)
    rest = sorted((c for c in cands if c.diff_order is None), key=lambda c: c.id)
    ordered = changed + rest
    n = len(ordered)
    entries = [RankedEntry(candidate_id=c.id, score=float(n - i), rank=i) for i, c in enumerate(ordered)]
    return Ranking(strategy="changed_first", model="diff-order", query_fingerprint=digest(query),
                   pool_fingerprint=pool.fingerprint(), candidate_count=n, entries=entries,
                   latency_ms=round((time.perf_counter() - start) * 1000, 3), excluded=sorted(exclude))


def bm25_scores(query: str, docs: dict[str, str], k1: float = 1.5, b: float = 0.75) -> list[tuple[str, float]]:
    terms = set(words(query))
    if not terms or not docs:
        raise RankingError("provide a query and a non-empty pool")
    counts = {key: Counter(words(text)) for key, text in docs.items()}
    size = len(docs)
    average = sum(sum(c.values()) for c in counts.values()) / size or 1.0
    df = Counter(term for c in counts.values() for term in c)
    scored = []
    for key, row in counts.items():
        length = sum(row.values())
        norm = k1 * (1 - b + b * length / average)
        score = sum(math.log1p((size - df[t] + 0.5) / (df[t] + 0.5)) * row[t] * (k1 + 1) / (row[t] + norm)
                    for t in sorted(terms & row.keys()))
        scored.append((key, score))
    return scored


def bm25(query: str, pool: CandidatePool, exclude: set[str] = frozenset()) -> Ranking:
    start = time.perf_counter()
    cands = _eligible(pool, set(exclude))
    scored = bm25_scores(query, {c.id: c.rank_text() for c in cands})
    return Ranking(strategy="bm25", model="bm25(k1=1.5,b=0.75)", query_fingerprint=digest(query),
                   pool_fingerprint=pool.fingerprint(), candidate_count=len(cands), entries=_entries(scored),
                   latency_ms=round((time.perf_counter() - start) * 1000, 3), excluded=sorted(exclude))


def validate_scores(response: dict, ids: list[str]) -> list[tuple[str, float]]:
    """Map every returned item_id to exactly one known candidate; reject anything else."""
    if not isinstance(response, dict) or not isinstance(response.get("scores"), list):
        raise RankingError("SIE response has no scores list")
    known, scored = set(ids), {}
    for row in response["scores"]:
        if not isinstance(row, dict):
            raise RankingError("SIE returned a malformed score entry")
        item, score = row.get("item_id"), row.get("score")
        if not isinstance(item, str) or item not in known:
            raise RankingError(f"SIE returned an unknown item ID {item!r}")
        if item in scored:
            raise RankingError(f"SIE returned the item ID {item!r} twice")
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score):
            raise RankingError(f"SIE returned an invalid score for {item!r}")
        scored[item] = float(score)
    missing = known - scored.keys()
    if missing:
        raise RankingError(f"SIE omitted {len(missing)} candidate(s)")
    return list(scored.items())


class SieClient:
    """Minimal JSON client for SIE ``POST /v1/score/{model}`` (Bearer auth)."""

    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout_s: float = 60,
                 opener=urlopen):
        self.api_key = api_key if api_key is not None else os.environ.get("SIE_API_KEY")
        self.base_url = (base_url or os.environ.get("SIE_BASE_URL") or SIE_BASE_URL).rstrip("/")
        self.timeout_s = timeout_s
        self._open = opener

    def available(self) -> bool:
        return bool(self.api_key)

    def score(self, model: str, query: str, items: list[tuple[str, str]], instruction: str | None) -> tuple[dict, dict]:
        if not self.api_key:
            raise RankingError("SIE_API_KEY is not set in the local environment; no SIE ranking was produced")
        if not model or any(ch in model for ch in "?#\\ ") or model.startswith("/"):
            raise RankingError("invalid model identifier")
        if not items or len(items) > MAX_ITEMS:
            raise RankingError(f"the pool must contain between 1 and {MAX_ITEMS} candidates")
        body = {"query": {"text": query}, "items": [{"id": i, "text": t} for i, t in items]}
        if instruction:
            body["instruction"] = instruction
        return self.post(f"/v1/score/{quote(model, safe='/')}", body)

    def post(self, path: str, body: dict | None, method: str = "POST") -> tuple[dict, dict]:
        """One JSON request to an SIE endpoint. Returns the payload and the non-credential ``x-*`` headers.
        The API key is only ever placed in the Authorization header and never logged or returned."""
        if not self.api_key:
            raise RankingError("SIE_API_KEY is not set in the local environment; no SIE request was made")
        if not path.startswith("/v1/") or any(ch in path for ch in "?#\\ ") or ".." in path:
            raise RankingError("invalid SIE path")
        data = json.dumps(body).encode() if body is not None else None
        request = Request(f"{self.base_url}{path}", data=data, method=method,
                          headers={"Authorization": "Bearer " + self.api_key,
                                   "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self._open(request, timeout=self.timeout_s) as fh:
                headers = {k: v for k, v in fh.headers.items()
                           if k.lower().startswith("x-") and "key" not in k.lower()} if hasattr(fh, "headers") and fh.headers else {}
                payload = json.loads(fh.read().decode())
        except HTTPError as exc:
            code = exc.headers.get("X-SIE-Error-Code") if exc.headers else None
            raise RankingError(f"SIE returned HTTP {exc.code}{' ' + code if code else ''}") from None
        except (TimeoutError, URLError) as exc:
            raise RankingError(f"SIE request did not complete: {type(exc).__name__}") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise RankingError("SIE returned a non-JSON body") from None
        return payload, headers


def sie(query: str, pool: CandidatePool, client: SieClient, model: str = DEFAULT_MODEL,
        exclude: set[str] = frozenset(), instruction: str | None = SIE_INSTRUCTION) -> Ranking:
    cands = _eligible(pool, set(exclude))
    items = [(c.id, c.rank_text()) for c in cands]
    start = time.perf_counter()
    payload, headers = client.score(model, query, items, instruction)
    latency = (time.perf_counter() - start) * 1000
    scored = validate_scores(payload, [i for i, _ in items])
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    timing = {k: v for k, v in headers.items() if "time" in k.lower()}
    return Ranking(strategy="sie", model=str(payload.get("model") or model), query_fingerprint=digest(query),
                   pool_fingerprint=pool.fingerprint(), candidate_count=len(cands), entries=_entries(scored),
                   latency_ms=round(latency, 3), usage={**usage, **({"server_timing": timing} if timing else {})},
                   request_id=headers.get("X-Trace-ID") or headers.get("x-trace-id"), excluded=sorted(exclude))


def rank(strategy: str, query: str, pool: CandidatePool, client: SieClient | None = None,
         model: str = DEFAULT_MODEL, exclude: set[str] = frozenset()) -> Ranking:
    if strategy == "changed_first":
        return changed_first(query, pool, exclude)
    if strategy == "bm25":
        return bm25(query, pool, exclude)
    if strategy == "sie":
        return sie(query, pool, client or SieClient(), model, exclude)
    raise RankingError(f"unknown strategy {strategy}")
