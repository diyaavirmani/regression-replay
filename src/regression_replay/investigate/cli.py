"""V2 commands: rr investigate, rr investigation-approve, rr investigation-run, rr investigation-report, rr sie-approve."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from ..models import digest
from ..policy import Approval, AuditLog, Policy
from ..ranking import add_client_arguments


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _confirm(args, sd: str) -> bool:
    if args.confirm:
        return len(args.confirm) >= 12 and sd.startswith(args.confirm)
    if sys.stdin.isatty():
        return input("\nType 'approve' to approve exactly this scope: ").strip() == "approve"
    print("Non-interactive approval needs --confirm <first 12+ characters of the scope digest>.")
    return False


def _sie_service(args, out: Path):
    from ..ranking import client_from_args
    from .sie import SieBudget, SieService
    store = Path(args.sie_store) if args.sie_store else out / "sie"
    flags = {"allow_fallback": getattr(args, "allow_sie_fallback", False),
             "experimental": getattr(args, "sie_experimental", False)}
    if args.sie != "live":
        return SieService(args.sie, store, **flags)
    if not args.sie_budget:
        raise ValueError("--sie live needs --sie-budget <budget.json> with a recorded approval (rr sie-approve)")
    budget = SieBudget.model_validate_json(Path(args.sie_budget).read_text())
    approval_file = Path(args.sie_budget).with_suffix(".approval.json")
    approvals = [Approval.model_validate(a) for a in json.loads(approval_file.read_text())] if approval_file.exists() else []
    policy = Policy(AuditLog(out / "audit.jsonl", out.name), approvals)
    return SieService("live", store, client_from_args(args), policy, budget,
                      ledger=Path(args.sie_budget).with_suffix(".ledger.jsonl"), **flags)


def cmd_investigate(args) -> int:
    from ..profile import load_profile
    from .workflow import investigate
    out = Path(args.out)
    from .discovery import SieRequiredError
    profile = load_profile(Path(args.profile)) if args.profile else None
    sie = _sie_service(args, out)
    try:
        rec = investigate(args.url, Path(args.repo), out, perspective=args.perspective, cutoff=args.cutoff,
                          release_tags=[t for t in (args.versions or "").split(",") if t], max_issues=args.max_issues,
                          sie=sie, offline=args.offline, snapshots=Path(args.snapshots) if args.snapshots else None,
                          profile=profile, repeats=args.repeats, max_repeats=args.max_repeats,
                          time_budget_s=args.time_budget, v1_runs=[Path(x) for x in (args.v1_runs or [])])
    except SieRequiredError as exc:
        print(f"Stopped: {exc}")
        return 3
    from .report import write
    page = write(out)
    print(f"related issues: {len(rec['related'])}; investigated: {rec['selected']}")
    print(f"scenarios: {len(rec['scenarios'])}; experiments: {len(rec['experiments'])}; not executed: {len(rec['not_executed'])}")
    print("SIE: " + json.dumps(rec["sie"]["summary"]))
    if rec.get("plan"):
        print(f"\nPlan awaiting approval: {out / 'plan.json'}\n  scope digest {rec['plan']['scope_digest']}\n"
              f"  approve with: rr investigation-approve {out} --by <name> --channel <how> --confirm {rec['plan']['scope_digest'][:16]}")
    print(f"report: {page}")
    return 0


def cmd_approve(args) -> int:
    from .plan import InvestigationPlan
    inv = Path(args.investigation)
    plan = InvestigationPlan.model_validate_json((inv / "plan.json").read_text())
    sd = digest(plan.scope())
    print(json.dumps({"versions": [(v.label, v.sha[:12]) for v in plan.versions], "experiments": [e.id for e in plan.experiments],
                      "image": plan.image, "profile_fingerprint": plan.profile_fingerprint[:16], "limits": plan.limits,
                      "repeats": plan.repeats, "max_repeats": plan.max_repeats, "time_budget_s": plan.time_budget_s,
                      "max_executions": plan.max_executions, "network": "none", "scope_digest": sd}, indent=1))
    audit = AuditLog(inv / "audit.jsonl", plan.investigation_id)
    if not _confirm(args, sd):
        audit.record("request_approval", "denied", "rejected", "not confirmed", inputs={"scope_digest": sd})
        print("Not approved.")
        return 2
    path = inv / "approvals.json"
    approvals = json.loads(path.read_text()) if path.exists() else []
    approvals.append(Approval(scope_digest=sd, plan_run_id=plan.investigation_id, approved_by=args.by, approved_at=_now(),
                              channel=args.channel, note=args.note or "").model_dump())
    path.write_text(json.dumps(approvals, indent=1))
    audit.record("request_approval", "permitted", "approved", f"approved by {args.by} via {args.channel}", inputs={"scope_digest": sd})
    print(f"Approved {sd[:16]}.")
    return 0


def cmd_sie_approve(args) -> int:
    from .sie import SieBudget
    budget = SieBudget.model_validate_json(Path(args.budget).read_text())
    sd = digest(budget.scope())
    print(json.dumps({**budget.model_dump(), "scope_digest": sd}, indent=1))
    if not _confirm(args, sd):
        print("Not approved.")
        return 2
    path = Path(args.budget).with_suffix(".approval.json")
    approvals = json.loads(path.read_text()) if path.exists() else []
    approvals.append(Approval(scope_digest=sd, plan_run_id="sie-budget", approved_by=args.by, approved_at=_now(),
                              channel=args.channel, note=args.note or "").model_dump())
    path.write_text(json.dumps(approvals, indent=1))
    print(f"SIE budget approved ({sd[:16]}).")
    return 0


def cmd_run(args) -> int:
    from ..gitrepo import Repo
    from ..profile import load_profile
    from ..sandbox import Docker
    from .execute import execute
    from .finalize import finalize
    from .plan import InvestigationPlan
    from .report import write
    inv = Path(args.investigation)
    plan = InvestigationPlan.model_validate_json((inv / "plan.json").read_text())
    approvals = [Approval.model_validate(a) for a in json.loads((inv / "approvals.json").read_text())] \
        if (inv / "approvals.json").exists() else []
    policy = Policy(AuditLog(inv / "audit.jsonl", plan.investigation_id), approvals)
    repo, profile = Repo(Path(args.repo)), load_profile(Path(args.profile))
    test_source = (inv / "test_rr_scenarios.py").read_text()
    from .execute import ExecutionBlocked
    try:
        runs = execute(repo, profile, plan, test_source, inv, Docker(), policy)
    except ExecutionBlocked as exc:
        print(f"BLOCKED: {exc}")
        return 3
    finalize(inv, repo, runs)
    print(f"{len(runs)} runs; report: {write(inv)}")
    return 0


def cmd_report(args) -> int:
    from ..gitrepo import Repo
    from .finalize import finalize
    from .report import write
    inv = Path(args.investigation)
    if (inv / "executions").exists() and not args.repo:
        print("investigation-report: this investigation has executions; pass --repo <clone> to recompute outcomes "
              "(release ancestry is read from Git)", file=sys.stderr)
        return 2
    if args.repo:
        finalize(inv, Repo(Path(args.repo)))
    print(write(inv))
    return 0


def register(sub) -> None:
    p = sub.add_parser("investigate", help="investigate a merged PR: can its related issues be closed?")
    p.add_argument("url")
    p.add_argument("--repo", required=True, help="local clone of the repository (tags fetched)")
    p.add_argument("--profile", help="repository profile (needed to plan execution)")
    p.add_argument("--out", required=True)
    p.add_argument("--perspective", choices=["after_merge", "at_merge"], default="after_merge")
    p.add_argument("--cutoff", help="ISO timestamp; with at_merge, nothing created later is read")
    p.add_argument("--versions", help="comma-separated release tags to include")
    p.add_argument("--max-issues", type=int, default=8)
    p.add_argument("--sie", choices=["live", "recorded", "plan", "off"], default="recorded")
    p.add_argument("--sie-store", help="directory of SIE recordings (default <out>/sie)")
    p.add_argument("--sie-budget", help="approved budget JSON (needed for --sie live)")
    p.add_argument("--allow-sie-fallback", action="store_true",
                   help="continue with a labelled BM25 fallback if SIE discovery gives no answer (default: stop)")
    p.add_argument("--sie-experimental", action="store_true",
                   help="also run GLiNER2 field extraction and GLiNER2.5-Decide stance (measured: changed no decision)")
    add_client_arguments(p)
    p.add_argument("--snapshots", help="GitHub snapshot directory (default <out>/github)")
    p.add_argument("--offline", action="store_true", help="read GitHub snapshots only")
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--max-repeats", type=int, default=2)
    p.add_argument("--time-budget", type=int, default=900)
    p.add_argument("--v1-runs", nargs="*", help="recorded V1 run directories to show as historical evidence")
    p.set_defaults(func=cmd_investigate)
    p = sub.add_parser("investigation-approve", help="V2: record a human approval of an investigation plan")
    p.add_argument("investigation")
    p.add_argument("--by", required=True)
    p.add_argument("--channel", required=True)
    p.add_argument("--confirm")
    p.add_argument("--note")
    p.set_defaults(func=cmd_approve)
    p = sub.add_parser("sie-approve", help="record human approval of an SIE budget")
    p.add_argument("--budget", required=True)
    p.add_argument("--by", required=True)
    p.add_argument("--channel", required=True)
    p.add_argument("--confirm")
    p.add_argument("--note")
    p.set_defaults(func=cmd_sie_approve)
    p = sub.add_parser("investigation-run", help="execute an approved investigation plan")
    p.add_argument("investigation")
    p.add_argument("--repo", required=True)
    p.add_argument("--profile", required=True)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("investigation-report", help="V2: recompute outcomes and write the investigation report")
    p.add_argument("investigation")
    p.add_argument("--repo")
    p.set_defaults(func=cmd_report)
