"""Reports separate text overlap, the observed failure and the verdict, and show what SIE contributed."""
import json
import re
from pathlib import Path

from regression_replay.report import (SCORE_NOTE, input_overlap, observed_failure, render_html, render_markdown,
                                      verdict_headline)

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "evidence"
BUNDLES = sorted(p for p in EVIDENCE.iterdir() if p.is_dir() and (p / "plan.json").exists())

CLAIM = {"triggering_input": 'a record {"_id": 1, "value": {"$date": null}}'}


def candidate(**kw):
    base = dict(id="junit:a.T.t", selector="a.T#t", framework="junit5", path="T.java", container="a.T", name="t")
    base.update(kw)
    return base


def side(side, status, match=None, line="", message="", where="T.java:10", problems=()):
    outcome = {"failure_location": where, "failing_line": line, "failure_message": message} if status == "failed" else {}
    return {"side": side, "status": status, "failure_match": match, "problems": list(problems), "outcome": outcome,
            "failure_match_reason": None if match is None else ("the claimed symptom" if match else
                                                                  "the failing assertion does not concern the claimed observable")}


def test_terms_elsewhere_in_the_test_are_overlap_not_evidence():
    # The test sets up the reported input, but the assertion that fails on the baseline checks something else.
    cand = candidate(context='doc = {"_id": 1, "value": {"$date": null}}', assertions=["assertThrows(IllegalArgumentException.class, load)"])
    overlap = input_overlap(CLAIM, cand)
    assert overlap["status"] == "all" and overlap["present"] == ["_id", "value", "$date"]
    runs = [side("baseline", "failed", False, line="var e = assertThrows(", message="Expected IllegalArgumentException to be thrown"),
            side("baseline", "failed", False, line="var e = assertThrows(", message="Expected IllegalArgumentException to be thrown"),
            side("candidate", "passed"), side("candidate", "passed")]
    observed = observed_failure(runs, overlap["present"] + overlap["missing"])
    assert observed["status"] == "different condition"
    assert observed["detail"].endswith("mention none of the reported input values")
    headline = verdict_headline("UNVERIFIED", runs, [])
    assert "different condition" in headline and "red-to-green" in headline
    assert "cover" not in headline


def test_failing_assertion_that_names_an_input_value_is_reported_as_such():
    runs = [side("baseline", "failed", False, line='assertEquals("$date", key)', message="expected: <$date> but was: <x>")]
    assert observed_failure(runs, ["_id", "$date"])["detail"].endswith("mention $date")


def test_overlap_matches_whole_values_only():
    overlap = input_overlap(CLAIM, candidate(context='Map.of("$dateTime", 1, "_identity", 2, "values", 3)'))
    assert overlap["status"] == "none" and overlap["present"] == []
    assert input_overlap({"triggering_input": "no literals here"}, candidate())["status"] == "not assessed"
    some = input_overlap(CLAIM, candidate(context='Map.of("$date", 1)'))
    assert some["status"] == "some" and some["missing"] == ["_id", "value"]


def test_observed_failure_states():
    assert observed_failure([], [])["status"] == "not run"
    assert observed_failure([side("baseline", "passed")], [])["status"] == "no failure"
    assert observed_failure([side("baseline", "failed", True, problems=["stale"])], [])["status"] == "invalid"
    assert observed_failure([side("baseline", "failed", True), side("baseline", "passed")], [])["status"] == "inconsistent"
    assert observed_failure([side("baseline", "failed", True), side("baseline", "failed", False)], [])["status"] == "inconsistent"
    assert observed_failure([side("baseline", "failed", True)], ["$date"])["status"] == "matches claim"


