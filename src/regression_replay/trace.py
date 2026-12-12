"""Per-inference trace, built from a run's or an investigation's recorded files only (nothing is re-run or sent).

One record per inference: the method, the model (None for rules), the pool it ranked (name, size, fingerprint), the
item's rank and raw score with the score's scale, the selection rule that turned the score into a decision, input and
output references (digests or recording names, never the text itself), the time, whether the result was a live
request, a replayed recording, a local computation or a fallback, the estimated and the actual cost, and the
downstream decision it fed. Report text, test source, headers and keys are never copied; ``redact`` scrubs anything
that looks like a credential.

``v1_trace(run_dir)``           rankings -> chosen attempt -> verdict -> recovery steps -> next action.
``v2_trace(inv_dir, issue)``    candidate pool -> BM25 -> dense recall -> rerank -> relate -> select -> experiments ->
                                decision record -> what a maintainer can act on.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .models import digest

SCALES = {
    "changed_first": "diff position turned into a descending count (pool size .. 1); an order, not a relevance score",
    "bm25": "BM25 term-match score, unbounded (0 means no shared term); comparable only within one ranking",
    "sie": "raw reranker relevance score from Qwen/Qwen3-Reranker-4B; not a probability; comparable only within one "
           "ranking",
    "hybrid": "reciprocal rank fusion score, sum of 1/(60 + rank) over the arms; positions only, not a probability",
    "dense": "cosine similarity between Qwen/Qwen3-Embedding-4B vectors, -1..1; not a probability",
    "rerank": "raw reranker relevance score from Qwen/Qwen3-Reranker-4B; not a probability",
}
RULES = {
    "changed_first": "rank 1 becomes attempt 1 when changed_first is the primary strategy",
    "bm25": "rank 1 becomes attempt 1 when bm25 is the primary strategy",
    "sie": "rank 1 becomes attempt 1 when sie is the primary strategy",
    "hybrid": "rank 1 becomes attempt 1 when hybrid is the primary strategy",
}
RERANK_PRICE = 0.0425      # USD per 1M input tokens, Qwen/Qwen3-Reranker-4B catalog price
CREDIT_USD = 0.00001
_SECRET_KEY = re.compile(r"(?i)(token|secret|password|api[_-]?key|authorization|bearer|cookie)")
_SECRET_VALUE = re.compile(r"(?i)(bearer\s+\S+|sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{16,})")


class TraceError(ValueError):
    """The requested trace cannot be built from the recorded files."""


def redact(value):
    """Credential-looking keys and values replaced; everything else unchanged."""
    if isinstance(value, dict):
        return {k: ("[redacted]" if _SECRET_KEY.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub("[redacted]", value)
    return value


def _ref(value) -> str | None:
    return None if value is None else "sha256:" + (value if re.fullmatch(r"[0-9a-f]{64}", str(value)) else digest(value))[:16]


def _record(**kw) -> dict:
    base = {k: None for k in ("id", "stage", "method", "model", "pool", "rank", "raw_score", "score_scale",
                              "selection_rule", "input_ref", "output_ref", "at", "cache_status", "fallback",
                              "estimated_cost", "actual_cost", "decision")}
    base.update(kw)
    return redact(base)


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _events(run_dir: Path) -> list[dict]:
    path = run_dir / "events.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


def _rerank_estimate(pool: list[dict], query_chars: int | None) -> dict:
    """Estimated credits of one rerank request from the candidate texts' sizes (4 characters per token)."""
    if not pool or query_chars is None:
        return {"credits": None, "basis": "not estimated (pool text not recorded)"}
    tokens = sum(max(1, math.ceil((query_chars + len(t)) / 4)) for t in pool)
    return {"credits": round(tokens * RERANK_PRICE / 1e6 / CREDIT_USD, 1), "basis": "catalog price, 4 characters per token"}


