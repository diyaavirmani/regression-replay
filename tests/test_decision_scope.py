"""Approval scope on resume, double counting, unrelated comments and attribution edge cases, through the report path.

Like test_decision_counterfactuals.py, every case is a disposable, labelled copy of the recorded Click #3030
investigation; the recorded folder is never written.
"""
from __future__ import annotations

import json

from tests.fixtures import counterfactuals as cf

CLOSURE = "Evidence supports closure for the reported scenario"
FIX_CONTAINING = ("fix", "reported-10b77f98", "8.3.0", "8.3.1")


def case(tmp_path, label, *mutations):
    d = cf.copy_click(tmp_path, label)
    for m in mutations:
        m(d)
    return d, cf.report_path(d)


def issue(res, number):
    return next(i for i in res["decision"]["issues"] if i["number"] == number)


def resumed_copy(d, version, repeat, name, **changes):
    """A second record of an already recorded repeat, as an interrupted and resumed run could leave behind."""
    src = cf.load(cf.run_path(d, version, repeat))
    src.update(started_at=src["started_at"].replace(":0", ":5", 1), finished_at=src["finished_at"].replace(":0", ":5", 1))
    for eid, fields in changes.items():
        for o in src["observations"]:
            if o["experiment_id"] == eid:
                o.update(fields)
    target = d / "executions" / version / name / "run.json"
    target.parent.mkdir(parents=True)
    cf.save(target, src)


# --------------------------------------------------------------------------------------------- resume and scope
def test_a_repeat_beyond_the_approved_maximum_is_rejected_not_counted(tmp_path):
    def extra(d):
        r = cf.load(cf.run_path(d, "fix", 2))
        r.update(repeat=3, started_at="2026-12-06T10:00:00.000+00:00", finished_at="2026-12-06T10:00:10.000+00:00")
        p = d / "executions" / "fix" / "run-3" / "run.json"
        p.parent.mkdir()
        cf.save(p, r)
    d, res = case(tmp_path, "beyond-max", extra)
    assert any(r["repeat"] == 3 and "outside the approved scope" in r["reason"]
               for r in res["decision"]["execution"]["rejected_runs"])
    for n in (3024, 3050, 3025):
        assert res["main"][n]["action"] == CLOSURE
        assert issue(res, n)["evidence"]["repeats_by_version"]["fix"] == {"planned": 2, "valid": 2}


def test_a_resumed_repeat_recorded_twice_is_counted_once(tmp_path):
    d, res = case(tmp_path, "resumed-same", lambda d: resumed_copy(d, "fix", 2, "run-2-resumed"))
    assert len(cf.runs(d)) == 21
    dec = res["decision"]
    assert dec["execution"]["accepted_runs"] == 21 and dec["execution"]["settled_observations"] == 340
    for n in (3024, 3050, 3025):
        assert res["main"][n]["action"] == CLOSURE
        assert issue(res, n)["evidence"]["repeats_by_version"]["fix"] == {"planned": 2, "valid": 2}
        assert "run twice in an isolated, offline container" in res["drafts"][n]


def test_a_resumed_repeat_that_disagrees_with_its_first_record_is_a_conflict(tmp_path):
    d, res = case(tmp_path, "resumed-conflict", lambda d: resumed_copy(
        d, "fix", 2, "run-2-resumed", i3050_s2={"returned": "'False'", "returned_type": "str", "returned_json": "False"}))
    i = issue(res, 3050)
    assert i["closure"] == "withheld" and res["main"][3050]["action"] != CLOSURE
    assert any(m["state"] == "conflicting" and m["version"] == "fix" and m["repeat"] == 2 for m in i["evidence"]["missing"])
    assert res["main"][3024]["action"] == CLOSURE and res["main"][3025]["action"] == CLOSURE


def test_evidence_without_a_matching_approval_never_counts(tmp_path):
    def unapproved(d):
        approvals = json.loads((d / "approvals.json").read_text(encoding="utf-8"))
        approvals[0]["scope_digest"] = "0" * 64
        (d / "approvals.json").write_text(json.dumps(approvals), encoding="utf-8", newline="\n")
    d, res = case(tmp_path, "unapproved", unapproved)
    dec = res["decision"]
    assert dec["approval"] == {**dec["approval"], "checked": True, "approved": False}
    assert dec["execution"]["accepted_runs"] == 0 and dec["scope_status"] == "incomplete"
    for n in (3024, 3050, 3025):
        assert res["main"][n]["action"] != CLOSURE and issue(res, n)["status"] == "not_executed"


# --------------------------------------------------------------------------------------------- comment scenarios
def test_an_unrelated_comment_needs_a_recorded_reason(tmp_path):
    def unrelated_and_still_broken(d):
        rec = json.loads((d / "investigation.json").read_text(encoding="utf-8"))
        for s in rec["scenarios"]:
            if s["id"] == "i3024_s5":
                s["extraction"]["unrelated_reason"] = "the commenter's option uses a secondary flag, a different code path"
        (d / "investigation.json").write_text(json.dumps(rec), encoding="utf-8", newline="\n")
        for v in FIX_CONTAINING:
            for r in (1, 2):
                cf.copy_observation(d, "i3024_s5", ("pre-fix", 1), (v, r))
    d, res = case(tmp_path, "unrelated", unrelated_and_still_broken)
    i = issue(res, 3024)
    assert i["status"] == "verified_resolution" and res["main"][3024]["action"] == CLOSURE
    assert i["unrelated_scenarios"] == [{"scenario_id": "i3024_s5",
                                         "reason": "the commenter's option uses a secondary flag, a different code path"}]
    row = next(s for s in i["scenarios"] if s["scenario_id"] == "i3024_s5")
    assert row["material"] is False and row["state"] == "STILL_REPRODUCIBLE"


