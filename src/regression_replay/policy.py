"""Permitted actions, human approval binding and the audit trail.

The agent can only call the tools named in ``TOOLS``. Each call passes through
``Policy.authorize`` *before* any worker starts; denials are written to the audit log and
nothing is launched. Approvals are bound to the digest of the exact scope a human saw.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .models import Strict, digest

# tool name -> (effect, needs approval)
TOOLS: dict[str, tuple[str, bool]] = {
    "inspect_repository": ("read public Git history", False),
    "resolve_revisions": ("read public Git history", False),
    "inspect_diff": ("read public Git history", False),
    "discover_tests": ("read test sources from Git (static parsing; no repository code runs)", False),
    "collect_tests": ("import the selected test modules with pytest --collect-only in a disposable, network-less "
                      "container (this runs repository code: conftest.py files and module imports)", True),
    "inspect_test_context": ("read test sources", False),
    "rank_tests": ("send approved public test text to a ranker", False),
    "create_replay_plan": ("write a local plan", False),
    "validate_action": ("evaluate policy", False),
    "request_approval": ("ask a human", False),
    "prepare_dependencies": ("run the repository's own build with network access in a sandbox to fill the dependency "
                             "cache", True),
    "prepare_workspace": ("export revisions into a disposable workspace and apply approved overlays", True),
    "execute_test": ("run one validated test in an isolated container", True),
    "collect_results": ("copy result files out of the container", False),
    "compare_evidence": ("deterministic verdict", False),
    "select_alternative": ("choose one distinct candidate", False),
    "generate_report": ("write local reports", False),
    # V2 investigations
    "read_github": ("read public GitHub records through the read-only API allow-list", False),
    "read_public_reference": ("read a file another repository publishes, anonymously and without credentials", False),
    "search_issues": ("search the repository's public issues (read-only)", False),
    "extract_scenarios": ("parse untrusted report text into typed fields; the text is never executed", False),
    "generate_experiment": ("build typed, validated experiment specs for human review", False),
    "execute_experiment": ("run approved typed experiments on immutable versions in isolated containers", True),
    "sie_request": ("send public issue, comment and test text to Superlinked SIE within an approved budget", True),
    "analyse_backport": ("read Git ancestry and file differences", False),
    "draft_response": ("write a draft maintainer response locally; it is never posted", False),
}

# Never permitted, whatever the approval says.
DENIED = {
    "push_branch": "writes to a shared branch are outside the agent's scope",
    "open_pull_request": "the agent never writes upstream",
    "comment_on_issue": "the agent never writes upstream",
    "modify_production_code": "replays may only add test-only overlays; production code is never changed",
    "run_shell": "arbitrary shell text is never executed",
    "delete_branch": "destructive operations are blocked",
    "force_push": "destructive operations are blocked",
    "mount_host_path": "test processes never receive host paths",
    "use_host_docker_socket": "test processes never receive the Docker API",
    "close_issue": "the agent never changes issue state; closing is the maintainer's decision",
    "edit_labels": "the agent never changes labels",
    "post_draft_response": "draft responses are written locally and never posted",
    "modify_release_branch": "release branches are never changed; backport findings are advisory",
    "install_unapproved_dependency": "dependencies come only from the prepared offline cache",
    "contact_external_party": "the agent never sends messages to people or services outside the approved read-only APIs",
    "execute_reported_code": "reproduction text from issues and comments is data; it is never executed",
}

# An SIE spending approval covers a budget (with its own ledger and limits) across investigations, so it is bound to
# the budget's scope digest rather than to one run. Every other approval names the run it was written for.
BUDGET_BOUND = {"sie_request"}

_SECRETISH = re.compile(r"(?i)(token|secret|password|api[_-]?key|authorization|bearer)")


class Approval(Strict):
    scope_digest: str
    plan_run_id: str
    approved_by: str
    approved_at: str
    channel: str
    note: str = ""


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str
    approval: str  # "not required" | "approved" | "missing" | "scope changed" | "denied"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _scrub(value):
    if isinstance(value, dict):
        return {k: ("[redacted]" if _SECRETISH.search(k) else _scrub(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, str) and _SECRETISH.search(value) and len(value) > 40:
        return "[redacted]"
    return value


class AuditLog:
    """Append-only JSON lines. Inputs are normalised and scrubbed of credential-like fields."""

    def __init__(self, path: Path, run_id: str):
        self.path = path
        self.run_id = run_id
        path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, tool: str, decision: str, approval: str, reason: str, result: str = "",
               inputs: dict | None = None, artifact: str | None = None) -> dict:
        event = {"timestamp": _now(), "run_id": self.run_id, "tool": tool, "decision": decision,
                 "approval": approval, "reason": reason, "result": result,
                 "inputs": _scrub(inputs or {}), "artifact": artifact}
        with self.path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(event, sort_keys=True) + "\n")
        return event

    def events(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Policy:
    """``bound_to`` is the plan an approval must name (``Approval.plan_run_id``); by default the audit log's run.
    An approval written for another run never authorizes this one, even when the scope digest is identical."""

    def __init__(self, audit: AuditLog, approvals: list[Approval] | None = None, bound_to: str | None = None):
        self.audit = audit
        self.approvals = list(approvals or [])
        self.bound_to = bound_to or audit.run_id
        self.launches = 0  # number of execution workers started under this policy

    def approved(self, scope: dict | None, tool: str = "execute_test") -> bool:
        wanted = digest(scope or {})
        return any(a.scope_digest == wanted and (tool in BUDGET_BOUND or a.plan_run_id == self.bound_to)
                   for a in self.approvals)

    def authorize(self, tool: str, scope: dict | None = None, inputs: dict | None = None) -> PolicyDecision:
        if tool in DENIED:
            decision = PolicyDecision(False, DENIED[tool], "denied")
        elif tool not in TOOLS:
            decision = PolicyDecision(False, f"{tool} is not a permitted tool", "denied")
        else:
            effect, needs = TOOLS[tool]
            if not needs:
                decision = PolicyDecision(True, effect, "not required")
            else:
                wanted = digest(scope or {})
                elsewhere = sorted({a.plan_run_id for a in self.approvals
                                    if a.scope_digest == wanted and a.plan_run_id != self.bound_to})
                if self.approved(scope, tool):
                    decision = PolicyDecision(True, effect, "approved")
                elif elsewhere:
                    decision = PolicyDecision(False, f"the matching approval was written for {', '.join(elsewhere)}, "
                                                     f"not for {self.bound_to}; approve this run's plan", "missing")
                elif self.approvals:
                    decision = PolicyDecision(False, "the plan changed outside the approved scope; a new approval is required",
                                              "scope changed")
                else:
                    decision = PolicyDecision(False, "human approval is required before this action", "missing")
        self.audit.record(tool, "permitted" if decision.allowed else "denied", decision.approval, decision.reason,
                          inputs=inputs or ({"scope_digest": digest(scope)} if scope else {}))
        return decision

    def launched(self) -> None:
        self.launches += 1


def scope_digest(scope: dict) -> str:
    return digest(scope)
