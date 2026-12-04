"""Metric arithmetic of the evaluation harness on synthetic rows (product checks, not results)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evaluate", ROOT / "benchmarks" / "evaluate.py")
evaluate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluate)


def row(**kw):
    base = dict(run_id="r1", case_id="c", query_id="c/q", repository="r", mode="blind", ranking_strategy="bm25", attempt_number=1,
                verdict="VERIFIED", control=False, infrastructure_failure=False, execution_time_ms=60000, role="main",
                selected_test="t::a", baseline_sha="b" * 40, candidate_sha="c" * 40, test_file_sha256="f" * 64)
    base.update(kw)
    return base


def test_rates_report_counts_and_denominators():
    rows = [row(), row(run_id="r2", case_id="d", verdict="UNVERIFIED"),
            row(run_id="r3", mode="guided", verdict="NOT_DEMONSTRATED", control=True),
            row(run_id="r3", mode="guided", attempt_number=2, verdict="VERIFIED"),
            row(run_id="r4", mode="guided", verdict="NOT_DEMONSTRATED", control=True)]
    m = evaluate.compute_metrics(rows, [])
    assert m["first_attempt_verified_by_strategy"]["bm25"] == {"count": 1, "of": 2, "rate": 0.5}
    assert m["alternative_rescue"] == {"count": 1, "of": 1, "rate": 1.0}
    assert m["alternatives_proposed_not_executed"] == 1
    assert m["false_verification_on_controls"] == {"count": 0, "of": 2, "rate": 0.0}
    assert m["verified_executions"]["all"] == 2


def test_missing_denominators_are_not_reported_as_zero():
    m = evaluate.compute_metrics([], [])
    assert m["alternative_rescue"]["status"] == "not measured"
    assert m["false_verification_on_controls"]["status"] == "not measured"
    assert m["median_execution_seconds_per_verified_run"] == "not measured"


def test_unavailable_sie_is_not_counted_as_a_selection():
    rows = [{"strategy": "sie", "status": "not measured", "reason": "SIE_API_KEY is not set", "role": "main"},
            {"strategy": "bm25", "status": "measured", "eligible": True, "role": "main", "top1_hit": True,
             "latency_ms": 1.0, "query_id": "q", "label_rank": 1},
            {"strategy": "bm25", "status": "measured", "eligible": True, "role": "holdout", "top1_hit": False,
             "latency_ms": 1.0, "query_id": "h", "label_rank": 3}]
    summary = evaluate.selection_summary(rows)
    assert summary["sie"]["status"] == "not measured"
    assert summary["bm25"]["hits"] == 1 and summary["bm25"]["queries"] == 1


def test_blind_choice_of_a_control_stays_in_the_denominator():
    rows = [row(), row(run_id="r2", case_id="d", control=True, verdict="NOT_DEMONSTRATED", selected_test="t::control")]
    m = evaluate.compute_metrics(rows, [])
    assert m["first_attempt_verified_by_strategy"]["bm25"] == {"count": 1, "of": 2, "rate": 0.5}
    assert m["false_verification_on_controls"] == {"count": 0, "of": 1, "rate": 0.0}


def test_post_freeze_reproductions_stay_out_of_the_headline():
    rows = [row(role="holdout"), row(run_id="r2", role="post-freeze"), row(run_id="r3", case_id="d", query_id="d/q")]
    m = evaluate.compute_metrics(rows, [])
    assert m["verified_executions"] == {"all": 3, "excluding_post_freeze": 2, "post_freeze_reproductions": 1,
                                        "by_role": {"holdout": 1, "main": 1, "post-freeze": 1}}
    assert m["distinct_fixes_verified"] == ["c", "d"]


def test_repeated_control_attempts_are_one_distinct_control_test():
    control = dict(control=True, verdict="UNVERIFIED", selected_test="t::sibling")
    rows = [row(run_id="r1", **control), row(run_id="r2", ranking_strategy="sie", **control),
            row(run_id="r3", control=True, verdict="NOT_DEMONSTRATED", selected_test="t::other")]
    m = evaluate.compute_metrics(rows, [])
    assert m["control_attempts"] == 3 and m["distinct_control_tests"] == 2
    assert m["false_verification_on_distinct_control_tests"] == {"count": 0, "of": 2, "rate": 0.0}


def test_sie_and_bm25_agreement_counts_queries_and_prs():
    rows = [{"query_id": q, "strategy": s, "status": "measured", "top1": top} for q, s, top in
            [("a/1", "sie", "x"), ("a/1", "bm25", "x"), ("a/2", "sie", "y"), ("a/2", "bm25", "z"), ("b/1", "sie", "w"),
             ("b/1", "bm25", "w"), ("c/1", "bm25", "v")]]
    assert evaluate.top1_agreement(rows) == {"strategies": ["sie", "bm25"], "same_top1": 2, "queries": 3, "prs": 2}
