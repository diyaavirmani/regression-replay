"""Evidence coverage and evidence-aware drafts: selection is not execution, execution is not success, and a draft
only claims what the recorded evidence shows."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from regression_replay.investigate import coverage, decision
from regression_replay.investigate.finalize import decide
from regression_replay.investigate.models import ExecutionRun, ExperimentSpec, ScenarioOutcome, VersionRef
from regression_replay.investigate.outcomes import scenario_outcome
from regression_replay.investigate.replies import compose

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "evidence" / "v2"
sys.path.insert(0, str(ROOT / "benchmarks" / "v2"))
import regenerate  # noqa: E402

CLAIMS = re.compile(r"\b(We reproduced|We re-ran|re-ran|We ran|reproduced the reported behaviour|supports closure)\b")
RESULT_CLAIMS = re.compile(r"\b(We reproduced|reproduced the reported behaviour|supports closure|verified)\b", re.I)


def recorded(case: str, perspective: str = "after_merge"):
    d = V2 / case / perspective
    record = json.loads((d / "investigation.json").read_text(encoding="utf-8"))
    out = json.loads((d / "outcomes.json").read_text(encoding="utf-8"))
    plan = json.loads((d / "plan.json").read_text(encoding="utf-8")) if (d / "plan.json").exists() else {}
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((d / "executions").glob("*/run-*/run.json"))]
    recs = json.loads((d / "regenerated" / "recommendations.json").read_text(encoding="utf-8"))["recommendations"]
    return record, out, plan, runs, recs


def click_summary():
    """The coverage of the recorded Click investigation, and its committed decision record by issue number."""
    record, out, plan, runs, recs = recorded("click-3030")
    d = V2 / "click-3030" / "after_merge"
    approvals = json.loads((d / "approvals.json").read_text(encoding="utf-8"))
    led = decision.ledger(record, plan, runs, approvals)
    dec = json.loads((d / "regenerated" / "decision.json").read_text(encoding="utf-8"))
    return (coverage.summarise(record, out, recs, runs, plan, ledger=led), record, out, runs,
            {i["number"]: i for i in dec["issues"]})


# ------------------------------------------------------------------------------------------- recorded evidence
def test_click_stages_are_computed_and_kept_apart():
    cov, *_ = click_summary()
    c = cov["counts"]
    # computed from the files, never typed in: compare with independent counts taken straight from the evidence
    record, out, plan, runs, _ = recorded("click-3030")
    assert c["discovered"] == len(record["related"]) and c["selected"] == len(record["selected"])
    executed = {int(o["experiment_id"].split("_")[0][1:]) for r in runs for o in r["observations"]}
    assert c["with_observations"] == len(executed & set(record["selected"]))
    assert c["container_runs"] == len(runs) and c["experiments"] == len(record["experiments"])
    assert c["versions"] == len(record["versions"])
    # selection is not execution
    assert c["with_valid_evidence"] < c["selected"]
    assert c["not_executed"] == c["selected"] - c["with_observations"]
    not_run = sorted(i["number"] for i in cov["issues"] if i["coverage"] == "none")
    assert not_run == sorted(n for n in record["selected"] if n not in executed)
    assert cov["checks"] == []


def test_partitions_count_each_issue_once_even_with_follow_up_recommendations():
    cov, *_ = click_summary()
    c = cov["counts"]
    # issues with more than one recommendation (main + follow-up) must still count once
    record, out, plan, runs, recs = recorded("click-3030")
    multi = [n for n in record["selected"] if sum(r["issue"] == n for r in recs) > 1]
    assert multi, "the Click evidence has issues with follow-up recommendations"
    assert c["closure_supported"] + c["clarification"] + c["further_investigation"] == c["selected"]
    assert c["complete_coverage"] + c["partial_coverage"] + c["not_executed"] == c["selected"]
    assert c["closure_supported"] <= c["with_valid_evidence"]
    doubled = dict(c, closure_supported=c["closure_supported"] + 1)
    assert coverage.consistency(doubled)  # the check notices a double count


def test_every_recorded_investigation_is_consistent_and_regenerated_files_are_current():
    for d in regenerate.investigations():
        stored = json.loads((d / "regenerated" / "coverage.json").read_text(encoding="utf-8"))
        assert stored["checks"] == [], d
    assert regenerate.main(["--check"]) == 0


def test_regeneration_writes_only_inside_regenerated():
    for d in regenerate.investigations():
        files = regenerate.regenerate(d)
        assert files and all(not p.startswith(("/", "..")) and ".." not in p.split("/") for p in files)
        assert "coverage.json" in files and "README.md" in files
        assert all("REGENERATED" in files[p] for p in files if p.startswith("drafts/"))


def outcome_mismatches(d: Path) -> list[tuple]:
    """Where the recorded outcomes.json of one investigation does not follow from its run.json files: every planned
    experiment's outcome and, per version, its status, observed values and execution count, recomputed from the runs
    the evidence ledger accepts (the path finalize takes)."""
    record = json.loads((d / "investigation.json").read_text(encoding="utf-8"))
    out = json.loads((d / "outcomes.json").read_text(encoding="utf-8"))
    plan = json.loads((d / "plan.json").read_text(encoding="utf-8")) if (d / "plan.json").exists() else {}
    approvals = json.loads((d / "approvals.json").read_text(encoding="utf-8")) if (d / "approvals.json").exists() else []
    raw, folders = decision.read_runs(d)
    led = decision.ledger(record, plan, raw, approvals, folders=folders)
    runs = [ExecutionRun.model_validate(r) for r in decision.accepted_runs(raw, led)]
    versions = [VersionRef.model_validate(v) for v in record["versions"]]
    stored = {o["experiment_id"]: o for o in out["outcomes"] if o["experiment_id"]}
    wrong = []
    for e in record["experiments"]:
        if e["role"] == "contrast":
            continue
        fresh = scenario_outcome(ExperimentSpec.model_validate(e), versions, runs).model_dump()
        mine = stored.get(e["id"])
        if mine is None or fresh["outcome"] != mine["outcome"]:
            wrong.append((e["id"], "outcome", fresh["outcome"], (mine or {}).get("outcome")))
            continue
        for f, s in zip(fresh["versions"], mine["versions"], strict=True):
            for key in ("version", "status", "observed", "executions"):
                if f[key] != s[key]:
                    wrong.append((e["id"], f["version"], key, f[key], s[key]))
    return wrong


def test_recorded_scenario_outcomes_match_a_fresh_computation_from_the_runs():
    """The regenerated outputs and the dashboard reuse the recorded outcomes; in every recorded investigation those
    outcomes must follow from the recorded runs, value for value."""
    checked = regenerate.investigations()
    assert {d.relative_to(V2).as_posix() for d in checked} >= {
        "click-3030/after_merge", "click-3030/at_merge", "humanize-479/after_merge", "humanize-479/after_merge-run1",
        "humanize-479/at_merge", "kestra-231/after_merge", "kestra-231/at_merge"}
    for d in checked:
        assert outcome_mismatches(d) == [], d


def test_a_changed_run_no_longer_matches_its_recorded_outcomes(tmp_path):
    """The reviewer's mutation (the merge commit's #3050 observations set to the symptom value) and a quieter one (one
    observation gone, every status unchanged) are both caught."""
    import shutil

    from tests.fixtures import counterfactuals as cf
    d = cf.copy_click(tmp_path, "outcomes-check")
    shutil.copy2(cf.CLICK / "outcomes.json", d / "outcomes.json")
    assert outcome_mismatches(d) == []
    for r in (1, 2):
        cf.copy_observation(d, "i3050_s2", ("pre-fix", 1), ("fix", r))
    assert any(m[0] == "i3050_s2" for m in outcome_mismatches(d))
    quiet = cf.copy_click(tmp_path, "outcomes-check-quiet")
    shutil.copy2(cf.CLICK / "outcomes.json", quiet / "outcomes.json")
    cf.drop_observation(quiet, "8.3.1", 2, "i3050_s2")
    assert ("i3050_s2", "8.3.1", "executions", 1, 2) in outcome_mismatches(quiet)


def test_unexecuted_issues_never_claim_reproduction():
    for d in regenerate.investigations():
        cov = json.loads((d / "regenerated" / "coverage.json").read_text(encoding="utf-8"))
        for i in cov["issues"]:
            text = (d / "regenerated" / "drafts" / f"issue-{i['number']}.md").read_text(encoding="utf-8")
            if i["coverage"] == "none":
                assert not CLAIMS.search(text), (d, i["number"], CLAIMS.search(text))
            if not i["observed"]:
                assert "container runs" not in text  # no link to runs that do not exist
            if i["observed"] and not i["valid_evidence"]:
                assert i["reply"]["kind"] in ("infrastructure_failure", "invalid_evidence") and not RESULT_CLAIMS.search(text)
    # and the original drafts did make that claim, which is why they were regenerated
    original = (V2 / "click-3030/after_merge/drafts/issue-3028.md").read_text(encoding="utf-8")
    assert "re-ran" in original


def test_control_finding_is_not_presented_as_direct_reproduction():
    cov, record, out, runs, dec = click_summary()
    issue = next(i for i in cov["issues"] if i["flags"]["behaviour_changed"])
    reply = compose(issue, record, out["outcomes"], len(runs), decision=dec[issue["number"]])
    assert reply["kind"] == "behaviour_change_via_control"
    assert "found through a control, not by reproducing the report directly" in reply["text"]
    assert "We reproduced" not in reply["text"] and "supports closure" not in reply["text"]


def test_closure_reply_names_versions_and_values_from_the_measurements():
    cov, record, out, runs, dec = click_summary()
    for issue in (i for i in cov["issues"] if i["group"] == "closure_supported"):
        reply = compose(issue, record, out["outcomes"], len(runs), decision=dec[issue["number"]])
        assert reply["kind"] == "reproduced_and_resolved"
        assert reply["text"].startswith("We reproduced the reported behaviour on ")
        assert f"After PR #{record['pr']['number']}" in reply["text"]
        assert "specific scenario" in reply["text"] and "<details>" in reply["text"]
        if issue["coverage"] == "partial":  # a partial investigation never reads as complete coverage
            assert "partial_execution" in reply["modifiers"] and "We did not run" in reply["text"]


def test_closed_issue_is_never_described_as_open():
    cov, record, out, runs, dec = click_summary()
    for issue in cov["issues"]:
        assert issue["recorded_state"]["state"] == "closed" and issue["recorded_state"]["basis"]
        text = compose(issue, record, out["outcomes"], len(runs), decision=dec[issue["number"]])["text"]
        assert "close this issue" not in text and "Keep open" not in text and "still open" not in text
        assert "already closed" in text


def test_no_recommendation_or_draft_tells_anyone_to_keep_a_closed_issue_open():
    """A recommendation must make sense for the issue's recorded state (design review, decision integrity)."""
    checked = 0
    for inv in regenerate.investigations():
        record = json.loads((inv / "investigation.json").read_text(encoding="utf-8"))
        state = {r["number"]: r.get("state") for r in record["related"]}
        recs = json.loads((inv / "regenerated" / "recommendations.json").read_text(encoding="utf-8"))["recommendations"]
        for r in recs:
            if r["issue"] is not None and state.get(r["issue"]) == "closed":
                checked += 1
                assert "keep open" not in r["action"].lower(), (inv, r)
        for p in (inv / "regenerated" / "drafts").glob("issue-*.md"):
            if state.get(int(p.stem.split("-")[1])) == "closed":
                assert not re.search(r"keep (this|it) open|reopen it", p.read_text(encoding="utf-8"), re.I), p
    assert checked
    issue_3085 = [r for r in recorded("click-3030")[4] if r["issue"] == 3085]
    assert issue_3085[0]["action"] == "Review the closure decision"
    assert any("already closed" in reason for reason in issue_3085[0]["reasons"])


