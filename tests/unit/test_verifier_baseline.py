"""The evaluation-only red-to-green baseline, the verifier comparison and SIE cost accounting."""
import importlib.util
import json
from pathlib import Path

from regression_replay.models import Claim, ExpectedFailure, SideRun
from regression_replay.verify import decide

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evaluate", ROOT / "benchmarks" / "evaluate.py")
evaluate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluate)
REGISTRY = json.loads((ROOT / "benchmarks" / "runs.json").read_text(encoding="utf-8"))["runs"]


def run(side, repeat, status, match=None, problems=(), **kw):
    base = dict(side=side, repeat=repeat, revision="b" * 40 if side == "baseline" else "c" * 40, selector="T.t",
                test_file="T.java", test_file_sha256="f" * 64, overlay_digest=None, started_at="2026-12-04T00:00:00+00:00",
                finished_at="2026-12-04T00:01:00+00:00", duration_s=60.0, exit_code=1 if status == "failed" else 0,
                timed_out=False, container_image="img", status=status, failure_match=match,
                failure_match_reason=None if match is None else ("claimed reason" if match else "a different assertion"),
                problems=list(problems))
    base.update(kw)
    return SideRun.model_validate(base)


CLAIM = Claim.model_validate({
    "repository": "x/y", "source_url": "https://example.invalid/1", "issue_title": "t", "reported_symptom": "s",
    "triggering_input": "i", "expected_behavior": "e", "affected_component": "c", "observable_assertion": "o",
    "expected_failure": ExpectedFailure(observable="assertion_mismatch", assertion_terms=["$date"]).model_dump()})


def test_red_to_green_accepts_a_failure_for_another_reason_but_regression_replay_does_not():
    runs = [run("baseline", 1, "failed", False), run("candidate", 1, "passed"),
            run("baseline", 2, "failed", False), run("candidate", 2, "passed")]
    assert evaluate.red_to_green(runs) == "VERIFIED"
    assert decide(CLAIM, runs).verdict == "UNVERIFIED"


def test_red_to_green_keeps_validity_identity_and_consistency_checks():
    ok = [run("baseline", 1, "failed", True), run("candidate", 1, "passed")]
    assert evaluate.red_to_green(ok) == "VERIFIED"
    assert evaluate.red_to_green([run("baseline", 1, "failed", True, problems=["stale result"]), run("candidate", 1, "passed")]) == "UNVERIFIED"
    assert evaluate.red_to_green([run("baseline", 1, "failed", True), run("candidate", 1, "passed", selector="T.other")]) == "UNVERIFIED"
    assert evaluate.red_to_green([run("baseline", 1, "failed", True), run("baseline", 2, "passed"),
                                  run("candidate", 1, "passed")]) == "UNVERIFIED"
    assert evaluate.red_to_green([run("baseline", 1, "passed"), run("candidate", 1, "passed")]) == "NOT_DEMONSTRATED"
    assert evaluate.red_to_green([run("baseline", 1, "failed", True), run("candidate", 1, "failed", True)]) == "NOT_VERIFIED"


def test_comparison_on_recorded_evidence_only_differs_where_the_symptom_did_not_match():
    rows = [r for entry in REGISTRY for r in evaluate.evidence_rows(entry)]
    comparison = evaluate.compare_verifiers(rows)
    for r in rows:
        record = json.loads((ROOT / r["evidence_path"] / "attempt.json").read_text(encoding="utf-8"))
        base = [x for x in record["runs"] if x["side"] == "baseline"]
        mismatch = all(x["status"] == "failed" and x["failure_match"] is False for x in base)
        assert (r["verdict"] != r["red_to_green_verdict"]) == (mismatch and r["red_to_green_verdict"] == "VERIFIED")
    # Regression Replay never verifies more than the plain check on the same runs, and never loses an acceptable test.
    a = comparison["attempt_level"]
    assert a["regression_replay"]["verified"] <= a["red_to_green"]["verified"]
    assert a["regression_replay"]["verified_on_acceptable_tests"] == a["red_to_green"]["verified_on_acceptable_tests"]
    d = comparison["distinct_level"]
    assert d["examples"] == len({evaluate.distinct_key(r) for r in rows}) < len(rows)
    assert d["red_to_green"]["false_verifications_on_controls"]["of"] <= a["red_to_green"]["false_verifications_on_controls"]["of"]


def test_committed_comparison_files_are_current():
    rows = [r for entry in REGISTRY for r in evaluate.evidence_rows(entry)]
    comparison = evaluate.compare_verifiers(rows)
    assert json.loads((ROOT / "benchmarks" / "results" / "verifier_comparison.json").read_text(encoding="utf-8")) == comparison
    assert (ROOT / "benchmarks" / "results" / "verifier_comparison.md").read_text(encoding="utf-8") == evaluate.verifier_markdown(comparison) + "\n"


def test_sie_costs_count_each_recorded_response_once():
    ranking_doc = json.loads((ROOT / "benchmarks" / "results" / "ranking.json").read_text(encoding="utf-8"))
    costs = evaluate.sie_costs(REGISTRY, ranking_doc)
    # The same SIE response is repeated in plan.json and report.json; it must equal the rankings.json copy.
    for entry in REGISTRY:
        bundle = ROOT / "evidence" / entry["run_id"]
        from_rankings = [r for r in json.loads((bundle / "rankings.json").read_text(encoding="utf-8")) if r["strategy"] == "sie"]
        from_plan = [r for r in json.loads((bundle / "plan.json").read_text(encoding="utf-8"))["rankings"] if r["strategy"] == "sie"]
        assert from_rankings == from_plan
    replay_runs = {e["run_id"] for e in REGISTRY if any(
        r["strategy"] == "sie" for r in json.loads((ROOT / "evidence" / e["run_id"] / "rankings.json").read_text(encoding="utf-8")))}
    assert set(costs["replay_plan_rankings"]["by_run"]) == replay_runs
    assert costs["replay_plan_rankings"]["credits"] == sum(costs["replay_plan_rankings"]["by_run"].values())
    assert costs["documented_total_credits"] == costs["benchmark_rankings"]["credits"] + costs["replay_plan_rankings"]["credits"]
    measured = [r for run in ranking_doc["runs"] for r in run["rows"] if r["strategy"] == "sie" and r["status"] == "measured"]
    assert costs["benchmark_rankings"]["calls"] == len(measured)
    metrics = json.loads((ROOT / "benchmarks" / "results" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["sie_costs"] == costs
