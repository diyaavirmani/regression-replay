"""Agent state machine on a real local Git fixture; the container runner is replaced by a recorder.

These are product checks of orchestration (ranking -> plan -> approval -> execution -> retry).
They do not count as historical cases.
"""
import json

import pytest

from regression_replay import agent as agent_module
from regression_replay.agent import Agent, Run
from regression_replay.policy import Approval, scope_digest
from regression_replay.verify import Decision
from tests.conftest import make_claim


class Recorder:
    """Stands in for run_attempt; returns scripted verdicts and records what was executed."""

    def __init__(self, verdicts):
        self.verdicts = list(verdicts)
        self.executed = []

    def __call__(self, repo, profile, plan, attempt, run_dir, docker, policy, log=print):
        for tool in ("prepare_workspace", "execute_test"):
            decision = policy.authorize(tool, plan.scope(attempt))
            if not decision.allowed:
                raise agent_module.ReplayBlocked(decision.reason)
        policy.launched()
        self.executed.append(attempt.selector)
        verdict = self.verdicts.pop(0)
        out = run_dir / f"attempt-{attempt.attempt}"
        out.mkdir(parents=True, exist_ok=True)
        decision = Decision(verdict, [f"scripted {verdict}"])
        (out / "attempt.json").write_text(json.dumps({"attempt": attempt.model_dump(), "decision": decision.to_dict(), "runs": []}), encoding="utf-8", newline="\n")
        return [], decision


def approve(run: Run, attempt_index: int = -1):
    plan = run.plan()
    run.add_approval(Approval(scope_digest=scope_digest(plan.scope(plan.attempts[attempt_index])), plan_run_id=plan.run_id,
                              approved_by="Reviewer", approved_at="2026-12-04T10:00:00Z", channel="test"))


@pytest.fixture
def setup(java_repo, tmp_path, monkeypatch):
    repo, base, head, profile = java_repo
    agent = Agent(repo, profile, tmp_path / "runs", docker=object(), log=lambda *a: None)
    claim = make_claim(reported_symptom="A null $date wrapper is stored silently instead of being rejected")
    return agent, claim, base, head, monkeypatch


def test_ranking_top_is_what_executes_and_approval_gates_it(setup):
    agent, claim, base, head, monkeypatch = setup
    recorder = Recorder(["VERIFIED"])
    monkeypatch.setattr(agent_module, "run_attempt", recorder)
    run = agent.plan(claim, base, head, strategy="bm25", strategies=("changed_first", "bm25"))
    assert run.state() == "AWAITING_APPROVAL"
    plan = run.plan()
    top = next(r for r in plan.rankings if r.strategy == "bm25").top()
    assert plan.attempts[0].candidate_id == top
    # without approval nothing runs
    assert agent.execute(run) == "AWAITING_APPROVAL"
    assert recorder.executed == []
    approve(run)
    assert agent.execute(run) == "VERIFIED"
    assert recorder.executed == [plan.attempts[0].selector]
    states = [e["state"] for e in run.events()]
    assert states[:6] == ["RECEIVED", "REPOSITORY_RESOLVED", "CLAIM_EXTRACTED", "TESTS_DISCOVERED", "CANDIDATES_RANKED", "PLAN_CREATED"]
    assert states[-1] == "VERIFIED"


def test_pass_pass_triggers_one_distinct_alternative_that_needs_new_approval(setup):
    agent, claim, base, head, monkeypatch = setup
    recorder = Recorder(["NOT_DEMONSTRATED", "VERIFIED"])
    monkeypatch.setattr(agent_module, "run_attempt", recorder)
    first_selector = "pkg.ParserTest.parsesDates"
    run = agent.plan(claim, base, head, strategy="bm25", start_with=first_selector, strategies=("bm25",))
    approve(run)
    assert agent.execute(run) == "AWAITING_APPROVAL"
    plan = run.plan()
    assert len(plan.attempts) == 2
    assert plan.attempts[1].selector != first_selector
    assert "missing condition" in plan.attempts[1].selection_reason
    assert plan.rankings[-1].excluded == [plan.attempts[0].candidate_id]
    approve(run)
    assert agent.execute(run) == "VERIFIED"
    assert recorder.executed == [first_selector, plan.attempts[1].selector]


