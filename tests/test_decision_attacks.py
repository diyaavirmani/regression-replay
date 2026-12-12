"""Ways to get closure (or two different answers) from altered or incomplete evidence, through the actual report path.

The first part is the independent reviewer's proposed tests, unchanged except for this docstring: counterfactuals on
copies of the recorded Click #3030 investigation that the code got wrong at 17dcdbe. The second part adds checks for
the same findings that the reviewer's cases do not isolate (the run folder, the evidence_dir, the approval time with
other precision and time zones, the plan's scope digest, and the missing-plan reason on every surface).

Every case runs on a disposable, labelled copy (tests/fixtures/counterfactuals.py); the recorded folder is never written.
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil

import pytest

from tests.fixtures import counterfactuals as cf

CLOSURE = "Evidence supports closure for the reported scenario"


def issue(dec, n):
    return next(i for i in dec["issues"] if i["number"] == n)


def finalize_and_report(d):
    res = cf.report_path(d)
    return res, res["decision"]


def copy_run(d, version, src_rep, dst_rep, **fields):
    data = cf.load(cf.run_path(d, version, src_rep))
    data.update(fields)
    p = cf.run_path(d, version, dst_rep)
    p.parent.mkdir(parents=True, exist_ok=True)
    cf.save(p, data)


# ------------------------------------------------------------------------------------------- duplicates and copies
def test_a_copy_without_a_start_time_cannot_fill_a_missing_repeat(tmp_path):
    """decision.ledger only de-duplicates runs that carry started_at; a copy with an empty started_at is counted."""
    d = cf.copy_click(tmp_path, "copy-no-start")
    copy_run(d, "fix", 1, 2, repeat=2, started_at="")  # fix run-2 replaced by run-1's observations
    _, dec = finalize_and_report(d)
    assert issue(dec, 3050)["closure"] == "withheld"


def test_a_copy_with_a_shifted_start_time_cannot_fill_a_missing_repeat(tmp_path):
    """The copy still names run-1 as its evidence_dir and finishes before it starts."""
    d = cf.copy_click(tmp_path, "copy-shifted")
    copy_run(d, "fix", 1, 2, repeat=2, started_at="2026-12-05T18:00:00.000+00:00")
    _, dec = finalize_and_report(d)
    assert issue(dec, 3050)["closure"] == "withheld"


# ------------------------------------------------------------------------------------------- the approved plan
def test_a_missing_plan_does_not_turn_half_the_runs_into_complete_evidence(tmp_path):
    d = cf.copy_click(tmp_path, "no-plan")
    (d / "plan.json").unlink()
    for p in cf.runs(d):
        if cf.load(p)["repeat"] == 2:
            shutil.rmtree(p.parent)  # 10 of 20 containers left
    _, dec = finalize_and_report(d)
    assert dec["scope_status"] != "complete"
    assert all(issue(dec, n)["closure"] != "supported" for n in (3024, 3050, 3025))


def test_an_edited_plan_no_longer_matches_its_approval(tmp_path):
    d = cf.copy_click(tmp_path, "plan-edited")
    plan = json.loads((d / "plan.json").read_text(encoding="utf-8"))
    plan.update(repeats=1, max_repeats=1)
    (d / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    for p in cf.runs(d):
        if cf.load(p)["repeat"] == 2:
            shutil.rmtree(p.parent)
    _, dec = finalize_and_report(d)
    assert all(issue(dec, n)["closure"] != "supported" for n in (3024, 3050, 3025))


def test_a_run_recorded_before_the_approval_is_stale(tmp_path):
    d = cf.copy_click(tmp_path, "before-approval")
    cf.edit_run(d, "fix", 2, started_at="2020-01-01T00:00:00.000+00:00", finished_at="2020-01-01T00:00:10.000+00:00")
    _, dec = finalize_and_report(d)
    assert issue(dec, 3050)["closure"] == "withheld"


# ------------------------------------------------------------------------------------------- run-level problems
@pytest.mark.parametrize("fields", [{"infrastructure": True, "problems": ["docker daemon restarted"]},
                                    {"problems": ["JUnit XML timestamp is outside this container's run window"]},
                                    {"timed_out": True, "exit_code": 137}])
def test_a_run_with_a_run_level_problem_cannot_support_closure(tmp_path, fields):
    """execute.py invalidates every observation of a run with a problem; the ledger must not trust them either."""
    d = cf.copy_click(tmp_path, "run-problem")
    cf.edit_run(d, "fix", 2, **fields)
    res, dec = finalize_and_report(d)
    assert issue(dec, 3050)["closure"] == "withheld"
    assert res["outcomes"]["coverage"]["execution_status"] == dec["execution"]["status"]


# ------------------------------------------------------------------------------------------- one loader for every surface
def test_finalize_and_the_regenerated_record_read_the_same_runs(tmp_path):
    """finalize validates run.json with pydantic (2.0 -> 2); report.render, regenerate.py and site/build.py feed the
    raw JSON to decision.ledger, which rejects a non-int repeat: the CLI supports closure, the dashboard withholds it."""
    from regression_replay.investigate import decision as dm
    d = cf.copy_click(tmp_path, "float-repeat")
    p = cf.run_path(d, "fix", 2)
    data = cf.load(p)
    data["repeat"] = 2.0
    cf.save(p, data)
    _, dec = finalize_and_report(d)
    raw = [cf.load(x) for x in cf.runs(d)]
    led = dm.ledger(cf.load(d / "investigation.json"), cf.load(d / "plan.json"), raw, cf.load(d / "approvals.json"))
    assert led["execution"]["status"] == dec["execution"]["status"]


def test_a_string_repeat_does_not_crash_after_the_decision_was_written(tmp_path, monkeypatch):
    from regression_replay import gitrepo
    from regression_replay.cli import main
    monkeypatch.setattr(gitrepo, "Repo", lambda path: cf.StubRepo())
    d = cf.copy_click(tmp_path, "string-repeat")
    p = cf.run_path(d, "fix", 2)
    data = cf.load(p)
    data["repeat"] = "2"
    cf.save(p, data)
    with contextlib.redirect_stdout(io.StringIO()):
        code = main(["investigation-report", str(d), "--repo", str(tmp_path)])
    assert code in (0, 4) and (d / "report.html").exists()


# ------------------------------------------------------------------------------------------- stale decision.json
def test_a_report_without_runs_never_shows_a_stored_closure(tmp_path, monkeypatch):
    from regression_replay.cli import main
    d = cf.copy_click(tmp_path, "runs-deleted")
    cf.report_path(d)
    shutil.rmtree(d / "executions")
    with contextlib.redirect_stdout(io.StringIO()):
        main(["investigation-report", str(d)])  # allowed without --repo once executions/ is gone
    md = (d / "report.md").read_text(encoding="utf-8")
    assert "Closure supported for 0 of" in md and "supports closure" not in md


# ------------------------------------------------------------------------------------------- wording
def test_execution_status_agrees_between_coverage_and_the_decision(tmp_path):
    d = cf.copy_click(tmp_path, "one-observation")
    cf.drop_observation(d, "fix", 2, "i3050_s2")
    res, dec = finalize_and_report(d)
    assert res["outcomes"]["coverage"]["execution_status"] == dec["execution"]["status"] == "partial"


def test_a_draft_does_not_say_a_repeat_did_not_run_when_only_an_observation_is_missing(tmp_path):
    d = cf.copy_click(tmp_path, "one-observation-draft")
    cf.drop_observation(d, "fix", 2, "i3050_s2")
    res, _ = finalize_and_report(d)
    assert "ran 1 of 2 planned repeats" not in res["drafts"][3050]


def test_a_withheld_issue_has_no_green_resolved_badge(tmp_path):
    d = cf.copy_click(tmp_path, "badge")
    cf.drop_observation(d, "fix", 2, "i3050_s2")
    res, _ = finalize_and_report(d)
    assert '<span class="tag ok">RESOLVED_FOR_SCENARIO</span> <code>i3050_s2</code>' not in res["html"]


def test_closure_is_not_credited_to_the_pr_when_its_merge_commit_could_not_run_the_experiment(tmp_path):
    d = cf.copy_click(tmp_path, "incompatible-merge")
    for rep in (1, 2):
        cf.edit_observation(d, "fix", rep, "i3050_s2", classification="incompatible", note="setup failed")
    rec = json.loads((d / "investigation.json").read_text(encoding="utf-8"))
    for r in rec["related"]:
        if r["number"] == 3050:
            r["state"] = "open"
    (d / "investigation.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    res, dec = finalize_and_report(d)
    assert "close this issue as fixed by #3030" not in res["drafts"][3050]


# =========================================================================================== additions
SUPPORTED = (3024, 3050, 3025)


def shift(stamp: str, hours: int) -> str:
    """The same ISO timestamp ``hours`` later (the recorded runs all started on 2026-12-05 between 16:00 and 18:00)."""
    hh = int(stamp[11:13]) + hours
    return f"{stamp[:11]}{hh:02d}{stamp[13:]}"


def test_a_complete_copy_still_supports_closure_on_every_check(tmp_path):
    """The reference: the recorded runs pass every new check (record, timing, folder, evidence_dir, run problems)."""
    d = cf.copy_click(tmp_path, "reference")
    _, dec = finalize_and_report(d)
    assert dec["execution"]["rejected_runs"] == [] and dec["execution"]["duplicate_runs"] == []
    assert dec["execution"]["status"] == "complete" and dec["checks_skipped"] == []
    assert all(issue(dec, n)["closure"] == "supported" for n in SUPPORTED)


def test_a_consistently_retimed_copy_is_caught_by_its_evidence_dir(tmp_path):
    """Both times moved by an hour, so the copy is neither a same-container duplicate nor out of order; it still
    names run-1 as the folder it was written to."""
    d = cf.copy_click(tmp_path, "copy-retimed")
    src = cf.load(cf.run_path(d, "fix", 1))
    copy_run(d, "fix", 1, 2, repeat=2, started_at=shift(src["started_at"], 1), finished_at=shift(src["finished_at"], 1))
    _, dec = finalize_and_report(d)
    i = issue(dec, 3050)
    assert i["closure"] == "withheld" and i["review_required"]
    assert any(r["version"] == "fix" and r["repeat"] == 2 and "evidence_dir" in r["reason"]
               for r in dec["execution"]["rejected_runs"])


def test_a_copy_filed_under_another_folder_is_caught_by_its_folder(tmp_path):
    """Every field rewritten to claim repeat 2, but the record sits in run-3/: the folder and the record disagree."""
    d = cf.copy_click(tmp_path, "copy-folder")
    src = cf.load(cf.run_path(d, "fix", 1))
    cf.drop_run(d, "fix", 2)
    copy_run(d, "fix", 1, 3, repeat=2, evidence_dir=src["evidence_dir"].replace("run-1", "run-2"),
             started_at=shift(src["started_at"], 1), finished_at=shift(src["finished_at"], 1))
    _, dec = finalize_and_report(d)
    assert issue(dec, 3050)["closure"] == "withheld"
    assert any(r["repeat"] == 2 and "folder" in r["reason"] for r in dec["execution"]["rejected_runs"])


def test_a_run_that_finishes_before_it_starts_is_contradictory(tmp_path):
    d = cf.copy_click(tmp_path, "time-reversed")
    r = cf.load(cf.run_path(d, "fix", 2))
    cf.edit_run(d, "fix", 2, started_at=r["finished_at"], finished_at=r["started_at"])
    _, dec = finalize_and_report(d)
    assert issue(dec, 3050)["closure"] == "withheld"
    assert any("finished before it started" in r["reason"] for r in dec["execution"]["rejected_runs"])


@pytest.mark.parametrize("repeat", [2.0, "2", True, None])
def test_a_malformed_repeat_is_rejected_the_same_way_on_every_surface(tmp_path, repeat):
    from regression_replay.investigate import decision as dm
    d = cf.copy_click(tmp_path, "malformed-repeat")
    p = cf.run_path(d, "fix", 2)
    cf.save(p, {**cf.load(p), "repeat": repeat})
    res, dec = finalize_and_report(d)
    assert issue(dec, 3050)["closure"] == "withheld"
    assert any(r["version"] == "fix" and "malformed" in r["reason"] for r in dec["execution"]["rejected_runs"])
    raw, folders = dm.read_runs(d)
    led = dm.ledger(cf.load(d / "investigation.json"), cf.load(d / "plan.json"), raw, cf.load(d / "approvals.json"),
                    folders=folders)
    assert led["execution"] == dec["execution"]


def test_the_approval_time_is_compared_across_precision_and_time_zones(tmp_path):
    """The recorded approval has whole seconds and +00:00; runs have milliseconds. An approval in the same second as
    the first run, written in another time zone, still comes before it; one second later it does not."""
    d = cf.copy_click(tmp_path, "approval-time")
    first = min(cf.load(p)["started_at"] for p in cf.runs(d))  # 2026-12-05T16:59:19.758+00:00
    approvals = cf.load(d / "approvals.json")
    hh, mm = int(first[11:13]), int(first[14:16])
    approvals[0]["approved_at"] = f"{first[:11]}{(hh + 5 + (mm + 30) // 60) % 24:02d}:{(mm + 30) % 60:02d}{first[16:19]}+05:30"
    (d / "approvals.json").write_text(json.dumps(approvals, indent=1), encoding="utf-8", newline="\n")
    _, dec = finalize_and_report(d)
    assert dec["execution"]["rejected_runs"] == [] and all(issue(dec, n)["closure"] == "supported" for n in SUPPORTED)
    later = f"{first[:17]}{int(first[17:19]) + 1:02d}+00:00"
    approvals[0]["approved_at"] = later
    (d / "approvals.json").write_text(json.dumps(approvals, indent=1), encoding="utf-8", newline="\n")
    _, dec = finalize_and_report(d)
    assert any("before the approval" in r["reason"] for r in dec["execution"]["rejected_runs"])
    assert dec["scope_status"] == "incomplete"


def test_the_scope_digest_is_recomputed_from_the_plan_exactly_as_the_approval_computed_it(tmp_path):
    """decision.plan_scope_digest (standard library) equals digest(InvestigationPlan.scope()), and reproduces the digest
    recorded for every committed plan (written before plans carried a profile fingerprint)."""
    from regression_replay.investigate import decision as dm
    from regression_replay.investigate.plan import InvestigationPlan
    from regression_replay.models import digest
    for p in sorted(cf.ROOT.glob("evidence/v2/*/*/plan.json")):
        rec = cf.load(p.parent / "investigation.json")
        assert dm.plan_scope_digest(cf.load(p)) == rec["plan"]["scope_digest"], p
    plan = InvestigationPlan.model_validate({**cf.load(cf.CLICK / "plan.json"), "profile_fingerprint": "f" * 64})
    raw = json.loads(plan.model_dump_json())
    assert dm.plan_scope_digest(raw) == digest(plan.scope())
    edited = InvestigationPlan.model_validate({**raw, "repeats": 1, "max_repeats": 1, "max_executions": 0})
    assert dm.plan_scope_digest(json.loads(edited.model_dump_json())) == digest(edited.scope()) != digest(plan.scope())


def test_a_plan_that_disagrees_with_the_investigation_record_is_not_approved(tmp_path):
    d = cf.copy_click(tmp_path, "plan-mismatch")
    plan = cf.load(d / "plan.json")
    plan["time_budget_s"] = plan["time_budget_s"] + 1  # any edit changes the scope the approval was given for
    (d / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8", newline="\n")
    _, dec = finalize_and_report(d)
    assert dec["approval"]["approved"] is False and dec["execution"]["accepted_runs"] == 0
    assert all(issue(dec, n)["closure"] == "withheld" for n in SUPPORTED)


def test_a_missing_plan_is_named_on_every_surface(tmp_path, monkeypatch, capsys):
    """All 20 runs present: without plan.json nothing can be checked against the approved plan, so closure is
    withheld and the reason is on the CLI, in report.md, report.html and every draft, not only in decision.json."""
    from regression_replay import gitrepo
    from regression_replay.cli import main
    monkeypatch.setattr(gitrepo, "Repo", lambda path: cf.StubRepo())
    d = cf.copy_click(tmp_path, "no-plan-surfaces")
    (d / "plan.json").unlink()
    capsys.readouterr()
    code = main(["investigation-report", str(d), "--repo", str(tmp_path)])
    out = capsys.readouterr().out
    dec = cf.load(d / "decision.json")
    assert code == 4 and dec["scope_status"] == "incomplete" and "plan" in dec["checks_skipped"]
    assert dec["counts"]["closure_supported"] == 0 and dec["plan"]["repeats"] == 2  # 20 approved executions / 10 versions
    drafts = cf.drafts(d)
    surfaces = {"cli": out, "md": (d / "report.md").read_text(encoding="utf-8"),
                "html": (d / "report.html").read_text(encoding="utf-8"), **{f"draft {n}": drafts[n] for n in SUPPORTED}}
    for name, text in surfaces.items():
        assert "plan.json is missing" in text, name
        assert "supports closure" not in text.split("## Recommendations")[0], name


def test_without_a_plan_the_planned_repeats_come_from_the_approved_budget(tmp_path):
    """plan.json gone and every repeat-2 run removed: the 10 runs left are half of the 20 approved executions, not a
    complete set of one repeat each (the highest recorded repeat is never taken as the plan)."""
    d = cf.copy_click(tmp_path, "no-plan-half-runs")
    (d / "plan.json").unlink()
    for p in cf.runs(d):
        if cf.load(p)["repeat"] == 2:
            shutil.rmtree(p.parent)
    _, dec = finalize_and_report(d)
    assert dec["plan"]["repeats"] == 2
    assert dec["execution"]["status"] == "partial" and dec["execution"]["planned_runs"] == 20


def test_a_run_problem_marks_every_observation_of_that_run_invalid(tmp_path):
    d = cf.copy_click(tmp_path, "run-problem-slots")
    cf.edit_run(d, "fix", 2, problems=["docker daemon restarted"])
    res, dec = finalize_and_report(d)
    for n in SUPPORTED:
        i = issue(dec, n)
        assert i["closure"] == "withheld"
        assert any(m["version"] == "fix" and m["repeat"] == 2 and m["state"] == "invalid"
                   and "docker daemon restarted" in m["note"] for m in i["evidence"]["missing"])
    assert dec["execution"]["runs_without_problems"] == 19
    assert res["outcomes"]["coverage"]["counts"]["valid_container_runs"] == 19


def test_a_report_rendered_after_a_run_was_removed_recomputes_the_decision(tmp_path):
    from regression_replay.investigate.report import write
    d = cf.copy_click(tmp_path, "run-removed")
    cf.report_path(d)
    assert "Closure supported for 3 of" in (d / "report.md").read_text(encoding="utf-8")
    cf.drop_run(d, "fix", 2)
    write(d)
    md = (d / "report.md").read_text(encoding="utf-8")
    assert "Closure supported for 0 of" in md and "does not match the recorded runs" in md


def test_a_withheld_issue_is_qualified_in_the_markdown_outcomes(tmp_path):
    d = cf.copy_click(tmp_path, "md-qualified")
    cf.drop_observation(d, "fix", 2, "i3050_s2")
    res, _ = finalize_and_report(d)
    line = next(x for x in res["md"].splitlines() if x.startswith("- i3050_s2 "))
    assert "RESOLVED_FOR_SCENARIO" in line and "closure withheld for #3050" in line
    supported = next(x for x in res["md"].splitlines() if x.startswith("- i3025_s1 "))
    assert "closure withheld" not in supported


def test_a_draft_reports_the_repeat_that_ran_and_what_it_did_not_record(tmp_path):
    d = cf.copy_click(tmp_path, "draft-counts")
    cf.drop_observation(d, "fix", 2, "i3050_s2")
    res, _ = finalize_and_report(d)
    draft = res["drafts"][3050]
    assert "repeat 2 ran" in draft and "i3050_s2" in draft and "1 of 2" in draft
    gone = cf.copy_click(tmp_path, "draft-counts-run")
    cf.drop_run(gone, "fix", 2)
    assert "ran 1 of 2 planned repeats" in finalize_and_report(gone)[0]["drafts"][3050]  # a run that did not happen


def test_closure_without_the_merge_commit_is_credited_to_no_pr(tmp_path):
    """The scenario is resolved on the later versions that contain the PR, so closure stands, but the merge commit
    could not run the experiment: the draft names no PR as the fix and says why."""
    d = cf.copy_click(tmp_path, "incompatible-merge-wording")
    for rep in (1, 2):
        cf.edit_observation(d, "fix", rep, "i3050_s2", classification="incompatible", note="setup failed")
    rec = cf.load(d / "investigation.json")
    next(r for r in rec["related"] if r["number"] == 3050)["state"] = "open"
    (d / "investigation.json").write_text(json.dumps(rec, indent=1), encoding="utf-8", newline="\n")
    res, dec = finalize_and_report(d)
    i = issue(dec, 3050)
    assert i["closure"] == "supported" and i["attribution"]["merge"] == "unknown" and i["review_required"]
    draft = res["drafts"][3050]
    assert "fixed by #3030" not in draft and "After PR #3030" not in draft
    assert "close this issue as resolved for the tested scenario" in draft
    assert "could not run on the PR's merge commit" in draft
