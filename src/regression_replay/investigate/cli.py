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


SIE_HELP = (
    "how to use Superlinked SIE. "
    "recorded (default): replay saved responses from --sie-store that match each exact request; sends nothing and "
    "needs no API key; stops if a discovery recording is missing. "
    "live: send requests within the --sie-budget a person approved with `rr sie-approve` and record the responses; "
    "spends credits and needs SIE_API_KEY. "
    "plan: estimation only; counts the SIE requests and estimated credits and sends nothing (the run itself uses the "
    "labelled BM25 fallbacks). "
    "off: no SIE; BM25 ranking and deterministic fallbacks, labelled as such in the output."
)
PUBLISHED_RECORDINGS = Path("evidence") / "v2"  # published runs keep <case>/sie and <case>/github here
NO_SPEND_OPTIONS = ("--sie recorded --sie-store DIR (saved responses), --sie plan (estimate requests and credits) or "
                    "--sie off (labelled BM25 baseline)")


def _sie_store(args, out: Path) -> Path:
    return Path(args.sie_store) if args.sie_store else out / "sie"


def sie_mode_line(mode: str, store: Path, budget: str | None = None) -> str:
    """The one line printed before an investigation: the SIE mode, what it does, the recording store and whether an
    API key is needed. It never contains a key or any other environment value."""
    if mode == "recorded":
        return (f"SIE mode: recorded. Replays saved responses from {store} that match each exact request; sends "
                "nothing and spends no credits; no API key needed.")
    if mode == "live":
        return (f"SIE mode: live. Sends requests within the approved budget {budget or '(no --sie-budget given)'}, "
                f"records responses in {store} and spends credits. API key read from SIE_API_KEY, never printed.")
    if mode == "plan":
        return (f"SIE mode: plan. Counts the SIE requests and estimated credits this run would need and sends nothing "
                f"(recordings in {store} are not read; the run uses the labelled BM25 fallbacks); no API key needed.")
    return (f"SIE mode: off. No SIE: BM25 ranking and deterministic fallbacks, labelled in the output; sends nothing "
            f"(recordings in {store} are not read); no API key needed.")


def github_mode_line(offline: bool, snapshots, out: Path) -> str:
    """Where GitHub data comes from. Independent of the SIE mode: offline GitHub snapshots and SIE recordings are
    separate stores, and either can be live while the other is replayed."""
    where = Path(snapshots) if snapshots else out / "github"
    if offline:
        return (f"GitHub: offline. Reads saved snapshots from {where} only; a request without a snapshot stops the run; "
                "no network.")
    return (f"GitHub: live. Reads the public GitHub API (read-only) and saves each response as a snapshot in {where}.")


def _describe_store(store: Path | None) -> str:
    if store is None:
        return "no recording store was configured"
    if not store.is_dir():
        return f"{store} (the directory does not exist)"
    count = sum(1 for _ in store.glob("*.json"))
    noun = "recording" if count == 1 else "recordings"
    return f"{store} (empty)" if not count else f"{store} ({count} {noun}, none for this exact request)"


def _example_recordings(root: Path) -> tuple[str, list[Path]]:
    """An example --sie-store argument built from the published recordings found under ``root`` (relative to the
    working directory, with forward slashes, which every shell accepts), or a placeholder when there are none."""
    stores = sorted(p for p in root.glob("*/sie") if p.is_dir()) if root.is_dir() else []
    first = stores[0] if stores else root / "<case>" / "sie"
    return f"--sie-store {first.as_posix()} --snapshots {(first.parent / 'github').as_posix()} --offline", stores


