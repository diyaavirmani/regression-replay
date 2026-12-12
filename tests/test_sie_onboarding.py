"""CLI onboarding for SIE in ``rr investigate``: the mode help, the mode line, the stop message, and guards that keep
the with-SIE and without-SIE arms of the comparison the right way round.

Everything is offline. No request reaches SIE (the only live-mode services here have no key and a transport that
fails the test if it is ever called), no Docker, and no ../workspaces clones.
"""
import argparse
import json
import re
from pathlib import Path

import pytest

from regression_replay import cli
from regression_replay.investigate import cli as v2cli
from regression_replay.investigate import discovery as disc
from regression_replay.investigate.ingest import PullRecord
from regression_replay.investigate.sie import SieBudget, SieService
from regression_replay.models import digest
from regression_replay.policy import Approval, AuditLog, Policy
from regression_replay.ranking import SieClient

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "benchmarks" / "v2"
FAKE_KEY = "sk-onboarding-fake-key-0123456789abcdef"
MODES = ("recorded", "live", "plan", "off")


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _refuse(*args, **kwargs):
    raise AssertionError("a test tried to send an SIE request")


# ---------------------------------------------------------------- (a) help text


def test_sie_help_names_and_explains_all_four_modes(capsys):
    sub = argparse.ArgumentParser(prog="rr").add_subparsers(dest="command")
    v2cli.register(sub)
    action = next(a for a in sub.choices["investigate"]._actions if a.dest == "sie")
    assert action.default == "recorded" and set(action.choices) == set(MODES)
    with pytest.raises(SystemExit) as stop:
        cli.main(["investigate", "--help"])
    assert stop.value.code == 0
    text = _flat(capsys.readouterr().out)
    for phrase in ("recorded (default): replay saved responses from --sie-store", "sends nothing and needs no API key",
                   "live: send requests within the --sie-budget", "rr sie-approve", "spends credits",
                   "plan: estimation only", "estimated credits and sends nothing",
                   "off: no SIE; BM25 ranking and deterministic fallbacks, labelled"):
        assert phrase in text, phrase


# ---------------------------------------------------------------- (b) stop message


def _missing_recording_service(store: Path) -> SieService:
    sie = SieService("recorded", store)
    sie.list_models()
    vectors, call = sie.encode("discovery.recall", [("pr", "flag_value default")], is_query=True, purpose="embed the PR")
    assert vectors is None and call.status == "missing_recording"
    return sie


def test_stop_message_names_stage_store_and_options(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)   # the example comes from the published recordings, as when rr runs from the repository
    store = tmp_path / "recordings"
    msg = v2cli.sie_stop_message(_missing_recording_service(store), store)
    assert msg.startswith("Stopped: SIE stage discovery.recall has no recorded response")
    assert f"Store searched: {store} (the directory does not exist)" in msg
    assert "Stages without a recording: availability.models, discovery.recall" in msg
    for needle in ("--sie off", "--sie plan", "--sie-store", "--sie live --sie-budget", "rr sie-approve",
                   "--sie-store evidence/v2/click-3030/sie --snapshots evidence/v2/click-3030/github --offline",
                   "exact request", "--max-issues", "--perspective"):
        assert needle in msg, needle
    assert "published recordings: evidence/v2/click-3030/sie, evidence/v2/humanize-479/sie" in msg
    assert "Nothing was switched to BM25 or to another mode" in msg
    assert "No request was sent to SIE and no credits were spent" in msg


def test_stop_message_counts_recordings_in_a_store_for_another_run(tmp_path):
    store = tmp_path / "other-run"
    store.mkdir()
    (store / "0123456789abcdef01234567.json").write_text("{}", encoding="utf-8", newline="\n")
    msg = v2cli.sie_stop_message(_missing_recording_service(store), store, published=tmp_path / "no-published")
    assert f"Store searched: {store} (1 recording, none for this exact request)" in msg
    placeholder = tmp_path / "no-published" / "<case>"
    assert f"--sie-store {(placeholder / 'sie').as_posix()} --snapshots {(placeholder / 'github').as_posix()} --offline" in msg
    assert "published recordings:" not in msg


