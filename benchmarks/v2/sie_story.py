"""Where Superlinked SIE changed the work for Click PR #3030 and issue #3085, read only from committed files.

    python benchmarks/v2/sie_story.py          # write benchmarks/v2/sie_story.json and docs/sie-3085.md
    python benchmarks/v2/sie_story.py --check  # exit 1 if either committed file differs from a fresh regeneration

Standard library only. The generator reads committed evidence (the recorded investigations, plan, executions,
outcomes, regenerated recommendations and drafts, GitHub snapshots, SIE recordings and the spend ledger), the
committed comparison files in benchmarks/, and the source lines that hold the inclusion rules. It sends nothing: no
network, no SIE request, no Docker. Every figure comes from one of those files, and every shape the story relies on
is checked: a missing key, a rank that disagrees with the SIE recording it came from, or a rule line that no longer
exists stops the generator with ``StoryError`` instead of writing a story.

The fixed-budget comparison reuses the rankings each recorded investigation already holds. Dense ranks are
recomputed from the recorded embeddings and rerank ranks from the recorded scores, and both must match the
investigation record. Nothing is scored again, no missing score is filled in, and reports without a label are listed
but never counted as hits or misses. Raw scores (BM25, cosine, reranker output) are not probabilities.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_JSON = "benchmarks/v2/sie_story.json"
OUT_MD = "docs/sie-3085.md"
SCHEMA = "regression-replay/sie-story/1"
CASE, ISSUE, PR, REPOSITORY = "click-3030", 3085, 3030, "pallets/click"
INV = f"evidence/v2/{CASE}/after_merge"
CASE_NAMES = {"click-3030": "Click #3030", "humanize-479": "Humanize #479", "kestra-231": "Kestra #231"}
# GitHub snapshot files for #3085. File names are digests of the request; the URL stored inside is checked.
ISSUE_SNAPSHOT = f"evidence/v2/{CASE}/github/4e7d636822d0983726293411.json"
COMMENTS_SNAPSHOT = f"evidence/v2/{CASE}/github/01e7cb1aab44cc958ae8d6c0.json"
API = f"https://api.github.com/repos/{REPOSITORY}/issues/{ISSUE}"
EXPERIMENTS = (("Original check", "i3085_s1"), ("Control", "i3085_s1_given"))
EXPERIMENTAL_STAGES = ("extraction.fields", "classification.stance")
DISCOVERY = "src/regression_replay/investigate/discovery.py"
SIE = "src/regression_replay/investigate/sie.py"
CLI = "src/regression_replay/investigate/cli.py"
WORKFLOW = "src/regression_replay/investigate/workflow.py"
EVALUATE = "benchmarks/v2/evaluate.py"
COMPARISON = "benchmarks/v2/sie_comparison.json"
RESULTS = "benchmarks/v2/results.json"
LABELS = "benchmarks/v2/labels.json"
V1_METRICS = "benchmarks/results/metrics.json"
LEDGER = "evidence/v2/sie-budget.ledger.jsonl"
ARMS = ("bm25", "sie_dense", "bm25_on_shortlist", "sie_rerank")


class StoryError(RuntimeError):
    """A committed input is missing or no longer has the shape this story was written against."""


def need(ok: object, why: str) -> None:
    if not ok:
        raise StoryError(why)


def one(items, why: str):
    items = list(items)
    need(len(items) == 1, f"{why}: expected exactly one, found {len(items)}")
    return items[0]


def at(obj, *keys, src: str):
    for k in keys:
        try:
            obj = obj[k]
        except (KeyError, IndexError, TypeError):
            raise StoryError(f"{src}: no {'/'.join(str(x) for x in keys)}") from None
    return obj


class Inputs:
    """Reads committed files under ``root`` and remembers which ones were read."""

    def __init__(self, root: Path):
        self.root = root
        self.read: set[str] = set()

    def text(self, rel: str) -> str:
        p = self.root / rel
        need(p.is_file(), f"{rel}: missing")
        self.read.add(rel)
        return p.read_text(encoding="utf-8")

    def json(self, rel: str):
        try:
            return json.loads(self.text(rel))
        except ValueError as exc:
            raise StoryError(f"{rel}: not valid JSON ({exc})") from None

    def glob(self, pattern: str) -> list[str]:
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.glob(pattern) if p.is_file())

    def line(self, rel: str, pattern: str) -> tuple[str, re.Match]:
        """The single source line matching ``pattern``, as ``path#Ln`` and the match."""
        hits = [(i, m) for i, text in enumerate(self.text(rel).splitlines(), 1) for m in [re.search(pattern, text)] if m]
        need(len(hits) == 1, f"{rel}: expected one line matching {pattern!r}, found {len(hits)}")
        i, m = hits[0]
        return f"{rel}#L{i}", m


def rule(inp: Inputs, rel: str, pattern: str) -> dict:
    ref, m = inp.line(rel, pattern)
    return {"code": ref, "line": m.string.strip()}


def read_rules(inp: Inputs) -> dict:
    r: dict = {}
    ref, m = inp.line(DISCOVERY, r"^SHORTLIST = (\d+)$")
    r["shortlist_size"] = {"value": int(m.group(1)), "code": ref, "line": m.string.strip()}
    r["shortlist_base"] = rule(inp, DISCOVERY, r"^\s+shortlist = set\(explicit\) \| searched$")
    r["dense_top"] = rule(inp, DISCOVERY, r"^\s+top = \[cid for cid, _ in sims\[:SHORTLIST\]\]$")
    r["rerank_pool"] = rule(inp, DISCOVERY, r"^\s+items = \[\(cid, docs\[cid\]\) for cid in sorted\(shortlist, key=int\)\]$")
    r["explicit"] = rule(inp, DISCOVERY, r"^\s+rel = list\(pr\.explicit\.get\(n, \[\]\)\)$")
    r["with_sie"] = rule(inp, DISCOVERY, r'^\s+if d\.strategy == "sie" and c\.get\("rerank"\) is not None and '
                                         r'c\["rerank"\] >= RERANK_THRESHOLD and not rel:$')
    ref, m = inp.line(DISCOVERY, r'^\s+elif d\.strategy != "sie" and c\.get\("bm25_rank", 99\) <= (\d+) and '
                                 r'c\.get\("bm25", 0\) > 0 and not rel:$')
    r["without_sie"] = {"value": int(m.group(1)), "code": ref, "line": m.string.strip()}
    ref, m = inp.line(SIE, r"^RERANK_THRESHOLD = (\d+\.\d+)\b")
    r["threshold"] = {"value": float(m.group(1)), "code": ref, "line": m.string.split("#")[0].strip()}
    for key, cap in (("dense_model", "dense_embedding"), ("rerank_model", "rerank")):
        ref, m = inp.line(SIE, rf'^\s+"{cap}": "([^"]+)",$')
        r[key] = {"value": m.group(1), "code": ref}
    for key, ep in (("dense_endpoint", "encode"), ("rerank_endpoint", "score")):
        ref, m = inp.line(SIE, rf'f"(/v1/{ep}/)\{{model\}}"')
        r[key] = {"value": m.group(1), "code": ref}
    ref, m = inp.line(SIE, r"allow_fallback: bool = False, experimental: bool = (False|True)\):$")
    r["experimental_default"] = {"value": m.group(1) == "True", "code": ref, "line": m.string.strip()}
    r["experimental_flag"] = rule(inp, CLI, r'p\.add_argument\("--sie-experimental", action="store_true",$')
    r["experimental_gate"] = rule(inp, WORKFLOW, r'^\s+experimental = \(sie\.enabled\(\) or sie\.mode == "plan"\) and sie\.experimental$')
    ref, m = inp.line(CLI, r'p\.add_argument\("--max-issues", type=int, default=(\d+)\)$')
    ref2, m2 = inp.line(EVALUATE, r"max_issues=(\d+), sie=sie,")
    need(m.group(1) == m2.group(1), f"{CLI} --max-issues default and {EVALUATE} max_issues disagree")
    r["max_issues"] = {"value": int(m.group(1)), "code": ref, "also": ref2}
    ref, m = inp.line(WORKFLOW, r'd = disc\.gather\(gh, pr, cutoff if perspective == "at_merge" else None, (\d+), (\d+), retrieved\)$')
    r["window_days"] = {"value": int(m.group(1)), "code": ref}
    r["window_start"] = rule(inp, DISCOVERY, r"^\s+start = _shift\(pr\.created_at, -window_days\)$")
    r["window_end"] = rule(inp, DISCOVERY, r"^\s+end = cutoff\[:10\] if cutoff else _shift\(pr\.merged_at or now, window_days\)$")
    ref, m = inp.line(WORKFLOW, r"^def select_issues\(")
    doc = re.search(r'^def select_issues\(.*?\n\s+"""(.+?)"""', inp.text(WORKFLOW), re.M | re.S)
    need(doc, f"{WORKFLOW}: select_issues has no docstring")
    first = re.split(r"(?<=\.)\s", " ".join(doc.group(1).split()), maxsplit=1)[0]
    need(first.endswith("."), f"{WORKFLOW}: select_issues docstring has no first sentence")
    r["selection"] = {"code": ref, "line": first}
    return r