def sie_stop_message(sie, store: Path | None, budget: str | None = None,
                     published: Path = PUBLISHED_RECORDINGS) -> str | None:
    """What to do when SIE discovery stopped the investigation because a recording is missing (recorded mode) or a
    live request was not allowed (no key, no approval, outside the budget). Returns None for other failures, whose
    SieRequiredError text is printed as it is."""
    failed = [c for c in sie.calls if c.status != "ok"]
    if not failed:
        return None
    stop = failed[-1]  # the call that stopped the run: discovery raises right after it
    sent = [c for c in sie.calls if c.mode == "live" and c.status in ("ok", "error", "invalid_response")]
    spent = ("No request was sent to SIE and no credits were spent." if not sent else
             f"{len(sent)} live SIE request(s) were sent before the stop; the budget ledger counts them.")
    if stop.status == "missing_recording":
        stages = list(dict.fromkeys(c.stage for c in sie.calls if c.status == "missing_recording"))
        example, found = _example_recordings(published)
        listed = ["                     (published recordings: " + ", ".join(p.as_posix() for p in found) + ")"] \
            if len(found) > 1 else []
        return "\n".join([
            f"Stopped: SIE stage {stop.stage} has no recorded response for this exact request (--sie {sie.mode}).",
            f"  Store searched: {_describe_store(store)}",
            "  Stages without a recording: " + ", ".join(stages),
            "  Recordings match the exact request, so a different PR, --versions, --max-issues, --perspective or GitHub "
            "data (live GitHub instead of the matching --snapshots with --offline) produces different requests.",
            f"  Nothing was switched to BM25 or to another mode. {spent}",
            "  Options (rerun with a new --out):",
            "    --sie-store DIR  point at the recordings for this exact run, for example",
            f"                     {example}",
            *listed,
            "    --sie off        the labelled BM25 baseline, no SIE",
            "    --sie plan       estimate the requests and credits without sending anything",
            "    --sie live --sie-budget FILE  send requests within a budget approved with `rr sie-approve` "
            "(spends credits; needs that approval and SIE_API_KEY)",
        ])
    if stop.status == "corrupt_recording":
        return "\n".join([
            f"Stopped: the recording for SIE stage {stop.stage} cannot be trusted ({stop.error}).",
            f"  {spent} Nothing was switched to BM25 or to another mode.",
            "  Restore the recording from version control, or delete it and record it again with --sie live and an "
            "approved budget, then rerun with a new --out.",
            f"  To run without SIE: {NO_SPEND_OPTIONS}.",
        ])
    if stop.status == "ledger_corrupt":
        return "\n".join([
            f"Stopped: {stop.error}.",
            f"  {spent} Nothing was switched to BM25 or to another mode.",
            "  A person must repair the ledger (every row a JSON object with non-negative chars and estimated_credits) "
            "or start a new budget with its own approval; recorded responses can still be replayed with --sie recorded.",
            f"  To run without spending: {NO_SPEND_OPTIONS}.",
        ])
    if stop.status in ("not_approved", "budget_exceeded"):
        path = budget or "<budget.json>"
        fix = ("The request is outside the approved budget (calls, characters, credits, models or stages); write a "
               "budget that covers it and have a person approve it:" if stop.status == "budget_exceeded" else
               "--sie live sends requests only with SIE_API_KEY set in the environment (never printed) and a budget "
               "a person approved:")
        return "\n".join([
            f"Stopped: the SIE request for stage {stop.stage} was not sent ({stop.status}: {stop.error}).",
            f"  {spent} Nothing was switched to BM25 or to another mode.",
            f"  {fix}",
            f'    rr sie-approve --budget {path} --by "<name>" --channel <how>',
            f"  then rerun with --sie live --sie-budget {path} and a new --out.",
            f"  To run without spending: {NO_SPEND_OPTIONS}.",
        ])
    return None


