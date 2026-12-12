"""Bounded recovery for a V1 replay run whose attempt did not demonstrate the claim.

``rr next-attempt RUN`` reads the latest attempt's recorded verdict and runs, and either proposes one new attempt that
waits for a fresh human approval, or stops and says why. It never executes anything.

When it proposes an attempt
  * ``NOT_DEMONSTRATED``: the test passed on both revisions. The missing condition is the claim's terms the test does
    not mention (``missing_condition``), as the automatic first retry already did.
  * wrong condition: the baseline failed and the candidate passed, but the failing assertion exercised another input
    than the claim's (rules v2 condition matching on the assertion evidence, ``rules_v2.assess_failure``). The missing
    condition is the claim's condition the assertion did not show; what it exercised instead is kept as evidence.
  The remaining candidates are reranked with the claim plus the missing condition. The first candidate in that order
  whose text shares something with the missing condition is proposed; a zero BM25 score is never evidence. The
  selection reason states what the previous test exercised, what was missing and what the new test covers.

When it stops (and proposes nothing)
  * the attempt was VERIFIED (nothing to recover), or the evidence contradicts the fix (STILL_FAILING,
    POSSIBLE_REGRESSION): it never keeps searching only to get a green result;
  * inconclusive infrastructure: invalid or timed-out runs, a blocked execution, or a ranking service that did not
    answer (no other ranking is substituted);
  * the verdict names no missing test condition (for example the claim lacks typed proof conditions);
  * a cap is reached: attempts, SIE credits (spent plus the estimate for the next ranking, checked before any request)
    or elapsed execution time; or no untried candidate covers the missing condition.

Every step, proposed or stopped, is appended to ``recovery.json`` in the run with the previous attempt's verdict and
reasons, the ranking, any errors and the budget figures. Previous attempts stay in the plan. A new attempt has its own
scope digest, so the approval of an earlier attempt never covers it.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .models import Candidate, CandidatePool, Claim, SideRun, digest, fragment_pieces, squash
from .plan import AttemptPlan, ReplayPlan, attempt_plan
from .policy import Policy, scope_digest
from .ranking import LOCAL_STRATEGIES, RankingError, Ranking, rank
from .text import words

RERANK_PRICE_PER_M_TOKENS = 0.0425   # Qwen/Qwen3-Reranker-4B catalog price (USD per 1M input tokens), as in sie.py
CREDIT_USD = 0.00001                 # SIE FAQ: one credit is worth $0.00001


@dataclass
class RecoveryLimits:
    max_attempts: int = 3          # attempts in the plan, the first one included
    max_credits: float = 300.0     # SIE credits for rankings in this run: charged so far plus the next estimate
    max_elapsed_s: float = 3600.0  # execution time recorded for the run's attempts


@dataclass
class Assessment:
    kind: str                       # not_demonstrated | wrong_condition | stop
    verdict: str
    reason: str
    missing: list[str] = field(default_factory=list)     # fragments the next test should exercise
    terms: list[str] = field(default_factory=list)       # claim terms the tried test does not mention
    exercised: list[str] = field(default_factory=list)   # what the failing assertion exercised instead
    evidence: str = ""


@dataclass
class RecoveryResult:
    status: str                     # awaiting_approval | stopped
    reason: str
    attempt: AttemptPlan | None = None
    scope_digest: str | None = None
    step: dict = field(default_factory=dict)


def missing_condition(claim: Claim, tried_text: str, pool: CandidatePool, limit: int = 8) -> list[str]:
    """Claim terms the failed candidate does not mention, most specific first (rare in the pool).

    Terms come from the claim's own symptom, input, expected behaviour and observable, not from the
    issue title, which may summarise several symptoms at once.
    """
    tried = set(words(tried_text))
    pool_docs = [set(words(c.rank_text())) for c in pool.candidates]
    terms, seen = [], set()
    specific = "\n".join(x for x in [claim.reported_symptom, claim.triggering_input or "", claim.expected_behavior,
                                     claim.observable_assertion] if x)
    for term in words(specific):
        if term in tried or term in seen or len(term) < 3 and not term.isdigit():
            continue
        seen.add(term)
        df = sum(term in doc for doc in pool_docs)
        terms.append((df if df else len(pool_docs) + 1, term))
    terms.sort(key=lambda x: x[0])
    return [t for _, t in terms[:limit]]


def _stop(verdict: str, reason: str) -> Assessment:
    return Assessment("stop", verdict, reason)


def _rebuilt(run: SideRun, run_dir: Path | None, attempt: AttemptPlan, sources: Path | None) -> SideRun:
    """The run with assertion evidence: as recorded, or rebuilt from the original JUnit XML and the approved test
    source (content-addressed under ``sources``) for records made before the runner kept it."""
    if not run.outcomes or run.outcomes[0].assertion is not None or run_dir is None or sources is None:
        return run
    from .recheck import SourceStore, reparse
    source, _ = SourceStore(sources).get(attempt.test_file_sha256)
    if source is None:
        return run
    rebuilt, problems, _ = reparse(run, run_dir / f"attempt-{attempt.attempt}" / f"{run.side}-{run.repeat}", attempt,
                                   source, None)
    return run if problems else rebuilt


def assess(plan: ReplayPlan, record: dict, pool: CandidatePool | None = None, sources: Path | None = None,
           run_dir: Path | None = None) -> Assessment:
    """What the recorded attempt says is missing, or why recovery must stop."""
    from .rules_v2 import _found, _scope, assess_failure
    decision = record.get("decision") or {}
    verdict = decision.get("verdict", "")
    reasons = decision.get("reasons") or []
    attempt = AttemptPlan.model_validate(record["attempt"])
    runs = [SideRun.model_validate(r) for r in record.get("runs") or []]
    if verdict == "VERIFIED":
        return _stop(verdict, "the attempt was VERIFIED; nothing to recover")
    if verdict in ("STILL_FAILING", "POSSIBLE_REGRESSION"):
        return _stop(verdict, f"actual contradiction ({verdict}): the evidence contradicts the fix claim; stop and "
                              "review instead of looking for another test")
    if verdict == "BLOCKED":
        return _stop(verdict, "inconclusive infrastructure: the attempt was blocked by policy")
    problems = [f"{r.side} run {r.repeat}: {p}" for r in runs for p in r.problems]
    problems += [f"{r.side} run {r.repeat} timed out" for r in runs if r.timed_out]
    if problems or any(r.status == "invalid" for r in runs):
        return _stop(verdict, "inconclusive infrastructure: " + (problems[0] if problems else "a run is invalid"))
    by_side = {s: {r.status for r in runs if r.side == s} for s in ("baseline", "candidate")}
    tried_text = ""
    if pool is not None:
        tried_text = next((c.rank_text() for c in pool.candidates if c.id == attempt.candidate_id), "")
    terms = missing_condition(plan.claim, tried_text, pool) if pool is not None else []
    if verdict == "NOT_DEMONSTRATED" or (runs and by_side == {"baseline": {"passed"}, "candidate": {"passed"}}):
        # Nothing failed, so no claimed condition was demonstrated. The ones the tried test's text does not even show
        # come first; without that text (or when it shows them all) every claimed condition is still missing.
        fragments = list(dict.fromkeys(f for cond in plan.claim.expected_failure.all_conditions() for f in cond.any_of))
        flat = squash(tried_text)
        lacking = [f for f in fragments if not all(p in flat for p in fragment_pieces(f))] if tried_text else fragments
        missing = lacking or fragments
        if not missing and not terms:
            return _stop(verdict, "the verdict names no missing test condition (the claim states no failure "
                                  "condition and no claim term is missing); nothing tells which other test would help")
        return Assessment("not_demonstrated", verdict, "the test passed on both revisions, so it did not exercise the "
                          "reported condition", missing=missing, terms=terms, evidence="both revisions passed")
    if by_side == {"baseline": {"failed"}, "candidate": {"passed"}}:
        conditions = plan.claim.expected_failure.all_conditions()
        missing, exercised, why = [], [], ""
        for r in runs:
            if r.side != "baseline":
                continue
            r = _rebuilt(r, run_dir, attempt, sources)
            outcome = r.outcomes[0] if r.outcomes else None
            if outcome is None:
                continue
            match = assess_failure(plan.claim.expected_failure, outcome)
            if match.matched is not False or "does not show the claimed" not in match.reason:
                continue
            texts, _, _ = _scope(outcome)
            for cond in conditions:
                if not any(_found(f, texts) for f in cond.any_of):
                    missing += [f for f in cond.any_of if f not in missing]
            ev = outcome.assertion
            exercised += [x for x in ((ev.inputs if ev else []) or ([ev.statement] if ev else [])) if x not in exercised]
            why = why or match.reason
        if missing:
            return Assessment("wrong_condition", verdict, f"the baseline failed for another condition: {why}",
                              missing=missing, terms=terms, exercised=exercised,
                              evidence="the failing assertion's statement, inputs and recorded values")
    lead = reasons[0] if reasons else "no reason recorded"
    return _stop(verdict, f"the verdict names no missing test condition ({lead[:200]}); nothing tells which other "
                          "test would help")


def covers(text: str, assessment: Assessment) -> list[str]:
    """The parts of the missing condition a candidate's text shows: whole fragments, then single terms."""
    flat = squash(text)
    hits = [f for f in assessment.missing if all(p in flat for p in fragment_pieces(f))]
    own = set(words(text))
    wanted = list(dict.fromkeys([t for f in assessment.missing for t in words(f)] + assessment.terms))
    return hits + [t for t in wanted if t in own and t not in hits]


