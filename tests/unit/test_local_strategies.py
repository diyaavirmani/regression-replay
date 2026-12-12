"""Local strategies make zero remote SIE calls, even with a key in the environment; the comparison is explicit.

A fake SIE client records every call it receives and fails the test if a request would leave the machine. The
65-candidate Humanize #479 pool is the frozen pool from the benchmark run, served instead of a Docker collection.
"""
import json
from pathlib import Path

import pytest

from regression_replay import agent as agent_module
from regression_replay import cli
from regression_replay.agent import Agent
from regression_replay.models import CandidatePool
from regression_replay.plan import AttemptPlan
from regression_replay.ranking import LOCAL_STRATEGIES, RankingError, SieClient, is_local
from tests.conftest import make_claim

ROOT = Path(__file__).resolve().parents[2]
HUMANIZE_POOL = ROOT / "benchmarks" / "results" / "pools" / "humanize-479.json"
FAKE_KEY = "sk-local-strategy-fake-key-0123456789"


class CountingClient(SieClient):
    """Has a key, so nothing stops it on its own; records every call and never sends anything."""

    def __init__(self, scores=None):
        super().__init__(api_key=FAKE_KEY, base_url="https://sie.invalid", opener=self._refuse)
        self.calls: list[tuple[str, int]] = []
        self.scores = scores

    @staticmethod
    def _refuse(*a, **k):
        raise AssertionError("a request tried to leave the machine")

    def score(self, model, query, items, instruction):
        self.calls.append(("score", len(items)))
        if self.scores is None:
            raise RankingError("fake SIE is unavailable")
        return {"model": model, "scores": [{"item_id": i, "score": self.scores(i)} for i, _ in items]}, {}

    def post(self, path, body, method="POST"):
        self.calls.append(("post", 0))
        raise AssertionError("post must not be reached in these tests")


@pytest.fixture
def humanize(java_repo, tmp_path, monkeypatch):
    """An agent whose discovery returns the frozen 65-candidate Humanize pool; plans are built without Git reads."""
    repo, base, head, profile = java_repo
    pool = CandidatePool.model_validate_json(HUMANIZE_POOL.read_text(encoding="utf-8"))
    assert len(pool.candidates) == 65
    monkeypatch.setattr(agent_module, "discover", lambda *a, **k: pool)

    def plan_without_git(repo_, profile_, pool_, candidate, attempt, selected_by, reason, guided=False):
        return AttemptPlan(attempt=attempt, candidate_id=candidate.id, selector=candidate.selector,
                           classname=candidate.container, name=candidate.name, test_file=candidate.path,
                           test_file_sha256="0" * 64, selected_by=selected_by, selection_reason=reason, guided=guided)
    monkeypatch.setattr(agent_module, "attempt_plan", plan_without_git)
    monkeypatch.setenv("SIE_API_KEY", FAKE_KEY)
    client = CountingClient(scores=lambda cid: 0.5)
    agent = Agent(repo, profile, tmp_path / "runs", docker=object(), sie_client=client, log=lambda *a: None)
    claim = make_claim(conditions=(), issue_title="OverflowError in naturaltime for far-future dates",
                       reported_symptom="naturaltime(datetime(9999, 12, 31)) raises OverflowError",
                       triggering_input="datetime(9999, 12, 31)", expected_behavior="returns a humanized string",
                       observable_assertion="naturaltime returns a string", affected_component="naturaltime")
    return agent, client, claim, base, head


@pytest.mark.parametrize("strategy", LOCAL_STRATEGIES)
def test_local_strategy_makes_zero_sie_calls_on_the_65_candidate_pool(humanize, strategy):
    agent, client, claim, base, head = humanize
    run = agent.plan(claim, base, head, strategy=strategy)
    assert client.calls == []
    assert run.state() == "AWAITING_APPROVAL"
    rankings = json.loads((run.dir / "rankings.json").read_text(encoding="utf-8"))
    assert {r["strategy"] for r in rankings} <= set(LOCAL_STRATEGIES)
    assert all(r["candidate_count"] == 65 for r in rankings)
    plan = run.plan()
    assert not any("sie" in n.lower() for n in plan.notes)   # no "sie ranking unavailable" noise either
    assert plan.attempts[0].selected_by == strategy


def test_the_comparison_is_explicit_and_kept_separate(humanize):
    agent, client, claim, base, head = humanize
    run = agent.plan(claim, base, head, strategy="bm25", compare=True)
    assert client.calls == [("score", 65)]                   # exactly one request, only because it was asked for
    plan = run.plan()
    assert plan.attempts[0].selected_by == "bm25"            # the comparison never chooses the test
    bm = next(r for r in plan.rankings if r.strategy == "bm25")
    assert plan.attempts[0].candidate_id == bm.top()
    assert any(n.startswith("comparison only:") for n in plan.notes)


def test_a_failed_comparison_does_not_touch_the_local_plan(humanize):
    agent, client, claim, base, head = humanize
    client.scores = None
    run = agent.plan(claim, base, head, strategy="bm25", compare=True)
    assert run.state() == "AWAITING_APPROVAL"
    assert run.plan().attempts[0].selected_by == "bm25"
    assert any("comparison only" in n and "unavailable" in n for n in run.plan().notes)


def test_sie_primary_still_fails_explicitly_and_never_becomes_bm25(humanize):
    agent, client, claim, base, head = humanize
    client.scores = None
    run = agent.plan(claim, base, head, strategy="sie")
    assert run.state() == "UNVERIFIED"
    assert not (run.dir / "plan.json").exists()
    assert "--strategy bm25" in run.events()[-1]["detail"]  # the local path is named, not taken


def test_strategy_kinds():
    assert all(is_local(s) for s in ("changed_first", "bm25"))
    assert not is_local("sie") and not is_local("hybrid")


def test_agent_builds_no_sie_client_for_local_work(java_repo, tmp_path, monkeypatch):
    repo, base, head, profile = java_repo
    built = []
    monkeypatch.setattr(agent_module, "SieClient", lambda *a, **k: built.append(1))
    agent = Agent(repo, profile, tmp_path / "runs", docker=object(), log=lambda *a: None)
    run = agent.plan(make_claim(), base, head, strategy="bm25")
    assert run.state() == "AWAITING_APPROVAL" and built == []


def test_cli_plan_with_bm25_and_a_key_sends_nothing(java_repo, tmp_path, monkeypatch, capsys):
    repo, base, head, profile = java_repo
    monkeypatch.setenv("SIE_API_KEY", FAKE_KEY)
    sent = []
    monkeypatch.setattr(SieClient, "post", lambda self, *a, **k: sent.append(a) or (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(SieClient, "score", lambda self, *a, **k: sent.append(a) or (_ for _ in ()).throw(AssertionError))
    claim = tmp_path / "claim.json"
    claim.write_text(make_claim().model_dump_json(), encoding="utf-8", newline="\n")
    code = cli.main(["plan", "--repo", str(repo), "--profile", str(profile), "--runs-dir", str(tmp_path / "runs"),
                     "--claim", str(claim), "--baseline", base, "--candidate", head, "--strategy", "bm25"])
    out = capsys.readouterr().out
    assert code == 0 and sent == []
    assert "state: AWAITING_APPROVAL" in out and FAKE_KEY not in out
