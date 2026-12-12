"""Evaluation harness (kept outside the product package so the agent never sees labels).

    python benchmarks/evaluate.py rank    --work ..          # rank every frozen query with every strategy
    python benchmarks/evaluate.py metrics                     # recompute metrics from exported evidence
    python benchmarks/evaluate.py verifiers                   # Regression Replay vs a plain red-to-green check
    python benchmarks/evaluate.py reports                     # re-render derived reports in evidence/
    python benchmarks/evaluate.py readme                      # regenerate the README results block
    python benchmarks/evaluate.py index                       # regenerate evidence/index.html

``rank`` writes benchmarks/results/ranking.{json,csv}. ``metrics`` reads benchmarks/runs.json and the
exported run records under evidence/, and writes benchmarks/results/{evaluation.csv,metrics.json}.
Every number printed in the README is checked against these files by tests/unit/test_readme_numbers.py.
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
from regression_replay.models import CandidatePool, Claim, SideRun  # noqa: E402
from regression_replay.profile import load_profile  # noqa: E402
from regression_replay.ranking import DEFAULT_MODEL, RankingError, SieClient, rank  # noqa: E402
from regression_replay import rules_v1  # noqa: E402  (the rules every recorded verdict was produced with)
from regression_replay.verify import _identity_problems  # noqa: E402

RESULTS = ROOT / "benchmarks" / "results"
STRATEGIES = ("changed_first", "bm25", "sie")
EVAL_COLUMNS = ["case_id", "query_id", "repository", "source_url", "baseline_sha", "candidate_sha", "mode", "role",
                "query_fingerprint", "candidate_pool_size", "candidate_pool_hash", "ranking_strategy", "model",
                "selected_test", "expected_test", "selection_hit", "baseline_result", "candidate_result", "failure_match",
                "verdict", "ranking_time_ms", "execution_time_ms", "total_time_ms", "attempt_number", "control",
                "infrastructure_failure", "red_to_green_verdict", "test_file_sha256", "evidence_path", "run_id"]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def labels() -> dict:
    return load_json(ROOT / "benchmarks" / "labels.json")


def cases() -> list[dict]:
    return load_json(ROOT / "benchmarks" / "cases.json")["cases"]


# ------------------------------------------------------------------ ranking comparison
def pool_for(case: dict, work: Path, cache: Path) -> CandidatePool:
    cache.mkdir(parents=True, exist_ok=True)
    cached = cache / f"{case['id']}.json"
    if cached.exists():
        return CandidatePool.model_validate_json(cached.read_text(encoding="utf-8"))
    profile = load_profile(ROOT / case["profile"])
    repo = Repo(work / case["repo"])
    pool = discover(repo, profile, repo.resolve(case["baseline"]), repo.resolve(case["candidate"]), None,
                    Path(tempfile.mkdtemp(prefix="rr-eval-")))
    cached.write_text(pool.model_dump_json(indent=2), encoding="utf-8", newline="\n")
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
    out.write_text(json.dumps(previous, indent=2), encoding="utf-8", newline="\n")
    with (RESULTS / "ranking.csv").open("w", newline="", encoding="utf-8") as fh:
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
            "prs": len({r["query_id"].split("/")[0] for r in measured}),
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


# ------------------------------------------------------------------ verification baseline (evaluation only)
def red_to_green(runs: list[SideRun]) -> str:
    """Baseline A: a plain red-to-green check, kept here and never used by the product.

    It applies the same identity, validity and repeat-consistency checks as ``verify.decide`` and then accepts any
    attempt whose baseline repeats all failed and whose candidate repeats all passed. Unlike Regression Replay it
    ignores whether the baseline failure matches the reported symptom; that is the only difference."""
    if _identity_problems(runs):
        return "UNVERIFIED"
    outcome = {}
    for side in ("baseline", "candidate"):
        mine = [r for r in runs if r.side == side]
        statuses = {r.status for r in mine}
        if not mine or any(r.problems for r in mine) or len(statuses) != 1:
            return "UNVERIFIED"
        outcome[side] = statuses.pop()
    if outcome == {"baseline": "failed", "candidate": "passed"}:
        return "VERIFIED"
    if outcome == {"baseline": "passed", "candidate": "passed"}:
        return "NOT_DEMONSTRATED"
    return "NOT_VERIFIED"


def distinct_key(row: dict) -> tuple:
    """Deduplication rule: one example per claim (query) and identical executed test, meaning the same selector,
    revisions and test file content. Repeated executions of that test are one example, not several."""
    return (row["query_id"], row["selected_test"], row["baseline_sha"], row["candidate_sha"], row["test_file_sha256"])


def compare_verifiers(rows: list[dict]) -> dict:
    def side(rows_, verdict_key):
        controls = [r for r in rows_ if r["control"]]
        accepted = [r for r in rows_ if r["selection_hit"]]
        return {"verified": sum(r[verdict_key] == "VERIFIED" for r in rows_),
                "false_verifications_on_controls": {"count": sum(r[verdict_key] == "VERIFIED" for r in controls), "of": len(controls)},
                "verified_on_acceptable_tests": {"count": sum(r[verdict_key] == "VERIFIED" for r in accepted), "of": len(accepted)}}

    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault(distinct_key(r), []).append(r)
    distinct = []
    for members in groups.values():
        first = members[0]

        def agreed(key, members=members):
            values = {m[key] for m in members}
            return values.pop() if len(values) == 1 else "MIXED"
        distinct.append({"query_id": first["query_id"], "selected_test": first["selected_test"], "role": first["role"],
                         "control": first["control"], "selection_hit": first["selection_hit"], "executions": len(members),
                         "verdict": agreed("verdict"), "red_to_green_verdict": agreed("red_to_green_verdict"),
                         "run_ids": sorted({m["run_id"] for m in members})})
    disagreements = [{k: r[k] for k in ("run_id", "attempt_number", "query_id", "selected_test", "verdict", "red_to_green_verdict")}
                     for r in rows if r["verdict"] != r["red_to_green_verdict"]]
    return {"note": "Descriptive comparison on a small set of recorded real executions; not a statistical result.",
            "dedup_rule": "one distinct example per (claim query, selector, baseline SHA, candidate SHA, test file SHA-256)",
            "attempt_level": {"attempts": len(rows), "regression_replay": side(rows, "verdict"),
                              "red_to_green": side(rows, "red_to_green_verdict")},
            "distinct_level": {"examples": len(distinct), "regression_replay": side(distinct, "verdict"),
                               "red_to_green": side(distinct, "red_to_green_verdict"), "examples_detail": distinct},
            "disagreements": disagreements}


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
        side_runs = [SideRun.model_validate(r) for r in runs]
        # These are the historical, as-recorded verdicts. They must be exactly what the rules in force at the time
        # (frozen in regression_replay/rules_v1.py) give from the stored records. Re-evaluation under the current rules is a
        # separate artifact (benchmarks/recheck.py -> benchmarks/results/recheck.json) and never overwrites them.
        recomputed = rules_v1.decide(Claim.model_validate(plan["claim"]), side_runs).verdict
        if recomputed != dec["verdict"]:
            raise ValueError(f"{entry['run_id']} attempt {att['attempt']}: stored {dec['verdict']} but recomputed {recomputed}")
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
            "infrastructure_failure": infra, "red_to_green_verdict": red_to_green(side_runs),
            "test_file_sha256": att["test_file_sha256"], "evidence_path": f"evidence/{entry['run_id']}/attempt-{att['attempt']}",
            "run_id": entry["run_id"]})
    events = [json.loads(x) for x in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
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
    headline_proofs = [r for r in proofs if r.get("role") != "post-freeze"]
    distinct_controls = {distinct_key(r) for r in controls}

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
        "false_verification_on_distinct_control_tests": ratio(
            len({distinct_key(r) for r in controls if r["verdict"] == "VERIFIED"}), len(distinct_controls), "no control was executed"),
        "control_attempts": len(controls),
        "distinct_control_tests": len(distinct_controls),
        "verified_executions": {
            "all": len(proofs),
            "excluding_post_freeze": len(headline_proofs),
            "post_freeze_reproductions": len(proofs) - len(headline_proofs),
            "by_role": {role: sum(r.get("role") == role for r in proofs) for role in sorted({r.get("role", "main") for r in proofs})}},
        "distinct_fixes_verified": sorted({r["case_id"] for r in headline_proofs}),
        "distinct_fixes_executed": sorted({r["case_id"] for r in rows}),
        "median_execution_seconds_per_verified_run": {
            repo: round(statistics.median(r["execution_time_ms"] / 1000 for r in headline_proofs if r["repository"] == repo), 1)
            for repo in sorted({r["repository"] for r in headline_proofs})} or "not measured",
        "infrastructure_failures": {"attempts_with_failure": sum(r["infrastructure_failure"] for r in rows), "attempts": len(rows)},
        "repositories": sorted({r["repository"] for r in rows}),
    }


def sie_costs(registry: list[dict], ranking_doc: dict) -> dict:
    """SIE usage from recorded responses only. Each response is counted once: benchmark rankings from
    benchmarks/results/ranking.json keyed by (measured_at, query), replay rankings from each exported run's
    rankings.json keyed by (run, query fingerprint, pool fingerprint, excluded). plan.json and report.json repeat
    the same responses and are not read."""
    bench = {}
    for run in ranking_doc.get("runs", []):
        for r in run["rows"]:
            if r["strategy"] == "sie" and r["status"] == "measured":
                bench[(run["measured_at"], r["query_id"])] = r.get("usage") or {}
    replay = {}
    for entry in registry:
        for r in load_json(ROOT / "evidence" / entry["run_id"] / "rankings.json"):
            if r["strategy"] == "sie":
                replay[(entry["run_id"], r["query_fingerprint"], r["pool_fingerprint"], tuple(r.get("excluded", [])))] = r.get("usage") or {}

    def total(usages, field):
        return sum(int(u.get(field) or 0) for u in usages)
    b, rp = list(bench.values()), list(replay.values())
    return {"benchmark_rankings": {"calls": len(b), "credits": total(b, "credits_charged"), "input_tokens": total(b, "input_tokens")},
            "replay_plan_rankings": {"calls": len(rp), "credits": total(rp, "credits_charged"), "input_tokens": total(rp, "input_tokens"),
                                     "by_run": {k[0]: int(v.get("credits_charged") or 0) for k, v in replay.items()}},
            "documented_total_credits": total(b, "credits_charged") + total(rp, "credits_charged"),
            "note": "credits as reported by SIE in each response; no conversion to money without verified pricing"}


def top1_agreement(ranking_rows: list[dict], a: str = "sie", b: str = "bm25") -> dict:
    tops: dict[str, dict] = {}
    for r in ranking_rows:
        if r["status"] == "measured":
            tops.setdefault(r["query_id"], {})[r["strategy"]] = r["top1"]
    both = [q for q, s in tops.items() if a in s and b in s]
    return {"strategies": [a, b], "same_top1": sum(tops[q][a] == tops[q][b] for q in both), "queries": len(both),
            "prs": len({q.split("/")[0] for q in both})}


def _of(v: dict) -> str:
    return f"{v['count']} of {v['of']}"


def verifier_markdown(c: dict) -> str:
    a, d = c["attempt_level"], c["distinct_level"]
    lines = ["| Measure | Regression Replay | Plain red-to-green |", "| --- | --- | --- |",
             f"| Executed attempts compared | {a['attempts']} | {a['attempts']} |",
             f"| Attempts verified | {a['regression_replay']['verified']} | {a['red_to_green']['verified']} |",
             f"| False verifications on control attempts | **{_of(a['regression_replay']['false_verifications_on_controls'])}** |"
             f" **{_of(a['red_to_green']['false_verifications_on_controls'])}** |",
             f"| Attempts with an acceptable test that verified | {_of(a['regression_replay']['verified_on_acceptable_tests'])} |"
             f" {_of(a['red_to_green']['verified_on_acceptable_tests'])} |",
             f"| Distinct claim-and-test examples | {d['examples']} | {d['examples']} |",
             f"| False verifications on distinct control tests | **{_of(d['regression_replay']['false_verifications_on_controls'])}** |"
             f" **{_of(d['red_to_green']['false_verifications_on_controls'])}** |",
             f"| Distinct acceptable tests that verified | {_of(d['regression_replay']['verified_on_acceptable_tests'])} |"
             f" {_of(d['red_to_green']['verified_on_acceptable_tests'])} |"]
    if c["disagreements"]:
        lines += ["", "Where they disagree: " + "; ".join(
            f"`{x['run_id']}` attempt {x['attempt_number']} ({x['verdict']} vs red-to-green {x['red_to_green_verdict']})"
            for x in c["disagreements"]) + "."]
    lines += ["", f"Deduplication: {c['dedup_rule']}. {c['note']}"]
    return "\n".join(lines)


def cmd_verifiers(args) -> int:
    registry = load_json(ROOT / "benchmarks" / "runs.json")["runs"]
    print(verifier_markdown(compare_verifiers([row for entry in registry for row in evidence_rows(entry)])))
    return 0


def cmd_metrics(args) -> int:
    registry = load_json(ROOT / "benchmarks" / "runs.json")["runs"]
    rows = [row for entry in registry for row in evidence_rows(entry)]
    ranking_path = RESULTS / "ranking.json"
    ranking_rows = load_json(ranking_path)["runs"][-1]["rows"] if ranking_path.exists() else []
    metrics = compute_metrics(rows, ranking_rows)
    metrics["top1_agreement"] = top1_agreement(ranking_rows)
    metrics["sie_costs"] = sie_costs(registry, load_json(ranking_path) if ranking_path.exists() else {})
    RESULTS.mkdir(parents=True, exist_ok=True)
    comparison = compare_verifiers(rows)
    metrics["verifier_comparison"] = {k: v for k, v in comparison.items() if k != "distinct_level"} | {
        "distinct_level": {k: v for k, v in comparison["distinct_level"].items() if k != "examples_detail"}}
    (RESULTS / "verifier_comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8", newline="\n")
    (RESULTS / "verifier_comparison.md").write_text(verifier_markdown(comparison) + "\n", encoding="utf-8", newline="\n")
    with (RESULTS / "evaluation.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=EVAL_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    (RESULTS / "evaluation.json").write_text(json.dumps(rows, indent=2), encoding="utf-8", newline="\n")
    (RESULTS / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(metrics, indent=2))
    return 0


# ------------------------------------------------------------------ README results block
START, END = "<!-- results:start (generated by benchmarks/evaluate.py readme) -->", "<!-- results:end -->"


def _short(selector: str) -> str:
    return selector.split("::")[-1] if "::" in selector else selector.rsplit(".", 1)[-1]


def _frac(v: dict) -> str:
    return f"{v['count']} of {v['of']}" if "count" in v else v["status"]


def results_markdown(metrics: dict, rows: list[dict]) -> str:
    out = [START, "", "**Replays** (each attempt ran 2 fresh containers per revision):", "",
           "| Case | Role | First test chosen by | Attempt | Test | Baseline | Candidate | Verdict | Plain red-to-green |",
           "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        chooser = "operator (guided)" if r["ranking_strategy"] == "reviewer" else r["ranking_strategy"]
        control = " (control)" if r["control"] else ""
        out.append(f"| {r['query_id']} | {r['role']} | {chooser} | {r['attempt_number']} | `{_short(r['selected_test'])}`{control}"
                   f" | {r['baseline_result']} | {r['candidate_result']} | **{r['verdict']}** | {r['red_to_green_verdict']} |")
    vc = metrics["verifier_comparison"]
    comparison = verifier_markdown({**vc, "distinct_level": {**vc["distinct_level"]}})
    out += ["", "**Verification compared with a plain red-to-green check** on the same recorded runs"
            " (`python benchmarks/evaluate.py verifiers`):", "", comparison]
    sel = metrics["selection_top1"]
    main_q = next((s for s in sel.values() if s.get("status") == "measured"), {})
    agree = metrics["top1_agreement"]
    out += ["", f"**Test selection**: top-1 hits on identical candidate pools (labels in `benchmarks/labels.json`). Main cases are"
            f" {main_q.get('queries', 0)} queries from {main_q.get('prs', 0)} PRs; all {agree['queries']} queries cover {agree['prs']} PRs.", "",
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
    ve = metrics["verified_executions"]
    roles = ve["by_role"]
    costs = metrics["sie_costs"]
    medians = metrics["median_execution_seconds_per_verified_run"]
    out += ["",
            f"- Verified executions: **{ve['all']}** in total. {ve['excluding_post_freeze']} excluding post-freeze reproductions"
            f" ({roles.get('main', 0)} main, {roles.get('development', 0)} development, {roles.get('holdout', 0)} holdout),"
            f" plus {ve['post_freeze_reproductions']} post-freeze reproduction. Distinct real fixes verified:"
            f" {len(metrics['distinct_fixes_verified'])} of {len(metrics['distinct_fixes_executed'])}, in {len(metrics['repositories'])} repositories.",
            f"- Controls: {metrics['control_attempts']} control attempts covering {metrics['distinct_control_tests']} distinct control tests;"
            f" Regression Replay falsely verified {_frac(metrics['false_verification_on_controls'])} control attempts"
            f" ({_frac(metrics['false_verification_on_distinct_control_tests'])} distinct control tests).",
            f"- SIE and BM25 chose the same top-ranked test on {agree['same_top1']} of {agree['queries']} queries.",
            f"- SIE credits recorded in responses: {costs['benchmark_rankings']['credits']} for {costs['benchmark_rankings']['calls']}"
            f" benchmark rankings, {costs['replay_plan_rankings']['credits']} for {costs['replay_plan_rankings']['calls']} replay-plan"
            f" rankings, {costs['documented_total_credits']} in total.",
            f"- Alternatives that verified after a pass/pass first attempt: {_frac(metrics['alternative_rescue'])}"
            f" ({metrics['alternatives_proposed_not_executed']} proposed alternative not executed).",
            "- Blind first attempts on main cases, verified: "
            + ", ".join(f"{k} {_frac(v)}" for k, v in sorted(first.items())) + ".",
            "- Median execution time per verified attempt (4 container runs), excluding post-freeze: "
            + ("; ".join(f"{repo} {sec} s" for repo, sec in medians.items()) if isinstance(medians, dict) else str(medians)) + ".",
            f"- Attempts with an infrastructure failure: {infra['attempts_with_failure']} of {infra['attempts']}.",
            "", END]
    return "\n".join(out)


def cmd_readme(args) -> int:
    metrics = load_json(RESULTS / "metrics.json")
    rows = load_json(RESULTS / "evaluation.json")
    block = results_markdown(metrics, rows)
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    if START not in text or END not in text:
        print(block)
        return 0
    head, rest = text.split(START, 1)
    readme.write_text(head + block + rest.split(END, 1)[1], encoding="utf-8", newline="\n")
    print("README results block updated")
    return 0


def cmd_reports(args) -> int:
    """Re-render the derived report.json/.md/.html of every exported bundle. Original evidence is only read."""
    from regression_replay.report import write_reports
    count = 0
    for run in sorted((ROOT / "evidence").iterdir()):
        if run.is_dir() and (run / "events.jsonl").exists():
            write_reports(run, index=False)
            count += 1
    print(f"re-rendered {count} evidence reports")
    return 0


def cmd_index(args) -> int:
    """Write evidence/index.html from metrics.json, the verifier comparison and the exported reports."""
    sys.path.insert(0, str(ROOT / "benchmarks"))
    from evidence_index import build
    out = ROOT / "evidence" / "index.html"
    out.write_text(build(ROOT), encoding="utf-8", newline="\n")
    print(f"wrote {out.relative_to(ROOT)}")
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
    p = sub.add_parser("reports")
    p.set_defaults(func=cmd_reports)
    p = sub.add_parser("verifiers")
    p.set_defaults(func=cmd_verifiers)
    p = sub.add_parser("index")
    p.set_defaults(func=cmd_index)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
