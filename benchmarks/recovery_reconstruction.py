"""Bounded recovery on the recorded Kestra #231 blind SIE run, as a labelled reconstruction (nothing is executed).

    python benchmarks/recovery_reconstruction.py          # write benchmarks/results/recovery_kestra231.json
    python benchmarks/recovery_reconstruction.py --check  # exit 1 if the committed file differs from a fresh run

What it does: copies the committed run folder to a temporary directory and calls ``recovery.next_attempt`` on the
copy with the local BM25 strategy, the local clone ``../workspaces/plugin-mongodb`` (read with git, never built or
run) and the content-addressed test sources in ``evidence/sources``. The SIE client handed to the agent refuses
every call and counts them, so the file proves the recovery step sent zero SIE requests. No Docker, no network, no
SIE request; the committed evidence is never modified.

What it shows: the recorded wrong first choice (SIE rank 1), the precise mismatch the verdict recorded (the failing
assertion exercised a null next to an ``$oid`` wrapper, not a wrapper holding null), the evidence-informed next
choice and the approval it now needs. It is a reconstruction: no second attempt was executed. The commands for the
lead's executed demonstration are listed under ``pending``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from regression_replay.agent import Agent, Run  # noqa: E402
from regression_replay.policy import scope_digest  # noqa: E402
from regression_replay.recovery import RecoveryLimits, estimate_credits, next_attempt, recovery_query  # noqa: E402

RUN = "evidence/kestra-231-blind-sie-20261204T111441Z-096b44"
REPO = ROOT.parent / "workspaces" / "plugin-mongodb"
PROFILE = "profiles/kestra-plugin-mongodb/profile.toml"
SOURCES = "evidence/sources"
OUT = "benchmarks/results/recovery_kestra231.json"
MEASURED = "benchmarks/results/recovery-sie/kestra231-rerank.json"  # one live SIE rerank of this step, approved
WRAPPER_NULL = "shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull"
SIE_SCALE = "raw reranker relevance score from Qwen/Qwen3-Reranker-4B; not a probability"
BM25_SCALE = "BM25 term-match score, unbounded; comparable only within one ranking"
K = "profiles/kestra-plugin-mongodb/profile.toml"


class RefusingSie:
    """Stands in for the SIE client: any use is counted and refused."""

    def __init__(self):
        self.calls = 0

    def available(self) -> bool:
        return False

    def post(self, *a, **k):
        self.calls += 1
        raise AssertionError("the reconstruction must not send SIE requests")

    def score(self, *a, **k):
        return self.post()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> dict:
    src = ROOT / RUN
    plan = json.loads((src / "plan.json").read_text(encoding="utf-8"))
    rankings = json.loads((src / "rankings.json").read_text(encoding="utf-8"))
    record = json.loads((src / "attempt-1" / "attempt.json").read_text(encoding="utf-8"))
    sie = next(r for r in rankings if r["strategy"] == "sie" and not r.get("excluded"))
    bm = next(r for r in rankings if r["strategy"] == "bm25" and not r.get("excluded"))
    first = plan["attempts"][0]
    top = sie["entries"][0]
    holds = next(e for e in sie["entries"] if e["candidate_id"].endswith(WRAPPER_NULL))
    uninformed = next(e for e in sie["entries"] if e["candidate_id"] != first["candidate_id"])
    uninformed_bm = next(e for e in bm["entries"] if e["candidate_id"] != first["candidate_id"])
    with tempfile.TemporaryDirectory(prefix="rr-recovery-") as tmp:
        runs = Path(tmp) / "runs"
        shutil.copytree(src, runs / src.name)
        refusing = RefusingSie()
        agent = Agent(REPO, ROOT / PROFILE, runs, sie_client=refusing, log=lambda *_: None)
        run = Run(runs / src.name)
        limits = RecoveryLimits()
        result = next_attempt(agent, run, limits=limits, strategy="bm25", sources=ROOT / SOURCES)
        if result.status != "awaiting_approval":
            raise SystemExit(f"recovery stopped instead of proposing an attempt: {result.reason}")
        step = result.step
        new_plan = run.plan()
        first_scope = scope_digest(new_plan.scope(new_plan.attempts[0]))
        a = step["assessment"]
        from regression_replay.recovery import Assessment
        assessment = Assessment(**a)
        pool = run.pool()
        tried = {x.candidate_id for x in new_plan.attempts[:1]}
        remaining = [c for c in pool.candidates if c.id not in tried]
        query = recovery_query(new_plan.claim, assessment)
        chars = sum(len(c.rank_text()) for c in remaining) + len(query)
        top_rows = step["ranking"]["top"]
        chosen_row = next(r for r in top_rows if r["candidate"] == step["chosen"])
        bm_ranks = {e["candidate_id"]: e["rank"] + 1 for e in bm["entries"]}
        out = {
            "schema": "rr.recovery-reconstruction/1",
            "label": "reconstruction from the recorded blind SIE run of 2026-12-04; the recovery step was computed "
                     "offline on a copy of the run and no second attempt was executed",
            "source_run": RUN,
            "recorded_files": {rel: sha(src / rel) for rel in ("plan.json", "rankings.json", "pool.json", "claim.json",
                                                              "attempt-1/attempt.json", "events.jsonl")},
            "wrong_choice": {
                "attempt": 1, "candidate": first["selector"], "strategy": "sie", "model": sie["model"],
                "rank": top["rank"] + 1, "raw_score": top["score"], "score_scale": SIE_SCALE,
                "pool_size": sie["candidate_count"], "bm25_rank_of_same_test": bm_ranks[first["candidate_id"]],
                "verdict": record["decision"]["verdict"], "reason": record["decision"]["reasons"][0]},
            "wrapper_null_in_recorded_ranking": {"candidate": holds["candidate_id"].removeprefix("junit:"),
                                                 "rank": holds["rank"] + 1, "raw_score": holds["score"],
                                                 "score_scale": SIE_SCALE,
                                                 "bm25_rank": bm_ranks[holds["candidate_id"]]},
            "uninformed_next": {"candidate": uninformed["candidate_id"].removeprefix("junit:"),
                                "rank": uninformed["rank"] + 1, "raw_score": uninformed["score"],
                                "note": "the recorded SIE order's next untried test, chosen without the evidence of "
                                        "attempt 1; its raw score differs from the wrapper-null test's only in the "
                                        "fifth decimal"},
            "uninformed_next_bm25": {"candidate": uninformed_bm["candidate_id"].removeprefix("junit:"),
                                     "rank": uninformed_bm["rank"] + 1, "raw_score": uninformed_bm["score"],
                                     "score_scale": BM25_SCALE,
                                     "note": "the recorded BM25 order's next untried test for the claim alone. With "
                                             "BM25 the evidence does not change which test comes next; it changes "
                                             "the choice only against the recorded SIE order (uninformed_next)"},
            "mismatch": {"kind": a["kind"], "verdict": a["verdict"], "missing": a["missing"], "terms": a["terms"],
                         "exercised": a["exercised"], "reason": a["reason"], "evidence": a["evidence"]},
            "next_choice": {
                "candidate": result.attempt.selector, "attempt": result.attempt.attempt, "strategy": "bm25",
                "model": step["ranking"]["model"], "rank": chosen_row["rank"],
                "of": len(remaining), "raw_score": chosen_row["score"], "score_scale": BM25_SCALE,
                "covers": step["covers"], "why": result.reason, "sie_calls": step["sie_calls"] + refusing.calls,
                "query_digest": step["query_digest"],
                "top": [{k: r[k] for k in ("rank", "candidate", "score", "covers")} for r in top_rows]},
            "approval_request": {
                "attempt": result.attempt.attempt, "scope_digest": result.scope_digest,
                "first_attempt_scope_digest": first_scope,
                "approve_command": f"rr approve RUN --by \"<name>\" --attempt {result.attempt.attempt} "
                                   f"--confirm {result.scope_digest[:16]}",
                "warnings": step.get("warnings", [])},
            "limits": step["limits"],
            "sie_rerank_with_missing_condition": sie_rerank(plan, step, result.scope_digest, tried, remaining, query,
                                                            chars),
            "pending": {
                "note": "the executed demonstration is the lead's; these commands run Docker and (step 1 with "
                        "--strategy sie) spend SIE credits. Both recorded rankings (SIE and BM25) put the same wrong "
                        "test first, so --strategy bm25 reproduces the wrong first choice with zero SIE requests. "
                        "The recorded plan's profile fingerprint differs from the current profile, so a new run is "
                        "needed; a recovery attempt on the recorded plan would be BLOCKED. Under the current rules "
                        "(rules 3) `rr recheck` reports that this legacy claim has no typed [proof], so the verdict of "
                        "the second attempt is not predicted here.",
                "lead_commands": [
                    f"K={K}",
                    "rr plan --repo ../workspaces/plugin-mongodb --profile $K --runs-dir runs/demo "
                    "--case kestra-231-recovery --claim examples/cases/kestra-231.claim.toml "
                    f"--baseline {plan['baseline']} --candidate {plan['candidate']} --strategy bm25",
                    "rr approve runs/demo/<run-id> --by \"<name>\" --confirm <first 16 of the scope digest shown>",
                    "rr run runs/demo/<run-id> --repo ../workspaces/plugin-mongodb --profile $K --report",
                    "rr next-attempt runs/demo/<run-id> --repo ../workspaces/plugin-mongodb --profile $K "
                    "--strategy bm25 --sources evidence/sources",
                    "rr approve runs/demo/<run-id> --by \"<name>\" --attempt 2 --confirm <first 16 of the new digest>",
                    "rr run runs/demo/<run-id> --repo ../workspaces/plugin-mongodb --profile $K --report",
                    "rr trace runs/demo/<run-id>"],
                "sie_requests": {"with --strategy bm25": 0,
                                 "with --strategy sie": "1 at planning (123 tests; the recorded request was charged "
                                                        f"{(sie.get('usage') or {}).get('credits_charged')} credits) "
                                                        "and 0 for next-attempt with --strategy bm25"}},
        }
    return out


def sie_rerank(plan: dict, step: dict, bm25_scope: str, tried: set, remaining: list, query: str, chars: int) -> dict:
    """The SIE rerank of the same recovery step, read from its committed measurement when that was made for exactly
    this request (the recovery query, the pool and the excluded test); otherwise "not measured" with the request."""
    estimated = round(estimate_credits(query, remaining), 1)
    path = ROOT / MEASURED
    if not path.exists():
        return {"status": "not measured",
                "why": "the recorded SIE ranking was made for the claim alone; a rerank of the 122 untried tests for "
                       "the claim plus the missing condition was never requested",
                "command": f"rr next-attempt <copy of {RUN}> --repo ../workspaces/plugin-mongodb --profile {K} "
                           "--strategy sie --max-credits 300",
                "requests": 1, "items": len(remaining), "input_chars": chars, "estimated_credits": estimated}
    m = json.loads(path.read_text(encoding="utf-8"))
    r, sie_step = m["ranking"], m["steps"][-1]
    same_request = (r["query_fingerprint"] == step["query_digest"] and r["pool_fingerprint"] == plan["pool_fingerprint"]
                    and set(r["excluded"]) == tried and len(r["entries"]) == len(remaining))
    if not same_request:
        raise SystemExit(f"{MEASURED} was not made for this recovery request (query, pool or excluded tests differ)")
    entries = sorted(r["entries"], key=lambda e: e["rank"])
    usage = r.get("usage") or {}
    return {
        "status": "measured", "source": MEASURED, "request_id": r["request_id"], "model": r["model"],
        "items": len(entries), "input_chars": chars, "estimated_credits": estimated,
        "credits_charged": usage.get("credits_charged"), "input_tokens": usage.get("input_tokens"),
        "chosen": sie_step["chosen"].removeprefix("junit:"), "chosen_raw_score": entries[0]["score"],
        "score_scale": SIE_SCALE,
        "top": [{"rank": e["rank"] + 1, "candidate": e["candidate_id"].removeprefix("junit:"), "raw_score": e["score"]}
                for e in entries[:5]],
        "same_choice_as_bm25": sie_step["chosen"] == step["chosen"],
        "scope_digest": sie_step["scope_digest"], "same_scope_digest_as_bm25": sie_step["scope_digest"] == bm25_scope,
        "first_try": {"status": m["steps"][0]["status"], "max_credits": m["steps"][0]["limits"]["max_credits"],
                      "reason": m["steps"][0]["reason"]},
        "note": "measured on a copy of the recorded run; nothing was executed. Here the reranker and BM25 choose the "
                "same next test, so the rerank cost credits without changing the choice."}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed file differs from a fresh run")
    args = ap.parse_args(argv)
    if not (REPO / ".git").exists():
        print(f"needs the local clone {REPO} (read with git only)")
        return 2
    text = json.dumps(build(), indent=1) + "\n"
    path = ROOT / OUT
    if args.check:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            print(f"{OUT} differs from a fresh reconstruction; run python benchmarks/recovery_reconstruction.py")
            return 1
        print(f"{OUT} matches a fresh reconstruction")
        return 0
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
