"""Hybrid retrieval: reciprocal rank fusion of a lexical and a semantic arm, its tie-break, the zero-score rule and
identifier preservation. Offline: no SIE request, recorded responses or fakes only."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from regression_replay import retrieval
from regression_replay.investigate import discovery as disc
from regression_replay.investigate.ingest import PullRecord
from regression_replay.investigate.sie import SieService
from regression_replay.models import Candidate, CandidatePool
from regression_replay.ranking import RankingError, bm25_scores, rank
from regression_replay.text import words

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable


# ---------------------------------------------------------------- the fusion rule and its tie-break


def test_fusion_adds_reciprocal_ranks_never_raw_scores():
    lexical = {"a": 40.0, "b": 10.0, "c": 5.0}          # unbounded BM25 scores
    dense = {"a": 0.20, "b": 0.90, "c": 0.80}           # cosine similarities
    fused = retrieval.fuse({"lexical": lexical, "dense": dense})
    by_id = {f.id: f for f in fused}
    k = retrieval.FUSION_K
    assert k == 60
    assert by_id["a"].ranks == {"lexical": 1, "dense": 3}
    assert by_id["a"].score == pytest.approx(1 / (k + 1) + 1 / (k + 3))
    assert by_id["b"].score == pytest.approx(1 / (k + 2) + 1 / (k + 1))
    assert [f.id for f in fused] == ["b", "a", "c"]
    # scaling one arm's raw scores changes nothing: only positions count
    scaled = retrieval.fuse({"lexical": {i: s * 1000 for i, s in lexical.items()}, "dense": dense})
    assert [f.id for f in scaled] == [f.id for f in fused]


def test_tie_break_is_arms_then_best_rank_then_numeric_id():
    # "9" and "10" are mirror images: same fused score, same number of arms, same best rank -> numeric id order
    fused = retrieval.fuse({"lexical": {"10": 2.0, "9": 1.0}, "dense": {"9": 0.9, "10": 0.1}})
    assert [f.id for f in fused] == ["9", "10"]
    # rank 80 in both arms (2/140) ties with rank 10 in one arm (1/70): the document both arms found comes first
    lexical = {f"l{i}": 1000.0 - i for i in range(1, 80)}
    lexical.pop("l10")
    lexical.update({"single": 1000.0 - 10, "both": 1.0})
    dense = {f"d{i}": 1.0 - i / 100 for i in range(1, 80)}
    dense["both"] = 0.0001
    order = [f.id for f in retrieval.fuse({"lexical": lexical, "dense": dense})]
    assert order.index("both") < order.index("single")
    assert retrieval.fuse({"lexical": {"b": 1.0}, "dense": {"a": 1.0}})[0].id == "a"   # equal everything: id order


def test_fusion_is_reproducible_and_independent_of_input_order():
    arms = {"lexical": {str(i): float(i % 7) + 1 for i in range(40)}, "dense": {str(i): (i * 37 % 11) / 11 for i in range(40)}}
    reordered = {name: dict(reversed(list(scores.items()))) for name, scores in arms.items()}
    assert retrieval.fuse(arms) == retrieval.fuse(reordered)


def test_zero_score_lexical_candidates_get_no_rank_and_are_not_evidence():
    # three candidates, none sharing a term with the query: BM25 gives all of them 0
    scores = dict(bm25_scores("totally unrelated words", {"1": "flag value", "2": "help text", "3": "envvar"}))
    assert set(scores.values()) == {0.0}
    assert retrieval.positions(scores, positive_only=True) == {}
    fused = retrieval.fuse({"lexical": scores})
    assert fused == []                                  # nothing fused on a zero lexical score
    fused = retrieval.fuse({"lexical": scores, "dense": {"1": 0.1, "2": 0.3, "3": 0.2}})
    assert all("lexical" not in f.ranks for f in fused)
    assert [f.id for f in fused] == ["2", "3", "1"]


def test_without_a_semantic_arm_hybrid_refuses_rather_than_becoming_bm25():
    with pytest.raises(retrieval.RetrievalError, match="semantic"):
        retrieval.hybrid_scores("query", {"1": "a"}, None)


# ---------------------------------------------------------------- identifiers and error strings survive matching


def test_identifiers_and_error_names_are_kept_whole():
    text = ("Load raises IllegalArgumentException for {\"$date\": null}; click.option('--name', flag_value=...) "
            "and OverflowError in naturaltime; see flagValue")
    ids = retrieval.identifiers(text)
    for kept in ("illegalargumentexception", "$date", "click.option", "--name", "flag_value", "overflowerror", "flagvalue"):
        assert kept in ids, kept
    terms = retrieval.match_terms(text)
    assert set(words(text)) <= set(terms)              # the shipped tokens are all still there
    assert "illegalargumentexception" in terms and "$date" in terms


def test_identifier_match_breaks_a_tie_that_split_words_cannot():
    docs = {"1": "assertThrows(IllegalArgumentException.class) when an argument is illegal",
            "2": "an illegal argument raises an exception"}
    query = "IllegalArgumentException is not thrown"
    shipped = dict(bm25_scores(query, docs))
    preserved = dict(retrieval.lexical_scores(query, docs))
    assert preserved["1"] > preserved["2"]
    assert preserved["1"] - preserved["2"] > shipped["1"] - shipped["2"]


def test_lexical_text_keeps_identifiers_past_the_excerpt_limit():
    body = "x " * 900 + "Traceback: OverflowError: date value out of range in naturaltime"
    text = retrieval.lexical_text(body, 1500)
    assert len(body) > 1500 and text.startswith(body[:1500])
    assert "overflowerror" in retrieval.match_terms(text)


def test_embedded_text_is_unchanged_raw_report_text():
    """The text sent for embedding keeps identifiers and error strings verbatim (no lower-casing or splitting)."""
    item = {"number": 7, "title": "Option '--name' requires an argument", "body": "click.option raises UsageError: {\"$date\": null}"}
    assert disc.issue_text(item) == "#7 Option '--name' requires an argument\nclick.option raises UsageError: {\"$date\": null}"


# ---------------------------------------------------------------- V1: the hybrid strategy


def _cand(name, checks=()):
    return Candidate(id=f"junit:pkg.T.{name}", selector=f"pkg.T.{name}", framework="junit5", path="T.java",
                     container="pkg.T", name=name, assertions=list(checks))


POOL = CandidatePool(repository="acme/widget", baseline="b" * 40, candidate="c" * 40, candidates=[
    _cand("parsesDates"), _cand("rejectsNullDateWrapper", ["assertThrows(IllegalArgumentException.class, ...)"]),
    _cand("keepsSiblingField")])


class RecordingClient:
    def __init__(self, scores):
        self.scores, self.calls = scores, []

    def available(self):
        return True

    def score(self, model, query, items, instruction):
        self.calls.append([i for i, _ in items])
        return {"model": model, "scores": [{"item_id": i, "score": self.scores[i]} for i, _ in items]}, {}

    def post(self, *a, **k):
        raise AssertionError("unexpected request")


def test_v1_hybrid_fuses_bm25_with_one_reranker_request():
    client = RecordingClient({c.id: s for c, s in zip(POOL.candidates, (0.9, 0.8, 0.1), strict=True)})
    ranking = rank("hybrid", "a null date wrapper raises IllegalArgumentException", POOL, client)
    assert ranking.strategy == "hybrid" and len(client.calls) == 1
    assert ranking.model.startswith("rrf(k=60;")
    assert ranking.top() == "junit:pkg.T.rejectsNullDateWrapper"
    assert [e.rank for e in ranking.entries] == list(range(len(POOL.candidates)))


def test_v1_hybrid_without_reranker_fails_explicitly():
    class Down(RecordingClient):
        def score(self, *a):
            raise RankingError("SIE returned HTTP 503")
    with pytest.raises(RankingError):
        rank("hybrid", "query text", POOL, Down({}))


# ---------------------------------------------------------------- V2: discovery rules


def _pr() -> PullRecord:
    return PullRecord(owner="acme", repo="widget", number=10, url="https://github.com/acme/widget/pull/10",
                      title="Fix flag_value default handling", body="flag_value with default=False returns a string",
                      author="dev", created_at="2026-01-01T00:00:00Z", merged_at="2026-01-02T00:00:00Z",
                      base_sha="b" * 40, head_sha="h" * 40, merge_sha="m" * 40, base_ref="main", symbols=["flag_value"])


def _discovery(titles) -> disc.Discovery:
    d = disc.Discovery()
    for n, title in titles:
        d.candidates.append({"number": n, "title": title, "body": title, "state": "open", "state_reason": None,
                             "created_at": "2025-12-01T00:00:00Z", "closed_at": None, "author": "u",
                             "url": f"https://github.com/acme/widget/issues/{n}", "sources": ["time window"]})
    return d


def test_bm25_fallback_never_relates_a_zero_score_top_three_candidate():
    d = _discovery([(1, "help text wraps badly"), (2, "colour output on windows"), (3, "zsh completion")])
    disc.rank(d, _pr(), SieService("off", None))
    disc.relate(d, _pr())
    assert all(c["bm25"] == 0 for c in d.candidates) and {c["bm25_rank"] for c in d.candidates} == {1, 2, 3}
    assert d.related == []


class FakeSie(SieService):
    """Recorded-mode stand-in that answers encode and score from fixed vectors and scores, and logs every request."""

    def __init__(self, vectors, rerank):
        super().__init__("recorded", None)
        self.vectors, self.rerank, self.requests = vectors, rerank, []

    def encode(self, stage, items, is_query, purpose, instruction=None):
        self.requests.append(("encode", [i for i, _ in items]))
        call = self._fake_call(stage)
        if is_query:
            return {items[0][0]: [1.0, 0.0]}, call
        return {i: self.vectors[i] for i, _ in items}, call

    def score(self, stage, query, items, instruction, purpose):
        self.requests.append(("score", [i for i, _ in items]))
        return {i: self.rerank.get(i, 0.0) for i, _ in items}, self._fake_call(stage)

    def _fake_call(self, stage):
        from regression_replay.investigate.sie import SieCall
        call = SieCall(call_id=f"sie-{len(self.calls) + 1:03d}", stage=stage, capability="x", model="m", endpoint="/v1/x",
                       mode="recorded", status="ok", request_digest="d", input_items=1, input_chars=1)
        self.calls.append(call)
        return call


def test_v2_hybrid_retrieval_shortlists_by_fusion_and_labels_it():
    titles = [(n, f"issue {n} about flag_value default" if n <= 3 else f"unrelated report {n}") for n in range(1, 21)]
    d = _discovery(titles)
    # dense prefers 11..20 (no shared words), then 4..10, and puts 1..3 last; lexical prefers 1..3
    vectors = {str(n): ([-1.0, 0.0] if n <= 3 else [0.0, 1.0] if n <= 10 else [1.0, 0.0]) for n in range(1, 21)}
    sie = FakeSie(vectors, {})
    disc.rank(d, _pr(), sie, retrieval="hybrid")
    scored = sie.requests[-1][1]
    assert sie.requests[-1][0] == "score"
    assert {"1", "2", "3"} <= set(scored)               # lexical evidence reaches the reranker
    assert len(scored) == disc.SHORTLIST
    assert all("hybrid_rank" in c for c in d.candidates)
    dense_only = _discovery(titles)
    sie2 = FakeSie(vectors, {})
    disc.rank(dense_only, _pr(), sie2)                  # default: dense top 15, as recorded runs used
    assert not {"1", "2", "3"} <= set(sie2.requests[-1][1])
    assert not any("hybrid_rank" in c for c in dense_only.candidates)


def test_v2_default_retrieval_is_dense_so_recorded_requests_stay_identical():
    import inspect
    assert inspect.signature(disc.rank).parameters["retrieval"].default == "dense"


# ---------------------------------------------------------------- the ablation is reproducible from committed files


def test_retrieval_ablation_matches_a_fresh_computation():
    out = subprocess.run([PY, "benchmarks/retrieval_ablation.py", "--check"], cwd=ROOT, capture_output=True, text=True,
                         encoding="utf-8", env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT / "src")}, timeout=600)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]


def test_ablation_labels_what_was_not_measured_and_never_fills_it_in():
    data = json.loads((ROOT / "benchmarks" / "results" / "retrieval_ablation.json").read_text(encoding="utf-8"))
    assert data["sie_requests_sent"] == 0  # the committed table is rebuilt from recordings, never by a live request
    for section in ("v1", "v2"):
        for arm in data[section]["arms"].values():
            assert arm["status"] in ("measured", "partly measured", "not measured")
            if arm["status"] != "measured":
                assert arm["pending"]["command"] and arm["pending"]["requests"] >= 1
    for q in data["v1"]["queries"]:
        for name, row in q["arms"].items():
            if row["status"] != "measured":
                assert row.get("top1") is None and row.get("label_rank") is None, (q["query_id"], name)


def test_every_measured_sie_row_cites_a_recording_that_is_committed():
    data = json.loads((ROOT / "benchmarks" / "results" / "retrieval_ablation.json").read_text(encoding="utf-8"))
    on_disk = {p.name for d in ("benchmarks/results/sie-ablation", "evidence") for p in (ROOT / d).rglob("*.json")}
    cited = set()
    for q in data["v1"]["queries"]:
        for name, row in q["arms"].items():
            if row["status"] == "measured" and name in ("dense", "rerank", "hybrid"):
                source = row["source"]
                recordings = re.findall(r"\b[0-9a-f]{24}\.json\b", source)
                paths = [t for t in source.split() if t.startswith("evidence/")]
                assert recordings or paths, (q["query_id"], name, source)
                assert all((ROOT / t).is_file() for t in paths), (q["query_id"], name, source)
                cited.update(recordings)
    cited.update(data["v2"]["recordings"])
    assert cited, "no SIE row cites a recording"
    assert cited <= on_disk, sorted(cited - on_disk)