def test_engine_limitations_are_not_blamed_on_the_reporter():
    cov, record, out, runs, dec = click_summary()
    for issue in cov["issues"]:
        cats = {g["category"] for g in issue["gaps"]}
        reply = compose(issue, record, out["outcomes"], len(runs), decision=dec[issue["number"]])
        if reply["kind"] == "unsupported_configuration":
            assert cats & coverage.OUR_LIMITATION
            assert "template does not support" in reply["text"] or "templates run Python code" in reply["text"]
            assert "Could you share" not in reply["text"]


# ------------------------------------------------------------------------------------------- synthetic cases
SHA = "a" * 40


def _record(planned=True):
    versions = [{"label": "1.0", "ref": "t", "sha": SHA, "kind": "pre_fix", "contains_fix": False},
                {"label": "2.0", "ref": "t", "sha": "b" * 40, "kind": "fix", "contains_fix": True}]
    exp = {"id": "i7_s1", "scenario_id": "i7_s1", "template": "click_option", "role": "scenario",
           "params": {"decls": ["--x"], "kwargs": {}, "argv": []},
           "symptom": {"kind": "as_observed_on", "version": "1.0"}, "expected": {"kind": "as_observed_on", "version": "2.0"}}
    return {"repository": "o/thing", "perspective": "after_merge", "pr": {"number": 5}, "versions": versions,
            "related": [{"number": 7, "title": "t", "url": "u", "state": "open", "relationships": ["PR description (closing keyword)"],
                         "explicit": True}],
            "selected": [7], "scenarios": [{"id": "i7_s1", "title": "t", "extraction": {"origin": "report"}}],
            "experiments": [exp] if planned else [], "not_executed": {} if planned else
            {"i7_s1": "the configuration uses features the safe template cannot express: callback= is not supported"}}