# ----------------------------------------------------------------------------------------------- V1
def v1_trace(run_dir: Path) -> dict:
    """The inferences of one V1 run: every ranking, the chosen attempts, the verdicts and any recovery steps."""
    from .models import CandidatePool, Claim
    from .plan import ReplayPlan
    run_dir = Path(run_dir)
    if not (run_dir / "rankings.json").exists():
        raise TraceError(f"{run_dir} has no rankings.json; it is not a V1 run folder")
    rankings = _read(run_dir / "rankings.json")
    plan = ReplayPlan.model_validate(_read(run_dir / "plan.json")) if (run_dir / "plan.json").exists() else None
    pool = CandidatePool.model_validate(_read(run_dir / "pool.json")) if (run_dir / "pool.json").exists() else None
    claim = plan.claim if plan else (Claim.model_validate(_read(run_dir / "claim.json"))
                                     if (run_dir / "claim.json").exists() else None)
    texts = {c.id: c.rank_text() for c in pool.candidates} if pool else {}
    events = _events(run_dir)
    ranked_at = next((e["timestamp"] for e in events if e.get("state") == "CANDIDATES_RANKED"), None)
    attempts = plan.attempts if plan else []
    primary = plan.primary_strategy if plan else None
    inferences: list[dict] = []
    for n, r in enumerate(rankings, 1):
        entries = r.get("entries") or []
        excluded = set(r.get("excluded") or [])
        chosen = next((a for a in attempts if a.selected_by.split(" ")[0] == r["strategy"] and
                       ({x.candidate_id for x in attempts if x.attempt < a.attempt} == excluded or
                        (a.attempt == 1 and not excluded))), None)
        top_id = entries[0]["candidate_id"] if entries else None
        if chosen is not None and chosen.candidate_id == top_id:
            decision = f"chose attempt {chosen.attempt}: {chosen.selector}"
        elif r["strategy"] == primary and not excluded and attempts and attempts[0].guided:
            decision = "not used: a reviewer supplied the first test"
        else:
            decision = "comparison only: did not choose the test"
        remote = r["strategy"] in ("sie", "hybrid")
        usage = r.get("usage") or {}
        charged = usage.get("credits_charged", (usage.get("sie") or {}).get("credits_charged"))
        query_chars = len(claim.query_text()) if claim else None
        pool_texts = [t for cid, t in texts.items() if cid not in excluded]
        inferences.append(_record(
            id=f"v1-rank-{n}", stage="rank_tests", method=r["strategy"],
            model=r["model"] if remote else None,
            pool={"name": "discovered candidate tests" + (f" minus {len(excluded)} tried" if excluded else ""),
                  "size": r["candidate_count"], "fingerprint": r["pool_fingerprint"][:16]},
            rank=1 if top_id else None, raw_score=entries[0]["score"] if entries else None,
            score_scale=SCALES.get(r["strategy"]),
            selection_rule=(RULES.get(r["strategy"]) if not excluded else
                            "recovery ranking of the untried tests for the claim plus the missing condition: the "
                            "highest-ranked one that covers part of it becomes the next attempt"),
            input_ref=_ref(r["query_fingerprint"]), output_ref=_ref([(e["candidate_id"], e["score"]) for e in entries]),
            at=ranked_at if not excluded else None,
            cache_status=("live request (recorded in rankings.json)" if remote else "local computation"),
            fallback=False,
            estimated_cost=(_rerank_estimate(pool_texts, query_chars) if remote else {"credits": 0, "basis": "local"}),
            actual_cost=({"credits": charged, "basis": "SIE usage.credits_charged"} if remote else
                         {"credits": 0, "basis": "local computation"}),
            decision=decision, top=[{"rank": e["rank"] + 1, "candidate": e["candidate_id"], "score": e["score"]}
                                    for e in entries[:3]], request_id=r.get("request_id"),
            latency_ms=r.get("latency_ms")))
    for path in sorted(run_dir.glob("attempt-*/attempt.json")):
        record = _read(path)
        d = record.get("decision") or {}
        a = record.get("attempt") or {}
        verifying = [e for e in events if e.get("state") == "VERIFYING"]
        inferences.append(_record(
            id=f"v1-verify-{a.get('attempt')}", stage="verify",
            method=f"deterministic verifier (rules {d.get('rules', '1')} as recorded)", model=None,
            pool={"name": "side runs of the approved attempt", "size": len(record.get("runs") or []), "fingerprint": None},
            selection_rule="the decision table in docs/verification.md; no model sees the results",
            input_ref=_ref([(r.get("side"), r.get("repeat"), r.get("status"), r.get("test_file_sha256"))
                            for r in record.get("runs") or []]),
            output_ref=_ref(d), at=verifying[-1]["timestamp"] if verifying else None,
            cache_status="local computation", fallback=False, estimated_cost={"credits": 0, "basis": "local"},
            actual_cost={"credits": 0, "basis": "local computation"},
            decision=f"attempt {a.get('attempt')} ({a.get('selector')}): {d.get('verdict')}"
                     + (f"; {(d.get('reasons') or [''])[0][:240]}" if d.get("reasons") else "")))
    recovery = _read(run_dir / "recovery.json") if (run_dir / "recovery.json").exists() else {"steps": []}
    for i, step in enumerate(recovery.get("steps", []), 1):
        ranking = step.get("ranking") or {}
        top = (ranking.get("top") or [{}])[0]
        inferences.append(_record(
            id=f"v1-recovery-{i}", stage="recovery", method=ranking.get("strategy") or "rules",
            model=ranking.get("model") if ranking.get("strategy") in ("sie", "hybrid") else None,
            pool={"name": "untried candidates", "size": ranking.get("candidate_count"),
                  "fingerprint": (ranking.get("pool_fingerprint") or "")[:16] or None},
            rank=next((r.get("rank") for r in ranking.get("top") or [] if r.get("candidate") == step.get("chosen")),
                      top.get("rank")),
            raw_score=next((r.get("score") for r in ranking.get("top") or [] if r.get("candidate") == step.get("chosen")),
                           top.get("score")),
            score_scale=SCALES.get(ranking.get("strategy") or ""),
            selection_rule="highest-ranked untried candidate covering the missing condition; a zero BM25 score is "
                           "never evidence; caps on attempts, credits and time",
            input_ref=_ref(step.get("query_digest")), output_ref=_ref(ranking) if ranking else None, at=step.get("at"),
            cache_status="local computation" if not step.get("sie_calls") else "live request",
            fallback=False, estimated_cost={"credits": step.get("estimated_credits"), "basis": "catalog price"},
            actual_cost={"credits": None if step.get("sie_calls") else 0,
                         "basis": "see rankings.json usage" if step.get("sie_calls") else "local computation"},
            decision=(f"proposed attempt {step.get('new_attempt')}: {step.get('chosen')}; awaits approval"
                      if step.get("status") == "awaiting_approval" else f"stopped: {step.get('reason')}")))
    state = events[-1] if events else {}
    if state.get("state") == "AWAITING_APPROVAL":
        action = "approve or decline the attempt shown by `rr approval RUN` (its scope digest is new)"
    elif state.get("state") in ("VERIFIED",):
        action = "review what the verdict does not prove (report.md), then use the evidence"
    elif state.get("state") in ("NOT_DEMONSTRATED", "UNVERIFIED"):
        action = "read the verdict's reasons; `rr next-attempt RUN` proposes a bounded next attempt or says why not"
    else:
        action = f"run state {state.get('state')}: {state.get('detail', '')[:160]}"
    return {"schema": "rr.trace/1", "kind": "v1", "run": run_dir.name, "primary_strategy": primary,
            "state": state.get("state"), "inferences": inferences, "actionable": action}


