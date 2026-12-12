"""Ranking strategies over one frozen pool and one query.

Local (no request leaves the machine, no credentials needed):

* ``changed_first``  tests the diff added or modified, in diff order, then the rest by ID.
* ``bm25``           keyword ranking over the shared candidate text.

Remote (one Superlinked Inference Engine request each):

* ``sie``            SIE ``/v1/score`` with a reranker model.
* ``hybrid``         reciprocal rank fusion of BM25 (identifiers kept whole) and the ``sie`` ranking (retrieval.py);
                     it reuses an ``sie`` ranking already made for the same query, pool and exclusions.

Every strategy receives exactly the same ``Candidate.rank_text()`` and the same query text.
"""
from __future__ import annotations

import json
import math
import os
import socket
import time
from collections import Counter
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .models import Candidate, CandidatePool, RankedEntry, Ranking, digest
from .text import words

SIE_BASE_URL = "https://api.superlinked.com"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class _RefuseRedirect(HTTPRedirectHandler):
    """urllib follows 301/302/303 and keeps the Authorization header on the new request; a redirect from the SIE
    endpoint is answered as the error it is, so the key never reaches another address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, f"refused to follow a redirect to {newurl[:200]}", headers, fp)


_NO_REDIRECTS = build_opener(_RefuseRedirect)
DEFAULT_MODEL = "Qwen/Qwen3-Reranker-4B"
SIE_INSTRUCTION = ("Given a bug report about a code change, judge whether this existing automated test "
                   "exercises the reported behaviour and would fail on the buggy code.")
MAX_ITEMS = 400

# Reliability settings from the SIE Serverless docs (cloud/retries, cloud/rate-limits) and the Infer-a-Thon workshop:
# cold starts take about 5 minutes and up to 15; each attempt needs at least 150 s; retry only 429/503 responses that
# carry Retry-After (whole seconds, 5 s when it is not an integer); never retry 502 MODEL_LOAD_FAILED; accounts were
# told to stay at or below four requests per second, and a lower X-SIE-RateLimit-RPS from the server wins.
SIE_TIMEOUT_S = 150.0
SIE_MAX_WAIT_S = 900.0
SIE_MAX_RPS = 4.0
DEFAULT_RETRY_WAIT_S = 5
RETRYABLE_STATUS = frozenset({429, 503})
STATE_FOR_CODE = {"PROVISIONING": "provisioning", "MODEL_LOADING": "loading", "KEY_STATE_UNAVAILABLE": "key_pending",
                  "RATE_LIMIT": "rate_limited", "RATE_LIMIT_EXCEEDED": "rate_limited"}


class RankingError(RuntimeError):
    """The ranking could not be produced. Never replaced by another strategy silently."""


class SieUnavailable(RankingError):
    """SIE did not produce an answer: the model failed to load, the wait limit passed, or the attempt timed out.
    ``state`` is always ``unavailable``; ``reason`` says why (``model_load_failed``, ``wait_limit``, ``timeout``)."""

    def __init__(self, message: str, reason: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.state, self.reason, self.status, self.code = "unavailable", reason, status, code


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


def bm25_scores(query: str, docs: dict[str, str], k1: float = 1.5, b: float = 0.75,
                tokenize=words) -> list[tuple[str, float]]:
    terms = set(tokenize(query))
    if not terms or not docs:
        raise RankingError("provide a query and a non-empty pool")
    counts = {key: Counter(tokenize(text)) for key, text in docs.items()}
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
    """JSON client for SIE endpoints (Bearer auth) with the documented cold-start and rate-limit handling.

    * Each attempt waits up to ``timeout_s`` (at least 150 s in the CLI) for a response.
    * A 429 or 503 that carries ``Retry-After`` is retried after that many seconds (5 s if it is not an integer),
      while starting another attempt would stay within ``max_wait_s`` (default 900 s). Nothing else is retried:
      not 502 ``MODEL_LOAD_FAILED``, not other 4xx/5xx, not timeouts.
    * Attempts start at most ``max_rps`` per second (default 4), lowered to the server's ``X-SIE-RateLimit-RPS``
      when that is smaller. Requests are sequential, so at most one is in flight.
    * ``on_state(state, detail)`` reports ``provisioning``, ``loading``, ``key_pending``, ``rate_limited``,
      ``ready`` or ``unavailable``. ``attempts`` lists the last request's attempts (status, code, wait), never headers
      that carry credentials.
    """

    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout_s: float = SIE_TIMEOUT_S,
                 opener=None, *, max_wait_s: float = SIE_MAX_WAIT_S, max_rps: float = SIE_MAX_RPS,
                 sleep=time.sleep, clock=time.monotonic, on_state=None):
        self.api_key = api_key if api_key is not None else os.environ.get("SIE_API_KEY")
        self.base_url = (base_url or os.environ.get("SIE_BASE_URL") or SIE_BASE_URL).rstrip("/")
        endpoint = urlparse(self.base_url)
        if endpoint.scheme != "https" and not (endpoint.scheme == "http" and endpoint.hostname in LOOPBACK):
            raise ValueError("the SIE endpoint must use https (plain http is accepted only on this machine's loopback "
                             "address, for local test servers); the API key is sent with every request")
        if max_rps <= 0:
            raise ValueError("max_rps must be positive")
        self.timeout_s = timeout_s
        self.max_wait_s = max_wait_s
        self.max_rps = max_rps
        self._open = opener or _NO_REDIRECTS.open
        self._sleep = sleep
        self._clock = clock
        self._on_state = on_state
        self._last_start: float | None = None
        self.server_rps: float | None = None
        self.server_concurrency: int | None = None
        self.state = "unknown"
        self.attempts: list[dict] = []
        self.waited_s = 0.0

    def available(self) -> bool:
        return bool(self.api_key)

    @property
    def effective_rps(self) -> float:
        return min(self.max_rps, self.server_rps) if self.server_rps else self.max_rps

    def _set_state(self, state: str, detail: str) -> None:
        self.state = state
        if self._on_state is not None:
            self._on_state(state, detail)

    def _learn_limits(self, headers) -> None:
        lower = {k.lower(): v for k, v in (headers.items() if headers else [])}
        try:
            rps = float(lower.get("x-sie-ratelimit-rps", ""))
            if rps > 0:
                self.server_rps = rps
        except ValueError:
            pass
        try:
            self.server_concurrency = int(lower.get("x-sie-ratelimit-concurrency", ""))
        except ValueError:
            pass

    def _throttle(self) -> None:
        if self._last_start is not None:
            wait = self._last_start + 1.0 / self.effective_rps - self._clock()
            if wait > 0:
                self._sleep(wait)
                self.waited_s += wait
        self._last_start = self._clock()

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

    @staticmethod
    def _error_code(exc: HTTPError) -> str | None:
        code = exc.headers.get("X-SIE-Error-Code") if exc.headers else None
        if code:
            return code
        try:
            body = json.loads(exc.read().decode() or "{}")
        except Exception:  # an unreadable body must not stop the retry decision
            return None
        for key in ("detail", "error"):
            inner = body.get(key) if isinstance(body, dict) else None
            if isinstance(inner, dict) and isinstance(inner.get("code"), str):
                return inner["code"].upper()
        return None

    def post(self, path: str, body: dict | None, method: str = "POST") -> tuple[dict, dict]:
        """One logical JSON request to an SIE endpoint, with bounded retries. Returns the payload and the
        non-credential ``x-*`` headers. The API key is only ever placed in the Authorization header and never
        logged, returned or included in an error message."""
        if not self.api_key:
            raise RankingError("SIE_API_KEY is not set in the local environment; no SIE request was made")
        if not path.startswith("/v1/") or any(ch in path for ch in "?#\\ ") or ".." in path:
            raise RankingError("invalid SIE path")
        data = json.dumps(body).encode() if body is not None else None
        started = self._clock()
        deadline = started + self.max_wait_s
        self.attempts, self.waited_s = [], 0.0
        while True:
            self._throttle()
            request = Request(f"{self.base_url}{path}", data=data, method=method,
                              headers={"Authorization": "Bearer " + self.api_key,
                                       "Content-Type": "application/json", "Accept": "application/json"})
            try:
                with self._open(request, timeout=self.timeout_s) as fh:
                    raw = fh.headers if hasattr(fh, "headers") and fh.headers else None
                    self._learn_limits(raw)
                    headers = {k: v for k, v in raw.items()
                               if k.lower().startswith("x-") and "key" not in k.lower()} if raw else {}
                    payload = json.loads(fh.read().decode())
            except HTTPError as exc:
                self._learn_limits(exc.headers)
                code = self._error_code(exc)
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                self.attempts.append({"status": exc.code, "code": code, "retry_after": retry_after})
                if exc.code in RETRYABLE_STATUS and retry_after is not None:
                    wait = int(retry_after.strip()) if retry_after.strip().isdigit() else DEFAULT_RETRY_WAIT_S
                    state = STATE_FOR_CODE.get(code or "", "rate_limited" if exc.code == 429 else "loading")
                    elapsed = self._clock() - started
                    if self._clock() + wait > deadline:
                        self._set_state("unavailable", f"still {state} after {elapsed:.0f} s; waiting {wait} s more would pass "
                                                       f"the {self.max_wait_s:.0f} s limit")
                        raise SieUnavailable(f"SIE still {state} (HTTP {exc.code}{' ' + code if code else ''}) after "
                                             f"{elapsed:.0f} s; the {self.max_wait_s:.0f} s wait limit was reached",
                                             "wait_limit", exc.code, code) from None
                    self._set_state(state, f"HTTP {exc.code}{' ' + code if code else ''}; retrying in {wait} s "
                                           f"(waited {elapsed:.0f} s of {self.max_wait_s:.0f} s)")
                    self._sleep(wait)
                    self.waited_s += wait
                    if self._clock() > deadline:
                        self._set_state("unavailable", f"the {self.max_wait_s:.0f} s wait limit passed")
                        raise SieUnavailable(f"SIE still {state} when the {self.max_wait_s:.0f} s wait limit passed",
                                             "wait_limit", exc.code, code) from None
                    continue
                if exc.code == 502 and code == "MODEL_LOAD_FAILED":
                    self._set_state("unavailable", "HTTP 502 MODEL_LOAD_FAILED: the model cannot load; not retried")
                    raise SieUnavailable("SIE returned HTTP 502 MODEL_LOAD_FAILED (the model cannot load; not retried)",
                                         "model_load_failed", 502, code) from None
                self._set_state("unavailable", f"HTTP {exc.code}{' ' + code if code else ''}; not retryable")
                raise RankingError(f"SIE returned HTTP {exc.code}{' ' + code if code else ''}") from None
            except (TimeoutError, socket.timeout) as exc:
                self.attempts.append({"status": None, "code": "TIMEOUT", "retry_after": None})
                self._set_state("unavailable", f"no response within {self.timeout_s:.0f} s; not retried")
                raise SieUnavailable(f"SIE request did not complete within {self.timeout_s:.0f} s: {type(exc).__name__}",
                                     "timeout") from None
            except URLError as exc:
                timed_out = isinstance(getattr(exc, "reason", None), (TimeoutError, socket.timeout))
                self.attempts.append({"status": None, "code": "TIMEOUT" if timed_out else "NETWORK", "retry_after": None})
                self._set_state("unavailable", "no response" + (f" within {self.timeout_s:.0f} s" if timed_out else ""))
                if timed_out:
                    raise SieUnavailable(f"SIE request did not complete within {self.timeout_s:.0f} s: TimeoutError",
                                         "timeout") from None
                raise RankingError(f"SIE request did not complete: {type(exc).__name__}") from None
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise RankingError("SIE returned a non-JSON body") from None
            self.attempts.append({"status": 200, "code": None, "retry_after": None})
            self._set_state("ready", f"answered after {len(self.attempts)} attempt(s)"
                                     + (f" and {self.waited_s:.0f} s of waiting" if self.waited_s >= 1 else ""))
            return payload, headers

    def client_usage(self) -> dict:
        """What the last request cost in attempts and waiting (for reports; contains no credentials)."""
        return {"attempts": len(self.attempts), "waited_s": round(self.waited_s, 3), "timeout_s": self.timeout_s,
                "max_rps": self.effective_rps, "retried": [a for a in self.attempts if a["status"] != 200][:20]}


def _header(headers: dict, name: str) -> str | None:
    return next((v for k, v in headers.items() if k.lower() == name), None)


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
    client_info = client.client_usage() if hasattr(client, "client_usage") else {}
    return Ranking(strategy="sie", model=str(payload.get("model") or model), query_fingerprint=digest(query),
                   pool_fingerprint=pool.fingerprint(), candidate_count=len(cands), entries=_entries(scored),
                   latency_ms=round(latency, 3), usage={**usage, **({"server_timing": timing} if timing else {}),
                                                        **({"client": client_info} if client_info else {})},
                   request_id=_header(headers, "x-sie-request-id") or _header(headers, "x-trace-id"), excluded=sorted(exclude))


def hybrid(query: str, pool: CandidatePool, client: SieClient | None = None, model: str = DEFAULT_MODEL,
           exclude: set[str] = frozenset(), sie_ranking: Ranking | None = None) -> Ranking:
    """Reciprocal rank fusion of BM25 (identifiers kept whole) and the SIE reranker (``retrieval.fuse``). The SIE
    ranking is reused when it was made for the same query, pool and exclusions; otherwise one request is sent. A
    failed SIE request raises: a hybrid ranking is never BM25 alone."""
    from .retrieval import FUSION_K, LEXICAL_MODEL, fuse, lexical_scores
    start = time.perf_counter()
    cands = _eligible(pool, set(exclude))
    reuse = (sie_ranking is not None and sie_ranking.strategy == "sie" and sie_ranking.query_fingerprint == digest(query)
             and sie_ranking.pool_fingerprint == pool.fingerprint() and sorted(sie_ranking.excluded) == sorted(exclude))
    semantic = sie_ranking if reuse else sie(query, pool, client or SieClient(), model, exclude)
    lexical = dict(lexical_scores(query, {c.id: c.rank_text() for c in cands}))
    fused = fuse({"lexical": lexical, "rerank": {e.candidate_id: e.score for e in semantic.entries}})
    entries = [RankedEntry(candidate_id=f.id, score=round(f.score, 8), rank=i) for i, f in enumerate(fused)]
    return Ranking(strategy="hybrid", model=f"rrf(k={FUSION_K}; {LEXICAL_MODEL}; {semantic.model})",
                   query_fingerprint=digest(query), pool_fingerprint=pool.fingerprint(), candidate_count=len(cands),
                   entries=entries, latency_ms=round((time.perf_counter() - start) * 1000, 3),
                   usage={"reused_sie_ranking": reuse, **({} if reuse else {"sie": semantic.usage})},
                   request_id=None if reuse else semantic.request_id, excluded=sorted(exclude))


LOCAL_STRATEGIES = ("changed_first", "bm25")
REMOTE_STRATEGIES = ("sie", "hybrid")
STRATEGIES = LOCAL_STRATEGIES + REMOTE_STRATEGIES


def is_local(strategy: str) -> bool:
    """True when the strategy runs on this machine only: no SIE request, no credentials, no credits."""
    return strategy in LOCAL_STRATEGIES


def rank(strategy: str, query: str, pool: CandidatePool, client: SieClient | None = None,
         model: str = DEFAULT_MODEL, exclude: set[str] = frozenset(), sie_ranking: Ranking | None = None) -> Ranking:
    if strategy == "changed_first":
        return changed_first(query, pool, exclude)
    if strategy == "bm25":
        return bm25(query, pool, exclude)
    if strategy == "sie":
        return sie(query, pool, client or SieClient(), model, exclude)
    if strategy == "hybrid":
        return hybrid(query, pool, client, model, exclude, sie_ranking=sie_ranking)
    raise RankingError(f"unknown strategy {strategy}")


def add_client_arguments(parser) -> None:
    """CLI options shared by every command that can call SIE."""
    parser.add_argument("--sie-timeout", type=float, default=SIE_TIMEOUT_S,
                        help=f"seconds to wait for each SIE attempt (at least {SIE_TIMEOUT_S:.0f})")
    parser.add_argument("--sie-max-wait", type=float, default=SIE_MAX_WAIT_S,
                        help="seconds to keep retrying a cold start or rate limit before failing (default 900)")
    parser.add_argument("--sie-rps", type=float, default=SIE_MAX_RPS,
                        help=f"maximum SIE requests per second (at most {SIE_MAX_RPS:.0f}; a lower server limit wins)")


def client_from_args(args, log=print) -> "SieClient":
    """Build an SieClient from CLI options, refusing settings below the documented minimums."""
    timeout = getattr(args, "sie_timeout", SIE_TIMEOUT_S)
    rps = getattr(args, "sie_rps", SIE_MAX_RPS)
    max_wait = getattr(args, "sie_max_wait", SIE_MAX_WAIT_S)
    if timeout < SIE_TIMEOUT_S:
        raise ValueError(f"--sie-timeout must be at least {SIE_TIMEOUT_S:.0f} seconds (cold starts hold requests)")
    if not 0 < rps <= SIE_MAX_RPS:
        raise ValueError(f"--sie-rps must be above 0 and at most {SIE_MAX_RPS:.0f}")
    if max_wait < 0:
        raise ValueError("--sie-max-wait cannot be negative")
    return SieClient(timeout_s=timeout, max_wait_s=max_wait, max_rps=rps,
                     on_state=lambda state, detail: log(f"SIE {state}: {detail}"))