def _sie_service(args, out: Path):
    from ..ranking import client_from_args
    from .sie import SieBudget, SieService
    store = _sie_store(args, out)
    flags = {"allow_fallback": getattr(args, "allow_sie_fallback", False),
             "experimental": getattr(args, "sie_experimental", False)}
    if args.sie != "live":
        return SieService(args.sie, store, **flags)
    if not args.sie_budget:
        raise ValueError("--sie live needs --sie-budget <budget.json> approved with `rr sie-approve --budget "
                         "<budget.json> --by <name> --channel <how>` (example budget: evidence/v2/sie-budget.json). "
                         f"No SIE request was sent and no credits were spent. To run without spending, use {NO_SPEND_OPTIONS}.")
    if not Path(args.sie_budget).is_file():
        raise ValueError(f"SIE budget {args.sie_budget} not found. No SIE request was sent and no credits were spent. "
                         "Write a budget (example: evidence/v2/sie-budget.json) and approve it with `rr sie-approve`.")
    budget = SieBudget.model_validate_json(Path(args.sie_budget).read_text(encoding="utf-8"))
    approval_file = Path(args.sie_budget).with_suffix(".approval.json")
    approvals = [Approval.model_validate(a) for a in json.loads(approval_file.read_text(encoding="utf-8"))] if approval_file.exists() else []
    policy = Policy(AuditLog(out / "audit.jsonl", out.name), approvals)
    return SieService("live", store, client_from_args(args), policy, budget,
                      ledger=Path(args.sie_budget).with_suffix(".ledger.jsonl"), **flags)


def cmd_investigate(args) -> int:
    from ..profile import load_profile
    from .workflow import investigate
    out = Path(args.out)
    from .discovery import SieRequiredError
    store = _sie_store(args, out)
    print(sie_mode_line(args.sie, store, args.sie_budget))
    print(github_mode_line(args.offline, args.snapshots, out))
    profile = load_profile(Path(args.profile)) if args.profile else None
    sie = _sie_service(args, out)
    try:
        rec = investigate(args.url, Path(args.repo), out, perspective=args.perspective, cutoff=args.cutoff,
                          release_tags=[t for t in (args.versions or "").split(",") if t], max_issues=args.max_issues,
                          sie=sie, offline=args.offline, snapshots=Path(args.snapshots) if args.snapshots else None,
                          profile=profile, repeats=args.repeats, max_repeats=args.max_repeats,
                          time_budget_s=args.time_budget, v1_runs=[Path(x) for x in (args.v1_runs or [])],
                          retrieval=getattr(args, "retrieval", "dense"))
    except SieRequiredError as exc:
        print(sie_stop_message(sie, store, args.sie_budget) or f"Stopped: {exc}")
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
    plan = InvestigationPlan.model_validate_json((inv / "plan.json").read_text(encoding="utf-8"))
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
    approvals = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    approvals.append(Approval(scope_digest=sd, plan_run_id=plan.investigation_id, approved_by=args.by, approved_at=_now(),
                              channel=args.channel, note=args.note or "").model_dump())
    path.write_text(json.dumps(approvals, indent=1), encoding="utf-8", newline="\n")
    audit.record("request_approval", "permitted", "approved", f"approved by {args.by} via {args.channel}", inputs={"scope_digest": sd})
    print(f"Approved {sd[:16]}.")
    return 0


