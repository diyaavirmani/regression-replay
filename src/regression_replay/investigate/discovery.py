"""Related-issue discovery for a PR: explicit links, bounded search, and SIE-ranked similarity.

Candidates come from (1) explicit references (closing keywords, mentions, timeline cross-references),
(2) a few bounded read-only searches built from the PR's title, changed symbols and exception names, and
(3) a time window of issues opened around the PR, for recall when reports share no keywords with the code.

Ranking, in order of preference:
  SIE dense recall  Qwen3-Embedding-4B similarity between the PR and every candidate picks a shortlist.
  SIE rerank        Qwen3-Reranker-4B scores the shortlist against the PR; a score of at least 0.50 (the
                    cookbook's default threshold, not tuned on our cases) marks an issue as similar.
  BM25 fallback     used, and labelled, when SIE is off or fails; only the top 3 with a positive score are offered,
                    as "needs review" (a candidate sharing no term with the PR is never offered on BM25's account).
Under the ``at_merge`` perspective nothing created after the cutoff is considered.

Retrieval for the rerank shortlist (``rank(..., retrieval=...)``):
  dense (default)   the dense top 15, as every recorded investigation used, so recorded requests stay identical.
  hybrid (opt-in)   the top 15 of a reciprocal rank fusion of the dense ranking and a lexical BM25 ranking that keeps
                    identifiers and error names whole (``regression_replay.retrieval``). Explicit references and
                    keyword-search hits join the shortlist the same way in both.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..ranking import bm25_scores
from ..retrieval import FUSION_RULE, fuse, lexical_scores, lexical_text
from .github import GitHub, GitHubError
from .ingest import PullRecord, visible
from .models import RelatedIssue
from .sie import RERANK_THRESHOLD, SieService, cosine

STOP = set("a an and are as at be been but by can could do does for from has have how if in into is it its "
           "make makes may more not of on or should so than that the their them then there these this to too "
           "use used using was were what when where which while will with without would add adds fix fixes "
           "fixed bug issue change changes support value values".split())
SHORTLIST = 15
INSTRUCTION = ("Given a pull request that changes a library, judge whether the issue report describes a problem "
               "this pull request changes or is about.")


@dataclass
class Discovery:
    related: list[RelatedIssue] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    excluded_after_cutoff: list[int] = field(default_factory=list)
    skipped_pull_requests: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    strategy: str = "bm25"


def _terms(text: str, limit: int) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", text or "")]
    return list(dict.fromkeys(w for w in words if w not in STOP))[:limit]


def pr_query_text(pr: PullRecord) -> str:
    return f"{pr.title}\n{(pr.body or '')[:1500]}\nChanged code: {', '.join(pr.symbols)}"


def issue_text(item: dict) -> str:
    return f"#{item['number']} {item.get('title', '')}\n{(item.get('body') or '')[:1500]}"


def lexical_issue_text(item: dict) -> str:
    """The lexical arm's text: ``issue_text`` plus identifiers quoted after the 1,500-character excerpt."""
    return f"#{item['number']} {item.get('title', '')}\n{lexical_text(item.get('body') or '', 1500)}"


def lexical_pr_text(pr: PullRecord) -> str:
    return f"{pr.title}\n{lexical_text(pr.body or '', 1500)}\nChanged code: {', '.join(pr.symbols)}"


RETRIEVALS = ("dense", "hybrid")


def _shift(ts: str, days: int) -> str:
    return (datetime.fromisoformat(ts.replace("Z", "+00:00")) + timedelta(days=days)).strftime("%Y-%m-%d")


def gather(gh: GitHub, pr: PullRecord, cutoff: str | None, window_days: int, search_limit: int, now: str) -> Discovery:
    d = Discovery()
    owner, repo = pr.owner, pr.repo
    items: dict[int, dict] = {}

    def keep(item: dict, source: str) -> None:
        n = item["number"]
        if n == pr.number:
            return
        if "pull_request" in item:
            d.skipped_pull_requests.append(n)
            return
        if not visible(item.get("created_at", ""), cutoff):
            d.excluded_after_cutoff.append(n)
            return
        entry = items.setdefault(n, {"number": n, "title": item.get("title", ""), "body": item.get("body") or "",
                                     "state": item.get("state", ""), "state_reason": item.get("state_reason"),
                                     "created_at": item.get("created_at", ""), "closed_at": item.get("closed_at"),
                                     "author": (item.get("user") or {}).get("login", ""), "url": item.get("html_url", ""),
                                     "sources": []})
        entry["sources"].append(source)

    for n in pr.explicit:
        try:
            keep(gh.issue(owner, repo, n), "explicit reference")
        except GitHubError as exc:
            d.notes.append(f"#{n}: could not be read ({exc})")
    created = f" created:<={cutoff[:10]}" if cutoff else ""
    exceptions = re.findall(r"\b([A-Z][A-Za-z]+(?:Error|Exception))\b", pr.title + " " + pr.body)
    symbols = [s for s in pr.symbols if not s.startswith("_") and len(s) > 3][:3]
    for q in [" ".join(_terms(pr.title, 5)), " ".join(symbols), " ".join(dict.fromkeys(exceptions[:2]))]:
        if not q.strip():
            continue
        query = f"repo:{owner}/{repo} is:issue {q}{created}"
        d.queries.append(query)
        for item in gh.search_issues(query, limit=search_limit):
            keep(item, f"search: {q}")
    start = _shift(pr.created_at, -window_days)
    end = cutoff[:10] if cutoff else _shift(pr.merged_at or now, window_days)
    window = f"repo:{owner}/{repo} is:issue created:{start}..{end}"
    d.queries.append(window)
    for item in gh.search_issues(window, limit=100):
        keep(item, "time window")
    d.candidates = list(items.values())
    d.excluded_after_cutoff = sorted(set(d.excluded_after_cutoff))
    d.skipped_pull_requests = sorted(set(d.skipped_pull_requests))
    return d


