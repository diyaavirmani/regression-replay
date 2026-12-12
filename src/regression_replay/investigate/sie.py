"""The single place where V2 talks to Superlinked SIE, with a usage registry, recordings and a budget.

Every request goes through ``SieService._request``. Each one becomes a ``SieCall`` row in the registry that
the report shows as the SIE activity trace: capability, model, workflow stage, input and output sizes,
latency, tokens and credits when SIE reports them, the request ID, the mode, the status, and what the result
changed in the investigation.

Modes
  live      send the request (needs SIE_API_KEY and a human-approved budget); the response is recorded.
            When a recording for the identical request already exists it is reused and labelled ``recorded``,
            so a cached response is never presented as a live request.
  recorded  replay recordings only; a missing recording is reported, never fabricated.
  plan      send nothing; collect the exact requests and estimate tokens and credits for a budget proposal.
  off       send nothing; the deterministic fallback is used and the trace says so.
Credentials are read from the environment by ``SieClient`` and never written anywhere.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from ..models import Strict, digest
from ..ranking import RankingError, SieClient, validate_scores

# Models used by V2, by capability (all on SIE Serverless, catalog checked 2026-12-05).
MODELS = {
    "dense_embedding": "Qwen/Qwen3-Embedding-4B",
    "rerank": "Qwen/Qwen3-Reranker-4B",
    "structured_extraction": "fastino/gliner2-large-v1",
    "classification": "fastino/GLiNER2.5-Decide",
}
# Catalog prices in USD per 1M input tokens (https://superlinked.com/models, effective 2026-12-03). Used only
# for estimates in ``plan`` mode; actual charges come from SIE's own usage fields when present.
PRICE_PER_M_TOKENS = {
    "Qwen/Qwen3-Embedding-4B": 0.06,
    "Qwen/Qwen3-Reranker-4B": 0.0425,
    "fastino/gliner2-large-v1": 0.186,
    "fastino/GLiNER2.5-Decide": 0.28,
}
CREDIT_USD = 0.00001  # "One credit is worth $0.00001" (SIE FAQ)
MAX_CONTEXT_CHARS = {"fastino/gliner2-large-v1": 1600, "fastino/GLiNER2.5-Decide": 1600}  # 512-token windows
RERANK_THRESHOLD = 0.50  # cookbook default min_rerank_score for Qwen3-Reranker-4B; not tuned on our cases
Mode = Literal["live", "recorded", "plan", "off"]


class SieCall(Strict):
    call_id: str
    stage: str
    capability: str
    model: str
    endpoint: str
    mode: Literal["live", "recorded", "plan", "off", "historical"]
    status: Literal["ok", "error", "missing_recording", "budget_exceeded", "not_approved", "planned", "skipped", "invalid_response",
                    "corrupt_recording", "ledger_corrupt"]
    request_digest: str
    input_items: int
    input_chars: int
    output_items: int = 0
    estimated_tokens: int = 0
    estimated_credits: float = 0.0
    input_tokens: int | None = None
    credits: float | None = None
    latency_ms: float | None = None
    request_id: str | None = None
    recorded_at: str | None = None
    recording: str | None = None
    purpose: str = ""
    influence: str = ""
    error: str = ""
    attempts: int = 0          # HTTP attempts for this call (cold-start and rate-limit retries included)
    waited_s: float = 0.0      # time spent waiting on Retry-After and the request-rate limit


class SieBudget(Strict):
    """What a human approved: a ceiling on calls and characters sent, for named models and stages."""

    max_calls: int
    max_input_chars: int
    max_estimated_credits: float
    models: list[str]
    stages: list[str]
    note: str = ""

    def scope(self) -> dict:
        return {"tool": "sie_request", **self.model_dump()}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _estimate_tokens(chars: int) -> int:
    return max(1, math.ceil(chars / 4))


class SieService:
    def __init__(self, mode: Mode, store: Path | None, client: SieClient | None = None, policy=None,
                 budget: SieBudget | None = None, clock=time.perf_counter, ledger: Path | None = None,
                 allow_fallback: bool = False, experimental: bool = False):
        self.mode = mode
        # When SIE is enabled (live or recorded) and a decision stage gets no answer, the investigation stops with an
        # explicit error unless the operator allowed the labelled BM25 fallback.
        self.allow_fallback = allow_fallback
        # GLiNER2 field extraction and GLiNER2.5-Decide stance are opt-in: measured on the three cases, neither
        # changed a decision (see README "Superlinked SIE Integration").
        self.experimental = experimental
        self.store = store
        self.client = client
        self.policy = policy
        self.budget = budget
        self._clock = clock
        self.calls: list[SieCall] = []
        self._approved: bool | None = None
        self.ledger = ledger  # spend across every run under one approved budget (JSON lines, no credentials)
        self._sent_calls, self._sent_chars, self._sent_credits = 0, 0, 0.0
        self.ledger_error: str | None = None  # set when the ledger cannot be read: no new spending, replays still work
        if ledger is not None and ledger.exists():
            self._read_ledger(ledger)

    def _read_ledger(self, ledger: Path) -> None:
        """Previous spending under this budget. A row that is not a JSON object with a non-negative number of
        characters and estimated credits makes the whole ledger untrusted: spending so far is unknown, so nothing new
        is sent. The file is never rewritten."""
        try:
            lines = ledger.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            self.ledger_error = f"cannot be read ({type(exc).__name__})"
            return
        for n, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                self.ledger_error = f"line {n} is not JSON"
                return
            if not isinstance(row, dict):
                self.ledger_error = f"line {n} is not a JSON object"
                return
            values = [row.get("chars"), row.get("estimated_credits")]
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0
                       for v in values):
                self.ledger_error = f"line {n} has no valid non-negative chars and estimated_credits"
                return
            self._sent_calls += 1
            self._sent_chars += values[0]
            self._sent_credits += values[1]

    # ------------------------------------------------------------------ core
    def enabled(self) -> bool:
        return self.mode in ("live", "recorded")

    def _recording_path(self, rdigest: str) -> Path | None:
        return self.store / f"{rdigest[:24]}.json" if self.store else None

    def _authorised(self) -> tuple[bool, str]:
        if self.client is None or not self.client.available():
            return False, "SIE_API_KEY is not set in the local environment"
        if self.budget is None or self.policy is None:
            return False, "no approved SIE budget"
        if self._approved is None:
            decision = self.policy.authorize("sie_request", self.budget.scope(), {"max_calls": self.budget.max_calls})
            self._approved = decision.allowed
            self._why = decision.reason
        return self._approved, getattr(self, "_why", "")

    def _request(self, stage: str, capability: str, model: str, endpoint: str, body: dict, *, items: int, chars: int,
                 purpose: str, est_tokens: int | None = None) -> tuple[dict | None, SieCall]:
        rdigest = digest({"endpoint": endpoint, "body": body})
        est = est_tokens if est_tokens is not None else _estimate_tokens(chars)
        credits = round(est * PRICE_PER_M_TOKENS.get(model, 0) / 1e6 / CREDIT_USD, 3)
        call = SieCall(call_id=f"sie-{len(self.calls) + 1:03d}", stage=stage, capability=capability, model=model,
                       endpoint=endpoint, mode=self.mode, status="skipped", request_digest=rdigest, input_items=items,
                       input_chars=chars, estimated_tokens=est, estimated_credits=credits, purpose=purpose)
        self.calls.append(call)
        rec = self._recording_path(rdigest)

        def finish(payload, **update):
            self.calls[-1] = call.model_copy(update=update)
            return payload, self.calls[-1]

        if self.mode == "off":
            return finish(None, status="skipped", error="SIE disabled for this run; deterministic fallback used")
        if self.mode == "plan":
            return finish(None, status="planned")
        if rec is not None and rec.exists():
            stored, why = _load_recording(rec, rdigest)
            if stored is None:
                return finish(None, status="corrupt_recording",
                              error=f"recording {rec.name} {why}; not replayed and nothing sent (delete or replace it)")
            return finish(stored["response"], mode="recorded", status="ok", recorded_at=stored.get("recorded_at"),
                          recording=rec.name, request_id=stored.get("request_id"), input_tokens=stored.get("input_tokens"),
                          credits=stored.get("credits"), latency_ms=stored.get("latency_ms"))
        if self.mode == "recorded":
            return finish(None, status="missing_recording", error="no recording for this exact request")
        if self.ledger_error is not None:
            return finish(None, status="ledger_corrupt",
                          error=f"the spend ledger {self.ledger.name if self.ledger else ''} {self.ledger_error}; spending so "
                                "far is unknown, so no new spending until a person repairs or replaces it (nothing sent)")
        ok, why = self._authorised()
        if not ok:
            return finish(None, status="not_approved", error=why)
        if self._sent_calls + 1 > self.budget.max_calls or self._sent_chars + chars > self.budget.max_input_chars or \
                self._sent_credits + credits > self.budget.max_estimated_credits or \
                (model not in self.budget.models and model != "-") or stage.split(".")[0] not in self.budget.stages:
            return finish(None, status="budget_exceeded", error="outside the approved SIE budget")
        self._sent_calls += 1
        self._sent_chars += chars
        self._sent_credits += credits
        if self.ledger is not None:
            with self.ledger.open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"at": _now(), "stage": stage, "model": model, "chars": chars,
                                     "estimated_credits": credits, "request_digest": rdigest[:24]}) + "\n")
        start = self._clock()

        def tries() -> dict:
            return {"attempts": len(getattr(self.client, "attempts", []) or []) or 1,
                    "waited_s": round(float(getattr(self.client, "waited_s", 0.0) or 0.0), 3)}
        try:
            payload, headers = self.client.post(endpoint, body if body else None, method="POST" if body else "GET")
        except RankingError as exc:
            return finish(None, status="error", error=str(exc)[:200], latency_ms=round((self._clock() - start) * 1000, 1),
                          **tries())
        latency = round((self._clock() - start) * 1000, 1)
        usage = payload.get("usage") if isinstance(payload, dict) and isinstance(payload.get("usage"), dict) else {}
        lower = {k.lower(): v for k, v in headers.items()}
        credits_charged = usage.get("credits_charged_decimal") or usage.get("credits_charged") or \
            lower.get("x-sie-credits-debited-decimal") or lower.get("x-sie-credits-debited")
        request_id = lower.get("x-sie-request-id") or lower.get("x-trace-id")
        tokens = usage.get("input_tokens")
        recorded_at = _now()
        if rec is not None:
            rec.parent.mkdir(parents=True, exist_ok=True)
            safe_headers = {k: v for k, v in headers.items() if any(t in k.lower() for t in ("time", "trace", "request-id", "credits", "units"))}
            rec.write_text(json.dumps({"request_digest": rdigest, "endpoint": endpoint, "model": model, "stage": stage,
                                       "recorded_at": recorded_at, "request_id": request_id, "input_tokens": tokens,
                                       "credits": float(credits_charged) if credits_charged is not None else None,
                                       "latency_ms": latency, "headers": safe_headers, "response": payload}, indent=1), encoding="utf-8", newline="\n")
        return finish(payload, mode="live", status="ok", latency_ms=latency, request_id=request_id, input_tokens=tokens,
                      credits=float(credits_charged) if credits_charged is not None else None, recorded_at=recorded_at,
                      recording=rec.name if rec else None, **tries())

    def _update(self, call: SieCall | None, **update) -> None:
        if call is None:
            return
        for i, c in enumerate(self.calls):
            if c.call_id == call.call_id:
                self.calls[i] = c.model_copy(update=update)

    def note(self, call: SieCall | None, influence: str) -> None:
        self._update(call, influence=influence[:300])

    def _invalid(self, call: SieCall, why: str) -> None:
        self._update(call, status="invalid_response", error=why[:200])

    # ------------------------------------------------------------------ capabilities
    def list_models(self) -> tuple[list[str] | None, SieCall]:
        """GET /v1/models: which models the account can use (documented as a metadata read, not rate-limited)."""
        payload, call = self._request("availability.models", "model_listing", "-", "/v1/models", {}, items=0, chars=0,
                                      purpose="confirm that the configured models are available", est_tokens=0)
        rows = payload.get("models") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            if payload is not None:
                self._invalid(call, "model list has no models array")
            return None, call
        names = sorted(str(r.get("name")) for r in rows if isinstance(r, dict) and r.get("name"))
        missing = [m for m in MODELS.values() if m not in names]
        self._update(call, output_items=len(names), influence=("all configured models listed" if not missing
                                                               else "not listed: " + ", ".join(missing)))
        return names, call

    def score(self, stage: str, query: str, items: list[tuple[str, str]], instruction: str | None,
              purpose: str) -> tuple[dict[str, float] | None, SieCall]:
        model = MODELS["rerank"]
        body = {"query": {"text": query}, "items": [{"id": i, "text": t} for i, t in items]}
        if instruction:
            body["instruction"] = instruction
        chars = sum(len(t) for _, t in items) + len(query)
        est = sum(_estimate_tokens(len(query) + len(t)) for _, t in items)  # the query counts in every pair
        payload, call = self._request(stage, "rerank", model, f"/v1/score/{model}", body, items=len(items), chars=chars,
                                      purpose=purpose, est_tokens=est)
        if payload is None:
            return None, call
        try:
            scores = dict(validate_scores(payload, [i for i, _ in items]))
        except RankingError as exc:
            self._invalid(call, str(exc))
            return None, call
        self._update(call, output_items=len(scores))
        return scores, call

    def encode(self, stage: str, items: list[tuple[str, str]], is_query: bool, purpose: str,
               instruction: str | None = None) -> tuple[dict[str, list[float]] | None, SieCall]:
        model = MODELS["dense_embedding"]
        params: dict = {"output_types": ["dense"]}
        if is_query:
            params["options"] = {"is_query": True}
        if instruction:
            params["instruction"] = instruction
        body = {"items": [{"id": i, "text": t} for i, t in items], "params": params}
        payload, call = self._request(stage, "dense_embedding", model, f"/v1/encode/{model}", body, items=len(items),
                                      chars=sum(len(t) for _, t in items), purpose=purpose)
        if payload is None:
            return None, call
        rows = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or len(rows) != len(items):
            self._invalid(call, "encode returned a different number of items")
            return None, call
        if any(isinstance(row, dict) and "id" in row and str(row["id"]) != iid for (iid, _), row in zip(items, rows, strict=False)):
            self._invalid(call, "encode returned items in a different order (or with other ids) than requested")
            return None, call
        vectors, dims = {}, None
        for (iid, _), row in zip(items, rows, strict=False):
            values = ((row or {}).get("dense") or {}).get("values")
            if not isinstance(values, list) or not values or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in values):
                self._invalid(call, f"encode returned an invalid vector for {iid}")
                return None, call
            if dims is not None and len(values) != dims:
                self._invalid(call, "encode returned vectors of different sizes")
                return None, call
            dims = len(values)
            vectors[iid] = [float(x) for x in values]
        self._update(call, output_items=len(vectors))
        return vectors, call

    def extract_fields(self, stage: str, text: str, schema: dict, purpose: str) -> tuple[dict | None, SieCall]:
        model = MODELS["structured_extraction"]
        clipped = text[:MAX_CONTEXT_CHARS[model]]
        body = {"items": [{"text": clipped}], "params": {"output_schema": schema}}
        payload, call = self._request(stage, "structured_extraction", model, f"/v1/extract/{model}", body, items=1,
                                      chars=len(clipped) + len(json.dumps(schema)), purpose=purpose)
        if payload is None:
            return None, call
        rows = payload.get("items") if isinstance(payload, dict) else None
        data = (rows[0] or {}).get("data") if isinstance(rows, list) and rows else None
        if not isinstance(data, dict):
            self._invalid(call, "extract returned no data object")
            return None, call
        self._update(call, output_items=len(data))
        return data, call

    def decide(self, stage: str, text: str, qid: str, instructions: str, criteria: dict[str, str],
               purpose: str) -> tuple[dict[str, float] | None, SieCall]:
        model = MODELS["classification"]
        clipped = text[:MAX_CONTEXT_CHARS[model]]
        schema = {qid: {"type": "choice", "instructions": instructions, "criteria": criteria}}
        body = {"items": [{"text": clipped}], "params": {"output_schema": schema}}
        payload, call = self._request(stage, "classification", model, f"/v1/extract/{model}", body, items=1,
                                      chars=len(clipped) + len(json.dumps(schema)), purpose=purpose)
        if payload is None:
            return None, call
        rows = payload.get("items") if isinstance(payload, dict) else None
        probs = (((rows[0] or {}).get("data") or {}).get(qid) or {}).get("probabilities") if isinstance(rows, list) and rows else None
        if not isinstance(probs, dict) or set(probs) - set(criteria) or not all(
                isinstance(v, (int, float)) and 0 <= v <= 1 for v in probs.values()):
            self._invalid(call, "decide returned no valid probabilities")
            return None, call
        self._update(call, output_items=len(probs))
        return {k: float(v) for k, v in probs.items()}, call

    # ------------------------------------------------------------------ reporting
    def summary(self) -> dict:
        by_status: dict[str, int] = {}
        for c in self.calls:
            by_status[c.status] = by_status.get(c.status, 0) + 1
        live = [c for c in self.calls if c.mode == "live" and c.status == "ok"]
        return {"mode": self.mode, "calls": len(self.calls), "by_status": by_status,
                "live_requests": len(live), "recorded_reused": sum(1 for c in self.calls if c.mode == "recorded" and c.status == "ok"),
                "input_tokens_reported": sum(c.input_tokens or 0 for c in self.calls if c.status == "ok"),
                "credits_reported": round(sum(c.credits or 0 for c in live), 4),
                "estimated_tokens": sum(c.estimated_tokens for c in self.calls),
                "estimated_credits": round(sum(c.estimated_credits for c in self.calls), 2),
                "models": sorted({c.model for c in self.calls})}


def _load_recording(rec: Path, rdigest: str) -> tuple[dict | None, str]:
    """A stored response, or None and why it cannot be trusted (unreadable, for another request, no response)."""
    try:
        stored = json.loads(rec.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None, "is not readable JSON"
    if not isinstance(stored, dict):
        return None, "is not a JSON object"
    if stored.get("request_digest") not in (None, rdigest):
        return None, "was recorded for a different request (request digest differs)"
    if "response" not in stored:
        return None, "holds no response"
    return stored, ""


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