def _when(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def cosine(a: list[float], b: list[float]) -> float:
    """The same arithmetic as ``cosine`` in investigate/sie.py, so recomputed ranks match exactly."""
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def vectors(rec: dict, src: str) -> dict[str, list[float]]:
    out = {}
    for row in at(rec, "response", "items", src=src):
        values = at(row, "dense", "values", src=src)
        need(isinstance(values, list) and values and all(isinstance(x, (int, float)) for x in values), f"{src}: bad vector")
        out[str(at(row, "id", src=src))] = [float(x) for x in values]
    return out


def ledger_rows(inp: Inputs) -> dict[str, list[dict]]:
    rows: dict[str, list[dict]] = {}
    for n, line in enumerate(inp.text(LEDGER).splitlines(), 1):
        try:
            row = json.loads(line)
        except ValueError:
            raise StoryError(f"{LEDGER}: line {n} is not JSON") from None
        rows.setdefault(str(at(row, "request_digest", src=LEDGER)), []).append(row)
    return rows


def call_record(inp: Inputs, case: str, call: dict, ledger: dict) -> tuple[dict, dict]:
    """The recording behind one SIE call, checked against the call row, and its recorded figures."""
    rel = f"evidence/v2/{case}/sie/{at(call, 'recording', src=case)}"
    rec = inp.json(rel)
    for key in ("request_digest", "model", "endpoint", "stage"):
        need(rec.get(key) == call.get(key), f"{rel}: {key} differs from the investigation's SIE call {call.get('call_id')}")
    for key in ("latency_ms", "credits", "input_tokens", "request_id", "recorded_at"):
        need(rec.get(key) == call.get(key), f"{rel}: {key} differs from the investigation's SIE call {call.get('call_id')}")
    sent = ledger.get(rec["request_digest"][:24], [])
    figures = {"call_id": call["call_id"], "stage": call["stage"], "model": rec["model"], "endpoint": rec["endpoint"],
               "items": call["input_items"], "latency_ms": rec["latency_ms"], "credits": rec["credits"],
               "input_tokens": rec["input_tokens"], "request_id": rec["request_id"], "recorded_at": rec["recorded_at"],
               "mode": call["mode"], "ledger_at": sent[0]["at"] if len(sent) == 1 else None, "recording": rel}
    return rec, figures


def read_case(inp: Inputs, case: str, rules: dict, ledger: dict) -> dict:
    """One recorded after_merge investigation: candidates, the three rankings (checked against the SIE recordings)
    and the shortlist (rebuilt from the rules)."""
    rel = f"evidence/v2/{case}/after_merge/investigation.json"
    inv = inp.json(rel)
    need(at(inv, "perspective", src=rel) == "after_merge" and at(inv, "cutoff", src=rel) is None,
         f"{rel}: not an after_merge investigation without a cutoff")
    need(at(inv, "discovery", "strategy", src=rel) == "sie", f"{rel}: discovery did not use SIE")
    cands = at(inv, "discovery", "candidates", src=rel)
    by_id = {str(at(c, "number", src=rel)): c for c in cands}
    need(len(by_id) == len(cands) and cands, f"{rel}: candidate numbers are missing or repeated")
    for cid, c in by_id.items():
        for key in ("bm25", "bm25_rank", "dense", "dense_rank", "sources", "created_at", "title"):
            need(key in c, f"{rel}: candidate #{cid} has no {key}")
    calls = at(inv, "sie", "calls", src=rel)
    recall = [c for c in calls if c.get("stage") == "discovery.recall"]
    need(len(recall) == 2, f"{rel}: expected two discovery.recall calls, found {len(recall)}")
    q_call = one((c for c in recall if c.get("input_items") == 1), f"{rel}: PR encode call")
    d_call = one((c for c in recall if c.get("input_items") == len(cands)), f"{rel}: candidate encode call")
    r_call = one((c for c in calls if c.get("stage") == "discovery.rerank"), f"{rel}: discovery.rerank call")
    q_rec, q_fig = call_record(inp, case, q_call, ledger)
    d_rec, d_fig = call_record(inp, case, d_call, ledger)
    r_rec, r_fig = call_record(inp, case, r_call, ledger)
    need(q_rec["model"] == d_rec["model"] == rules["dense_model"]["value"], f"{case}: dense model differs from sie.py")
    need(r_rec["model"] == rules["rerank_model"]["value"], f"{case}: rerank model differs from sie.py")
    need(q_rec["endpoint"] == rules["dense_endpoint"]["value"] + q_rec["model"], f"{case}: encode endpoint differs")
    need(r_rec["endpoint"] == rules["rerank_endpoint"]["value"] + r_rec["model"], f"{case}: score endpoint differs")
    # dense recall, recomputed from the recorded embeddings
    q = one(vectors(q_rec, q_fig["recording"]).values(), f"{q_fig['recording']}: PR vector")
    docs = vectors(d_rec, d_fig["recording"])
    need(set(docs) == set(by_id), f"{d_fig['recording']}: embedded items differ from the candidates")
    sims = sorted(((cid, cosine(q, v)) for cid, v in docs.items()), key=lambda kv: -kv[1])
    dense = {cid: s for cid, s in sims}
    for i, (cid, s) in enumerate(sims, 1):
        need(by_id[cid]["dense_rank"] == i and by_id[cid]["dense"] == round(s, 4),
             f"{rel}: #{cid} dense rank or score does not match the recorded embeddings")
    # rerank, from the recorded scores
    rows = at(r_rec, "response", "scores", src=r_fig["recording"])
    raw = {str(at(s, "item_id", src=r_fig["recording"])): float(at(s, "score", src=r_fig["recording"])) for s in rows}
    need(len(raw) == len(rows), f"{r_fig['recording']}: repeated item ids")
    ranked = sorted(raw.items(), key=lambda kv: -kv[1])
    for i, (cid, s) in enumerate(ranked, 1):
        need(cid in by_id and by_id[cid].get("rerank_rank") == i and by_id[cid].get("rerank") == round(s, 4),
             f"{rel}: #{cid} rerank rank or score does not match the recorded scores")
    need({cid for cid, c in by_id.items() if "rerank_rank" in c} == set(raw), f"{rel}: reranked candidates differ from the recording")
    # BM25 ranks cover every candidate once
    bm = sorted(by_id, key=lambda cid: by_id[cid]["bm25_rank"])
    need([by_id[cid]["bm25_rank"] for cid in bm] == list(range(1, len(bm) + 1)), f"{rel}: BM25 ranks are not 1..{len(bm)}")
    # the shortlist, rebuilt from the rules
    explicit = {str(n) for n in at(inv, "pr", "explicit", src=rel)}
    need(explicit == {cid for cid, c in by_id.items() if "explicit reference" in c["sources"]},
         f"{rel}: explicit references differ from the candidates' sources")
    searched = {cid for cid, c in by_id.items() if any(s.startswith("search") for s in c["sources"])}
    top = [cid for cid, _ in sims[:rules["shortlist_size"]["value"]]]
    need(explicit | searched | set(top) == set(raw), f"{rel}: the shortlist does not follow the rules in {DISCOVERY}")
    return {"rel": rel, "inv": inv, "by_id": by_id, "explicit": explicit, "searched": searched, "dense_top": top,
            "dense": dense, "raw_rerank": raw, "orders": {
                "bm25": bm, "sie_dense": [cid for cid, _ in sims], "sie_rerank": [cid for cid, _ in ranked],
                "bm25_on_shortlist": [cid for cid in bm if cid in raw]},
            "calls": {"query": q_fig, "candidates": d_fig, "rerank": r_fig}}


def score_of(case: dict, arm: str, cid: str) -> float:
    if arm in ("bm25", "bm25_on_shortlist"):
        return case["by_id"][cid]["bm25"]
    return case["dense"][cid] if arm == "sie_dense" else case["raw_rerank"][cid]


def budget_arm(case: dict, arm: str, targets: list[int], distractors: list[int], budgets: list[int]) -> dict:
    order = case["orders"][arm]
    ranks = {str(t): (order.index(str(t)) + 1 if str(t) in order else None) for t in targets}
    by_k = {}
    for k in budgets:
        top = order[:k]
        by_k[str(k)] = {
            "hits": [t for t in targets if str(t) in top],
            "misses_ranked_below_budget": [t for t in targets if str(t) in order and str(t) not in top],
            "misses_not_scored": [t for t in targets if str(t) not in order],
            "labelled_distractors_within_budget": [d for d in distractors if str(d) in top],
            "unlabelled_within_budget": [int(c) for c in top if int(c) not in targets and int(c) not in distractors],
            "tie_at_budget_boundary": len(order) > k and score_of(case, arm, order[k - 1]) == score_of(case, arm, order[k]),
        }
    return {"scored": len(order), "candidates": len(case["by_id"]), "target_ranks": ranks, "by_budget": by_k}


def budget_comparison(inp: Inputs, cases: dict, labels: dict, rules: dict, comparison: dict) -> dict:
    budgets = sorted({rules["without_sie"]["value"], rules["max_issues"]["value"], rules["shortlist_size"]["value"]})
    out_cases, totals = {}, {arm: {str(k): 0 for k in budgets} for arm in ARMS}
    n_targets = 0
    for name, case in cases.items():
        label = at(labels, "cases", name, src=LABELS)
        targets = sorted(at(label, "target_issues", src=LABELS))
        need(targets == at(comparison, "cases", name, "targets", src=COMPARISON),
             f"{LABELS} and {COMPARISON} name different targets for {name}")
        distractors = sorted(label.get("distractors", []))
        n_targets += len(targets)
        arms = {arm: budget_arm(case, arm, targets, distractors, budgets) for arm in ARMS}
        for arm in ARMS:
            for k in budgets:
                totals[arm][str(k)] += len(arms[arm]["by_budget"][str(k)]["hits"])
        out_cases[name] = {"source": case["rel"], "retrieved": at(case["inv"], "created_at", src=case["rel"]),
                           "perspective": "after_merge", "cutoff": None, "targets": targets,
                           "labelled_distractors": distractors, "candidates": len(case["by_id"]),
                           "shortlist": len(case["raw_rerank"]), "explicit_references": len(case["explicit"]), "arms": arms}
    sizes = ", ".join(f"{CASE_NAMES[n]} {c['shortlist']} of {c['candidates']}" for n, c in out_cases.items())
    k = rules["max_issues"]["value"]
    status = at(labels, "status", src=LABELS)
    shipped = at(comparison, "cases", CASE, src=COMPARISON)
    return {
        "supported": True,
        "kind": "pipeline comparison, with two same-pool ranking checks",
        "budget": k,
        "budgets": budgets,
        "budget_sources": {
            str(rules["without_sie"]["value"]): f"BM25 fallback relates the top {rules['without_sie']['value']} ({rules['without_sie']['code']})",
            str(k): f"--max-issues default and the V2 evaluation's max_issues ({rules['max_issues']['code']}, {rules['max_issues']['also']})",
            str(rules["shortlist_size"]["value"]): f"dense recall shortlist size SHORTLIST ({rules['shortlist_size']['code']})"},
        "arms_described": {
            "bm25": "BM25 over every discovery candidate (the ranking the without-SIE arm uses)",
            "sie_dense": f"{rules['dense_model']['value']} cosine similarity over every discovery candidate, recomputed from the recorded embeddings",
            "bm25_on_shortlist": "BM25 order restricted to the shortlist the reranker scored",
            "sie_rerank": f"{rules['rerank_model']['value']} raw score over the shortlist only, from the recorded scores"},
        "comparisons": [
            {"arms": [a, b], "kind": kind,
             "total_hits_by_budget": {str(x): [totals[a][str(x)], totals[b][str(x)]] for x in budgets},
             "largest_difference": max(abs(totals[a][str(x)] - totals[b][str(x)]) for x in budgets)}
            for a, b, kind in (("bm25", "sie_dense", "ranking comparison, same pool (every candidate, scored by both)"),
                               ("bm25_on_shortlist", "sie_rerank", "ranking comparison, same pool (the shortlist)"),
                               ("bm25", "sie_rerank", "pipeline comparison, different pools (all candidates vs the shortlist)"))],
        "explicit_link_handling": ("the same in every arm: explicit references get no bonus and are ordered by the "
                                   "arm's own score like any other candidate, and the one-hop timeline links the "
                                   "pipeline adds after ranking are applied in no arm."),
        "hit_rule": ("a labelled target ranked within the budget is a hit; a target outside it is a miss, split into "
                     "ranked below the budget and not scored by that arm; unlabelled reports are listed, never counted"),
        "cases": out_cases,
        "totals": {"targets": n_targets, "hits": totals},
        "limitations": [
            f"Development cases, not holdouts ({LABELS}: \"{status}\"). {n_targets} labelled targets in total; read the "
            "counts as counts, not rates.",
            f"#{ISSUE} is not a labelled target. Where an arm ranks it within the budget it is listed as unlabelled and "
            "counted neither as a hit nor as a miss.",
            f"The reranker scored only the shortlist ({sizes}). Candidates it did not score are not ranked by it and no "
            "score is filled in; a target it did not score is a miss (not scored).",
            "The shortlist was built from explicit references, keyword-search hits and the SIE dense top "
            f"{rules['shortlist_size']['value']}, so the same-shortlist check ranks a pool a BM25-only run would not build.",
            "BM25 over every candidate against the reranker over the shortlist ranks different pools: that row is a "
            "pipeline comparison, not a model comparison.",
            "Ranking only: here explicit references get no bonus, unlike the shipped pipeline, which relates every "
            f"explicit reference regardless of score. In the shipped Click selections the with-SIE arm selected "
            f"{len(shipped['targets_selected_with_sie'])} and the without-SIE arm "
            f"{len(shipped['targets_selected_without_sie'])} of the {len(shipped['targets'])} labelled targets ({COMPARISON}).",
            "One after_merge snapshot per case; the budgets come from constants in the code and were not tuned. BM25 "
            "scores are recorded rounded to 4 decimals, and ties at a budget boundary are flagged per arm.",
        ],
    }


def steps(case: dict, rules: dict, comparison: dict) -> list[dict]:
    c = case["by_id"][str(ISSUE)]
    inv, rel = case["inv"], case["rel"]
    n, short = len(case["by_id"]), len(case["raw_rerank"])
    window = [q for q in at(inv, "discovery", "queries", src=rel) if " created:" in q]
    window = one(window, f"{rel}: time-window query")
    days = timedelta(days=rules["window_days"]["value"])
    span = (f"created:{(_when(at(inv, 'pr', 'created_at', src=rel)) - days):%Y-%m-%d}.."
            f"{(_when(at(inv, 'pr', 'merged_at', src=rel)) + days):%Y-%m-%d}")
    need(window.endswith(" " + span), f"{rel}: the time-window query does not match the PR dates and {DISCOVERY}")
    sources = sorted(set(c["sources"]))
    explicit_n, searched_n = len(case["explicit"]), len(case["searched"])
    window_n = sum(1 for x in case["by_id"].values() if "time window" in x["sources"])
    added = [cid for cid in case["dense_top"] if cid not in case["explicit"] and cid not in case["searched"]]
    need(str(ISSUE) in added, f"{rel}: #{ISSUE} was not added by dense recall")
    related = at(inv, "related", src=rel)
    r = one((x for x in related if x.get("number") == ISSUE), f"{rel}: related entry for #{ISSUE}")
    selected = at(inv, "selected", src=rel)
    need(ISSUE in selected, f"{rel}: #{ISSUE} not selected")
    merged = at(inv, "pr", "merged_at", src=rel)
    need(r.get("after_merge") is True and c["created_at"] > merged, f"{rel}: #{ISSUE} is not an after-merge report")
    wo = at(comparison, "cases", CASE, "without_sie", src=COMPARISON)
    wo_related = {x["number"] for x in at(wo, "related", src=COMPARISON)}
    need(ISSUE not in wo_related and ISSUE not in at(wo, "selected", src=COMPARISON),
         f"{COMPARISON}: the without-SIE arm relates or selects #{ISSUE}")
    th, bm_top = rules["threshold"]["value"], rules["without_sie"]["value"]
    need(c["bm25_rank"] > bm_top and str(ISSUE) not in case["explicit"], f"{rel}: #{ISSUE} would pass the BM25 rule")
    need(c["rerank"] >= th, f"{rel}: #{ISSUE} rerank score is below the threshold")
    q_fig, d_fig, r_fig = case["calls"]["query"], case["calls"]["candidates"], case["calls"]["rerank"]

    def rec(fig: dict) -> dict:
        return {k: fig[k] for k in ("mode", "latency_ms", "credits", "input_tokens", "items", "request_id",
                                    "recorded_at", "ledger_at", "recording")}
    return [
        {"id": "candidates", "step": "Candidate pool (GitHub, read-only snapshot)", "model": None, "endpoint": None,
         "pool": f"{n} candidate issues (a candidate can have several sources): {explicit_n} explicit references, "
                 f"{searched_n} keyword-search hits, {window_n} from the time window",
         "rank": None, "raw_score": None, "included": True,
         "rule": f"#{ISSUE} came only from the time-window search (sources: {', '.join(sources)}): `{window}` "
                 f"(from {rules['window_days']['value']} days before the PR was opened to {rules['window_days']['value']} "
                 "days after it merged); the PR does not link it",
         "code": rules["window_days"]["code"], "window_code": [rules["window_start"]["code"], rules["window_end"]["code"]],
         "recorded": None, "source": rel},
        {"id": "bm25", "step": "BM25 (the without-SIE arm)", "model": None, "endpoint": None,
         "pool": f"all {n} candidates", "rank": c["bm25_rank"], "raw_score": c["bm25"], "score_kind": "BM25 score",
         "included": False,
         "rule": f"an unlinked candidate is related only at BM25 rank {bm_top} or better: "
                 f"`{rules['without_sie']['line']}`. #{ISSUE} is rank {c['bm25_rank']} of {n}, so the without-SIE arm "
                 "never related or selected it",
         "code": rules["without_sie"]["code"], "recorded": None, "source": rel, "also": COMPARISON},
        {"id": "dense_recall", "step": "SIE dense recall", "model": d_fig["model"], "endpoint": d_fig["endpoint"],
         "pool": f"all {n} candidates", "rank": c["dense_rank"], "raw_score": c["dense"], "score_kind": "cosine similarity",
         "included": True,
         "rule": f"the dense top {rules['shortlist_size']['value']} join the explicit references and keyword-search hits on "
                 f"the shortlist (`{rules['shortlist_base']['line']}`, `{rules['dense_top']['line']}`); {len(added)} were "
                 f"added only by dense recall: " + ", ".join(f"#{a}" for a in added),
         "code": rules["dense_top"]["code"], "recorded": {**rec(d_fig), "query_call": rec(q_fig)}, "source": rel},
        {"id": "rerank", "step": "SIE rerank", "model": r_fig["model"], "endpoint": r_fig["endpoint"],
         "pool": f"{short} shortlisted candidates", "rank": c["rerank_rank"], "raw_score": c["rerank"],
         "raw_score_unrounded": case["raw_rerank"][str(ISSUE)], "score_kind": "raw reranker score", "included": True,
         "threshold": th, "threshold_code": rules["threshold"]["code"],
         "rule": f"an unlinked candidate with a raw rerank score of at least the threshold is related as similar: "
                 f"`{rules['with_sie']['line']}` with `{rules['threshold']['line']}`. Recorded relationship: "
                 f"\"{one(r.get('relationships') or [], f'{rel}: relationship of #{ISSUE}')}\"",
         "code": rules["with_sie"]["code"], "recorded": rec(r_fig), "source": rel},
        {"id": "selection", "step": "Selection for investigation (with SIE)", "model": None, "endpoint": None,
         "pool": f"{len(related)} related reports", "rank": None, "position_in_selection": selected.index(ISSUE) + 1,
         "selected": len(selected), "raw_score": None, "included": True,
         "rule": f"{rules['selection']['line']} #{ISSUE} was opened at {c['created_at']}, after the merge at {merged}",
         "code": rules["selection"]["code"], "recorded": None, "source": rel},
    ]


def describe_argv(argv: list[str], decl: str) -> str:
    if not argv:
        return f"omits {decl}"
    need(argv == [decl], f"unexpected argv {argv!r}")
    return f"passes {decl} with no value"


def invocations(inp: Inputs) -> list[dict]:
    plan = inp.json(f"{INV}/plan.json")
    outcomes = inp.json(f"{INV}/outcomes.json")
    test_rel = f"{INV}/test_rr_scenarios.py"
    test_src = inp.text(test_rel)
    need(hashlib.sha256(test_src.encode()).hexdigest() == at(plan, "test_file_sha256", src=f"{INV}/plan.json"),
         f"{test_rel}: does not match the test_file_sha256 in plan.json")
    versions = at(plan, "versions", src=f"{INV}/plan.json")
    out = []
    for label, eid in EXPERIMENTS:
        spec = one((e for e in at(plan, "experiments", src=f"{INV}/plan.json") if e.get("id") == eid), f"plan.json {eid}")
        argv = at(spec, "params", "argv", src=f"{INV}/plan.json")
        decl = one(at(spec, "params", "decls", src=f"{INV}/plan.json"), f"plan.json {eid} decls")
        body = re.search(rf"^def test_{eid}\(\):\n(.*?)(?=^def |\Z)", test_src, re.S | re.M)
        need(body, f"{test_rel}: no test_{eid}")
        option = re.search(r"^\s*(@click\.option\(.*\))$", body.group(1), re.M)
        invoke = re.search(r"^\s*result = (CliRunner\(\)\.invoke\(cli, (\[.*?\]), catch_exceptions=True\))$", body.group(1), re.M)
        need(option and invoke and invoke.group(2) == repr(argv), f"{test_rel}: test_{eid} does not invoke {argv!r}")
        result = one((o for o in at(outcomes, "outcomes", src=f"{INV}/outcomes.json") if o.get("experiment_id") == eid),
                     f"outcomes.json {eid}")
        by_version = {v["version"]: v for v in at(result, "versions", src=f"{INV}/outcomes.json")}
        rows = []
        for v in versions:
            runs = inp.glob(f"{INV}/executions/{v['label']}/run-*/run.json")
            need(runs, f"{INV}/executions/{v['label']}: no recorded runs")
            seen = set()
            for rel in runs:
                run = inp.json(rel)
                need(run.get("version") == v["label"] and run.get("sha") == v["sha"], f"{rel}: version or commit differs")
                need(run.get("test_file_sha256") == plan["test_file_sha256"], f"{rel}: ran a different test file")
                o = one((o for o in at(run, "observations", src=rel) if o.get("experiment_id") == eid), f"{rel}: {eid}")
                seen.add((o.get("exit_code"), o.get("returned"), (o.get("output") or "").strip()))
            vr = at(by_version, v["label"], src=f"{INV}/outcomes.json")
            need(vr.get("executions") == len(runs), f"{INV}/outcomes.json: {eid} {v['label']} counts a different number of runs")
            codes = {s[0] for s in seen}
            rows.append({"version": v["label"], "kind": v["kind"], "sha": v["sha"], "contains_fix": v["contains_fix"],
                         "exit_code": codes.pop() if len(codes) == 1 else None,
                         "output": " | ".join(vr["observed"]), "cli_output": " | ".join(sorted(s[2] for s in seen if s[2])),
                         "runs": len(runs), "status": vr["status"], "evidence": f"{INV}/executions/{v['label']}"})
        groups: list[tuple[str, list[str]]] = []
        for row in rows:
            if groups and groups[-1][0] == row["output"]:
                groups[-1][1].append(row["version"])
            else:
                groups.append((row["output"], [row["version"]]))
        summary = (f"{groups[0][0]} on all {len(rows)} tested versions" if len(groups) == 1 else
                   "; ".join(f"{', '.join(vs)}: {text}" for text, vs in groups))
        out.append({"label": label, "experiment_id": eid, "role": spec["role"], "argv": argv,
                    "description": describe_argv(argv, decl), "option": option.group(1), "invoke": invoke.group(1),
                    "command": f"{option.group(1)} then {invoke.group(1)}", "results": rows, "summary": summary,
                    "outcome": result["outcome"], "reasons": result["reasons"], "changed_by_pr": result.get("changed_by_pr"),
                    "source": f"{INV}/executions", "definition": test_rel, "outcomes": f"{INV}/outcomes.json"})
    return out


def outcome(inp: Inputs, inv: list[dict], case: dict) -> dict:
    snap = inp.json(ISSUE_SNAPSHOT)
    need(snap.get("url") == API, f"{ISSUE_SNAPSHOT}: not the snapshot of #{ISSUE}")
    issue = at(snap, "data", src=ISSUE_SNAPSHOT)
    comments = inp.json(COMMENTS_SNAPSHOT)
    need(str(comments.get("url", "")).startswith(API + "/comments"), f"{COMMENTS_SNAPSHOT}: not the comments of #{ISSUE}")
    closing = [c for c in at(comments, "data", src=COMMENTS_SNAPSHOT) if c.get("created_at") == issue.get("closed_at")]
    closing = one(closing, f"{COMMENTS_SNAPSHOT}: comment posted when #{ISSUE} was closed")
    dup = re.search(r"duplicate of #(\d+)", closing.get("body") or "")
    reporter = at(issue, "user", "login", src=ISSUE_SNAPSHOT)
    regen = f"{INV}/regenerated/recommendations.json"
    recs = [r for r in at(inp.json(regen), "recommendations", src=regen) if r.get("issue") == ISSUE]
    need(len(recs) >= 1, f"{regen}: no recommendation for #{ISSUE}")
    original = [r for r in at(inp.json(f"{INV}/outcomes.json"), "recommendations", src=f"{INV}/outcomes.json") if r.get("issue") == ISSUE]
    cov_rel = f"{INV}/regenerated/coverage.json"
    cov_issues = {i.get("number"): i for i in at(inp.json(cov_rel), "issues", src=cov_rel)}
    cov = at(cov_issues, ISSUE, src=cov_rel)
    need(at(cov, "action", src=cov_rel) == recs[0]["action"], f"{cov_rel}: action differs from {regen}")
    state = at(cov, "recorded_state", src=cov_rel)
    need(state.get("state") == issue.get("state") and state.get("closed_at") == issue.get("closed_at")
         and state.get("retrieved_at") == snap.get("retrieved_at"), f"{cov_rel}: recorded state differs from {ISSUE_SNAPSHOT}")
    draft = f"{INV}/{at(cov, 'reply', 'path', src=cov_rel)}"
    text = inp.text(draft)
    need("Not posted anywhere" in text, f"{draft}: not marked as an unposted draft")
    question = one((ln.strip() for ln in text.splitlines() if ln.strip().endswith("?")), f"{draft}: question")
    recorded_draft = f"{INV}/drafts/issue-{ISSUE}.md"
    recorded_q = one((s.strip() + "." for s in re.split(r"\.\s", inp.text(recorded_draft)) if "confirm whether" in s),
                     f"{recorded_draft}: confirmation request")
    scen, ctrl = inv
    duplicate = None
    if dup:
        d = case["by_id"].get(dup.group(1))
        dcov = cov_issues.get(int(dup.group(1)), {})
        duplicate = {"issue": int(dup.group(1)), "rerank_rank": d.get("rerank_rank") if d else None,
                     "related_with_sie": int(dup.group(1)) in {r["number"] for r in case["inv"]["related"]},
                     "selected": int(dup.group(1)) in case["inv"]["selected"], "coverage": dcov.get("coverage"),
                     "action": dcov.get("action"), "source": cov_rel}
    return {
        "state_at_recording": issue["state"], "state_reason": issue.get("state_reason"), "closed_at": issue["closed_at"],
        "opened_at": issue["created_at"], "snapshot_retrieved_at": snap["retrieved_at"],
        "closed_by_reporter": (issue.get("closed_by") or {}).get("login") == reporter and closing.get("user", {}).get("login") == reporter,
        "closing_comment": (closing.get("body") or "").strip(), "duplicate_of": duplicate,
        "scenario_outcome": scen["outcome"], "control_outcome": ctrl["outcome"], "changed_by_pr": ctrl["changed_by_pr"],
        "conclusion": (f"Inconclusive. The extracted scenario {scen['experiment_id']} ({scen['description']}) was "
                       f"{scen['outcome']}, and the control {ctrl['experiment_id']} ({ctrl['description']}) was "
                       f"{ctrl['outcome']} with a behaviour change at PR #{PR}"),
        "action": recs[0]["action"], "secondary_actions": [r["action"] for r in recs[1:]],
        "action_in_recorded_run": original[0]["action"] if original else None,
        "action_source": regen, "action_rules": "regenerated with the current rules by benchmarks/v2/regenerate.py",
        "draft_path": draft, "draft_question": question, "draft_posted": False,
        "recorded_draft_path": recorded_draft, "recorded_draft_request": recorded_q,
        "source": ISSUE_SNAPSHOT, "comments_source": COMMENTS_SNAPSHOT}


def tradeoffs(inp: Inputs, comparison: dict, results: dict, labels: dict, case: dict) -> dict:
    cmp_case = at(comparison, "cases", CASE, src=COMPARISON)
    w, wo = cmp_case["with_sie"], cmp_case["without_sie"]
    res = at(results, "cases", CASE, src=RESULTS)
    rw, rwo = res["with_sie/after_merge"], res["without_sie/after_merge"]
    shared, sie_only, bm_only = cmp_case["related_in_both"], cmp_case["related_only_with_sie"], cmp_case["related_only_without_sie"]
    need(len(w["related"]) == rw["discovery"]["related"] == shared + len(sie_only), f"{COMPARISON}/{RESULTS}: with-SIE related counts disagree")
    need(len(wo["related"]) == rwo["discovery"]["related"] == shared + len(bm_only), f"{COMPARISON}/{RESULTS}: without-SIE related counts disagree")
    need(w["selected"] == rw["selected"] and wo["selected"] == rwo["selected"], f"{COMPARISON}/{RESULTS}: selections disagree")
    # the BM25 ranks the without-SIE arm reports are the ones in the recorded investigation
    for r in wo["related"]:
        if r.get("bm25_rank") is not None:
            need(case["by_id"][str(r["number"])]["bm25_rank"] == r["bm25_rank"], f"{COMPARISON}: BM25 rank of #{r['number']} differs")
    by_bm25_rule = sorted(int(cid) for cid, c in case["by_id"].items() if cid not in case["explicit"]
                          and c["bm25_rank"] <= case["rules"]["without_sie"]["value"])
    need(by_bm25_rule == sorted(r["number"] for r in wo["related"] if r["basis"] == "other"),
         f"{COMPARISON}: the without-SIE arm's BM25 additions do not follow {case['rules']['without_sie']['code']}")
    need(sorted(sie_only) == sorted(cmp_case["found_by_sie_similarity"]), f"{COMPARISON}: SIE-only reports differ from SIE similarity finds")
    hz = at(comparison, "cases", "humanize-479", src=COMPARISON)
    hz_missed = sorted(set(hz["targets"]) - set(hz["targets_selected_with_sie"]))
    hz_inv = inp.json("evidence/v2/humanize-479/after_merge/investigation.json")
    hz_cands = {c["number"]: c for c in at(hz_inv, "discovery", "candidates", src="humanize-479")}
    ks = at(results, "cases", "kestra-231", "with_sie/after_merge", "test_matching", src=RESULTS)
    v1 = at(inp.json(V1_METRICS), "top1_agreement", src=V1_METRICS)
    note = at(comparison, "note", src=COMPARISON)
    need("never executed" in note, f"{COMPARISON}: the note no longer says the without-SIE arm was never executed")
    calls = at(case["inv"], "sie", "calls", src=case["rel"])
    exp_calls = sum(1 for c in calls if c.get("stage") in EXPERIMENTAL_STAGES)
    abl = at(res, "experimental_stages_ablation", src=RESULTS)
    need(abl["calls_with"] == exp_calls, f"{RESULTS}: ablation call count differs from {case['rel']}")
    rules = case["rules"]
    return {
        "click_related": {"with_sie": len(w["related"]), "without_sie": len(wo["related"]), "shared": shared,
                          "sie_only": sie_only, "bm25_only": bm_only, "source": COMPARISON},
        "click_selected": {"with_sie": w["selected"], "without_sie": wo["selected"],
                           "sie_only": cmp_case["selected_only_with_sie"], "bm25_only": cmp_case["selected_only_without_sie"],
                           "source": COMPARISON},
        "click_labelled_targets": {"targets": cmp_case["targets"], "selected_with_sie": cmp_case["targets_selected_with_sie"],
                                   "selected_without_sie": cmp_case["targets_selected_without_sie"],
                                   "issue_is_labelled_target": ISSUE in at(labels, "cases", CASE, "target_issues", src=LABELS),
                                   "source": COMPARISON},
        "click_experiments_planned": {"with_sie": w["experiments"], "without_sie": wo["experiments"],
                                      "by_issue_with_sie": w["experiments_by_issue"].get(str(ISSUE), 0), "source": COMPARISON,
                                      "note": "more planned experiments is not more accuracy"},
        "humanize_targets": {"targets": hz["targets"], "selected_with_sie": hz["targets_selected_with_sie"],
                             "selected_without_sie": hz["targets_selected_without_sie"], "missed_with_sie": hz_missed,
                             "missed_rerank": [{"issue": n, "rerank_rank": hz_cands[n].get("rerank_rank"),
                                                "raw_score": hz_cands[n].get("rerank"), "threshold": rules["threshold"]["value"]}
                                               for n in hz_missed if n in hz_cands],
                             "source": COMPARISON, "also": "evidence/v2/humanize-479/after_merge/investigation.json"},
        "kestra_test_matching": {"labelled": ks["labelled"], "sie_correct": ks["sie_correct"], "bm25_correct": ks["bm25_correct"],
                                 "source": RESULTS},
        "v1_top1_agreement": {"same_top1": v1["same_top1"], "queries": v1["queries"], "strategies": v1["strategies"],
                              "source": V1_METRICS},
        "without_sie_executed": {"executed": False, "basis": note, "source": COMPARISON},
        "experimental_stages": {"default_on": rules["experimental_default"]["value"], "default_code": rules["experimental_default"]["code"],
                                "flag": "--sie-experimental", "flag_code": rules["experimental_flag"]["code"],
                                "gate": rules["experimental_gate"]["line"], "gate_code": rules["experimental_gate"]["code"],
                                "calls_in_recorded_click_run": exp_calls, "same_selection": abl["same_selection"],
                                "same_experiments": abl["same_experiments"], "same_plan_digest": abl["same_plan_digest"],
                                "estimated_credits_saved": abl["estimated_credits_saved"], "source": RESULTS,
                                "note": "estimated_credits_saved is an estimate from catalog prices, not an SIE-reported charge"},
    }


def build(root: Path | None = None) -> dict:
    inp = Inputs(root or ROOT)
    rules = read_rules(inp)
    ledger = ledger_rows(inp)
    labels, comparison, results = inp.json(LABELS), inp.json(COMPARISON), inp.json(RESULTS)
    cases = {name: read_case(inp, name, rules, ledger) for name in at(labels, "cases", src=LABELS)}
    need(CASE in cases, f"{LABELS}: no {CASE}")
    case = {**cases[CASE], "rules": rules}
    inv_rec = case["inv"]
    need(at(inv_rec, "repository", src=case["rel"]) == REPOSITORY and at(inv_rec, "pr", "number", src=case["rel"]) == PR,
         f"{case['rel']}: not {REPOSITORY}#{PR}")
    c = at(case["by_id"], str(ISSUE), src=case["rel"])
    w_rel = one((r for r in at(comparison, "cases", CASE, "with_sie", "related", src=COMPARISON) if r["number"] == ISSUE),
                f"{COMPARISON}: #{ISSUE} with SIE")
    need((w_rel["bm25_rank"], w_rel["rerank_rank"], w_rel["rerank"], w_rel["basis"]) ==
         (c["bm25_rank"], c["rerank_rank"], c["rerank"], "sie_similarity"), f"{COMPARISON}: #{ISSUE} differs from {case['rel']}")
    calls = [case["calls"][k] for k in ("query", "candidates", "rerank")]
    need(all(f["ledger_at"] for f in calls), f"{LEDGER}: a discovery call for {CASE} is not in the spend ledger exactly once")
    inv = invocations(inp)
    story = {
        "schema": SCHEMA, "generated_by": "benchmarks/v2/sie_story.py", "issue": ISSUE, "pr": PR, "repository": REPOSITORY,
        "issue_title": c["title"], "perspective": "after_merge", "issue_is_labelled_target":
            ISSUE in at(labels, "cases", CASE, "target_issues", src=LABELS),
        "retrieval": {
            "steps": steps(case, rules, comparison),
            "pools": {"candidates": len(case["by_id"]), "shortlist": len(case["raw_rerank"]),
                      "related_with_sie": len(inv_rec["related"]), "selected_with_sie": len(inv_rec["selected"])},
            "explicit_links": {"rule": rules["explicit"]["line"], "code": rules["explicit"]["code"],
                               "note": "every explicitly referenced issue is related in both arms, whatever its score"},
            "note": ("raw scores are not probabilities: the BM25 score is an unbounded term-match score, the dense score is "
                     "a cosine similarity and the rerank score is the reranker's raw relevance output. Ranks come from "
                     f"different pools: BM25 and dense ranks are positions among all {len(case['by_id'])} candidates; "
                     f"the rerank rank is a position among the {len(case['raw_rerank'])} shortlisted candidates."),
        },
        "sie_calls": {"discovery": calls, "credits_note": "credits as SIE reported them in the recorded response",
                      "mode_note": ("mode is as labelled in the investigation's SIE trace: 'recorded' means this run "
                                    "replayed a response saved from a request listed in the spend ledger (ledger_at)")},
        "invocations": inv,
        "outcome": outcome(inp, inv, case),
        "tradeoffs": tradeoffs(inp, comparison, results, labels, case),
        "budget_comparison": budget_comparison(inp, cases, labels, rules, comparison),
    }
    story["inputs"] = sorted(inp.read)
    return story


def dump(story: dict) -> str:
    return json.dumps(story, indent=1, sort_keys=True) + "\n"


# ------------------------------------------------------------------------------------------------ markdown


def link(rel: str, text: str | None = None) -> str:
    path, _, anchor = rel.partition("#")
    return f"[{text or path.rsplit('/', 1)[-1]}](../{path}{'#' + anchor if anchor else ''})"


def nums(ns) -> str:
    return ", ".join(f"#{n}" for n in ns) or "none"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def render_md(s: dict) -> str:
    st = {x["id"]: x for x in s["retrieval"]["steps"]}
    pools, o, t, b = s["retrieval"]["pools"], s["outcome"], s["tradeoffs"], s["budget_comparison"]
    cand, bm, dn, rr, sel = st["candidates"], st["bm25"], st["dense_recall"], st["rerank"], st["selection"]
    orig, ctrl = s["invocations"]
    rel, lt, hz = t["click_related"], t["click_labelled_targets"], t["humanize_targets"]
    ex, ks, v1 = t["click_experiments_planned"], t["kestra_test_matching"], t["v1_top1_agreement"]
    note = s["retrieval"]["note"]
    same = len(lt["selected_with_sie"]) == len(lt["selected_without_sie"])
    L = [f"# Click #{s['pr']} and issue #{s['issue']}: what SIE changed", "",
         "<!-- Generated by benchmarks/v2/sie_story.py from committed evidence; edit the generator, not this file. -->", "",
         f"Every figure here is read from a committed file by {link('benchmarks/v2/sie_story.py', '`sie_story.py`')} and "
         f"stored in {link('benchmarks/v2/sie_story.json', '`sie_story.json`')}. {note[0].upper()}{note[1:]}", "",
         "## Summary", "",
         f"- PR #{s['pr']} does not link #{s['issue']} (\"{s['issue_title']}\"); it reached the candidate pool only through "
         f"the time-window search ({link(cand['source'])}).",
         f"- Without SIE, BM25 put it at rank {bm['rank']} of {pools['candidates']}. An unlinked report is related only at "
         f"BM25 rank {b['budgets'][0]} or better ({link(bm['code'], 'rule')}), so that arm never reviewed it "
         f"({link(bm['also'])}).",
         f"- With SIE, dense recall put it at rank {dn['rank']} of {pools['candidates']}, which placed it on the "
         f"{pools['shortlist']}-issue shortlist; the reranker put it at rank {rr['rank']} of those {pools['shortlist']} with "
         f"a raw score of {rr['raw_score']}, at or above the {rr['threshold']} threshold, so it was related and selected "
         f"(position {sel['position_in_selection']} of the {sel['selected']} selected issues).",
         f"- The replay found a behaviour change at the PR through a control. The report was already closed, and the "
         f"recommendation is \"{o['action']}\" ({link(o['action_source'])}).",
         f"- SIE {'did not change how many' if same else 'changed how many'} labelled Click targets were selected "
         f"({len(lt['selected_with_sie'])} of {len(lt['targets'])} with SIE, {len(lt['selected_without_sie'])} of "
         f"{len(lt['targets'])} without), and #{s['issue']} is {'a' if s['issue_is_labelled_target'] else 'not a'} "
         f"labelled target ({link(lt['source'])}).", "",
         f"## 1. How #{s['issue']} reached the review list", "",
         f"| Step | Model and endpoint | Pool ranked | #{s['issue']} | Raw score | Result |",
         "| --- | --- | --- | --- | --- | --- |"]
    result = {"candidates": "in the pool", "bm25": "not related", "dense_recall": "shortlisted",
              "rerank": "related as similar", "selection": "selected"}
    for x in s["retrieval"]["steps"]:
        model = f"`{x['model']}` `{x['endpoint']}`" if x["model"] else "none"
        rank = f"rank {x['rank']}" if x["rank"] is not None else (
            f"position {x['position_in_selection']} of {x['selected']} selected" if "position_in_selection" in x else "listed")
        score = f"{x['raw_score']} ({x['score_kind']})" if x["raw_score"] is not None else "none"
        L.append(f"| {x['step']} | {model} | {x['pool']} | {rank} | {score} | {result[x['id']]} "
                 f"({link(x['code'], 'rule')}) |")
    L += ["", "Inclusion rules, quoted from the code:", "",
          f"- Candidates: {cand['rule']} ({link(cand['code'])}, {link(cand['window_code'][0])}).",
          f"- Shortlist: {dn['rule']} ({link(dn['code'])}).",
          f"- With SIE: {rr['rule']} ({link(rr['code'])}, {link(rr['threshold_code'])}).",
          f"- Without SIE: {bm['rule']} ({link(bm['code'])}).",
          f"- Explicit links: `{s['retrieval']['explicit_links']['rule']}`; {s['retrieval']['explicit_links']['note']} "
          f"({link(s['retrieval']['explicit_links']['code'])}).",
          f"- Selection: {sel['rule']} ({link(sel['code'])}).", "",
          f"Recorded SIE calls for these steps. Mode is as labelled in the investigation's SIE trace; \"recorded\" means the "
          f"run replayed a response saved from the request listed in the {link(LEDGER, 'spend ledger')} at the time shown.", "",
          "| Call | Model | Items | Client latency (ms) | Credits (SIE-reported) | Input tokens | Mode | Ledger | Recording |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for f in s["sie_calls"]["discovery"]:
        L.append(f"| {f['call_id']} `{f['stage']}` | `{f['model']}` | {f['items']} | {f['latency_ms']} | {f['credits']} | "
                 f"{f['input_tokens']} | {f['mode']} | {f['ledger_at']} | {link(f['recording'])} |")
    e = t["experimental_stages"]
    L += ["", f"GLiNER2 extraction and GLiNER2.5-Decide classification are {'on' if e['default_on'] else 'off'} by default "
          f"({link(e['default_code'], 'SieService')}; `{e['flag']}` turns them on). The recorded Click run had them on "
          f"({e['calls_in_recorded_click_run']} calls); the ablation found "
          + ("the same selection, experiments and plan digest" if e["same_selection"] and e["same_experiments"]
             and e["same_plan_digest"] else "a different selection, experiments or plan digest")
          + f" without them ({link(e['source'])}).", "",
          "## 2. What changed for the maintainer", "",
          f"- {orig['label']} (`{orig['experiment_id']}`, {orig['description']}): `{orig['invoke']}` with `{orig['option']}`.",
          f"- {ctrl['label']} (`{ctrl['experiment_id']}`, {ctrl['description']}): `{ctrl['invoke']}`, same option.", "",
          f"| Version | {orig['label']} | Exit | {ctrl['label']} | Exit |", "| --- | --- | --- | --- | --- |"]
    for a, c in zip(orig["results"], ctrl["results"], strict=True):
        L.append(f"| {a['version']} | {a['output']} | {a['exit_code']} | {c['output']} | {c['exit_code']} |")
    dup = o["duplicate_of"]
    runs = sorted({r["runs"] for r in orig["results"] + ctrl["results"]})
    L += ["", f"Each version is an exact commit, run {' or '.join(str(n) for n in runs)} times "
          f"({link(orig['source'] + '/', 'executions')}, {link(orig['definition'], 'test definitions')}, "
          f"{link(orig['outcomes'])}).", "",
          f"- {orig['label']}: {orig['summary'].rstrip('.')}. Outcome `{orig['outcome']}`.",
          f"- {ctrl['label']}: {ctrl['summary'].rstrip('.')}. Outcome `{ctrl['outcome']}`; {ctrl['changed_by_pr'].rstrip('.')}.",
          f"- State in the snapshot retrieved {o['snapshot_retrieved_at'][:10]}: {o['state_at_recording']} "
          f"({o['state_reason']}) at {o['closed_at']}, {'by its reporter' if o['closed_by_reporter'] else 'by another account'}, "
          f"with the comment \"{o['closing_comment']}\" ({link(o['source'])}, {link(o['comments_source'])})."
          + (f" #{dup['issue']} was also related and selected with SIE; its coverage is {dup['coverage']} and its "
             f"recommendation is \"{dup['action']}\" ({link(dup['source'])})." if dup else ""),
          f"- Conclusion: {o['conclusion']}.",
          f"- Action: \"{o['action']}\"" + "".join(f", also \"{a}\"" for a in o["secondary_actions"])
          + f" ({link(o['action_source'])}, {o['action_rules']}). The recorded run's own action was "
          f"\"{o['action_in_recorded_run']}\".",
          f"- Draft, never posted: {link(o['draft_path'])} asks \"{o['draft_question']}\" The recorded draft "
          f"({link(o['recorded_draft_path'])}) says \"{o['recorded_draft_request']}\"", "",
          "## 3. Trade-offs", "",
          f"- Click related reports: {rel['with_sie']} with SIE, {rel['without_sie']} without, {rel['shared']} in both; "
          f"SIE only {nums(rel['sie_only'])}; BM25 only {nums(rel['bm25_only'])} ({link(rel['source'])}).",
          f"- Click selections: SIE only {nums(t['click_selected']['sie_only'])}; without SIE only "
          f"{nums(t['click_selected']['bm25_only'])}. Experiments planned: {ex['with_sie']} with SIE ({ex['by_issue_with_sie']} "
          f"for #{s['issue']}) and {ex['without_sie']} without; {ex['note']}.",
          f"- Humanize #479: the SIE arm selected {len(hz['selected_with_sie'])} of {len(hz['targets'])} labelled targets "
          f"and missed {nums(hz['missed_with_sie'])}"
          + "".join(f" (rerank rank {m['rerank_rank']}, raw score {m['raw_score']}, below the {m['threshold']} threshold)"
                    for m in hz["missed_rerank"])
          + f"; the BM25 arm selected {len(hz['selected_without_sie'])} of {len(hz['targets'])} "
          f"({link(hz['source'])}, {link(hz['also'])}).",
          f"- Kestra #231: SIE matched {ks['sie_correct']} of {ks['labelled']} labelled scenarios to the right PR test, "
          f"BM25 {ks['bm25_correct']} of {ks['labelled']} ({link(ks['source'])}).",
          f"- V1 test ranking: SIE and BM25 chose the same first test on {v1['same_top1']} of {v1['queries']} queries "
          f"({link(v1['source'])}).",
          f"- The without-SIE arm was planned but never executed, so no executed outcome is compared "
          f"({link(t['without_sie_executed']['source'])}).", "",
          f"## 4. Fixed-budget comparison ({b['kind']})", "",
          f"One after_merge snapshot per case (no cutoff), the labelled targets from {link(LABELS)}, and explicit-link "
          f"handling that is {b['explicit_link_handling']} Review budgets k = "
          f"{', '.join(str(k) for k in b['budgets'])}; k = {b['budget']} is the "
          f"{b['budget_sources'][str(b['budget'])].split(' (')[0]}. Cells are hits at k = "
          + " / ".join(str(k) for k in b["budgets"]) + ".", ""]
    head = " | ".join(f"{CASE_NAMES[n]} ({plural(len(c['targets']), 'target')})" for n, c in b["cases"].items())
    L += [f"| Arm | Scored | {head} | Total ({b['totals']['targets']}) |", "| --- " * (3 + len(b["cases"])) + "|"]
    for arm in ARMS:
        scored = ", ".join(f"{c['arms'][arm]['scored']}/{c['candidates']}" for c in b["cases"].values())
        cells = [" / ".join(str(len(c["arms"][arm]["by_budget"][str(k)]["hits"])) for k in b["budgets"])
                 for c in b["cases"].values()]
        total = " / ".join(str(b["totals"]["hits"][arm][str(k)]) for k in b["budgets"])
        L.append(f"| `{arm}` | {scored} | {' | '.join(cells)} | {total} |")
    ck = b["cases"][CASE]
    ranks = "; ".join(f"`{arm}` " + ", ".join(f"#{tg} {r if r is not None else 'not scored'}"
                                             for tg, r in ck["arms"][arm]["target_ranks"].items()) for arm in ARMS)
    within = [f"`{arm}`" for arm in ARMS if s["issue"] in ck["arms"][arm]["by_budget"][str(b["budget"])]["unlabelled_within_budget"]]
    ties = sorted({f"`{arm}` {CASE_NAMES[n]} k = {k}" for n, c in b["cases"].items() for arm in ARMS
                   for k, v in c["arms"][arm]["by_budget"].items() if v["tie_at_budget_boundary"]})
    L += ["", "Pairs: " + "; ".join(f"`{x['arms'][0]}` vs `{x['arms'][1]}` is a {x['kind']}, largest difference "
                                    f"{plural(x['largest_difference'], 'target')}" for x in b["comparisons"]) + ".", "",
          f"Click target ranks within each arm's pool: {ranks}. At k = {b['budget']}, #{s['issue']} is within the budget "
          f"for {' and '.join(within) or 'no arm'}, listed there as unlabelled. Ties at a budget boundary: "
          f"{', '.join(ties) or 'none'}.", "",
          "Limitations:", ""]
    L += [f"- {x}" for x in b["limitations"]]
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed outputs differ from a fresh regeneration")
    args = ap.parse_args(argv)
    try:
        story = build()
    except StoryError as exc:
        print(f"sie_story: {exc}", file=sys.stderr)
        return 2
    outputs = {OUT_JSON: dump(story), OUT_MD: render_md(story)}
    if args.check:
        stale = [rel for rel, text in outputs.items()
                 if not (ROOT / rel).is_file() or (ROOT / rel).read_text(encoding="utf-8") != text]
        for rel in stale:
            print(f"stale: {rel} differs from a fresh regeneration; run python benchmarks/v2/sie_story.py")
        return 1 if stale else 0
    for rel, text in outputs.items():
        (ROOT / rel).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