def _run(version, cls="symptom", infra=False, returned="1", repeat=1):
    """A run.json as execute.py writes it (every ExecutionRun field; the ledger rejects a malformed record)."""
    obs = {"experiment_id": "i7_s1", "spec_digest": "d", "returned": returned, "returned_type": "int",
           "returned_json": int(returned) if returned.isdigit() else returned, "classification": cls}
    return {"version": version, "sha": SHA, "repeat": repeat, "started_at": "", "finished_at": "", "duration_s": 1.0,
            "exit_code": 0, "timed_out": False, "image": "i", "test_file": "t", "test_file_sha256": "x",
            "evidence_dir": f"executions/{version}/run-{repeat}", "observations": [obs], "infrastructure": infra,
            "problems": ["container exited before writing results"] if infra else []}


def _outcome(status_by_version: dict, outcome="RESOLVED_FOR_SCENARIO"):
    return [ScenarioOutcome(scenario_id="i7_s1", experiment_id="i7_s1", outcome=outcome, reasons=[],
                            versions=[{"experiment_id": "i7_s1", "version": v, "sha": SHA, "executions": 1, "status": st,
                                       "observed": [obs]} for v, (st, obs) in status_by_version.items()]).model_dump()]


def _decide(record, runs, outcomes=None, plan=None):
    """The one decision path (finalize.decide): evidence ledger, recommendations, decision record, coverage and drafts.
    Without outcomes, every planned experiment and every unplanned scenario is NOT_EXECUTED, as finalize records it."""
    plan = {"repeats": 1} if plan is None else plan
    outcomes = outcomes or (
        [ScenarioOutcome(scenario_id=e["scenario_id"], experiment_id=e["id"], outcome="NOT_EXECUTED",
                         reasons=["planned but not executed"]).model_dump() for e in record["experiments"]]
        + [ScenarioOutcome(scenario_id=sid, experiment_id=None, outcome="NOT_EXECUTED", reasons=[why]).model_dump()
           for sid, why in record["not_executed"].items()])
    d = decide(record, [ScenarioOutcome.model_validate(o) for o in outcomes], [], [], plan, runs,
               decision.ledger(record, plan, runs))
    return d["coverage"], d["replies"][7], d


