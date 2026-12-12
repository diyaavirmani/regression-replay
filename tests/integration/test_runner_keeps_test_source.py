"""The live runner hands rules v3 the approved test source and keeps it with the run (local Git fixture; the container
side runs are replaced by recorded stand-ins, so nothing here is upstream evidence)."""
from regression_replay import replay
from regression_replay.agent import Agent
from regression_replay.models import digest
from regression_replay.policy import Approval, AuditLog, Policy, scope_digest
from tests.conftest import make_claim, side


def test_run_attempt_decides_with_and_keeps_the_approved_test_source(java_repo, tmp_path, monkeypatch):
    repo, base, head, profile = java_repo
    agent = Agent(repo, profile, tmp_path / "runs", docker=object(), log=lambda *a: None)
    run = agent.plan(make_claim(), base, head, strategy="bm25", strategies=("changed_first", "bm25"))
    plan = run.plan()
    attempt = plan.attempts[0]
    run.add_approval(Approval(scope_digest=scope_digest(plan.scope(attempt)), plan_run_id=plan.run_id,
                              approved_by="test-harness (automated fixture, not a person)",
                              approved_at="2026-12-12T00:00:00Z", channel="test-harness"))

    def fake_side(repo_, profile_, plan_, attempt_, claim_, side_name, repeat, out, docker, policy, image=None):
        out.mkdir(parents=True, exist_ok=True)
        r = side(side_name, "failed" if side_name == "baseline" else "passed", True, repeat=repeat,
                 revision=plan_.baseline if side_name == "baseline" else plan_.candidate, selector=attempt_.selector,
                 sha=attempt_.test_file_sha256, image=plan_.image,
                 overlay=next((o.sha256 for o in attempt_.overlays if o.kind == "test" and o.path == attempt_.test_file), None))
        return r.model_copy(update={"test_file": attempt_.test_file})

    monkeypatch.setattr(replay, "run_side", fake_side)
    policy = Policy(AuditLog(run.dir / "audit.jsonl", plan.run_id), run.approvals())
    _, decision = replay.run_attempt(agent.repo, agent.profile, plan, attempt, run.dir, object(), policy, log=lambda *a: None)

    blob = agent.repo.show_bytes(plan.candidate, attempt.test_file)
    kept = run.dir / "sources" / f"{attempt.test_file_sha256}.java"
    assert digest(blob) == attempt.test_file_sha256 and kept.read_bytes() == blob  # the blob exactly as committed
    assert not any("test source" in r and "not provided" in r for r in decision.reasons), decision.reasons

    from regression_replay.cli import export_run
    exported = export_run(run.dir, tmp_path / "export")
    assert (exported / "sources" / kept.name).read_bytes() == kept.read_bytes()
