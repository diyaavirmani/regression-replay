"""The Regression Replay agent: an explicit state machine over typed, policy-checked tools.

The orchestrator decides which permitted tool to call next from what it has observed.
Rankers choose *which* existing test to try; only the deterministic verifier decides the
verdict. After a pass/pass attempt the agent may try exactly one distinct alternative,
chosen by reranking with the condition the first test did not cover. Further, bounded recovery
steps (``rr next-attempt``) are in recovery.py.

Planning ranks with the local strategies and the chosen one. A local primary strategy (``bm25``,
``changed_first``) makes no SIE request, even when SIE_API_KEY is set; ``compare=True`` adds the
remote rankings as a labelled comparison that never chooses the test.
"""
from __future__ import annotations

import json
import time
import tomllib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .discovery.pool import discover_java
from .discovery.python import discover_python
from .gitrepo import GitError, Repo
from .models import CandidatePool, Claim, Ranking
from .plan import AttemptPlan, ReplayPlan, attempt_plan
from .policy import Approval, AuditLog, Policy, scope_digest
from .profile import Profile, load_profile
from .ranking import DEFAULT_MODEL, LOCAL_STRATEGIES, STRATEGIES, RankingError, SieClient, rank
from .recovery import missing_condition
from .replay import ReplayBlocked, run_attempt
from .sandbox import Docker