def test_planned_but_not_run_is_no_execution():
    cov, reply, d = _decide(_record(), [])
    issue = cov["issues"][0]
    assert cov["execution_status"] == "not_executed" and issue["coverage"] == "none" and issue["planned"]
    assert d["decision"]["issues"][0]["status"] == "not_executed" and issue["action"] == decision.RUN_PLANNED
    assert reply["kind"] == "no_execution" and not CLAIMS.search(reply["text"])
    assert "not run" in reply["text"]


def test_infrastructure_failure_never_claims_verification():
    runs = [_run("1.0", cls="invalid", infra=True), _run("2.0", cls="invalid", infra=True)]
    cov, reply, d = _decide(_record(), runs)
    issue = cov["issues"][0]
    assert issue["observed"] and not issue["valid_evidence"] and cov["execution_status"] == "partial"
    assert d["decision"]["issues"][0]["status"] == "insufficient_evidence"
    assert reply["kind"] == "infrastructure_failure"
    assert not CLAIMS.search(reply["text"]) and "verified" not in reply["text"].lower()
    assert "execution environment" in reply["text"]


def test_missing_version_makes_coverage_partial_not_complete():
    runs = [_run("1.0", "symptom", returned="1")]  # the fixed version never ran
    outcomes = _outcome({"1.0": ("REPRODUCED", "returned 1 (int)"), "2.0": ("NOT_RUN", "")})
    cov, reply, d = _decide(_record(), runs, outcomes)
    assert cov["issues"][0]["coverage"] == "partial" and cov["execution_status"] == "partial"
    assert cov["counts"]["complete_coverage"] == 0
    assert d["decision"]["issues"][0]["status"] == "partial_execution" and "1 of 2 planned observations" in reply["text"]