def test_unverified_headline_follows_the_recorded_runs():
    f, p = "failed", "passed"
    assert verdict_headline("UNVERIFIED", [], []).startswith("No test was executed")
    assert "invalid" in verdict_headline("UNVERIFIED", [side("baseline", f, True), side("candidate", p)], ["selector differs"])
    assert "invalid" in verdict_headline("UNVERIFIED", [side("baseline", f, True, problems=["x"]), side("candidate", p)], [])
    assert verdict_headline("UNVERIFIED", [side("baseline", f, False), side("candidate", f, False)], []).startswith("Both revisions fail")
    assert verdict_headline("UNVERIFIED", [side("baseline", p), side("candidate", f, False)], []).startswith("The baseline passes")
    assert "do not agree" in verdict_headline("UNVERIFIED", [side("baseline", f, False), side("baseline", p), side("candidate", p)], [])
    assert verdict_headline("VERIFIED", [], []).startswith("The same test fails on the baseline for the claimed reason")


def bundle(prefix):
    return next(b for b in BUNDLES if b.name.startswith(prefix))


def test_committed_231_sie_report_explains_the_refusal():
    run = bundle("kestra-231-blind-sie")
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    attempt = report["attempts"][0]
    assert report["final_verdict"] == "UNVERIFIED"
    assert attempt["overlap"]["status"] == "all"
    assert attempt["observed"]["status"] == "different condition"
    assert report["headline"] == verdict_headline("UNVERIFIED", attempt["runs"], [])
    assert "different condition" in report["headline"]
    html, md = (run / "report.html").read_text(encoding="utf-8"), (run / "report.md").read_text(encoding="utf-8")
    for text in (html, md):
        assert "Text overlap" in text and "Observed failure" in text and "different condition" in text
        assert "Input coverage" not in text and "input coverage" not in text
    assert "does not show that its failing assertion exercised this input" in html


def recorded_sie_ranking(run: Path, attempt_no: int) -> dict:
    rankings = [r for r in json.loads((run / "rankings.json").read_text(encoding="utf-8")) if r["strategy"] == "sie"]
    return next(r for r in rankings if bool(r.get("excluded")) == (attempt_no > 1))


def test_sie_panel_appears_exactly_for_sie_selected_attempts_with_recorded_values():
    sie_led = 0
    for run in BUNDLES:
        report = json.loads((run / "report.json").read_text(encoding="utf-8"))
        html = (run / "report.html").read_text(encoding="utf-8")
        for attempt in report["attempts"]:
            att = attempt["attempt"]
            if not att["selected_by"].startswith("sie"):
                assert attempt["sie"] is None
                continue
            sie_led += 1
            ranking = recorded_sie_ranking(run, att["attempt"])
            panel = attempt["sie"]
            assert panel["model"] == ranking["model"]
            assert panel["ranked"] == ranking["candidate_count"]
            assert panel["discovered"] == len(json.loads((run / "pool.json").read_text(encoding="utf-8"))["candidates"])
            assert panel["selected"] == att["candidate_id"] == ranking["entries"][0]["candidate_id"]
            assert [(e["id"], e["score"]) for e in panel["top"]] == [(e["candidate_id"], e["score"]) for e in ranking["entries"][:3]]
            assert panel["credits"] == ranking["usage"]["credits_charged"]
            assert panel["input_tokens"] == ranking["usage"]["input_tokens"]
            assert panel["latency_ms"] == ranking["latency_ms"]
            assert panel["verdict"] == attempt["decision"]["verdict"]
            assert panel["supported"].startswith("yes" if panel["verdict"] == "VERIFIED" else "no")
            assert "Selected by the Superlinked Inference Engine" in html and SCORE_NOTE in html
            for e in panel["top"]:
                assert f"<td class='mono'>{e['score']}</td>" in html
        if not any(a["sie"] for a in report["attempts"]):
            assert "Selected by the Superlinked Inference Engine" not in html
    assert sie_led == 3


def test_scores_are_never_presented_as_percentages_or_probabilities():
    for run in BUNDLES:
        report = json.loads((run / "report.json").read_text(encoding="utf-8"))
        for text in (render_html(report), render_markdown(report)):
            visible = re.sub(r"<style>.*?</style>", "", text, flags=re.S).replace(SCORE_NOTE, "")
            assert not re.search(r"probabilit|confidence", visible, re.I), run.name
            assert not re.search(r"\d\s?%", visible), run.name