def test_retry_budget_is_two_attempts(setup):
    agent, claim, base, head, monkeypatch = setup
    recorder = Recorder(["NOT_DEMONSTRATED", "NOT_DEMONSTRATED", "VERIFIED"])
    monkeypatch.setattr(agent_module, "run_attempt", recorder)
    run = agent.plan(claim, base, head, strategy="bm25", strategies=("bm25",))
    approve(run)
    agent.execute(run)
    approve(run)
    assert agent.execute(run) == "NOT_DEMONSTRATED"
    assert len(recorder.executed) == 2
    assert len(run.plan().attempts) == 2


def test_unverified_first_attempt_is_not_retried(setup):
    agent, claim, base, head, monkeypatch = setup
    recorder = Recorder(["UNVERIFIED", "VERIFIED"])
    monkeypatch.setattr(agent_module, "run_attempt", recorder)
    run = agent.plan(claim, base, head, strategy="bm25", strategies=("bm25",))
    approve(run)
    assert agent.execute(run) == "UNVERIFIED"
    assert len(recorder.executed) == 1


def test_unavailable_sie_is_not_silently_replaced(setup, monkeypatch):
    agent, claim, base, head, _ = setup
    monkeypatch.delenv("SIE_API_KEY", raising=False)
    agent.sie.api_key = None
    run = agent.plan(claim, base, head, strategy="sie")
    assert run.state() == "UNVERIFIED"
    assert "sie ranking is unavailable" in run.events()[-1]["detail"]


def test_clarification_stops_before_discovery(setup):
    agent, _, base, head, _ = setup
    claim = make_claim(clarification_required="Which input shows the problem?")
    run = agent.plan(claim, base, head, strategy="bm25")
    assert run.state() == "UNVERIFIED"
    assert not (run.dir / "pool.json").exists()


def test_supplied_test_must_exist_in_pool(setup):
    agent, claim, base, head, _ = setup
    run = agent.plan(claim, base, head, strategy="bm25", start_with="pkg.ParserTest.doesNotExist", strategies=("bm25",))
    assert run.state() == "UNVERIFIED"


def test_an_edited_claim_cannot_reuse_its_approval(setup):
    """Changing the approved claim while leaving its stored fingerprint in place blocks execution."""
    agent, claim, base, head, monkeypatch = setup
    recorder = Recorder(["VERIFIED"])
    monkeypatch.setattr(agent_module, "run_attempt", recorder)
    run = agent.plan(claim, base, head, strategy="bm25", strategies=("changed_first", "bm25"))
    approve(run)
    data = json.loads(run.plan_path.read_text(encoding="utf-8"))
    data["claim"]["expected_failure"]["conditions"] = []  # the stored claim_fingerprint is left unchanged
    run.plan_path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    assert agent.execute(run) == "BLOCKED"
    assert recorder.executed == []
    assert "claim changed after planning" in run.events()[-1]["detail"]


def test_the_live_runner_judges_runs_against_the_approved_attempt(setup, monkeypatch):
    """run_attempt hands decide the approved scope: a run from another image is rejected even if it 'passed'."""
    from regression_replay import replay
    from regression_replay.policy import AuditLog, Policy
    from tests.conftest import side

    agent, claim, base, head, _ = setup
    run = agent.plan(claim, base, head, strategy="bm25", strategies=("changed_first", "bm25"))
    approve(run)
    plan = run.plan()
    attempt = plan.attempts[0]

    def fake_side(repo, profile, plan_, attempt_, claim_, side_name, repeat, out, docker, policy, image=None):
        out.mkdir(parents=True, exist_ok=True)
        status = "failed" if side_name == "baseline" else "passed"
        r = side(side_name, status, True, repeat=repeat, revision=plan_.baseline if side_name == "baseline" else plan_.candidate,
                 selector=attempt_.selector, sha=attempt_.test_file_sha256,
                 overlay=next((o.sha256 for o in attempt_.overlays if o.kind == "test" and o.path == attempt_.test_file), None),
                 image=plan_.image if side_name == "baseline" else "some/other-image")
        return r.model_copy(update={"test_file": attempt_.test_file})

    monkeypatch.setattr(replay, "run_side", fake_side)
    policy = Policy(AuditLog(run.dir / "audit.jsonl", plan.run_id), run.approvals())
    _, decision = replay.run_attempt(agent.repo, agent.profile, plan, attempt, run.dir, object(), policy, log=lambda *a: None)
    assert decision.verdict == "UNVERIFIED"
    assert any("not the approved image" in r for r in decision.reasons)
