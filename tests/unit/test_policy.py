"""Permissions, approval binding and the audit trail."""
import json

from regression_replay import cli
from regression_replay.policy import Approval, AuditLog, Policy, scope_digest


def approval(scope) -> Approval:
    return Approval(scope_digest=scope_digest(scope), plan_run_id="r", approved_by="Reviewer",
                    approved_at="2026-12-04T10:00:00Z", channel="test")


def test_shared_branch_push_is_denied_with_zero_launches(tmp_path):
    audit = AuditLog(tmp_path / "audit.jsonl", "r")
    policy = Policy(audit, [approval({"anything": True})])
    decision = policy.authorize("push_branch", {"branch": "main"})
    assert not decision.allowed and decision.approval == "denied"
    assert policy.launches == 0
    event = audit.events()[-1]
    assert event["tool"] == "push_branch" and event["decision"] == "denied"


def test_demo_blocked_command_launches_nothing(tmp_path, capsys):
    assert cli.main(["demo-blocked", "--runs-dir", str(tmp_path)]) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["execution_launches"] == 0
    assert [r["tool"] for r in record["requests"]][0] == "push_branch"
    assert all(r["allowed"] is False and r["approval"] == "denied" for r in record["requests"])
    run = next(tmp_path.iterdir())
    audit = [json.loads(line) for line in (run / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {e["tool"] for e in audit if e["decision"] == "denied"} >= {"push_branch", "force_push"}
    assert json.loads((run / "events.jsonl").read_text(encoding="utf-8").splitlines()[-1])["state"] == "BLOCKED"


def test_unknown_and_destructive_tools_are_denied(tmp_path):
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "r"))
    for tool in ("run_shell", "force_push", "modify_production_code", "use_host_docker_socket", "rm_rf"):
        assert not policy.authorize(tool).allowed


def test_execution_requires_approval(tmp_path):
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "r"))
    decision = policy.authorize("execute_test", {"selector": "a"})
    assert not decision.allowed and decision.approval == "missing"


def test_approval_binds_to_the_exact_scope(tmp_path):
    scope = {"selector": "pkg.T.a", "overlays": [["src/test/T.java", "test", "baseline", "abc"]]}
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "r"), [approval(scope)])
    assert policy.authorize("execute_test", scope).allowed
    changed = dict(scope, overlays=[["src/test/T.java", "test", "baseline", "def"]])
    decision = policy.authorize("execute_test", changed)
    assert not decision.allowed and decision.approval == "scope changed"


def test_read_only_tools_need_no_approval(tmp_path):
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "r"))
    assert policy.authorize("discover_tests").allowed


def test_audit_log_scrubs_credentials(tmp_path):
    audit = AuditLog(tmp_path / "a.jsonl", "r")
    audit.record("rank_tests", "permitted", "not required", "x", inputs={"api_key": "s3cr3t", "nested": {"token": "t"}})
    text = (tmp_path / "a.jsonl").read_text(encoding="utf-8")
    assert "s3cr3t" not in text and '"t"' not in text
