"""Evaluation harness (kept outside the product package so the agent never sees labels).

    python benchmarks/evaluate.py rank    --work ..          # rank every frozen query with every strategy
    python benchmarks/evaluate.py metrics                     # recompute metrics from exported evidence

``rank`` writes benchmarks/results/ranking.{json,csv}. ``metrics`` reads benchmarks/runs.json and the
exported run records under evidence/, and writes benchmarks/results/{evaluation.csv,metrics.json}.
Every number printed in the README is recomputed from these files by tests/unit/test_benchmarks.py.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from regression_replay.agent import discover, load_claim  # noqa: E402
from regression_replay.gitrepo import Repo  # noqa: E402
from regression_replay.models import CandidatePool  # noqa: E402
from regression_replay.profile import load_profile  # noqa: E402
from regression_replay.ranking import DEFAULT_MODEL, RankingError, SieClient, rank  # noqa: E402

RESULTS = ROOT / "benchmarks" / "results"
STRATEGIES = ("changed_first", "bm25", "sie")
EVAL_COLUMNS = ["case_id", "query_id", "repository", "source_url", "baseline_sha", "candidate_sha", "mode", "role",
                "query_fingerprint", "candidate_pool_size", "candidate_pool_hash", "ranking_strategy", "model",
                "selected_test", "expected_test", "selection_hit", "baseline_result", "candidate_result", "failure_match",
                "verdict", "ranking_time_ms", "execution_time_ms", "total_time_ms", "attempt_number", "control",
                "infrastructure_failure", "evidence_path", "run_id"]


def load_json(path: Path):
    return json.loads(path.read_text())


def labels() -> dict:
    return load_json(ROOT / "benchmarks" / "labels.json")


def cases() -> list[dict]:
    return load_json(ROOT / "benchmarks" / "cases.json")["cases"]


# ------------------------------------------------------------------ ranking comparison
def pool_for(case: dict, work: Path, cache: Path) -> CandidatePool:
    cache.mkdir(parents=True, exist_ok=True)
    cached = cache / f"{case['id']}.json"
    if cached.exists():
        return CandidatePool.model_validate_json(cached.read_text())
    profile = load_profile(ROOT / case["profile"])
    repo = Repo(work / case["repo"])
    pool = discover(repo, profile, repo.resolve(case["baseline"]), repo.resolve(case["candidate"]), None,
                    Path(tempfile.mkdtemp(prefix="rr-eval-")))
    cached.write_text(pool.model_dump_json(indent=2))
    return pool


def cmd_rank(args) -> int:
    lab = labels()
    client = SieClient()
    rows = []
    for case in cases():
        if case["role"] == "holdout" and not args.include_holdout:
            continue
        pool = pool_for(case, Path(args.work).resolve(), RESULTS / "pools")
        by_id = {c.id: c for c in pool.candidates}
        for query in case["queries"]:
            claim = load_claim(ROOT / query["claim"])
            accepted = lab[query["id"]]["acceptable"]
            if not isinstance(accepted, list):
                print(f"skip {query['id']}: label not frozen", file=sys.stderr)
                continue
            for strategy in STRATEGIES:
                row = {"case_id": case["id"], "query_id": query["id"], "role": case["role"], "strategy": strategy,
                       "candidate_pool_size": len(pool.candidates), "candidate_pool_hash": pool.fingerprint()[:16],
                       "query_fingerprint": claim.fingerprint()[:16], "accepted": accepted,
                       "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
                try:
                    ranking = rank(strategy, claim.query_text(), pool, client, args.model)
                except RankingError as exc:
                    rows.append({**row, "status": "not measured", "reason": str(exc)})
                    continue
                order = [by_id[e.candidate_id].selector for e in ranking.entries]
                label_rank = min((order.index(a) + 1 for a in accepted if a in order), default=None)
                rows.append({**row, "status": "measured", "model": ranking.model, "top1": order[0],
                             "top1_hit": order[0] in accepted, "label_rank": label_rank,
                             "top3": order[:3], "latency_ms": ranking.latency_ms, "usage": ranking.usage,
                             "eligible": len(pool.candidates) > 1})
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / "ranking.json"
    previous = load_json(out) if out.exists() and args.append else {"runs": []}
    previous["runs"].append({"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows": rows})
    out.write_text(json.dumps(previous, indent=2))
    with (RESULTS / "ranking.csv").open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["query_id", "role", "strategy", "status", "model", "pool", "top1", "top1_hit", "label_rank", "latency_ms"])
        for r in rows:
            writer.writerow([r["query_id"], r["role"], r["strategy"], r["status"], r.get("model", ""), r["candidate_pool_size"],
                             r.get("top1", ""), r.get("top1_hit", ""), r.get("label_rank", ""), r.get("latency_ms", "")])
    for r in rows:
        print(f"{r['query_id']:28} {r['strategy']:14} {r['status']:12} hit={r.get('top1_hit')} rank={r.get('label_rank')} "
              f"{r.get('top1', r.get('reason', ''))}")
    return 0


def _hits(measured: list[dict]) -> dict:
    return {"status": "measured", "hits": sum(1 for r in measured if r["top1_hit"]), "queries": len(measured),
            "median_latency_ms": round(statistics.median(r["latency_ms"] for r in measured), 3),
            "label_ranks": {r["query_id"]: r["label_rank"] for r in measured}}


def selection_summary(rows: list[dict]) -> dict:
    """Headline numbers use main cases only. Development cases (code was changed after seeing them) and the
    holdout are reported separately under ``by_role`` and never mixed into the headline."""
    out = {}
    for strategy in STRATEGIES:
        mine = [r for r in rows if r["strategy"] == strategy]
        ok = [r for r in mine if r["status"] == "measured" and r.get("eligible")]
        by_role = {role: _hits([r for r in ok if r["role"] == role])
                   for role in ("development", "holdout") if any(r["role"] == role for r in ok)}
        main = [r for r in ok if r["role"] == "main"]
        if not main:
            reasons = sorted({r.get("reason", "no eligible queries") for r in mine}) or ["no eligible queries"]
            out[strategy] = {"status": "not measured", "reason": "; ".join(reasons), "by_role": by_role}
            continue
        out[strategy] = {**_hits(main), "by_role": by_role}
    return out


# ------------------------------------------------------------------ execution metrics
def evidence_rows(entry: dict) -> list[dict]:
    run_dir = ROOT / "evidence" / entry["run_id"]
    plan = load_json(run_dir / "plan.json")
    lab = labels().get(entry["query_id"], {})
    # A registry entry may narrow the role (e.g. "post-freeze" for a later run of the spent holdout).
    role = entry.get("role") or next(c["role"] for c in cases() if c["id"] == entry["query_id"].split("/")[0])
    accepted = lab.get("acceptable", []) if isinstance(lab.get("acceptable"), list) else []
    controls = lab.get("controls", [])
    rankings = {r["strategy"]: r for r in plan.get("rankings", []) if not r.get("excluded")}
    rows = []
    for path in sorted(run_dir.glob("attempt-*/attempt.json")):
        record = load_json(path)
        att, dec, runs = record["attempt"], record["decision"], record["runs"]
        base = [r for r in runs if r["side"] == "baseline"]
        cand = [r for r in runs if r["side"] == "candidate"]
        strategy = entry.get("strategy") if att["attempt"] == 1 else plan["primary_strategy"] + " (retry)"
        ranking = rankings.get(plan["primary_strategy"]) if att["attempt"] > 1 else rankings.get(entry.get("strategy", ""))
        retry_rank = [r for r in plan.get("rankings", []) if r.get("excluded")]
        ranking_ms = (retry_rank[att["attempt"] - 2]["latency_ms"] if att["attempt"] > 1 and len(retry_rank) >= att["attempt"] - 1
                      else (ranking or {}).get("latency_ms", ""))
        exec_s = sum(r["duration_s"] for r in runs)
        infra = any(any(p.startswith("infrastructure") for p in r["problems"]) for r in runs)
        rows.append({
            "case_id": entry["query_id"].split("/")[0], "query_id": entry["query_id"], "repository": plan["repository"],
            "source_url": plan["claim"]["source_url"], "baseline_sha": plan["baseline"], "candidate_sha": plan["candidate"],
            "mode": entry["mode"], "role": role, "query_fingerprint": plan["claim_fingerprint"][:16],
            "candidate_pool_size": plan["candidate_count"], "candidate_pool_hash": plan["pool_fingerprint"][:16],
            "ranking_strategy": "reviewer" if att["guided"] else strategy,
            "model": (ranking or {}).get("model", "") if not att["guided"] else "",
            "selected_test": att["selector"], "expected_test": " | ".join(accepted),
            "selection_hit": att["selector"] in accepted,
            "baseline_result": "/".join(r["status"] for r in base), "candidate_result": "/".join(r["status"] for r in cand),
            "failure_match": "/".join(str(r["failure_match"]) for r in base),
            "verdict": dec["verdict"], "ranking_time_ms": ranking_ms, "execution_time_ms": round(exec_s * 1000),
            "total_time_ms": "", "attempt_number": att["attempt"], "control": att["selector"] in controls,
            "infrastructure_failure": infra, "evidence_path": f"evidence/{entry['run_id']}/attempt-{att['attempt']}",
            "run_id": entry["run_id"]})
    events = [json.loads(x) for x in (run_dir / "events.jsonl").read_text().splitlines()]
    approved = [e for e in events if e["state"] == "APPROVED"]
    verified = [e for e in events if e["state"] == "VERIFYING" and e.get("detail") == "VERIFIED"]
    if approved and verified and rows and rows[-1]["verdict"] == "VERIFIED":
        start = datetime.fromisoformat(events[0]["timestamp"])
        end = datetime.fromisoformat(verified[-1]["timestamp"])
        rows[-1]["total_time_ms"] = round((end - start).total_seconds() * 1000)
        rows[-1]["total_time_note"] = "wall clock from RECEIVED to the VERIFIED decision, including time waiting for human approval"
    return rows


def compute_metrics(rows: list[dict], ranking_rows: list[dict]) -> dict:
    # Every blind first attempt counts, including one whose selected test is a labelled control:
    # picking a control is a selection miss and must stay in the denominator.
    first = [r for r in rows if r["attempt_number"] == 1 and r["mode"] == "blind" and r.get("role", "main") == "main"]
    controls = [r for r in rows if r["control"]]
    # Rescue is measured per run: a first attempt that passed on both revisions, followed by an executed alternative.
    # A proposed alternative that was never approved or run is reported separately, not counted as a failure.
    by_run: dict[str, dict[int, dict]] = {}
    for r in rows:
        by_run.setdefault(r["run_id"], {})[r["attempt_number"]] = r
    pass_pass = [a for a in by_run.values() if 1 in a and a[1]["verdict"] == "NOT_DEMONSTRATED"]
    executed = [a for a in pass_pass if 2 in a]
    rescued = [a for a in executed if a[2]["verdict"] == "VERIFIED"]
    proofs = [r for r in rows if r["verdict"] == "VERIFIED"]
    exec_times = [r["execution_time_ms"] / 1000 for r in proofs]

    def ratio(n, d, why):
        return {"count": n, "of": d, "rate": round(n / d, 3)} if d else {"status": "not measured", "reason": why}

    by_strategy = {}
    for strategy in sorted({r["ranking_strategy"] for r in first}):
        mine = [r for r in first if r["ranking_strategy"] == strategy]
        by_strategy[strategy] = ratio(sum(r["verdict"] == "VERIFIED" for r in mine), len(mine), "no blind runs")
    return {
        "selection_top1": selection_summary(ranking_rows),
        "first_attempt_verified_by_strategy": by_strategy,
        "alternative_rescue": ratio(len(rescued), len(executed), "no proposed alternative was executed"),
        "alternatives_proposed_not_executed": len(pass_pass) - len(executed),
        "false_verification_on_controls": ratio(sum(r["verdict"] == "VERIFIED" for r in controls), len(controls),
                                                "no control was executed"),
        "blind_first_attempts_outside_headline": [
            {k: r[k] for k in ("query_id", "role", "ranking_strategy", "selected_test", "verdict")}
            for r in rows if r["attempt_number"] == 1 and r["mode"] == "blind" and r.get("role", "main") != "main"],
        "verified_proofs": len(proofs),
        "median_execution_seconds_per_proof": round(statistics.median(exec_times), 1) if exec_times else "not measured",
        "infrastructure_failures": {"attempts_with_failure": sum(r["infrastructure_failure"] for r in rows), "attempts": len(rows)},
        "distinct_prs_with_verified_evidence": sorted({r["case_id"] for r in proofs}),
        "repositories": sorted({r["repository"] for r in rows}),
    }


def cmd_metrics(args) -> int:
    registry = load_json(ROOT / "benchmarks" / "runs.json")["runs"]
    rows = [row for entry in registry for row in evidence_rows(entry)]
    ranking_path = RESULTS / "ranking.json"
    ranking_rows = load_json(ranking_path)["runs"][-1]["rows"] if ranking_path.exists() else []
    metrics = compute_metrics(rows, ranking_rows)
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "evaluation.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=EVAL_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    (RESULTS / "evaluation.json").write_text(json.dumps(rows, indent=2))
    (RESULTS / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))
    return 0


# ------------------------------------------------------------------ README results block
START, END = "<!-- results:start (generated by benchmarks/evaluate.py readme) -->", "<!-- results:end -->"


def _short(selector: str) -> str:
    return selector.split("::")[-1] if "::" in selector else selector.rsplit(".", 1)[-1]


def _frac(v: dict) -> str:
    return f"{v['count']} of {v['of']}" if "count" in v else v["status"]


def results_markdown(metrics: dict, rows: list[dict]) -> str:
    out = [START, "", "| Case | Role | First test chosen by | Attempt | Test | Baseline | Candidate | Verdict |",
           "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        chooser = "operator (guided)" if r["ranking_strategy"] == "reviewer" else r["ranking_strategy"]
        out.append(f"| {r['query_id']} | {r['role']} | {chooser} | {r['attempt_number']} | `{_short(r['selected_test'])}`"
                   f" | {r['baseline_result']} | {r['candidate_result']} | **{r['verdict']}** |")
    sel = metrics["selection_top1"]
    out += ["", "Top-1 selection on identical candidate pools (labels in `benchmarks/labels.json`):", "",
            "| Strategy | Main cases | Development (#354) | Holdout (#479) |", "| --- | --- | --- | --- |"]
    for strategy in STRATEGIES:
        s = sel.get(strategy, {})
        roles = s.get("by_role", {})
        main = f"{s['hits']} of {s['queries']}" if s.get("status") == "measured" else "not measured"
        cells = [f"{roles[k]['hits']} of {roles[k]['queries']}" if k in roles else "not measured"
                 for k in ("development", "holdout")]
        out.append(f"| {strategy} | {main} | {cells[0]} | {cells[1]} |")
    first = metrics["first_attempt_verified_by_strategy"]
    infra = metrics["infrastructure_failures"]
    out += ["",
            f"- Verified proofs: **{metrics['verified_proofs']}**, covering {len(metrics['distinct_prs_with_verified_evidence'])} PRs"
            f" in {len(metrics['repositories'])} repositories.",
            f"- False verifications on control tests: **{_frac(metrics['false_verification_on_controls'])}**.",
            f"- Alternatives that verified after a pass/pass first attempt: {_frac(metrics['alternative_rescue'])}"
            f" ({metrics['alternatives_proposed_not_executed']} proposed alternative not executed).",
            "- Blind first attempts on main cases, verified: "
            + ", ".join(f"{k} {_frac(v)}" for k, v in sorted(first.items())) + ".",
            f"- Median execution time per proof (all repeats, both revisions): {metrics['median_execution_seconds_per_proof']} s.",
            f"- Attempts with an infrastructure failure: {infra['attempts_with_failure']} of {infra['attempts']}.",
            "", END]
    return "\n".join(out)


def cmd_readme(args) -> int:
    metrics = load_json(RESULTS / "metrics.json")
    rows = load_json(RESULTS / "evaluation.json")
    block = results_markdown(metrics, rows)
    readme = ROOT / "README.md"
    text = readme.read_text()
    if START not in text or END not in text:
        print(block)
        return 0
    head, rest = text.split(START, 1)
    readme.write_text(head + block + rest.split(END, 1)[1])
    print("README results block updated")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rank")
    p.add_argument("--work", default="..", help="directory containing the workspaces/ clones")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--include-holdout", action="store_true")
    p.add_argument("--append", action="store_true")
    p.set_defaults(func=cmd_rank)
    p = sub.add_parser("metrics")
    p.set_defaults(func=cmd_metrics)
    p = sub.add_parser("readme")
    p.set_defaults(func=cmd_readme)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