def recovery_query(claim: Claim, assessment: Assessment) -> str:
    lead = ("The previous test passed on both revisions, so it did not exercise: " if assessment.kind == "not_demonstrated"
            else "The previous test failed on the baseline for another input, so it did not exercise: ")
    return claim.query_text() + "\n" + lead + ", ".join(list(dict.fromkeys(assessment.missing + assessment.terms)))


def estimate_credits(query: str, items: list[Candidate]) -> float:
    """Estimated SIE credits for one rerank request over ``items`` (4 characters per token, the query counted with
    every item, catalog price). Actual charges come from SIE's response."""
    tokens = sum(max(1, math.ceil((len(query) + len(c.rank_text())) / 4)) for c in items)
    return round(tokens * RERANK_PRICE_PER_M_TOKENS / 1e6 / CREDIT_USD, 3)


def charged_credits(rankings: list[Ranking]) -> float:
    total = 0.0
    for r in rankings:
        usage = r.usage or {}
        for u in (usage, usage.get("sie") or {}):
            value = u.get("credits_charged_decimal", u.get("credits_charged"))
            if isinstance(value, (int, float, str)):
                try:
                    total += float(value)
                except ValueError:
                    pass
    return round(total, 3)


def elapsed_s(events: list[dict]) -> float:
    return round(sum(float(e.get("elapsed_s") or 0) for e in events if e.get("state") == "EVIDENCE_COLLECTED"), 1)


