"""Every SIE mode of the V2 service and every way an SIE stage can fail, with fakes only.

No request reaches SIE: live-mode services use scripted transports (tests.test_sie_reliability) or a client that fails
the test when called. A failed SIE stage is never presented as a successful result, and a corrupt spend ledger stops
new spending.
"""
import json
import socket

import pytest

from regression_replay.investigate import cli as v2cli
from regression_replay.investigate import discovery as disc
from regression_replay.investigate.sie import SieBudget, SieService
from regression_replay.models import digest
from regression_replay.policy import Approval, AuditLog, Policy
from tests.test_sie_reliability import KEY, Clock, Response, Script, client, http_error
from tests.unit.test_retrieval import _discovery, _pr

ITEMS = [("1", "flag_value default returns a string"), ("2", "help text wraps")]
SCORES = {"scores": [{"item_id": "1", "score": 0.91}, {"item_id": "2", "score": 0.12}], "usage": {"credits_charged": 2}}


def budget(**kw) -> SieBudget:
    data = dict(max_calls=5, max_input_chars=100_000, max_estimated_credits=1000, models=["Qwen/Qwen3-Reranker-4B",
                "Qwen/Qwen3-Embedding-4B"], stages=["discovery", "execution"])
    data.update(kw)
    return SieBudget(**data)


def live(tmp_path, steps=(), b=None, ledger_text=None, **kw) -> tuple[SieService, Script]:
    b = b or budget()
    policy = Policy(AuditLog(tmp_path / "audit.jsonl", "x"),
                    [Approval(scope_digest=digest(b.scope()), plan_run_id="sie-budget", approved_by="h",
                              approved_at="t", channel="test")])
    script = Script(*steps)
    ledger = tmp_path / "budget.ledger.jsonl"
    if ledger_text is not None:
        ledger.write_text(ledger_text, encoding="utf-8", newline="\n")
    return SieService("live", tmp_path / "store", client(script, Clock()), policy, b, ledger=ledger, **kw), script


def score(sie):
    return sie.score("discovery.rerank", "query", ITEMS, None, purpose="rerank")


# ---------------------------------------------------------------- the four modes


def test_off_sends_nothing_and_says_so(tmp_path):
    sie = SieService("off", tmp_path / "store")
    scores, call = score(sie)
    assert scores is None and call.status == "skipped" and "deterministic fallback" in call.error
    assert not sie.enabled() and not (tmp_path / "store").exists()


def test_plan_counts_the_exact_request_and_sends_nothing(tmp_path):
    sie = SieService("plan", tmp_path / "store")
    scores, call = score(sie)
    assert scores is None and call.status == "planned"
    assert call.input_items == 2 and call.input_chars == sum(len(t) for _, t in ITEMS) + len("query")
    assert call.estimated_credits > 0 and sie.summary()["live_requests"] == 0


def test_recorded_replays_only_the_exact_request(tmp_path):
    store = tmp_path / "store"
    sie, _ = live(tmp_path, [Response(SCORES)])
    first, call = score(sie)                                    # live: sent once, recorded
    assert call.mode == "live" and first == {"1": 0.91, "2": 0.12}
    replay = SieService("recorded", store)
    again, rcall = score(replay)
    assert again == first and rcall.mode == "recorded" and rcall.status == "ok"
    other, ocall = replay.score("discovery.rerank", "another query", ITEMS, None, purpose="rerank")
    assert other is None and ocall.status == "missing_recording"


def test_live_reuses_an_identical_recording_without_sending_or_spending(tmp_path):
    sie, script = live(tmp_path, [Response(SCORES)])
    score(sie)
    sie2, script2 = live(tmp_path / "second", [])
    sie2.store = sie.store
    scores, call = score(sie2)
    assert scores == {"1": 0.91, "2": 0.12} and call.mode == "recorded" and script2.requests == []
    assert not (tmp_path / "second" / "budget.ledger.jsonl").exists()


# ---------------------------------------------------------------- recordings and ledgers that cannot be trusted


def test_corrupt_recording_is_reported_not_crashed_on_and_not_replayed(tmp_path):
    sie, _ = live(tmp_path, [Response(SCORES)])
    _, call = score(sie)
    rec = sie.store / call.recording
    rec.write_text("{not json", encoding="utf-8", newline="\n")
    replay = SieService("recorded", sie.store)
    scores, rcall = score(replay)
    assert scores is None and rcall.status == "corrupt_recording" and rec.name in rcall.error


def test_recording_for_another_request_is_rejected(tmp_path):
    sie, _ = live(tmp_path, [Response(SCORES)])
    _, call = score(sie)
    rec = sie.store / call.recording
    data = json.loads(rec.read_text(encoding="utf-8"))
    data["request_digest"] = "f" * 64
    rec.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    scores, rcall = score(SieService("recorded", sie.store))
    assert scores is None and rcall.status == "corrupt_recording"