def test_stop_message_is_only_for_missing_recordings_and_blocked_live_calls(tmp_path):
    assert v2cli.sie_stop_message(SieService("recorded", tmp_path), tmp_path) is None   # nothing failed
    sie = SieService("recorded", tmp_path)
    sie._request("discovery.rerank", "rerank", "m", "/v1/score/m", {"q": 1}, items=1, chars=1, purpose="p")
    sie._invalid(sie.calls[-1], "bad payload")
    assert v2cli.sie_stop_message(sie, tmp_path) is None   # other failures keep the SieRequiredError text


def test_live_without_key_sends_nothing_and_says_how_to_get_approval(tmp_path, monkeypatch):
    monkeypatch.delenv("SIE_API_KEY", raising=False)
    budget = SieBudget(max_calls=5, max_input_chars=10_000, max_estimated_credits=100,
                       models=["Qwen/Qwen3-Embedding-4B"], stages=["discovery"])
    policy = Policy(AuditLog(tmp_path / "audit.jsonl", "x"),
                    [Approval(scope_digest=digest(budget.scope()), plan_run_id="s", approved_by="h", approved_at="t",
                              channel="c")])
    sie = SieService("live", tmp_path / "sie", SieClient(api_key="", opener=_refuse), policy, budget,
                     ledger=tmp_path / "budget.ledger.jsonl")
    vectors, call = sie.encode("discovery.recall", [("pr", "text")], is_query=True, purpose="embed the PR")
    assert vectors is None and call.status == "not_approved" and "SIE_API_KEY is not set" in call.error
    with pytest.raises(disc.SieRequiredError):
        disc._require(sie, call, "discovery.recall")
    msg = v2cli.sie_stop_message(sie, tmp_path / "sie", "runs/budget.json")
    assert msg.startswith("Stopped: the SIE request for stage discovery.recall was not sent "
                          "(not_approved: SIE_API_KEY is not set")
    assert "No request was sent to SIE and no credits were spent" in msg and "Nothing was switched to BM25" in msg
    assert 'rr sie-approve --budget runs/budget.json --by "<name>" --channel <how>' in msg
    assert "--sie off" in msg and "--sie plan" in msg and "--sie-store" in msg
    assert not (tmp_path / "budget.ledger.jsonl").exists() and not (tmp_path / "sie").exists()