class SieRequiredError(RuntimeError):
    """SIE was enabled for this investigation but a decision stage got no answer, and no fallback was allowed."""


def _require(sie: SieService, call, stage: str) -> None:
    if call is not None:  # the service may have marked the call invalid after returning it
        call = next((c for c in sie.calls if c.call_id == call.call_id), call)
    if sie.enabled() and not sie.allow_fallback and (call is None or call.status != "ok"):
        why = f"{call.status}: {call.error}" if call is not None else "no call was made"
        raise SieRequiredError(f"SIE {stage} gave no answer ({why}). Nothing was switched to BM25. Run `rr sie-warmup` "
                               "and retry, or pass --allow-sie-fallback to continue with a labelled BM25 fallback.")


def rank(d: Discovery, pr: PullRecord, sie: SieService, retrieval: str = "dense") -> None:
    """Score every candidate with BM25, and with SIE when enabled (dense recall, then rerank). With SIE enabled, a
    failed recall or rerank stops the investigation unless ``sie.allow_fallback`` is set. ``retrieval`` picks how the
    rerank shortlist is filled: the dense top 15 (default) or the top 15 of the hybrid fusion."""
    if retrieval not in RETRIEVALS:
        raise ValueError(f"retrieval must be one of {', '.join(RETRIEVALS)}")
    query = pr_query_text(pr)
    docs = {str(c["number"]): issue_text(c) for c in d.candidates}
    if not docs:
        return
    bm = sorted(bm25_scores(query, docs), key=lambda kv: -kv[1])
    for i, (cid, score) in enumerate(bm):
        c = next(c for c in d.candidates if str(c["number"]) == cid)
        c["bm25"], c["bm25_rank"] = round(score, 4), i + 1
    explicit = {str(c["number"]) for c in d.candidates if "explicit reference" in c["sources"]}
    searched = {str(c["number"]) for c in d.candidates if any(s.startswith("search") for s in c["sources"])}
    shortlist = set(explicit) | searched
    vectors, enc_call = sie.encode("discovery.recall", [("pr", query)], is_query=True,
                                   purpose="embed the PR for similarity recall",
                                   instruction="Represent this pull request to find issue reports it may resolve")
    _require(sie, enc_call, "discovery.recall")
    doc_vectors, doc_call = (None, None)
    if vectors or sie.mode == "plan":
        doc_vectors, doc_call = sie.encode("discovery.recall", list(docs.items()), is_query=False,
                                           purpose=f"embed {len(docs)} candidate issues")
    if vectors:
        _require(sie, doc_call, "discovery.recall")
    if vectors and doc_vectors:
        sims = sorted(((cid, cosine(vectors["pr"], v)) for cid, v in doc_vectors.items()), key=lambda kv: -kv[1])
        for i, (cid, s) in enumerate(sims):
            c = next(c for c in d.candidates if str(c["number"]) == cid)
            c["dense"], c["dense_rank"] = round(s, 4), i + 1
        top = [cid for cid, _ in sims[:SHORTLIST]]
        if retrieval == "hybrid":
            lexical = dict(lexical_scores(lexical_pr_text(pr), {str(c["number"]): lexical_issue_text(c) for c in d.candidates}))
            fused = fuse({"lexical": lexical, "dense": dict(sims)})
            for i, f in enumerate(fused):
                c = next(c for c in d.candidates if str(c["number"]) == f.id)
                c["hybrid"], c["hybrid_rank"] = round(f.score, 8), i + 1
            top = [f.id for f in fused[:SHORTLIST]]
            d.notes.append(f"hybrid retrieval: the rerank shortlist takes the top {SHORTLIST} of {FUSION_RULE}")
        added = [cid for cid in top if cid not in shortlist]
        shortlist |= set(top)
        sie.note(doc_call, f"{'hybrid (BM25 + dense, fused by rank)' if retrieval == 'hybrid' else 'dense recall'} "
                           f"shortlisted {len(top)} issues; {len(added)} were not found by explicit links "
                           f"or keyword search: " + ", ".join("#" + a for a in added[:8]))
        d.strategy = "sie"
    else:
        shortlist |= {cid for cid, _ in bm[:SHORTLIST]}
        d.notes.append("SIE dense recall unavailable; the shortlist uses BM25")
    items = [(cid, docs[cid]) for cid in sorted(shortlist, key=int)]
    scores, call = sie.score("discovery.rerank", query, items, INSTRUCTION, purpose=f"rerank {len(items)} shortlisted issues")
    _require(sie, call, "discovery.rerank")
    if scores:
        d.strategy = "sie"
        ordered = sorted(scores.items(), key=lambda kv: -kv[1])
        for i, (cid, s) in enumerate(ordered):
            c = next(c for c in d.candidates if str(c["number"]) == cid)
            c["rerank"], c["rerank_rank"] = round(s, 4), i + 1
        promoted = [cid for cid, s in ordered if s >= RERANK_THRESHOLD and cid not in explicit]
        sie.note(call, f"{sum(1 for _, s in ordered if s >= RERANK_THRESHOLD)} of {len(ordered)} scored at or above "
                       f"{RERANK_THRESHOLD}; added as similar (not explicitly linked): " + (", ".join("#" + p for p in promoted[:8]) or "none"))
    else:
        d.strategy = "bm25"
        d.notes.append("SIE rerank unavailable (" + (call.status if call else "off") + "); similarity uses BM25 top 3, marked for review")