def test_mixed_evidence_is_in_the_decision_section_of_the_page(tmp_path):
    def still(d):
        for v in FIX_CONTAINING:
            for r in (1, 2):
                cf.copy_observation(d, "i3024_s5", ("pre-fix", 1), (v, r))
    d, res = case(tmp_path, "mixed-page", still)
    page = res["html"]
    assert page.index("<h2>Decision</h2>") < page.index("Mixed evidence:") < page.index("<h2>Recommendations</h2>")
    assert "https://github.com/pallets/click/issues/3024#issuecomment-" in page.split("<h2>Recommendations</h2>")[0]


# --------------------------------------------------------------------------------------------- attribution
def test_a_later_fix_is_shown_separately_from_the_merge(tmp_path):
    def fixed_only_in_831(d):
        for v in ("fix", "reported-10b77f98", "8.3.0"):
            for r in (1, 2):
                cf.copy_observation(d, "i3050_s2", ("pre-fix", 1), (v, r))
    d, res = case(tmp_path, "later-fix", fixed_only_in_831)
    i = issue(res, 3050)
    assert i["status"] == "still_reproducible" and res["main"][3050]["action"] != CLOSURE
    a = i["attribution"]
    assert a["merge"] == "still_broken"
    assert [x["version"] for x in a["later_changes"]] == ["8.3.1"] and a["later_changes"][0]["status"] == "EXPECTED"


def test_a_regression_at_the_merge_is_attributed_to_the_pr(tmp_path):
    def regressed(d):
        for r in (1, 2):
            cf.copy_observation(d, "i3050_s2", ("fix", 1), ("pre-fix", r))
        for v in FIX_CONTAINING:
            for r in (1, 2):
                cf.copy_observation(d, "i3050_s2", ("8.2.2", 1), (v, r))
    d, res = case(tmp_path, "regressed", regressed)
    assert issue(res, 3050)["attribution"]["merge"] == "regressed_by_pr"
    assert res["main"][3050]["action"] != CLOSURE


def test_a_changed_output_alone_is_not_a_fix(tmp_path):
    def changed(d):
        for v in FIX_CONTAINING:
            for r in (1, 2):
                cf.edit_observation(d, v, r, "i3050_s2", returned="'True'", returned_type="str", returned_json="True")
    d, res = case(tmp_path, "changed-only", changed)
    i = issue(res, 3050)
    assert i["attribution"]["merge"] == "changed_by_pr"
    assert "does not show that the expected behaviour is satisfied" in i["attribution"]["basis"]
    assert res["main"][3050]["action"] != CLOSURE and i["closure"] == "withheld"


# --------------------------------------------------------------------------------------------- wording
def test_incomplete_evidence_never_suggests_revisiting_a_closure(tmp_path):
    d, res = case(tmp_path, "closed-incomplete", lambda d: cf.drop_observation(d, "fix", 2, "i3050_s2"))
    assert "nothing here confirms or contradicts that decision" in res["drafts"][3050]
    assert "suggests reviewing that decision" not in res["drafts"][3050]
    assert not any("suggests revisiting" in r for r in res["main"][3050]["reasons"])


def test_a_disputed_design_choice_is_not_a_reproduced_defect(tmp_path):
    d, res = case(tmp_path, "disputed")
    i = issue(res, 3054)
    assert i["status"] == "needs_clarification" and i["dispute"]["disputed"]
    assert i["dispute"]["contradictions"] and "not a reproduced defect" in i["dispute"]["note"]
    assert not issue(res, 3050)["dispute"]["disputed"]
    assert "Disputed design choice" in res["md"].split("## Recommendations")[0]


def test_stages_are_kept_apart(tmp_path):
    def staged(d):
        cf.drop_run(d, "8.3.1", 2)                                  # planned, never started
        cf.drop_observation(d, "8.3.1", 1, "i3050_s2")              # started, not completed
        cf.edit_observation(d, "8.3.0", 1, "i3050_s2", classification="invalid", note="validation rejected it")
        cf.copy_observation(d, "i3050_s2", ("pre-fix", 1), ("8.3.0", 2))  # valid; repeat 1 is invalid, nothing to disagree with
        cf.copy_observation(d, "i3050_s2", ("pre-fix", 1), ("fix", 2))    # valid, inconsistent with fix repeat 1
    d, res = case(tmp_path, "stages", staged)
    st = issue(res, 3050)["evidence"]["stages"]
    assert st["planned"] == 60
    assert st["started"] == 57 and st["completed"] == 56 and st["valid"] == 55
    assert st["consistent"] == 53  # the two valid fix repeats disagree
    assert issue(res, 3050)["closure"] == "withheld"


def test_a_recommendation_that_does_not_rest_on_the_missing_runs_is_kept(tmp_path):
    d, res = case(tmp_path, "keeps-uncovered", lambda d: cf.drop_run(d, "fix", 2))
    i = issue(res, 2012)  # the report itself cannot be run; only a comment experiment is incomplete
    assert i["status"] == "not_executable" and i["action"] == "Add a regression test for an uncovered scenario"
    assert any("required evidence incomplete" in r for r in i["reasons"]) and i["closure"] == "withheld"