def cmd_sie_approve(args) -> int:
    from .sie import SieBudget
    budget = SieBudget.model_validate_json(Path(args.budget).read_text(encoding="utf-8"))
    sd = digest(budget.scope())
    print(json.dumps({**budget.model_dump(), "scope_digest": sd}, indent=1))
    if not _confirm(args, sd):
        print("Not approved.")
        return 2
    path = Path(args.budget).with_suffix(".approval.json")
    approvals = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    approvals.append(Approval(scope_digest=sd, plan_run_id="sie-budget", approved_by=args.by, approved_at=_now(),
                              channel=args.channel, note=args.note or "").model_dump())
    path.write_text(json.dumps(approvals, indent=1), encoding="utf-8", newline="\n")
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
    plan = InvestigationPlan.model_validate_json((inv / "plan.json").read_text(encoding="utf-8"))
    approvals = [Approval.model_validate(a) for a in json.loads((inv / "approvals.json").read_text(encoding="utf-8"))] \
        if (inv / "approvals.json").exists() else []
    policy = Policy(AuditLog(inv / "audit.jsonl", plan.investigation_id), approvals)
    repo, profile = Repo(Path(args.repo)), load_profile(Path(args.profile))
    test_source = (inv / "test_rr_scenarios.py").read_text(encoding="utf-8")
    from .execute import ExecutionBlocked
    try:
        runs = execute(repo, profile, plan, test_source, inv, Docker(), policy)
    except ExecutionBlocked as exc:
        print(f"BLOCKED: {exc}")
        return 3
    finalize(inv, repo)  # from the run.json files execute() wrote, exactly as investigation-report reads them
    print(f"{len(runs)} runs; report: {write(inv)}")
    return decision_summary(inv)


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
    return decision_summary(inv) if args.repo else 0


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
    p.add_argument("--sie", choices=["live", "recorded", "plan", "off"], default="recorded", help=SIE_HELP)
    p.add_argument("--sie-store", help="directory of SIE recordings: read by recorded, written by live (default <out>/sie)")
    p.add_argument("--sie-budget", help="approved budget JSON (needed for --sie live; approve it with rr sie-approve)")
    p.add_argument("--allow-sie-fallback", action="store_true",
                   help="continue with a labelled BM25 fallback if SIE discovery gives no answer (default: stop)")
    p.add_argument("--sie-experimental", action="store_true",
                   help="also run GLiNER2 field extraction and GLiNER2.5-Decide stance (measured: changed no decision)")
    add_client_arguments(p)
    p.add_argument("--retrieval", choices=["dense", "hybrid"], default="dense",
                   help="how the rerank shortlist is filled: the dense top 15 (default; what every recorded run used) or "
                        "the top 15 of a rank fusion of dense and BM25 with identifiers kept whole (new requests, so "
                        "recorded mode has no recording for them)")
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
    p = sub.add_parser("investigation-run", help="execute an approved investigation plan", epilog=EXIT_HELP)
    p.add_argument("investigation")
    p.add_argument("--repo", required=True)
    p.add_argument("--profile", required=True)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("investigation-report", help="V2: recompute outcomes and write the investigation report",
                       epilog=EXIT_HELP)
    p.add_argument("investigation")
    p.add_argument("--repo")
    p.set_defaults(func=cmd_report)


# Exit status of investigation-run and investigation-report (after recomputing outcomes):
#   0  the decision record is complete for every selected issue
#   4  finished, but required evidence is incomplete (decision.json "scope_status": "incomplete"); closure is
#      withheld for the issues listed in "incomplete_issues", and complete issues keep their own findings
#   2  usage error or approval not confirmed; 3  execution blocked by policy
EXIT_INCOMPLETE = 4
EXIT_HELP = ("exit status: 0 decision complete; 4 finished with incomplete required evidence (decision.json "
             "scope_status=incomplete; closure withheld for those issues); 2 usage error; 3 blocked")


def decision_summary(inv: Path) -> int:
    """Print the decision record's per-issue status and return the documented exit status."""
    path = inv / "decision.json"
    if not path.exists():
        return 0
    dec = json.loads(path.read_text(encoding="utf-8"))
    if dec.get("synthetic"):
        print(f"synthetic counterfactual: {dec['synthetic'].get('label', '')} (not recorded evidence)")
    for i in dec["issues"]:
        ev = i["evidence"]
        counts = f"{ev['settled_observations']}/{ev['planned_observations']} observations" if ev["planned"] else "not planned"
        print(f"#{i['number']}: {i['status']} ({counts}) -> {i['action']}" + ("; review required" if i["review_required"] else ""))
    from .decision import skipped_line
    skipped = skipped_line(dec.get("checks_skipped") or [], bool((dec.get("plan") or {}).get("experiments")))
    if skipped:
        print(skipped)
    if dec["scope_status"] != "incomplete":
        return 0
    which = ", ".join(f"#{n}" for n in dec["incomplete_issues"])
    problems = "; ".join(dec.get("scope_problems") or [])
    print("scope incomplete: " + (f"{problems}; closure is withheld for {which}" if problems and which else
                                  f"required evidence is missing for {which}; closure is withheld for those issues"
                                  if which else problems or "planned experiments outside the selected issues did not all run")
          + f" (decision.json scope_status=incomplete; exit status {EXIT_INCOMPLETE})")
    return EXIT_INCOMPLETE