STATES = ["RECEIVED", "REPOSITORY_RESOLVED", "CLAIM_EXTRACTED", "TESTS_DISCOVERED", "CANDIDATES_RANKED",
          "PLAN_CREATED", "AWAITING_APPROVAL", "APPROVED", "BASELINE_RUNNING", "CANDIDATE_RUNNING",
          "EVIDENCE_COLLECTED", "VERIFYING", "ALTERNATIVE_REQUIRED", "VERIFIED", "NOT_DEMONSTRATED",
          "STILL_FAILING", "POSSIBLE_REGRESSION", "UNVERIFIED", "BLOCKED"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def load_claim(path: Path) -> Claim:
    data = tomllib.loads(path.read_text(encoding="utf-8")) if path.suffix == ".toml" else json.loads(path.read_text(encoding="utf-8"))
    return Claim.model_validate(data)


class Run:
    """Files of one replay run. Everything an auditor needs lives in this directory."""

    def __init__(self, directory: Path):
        self.dir = directory
        self.dir.mkdir(parents=True, exist_ok=True)
        self.run_id = directory.name
        self.audit = AuditLog(directory / "audit.jsonl", self.run_id)

    @property
    def plan_path(self) -> Path:
        return self.dir / "plan.json"

    def transition(self, state: str, detail: str = "", **data) -> None:
        assert state in STATES, state
        event = {"timestamp": now(), "run_id": self.run_id, "state": state, "detail": detail, **data}
        with (self.dir / "events.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(event, sort_keys=True) + "\n")

    def events(self) -> list[dict]:
        path = self.dir / "events.jsonl"
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def state(self) -> str:
        events = self.events()
        return events[-1]["state"] if events else "RECEIVED"

    def plan(self) -> ReplayPlan:
        return ReplayPlan.model_validate_json(self.plan_path.read_text(encoding="utf-8"))

    def save_plan(self, plan: ReplayPlan) -> None:
        self.plan_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8", newline="\n")

    def pool(self) -> CandidatePool:
        return CandidatePool.model_validate_json((self.dir / "pool.json").read_text(encoding="utf-8"))

    def approvals(self) -> list[Approval]:
        path = self.dir / "approvals.json"
        return [Approval.model_validate(a) for a in json.loads(path.read_text(encoding="utf-8"))] if path.exists() else []

    def add_approval(self, approval: Approval) -> None:
        current = [a.model_dump() for a in self.approvals()] + [approval.model_dump()]
        (self.dir / "approvals.json").write_text(json.dumps(current, indent=2), encoding="utf-8", newline="\n")

    def results(self) -> list[dict]:
        out = []
        for path in sorted(self.dir.glob("attempt-*/attempt.json")):
            out.append(json.loads(path.read_text(encoding="utf-8")))
        return out


def new_run_id(case: str = "run") -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{case}-{stamp}-{uuid.uuid4().hex[:6]}"


def discover(repo: Repo, profile: Profile, base: str, head: str, docker: Docker | None, work: Path,
             collection=None) -> CandidatePool:
    if profile.adapter.kind == "gradle-junit5":
        return discover_java(repo, profile, base, head)
    return discover_python(repo, profile, base, head, docker or Docker(), work, collection=collection)


def collection_gate(run: Run, allow: str | None, approved_by: str | None, log=print):
    """Authorize dynamic collection for this run. ``allow`` is the digest prefix a person copied from the preview;
    it is recorded as an approval of that exact scope, bound to this run, with the approver's name and channel."""
    def gate(scope: dict) -> bool:
        sd = scope_digest(scope)
        if allow and approved_by and len(allow) >= 12 and sd.startswith(allow):
            run.add_approval(Approval(scope_digest=sd, plan_run_id=run.run_id, approved_by=approved_by,
                                      approved_at=now(), channel="cli --allow-collection"))
            run.audit.record("request_approval", "permitted", "approved",
                             f"collection approved by {approved_by} via --allow-collection", inputs={"scope_digest": sd})
        elif allow:
            log(f"--allow-collection {allow[:16]} does not match the collection scope digest {sd} "
                "(or --by is missing); nothing was collected")
        return Policy(run.audit, run.approvals()).authorize("collect_tests", scope, {"scope_digest": sd}).allowed
    return gate


class Agent:
    def __init__(self, repo_path: Path, profile_path: Path, runs_dir: Path, *, docker: Docker | None = None,
                 sie_client: SieClient | None = None, model: str = DEFAULT_MODEL, log=print):
        self.repo = Repo(repo_path)
        self.profile = load_profile(profile_path)
        self.runs_dir = runs_dir
        self.docker = docker
        self._sie = sie_client  # built only when a remote strategy needs it
        self.model = model
        self.log = log

    @property
    def sie(self) -> SieClient:
        if self._sie is None:
            self._sie = SieClient()
        return self._sie

    @sie.setter
    def sie(self, client: SieClient) -> None:
        self._sie = client

    @staticmethod
    def strategies_for(strategy: str, compare: bool = False) -> tuple[str, ...]:
        """The local strategies (free, no request leaves the machine) plus the primary one; with ``compare``, every
        strategy. A local primary therefore makes zero SIE requests unless a comparison was asked for."""
        wanted = set(LOCAL_STRATEGIES) | {strategy} | (set(STRATEGIES) if compare else set())
        return tuple(s for s in STRATEGIES if s in wanted)

    # ---------------------------------------------------------------- planning
    def plan(self, claim: Claim, baseline: str, candidate: str, *, strategy: str = "sie",
             start_with: str | None = None, case: str = "run", strategies: tuple[str, ...] | None = None,
             compare: bool = False, allow_collection: str | None = None, approved_by: str | None = None) -> Run:
        if strategy not in STRATEGIES:
            raise ValueError(f"unknown strategy {strategy}")
        strategies = strategies if strategies is not None else self.strategies_for(strategy, compare)
        run = Run(self.runs_dir / new_run_id(case))
        policy = Policy(run.audit)
        run.transition("RECEIVED", "report, profile and revisions received", claim=claim.source_url)
        policy.authorize("inspect_repository", inputs={"repository": self.profile.repository.name})
        policy.authorize("resolve_revisions", inputs={"baseline": baseline, "candidate": candidate})
        try:
            base, head = self.repo.resolve(baseline), self.repo.resolve(candidate)
        except GitError as exc:
            run.transition("BLOCKED", f"revisions rejected: {exc}", baseline=baseline, candidate=candidate)
            raise
        run.transition("REPOSITORY_RESOLVED", "full commit SHAs resolved", baseline=base, candidate=head,
                       baseline_commit=self.repo.commit_summary(base), candidate_commit=self.repo.commit_summary(head))
        run.transition("CLAIM_EXTRACTED", "structured claim frozen before execution", claim_fingerprint=claim.fingerprint(),
                       observable=claim.expected_failure.observable)
        if claim.clarification_required:
            run.transition("UNVERIFIED", "the report needs clarification before any test can be chosen",
                           question=claim.clarification_required)
            (run.dir / "claim.json").write_text(claim.model_dump_json(indent=2), encoding="utf-8", newline="\n")
            return run
        policy.authorize("inspect_diff", inputs={"baseline": base, "candidate": head})
        policy.authorize("discover_tests", inputs={"adapter": self.profile.adapter.kind})
        pool = discover(self.repo, self.profile, base, head, self.docker, run.dir / "discovery",
                        collection=collection_gate(run, allow_collection, approved_by, self.log))
        (run.dir / "pool.json").write_text(pool.model_dump_json(indent=2), encoding="utf-8", newline="\n")
        run.transition("TESTS_DISCOVERED", f"{len(pool.candidates)} candidate tests", pool_fingerprint=pool.fingerprint(),
                       candidate_count=len(pool.candidates), notes=pool.discovery_notes[:20])
        if not pool.candidates:
            run.transition("UNVERIFIED", "no candidate test exists for the changed code")
            return run
        query = claim.query_text()
        rankings: list[Ranking] = []
        errors = {}
        for name in strategies:
            policy.authorize("rank_tests", inputs={"strategy": name, "candidates": len(pool.candidates)})
            made = next((r for r in rankings if r.strategy == "sie"), None)
            try:
                rankings.append(rank(name, query, pool, None if name in LOCAL_STRATEGIES else self.sie, self.model,
                                     sie_ranking=made))
            except RankingError as exc:
                errors[name] = str(exc)
                run.audit.record("rank_tests", "permitted", "not required", f"{name} ranking failed", result=str(exc))
        (run.dir / "rankings.json").write_text(json.dumps([r.model_dump() for r in rankings], indent=2), encoding="utf-8", newline="\n")
        primary = next((r for r in rankings if r.strategy == strategy), None)
        run.transition("CANDIDATES_RANKED", "rankings over the identical pool and query",
                       rankings={r.strategy: [e.candidate_id for e in r.entries[:5]] for r in rankings},
                       errors=errors, query_fingerprint=rankings[0].query_fingerprint if rankings else None)
        by_id = {c.id: c for c in pool.candidates}
        if start_with:
            chosen = next((c for c in pool.candidates if c.selector == start_with or c.id == start_with), None)
            if chosen is None:
                run.transition("UNVERIFIED", "the supplied test is not in the discovered pool", supplied=start_with)
                return run
            reason, selected_by, guided = "supplied by the reviewer", "reviewer", True
        else:
            if primary is None:
                hint = ("; nothing was switched to another ranking. For a local ranking that needs no credentials and "
                        "sends nothing, rerun with --strategy bm25" if strategy not in LOCAL_STRATEGIES else "")
                run.transition("UNVERIFIED", f"the {strategy} ranking is unavailable: {errors.get(strategy)}{hint}")
                return run
            chosen = by_id[primary.top()]
            reason = f"rank 1 of {primary.candidate_count} by {primary.strategy} ({primary.model})"
            selected_by, guided = strategy, False
        policy.authorize("create_replay_plan", inputs={"selector": chosen.selector})
        first = attempt_plan(self.repo, self.profile, pool, chosen, 1, selected_by, reason, guided)
        plan = ReplayPlan(run_id=run.run_id, created_at=now(), repository=self.profile.repository.name,
                          repository_url=self.profile.repository.url, baseline=base, candidate=head, claim=claim,
                          claim_fingerprint=claim.fingerprint(), profile_fingerprint=self.profile.fingerprint(),
                          pool_fingerprint=pool.fingerprint(), candidate_count=len(pool.candidates), rankings=rankings,
                          primary_strategy=strategy, attempts=[first], image=self.profile.runtime.image,
                          limits=self.profile.limits.model_dump(), repeats=self.profile.repeats,
                          permitted_operations=["read public Git history", "rank public test text",
                                                "run the selected test in disposable, network-less containers",
                                                "apply the listed test-only overlay to the baseline snapshot",
                                                "write local reports"],
                          notes=self._ranking_notes(strategy, rankings, errors), scope_version=2)
        run.save_plan(plan)
        (run.dir / "claim.json").write_text(claim.model_dump_json(indent=2), encoding="utf-8", newline="\n")
        run.transition("PLAN_CREATED", f"attempt 1: {chosen.selector}", selector=chosen.selector,
                       selected_by=selected_by, overlays=[o.path for o in first.overlays])
        policy.authorize("validate_action", inputs={"scope_digest_for": "attempt 1"})
        run.transition("AWAITING_APPROVAL", "human approval required for the overlay and execution scope",
                       scope=plan.scope(first))
        return run

    @staticmethod
    def _ranking_notes(primary: str, rankings: list[Ranking], errors: dict[str, str]) -> list[str]:
        """Failures of the primary ranking are plain notes; remote rankings other than the primary are labelled as a
        comparison that did not choose the test, whether they succeeded or not."""
        notes = []
        for r in rankings:
            if r.strategy != primary and r.strategy not in LOCAL_STRATEGIES:
                notes.append(f"comparison only: {r.strategy} ({r.model}) ranked {r.candidate_count} tests; it did not "
                             "choose the test")
        for name, why in errors.items():
            prefix = "" if name == primary or name in LOCAL_STRATEGIES else "comparison only: "
            notes.append(f"{prefix}{name} ranking unavailable: {why}")
        return notes

    # ---------------------------------------------------------------- execution
    def environment_changes(self, plan: ReplayPlan) -> list[str]:
        """Differences between the profile used now and the one the plan (and so the approval) was made with."""
        changes = []
        if self.profile.fingerprint() != plan.profile_fingerprint:
            changes.append("the repository profile changed after planning (fingerprint "
                           f"{plan.profile_fingerprint[:12]} -> {self.profile.fingerprint()[:12]})")
        if self.profile.runtime.image != plan.image:
            changes.append(f"runtime image {plan.image} -> {self.profile.runtime.image}")
        if self.profile.limits.model_dump() != plan.limits:
            changes.append("execution limits changed")
        if self.profile.repeats != plan.repeats:
            changes.append(f"repeats {plan.repeats} -> {self.profile.repeats}")
        return changes

    def execute(self, run: Run) -> str:
        plan = run.plan()
        policy = Policy(run.audit, run.approvals())
        changes = plan.claim_problems() + self.environment_changes(plan)
        if changes:
            reason = "; ".join(changes) + ". Execution uses only the approved environment: plan and approve again."
            run.audit.record("execute_test", "denied", "scope changed", reason,
                             inputs={"plan_profile_fingerprint": plan.profile_fingerprint,
                                     "profile_fingerprint": self.profile.fingerprint()})
            run.transition("BLOCKED", reason, changes=changes)
            return "BLOCKED"
        docker = self.docker or Docker()
        while True:
            attempt = plan.attempts[-1]
            done = {r["attempt"]["attempt"] for r in run.results()}
            if attempt.attempt in done:
                return run.state()
            scope = plan.scope(attempt)
            policy.authorize("validate_action", scope, {"attempt": attempt.attempt})
            if not policy.approved(scope):
                run.transition("AWAITING_APPROVAL", f"attempt {attempt.attempt} needs approval", scope=scope)
                return "AWAITING_APPROVAL"
            run.transition("APPROVED", f"attempt {attempt.attempt} approved", scope_digest=scope_digest(scope))
            run.transition("BASELINE_RUNNING", attempt.selector)
            started = time.monotonic()
            try:
                runs, decision = run_attempt(self.repo, self.profile, plan, attempt, run.dir, docker, policy, self.log)
            except ReplayBlocked as exc:
                run.transition("BLOCKED", str(exc))
                return "BLOCKED"
            run.transition("CANDIDATE_RUNNING", "candidate runs finished", launches=policy.launches)
            run.transition("EVIDENCE_COLLECTED", f"{len(runs)} side runs", statuses=[f"{r.side}:{r.status}" for r in runs],
                           elapsed_s=round(time.monotonic() - started, 1))
            run.transition("VERIFYING", decision.verdict, reasons=decision.reasons)
            if decision.verdict != "NOT_DEMONSTRATED" or len(plan.attempts) >= plan.max_attempts:
                final = decision.verdict
                if decision.verdict == "NOT_DEMONSTRATED" and len(plan.attempts) >= plan.max_attempts:
                    run.transition("NOT_DEMONSTRATED", "attempt budget exhausted; no further tests are tried")
                else:
                    run.transition(final, "; ".join(decision.reasons))
                return final
            run.transition("ALTERNATIVE_REQUIRED", "the test passed on both revisions; choosing one distinct alternative")
            try:
                alternative = self.select_alternative(run, plan, policy)
            except RankingError as exc:
                # The ranking service failed, so nothing can be said about alternatives: one final state, UNVERIFIED.
                run.transition("UNVERIFIED", f"the first test passed on both revisions and the alternative ranking is "
                                             f"unavailable ({exc}); no alternative was tried")
                return "UNVERIFIED"
            if alternative is None:
                run.transition("NOT_DEMONSTRATED", "no distinct alternative candidate is available")
                return "NOT_DEMONSTRATED"
            plan.attempts.append(alternative)
            run.save_plan(plan)
            run.transition("PLAN_CREATED", f"attempt {alternative.attempt}: {alternative.selector}",
                           selector=alternative.selector, selected_by=alternative.selected_by,
                           reason=alternative.selection_reason)

    def select_alternative(self, run: Run, plan: ReplayPlan, policy: Policy) -> AttemptPlan | None:
        pool = run.pool()
        by_id = {c.id: c for c in pool.candidates}
        tried = {a.candidate_id for a in plan.attempts}
        previous = by_id[plan.attempts[-1].candidate_id]
        missing = missing_condition(plan.claim, previous.rank_text(), pool)
        query = plan.claim.query_text() + "\nThe previous test passed on both revisions, so it did not exercise: " + \
            ", ".join(missing)
        policy.authorize("select_alternative", inputs={"excluded": sorted(tried), "missing": missing})
        strategy = plan.primary_strategy
        client = None if strategy in LOCAL_STRATEGIES else self.sie
        ranking = rank(strategy, query, pool, client, self.model, exclude=tried)  # RankingError: caller decides
        plan.rankings.append(ranking)
        (run.dir / "rankings.json").write_text(json.dumps([r.model_dump() for r in plan.rankings], indent=2), encoding="utf-8", newline="\n")
        chosen = by_id[ranking.top()]
        if chosen.id in tried:
            return None
        reason = (f"rank 1 of {ranking.candidate_count} remaining by {ranking.strategy} ({ranking.model}) after the "
                  f"first test passed on both revisions; missing condition: {', '.join(missing) or 'none identified'}")
        return attempt_plan(self.repo, self.profile, pool, chosen, len(plan.attempts) + 1,
                            f"{strategy} (retry)", reason)
