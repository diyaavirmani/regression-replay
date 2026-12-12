"""Retrieval ablation on development data: BM25, BM25 with identifiers, dense, rerank and hybrid, side by side.

    python benchmarks/retrieval_ablation.py            # write benchmarks/results/retrieval_ablation.json
    python benchmarks/retrieval_ablation.py --check    # exit 1 if the committed file differs from a fresh computation
    python benchmarks/retrieval_ablation.py --sie plan # list the SIE requests the unmeasured arms need; sends nothing
    python benchmarks/retrieval_ablation.py --sie live --sie-budget B.json
                                                       # send exactly those requests within a budget a person approved
                                                       # with `rr sie-approve`, record them, then rerun without --sie

Development data only: the V1 queries of benchmarks/cases.json whose role is main or development (the spent
humanize-479 holdout is listed and excluded), their frozen pools in benchmarks/results/pools, and the three recorded
V2 investigations (after_merge, with SIE). The default run sends nothing and needs no key, no clone, no Docker and no
network: local arms are computed, SIE arms are read from recordings, and a recording is used only when it was made
for exactly the same request (query text, items, instruction, model), which the script checks by digest or
fingerprint. Anything without such a recording is "not measured" with the request it needs; nothing is filled in.

V1 arms (rank the pool's tests for the claim; label = the acceptable first test):
  changed_first, bm25 (shipped), bm25_ids (identifiers kept whole, positive scores only), dense (Qwen3-Embedding-4B
  cosine; no V1 recording exists), rerank (the shipped ``sie`` strategy), hybrid (the shipped ``hybrid`` strategy:
  reciprocal rank fusion of bm25_ids and rerank).
V2 arms (rank the discovery candidates for the PR; label = the target issues of benchmarks/v2/labels.json):
  bm25 (shipped), bm25_ids, dense (recorded embeddings), dense_rerank (the shipped pipeline: explicit references,
  keyword-search hits and the dense top 15 reranked), hybrid (fusion of bm25_ids and dense), hybrid_rerank (explicit
  references, keyword-search hits and the hybrid top 15 reranked: ``rr investigate --retrieval hybrid``).
Explicit links get no bonus in any arm; the two rerank arms add them to the shortlist in exactly the same way.
Raw scores have different scales (BM25 unbounded, cosine -1..1, reranker raw relevance) and none is a probability.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from regression_replay.agent import load_claim  # noqa: E402
from regression_replay.investigate import discovery as disc  # noqa: E402
from regression_replay.investigate.github import GitHub, parse_pr_url  # noqa: E402
from regression_replay.investigate.ingest import ingest_pr  # noqa: E402
from regression_replay.investigate.sie import SieService, cosine  # noqa: E402
from regression_replay.models import CandidatePool, Ranking, digest  # noqa: E402
from regression_replay.ranking import SIE_INSTRUCTION, bm25, changed_first, hybrid  # noqa: E402
from regression_replay.retrieval import FUSION_RULE, LEXICAL_MODEL, fuse, lexical_scores, positions  # noqa: E402

OUT = "benchmarks/results/retrieval_ablation.json"
STORE = ROOT / "benchmarks" / "results" / "sie-ablation"     # recordings made by this script (--sie live)
V1_ARMS = ("changed_first", "bm25", "bm25_ids", "dense", "rerank", "hybrid")
V2_ARMS = ("bm25", "bm25_ids", "dense", "dense_rerank", "hybrid", "hybrid_rerank")
V2_CASES = {"click-3030": "pallets/click", "humanize-479": "python-humanize/humanize", "kestra-231": "kestra-io/plugin-mongodb"}
RECALL_INSTRUCTION = "Represent this pull request to find issue reports it may resolve"
V1_DENSE_INSTRUCTION = "Represent this bug report to find the automated test that exercises the reported behaviour"
KS = (3, 8, 15)
PENDING = ("python benchmarks/retrieval_ablation.py --sie live --sie-budget <budget.json approved with rr sie-approve> "
           "&& python benchmarks/retrieval_ablation.py")


class AblationError(RuntimeError):
    """A committed input no longer matches what it claims to be (a digest, a rank or a fingerprint differs)."""


def need(ok, why: str) -> None:
    if not ok:
        raise AblationError(why)


def read(rel: str | Path):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


class Sie:
    """Ablation-owned SIE access: replays this script's recordings (recorded), counts requests (plan) or sends them
    within an approved budget (live). Every call is kept so the output can say what was sent."""

    def __init__(self, mode: str, budget: str | None):
        self.mode = mode
        if mode == "live":
            from regression_replay.policy import Approval, AuditLog, Policy
            from regression_replay.ranking import SieClient
            from regression_replay.investigate.sie import SieBudget
            need(budget, "--sie live needs --sie-budget")
            b = SieBudget.model_validate_json(Path(budget).read_text(encoding="utf-8"))
            approval_file = Path(budget).with_suffix(".approval.json")
            approvals = [Approval.model_validate(a) for a in json.loads(approval_file.read_text(encoding="utf-8"))] \
                if approval_file.exists() else []
            STORE.mkdir(parents=True, exist_ok=True)
            policy = Policy(AuditLog(STORE / "audit.jsonl", "retrieval-ablation"), approvals)
            self.svc = SieService("live", STORE, SieClient(), policy, b, ledger=Path(budget).with_suffix(".ledger.jsonl"))
        else:
            self.svc = SieService(mode, STORE)
        self.plan = SieService("plan", None)        # always counts what each missing request would cost

    def encode(self, items, is_query, instruction=None):
        self.plan.encode("discovery.ablation", items, is_query=is_query, purpose="ablation", instruction=instruction)
        vectors, call = self.svc.encode("discovery.ablation", items, is_query=is_query, purpose="ablation",
                                        instruction=instruction)
        return vectors, call, self.plan.calls[-1]

    def score(self, query, items, instruction):
        self.plan.score("discovery.ablation", query, items, instruction, purpose="ablation")
        scores, call = self.svc.score("discovery.ablation", query, items, instruction, purpose="ablation")
        return scores, call, self.plan.calls[-1]


def need_request(planned) -> dict:
    return {"requests": 1, "input_items": planned.input_items, "input_chars": planned.input_chars,
            "estimated_credits": planned.estimated_credits, "model": planned.model, "request_digest": planned.request_digest[:24]}


def order_of(scores: dict[str, float], positive_only: bool = False) -> list[str]:
    ranked = positions(scores, positive_only=positive_only)
    return sorted(ranked, key=ranked.get)


# ---------------------------------------------------------------------------------------------------------- V1
def same_query_claims(claim_path: str, query_digest: str) -> set[str]:
    """Fingerprints of the claim and of every earlier version of it (examples/cases/history) with the same query
    text: a recording made under any of them was made for exactly this query."""
    name = Path(claim_path).name.removesuffix(".claim.toml")
    fps = {load_claim(ROOT / claim_path).fingerprint()[:16]}
    for old in sorted((ROOT / "examples" / "cases" / "history").glob(f"{name}.v*.claim.toml")):
        c = load_claim(old)
        if digest(c.query_text()) == query_digest:
            fps.add(c.fingerprint()[:16])
    return fps


def recorded_rerank(query: str, pool: CandidatePool) -> tuple[Ranking | None, str | None]:
    """A full recorded ``sie`` ranking for exactly this query and pool, from a committed V1 run."""
    for path in sorted((ROOT / "evidence").glob("*/rankings.json")):
        if "holdout" in path.parent.name or "humanize-479" in path.parent.name:
            continue
        for r in json.loads(path.read_text(encoding="utf-8")):
            if r["strategy"] == "sie" and not r.get("excluded") and r["query_fingerprint"] == digest(query) and \
                    r["pool_fingerprint"] == pool.fingerprint():
                return Ranking.model_validate(r), path.relative_to(ROOT).as_posix()
    return None, None


def recorded_row(query_id: str, strategy: str, pool: CandidatePool, fps: set[str], accepted: list[str]) -> dict | None:
    """The latest measured row of benchmarks/results/ranking.json for this query, pool and query text."""
    rows = [(run["measured_at"], row) for run in read("benchmarks/results/ranking.json")["runs"] for row in run["rows"]
            if row["query_id"] == query_id and row["strategy"] == strategy and row["status"] == "measured"
            and row["candidate_pool_hash"] == pool.fingerprint()[:16] and row["query_fingerprint"] in fps
            and row["accepted"] == accepted]
    return max(rows, key=lambda x: x[0])[1] if rows else None


def v1_row(order: list[str], by_id: dict, accepted: list[str], source: str, **extra) -> dict:
    sel = [by_id[c].selector for c in order]
    rank = min((sel.index(a) + 1 for a in accepted if a in sel), default=None)
    return {"status": "measured", "top1": sel[0] if sel else None, "top1_hit": bool(sel) and sel[0] in accepted,
            "label_rank": rank, "ranked": len(sel), "source": source, **extra}


def not_measured(why: str, planned: list) -> dict:
    return {"status": "not measured", "top1": None, "top1_hit": None, "label_rank": None, "why": why,
            "pending": {"command": PENDING, "requests": len(planned),
                        "input_chars": sum(p.input_chars for p in planned),
                        "estimated_credits": round(sum(p.estimated_credits for p in planned), 1)}}


def v1(sie: Sie) -> dict:
    labels = read("benchmarks/labels.json")
    queries, excluded = [], []
    pool_vectors: dict[str, tuple] = {}
    counted: set[str] = set()
    for case in read("benchmarks/cases.json")["cases"]:
        if case["role"] not in ("main", "development"):
            excluded += [{"query_id": q["id"], "role": case["role"], "why": "holdout (spent): not development data"}
                         for q in case["queries"]]
            continue
        pool = CandidatePool.model_validate_json((ROOT / "benchmarks" / "results" / "pools" / f"{case['id']}.json")
                                                 .read_text(encoding="utf-8"))
        by_id = {c.id: c for c in pool.candidates}
        texts = {c.id: c.rank_text() for c in pool.candidates}
        for q in case["queries"]:
            claim = load_claim(ROOT / q["claim"])
            query = claim.query_text()
            accepted = labels[q["id"]]["acceptable"]
            fps = same_query_claims(q["claim"], digest(query))
            arms: dict[str, dict] = {}
            arms["changed_first"] = v1_row([e.candidate_id for e in changed_first(query, pool).entries], by_id,
                                           accepted, "local computation")
            shipped = bm25(query, pool)
            arms["bm25"] = v1_row([e.candidate_id for e in shipped.entries], by_id, accepted, "local computation",
                                  top1_score=shipped.entries[0].score)
            rec = recorded_row(q["id"], "bm25", pool, fps, accepted)
            need(rec is None or (rec["top1"], rec["label_rank"]) == (arms["bm25"]["top1"], arms["bm25"]["label_rank"]),
                 f"{q['id']}: recomputed BM25 differs from benchmarks/results/ranking.json")
            lex = dict(lexical_scores(query, texts))
            arms["bm25_ids"] = v1_row(order_of(lex, positive_only=True), by_id, accepted, "local computation")
            # dense: no V1 embedding was ever recorded; this script's store may hold one made by --sie live
            if case["id"] not in pool_vectors:
                pool_vectors[case["id"]] = sie.encode(list(texts.items()), is_query=False)
            dv, dcall, dplan = pool_vectors[case["id"]]
            qv, qcall, qplan = sie.encode([("query", query)], is_query=True, instruction=V1_DENSE_INSTRUCTION)
            if dv and qv:
                sims = {cid: cosine(qv["query"], v) for cid, v in dv.items()}
                arms["dense"] = v1_row(order_of(sims), by_id, accepted, f"recording:{qcall.recording} + {dcall.recording}")
            else:
                missing = [p for p, c in ((dplan, dcall), (qplan, qcall)) if c.status != "ok"
                           and not (p is dplan and case["id"] in counted)]
                counted.add(case["id"])
                arms["dense"] = not_measured("no recorded embeddings for this pool and query", missing)
            full, src = recorded_rerank(query, pool)
            if full is None:
                items = [(c.id, c.rank_text()) for c in pool.candidates]
                scores, call, planned = sie.score(query, items, SIE_INSTRUCTION)
                if scores:
                    full = Ranking(strategy="sie", model="Qwen/Qwen3-Reranker-4B", query_fingerprint=digest(query),
                                   pool_fingerprint=pool.fingerprint(), candidate_count=len(items), latency_ms=0.0,
                                   entries=[])
                    from regression_replay.ranking import _entries
                    full = full.model_copy(update={"entries": _entries(list(scores.items()))})
                    src = f"recording:{call.recording}"
            if full is not None:
                arms["rerank"] = v1_row([e.candidate_id for e in full.entries], by_id, accepted, src,
                                        top1_score=full.entries[0].score, full_scores=True)
                fused = hybrid(query, pool, None, sie_ranking=full)
                need(fused.usage.get("reused_sie_ranking"), f"{q['id']}: hybrid did not reuse the recorded ranking")
                arms["hybrid"] = v1_row([e.candidate_id for e in fused.entries], by_id, accepted,
                                        f"local fusion of bm25_ids and {src}", model=fused.model)
            else:
                row = recorded_row(q["id"], "sie", pool, fps, accepted)
                arms["rerank"] = ({"status": "measured", "top1": row["top1"], "top1_hit": row["top1_hit"],
                                   "label_rank": row["label_rank"], "ranked": row["candidate_pool_size"],
                                   "source": "benchmarks/results/ranking.json (top 1 and label rank only; the full "
                                             "scores were not kept)", "full_scores": False}
                                  if row else not_measured("no recorded SIE ranking for this query and pool", [planned]))
                arms["hybrid"] = not_measured("the hybrid needs every reranker score; only the top 1 and the label "
                                              "rank of this query's SIE ranking were kept", [planned])
            queries.append({"query_id": q["id"], "role": case["role"], "query_digest": digest(query)[:16],
                            "pool": {"size": len(pool.candidates), "fingerprint": pool.fingerprint()[:16]},
                            "accepted": accepted, "arms": arms})
    return {"queries": queries, "excluded": excluded, "arms": summarise_v1(queries)}


def summarise_v1(queries: list[dict]) -> dict:
    out = {}
    for arm in V1_ARMS:
        rows = [q["arms"][arm] for q in queries]
        done = [r for r in rows if r["status"] == "measured"]
        status = "measured" if len(done) == len(rows) else "partly measured" if done else "not measured"
        entry = {"status": status, "queries_measured": {"numerator": len(done), "denominator": len(rows)},
                 "top1_hits": {"numerator": sum(1 for r in done if r["top1_hit"]), "denominator": len(done)},
                 "label_in_top3": {"numerator": sum(1 for r in done if r["label_rank"] and r["label_rank"] <= 3),
                                   "denominator": len(done)}}
        missing = [r["pending"] for r in rows if r["status"] != "measured"]
        if missing:
            entry["pending"] = {"command": PENDING, "requests": sum(m["requests"] for m in missing),
                                "input_chars": sum(m["input_chars"] for m in missing),
                                "estimated_credits": round(sum(m["estimated_credits"] for m in missing), 1),
                                "queries": [q["query_id"] for q in queries if q["arms"][arm]["status"] != "measured"]}
        out[arm] = entry
    if "pending" in out["dense"]:
        out["dense"]["pending"]["note"] = ("one Qwen3-Embedding-4B encode request per query and one per pool; a pool's "
                                           "request is counted once, with the first query that uses it")
    return out


# ---------------------------------------------------------------------------------------------------------- V2
def ranks_of(order: list[str]) -> dict[int, int]:
    return {int(cid): i for i, cid in enumerate(order, 1)}


def v2_arm(order: list[str] | None, targets: list[int], unlinked: list[int], source: str, scores=None,
           threshold_note: bool = False) -> dict:
    if order is None:
        return {"status": "not measured", "source": source}
    r = ranks_of(order)
    row = {"status": "measured", "source": source, "ranked": len(order), "target_ranks": {str(t): r.get(t) for t in targets}}
    for k in KS:
        row[f"hits_at_{k}"] = {"numerator": sum(1 for t in targets if r.get(t) and r[t] <= k), "denominator": len(targets)}
        row[f"unlinked_hits_at_{k}"] = {"numerator": sum(1 for t in unlinked if r.get(t) and r[t] <= k),
                                        "denominator": len(unlinked)}
    if threshold_note and scores is not None:
        row["unlinked_at_or_above_0_5"] = {"numerator": sum(1 for t in unlinked if scores.get(str(t), -1) >= 0.5),
                                           "denominator": len(unlinked)}
    return row


def v2(sie: Sie) -> dict:
    labels = read("benchmarks/v2/labels.json")["cases"]
    cases, used = {}, []
    for case in V2_CASES:
        ev = ROOT / "evidence" / "v2" / case
        inv = read(f"evidence/v2/{case}/after_merge/investigation.json")
        owner, name, number = parse_pr_url(inv["pr_url"])
        pr = ingest_pr(GitHub(snapshot_dir=ev / "github", offline=True, home=(owner, name)), owner, name, number, None, "-")
        query = disc.pr_query_text(pr)
        cands = inv["discovery"]["candidates"]
        docs = {str(c["number"]): disc.issue_text(c) for c in cands}
        recorded = SieService("recorded", ev / "sie")
        qv, qcall = recorded.encode("discovery.recall", [("pr", query)], is_query=True, purpose="r",
                                    instruction=RECALL_INSTRUCTION)
        dv, dcall = recorded.encode("discovery.recall", list(docs.items()), is_query=False, purpose="r")
        need(qv and dv, f"{case}: the rebuilt recall requests have no recording (the query or the texts differ)")
        sims = sorted(((cid, cosine(qv["pr"], v)) for cid, v in dv.items()), key=lambda kv: -kv[1])
        by_num = {str(c["number"]): c for c in cands}
        need(all(by_num[cid]["dense_rank"] == i for i, (cid, _) in enumerate(sims, 1)), f"{case}: dense ranks differ")
        bm = sorted(disc.bm25_scores(query, docs), key=lambda kv: -kv[1])
        need(all(by_num[cid]["bm25_rank"] == i for i, (cid, _) in enumerate(bm, 1)), f"{case}: BM25 ranks differ")
        explicit = {cid for cid, c in by_num.items() if "explicit reference" in c["sources"]}
        searched = {cid for cid, c in by_num.items() if any(s.startswith("search") for s in c["sources"])}
        dense_short = explicit | searched | {cid for cid, _ in sims[:disc.SHORTLIST]}
        items = [(cid, docs[cid]) for cid in sorted(dense_short, key=int)]
        rr, rcall = recorded.score("discovery.rerank", query, items, disc.INSTRUCTION, purpose="r")
        need(rr, f"{case}: the rebuilt rerank request has no recording")
        need(all(by_num[cid].get("rerank_rank") == i for i, cid in enumerate(order_of(rr), 1)), f"{case}: rerank differs")
        lex = dict(disc.lexical_scores(disc.lexical_pr_text(pr), {str(c["number"]): disc.lexical_issue_text(c)
                                                                  for c in cands}))
        fused = fuse({"lexical": lex, "dense": dict(sims)})
        hyb_short = explicit | searched | {f.id for f in fused[:disc.SHORTLIST]}
        h_items = [(cid, docs[cid]) for cid in sorted(hyb_short, key=int)]
        h_scores, h_call = recorded.score("discovery.rerank", query, h_items, disc.INSTRUCTION, purpose="r")
        h_source = f"recording:{h_call.recording}" if h_scores else None
        planned = None
        if not h_scores:
            h_scores, h_call, planned = sie.score(query, h_items, disc.INSTRUCTION)
            h_source = f"recording:{h_call.recording} (benchmarks/results/sie-ablation)" if h_scores else None
        used += [qcall.recording, dcall.recording, rcall.recording] + ([h_call.recording] if h_scores else [])
        targets = sorted(labels[case]["target_issues"])
        linked = {int(n) for n in inv["pr"]["explicit"]}
        unlinked = [t for t in targets if t not in linked]
        rec = lambda name: f"recording:{name}"  # noqa: E731
        arms = {
            "bm25": v2_arm([cid for cid, _ in bm], targets, unlinked, "local computation (matches the recorded ranks)"),
            "bm25_ids": v2_arm(order_of(lex, positive_only=True), targets, unlinked, "local computation"),
            "dense": v2_arm([cid for cid, _ in sims], targets, unlinked, f"{rec(qcall.recording)} + {rec(dcall.recording)}"),
            "dense_rerank": v2_arm(order_of(rr), targets, unlinked, rec(rcall.recording), rr, threshold_note=True),
            "hybrid": v2_arm([f.id for f in fused], targets, unlinked, "local fusion of bm25_ids and the recorded dense "
                                                                        "ranking"),
            "hybrid_rerank": v2_arm(order_of(h_scores) if h_scores else None, targets, unlinked,
                                    h_source or "no recording for this request", h_scores, threshold_note=True),
        }
        if not h_scores:
            arms["hybrid_rerank"]["pending"] = {"command": PENDING, **need_request(planned),
                                                "product_command": f"rr investigate {inv['pr_url']} --repo "
                                                f"../workspaces/<{V2_CASES[case].split('/')[1]} clone> --out <new dir> "
                                                f"--snapshots evidence/v2/{case}/github --offline --retrieval hybrid "
                                                "--sie live --sie-budget <approved budget.json>"}
        cases[case] = {"pr": inv["pr_url"], "candidates": len(cands), "targets": targets, "unlinked_targets": unlinked,
                       "dense_shortlist": len(dense_short), "hybrid_shortlist": len(hyb_short),
                       "shortlist_only_dense": sorted((int(x) for x in dense_short - hyb_short)),
                       "shortlist_only_hybrid": sorted((int(x) for x in hyb_short - dense_short)), "arms": arms}
    return {"cases": cases, "arms": summarise_v2(cases), "recordings": sorted(set(used))}


def summarise_v2(cases: dict) -> dict:
    out = {}
    for arm in V2_ARMS:
        rows = [(name, c["arms"][arm]) for name, c in cases.items()]
        done = [r for _, r in rows if r["status"] == "measured"]
        status = "measured" if len(done) == len(rows) else "partly measured" if done else "not measured"
        entry = {"status": status, "cases_measured": {"numerator": len(done), "denominator": len(rows)}}
        for k in KS:
            for key in (f"hits_at_{k}", f"unlinked_hits_at_{k}"):
                entry[key] = {"numerator": sum(r[key]["numerator"] for r in done),
                              "denominator": sum(r[key]["denominator"] for r in done)}
        missing = [(n, r["pending"]) for n, r in rows if r["status"] != "measured"]
        if missing:
            entry["pending"] = {"command": PENDING, "requests": sum(p["requests"] for _, p in missing),
                                "input_chars": sum(p["input_chars"] for _, p in missing),
                                "estimated_credits": round(sum(p["estimated_credits"] for _, p in missing), 1),
                                "cases": [n for n, _ in missing]}
        out[arm] = entry
    return out


# ---------------------------------------------------------------------------------------------------------- output
def frac(v: dict) -> str:
    return f"{v['numerator']}/{v['denominator']}"


def tables(data: dict) -> str:
    lines = ["V1 (development queries; label = acceptable first test)", "arm             status            top-1     label in top 3"]
    for arm, s in data["v1"]["arms"].items():
        lines.append(f"{arm:15} {s['status']:17} {frac(s['top1_hits']):9} {frac(s['label_in_top3'])}")
    lines += ["", "V2 (after_merge discovery; label = target issues)",
              "arm             status            @3      @8      @15     unlinked @15"]
    for arm, s in data["v2"]["arms"].items():
        lines.append(f"{arm:15} {s['status']:17} {frac(s['hits_at_3']):7} {frac(s['hits_at_8']):7} "
                     f"{frac(s['hits_at_15']):7} {frac(s['unlinked_hits_at_15'])}")
    return "\n".join(lines)


def build(sie: Sie) -> dict:
    data = {"schema": "rr.retrieval-ablation/1",
            "note": "development data only; local arms computed, SIE arms read from recordings made for exactly the "
                    "same request; nothing unmeasured is filled in. Raw scores are not probabilities.",
            "fusion_rule": FUSION_RULE, "lexical_model": LEXICAL_MODEL,
            "v1": v1(sie), "v2": v2(sie)}
    live = [c for c in sie.svc.calls if c.mode == "live" and c.status == "ok"]
    data["sie_requests_sent"] = len(live)
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed file differs from a fresh computation")
    ap.add_argument("--sie", choices=["recorded", "plan", "live"], default="recorded",
                    help="recorded (default): replay this script's recordings only; plan: count the missing requests; "
                         "live: send them within --sie-budget (spends credits)")
    ap.add_argument("--sie-budget", help="approved SIE budget JSON (live only)")
    args = ap.parse_args(argv)
    sie = Sie(args.sie, args.sie_budget)
    data = build(sie)
    if args.sie != "recorded":
        calls = [c for c in sie.svc.calls if c.status not in ("ok",)] if args.sie == "plan" else sie.svc.calls
        for c in calls:
            print(f"{c.status:18} {c.model:26} items={c.input_items:4} chars={c.input_chars:7} "
                  f"est_credits={c.estimated_credits:8.1f} {c.request_digest[:24]}")
        print(f"{len(calls)} request(s); {data['sie_requests_sent']} sent. The ablation file is written only by a "
              "recorded run (rerun without --sie).")
        return 0
    text = json.dumps(data, indent=1) + "\n"
    path = ROOT / OUT
    if args.check:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            print(f"{OUT} differs from a fresh computation; run python benchmarks/retrieval_ablation.py")
            return 1
        print(f"{OUT} matches a fresh computation\n\n" + tables(data))
        return 0
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT}\n\n" + tables(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