def test_selected_issue_without_experiments_is_not_counted_as_executed():
    cov, reply, d = _decide(_record(planned=False), [], plan={})
    c = cov["counts"]
    assert c["selected"] == 1 and c["with_planned_experiments"] == 0 and c["with_observations"] == 0
    assert c["without_executable_scenarios"] == 1 and c["not_executed"] == 1
    assert reply["kind"] == "unsupported_configuration" and "`callback=`" in reply["text"]


def test_full_resolution_with_valid_runs_supports_closure():
    runs = [_run("1.0", "symptom", returned="1"), _run("2.0", "expected", returned="2")]
    outcomes = _outcome({"1.0": ("REPRODUCED", "returned 1 (int)"), "2.0": ("EXPECTED", "returned 2 (int)")})
    cov, reply, d = _decide(_record(), runs, outcomes)
    issue = cov["issues"][0]
    assert issue["coverage"] == "complete" and issue["group"] == "closure_supported"
    assert reply["text"].startswith("We reproduced the reported behaviour on the commit just before PR #5")
    assert "returned `1`" in reply["text"] and "returned `2`" in reply["text"]
    assert "Suggested next step: close this issue" in reply["text"]  # recorded as open, so closing is the next step


@pytest.mark.parametrize("payload", ["<img src=x onerror=alert(1)>", "[x](javascript:alert(1))", "`` ` ``"])
def test_untrusted_observations_stay_inert_in_drafts(payload):
    record = _record()
    runs = [_run("1.0", "symptom", returned="1"), _run("2.0", "expected", returned="2")]
    outcomes = _outcome({"1.0": ("REPRODUCED", f"raised Boom: {payload}"), "2.0": ("EXPECTED", "returned 2 (int)")})
    text = _decide(record, runs, outcomes)[1]["text"]
    assert not re.search(r"(?<!\\)<img", text) and not re.search(r"(?<!\\)\]\(javascript:", text)


def test_v2_report_refuses_unsafe_links_and_labels_partial_runs(tmp_path):
    import shutil

    from regression_replay.investigate.report import render
    src = V2 / "click-3030" / "after_merge"
    d = tmp_path / "inv"
    shutil.copytree(src, d, ignore=shutil.ignore_patterns("regenerated", "report.*"))
    rec = json.loads((d / "investigation.json").read_text(encoding="utf-8"))
    rec["pr_url"] = "javascript:alert(1)"
    rec["related"][0]["url"] = "data:text/html,<script>alert(1)</script>"
    rec["pr"]["title"] = "[click me](javascript:alert(1)) <img src=x onerror=alert(1)>"
    (d / "investigation.json").write_text(json.dumps(rec), encoding="utf-8", newline="\n")
    for p in sorted((d / "executions").glob("8.3.1/run-*")):  # drop the last version's runs: execution is now partial
        shutil.rmtree(p)
    page, md = render(d)
    assert "href='javascript" not in page and "href='data:" not in page and "<img src=x" not in page
    assert "Partially executed" in page and "Executed by Regression Replay in this investigation" not in page
    assert not re.search(r"(?<!\\)\]\(javascript:", md) and not re.search(r"(?<!\\)<img", md)


def test_dashboard_audit_data_is_the_aggregation():
    import importlib.util
    spec = importlib.util.spec_from_file_location("rr_site_build", ROOT / "site" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    for key, slug in build.V2_CASES.items():
        case = build.v2_case(key, slug)
        stored = json.loads((V2 / slug / "after_merge" / "regenerated" / "coverage.json").read_text(encoding="utf-8"))
        assert case["coverage"]["counts"] == stored["counts"]
        assert [i["number"] for i in case["coverage"]["issues"]] == [i["number"] for i in stored["issues"]]
        assert {str(i["number"]) for i in case["coverage"]["issues"]} == set(case["regenerated"]["drafts"])
        for i in case["coverage"]["issues"]:
            assert i["reply"]["labels"] and i["recorded_state"]["basis"]