# ----------------------------------------------------------------------------------------------- V2
def _recording_scores(inv_dir: Path, call: dict) -> dict[str, float]:
    store = inv_dir.parent / "sie"
    path = store / str(call.get("recording") or "")
    if not call.get("recording") or not path.is_file():
        return {}
    try:
        rows = (_read(path).get("response") or {}).get("scores") or []
    except (ValueError, OSError):
        return {}
    return {str(r.get("item_id")): float(r["score"]) for r in rows if isinstance(r, dict) and "score" in r}


def _sie_record(call: dict, stage: str, rank, raw, scale, rule, pool, decision) -> dict:
    mode, status = call.get("mode"), call.get("status")
    cache = {"recorded": "replayed recording (no request sent)", "live": "live request", "plan": "planned only",
             "off": "SIE off"}.get(mode, mode)
    return _record(id=call.get("call_id"), stage=stage, method={"discovery.recall": "dense embedding cosine",
                                                                "discovery.rerank": "cross-encoder rerank"}.get(stage, stage),
                   model=call.get("model"), pool=pool, rank=rank, raw_score=raw, score_scale=scale, selection_rule=rule,
                   input_ref=_ref(call.get("request_digest")),
                   output_ref=f"recording:{call['recording']}" if call.get("recording") else None,
                   at=call.get("recorded_at"), cache_status=f"{cache}; status {status}", fallback=status != "ok",
                   estimated_cost={"credits": call.get("estimated_credits"), "basis": "catalog price, 4 characters per token"},
                   actual_cost={"credits": call.get("credits"), "basis": "SIE-reported credits of the recorded response"},
                   decision=decision)


