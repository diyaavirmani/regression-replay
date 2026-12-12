"""A15 fixture through the public CLI entry point (FIXTURE; no container, no network).

``rr plan --start-with`` and ``rr approve`` run through ``cli.main`` on the two packaged fixture repositories; the
approval is labelled as the test harness. The container stage (``rr run``) needs the prepared cache volume, so here
the approved attempt is replayed with local pytest instead and decided against the plan the CLI wrote: the verdicts a
container run must reproduce.
"""
from __future__ import annotations

import tomllib

import pytest

from regression_replay import cli
from regression_replay.agent import Run
from regression_replay.models import Claim
from regression_replay.policy import scope_digest
from regression_replay.verify import ApprovedScope, decide
from tests.fixtures import cli_a15, pyrepo


@pytest.mark.parametrize("key", list(cli_a15.CASES))
def test_fixture_plans_and_approvals_through_the_public_cli(tmp_path, monkeypatch, capsys, key):
    monkeypatch.delenv("SIE_API_KEY", raising=False)
    cases = cli_a15.write(tmp_path / "a15")
    c = cases[key]
    runs = tmp_path / "runs"
    profile = tmp_path / "a15" / "profiles" / "cafe" / "profile.toml"
    assert cli.main(["plan", "--repo", str(c["repo"]), "--profile", str(profile), "--runs-dir", str(runs),
                     "--claim", str(c["claim"]), "--baseline", c["baseline"], "--candidate", c["candidate"],
                     "--strategy", "bm25", "--start-with", c["selector"], "--case", f"fixture-a15-{key}"]) == 0
    run = Run(next(runs.iterdir()))
    plan = run.plan()
    attempt = plan.attempts[0]
    assert attempt.selector == c["selector"] and attempt.guided and plan.repository == cli_a15.REPOSITORY
    digest = scope_digest(plan.scope(attempt))
    assert cli.main(["approve", str(run.dir), "--by", cli_a15.APPROVER, "--channel", "test-harness",
                     "--confirm", digest[:16]]) == 0
    [approval] = run.approvals()
    assert approval.approved_by == "test harness (automated fixture, not a person)" and approval.scope_digest == digest

    claim = Claim.model_validate(tomllib.loads(c["claim"].read_text(encoding="utf-8")))
    assert claim.fingerprint() == plan.claim.fingerprint()
    sides, _ = pyrepo.replay(c["fixture"], tmp_path / "local", claim, attempt.name, plan.repeats)
    sides = [r.model_copy(update={"revision": plan.baseline if r.side == "baseline" else plan.candidate,
                                  "selector": attempt.selector, "container_image": plan.image}) for r in sides]
    source = c["fixture"].test_source
    decision = decide(plan.claim, sides, ApprovedScope.from_plan(plan, attempt, test_source=source))
    assert decision.verdict == c["expected_verdict"], decision.reasons
    if key == "iced-tea-other":
        assert "str 'mint', not str 'iced tea'" in decision.reasons[0]
    else:
        assert [s["status"] for s in decision.proof] == ["established"] * 5
    capsys.readouterr()