def test_recording_without_a_response_is_rejected(tmp_path):
    sie, _ = live(tmp_path, [Response(SCORES)])
    _, call = score(sie)
    rec = sie.store / call.recording
    data = json.loads(rec.read_text(encoding="utf-8"))
    del data["response"]
    rec.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    scores, rcall = score(SieService("recorded", sie.store))
    assert scores is None and rcall.status == "corrupt_recording"


@pytest.mark.parametrize("ledger_text", ["{not json\n", '{"at": "t", "stage": "discovery.rerank"}\n',
                                         '{"chars": "many", "estimated_credits": 1}\n',
                                         '{"chars": -5, "estimated_credits": 1}\n', "[1, 2]\n"])
def test_a_corrupt_spend_ledger_stops_new_spending(tmp_path, ledger_text):
    sie, script = live(tmp_path, [Response(SCORES)], ledger_text=ledger_text)
    scores, call = score(sie)
    assert scores is None and call.status == "ledger_corrupt" and script.requests == []
    assert "ledger" in call.error and "no new spending" in call.error
    ledger = tmp_path / "budget.ledger.jsonl"
    assert ledger.read_text(encoding="utf-8") == ledger_text   # never rewritten or appended to


def test_a_corrupt_ledger_does_not_block_replays_or_estimates(tmp_path):
    sie, _ = live(tmp_path, [Response(SCORES)])
    score(sie)
    (tmp_path / "budget.ledger.jsonl").write_text("garbage\n", encoding="utf-8", newline="\n")
    replay, script = live(tmp_path, [], ledger_text="garbage\n")
    scores, call = score(replay)                                # identical request: reused, nothing spent
    assert call.status == "ok" and call.mode == "recorded" and script.requests == []
    assert score(SieService("plan", None))[1].status == "planned"


def test_blank_ledger_lines_are_not_corruption(tmp_path):
    row = json.dumps({"at": "t", "stage": "discovery.rerank", "model": "m", "chars": 10, "estimated_credits": 1.0,
                      "request_digest": "a" * 24})
    sie, script = live(tmp_path, [Response(SCORES)], ledger_text=row + "\n\n")
    assert score(sie)[1].status == "ok" and len(script.requests) == 1


# ---------------------------------------------------------------- budgets


@pytest.mark.parametrize("limits", [dict(max_calls=0), dict(max_input_chars=10), dict(max_estimated_credits=0.0001),
                                    dict(models=["fastino/gliner2-large-v1"]), dict(stages=["execution"])])
def test_exhausted_or_narrower_budget_sends_nothing(tmp_path, limits):
    sie, script = live(tmp_path, [Response(SCORES)], b=budget(**limits))
    scores, call = score(sie)
    assert scores is None and call.status == "budget_exceeded" and script.requests == []


def test_budget_counts_previous_spending_from_the_ledger(tmp_path):
    rows = "".join(json.dumps({"at": "t", "stage": "discovery.rerank", "model": "m", "chars": 5, "estimated_credits": 1.0,
                               "request_digest": str(i) * 24}) + "\n" for i in range(5))
    sie, script = live(tmp_path, [Response(SCORES)], ledger_text=rows)
    assert score(sie)[1].status == "budget_exceeded" and script.requests == []


# ---------------------------------------------------------------- failures of the service itself


@pytest.mark.parametrize("steps, reason", [
    ([http_error(502, X_SIE_Error_Code="MODEL_LOAD_FAILED")], "MODEL_LOAD_FAILED"),
    ([socket.timeout("timed out")], "did not complete"),
    ([http_error(429)], "HTTP 429"),                           # no Retry-After: not retried
    ([Response.__new__(Response)], "non-JSON"),
])
def test_service_failures_are_errors_and_stop_discovery(tmp_path, steps, reason):
    if isinstance(steps[0], Response):
        bad = steps[0]
        bad.body, bad.headers = b"<html>gateway</html>", None
    sie, _ = live(tmp_path, steps)
    scores, call = score(sie)
    assert scores is None and call.status == "error" and reason in call.error
    with pytest.raises(disc.SieRequiredError, match="Nothing was switched to BM25"):
        disc._require(sie, call, "discovery.rerank")


def test_rate_limits_with_retry_after_are_waited_out_and_recorded(tmp_path):
    steps = [http_error(429, Retry_After=2, X_SIE_Error_Code="RATE_LIMIT"),
             http_error(503, Retry_After=1, X_SIE_Error_Code="MODEL_LOADING"), Response(SCORES)]
    sie, script = live(tmp_path, steps)
    scores, call = score(sie)
    assert scores == {"1": 0.91, "2": 0.12} and call.status == "ok" and call.attempts == 3 and call.waited_s >= 3
    assert len(script.requests) == 3
    assert len((tmp_path / "budget.ledger.jsonl").read_text(encoding="utf-8").splitlines()) == 1