def test_live_without_budget_stops_before_any_request(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SIE_API_KEY", FAKE_KEY)
    out = tmp_path / "out"
    code = cli.main(["investigate", "https://github.com/pallets/click/pull/3030", "--repo", str(tmp_path),
                     "--out", str(out), "--sie", "live"])
    captured = capsys.readouterr()
    assert code == 2 and not out.exists()
    assert "SIE mode: live." in captured.out and "API key read from SIE_API_KEY, never printed" in captured.out
    assert "No SIE request was sent and no credits were spent" in captured.err and "rr sie-approve" in captured.err
    assert FAKE_KEY not in captured.out + captured.err


def test_recorded_investigation_with_empty_store_stops_with_exit_3(tmp_path, monkeypatch, capsys):
    """End to end on the committed Click snapshots: discovery stops before the repository is read."""
    monkeypatch.setenv("SIE_API_KEY", FAKE_KEY)
    store, out = tmp_path / "empty-store", tmp_path / "out"
    code = cli.main(["investigate", "https://github.com/pallets/click/pull/3030", "--repo", str(tmp_path),
                     "--out", str(out), "--sie-store", str(store),
                     "--snapshots", str(ROOT / "evidence" / "v2" / "click-3030" / "github"), "--offline"])
    text = capsys.readouterr().out
    assert code == 3
    assert text.startswith(f"SIE mode: recorded. Replays saved responses from {store}")
    assert "Stopped: SIE stage discovery.recall has no recorded response" in text and str(store) in text
    assert not (out / "investigation.json").exists() and not store.exists()
    assert FAKE_KEY not in text


# ---------------------------------------------------------------- (c) recorded mode never falls back silently


def _pr() -> PullRecord:
    return PullRecord(owner="acme", repo="widget", number=10, url="https://github.com/acme/widget/pull/10",
                      title="Fix flag_value default handling", body="flag_value with default=False returns a string",
                      author="dev", created_at="2026-01-01T00:00:00Z", merged_at="2026-01-02T00:00:00Z",
                      base_sha="b" * 40, head_sha="h" * 40, merge_sha="m" * 40, base_ref="main", symbols=["flag_value"])


def _candidates() -> disc.Discovery:
    d = disc.Discovery()
    for n, title in ((1, "flag_value default returns string"), (2, "flag_value ignored with envvar"),
                     (3, "help text wraps badly"), (4, "default False becomes 'False'")):
        d.candidates.append({"number": n, "title": title, "body": title, "state": "open", "state_reason": None,
                             "created_at": "2025-12-01T00:00:00Z", "closed_at": None, "author": "u",
                             "url": f"https://github.com/acme/widget/issues/{n}", "sources": ["time window"]})
    return d


def test_recorded_mode_with_empty_store_reports_missing_recording(tmp_path):
    store = tmp_path / "sie"
    sie = SieService("recorded", store)
    scores, call = sie.score("discovery.rerank", "query", [("1", "a"), ("2", "b")], None, purpose="rerank")
    assert scores is None
    assert call.status == "missing_recording" and call.mode == "recorded" and call.error
    assert sie.summary()["live_requests"] == 0 and sie.summary()["recorded_reused"] == 0
    assert not store.exists()   # a recorded run never writes a recording
    with pytest.raises(disc.SieRequiredError, match="Nothing was switched to BM25"):
        disc._require(sie, call, "discovery.rerank")


def test_recorded_discovery_stops_instead_of_presenting_bm25_as_sie(tmp_path):
    d, sie = _candidates(), SieService("recorded", tmp_path / "sie")
    with pytest.raises(disc.SieRequiredError):
        disc.rank(d, _pr(), sie)
    assert d.strategy == "bm25" and not d.related
    assert not any("dense" in c or "rerank" in c for c in d.candidates)
    assert [c.status for c in sie.calls] == ["missing_recording"]


def test_allowed_fallback_is_labelled_bm25_never_sie(tmp_path):
    d, sie = _candidates(), SieService("recorded", tmp_path / "sie", allow_fallback=True)
    disc.rank(d, _pr(), sie)
    disc.relate(d, _pr())
    assert d.strategy == "bm25"
    assert "SIE dense recall unavailable; the shortlist uses BM25" in d.notes
    assert any(n.startswith("SIE rerank unavailable (missing_recording)") for n in d.notes)
    assert d.related and all(any("BM25" in r and "needs review" in r for r in rel.relationships) for rel in d.related)
    assert not any("SIE" in r for rel in d.related for r in rel.relationships)
    assert all(c.status == "missing_recording" for c in sie.calls)


# ---------------------------------------------------------------- (d) the mode line never shows the key


def test_mode_line_never_contains_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SIE_API_KEY", FAKE_KEY)
    for mode in MODES:
        line = v2cli.sie_mode_line(mode, tmp_path / "sie", "runs/budget.json")
        assert FAKE_KEY not in line and FAKE_KEY[:12] not in line
        assert line.startswith(f"SIE mode: {mode}.") and str(tmp_path / "sie") in line and "\n" not in line
        if mode == "live":
            assert "API key read from SIE_API_KEY, never printed" in line and "spends credits" in line
        else:
            assert "no API key needed" in line and "sends nothing" in line
    assert "BM25" in v2cli.sie_mode_line("off", tmp_path, None)
    assert "estimated credits" in v2cli.sie_mode_line("plan", tmp_path, None)


# ---------------------------------------------------------------- (e) the comparison arms are not reversed


def _load():
    return json.loads((V2 / "sie_comparison.json").read_text(encoding="utf-8")), json.loads((V2 / "results.json").read_text(encoding="utf-8"))


def _arm_mismatches(comparison: dict, results: dict) -> list[str]:
    problems = []
    for case, row in comparison["cases"].items():
        for arm in ("with_sie", "without_sie"):
            ref, got = results["cases"][case][f"{arm}/after_merge"], row[arm]
            if len(got["related"]) != ref["discovery"]["related"]:
                problems.append(f"{case} {arm} related")
            if got["experiments"] != ref["experiments"]:
                problems.append(f"{case} {arm} experiments")
            if got["selected"] != ref["selected"]:
                problems.append(f"{case} {arm} selected")
            if got["sie_mode"] != ref["sie"]["mode"]:
                problems.append(f"{case} {arm} mode")
    return problems


def test_comparison_arms_match_results_and_are_not_swapped():
    comparison, results = _load()
    assert set(comparison["cases"]) == set(results["cases"]) and len(comparison["cases"]) == 3
    assert _arm_mismatches(comparison, results) == []
    for case, row in comparison["cases"].items():
        assert row["with_sie"]["sie_mode"] == "recorded" and row["without_sie"]["sie_mode"] == "off", case
        assert results["cases"][case]["with_sie/after_merge"]["sie"]["mode"] == "recorded"
        assert results["cases"][case]["without_sie/after_merge"]["sie"]["mode"] == "off"
        assert row["with_sie"]["live_requests"] == 0 and row["without_sie"]["live_requests"] == 0
    swapped = {"cases": {case: {**row, "with_sie": row["without_sie"], "without_sie": row["with_sie"]}
                         for case, row in comparison["cases"].items()}}
    flagged = _arm_mismatches(swapped, results)
    for case in comparison["cases"]:
        assert any(p.startswith(case + " with_sie") for p in flagged), case   # a swap is caught in every case


def test_click_sie_found_more_reports_with_equal_targets_selected():
    comparison, results = _load()
    row = comparison["cases"]["click-3030"]
    w, wo = results["cases"]["click-3030"]["with_sie/after_merge"], results["cases"]["click-3030"]["without_sie/after_merge"]
    assert len(row["with_sie"]["related"]) == w["discovery"]["related"] == 21
    assert len(row["without_sie"]["related"]) == wo["discovery"]["related"] == 18
    assert len(row["with_sie"]["related"]) > len(row["without_sie"]["related"])
    assert len(row["targets_selected_with_sie"]) == len(row["targets_selected_without_sie"]) == 4
    assert w["discovery"]["targets_in_investigated"] == wo["discovery"]["targets_in_investigated"] == 4
    assert (row["with_sie"]["experiments"], row["without_sie"]["experiments"]) == (17, 14)
    assert row["related_only_with_sie"] == [3069, 3071, 3084, 3085] and row["related_only_without_sie"] == [2992]
    assert row["selected_only_with_sie"] == [3084, 3085] and row["selected_only_without_sie"] == [2514, 2610]


def test_sie_doc_figures_follow_the_committed_comparison():
    comparison, results = _load()
    doc = (ROOT / "docs" / "sie-integration.md").read_text(encoding="utf-8")
    row = comparison["cases"]["click-3030"]
    w, wo = row["with_sie"], row["without_sie"]
    tw, two, targets = len(row["targets_selected_with_sie"]), len(row["targets_selected_without_sie"]), len(row["targets"])

    def issues(numbers):
        return ", ".join(f"#{n}" for n in numbers)
    assert f"| Related reports | {len(w['related'])} | {len(wo['related'])} |" in doc
    assert f"| Labelled targets selected | {tw} of {targets} | {two} of {targets} |" in doc
    assert f"| Experiments planned | {w['experiments']} | {wo['experiments']} |" in doc
    assert f"| Related only in this arm | {issues(row['related_only_with_sie'])} | {issues(row['related_only_without_sie'])} |" in doc
    assert f"| Selected only in this arm | {issues(row['selected_only_with_sie'])} | {issues(row['selected_only_without_sie'])} |" in doc
    humanize = comparison["cases"]["humanize-479"]
    assert humanize["targets_selected_with_sie"] == [524] and humanize["targets_selected_without_sie"] == [524, 534]
    assert "found 1 of 2 targets" in doc and "(2 of 2)" in doc and "#534" in doc
    assert comparison["cases"]["kestra-231"]["targets_selected_with_sie"] == \
        comparison["cases"]["kestra-231"]["targets_selected_without_sie"] == [216]
    assert all(r["experimental_stages_ablation"][k] for r in results["cases"].values()
               for k in ("same_selection", "same_experiments", "same_plan_digest"))
    top1 = json.loads((ROOT / "benchmarks" / "results" / "metrics.json").read_text(encoding="utf-8"))["top1_agreement"]
    assert f"same first test on {top1['same_top1']} of {top1['queries']} queries" in doc