def choose(ranking: Ranking, pool: CandidatePool, assessment: Assessment, tried: set[str]) -> tuple[Candidate | None, list[str]]:
    """The highest-ranked untried candidate that covers part of the missing condition. A lexical score of zero is
    never evidence, whatever its position."""
    by_id = {c.id: c for c in pool.candidates}
    for entry in ranking.entries:
        if entry.candidate_id in tried or entry.candidate_id not in by_id:
            continue
        if ranking.strategy == "bm25" and entry.score <= 0:
            break
        hit = covers(by_id[entry.candidate_id].rank_text(), assessment)
        if hit:
            return by_id[entry.candidate_id], hit
    return None, []


def _log(run_dir: Path) -> dict:
    path = run_dir / "recovery.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"schema": "rr.recovery/1", "steps": []}


def _save(run_dir: Path, log: dict) -> None:
    (run_dir / "recovery.json").write_text(json.dumps(log, indent=2), encoding="utf-8", newline="\n")


def next_attempt(agent, run, limits: RecoveryLimits | None = None, strategy: str | None = None,
                 sources: Path | None = None) -> RecoveryResult:
    """Propose one new attempt awaiting approval, or stop with a reason. ``agent`` supplies the repository, profile,
    SIE client and model; ``run`` is the V1 run directory (agent.Run)."""
    from .agent import now
    limits = limits or RecoveryLimits()
    plan, pool = run.plan(), run.pool()
    results = {r["attempt"]["attempt"]: r for r in run.results()}
    last = plan.attempts[-1]
    record = results.get(last.attempt)
    decision = (record or {}).get("decision") or {}
    log = _log(run.dir)
    step: dict = {"at": now(), "limits": asdict(limits), "errors": [], "sie_calls": 0,
                  "previous": {"attempt": last.attempt, "candidate": last.candidate_id, "selector": last.selector,
                               "verdict": decision.get("verdict"), "reasons": (decision.get("reasons") or [])[:4]},
                  "earlier_attempts": [{"attempt": a.attempt, "candidate": a.candidate_id,
                                        "verdict": ((results.get(a.attempt) or {}).get("decision") or {}).get("verdict")}
                                       for a in plan.attempts[:-1]]}

    def stop(reason: str) -> RecoveryResult:
        step.update(status="stopped", reason=reason)
        log["steps"].append(step)
        _save(run.dir, log)
        run.audit.record("select_alternative", "permitted", "not required", f"recovery stopped: {reason[:300]}",
                         inputs={"attempt": last.attempt})
        return RecoveryResult("stopped", reason, step=step)

    if len(plan.attempts) >= limits.max_attempts:
        return stop(f"attempt budget exhausted: {len(plan.attempts)} of {limits.max_attempts} attempts are in the plan")
    if record is None:
        return stop(f"attempt {last.attempt} has not run yet; approve and run it before asking for another")
    spent_time = elapsed_s(run.events())
    step["elapsed_s"] = spent_time
    if spent_time >= limits.max_elapsed_s:
        return stop(f"time budget exhausted: {spent_time:.0f} s of execution recorded, limit {limits.max_elapsed_s:.0f} s")
    assessment = assess(plan, record, pool, sources, run.dir)
    step["assessment"] = asdict(assessment)
    if assessment.kind == "stop":
        return stop(assessment.reason)
    strategy = strategy or plan.primary_strategy
    tried = {a.candidate_id for a in plan.attempts}
    remaining = [c for c in pool.candidates if c.id not in tried]
    if not remaining:
        return stop("no untried candidate is left in the pool")
    query = recovery_query(plan.claim, assessment)
    local = strategy in LOCAL_STRATEGIES
    spent = charged_credits(plan.rankings)
    estimate = 0.0 if local else estimate_credits(query, remaining)
    step.update(strategy=strategy, credits_charged_so_far=spent, estimated_credits=estimate, query_digest=digest(query))
    if spent + estimate > limits.max_credits:
        return stop(f"cost budget exhausted: {spent:.1f} credits charged so far plus an estimated {estimate:.1f} for "
                    f"the next {strategy} ranking would pass the {limits.max_credits:.1f} credit limit; nothing was sent")
    changes = agent.environment_changes(plan)
    if changes:
        step["warnings"] = [f"{c}; executing this plan will be BLOCKED until it is planned and approved again"
                            for c in changes]
    policy = Policy(run.audit, run.approvals())
    policy.authorize("select_alternative", inputs={"excluded": sorted(tried), "missing": assessment.missing[:8],
                                                   "terms": assessment.terms[:8], "strategy": strategy})
    try:
        step["sie_calls"] = 0 if local else 1
        ranking = rank(strategy, query, pool, None if local else agent.sie, agent.model, exclude=tried)
    except RankingError as exc:
        step["errors"].append(str(exc)[:300])
        return stop(f"inconclusive infrastructure: the {strategy} ranking is unavailable ({str(exc)[:160]}); no other "
                    "ranking was used")
    plan.rankings.append(ranking)
    (run.dir / "rankings.json").write_text(json.dumps([r.model_dump() for r in plan.rankings], indent=2),
                                           encoding="utf-8", newline="\n")
    by_id = {c.id: c for c in pool.candidates}
    step["ranking"] = {"strategy": ranking.strategy, "model": ranking.model, "excluded": sorted(tried),
                       "candidate_count": ranking.candidate_count,
                       "pool_fingerprint": ranking.pool_fingerprint, "query_fingerprint": ranking.query_fingerprint,
                       "top": [{"rank": e.rank + 1, "candidate": e.candidate_id, "score": e.score,
                                "covers": covers(by_id[e.candidate_id].rank_text(), assessment)}
                               for e in ranking.entries[:5]]}
    chosen, hit = choose(ranking, pool, assessment, tried)
    if chosen is None:
        return stop("no remaining candidate covers the missing condition (" + ", ".join(
            (assessment.missing + assessment.terms)[:6]) + "); stopping rather than searching for a passing test")
    position = next(e.rank + 1 for e in ranking.entries if e.candidate_id == chosen.id)
    previous = (f"attempt {last.attempt} ({last.selector.rsplit('.', 1)[-1]}) " +
                (f"failed on the baseline for another input: its failing assertion exercised "
                 f"{'; '.join(assessment.exercised[:2]) or 'another input'}, not {' | '.join(assessment.missing)}"
                 if assessment.kind == "wrong_condition" else "passed on both revisions"))
    why = (f"recovery: {previous}. Rank {position} of {ranking.candidate_count} remaining by {ranking.strategy} "
           f"({ranking.model}) for the claim plus the missing condition; it covers {', '.join(hit[:6])}")
    attempt = attempt_plan(agent.repo, agent.profile, pool, chosen, len(plan.attempts) + 1, f"{strategy} (recovery)", why)
    policy.authorize("create_replay_plan", inputs={"selector": chosen.selector})
    plan.attempts.append(attempt)
    run.save_plan(plan)
    scope = plan.scope(attempt)
    sd = scope_digest(scope)
    run.transition("ALTERNATIVE_REQUIRED", f"recovery after attempt {last.attempt}: {assessment.reason[:300]}",
                   missing=assessment.missing[:8], exercised=assessment.exercised[:2])
    run.transition("PLAN_CREATED", f"attempt {attempt.attempt}: {attempt.selector}", selector=attempt.selector,
                   selected_by=attempt.selected_by, reason=why)
    policy.authorize("validate_action", inputs={"scope_digest_for": f"attempt {attempt.attempt}"})
    run.transition("AWAITING_APPROVAL", "a new attempt is a new scope; human approval required", scope=scope)
    step.update(status="awaiting_approval", reason=why, chosen=chosen.id, covers=hit, scope_digest=sd,
                new_attempt=attempt.attempt)
    log["steps"].append(step)
    _save(run.dir, log)
    return RecoveryResult("awaiting_approval", why, attempt, sd, step)