def relate(d: Discovery, pr: PullRecord, max_related: int = 30) -> None:
    out: list[RelatedIssue] = []
    for c in d.candidates:
        n = c["number"]
        rel = list(pr.explicit.get(n, []))
        if d.strategy == "sie" and c.get("rerank") is not None and c["rerank"] >= RERANK_THRESHOLD and not rel:
            rel.append(f"semantically similar to the PR (SIE rerank {c['rerank']:.2f} >= {RERANK_THRESHOLD})")
        elif d.strategy != "sie" and c.get("bm25_rank", 99) <= 3 and c.get("bm25", 0) > 0 and not rel:
            rel.append(f"textually similar to the PR (BM25 rank {c['bm25_rank']}); needs review")
        if not rel:
            continue
        ranks = {k: c[f"{k}_rank"] for k in ("bm25", "dense", "hybrid", "rerank") if f"{k}_rank" in c}
        scores = {k: c[k] for k in ("bm25", "dense", "hybrid", "rerank") if k in c}
        out.append(RelatedIssue(number=n, title=c["title"], url=c["url"], state=c["state"], created_at=c["created_at"],
                                closed_at=c.get("closed_at"), author=c["author"], relationships=rel,
                                evidence=c["sources"][:4], explicit=n in pr.explicit,
                                after_merge=bool(pr.merged_at and c["created_at"] > pr.merged_at), ranks=ranks, scores=scores))
    d.related = sorted(out, key=priority)[:max_related]


def add_linked(d: Discovery, pr: PullRecord, issue_number: int, events: list[dict], gh: GitHub, cutoff: str | None) -> list[int]:
    """One hop: issues that a related issue's timeline links (duplicates, cross-references from issues)."""
    known = {r.number for r in d.related}
    added = []
    for ev in events:
        n = ev.get("source_number")
        if ev.get("event") != "cross-referenced" or not n or ev.get("source_is_pr") or n in known or n == pr.number \
                or ev.get("source_repo") != f"{pr.owner}/{pr.repo}":
            continue
        try:
            item = gh.issue(pr.owner, pr.repo, n)
        except GitHubError:
            continue
        if "pull_request" in item or not visible(item.get("created_at", ""), cutoff):
            continue
        d.related.append(RelatedIssue(number=n, title=item.get("title", ""), url=item.get("html_url", ""),
                                      state=item.get("state", ""), created_at=item.get("created_at", ""),
                                      closed_at=item.get("closed_at"), author=(item.get("user") or {}).get("login", ""),
                                      relationships=[f"links to related issue #{issue_number} (timeline cross-reference)"],
                                      evidence=["timeline"], explicit=False,
                                      after_merge=bool(pr.merged_at and item.get("created_at", "") > pr.merged_at)))
        known.add(n)
        added.append(n)
    return added


REPRO_ORDER = {"sufficient": 0, "partial": 1, "insufficient": 2}


def priority(r: RelatedIssue, recent_since: str | None = None) -> tuple:
    """Order for investigation: reports after the merge (they ask whether the fix works); linked or similar
    reports opened since the last release before the merge (they describe the behaviour being changed);
    older issues linked by closing keywords or cross-references; SIE-similar; then mentions. Within a tier,
    issues with enough reproduction information come first."""
    rel = " ".join(r.relationships)
    linked = any(k in rel for k in ("closing keyword", "cross-referenced", "links to related issue", "semantically similar"))
    if r.after_merge:
        tier = 0
    elif linked and recent_since and r.created_at >= recent_since:
        tier = 1
    elif "closing keyword" in rel or "cross-referenced" in rel:
        tier = 2
    elif "links to related issue" in rel or "semantically similar" in rel:
        tier = 3
    elif "mention" in rel:
        tier = 4
    else:
        tier = 5
    return (tier, not r.explicit, REPRO_ORDER.get(r.reproduction_info, 2), -r.scores.get("rerank", -1.0),
            r.ranks.get("bm25", 999), r.number)