def v2_trace(inv_dir: Path, issue: int | None) -> dict:
    """One issue's path through a recorded V2 investigation, ending with what a maintainer can act on."""
    inv_dir = Path(inv_dir)
    if issue is None:
        raise TraceError("a V2 trace follows one issue: pass --issue N")
    inv = _read(inv_dir / "investigation.json")
    cands = inv["discovery"]["candidates"]
    c = next((x for x in cands if x["number"] == issue), None)
    if c is None:
        raise TraceError(f"#{issue} is not a discovery candidate of {inv['pr_url']}")
    calls = inv.get("sie", {}).get("calls") or []
    explicit = {str(k) for k in (inv["pr"].get("explicit") or {})}
    related = next((r for r in inv.get("related", []) if r["number"] == issue), None)
    out = [_record(id="pool", stage="candidate_pool", method="read-only GitHub search and explicit references",
                   model=None, pool={"name": "discovery candidates", "size": len(cands), "fingerprint": None},
                   selection_rule="explicit references, bounded keyword searches and a time window around the PR",
                   input_ref=_ref(inv["discovery"].get("queries")), output_ref=_ref([x["number"] for x in cands]),
                   at=inv.get("created_at"), cache_status="GitHub snapshot", fallback=False,
                   estimated_cost={"credits": 0, "basis": "no SIE"}, actual_cost={"credits": 0, "basis": "no SIE"},
                   decision=f"#{issue} entered the pool from: {', '.join(c['sources'])}")]
    bm_rank = c.get("bm25_rank")
    out.append(_record(id="bm25", stage="discovery.bm25", method="bm25", model=None,
                       pool={"name": "all candidates", "size": len(cands), "fingerprint": None}, rank=bm_rank,
                       raw_score=c.get("bm25"), score_scale=SCALES["bm25"],
                       selection_rule="without SIE an unlinked candidate is related only at BM25 rank 3 or better with a "
                                      "positive score",
                       input_ref=_ref(inv["pr"].get("title")), output_ref=None, at=inv.get("created_at"),
                       cache_status="local computation", fallback=inv["discovery"]["strategy"] != "sie",
                       estimated_cost={"credits": 0, "basis": "local"}, actual_cost={"credits": 0, "basis": "local"},
                       decision=("used for the ranking" if inv["discovery"]["strategy"] != "sie" else
                                 "recorded next to SIE; with SIE on it decided nothing for this issue")))
    recall = [x for x in calls if x.get("stage") == "discovery.recall"]
    doc_call = next((x for x in recall if x.get("input_items") == len(cands)), recall[-1] if recall else None)
    shortlist = sum(1 for x in cands if "rerank_rank" in x)
    if doc_call is not None:
        on = "rerank_rank" in c
        out.append(_sie_record(doc_call, "discovery.recall", c.get("dense_rank"), c.get("dense"), SCALES["dense"],
                               "the dense top 15 join the explicit references and keyword-search hits on the rerank "
                               "shortlist", {"name": "all candidates", "size": len(cands), "fingerprint": None},
                               ("shortlisted for rerank" if on else "not shortlisted") +
                               (" (also an explicit reference)" if str(issue) in explicit else "")))
    rr_call = next((x for x in calls if x.get("stage") == "discovery.rerank"), None)
    if rr_call is not None:
        raw = _recording_scores(inv_dir, rr_call).get(str(issue), c.get("rerank"))
        threshold = 0.5
        out.append(_sie_record(rr_call, "discovery.rerank", c.get("rerank_rank"), raw, SCALES["rerank"],
                               f"an unlinked candidate scoring >= {threshold} is related as similar; the score orders "
                               "issues within a priority tier",
                               {"name": "rerank shortlist", "size": shortlist, "fingerprint": None},
                               ("not scored (not on the shortlist)" if raw is None else
                                f"{'at or above' if raw >= threshold else 'below'} the {threshold} threshold")))
    out.append(_record(id="relate", stage="relate", method="rules", model=None,
                       pool={"name": "candidates", "size": len(cands), "fingerprint": None},
                       selection_rule="explicit references are always related; otherwise the SIE threshold or the BM25 "
                                      "top 3 (positive score) decides",
                       input_ref=_ref(c.get("sources")), output_ref=_ref(related.get("relationships") if related else None),
                       at=inv.get("created_at"), cache_status="local computation", fallback=False,
                       estimated_cost={"credits": 0, "basis": "local"}, actual_cost={"credits": 0, "basis": "local"},
                       decision=("related: " + "; ".join(related["relationships"])) if related else "not related"))
    selected = inv.get("selected") or []
    out.append(_record(id="select", stage="select", method="rules", model=None,
                       pool={"name": "related reports", "size": len(inv.get("related") or []), "fingerprint": None},
                       rank=selected.index(issue) + 1 if issue in selected else None,
                       selection_rule="alternate reports opened after the merge with issues the PR links, then fill; "
                                      "skip reports without reproduction information",
                       input_ref=_ref([r["number"] for r in inv.get("related") or []]), output_ref=_ref(selected),
                       at=inv.get("created_at"), cache_status="local computation", fallback=False,
                       estimated_cost={"credits": 0, "basis": "local"}, actual_cost={"credits": 0, "basis": "local"},
                       decision=(f"selected (position {selected.index(issue) + 1} of {len(selected)})"
                                 if issue in selected else "not selected")))
    experiments = [e for e in inv.get("experiments") or [] if e["scenario_id"].startswith(f"i{issue}_")]
    out.append(_record(id="experiments", stage="plan", method="typed templates", model=None,
                       pool={"name": "scenarios of the issue", "size": len(experiments), "fingerprint": None},
                       selection_rule="one experiment per runnable configuration, plus controls and contrasts",
                       input_ref=_ref([e["scenario_id"] for e in experiments]),
                       output_ref=_ref([e.get("id") for e in experiments]), at=inv.get("created_at"),
                       cache_status="local computation", fallback=False, estimated_cost={"credits": 0, "basis": "local"},
                       actual_cost={"credits": 0, "basis": "local"},
                       decision=(f"{len(experiments)} experiment(s) planned: " + ", ".join(e["id"] for e in experiments))
                       if experiments else "no experiment planned"))
    actionable = {"status": None, "action": None, "closure": None, "follow_up_actions": [], "source": None}
    for rel in ("regenerated/decision.json", "decision.json"):
        path = inv_dir / rel
        if path.exists():
            dec = next((i for i in _read(path).get("issues", []) if i.get("number") == issue), None)
            if dec is not None:
                actionable = {"status": dec.get("status"), "action": dec.get("action"), "closure": dec.get("closure"),
                              "follow_up_actions": dec.get("follow_up_actions") or [], "source": rel}
                out.append(_record(id="decision", stage="decide", method="decision record (deterministic)", model=None,
                                   pool={"name": "observations of the issue", "size": None, "fingerprint": None},
                                   selection_rule="closure only when every scenario is resolved and every control "
                                                  "preserved; SIE never produces a closure recommendation",
                                   input_ref=_ref(dec.get("evidence")), output_ref=_ref(dec), at=None,
                                   cache_status=f"read from {rel}", fallback=False,
                                   estimated_cost={"credits": 0, "basis": "local"},
                                   actual_cost={"credits": 0, "basis": "local"},
                                   decision=f"{dec.get('status')}: {dec.get('action')} (closure {dec.get('closure')})"))
            break
    return {"schema": "rr.trace/1", "kind": "v2", "investigation": inv.get("pr_url"), "issue": issue,
            "inferences": out, "actionable": actionable}


