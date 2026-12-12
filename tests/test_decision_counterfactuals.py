"""Evidence completeness and the decision record, tested through the actual report path.

Every case runs ``finalize`` and the report on a disposable copy of the recorded Click #3030 investigation
(evidence/v2/click-3030/after_merge, 10 versions x 2 repeats, 17 experiments, 340 observations) with one isolated
counterfactual applied to the copied run files. The recorded folder is never written.
"""
from __future__ import annotations

import json
import re

import pytest

from tests.fixtures import counterfactuals as cf

CLOSURE = "Evidence supports closure for the reported scenario"
CLOSURE_ISSUES = (3024, 3050, 3025)
FIX_CONTAINING = ("fix", "reported-10b77f98", "8.3.0", "8.3.1")
CLOSURE_WORDS = re.compile(r"We reproduced|supports closure|close this issue as fixed", re.I)


def case(tmp_path, label, *mutations):
    d = cf.copy_click(tmp_path, label)
    for m in mutations:
        m(d)
    return d, cf.report_path(d)


def issue(res, number):
    return next(i for i in res["decision"]["issues"] if i["number"] == number)


def assert_withheld(res, number):
    """No surface may present closure for an issue whose required evidence is incomplete."""
    rec = res["main"][number]
    assert rec["action"] != CLOSURE, (number, rec)
    i = issue(res, number)
    assert i["closure"] == "withheld" and i["action"] == rec["action"]
    draft = res["drafts"][number]
    assert not CLOSURE_WORDS.search(draft), (number, CLOSURE_WORDS.search(draft))
    assert "run twice" not in draft


def assert_supported(res, number):
    assert res["main"][number]["action"] == CLOSURE
    i = issue(res, number)
    assert i["closure"] == "supported" and i["evidence"]["complete"]


# --------------------------------------------------------------------------------------------- reference
def test_complete_reference_supports_closure_and_states_actual_counts(tmp_path):
    d, res = case(tmp_path, "complete")
    assert cf.observation_count(d) == 340 and len(cf.runs(d)) == 20
    dec = res["decision"]
    assert dec["scope_status"] == "complete" and dec["execution"]["status"] == "complete"
    assert dec["execution"]["accepted_observations"] == 340 and dec["execution"]["planned_observations"] == 340
    for n in CLOSURE_ISSUES:
        assert_supported(res, n)
        assert issue(res, n)["status"] == "verified_resolution"
        assert "run twice in an isolated, offline container" in res["drafts"][n]


# --------------------------------------------------------------------------------------------- missing runs
def test_19_of_20_runs_withholds_closure_and_reports_one_of_two_fix_repeats(tmp_path):
    d, res = case(tmp_path, "drop-fix-r2", lambda d: cf.drop_run(d, "fix", 2))
    assert len(cf.runs(d)) == 19
    dec = res["decision"]
    assert dec["scope_status"] == "incomplete" and dec["execution"]["status"] == "partial"
    for n in CLOSURE_ISSUES:
        assert_withheld(res, n)
        i = issue(res, n)
        assert i["status"] == "partial_execution"
        assert i["evidence"]["repeats_by_version"]["fix"] == {"planned": 2, "valid": 1}
        assert "1 of 2" in res["drafts"][n]
        assert any("fix" in c and "repeat 2" in c for c in i["remaining_checks"]), i["remaining_checks"]
    assert "1 of 2" in res["drafts"][3050]
    assert "partial_execution" in res["md"] and "Evidence incomplete" in res["html"]


def test_10_of_20_runs_withholds_closure(tmp_path):
    def drop_second_repeats(d):
        for p in cf.runs(d):
            if p.parent.name == "run-2":
                cf.drop_run(d, p.parent.parent.name, 2)
    d, res = case(tmp_path, "ten", drop_second_repeats)
    assert len(cf.runs(d)) == 10
    for n in CLOSURE_ISSUES:
        assert_withheld(res, n)
        assert issue(res, n)["evidence"]["repeats_by_version"]["8.2.2"] == {"planned": 2, "valid": 1}


