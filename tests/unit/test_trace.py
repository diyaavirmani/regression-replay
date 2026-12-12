"""Per-inference trace, read from committed evidence only: method, model, pool, rank, raw score and its scale, the
selection rule, input and output digests, time, cache and fallback status, estimated and actual cost, and the decision
each inference fed. Sensitive material (report text, test source, keys) is never copied into a trace."""
import json
import re
from pathlib import Path

import pytest

from regression_replay import cli, trace

ROOT = Path(__file__).resolve().parents[2]
KESTRA = ROOT / "evidence" / "kestra-231-blind-sie-20261204T111441Z-096b44"
CLICK = ROOT / "evidence" / "v2" / "click-3030" / "after_merge"
FIELDS = {"id", "stage", "method", "model", "pool", "rank", "raw_score", "score_scale", "selection_rule", "input_ref",
          "output_ref", "at", "cache_status", "fallback", "estimated_cost", "actual_cost", "decision"}


def test_v1_trace_covers_every_ranking_and_the_verdict():
    t = trace.v1_trace(KESTRA)
    assert t["kind"] == "v1"
    ranks = [i for i in t["inferences"] if i["stage"] == "rank_tests"]
    assert {i["method"] for i in ranks} == {"changed_first", "bm25", "sie"}
    for i in t["inferences"]:
        assert FIELDS <= set(i), set(FIELDS) - set(i)
    sie = next(i for i in ranks if i["method"] == "sie")
    assert sie["model"] == "Qwen/Qwen3-Reranker-4B" and sie["pool"]["size"] == 123
    assert sie["rank"] == 1 and sie["raw_score"] == pytest.approx(0.9964, abs=5e-5)
    assert "not a probability" in sie["score_scale"]
    assert sie["decision"].startswith("chose attempt 1")
    assert sie["actual_cost"]["credits"] == 142 and sie["estimated_cost"]["credits"] > 0
    assert sie["cache_status"].startswith("live request")
    bm = next(i for i in ranks if i["method"] == "bm25")
    assert "unbounded" in bm["score_scale"] and bm["decision"].startswith("comparison only")
    assert bm["actual_cost"] == {"credits": 0, "basis": "local computation"}
    verdict = next(i for i in t["inferences"] if i["stage"] == "verify")
    assert verdict["method"].startswith("deterministic verifier") and verdict["model"] is None
    assert "UNVERIFIED" in verdict["decision"]
    assert t["actionable"]


def test_trace_refs_are_digests_and_text_is_redacted():
    t = trace.v1_trace(KESTRA)
    claim = json.loads((KESTRA / "claim.json").read_text(encoding="utf-8"))
    dumped = json.dumps(t)
    for text in (claim["reported_symptom"], claim["expected_behavior"], claim["triggering_input"]):
        assert text not in dumped
    for i in t["inferences"]:
        for ref in (i["input_ref"], i["output_ref"]):
            assert ref is None or re.fullmatch(r"sha256:[0-9a-f]{16,64}|recording:[0-9a-f]{24}\.json", ref), ref


def test_redact_scrubs_keys_and_bearer_values():
    out = trace.redact({"api_key": "x", "note": "Authorization: Bearer sk-abcdefghijklmnopqrstuvwxyz0123456789",
                        "nested": [{"token": "t"}], "plain": "fine"})
    assert out["api_key"] == "[redacted]" and out["nested"][0]["token"] == "[redacted]"
    assert "sk-abcdefghij" not in out["note"] and out["plain"] == "fine"


def test_v2_trace_runs_from_discovery_to_the_maintainer_action():
    t = trace.v2_trace(CLICK, 3085)
    stages = [i["stage"] for i in t["inferences"]]
    assert stages[:4] == ["candidate_pool", "discovery.bm25", "discovery.recall", "discovery.rerank"]
    by = {i["stage"]: i for i in t["inferences"]}
    assert by["discovery.bm25"]["rank"] == 21 and by["discovery.bm25"]["pool"]["size"] == 61
    assert by["discovery.recall"]["rank"] == 3 and "cosine" in by["discovery.recall"]["score_scale"]
    assert by["discovery.recall"]["model"] == "Qwen/Qwen3-Embedding-4B"
    rr = by["discovery.rerank"]
    assert rr["rank"] == 3 and rr["pool"]["size"] == 18 and rr["raw_score"] == pytest.approx(0.995, abs=5e-4)
    assert rr["output_ref"] == "recording:3dfd1e620b3c8a9b5a86c65d.json"
    assert ">= 0.5" in rr["selection_rule"] or "0.5" in rr["selection_rule"]
    assert by["relate"]["decision"].startswith("related")
    assert by["select"]["decision"].startswith("selected")
    for i in t["inferences"]:
        assert FIELDS <= set(i)
    assert t["actionable"]["action"] == "Review the closure decision"
    assert t["actionable"]["status"] == "not_reproduced"


def test_v2_trace_of_an_issue_never_found_says_so():
    with pytest.raises(trace.TraceError, match="not a discovery candidate"):
        trace.v2_trace(CLICK, 999999)


def test_cli_trace_prints_a_readable_chain(capsys, monkeypatch):
    monkeypatch.setenv("SIE_API_KEY", "sk-trace-fake-key-0123456789abcdef")
    assert cli.main(["trace", str(CLICK), "--issue", "3085"]) == 0
    out = capsys.readouterr().out
    assert "discovery.rerank" in out and "Qwen/Qwen3-Reranker-4B" in out and "Review the closure decision" in out
    assert "sk-trace-fake" not in out
    assert cli.main(["trace", str(KESTRA), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["kind"] == "v1"