def render(trace: dict) -> str:
    """Plain text, one block per inference."""
    head = (f"Trace of V1 run {trace['run']} (primary {trace['primary_strategy']}; state {trace['state']})"
            if trace["kind"] == "v1" else f"Trace of #{trace['issue']} in {trace['investigation']}")
    lines = [head]
    for i in trace["inferences"]:
        pool = i.get("pool") or {}
        score = "" if i.get("raw_score") is None else f"; raw score {i['raw_score']}"
        lines.append(f"\n[{i['id']}] {i['stage']}: {i['method']}" + (f" ({i['model']})" if i.get("model") else ""))
        lines.append(f"  pool {pool.get('name')} ({pool.get('size')})" + (f"; rank {i['rank']}" if i.get("rank") else "")
                     + score)
        if i.get("score_scale"):
            lines.append(f"  scale: {i['score_scale']}")
        lines.append(f"  rule: {i.get('selection_rule')}")
        cost = i.get("actual_cost") or {}
        lines.append(f"  {i.get('cache_status')}; cost {cost.get('credits')} credits ({cost.get('basis')}); "
                     f"estimated {(i.get('estimated_cost') or {}).get('credits')}")
        lines.append(f"  in {i.get('input_ref')} -> out {i.get('output_ref')}" + (f" at {i['at']}" if i.get("at") else ""))
        lines.append(f"  decision: {i.get('decision')}")
    act = trace["actionable"]
    lines.append("\nWhat a maintainer can act on: " + (act if isinstance(act, str) else
                 f"{act.get('action')} (status {act.get('status')}, closure {act.get('closure')}"
                 + (f"; also {', '.join(act['follow_up_actions'])}" if act.get("follow_up_actions") else "") + ")"))
    return redact("\n".join(lines))