@pytest.mark.parametrize("payload, why", [
    ({"scores": [{"item_id": "1", "score": 0.9}]}, "omitted"),                                   # partial batch
    ({"scores": [{"item_id": "1", "score": 0.9}, {"item_id": "9", "score": 0.1}]}, "unknown"),
    ({"scores": [{"item_id": "1", "score": float("nan")}, {"item_id": "2", "score": 0.1}]}, "invalid score"),
    ({"no": "scores"}, "no scores"),
])
def test_invalid_or_partial_score_responses_are_invalid(tmp_path, payload, why):
    sie, _ = live(tmp_path, [Response(payload)])
    scores, call = score(sie)
    call = next(c for c in sie.calls if c.call_id == call.call_id)
    assert scores is None and call.status == "invalid_response" and why in call.error


@pytest.mark.parametrize("rows, why", [
    ([{"id": "a", "dense": {"values": [0.1, 0.2]}}], "different number"),                       # partial batch
    ([{"id": "b", "dense": {"values": [0.1, 0.2]}}, {"id": "a", "dense": {"values": [0.3, 0.4]}}], "different order"),
    ([{"id": "a", "dense": {"values": [0.1, 0.2]}}, {"id": "b", "dense": {"values": [0.3]}}], "different sizes"),
    ([{"id": "a", "dense": {"values": []}}, {"id": "b", "dense": {"values": [0.3]}}], "invalid vector"),
])
def test_invalid_or_partial_encode_responses_are_invalid(tmp_path, rows, why):
    sie, _ = live(tmp_path, [Response({"items": rows})])
    vectors, call = sie.encode("discovery.recall", [("a", "x"), ("b", "y")], is_query=False, purpose="p")
    call = next(c for c in sie.calls if c.call_id == call.call_id)
    assert vectors is None and call.status == "invalid_response" and why in call.error


def test_model_missing_from_the_catalog_is_named(tmp_path):
    sie, _ = live(tmp_path, [Response({"models": [{"name": "Qwen/Qwen3-Reranker-4B"}]})],
                  b=budget(stages=["availability", "discovery"]))
    names, call = sie.list_models()
    call = next(c for c in sie.calls if c.call_id == call.call_id)
    assert names == ["Qwen/Qwen3-Reranker-4B"] and "Qwen/Qwen3-Embedding-4B" in call.influence


# ---------------------------------------------------------------- fallback is opt-in and labelled


@pytest.mark.parametrize("allow", [False, True])
def test_unavailable_model_stops_discovery_unless_the_labelled_fallback_was_asked_for(tmp_path, allow):
    sie, _ = live(tmp_path, [http_error(502, X_SIE_Error_Code="MODEL_LOAD_FAILED")] * 3, allow_fallback=allow)
    d = _discovery([(1, "flag_value default returns a string"), (2, "help text"), (3, "flag_value envvar")])
    if not allow:
        with pytest.raises(disc.SieRequiredError):
            disc.rank(d, _pr(), sie)
        return
    disc.rank(d, _pr(), sie)
    disc.relate(d, _pr())
    assert d.strategy == "bm25"
    assert all("needs review" in r for rel in d.related for r in rel.relationships)
    assert not any("SIE" in r for rel in d.related for r in rel.relationships)


def test_a_failed_stage_never_reports_ok(tmp_path):
    sie, _ = live(tmp_path, [http_error(503)])                 # 503 without Retry-After: an error, not retried
    _, call = score(sie)
    summary = sie.summary()
    assert summary["by_status"] == {"error": 1} and summary["live_requests"] == 0


# ---------------------------------------------------------------- GitHub snapshots are separate from SIE modes


@pytest.mark.parametrize("offline, snapshots, expect", [
    (True, "evidence/v2/click-3030/github", "GitHub: offline. Reads saved snapshots"),
    (False, "evidence/v2/click-3030/github", "GitHub: live. Reads the public GitHub API"),
    (False, None, "GitHub: live. Reads the public GitHub API"),
])
def test_github_line_is_independent_of_the_sie_mode(offline, snapshots, expect, tmp_path):
    line = v2cli.github_mode_line(offline, snapshots, tmp_path / "out")
    assert line.startswith(expect) and "SIE" not in line and "\n" not in line
    for mode in ("recorded", "live", "plan", "off"):
        assert "GitHub" not in v2cli.sie_mode_line(mode, tmp_path / "sie")


def test_investigate_prints_both_lines(tmp_path, monkeypatch, capsys):
    import regression_replay.investigate.workflow as wf
    monkeypatch.setattr(wf, "investigate", lambda *a, **k: (_ for _ in ()).throw(disc.SieRequiredError("stop")))
    code = v2cli.cmd_investigate(type("A", (), dict(
        url="https://github.com/acme/widget/pull/1", repo=str(tmp_path), profile=None, out=str(tmp_path / "out"),
        perspective="after_merge", cutoff=None, versions=None, max_issues=8, sie="recorded", sie_store=None,
        sie_budget=None, allow_sie_fallback=False, sie_experimental=False, snapshots=None, offline=True,
        repeats=2, max_repeats=2, time_budget=900, v1_runs=None, retrieval="dense"))())
    out = capsys.readouterr().out
    assert code == 3 and "SIE mode: recorded." in out and "GitHub: offline." in out
    assert KEY not in out
