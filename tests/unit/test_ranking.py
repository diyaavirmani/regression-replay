"""Ranking strategies and the SIE contract. All SIE responses here are mocked (no network)."""
import io
import json
import math
from urllib.error import HTTPError, URLError

import pytest

from regression_replay.models import Candidate, CandidatePool
from regression_replay.ranking import (RankingError, SieClient, bm25, changed_first, rank, sie, validate_scores)


def cand(name, change="unchanged", order=None, checks=(), context=""):
    return Candidate(id=f"junit:pkg.T.{name}", selector=f"pkg.T.{name}", framework="junit5", path="T.java",
                     container="pkg.T", name=name, change=change, diff_order=order, assertions=list(checks), context=context)


POOL = CandidatePool(repository="acme/widget", baseline="b" * 40, candidate="c" * 40, candidates=[
    cand("parsesDates"),
    cand("rejectsNullDateWrapperWithRecordAndField", "added", 0, ["assertThrows(IllegalArgumentException.class, ...)"]),
    cand("keepsSiblingField", "added", 1),
    cand("warnsWhenJsonOfObjectIdsAndDatesPassesOneMiB", context="7000 documents with ObjectIds and dates"),
])


class FakeResponse(io.BytesIO):
    headers = {"X-Total-Time": "12.5", "X-Trace-ID": "trace-1"}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener(payload, capture=None):
    def _open(request, timeout):
        if capture is not None:
            capture.append(request)
        return FakeResponse(json.dumps(payload).encode())
    return _open


def scores_for(ids, order):
    return {"model": "Qwen/Qwen3-Reranker-4B", "scores": [{"item_id": i, "score": s, "rank": r}
                                                       for r, (i, s) in enumerate(zip(order, [0.9, 0.5, 0.2, 0.1], strict=False))],
            "usage": {"input_tokens": 321}}


def test_changed_first_uses_diff_order_then_ids():
    r = changed_first("anything", POOL)
    assert [e.candidate_id for e in r.entries][:2] == ["junit:pkg.T.rejectsNullDateWrapperWithRecordAndField",
                                                       "junit:pkg.T.keepsSiblingField"]


def test_bm25_prefers_matching_terms_and_is_deterministic():
    query = "a null $date wrapper should be rejected with the record and field"
    first, second = bm25(query, POOL), bm25(query, POOL)
    assert first.top() == "junit:pkg.T.rejectsNullDateWrapperWithRecordAndField"
    assert first.entries == second.entries
    assert bm25("ObjectIds and dates grow in JSON", POOL).top() == "junit:pkg.T.warnsWhenJsonOfObjectIdsAndDatesPassesOneMiB"


def test_all_strategies_see_the_same_pool_fingerprint():
    client = SieClient(api_key="fixture", opener=opener(scores_for([], [c.id for c in POOL.candidates])))
    fingerprints = {rank(s, "null date", POOL, client).pool_fingerprint for s in ("changed_first", "bm25", "sie")}
    assert len(fingerprints) == 1


def test_sie_mapping_and_request_shape():
    seen = []
    order = [POOL.candidates[3].id, POOL.candidates[1].id, POOL.candidates[0].id, POOL.candidates[2].id]
    client = SieClient(api_key="fixture", opener=opener(scores_for(None, order), seen))
    ranking = sie("dates grow in JSON", POOL, client)
    assert ranking.top() == POOL.candidates[3].id and ranking.strategy == "sie"
    assert ranking.usage["input_tokens"] == 321 and ranking.request_id == "trace-1"
    request = seen[0]
    assert request.full_url == "https://api.superlinked.com/v1/score/Qwen/Qwen3-Reranker-4B"
    assert request.get_header("Authorization") == "Bearer fixture"
    body = json.loads(request.data)
    assert body["query"] == {"text": "dates grow in JSON"}
    assert {i["id"] for i in body["items"]} == {c.id for c in POOL.candidates}
    assert "instruction" in body


def test_sie_excluded_candidates_are_not_sent():
    seen = []
    remaining = [c.id for c in POOL.candidates[1:]]
    client = SieClient(api_key="fixture", opener=opener(scores_for(None, remaining), seen))
    ranking = sie("q", POOL, client, exclude={POOL.candidates[0].id})
    assert POOL.candidates[0].id not in {i["id"] for i in json.loads(seen[0].data)["items"]}
    assert ranking.excluded == [POOL.candidates[0].id]


@pytest.mark.parametrize("rows, message", [
    ([], "omitted"),
    ([{"item_id": "a", "score": 0.2}, {"item_id": "a", "score": 0.1}], "twice"),
    ([{"item_id": "zzz", "score": 0.2}], "unknown"),
    ([{"item_id": "a", "score": math.nan}], "invalid score"),
    ([{"item_id": "a", "score": True}], "invalid score"),
    ([{"item_id": "a"}], "invalid score"),
    (["a"], "malformed"),
])
def test_invalid_sie_responses_are_rejected(rows, message):
    with pytest.raises(RankingError, match=message):
        validate_scores({"scores": rows}, ["a"])


def test_sie_response_without_scores_is_rejected():
    with pytest.raises(RankingError):
        validate_scores({"detail": {"code": "MODEL_NOT_FOUND"}}, ["a"])


def test_missing_key_makes_no_request(monkeypatch):
    monkeypatch.delenv("SIE_API_KEY", raising=False)
    calls = []
    client = SieClient(opener=lambda *a, **k: calls.append(a))
    with pytest.raises(RankingError, match="SIE_API_KEY"):
        sie("q", POOL, client)
    assert calls == []


def test_timeout_and_http_errors_become_ranking_errors():
    def timeout(request, timeout):
        raise TimeoutError()

    def unavailable(request, timeout):
        raise HTTPError(request.full_url, 503, "busy", {"X-SIE-Error-Code": "MODEL_LOADING"}, None)

    def unreachable(request, timeout):
        raise URLError("no route")

    for fn, text in ((timeout, "did not complete"), (unavailable, "503 MODEL_LOADING"), (unreachable, "did not complete")):
        with pytest.raises(RankingError, match=text):
            sie("q", POOL, SieClient(api_key="fixture", opener=fn))


def test_invalid_model_identifier_rejected():
    with pytest.raises(RankingError):
        sie("q", POOL, SieClient(api_key="fixture", opener=opener({})), model="../admin?x")
