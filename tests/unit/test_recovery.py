"""Bounded recovery after an attempt that did not demonstrate the claim.

The container runner is replaced by a recorder that writes scripted side runs. The pool is synthetic and mirrors the
Kestra #231 situation: a test that puts a null *next to* a wrapper, the test that puts a null *inside* one, and a
malformed-wrapper test. Nothing here sends an SIE request; a fake client counts any attempt to.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from regression_replay import agent as agent_module
from regression_replay import cli, recovery
from regression_replay.agent import Agent, Run
from regression_replay.models import Candidate, CandidatePool
from regression_replay.plan import AttemptPlan
from regression_replay.policy import Approval, scope_digest
from regression_replay.ranking import RankingError, SieClient
from regression_replay.verify import Decision
from tests.conftest import make_claim, side

ROOT = Path(__file__).resolve().parents[2]


def _c(name, checks, context=""):
    return Candidate(id=f"junit:pkg.FooTest.{name}", selector=f"pkg.FooTest.{name}", framework="junit5",
                     path="src/test/java/pkg/FooTest.java", container="pkg.FooTest", name=name, change="added",
                     assertions=list(checks), context=context)


SIBLING = _c("failsWhenNullSitsNextToOidWrapper", ['assertThrows(IllegalArgumentException.class, () -> parse("{\\"v\\": '
                                                   '{\\"$oid\\": \\"64b7\\", \\"x\\": null}}"))'])
HOLDS = _c("failsWhenWrapperHoldsNull", ['assertThrows(IllegalArgumentException.class, () -> parse("{\\"v\\": {\\"" + '
                                         'wrapper + "\\": null}}"))'],
           context="a wrapper that holds null is rejected with the record and field")
MALFORMED = _c("failsWhenDateWrapperIsMalformed", ['assertThrows(IllegalArgumentException.class, () -> '
                                                   'parse("{\\"$date\\": \\"not-a-date\\"}"))'])
UNRELATED = _c("encodesBigIntegers", ["assertThat(encode(BigInteger.TEN), is(10))"])
POOL = CandidatePool(repository="acme/widget", baseline="b" * 40, candidate="c" * 40,
                     candidates=[SIBLING, HOLDS, MALFORMED, UNRELATED])


class Runner:
    """Stands in for run_attempt: scripted side runs per attempt, decided by a scripted verdict."""

    def __init__(self, script):
        self.script, self.executed = list(script), []

    def __call__(self, repo, profile, plan, attempt, run_dir, docker, policy, log=print):
        for tool in ("prepare_workspace", "execute_test"):
            decision = policy.authorize(tool, plan.scope(attempt))
            if not decision.allowed:
                raise agent_module.ReplayBlocked(decision.reason)
        policy.launched()
        self.executed.append(attempt.selector)
        verdict, runs = self.script.pop(0)
        out = run_dir / f"attempt-{attempt.attempt}"
        out.mkdir(parents=True, exist_ok=True)
        decision = Decision(verdict, [f"scripted {verdict}"])
        (out / "attempt.json").write_text(json.dumps({"attempt": attempt.model_dump(), "decision": decision.to_dict(),
                                                      "runs": [r.model_dump() for r in runs]}), encoding="utf-8", newline="\n")
        return runs, decision


def wrong_condition_runs():
    return [side("baseline", "failed", match=False), side("candidate", "passed")]


def pass_pass_runs():
    return [side("baseline", "passed"), side("candidate", "passed")]


class Counting(SieClient):
    def __init__(self, fail=False):
        super().__init__(api_key="sk-recovery-fake-key-000000000000", base_url="https://sie.invalid",
                         opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
        self.calls, self.fail = [], fail

    def score(self, model, query, items, instruction):
        self.calls.append(len(items))
        if self.fail:
            raise RankingError("SIE returned HTTP 503")
        return {"scores": [{"item_id": i, "score": 0.5} for i, _ in items]}, {}


@pytest.fixture
def setup(java_repo, tmp_path, monkeypatch):
    repo, base, head, profile = java_repo
    monkeypatch.setattr(agent_module, "discover", lambda *a, **k: POOL)

    def plan_without_git(repo_, profile_, pool_, candidate, attempt, selected_by, reason, guided=False):
        return AttemptPlan(attempt=attempt, candidate_id=candidate.id, selector=candidate.selector,
                           classname=candidate.container, name=candidate.name, test_file=candidate.path,
                           test_file_sha256="t" * 64, selected_by=selected_by, selection_reason=reason, guided=guided)
    monkeypatch.setattr(agent_module, "attempt_plan", plan_without_git)
    monkeypatch.setattr(recovery, "attempt_plan", plan_without_git)
    client = Counting()
    agent = Agent(repo, profile, tmp_path / "runs", docker=object(), sie_client=client, log=lambda *a: None)
    return agent, client, base, head, monkeypatch


def approve(run: Run, index: int = -1):
    plan = run.plan()
    run.add_approval(Approval(scope_digest=scope_digest(plan.scope(plan.attempts[index])), plan_run_id=plan.run_id,
                              approved_by="Reviewer", approved_at="2026-12-12T10:00:00Z", channel="test"))


def first_attempt(setup, script, start=SIBLING):
    agent, client, base, head, monkeypatch = setup
    runner = Runner(script)
    monkeypatch.setattr(agent_module, "run_attempt", runner)
    run = agent.plan(make_claim(), base, head, strategy="bm25", start_with=start.selector)
    approve(run)
    final = agent.execute(run)
    return agent, run, runner, final


# ---------------------------------------------------------------- what the verdict says is missing


def test_wrong_condition_is_read_from_the_failing_assertion(setup):
    agent, run, _, final = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    assert final == "UNVERIFIED"
    record = json.loads((run.dir / "attempt-1" / "attempt.json").read_text(encoding="utf-8"))
    a = recovery.assess(run.plan(), record)
    assert a.kind == "wrong_condition"
    assert '{"$date": null}' in a.missing
    assert any("$oid" in x for x in a.exercised)


def test_pass_pass_names_the_claim_terms_the_test_lacks(setup):
    agent, run, _, final = first_attempt(setup, [("NOT_DEMONSTRATED", pass_pass_runs()),
                                                 ("NOT_DEMONSTRATED", pass_pass_runs())])
    record = json.loads((run.dir / "attempt-1" / "attempt.json").read_text(encoding="utf-8"))
    a = recovery.assess(run.plan(), record)
    assert a.kind == "not_demonstrated" and a.missing


@pytest.mark.parametrize("verdict, runs, why", [
    ("VERIFIED", [side("baseline", "failed", match=True), side("candidate", "passed")], "nothing to recover"),
    ("STILL_FAILING", [side("baseline", "failed", match=True), side("candidate", "failed", match=True)], "contradiction"),
    ("POSSIBLE_REGRESSION", [side("baseline", "passed"), side("candidate", "failed", match=True)], "contradiction"),
    ("UNVERIFIED", [side("baseline", "invalid", problems=["JUnit XML missing"]), side("candidate", "passed")],
     "inconclusive infrastructure"),
    ("UNVERIFIED", [side("baseline", "failed", match=True), side("candidate", "failed", match=False)],
     "names no missing test condition"),
])
def test_recovery_stops_instead_of_searching_for_green(setup, verdict, runs, why):
    agent, run, runner, _ = first_attempt(setup, [(verdict, runs)])
    before = run.plan().attempts
    result = recovery.next_attempt(agent, run, strategy="bm25")
    assert result.status == "stopped" and why in result.reason
    assert run.plan().attempts == before and runner.executed == [SIBLING.selector]
    log = json.loads((run.dir / "recovery.json").read_text(encoding="utf-8"))
    assert log["steps"][-1]["status"] == "stopped" and why in log["steps"][-1]["reason"]


# ---------------------------------------------------------------- the evidence-informed next choice


def test_wrong_condition_reranks_the_rest_and_says_why(setup):
    agent, run, runner, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    result = recovery.next_attempt(agent, run, strategy="bm25")
    assert result.status == "awaiting_approval"
    new = run.plan().attempts[-1]
    assert new.attempt == 2 and new.candidate_id == HOLDS.id          # the wrapper-holds-null test, not a repeat
    assert new.candidate_id != SIBLING.id
    assert "$oid" in new.selection_reason and '{"$date": null}' in new.selection_reason
    assert "covers" in new.selection_reason
    step = json.loads((run.dir / "recovery.json").read_text(encoding="utf-8"))["steps"][-1]
    assert step["previous"]["verdict"] == "UNVERIFIED" and step["ranking"]["excluded"] == [SIBLING.id]
    assert step["sie_calls"] == 0 and step["chosen"] == HOLDS.id


def test_a_new_attempt_needs_a_fresh_approval(setup):
    agent, run, runner, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs()),
                                                  ("VERIFIED", [side("baseline", "failed", match=True),
                                                                side("candidate", "passed")])])
    first_scope = scope_digest(run.plan().scope(run.plan().attempts[0]))
    result = recovery.next_attempt(agent, run, strategy="bm25")
    assert result.scope_digest != first_scope
    assert run.state() == "AWAITING_APPROVAL"
    assert agent.execute(run) == "AWAITING_APPROVAL" and runner.executed == [SIBLING.selector]
    approve(run)
    assert agent.execute(run) == "VERIFIED" and runner.executed == [SIBLING.selector, HOLDS.selector]


def test_no_repeats_and_previous_attempts_and_errors_are_kept(setup):
    agent, run, runner, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs()),
                                                  ("UNVERIFIED", wrong_condition_runs())])
    recovery.next_attempt(agent, run, strategy="bm25")
    approve(run)
    agent.execute(run)
    result = recovery.next_attempt(agent, run, strategy="bm25", limits=recovery.RecoveryLimits(max_attempts=4))
    tried = [a.candidate_id for a in run.plan().attempts]
    assert len(tried) == len(set(tried))
    if result.status == "awaiting_approval":
        assert tried[-1] not in (SIBLING.id, HOLDS.id)
    steps = json.loads((run.dir / "recovery.json").read_text(encoding="utf-8"))["steps"]
    assert [s["previous"]["attempt"] for s in steps] == [1, 2]
    assert all("verdict" in s["previous"] for s in steps)


def test_no_candidate_covering_the_missing_condition_means_stop(setup, monkeypatch):
    agent, run, runner, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    lean = CandidatePool(repository="acme/widget", baseline="b" * 40, candidate="c" * 40, candidates=[SIBLING, UNRELATED])
    (run.dir / "pool.json").write_text(lean.model_dump_json(), encoding="utf-8", newline="\n")
    result = recovery.next_attempt(agent, run, strategy="bm25")
    assert result.status == "stopped" and "covers the missing condition" in result.reason


# ---------------------------------------------------------------- caps on attempts, cost and time


def test_attempt_cap(setup):
    agent, run, _, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    result = recovery.next_attempt(agent, run, strategy="bm25", limits=recovery.RecoveryLimits(max_attempts=1))
    assert result.status == "stopped" and "attempt budget" in result.reason


def test_cost_cap_is_checked_before_any_request(setup):
    agent, run, _, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    client = agent.sie
    result = recovery.next_attempt(agent, run, strategy="sie", limits=recovery.RecoveryLimits(max_credits=0.001))
    assert result.status == "stopped" and "cost budget" in result.reason and client.calls == []


def test_elapsed_cap(setup):
    agent, run, _, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    run.transition("EVIDENCE_COLLECTED", "earlier runs", elapsed_s=5000.0)
    result = recovery.next_attempt(agent, run, strategy="bm25", limits=recovery.RecoveryLimits(max_elapsed_s=3600))
    assert result.status == "stopped" and "time budget" in result.reason


def test_unavailable_ranker_stops_as_infrastructure_and_never_falls_back(setup):
    agent, run, _, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    agent.sie.fail = True
    result = recovery.next_attempt(agent, run, strategy="sie")
    assert result.status == "stopped" and "inconclusive infrastructure" in result.reason
    assert len(run.plan().attempts) == 1
    step = json.loads((run.dir / "recovery.json").read_text(encoding="utf-8"))["steps"][-1]
    assert "HTTP 503" in step["errors"][0]


def test_local_recovery_makes_zero_sie_calls(setup):
    agent, run, _, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    recovery.next_attempt(agent, run, strategy="bm25")
    assert agent.sie.calls == []


# ---------------------------------------------------------------- the command line


def test_cli_next_attempt_writes_an_attempt_awaiting_approval(setup, capsys, monkeypatch):
    agent, run, _, _ = first_attempt(setup, [("UNVERIFIED", wrong_condition_runs())])
    monkeypatch.setattr(cli, "_agent", lambda args: agent)
    code = cli.main(["next-attempt", str(run.dir), "--repo", str(agent.repo.path), "--profile", "unused.toml",
                     "--strategy", "bm25"])
    out = capsys.readouterr().out
    assert code == 0 and "Scope digest" in out and "rr approve" in out and HOLDS.selector in out
    code = cli.main(["next-attempt", str(run.dir), "--repo", str(agent.repo.path), "--profile", "unused.toml",
                     "--strategy", "bm25", "--max-attempts", "2"])
    assert code == 3 and "attempt budget" in capsys.readouterr().out


# ---------------------------------------------------------------- the Kestra #231 blind run, reconstructed


def test_kestra_reconstruction_is_reproducible():
    if not (ROOT.parent / "workspaces" / "plugin-mongodb" / ".git").exists():
        pytest.skip("needs the local clone ../workspaces/plugin-mongodb")
    out = subprocess.run([sys.executable, "benchmarks/recovery_reconstruction.py", "--check"], cwd=ROOT,
                         capture_output=True, text=True, encoding="utf-8", timeout=600,
                         env={"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "PYTHONPATH": str(ROOT / "src")})
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]


def test_kestra_reconstruction_shows_choice_mismatch_next_choice_and_approval():
    data = json.loads((ROOT / "benchmarks" / "results" / "recovery_kestra231.json").read_text(encoding="utf-8"))
    assert data["label"].startswith("reconstruction")
    wrong = data["wrong_choice"]
    assert wrong["rank"] == 1 and wrong["raw_score"] == pytest.approx(0.9964, abs=5e-5)
    assert wrong["candidate"].endswith("shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper")
    holds = data["wrapper_null_in_recorded_ranking"]
    assert holds["rank"] == 3 and holds["raw_score"] == pytest.approx(0.9921, abs=5e-5)
    assert "$oid" in data["mismatch"]["exercised"][0] and data["mismatch"]["kind"] == "wrong_condition"
    nxt = data["next_choice"]
    assert nxt["candidate"].endswith("shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull")
    assert nxt["sie_calls"] == 0 and nxt["why"]
    assert data["approval_request"]["scope_digest"] != data["approval_request"]["first_attempt_scope_digest"]
    assert data["pending"]["lead_commands"]


def test_kestra_sie_rerank_of_the_recovery_step_is_measured_from_its_committed_recording():
    data = json.loads((ROOT / "benchmarks" / "results" / "recovery_kestra231.json").read_text(encoding="utf-8"))
    sie = data["sie_rerank_with_missing_condition"]
    assert sie["status"] == "measured" and (ROOT / sie["source"]).is_file()
    assert sie["items"] == 122 and sie["credits_charged"] == 161 and sie["estimated_credits"] == pytest.approx(153.8)
    assert sie["chosen"].endswith("shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull")
    assert sie["same_choice_as_bm25"] and sie["same_scope_digest_as_bm25"]
    assert sie["scope_digest"] == data["approval_request"]["scope_digest"]
    assert sie["first_try"]["status"] == "stopped" and "nothing was sent" in sie["first_try"]["reason"]