def test_3_of_20_runs_withholds_closure(tmp_path):
    d, res = case(tmp_path, "three", lambda d: cf.keep_only(d, {("8.2.1", 1), ("8.2.2", 1), ("fix", 1)}))
    assert len(cf.runs(d)) == 3
    for n in CLOSURE_ISSUES:
        assert_withheld(res, n)
        assert issue(res, n)["status"] == "partial_execution"


def test_no_runs_is_not_executed(tmp_path):
    d, res = case(tmp_path, "none", lambda d: cf.keep_only(d, set()))
    dec = res["decision"]
    assert dec["execution"]["status"] == "not_executed" and dec["scope_status"] == "incomplete"
    for n in CLOSURE_ISSUES:
        assert_withheld(res, n)
        assert issue(res, n)["status"] == "not_executed"


def test_missing_baseline_withholds_closure_and_leaves_attribution_unknown(tmp_path):
    d, res = case(tmp_path, "no-parent", lambda d: cf.drop_run(d, "pre-fix", 1), lambda d: cf.drop_run(d, "pre-fix", 2))
    for n in CLOSURE_ISSUES:
        assert_withheld(res, n)
        i = issue(res, n)
        assert i["attribution"]["merge"] == "unknown"
        assert any("pre-fix" in c for c in i["remaining_checks"])


# --------------------------------------------------------------------------------------------- rejected evidence
def test_run_on_the_wrong_revision_is_rejected(tmp_path):
    d, res = case(tmp_path, "wrong-rev", lambda d: cf.edit_run(d, "fix", 2, sha="0" * 40))
    rejected = res["decision"]["execution"]["rejected_runs"]
    assert any(r["version"] == "fix" and r["repeat"] == 2 and "revision" in r["reason"] for r in rejected)
    for n in CLOSURE_ISSUES:
        assert_withheld(res, n)
        assert issue(res, n)["evidence"]["repeats_by_version"]["fix"]["valid"] == 1


@pytest.mark.parametrize("relabel", [False, True], ids=["same-repeat-number", "relabelled-copy"])
def test_duplicate_runs_cannot_stand_in_for_a_missing_repeat(tmp_path, relabel):
    d, res = case(tmp_path, f"dup-{relabel}", lambda d: cf.duplicate_run(d, "fix", 1, 2, relabel=relabel))
    assert len(cf.runs(d)) == 20 and cf.observation_count(d) == 340  # the old counts looked complete
    assert res["decision"]["execution"]["duplicate_runs"]
    for n in CLOSURE_ISSUES:
        assert_withheld(res, n)
        assert issue(res, n)["evidence"]["repeats_by_version"]["fix"] == {"planned": 2, "valid": 1}
        assert "1 of 2" in res["drafts"][n]


def test_stale_observation_is_rejected(tmp_path):
    d, res = case(tmp_path, "stale", lambda d: cf.edit_observation(d, "fix", 2, "i3050_s2", spec_digest="0" * 64))
    assert any(o["experiment_id"] == "i3050_s2" and "stale" in o["reason"]
               for o in res["decision"]["execution"]["rejected_observations"])
    assert_withheld(res, 3050)
    assert_supported(res, 3024) and assert_supported(res, 3025)


# --------------------------------------------------------------------------------------------- missing observations
@pytest.mark.parametrize("missing,affected", [("i3050_s2", 3050), ("i3025_s1", 3025)])
def test_one_missing_observation_blocks_only_its_own_issue(tmp_path, missing, affected):
    d, res = case(tmp_path, f"obs-{missing}", lambda d: cf.drop_observation(d, "fix", 2, missing))
    assert len(cf.runs(d)) == 20 and cf.observation_count(d) == 339
    assert_withheld(res, affected)
    i = issue(res, affected)
    assert i["status"] == "partial_execution"
    assert i["evidence"]["repeats_by_version"]["fix"] == {"planned": 2, "valid": 1}
    assert any(m["experiment_id"] == missing and m["version"] == "fix" and m["repeat"] == 2 for m in i["evidence"]["missing"])
    assert "1 of 2" in res["drafts"][affected]
    for n in CLOSURE_ISSUES:
        if n != affected:  # an unrelated incomplete issue does not invalidate an independently complete one
            assert_supported(res, n)
    assert res["decision"]["scope_status"] == "incomplete"


