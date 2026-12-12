"""Tests for the evaluation v3 scorer on synthetic run directories (no repository code, no network)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("v3_score", ROOT / "benchmarks" / "v3" / "score.py")
score = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(score)

V = "VERIFIED"


def stamp(seconds: int) -> str:
    minutes, sec = divmod(seconds, 60)
    return f"2026-12-12T10:{minutes:02d}:{sec:02d}.000+00:00"


LABELS = {
    "pos-1": {"kind": "positive", "uncertainty": "low",
              "expected": {"strict": [V], "lenient": [V]},
              "acceptable": [{"node_id": "tests/test_a.py::test_good", "input_match": "literal"}],
              "alternatives": [{"node_id": "tests/test_a.py::TestB::test_good", "input_match": "equivalent"}],
              "same_class": [], "distractors": [{"node_id": "tests/test_a.py::test_other"}]},
    "pos-2": {"kind": "positive", "uncertainty": "medium",
              "expected": {"strict": [V], "lenient": [V]},
              "acceptable": [{"node_id": "tests/test_r.py::test_rt[x-copy]", "input_match": "literal",
                              "match": {"file": "tests/test_r.py", "function": "test_rt",
                                        "params": {"spec": ">=1,<2", "how": "copy"}}}],
              "alternatives": [], "same_class": [], "distractors": []},
    "ctl-1": {"kind": "control", "uncertainty": "low",
              "expected": {"strict": ["NOT_DEMONSTRATED", "UNVERIFIED", "STILL_FAILING", "POSSIBLE_REGRESSION"],
                           "lenient": ["NOT_DEMONSTRATED", "UNVERIFIED", "STILL_FAILING", "POSSIBLE_REGRESSION"]},
              "acceptable": [], "alternatives": [], "same_class": [],
              "distractors": [{"node_id": "tests/test_c.py::test_trap"}]},
    "sc-1": {"kind": "same_class", "uncertainty": "low",
             "expected": {"strict": ["UNVERIFIED", "NOT_DEMONSTRATED"], "lenient": ["UNVERIFIED", "NOT_DEMONSTRATED", V]},
             "acceptable": [], "alternatives": [],
             "same_class": [{"node_id": "tests/test_s.py::test_similar", "input_match": "same_class"}], "distractors": []},
}


def write_run(root: Path, name: str, ranking: list[str], strategy: str = "bm25", attempts=(), notes=(),
              final: str | None = None, credits: float = 0.0, approval=(10, 70)) -> Path:
    """A run directory in the format rr writes: plan.json, events.jsonl, audit.jsonl, attempt-N/<side>-<r>/side.json."""
    run = root / name
    run.mkdir(parents=True)
    entries = [{"candidate_id": f"pytest:{n}", "score": float(len(ranking) - i), "rank": i} for i, n in enumerate(ranking)]
    plan = {"run_id": name, "primary_strategy": strategy, "notes": list(notes),
            "rankings": [{"strategy": strategy, "entries": entries, "usage": {"credits_charged": credits}},
                         {"strategy": "changed_first",
                          "entries": [dict(e, rank=i) for i, e in enumerate(reversed(entries))]}]}
    (run / "plan.json").write_text(json.dumps(plan))
    events = [{"state": "RECEIVED", "timestamp": stamp(0)}, {"state": "PLAN_CREATED", "timestamp": stamp(5)}]
    audit = [{"tool": "rank_tests"}]
    if attempts:
        events += [{"state": "AWAITING_APPROVAL", "timestamp": stamp(approval[0])},
                   {"state": "APPROVED", "timestamp": stamp(approval[1])}]
    end = approval[1]
    for number, (node, verdict, base, cand) in enumerate(attempts, start=1):
        adir = run / f"attempt-{number}"
        adir.mkdir()
        (adir / "attempt.json").write_text(json.dumps({"attempt": {"attempt": number, "candidate_id": f"pytest:{node}"},
                                                       "decision": {"verdict": verdict}}))
        for side, status in (("baseline", base), ("candidate", cand)):
            for repeat in (1, 2):
                end += 5
                sdir = adir / f"{side}-{repeat}"
                sdir.mkdir()
                (sdir / "side.json").write_text(json.dumps({"side": side, "repeat": repeat, "status": status,
                                                            "started_at": stamp(end - 5), "finished_at": stamp(end)}))
        audit += [{"tool": "execute_test"}, {"tool": "compare_evidence"}]
    if final:
        events.append({"state": final, "timestamp": stamp(end + 1)})
        (run / "report.json").write_text(json.dumps({"final_verdict": final}))
    (run / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    (run / "audit.jsonl").write_text("\n".join(json.dumps(a) for a in audit) + "\n")
    return run


@pytest.fixture
def frozen(tmp_path):
    labels_path = tmp_path / "labels.json"
    labels_path.write_text(json.dumps({"cases": LABELS}))
    manifest = {"version": "test", "labels": {"sha256": hashlib.sha256(labels_path.read_bytes()).hexdigest()},
                "metrics": {"retrieval_ranks": [1, 3, 5]}, "cases": [{"id": k} for k in LABELS]}
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    (tmp_path / "manifest.sha256").write_text(hashlib.sha256(manifest_path.read_bytes()).hexdigest() + "  manifest.json\n")
    return tmp_path, manifest_path, labels_path


def registry_for(tmp_path: Path) -> dict:
    runs = tmp_path / "runs"
    pos1 = write_run(runs, "pos-1", ["tests/test_a.py::test_other", "tests/test_x.py::test_y", "tests/test_a.py::test_good"],
                     attempts=[("tests/test_a.py::test_other", "NOT_DEMONSTRATED", "passed", "passed"),
                               ("tests/test_a.py::test_good", V, "failed", "passed")], final=V, credits=2.5)
    pos2 = write_run(runs, "pos-2", ["tests/test_r.py::test_rt[False->=1,<2-copy]"],
                     attempts=[("tests/test_r.py::test_rt[False->=1,<2-copy]", "UNVERIFIED", "failed", "invalid")],
                     final="UNVERIFIED")
    ctl = write_run(runs, "ctl-1", ["tests/test_c.py::test_trap"],
                    attempts=[("tests/test_c.py::test_trap", V, "failed", "passed")], final=V)
    sc = write_run(runs, "sc-1", [], notes=["dynamic collection not approved: 1 file(s) ... scope digest abc"])
    return {"runs": [{"case": "pos-1", "condition": "synthetic", "strategy": "bm25", "run_dir": str(pos1)},
                     {"case": "pos-2", "condition": "synthetic", "strategy": "bm25", "run_dir": str(pos2)},
                     {"case": "ctl-1", "condition": "synthetic", "strategy": "bm25", "run_dir": str(ctl)},
                     {"case": "sc-1", "condition": "synthetic", "strategy": "bm25", "run_dir": str(sc)}]}


def test_wilson_matches_known_values():
    assert score.wilson(0, 13) == [0.0, 0.2281]
    assert score.wilson(5, 10) == [0.2366, 0.7634]
    assert score.wilson(0, 0) is None


def test_match_rule_for_parametrized_ids():
    entry = LABELS["pos-2"]["acceptable"][0]
    assert score.matches("tests/test_r.py::test_rt[False->=1,<2-copy]", entry)
    assert not score.matches("tests/test_r.py::test_rt[False->=1,<2-deepcopy]", entry)
    assert not score.matches("tests/test_r.py::test_rt[False->=2-copy]", entry)
    assert not score.matches("tests/test_q.py::test_rt[False->=1,<2-copy]", entry)
    wildcard = {"node_id": "", "match": {"file": "tests/test_r.py", "function": "test_rt", "params": {"a": "*"}}}
    assert score.matches("tests/test_r.py::test_rt[anything]", wildcard)
    assert score.matches("tests/test_a.py::test_good", LABELS["pos-1"]["acceptable"][0])


def test_scores_synthetic_runs(frozen):
    tmp_path, manifest_path, labels_path = frozen
    manifest = score.check_frozen(manifest_path, labels_path)
    result = score.score(registry_for(tmp_path), LABELS, manifest)
    group = result["groups"]["synthetic#1"]
    agg = group["aggregate"]["all"]
    # retrieval: pos-1 first relevant at position 3, pos-2 at position 1 (match rule)
    assert agg["recall_at_1"]["numerator"] == 1 and agg["recall_at_1"]["denominator"] == 2
    assert agg["recall_at_3"]["value"] == 1.0
    assert agg["recall_at_3_lenient"]["denominator"] == 3  # positives plus the same_class case
    assert agg["collection_withheld"] == {"numerator": 1, "denominator": 4, "unit": "cases", "value": 0.25,
                                          "wilson_95": score.wilson(1, 4)}
    # decisions
    assert agg["valid_positives_accepted"]["numerator"] == 1 and agg["valid_positives_accepted"]["denominator"] == 2
    assert agg["false_negatives"]["numerator"] == 1
    assert agg["false_verification_strict"] == {"numerator": 1, "denominator": 1, "unit": "cases", "value": 1.0,
                                                "wilson_95": score.wilson(1, 1)}
    assert agg["correct_test_choice_first_attempt"]["numerator"] == 1  # pos-2 first attempt is acceptable; pos-1 is not
    assert agg["recovery_success"] == {"numerator": 1, "denominator": 1, "unit": "cases", "value": 1.0,
                                       "wilson_95": score.wilson(1, 1)}
    assert agg["unnecessary_experiments"]["numerator"] == 2 and agg["unnecessary_experiments"]["denominator"] == 4
    assert agg["execution_errors"]["numerator"] == 2 and agg["execution_errors"]["unit"] == "side runs"
    # time: pos-1's second attempt ends at second 110; the approval wait 10..70 is excluded -> 50 s
    assert agg["time_to_first_correct_result"]["numerator"] == 50.0
    assert agg["time_to_first_correct_result"]["wilson_95"] == "not applicable (not a proportion)"
    assert agg["credits_per_useful_finding"]["numerator"] == 2.5
    assert agg["credits_per_useful_finding"]["denominator"] == 1
    assert agg["call_counts"]["by_tool"]["execute_test"] == 4
    # plain red-to-green over the same attempts accepts the control's trap test
    plain = agg["red_to_green_baseline"]
    assert plain["plain_first"]["false_verification_strict"]["numerator"] == 1
    assert plain["plain_any"]["valid_positives_accepted"]["numerator"] == 1
    assert plain["plain_first"]["valid_positives_accepted"]["numerator"] == 0
    # never fabricated
    assert agg["human_baseline"]["status"] == "not measured"
    assert agg["native_baseline"]["status"] == "not measured"
    # low-uncertainty subset drops pos-2
    assert group["aggregate"]["low_uncertainty"]["valid_positives_accepted"]["denominator"] == 1


def test_plan_only_runs_report_not_measured(frozen, tmp_path):
    _, manifest_path, labels_path = frozen
    manifest = score.check_frozen(manifest_path, labels_path)
    run = write_run(tmp_path / "plans", "pos-1", ["tests/test_a.py::TestB::test_good"])
    result = score.score({"runs": [{"case": "pos-1", "condition": "offline-bm25", "strategy": "bm25", "run_dir": str(run)},
                                   {"case": "ctl-1", "condition": "offline-bm25", "run_dir": None,
                                    "note": "rr plan exited 2"}]}, LABELS, manifest)
    agg = result["groups"]["offline-bm25#1"]["aggregate"]["all"]
    assert agg["recall_at_1"]["value"] == 1.0  # the alternative counts as relevant
    for name in ("valid_positives_accepted", "false_verification_strict", "time_to_first_correct_result",
                 "credits_per_useful_finding", "execution_errors"):
        assert agg[name]["status"] == "not measured", name
    assert agg["not_planned"] == {"count": 1, "unit": "cases", "cases": ["ctl-1"]}
    assert result["groups"]["offline-bm25#1"]["cases_missing_from_registry"] == ["pos-2", "sc-1"]


def test_changed_first_ranking_is_read_from_the_same_plan(frozen, tmp_path):
    _, manifest_path, labels_path = frozen
    manifest = score.check_frozen(manifest_path, labels_path)
    run = write_run(tmp_path / "plans", "pos-1", ["tests/test_a.py::test_good", "tests/test_x.py::test_y"])
    result = score.score({"runs": [{"case": "pos-1", "condition": "cf", "strategy": "changed_first", "run_dir": str(run)}]},
                         LABELS, manifest)
    case = result["groups"]["cf#1"]["per_case"][0]
    assert case["retrieval"]["strategy"] == "changed_first"
    assert case["retrieval"]["first_relevant_position"] == 2


def test_refuses_unfrozen_labels(frozen):
    _, manifest_path, labels_path = frozen
    labels_path.write_text(json.dumps({"cases": {}}))
    with pytest.raises(SystemExit, match="labels.json differs"):
        score.check_frozen(manifest_path, labels_path)


def test_scoring_is_deterministic(frozen):
    tmp_path, manifest_path, labels_path = frozen
    manifest = score.check_frozen(manifest_path, labels_path)
    registry = registry_for(tmp_path)
    first = json.dumps(score.score(registry, LABELS, manifest), sort_keys=True, default=str)
    second = json.dumps(score.score(registry, LABELS, manifest), sort_keys=True, default=str)
    assert first == second


def test_frozen_v3_files_are_consistent():
    """The committed v3 labels cover exactly the manifest's cases, and every case has a claim file."""
    v3 = ROOT / "benchmarks" / "v3"
    manifest = json.loads((v3 / "manifest.json").read_text(encoding="utf-8"))
    labels = json.loads((v3 / "labels.json").read_text(encoding="utf-8"))["cases"]
    ids = [c["id"] for c in manifest["cases"]]
    assert sorted(ids) == sorted(labels)
    for case in manifest["cases"]:
        claim = ROOT / case["claim"]["path"]
        assert claim.is_file()
        assert hashlib.sha256(claim.read_bytes()).hexdigest() == case["claim"]["sha256"]
    for kind in ("positive", "same_class", "control"):
        assert any(label["kind"] == kind for label in labels.values())