# --------------------------------------------------------------------------------------------- disagreement
def test_disagreeing_repeats_require_review(tmp_path):
    d, res = case(tmp_path, "disagree", lambda d: cf.copy_observation(d, "i3050_s2", ("pre-fix", 1), ("fix", 2)))
    i = issue(res, 3050)
    assert i["status"] == "intermittent" and i["review_required"] and i["closure"] == "withheld"
    assert res["main"][3050]["action"] != CLOSURE
    draft = res["drafts"][3050]
    assert "related configuration" not in draft and not CLOSURE_WORDS.search(draft)
    assert "1 of 2" in draft or "disagree" in draft
    assert_supported(res, 3024) and assert_supported(res, 3025)


# --------------------------------------------------------------------------------------------- #3024 comment scenarios
def _comment_still_reproducible(d):
    for v in FIX_CONTAINING:
        for r in (1, 2):
            cf.copy_observation(d, "i3024_s5", ("pre-fix", 1), (v, r))


def test_comment_scenario_still_reproducible_is_mixed_evidence(tmp_path):
    d, res = case(tmp_path, "mixed", _comment_still_reproducible)
    i = issue(res, 3024)
    assert i["status"] == "mixed_evidence" and i["review_required"] and i["closure"] == "withheld"
    assert res["main"][3024]["action"] != CLOSURE
    c = next(c for c in i["contradictions"] if c["scenario_id"] == "i3024_s5")
    assert c["origin"] == "comment" and c["source_url"].startswith("https://github.com/pallets/click/issues/3024#issuecomment-")
    assert c["state"] == "STILL_REPRODUCIBLE"
    report_scenario = next(s for s in i["scenarios"] if s["scenario_id"] == "i3024_s1")
    assert report_scenario["state"] == "RESOLVED_FOR_SCENARIO"  # the complete finding for the report is preserved
    first = res["drafts"][3024].split("\n\n")[1]
    assert "Mixed evidence" in first and c["source_url"] in first
    assert not CLOSURE_WORDS.search(res["drafts"][3024])
    # shown prominently: in the decision section that precedes the recommendations, not only in the outcomes list
    md_decision = res["md"].split("## Recommendations")[0]
    assert "i3024_s5" in md_decision and "mixed_evidence" in md_decision
    assert_supported(res, 3050) and assert_supported(res, 3025)


def test_comment_scenario_intermittent_requires_review(tmp_path):
    d, res = case(tmp_path, "mixed-intermittent", lambda d: cf.copy_observation(d, "i3024_s5", ("pre-fix", 1), ("fix", 2)))
    i = issue(res, 3024)
    assert i["review_required"] and i["closure"] == "withheld" and res["main"][3024]["action"] != CLOSURE
    assert any(c["scenario_id"] == "i3024_s5" and c["state"] == "INTERMITTENT" for c in i["contradictions"])


def test_unsupported_comment_scenarios_are_listed(tmp_path):
    d, res = case(tmp_path, "complete-uncovered")
    i = issue(res, 3024)
    assert {u["scenario_id"] for u in i["uncovered_scenarios"]} == {"i3024_s2", "i3024_s3", "i3024_s4"}
    assert all(u["reason"] and u["origin"] == "comment" for u in i["uncovered_scenarios"])


# --------------------------------------------------------------------------------------------- #3050 attribution
def test_parent_to_merge_fix_is_attributed_to_the_pr(tmp_path):
    d, res = case(tmp_path, "positive-control")
    a = issue(res, 3050)["attribution"]
    assert a["merge"] == "fixed_by_pr"
    assert a["parent"]["status"] == "REPRODUCED" and a["merge_commit"]["status"] == "EXPECTED"


def test_working_parent_means_already_working_before_this_pr(tmp_path):
    def working_parent(d):
        for r in (1, 2):
            cf.copy_observation(d, "i3050_s2", ("fix", 1), ("pre-fix", r))
    d, res = case(tmp_path, "already-working", working_parent)
    i = issue(res, 3050)
    a = i["attribution"]
    assert a["merge"] == "already_working_before_pr"
    assert a["parent"]["status"] == "EXPECTED" and a["merge_commit"]["status"] == "EXPECTED"
    assert "8.2.2" in a["older_failures"]
    assert i["status"] == "resolved_before_pr"
    draft = res["drafts"][3050]
    assert "already" in draft and "before PR #3030" in draft
    assert "After PR #3030, the same configuration" not in draft
    assert res["decision"]["counts"]["attribution"]["already_working_before_pr"] == 1
    assert res["decision"]["counts"]["attribution"]["fixed_by_pr"] == 2
    assert res["decision"]["counts"]["closure_supported"] == 3  # closure for the scenario, credited to no PR for #3050


# --------------------------------------------------------------------------------------------- consistency
def test_every_surface_reads_the_same_decision(tmp_path):
    d, res = case(tmp_path, "surfaces", lambda d: cf.drop_observation(d, "fix", 2, "i3050_s2"))
    dec = res["decision"]
    for i in dec["issues"]:
        assert res["main"][i["number"]]["action"] == i["action"]
        assert f"#{i['number']}" in res["md"] and i["status"] in res["md"]
    cov = res["outcomes"]["coverage"]["counts"]
    assert cov["closure_supported"] == dec["counts"]["closure_supported"] == 2
    assert res["outcomes"]["decision"]["scope_status"] == dec["scope_status"]


def test_recomputation_after_interruption_is_byte_identical(tmp_path):
    d = cf.copy_click(tmp_path, "rerender")
    cf.drop_run(d, "fix", 2)
    cf.report_path(d)
    first = {p.name: p.read_bytes() for p in (d / "decision.json", d / "outcomes.json", d / "report.md")}
    first_drafts = cf.drafts(d)
    (d / "decision.json").unlink()  # an interrupted run that left only part of its output
    (d / "outcomes.json").write_text("{", encoding="utf-8", newline="\n")
    cf.report_path(d)
    assert {p: (d / p).read_bytes() for p in first} == first
    assert cf.drafts(d) == first_drafts


def test_synthetic_counterfactuals_are_labelled_on_every_surface(tmp_path):
    d, res = case(tmp_path, "labelled", lambda d: cf.drop_run(d, "fix", 2))
    assert res["decision"]["synthetic"]["label"] == "labelled"
    assert "Synthetic counterfactual" in res["md"] and "Synthetic counterfactual" in res["html"]
    assert all("Synthetic counterfactual" in text for text in res["drafts"].values())
    marker = json.loads((d / "COUNTERFACTUAL.json").read_text(encoding="utf-8"))
    assert marker["derived_from"] == "evidence/v2/click-3030/after_merge"


def test_cli_report_exit_status_marks_incomplete_scope(tmp_path, monkeypatch, capsys):
    from regression_replay import gitrepo
    from regression_replay.cli import main
    monkeypatch.setattr(gitrepo, "Repo", lambda path: cf.StubRepo())
    complete = cf.copy_click(tmp_path, "cli-complete")
    assert main(["investigation-report", str(complete), "--repo", str(tmp_path)]) == 0
    partial = cf.copy_click(tmp_path, "cli-partial")
    cf.drop_run(partial, "fix", 2)
    assert main(["investigation-report", str(partial), "--repo", str(tmp_path)]) == 4
    out = capsys.readouterr().out
    assert "scope incomplete" in out and "#3050" in out
