"""V2 evaluation: with SIE versus without SIE on the frozen labels (benchmarks/v2/labels.json).

Both arms are rerun offline from the saved GitHub snapshots: the with-SIE arm replays recorded SIE responses
(no new requests), the without-SIE arm uses the deterministic fallbacks. A third check reruns with recordings and
confirms that it reproduces the live run's selection. Executed outcomes are scored only where execution happened.
These are development cases, not holdouts; V1 numbers are not mixed in.

usage: python benchmarks/v2/evaluate.py [--write] [--fill-snapshots]

--fill-snapshots reads GitHub (read-only GET, allow-listed) for paths the live run never fetched, for example the
issues only the without-SIE arm selects, and adds them to the snapshot directory. It never sends SIE requests.
Scored runs are always offline.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from regression_replay.investigate.sie import SieService  # noqa: E402
from regression_replay.investigate.workflow import investigate  # noqa: E402
from regression_replay.profile import load_profile  # noqa: E402

CASES = {
    "click-3030": {"url": "https://github.com/pallets/click/pull/3030", "repo": "../workspaces/click",
                   "profile": "profiles/pallets-click/profile.toml", "versions": ["8.2.1", "8.2.2", "8.3.0", "8.3.1"]},
    "humanize-479": {"url": "https://github.com/python-humanize/humanize/pull/479", "repo": "../workspaces/humanize",
                     "profile": "profiles/python-humanize/profile.toml", "versions": ["4.15.0", "4.16.0", "4.17.0"]},
    "kestra-231": {"url": "https://github.com/kestra-io/plugin-mongodb/pull/231", "repo": "../workspaces/plugin-mongodb",
                   "profile": None, "versions": ["v2.0.8", "v2.0.9"]},
}


def run_arm(case: str, mode: str, perspective: str, out: Path, offline: bool = True, experimental: bool = True) -> dict:
    """``experimental=True`` also replays the GLiNER2 extraction and GLiNER2.5-Decide stance calls, as the live runs
    made them; the default investigation now leaves them out (see the ablation below)."""
    c = CASES[case]
    ev = ROOT / "evidence" / "v2" / case
    sie = SieService(mode, ev / "sie", experimental=experimental, allow_fallback=mode != "recorded")
    v1 = sorted(ROOT.glob("evidence/kestra-231-*")) if case == "kestra-231" else []
    return investigate(c["url"], (ROOT / c["repo"]).resolve(), out, perspective=perspective, release_tags=c["versions"],
                       max_issues=8, sie=sie, offline=offline, snapshots=ev / "github",
                       profile=load_profile(ROOT / c["profile"]) if c["profile"] else None, v1_runs=v1, log=lambda *a: None)


def discovery_metrics(rec: dict, label: dict) -> dict:
    targets = set(label["target_issues"])
    related = [r["number"] for r in rec["related"]]
    explicit = {int(k) for k in rec["pr"]["explicit"]}
    similar = [r["number"] for r in rec["related"] if any("similar" in x for x in r["relationships"])]
    distractors = set(label.get("distractors", []))
    return {"targets": len(targets), "targets_in_related": len(targets & set(related)),
            "targets_in_investigated": len(targets & set(rec["selected"])),
            "missed_targets": sorted(targets - set(related)),
            "related": len(related), "added_as_similar": len(similar),
            "similar_that_are_targets": sorted(set(similar) & targets),
            "labelled_distractors_included": sorted(distractors & set(related)),
            "not_explicitly_linked_targets_found": sorted(set(label.get("not_explicitly_linked", [])) & set(related)),
            "explicit_references": len(explicit)}


def leakage(rec: dict) -> dict:
    cutoff = rec.get("cutoff")
    if rec["perspective"] != "at_merge" or not cutoff:
        return {"checked": False}
    late = [c["number"] for c in rec["discovery"]["candidates"] if c["created_at"] > cutoff]
    late += [r["number"] for r in rec["related"] if r["created_at"] > cutoff]
    late_docs = [s["id"] for s in rec["scenarios"] + rec.get("other_scenarios", []) if s["perspective"] != "at_merge"]
    return {"checked": True, "cutoff": cutoff, "items_after_cutoff": sorted(set(late)), "scenarios_not_at_merge": late_docs}


def extraction_metrics(rec: dict, label: dict) -> dict:
    out = {}
    scen = rec["scenarios"] + rec.get("other_scenarios", [])
    for n, versions in label.get("reported_versions", {}).items():
        mine = [s for s in scen if s["id"].startswith(f"i{n}_") and s["extraction"].get("origin") == "report"]
        if not mine:
            out[n] = {"extracted": False}
            continue
        ex = mine[0]["extraction"]
        out[n] = {"extracted": True, "bad_ok": versions["bad"] in ex.get("bad_versions", []),
                  "good_ok": versions["good"] in ex.get("good_versions", []),
                  "disputed_ok": bool(any(s["extraction"].get("disputed") for s in mine)) == label["disputed"][n]}
    return out


def test_matching(rec: dict, label: dict) -> dict:
    expected = label.get("record_scenarios")
    if not expected:
        return {}
    rows = {r["scenario"]: r for r in rec.get("test_matches", [])}
    scen = {s["id"]: s for s in rec["scenarios"]}
    sie_ok = bm_ok = total = 0
    detail = []
    for sid, row in rows.items():
        rec_text = json.dumps(scen[sid]["extraction"].get("record"))
        key = next((k for k in expected if all(part.strip() in rec_text for part in k.strip("{}").split(", ...,"))), None)
        if key is None:
            continue
        total += 1
        sie_ok += row.get("test") == expected[key]
        bm_ok += row.get("bm25_top") == expected[key]
        detail.append({"scenario": sid, "label": expected[key], "sie": row.get("test"), "sie_score": row.get("best_sie"),
                       "bm25": row.get("bm25_top")})
    return {"labelled": total, "sie_correct": sie_ok, "bm25_correct": bm_ok, "detail": detail}


def outcome_metrics(inv: Path, label: dict) -> dict:
    p = inv / "outcomes.json"
    if not p.exists():
        return {"executed": False}
    res = json.loads(p.read_text(encoding="utf-8"))
    acts = {str(r["issue"]): r["action"] for r in res["recommendations"] if r["issue"] and
            r["action"] != "Add a regression test for an uncovered scenario"}
    want = label.get("issue_actions", {})
    rows = [{"issue": n, "label": a, "agent": acts.get(n), "match": acts.get(n) == a} for n, a in want.items()]
    return {"executed": res["executed"], "runs": res["runs"], "issues_labelled": len(rows),
            "issues_investigated": sum(1 for r in rows if r["agent"]), "matches": sum(r["match"] for r in rows), "rows": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--fill-snapshots", action="store_true")
    args = ap.parse_args()
    labels = json.loads((ROOT / "benchmarks" / "v2" / "labels.json").read_text(encoding="utf-8"))["cases"]
    if args.fill_snapshots:
        tmp = Path(tempfile.mkdtemp(prefix="rr-v2-fill-"))
        for case in labels:
            for mode in ("recorded", "off"):
                for perspective in ("after_merge", "at_merge"):
                    run_arm(case, mode, perspective, tmp / case / mode / perspective, offline=False)
        print("snapshots filled; rerun without --fill-snapshots to score offline")
        return 0
    results = {"schema": "regression-replay/v2-evaluation", "note": "development cases (not holdouts); offline reruns; "
               "with-SIE replays recorded responses, no new SIE requests", "cases": {}}
    tmp = Path(tempfile.mkdtemp(prefix="rr-v2-eval-"))
    for case, label in labels.items():
        live = json.loads((ROOT / "evidence" / "v2" / case / "after_merge" / "investigation.json").read_text(encoding="utf-8"))
        row = {}
        for arm, mode in (("with_sie", "recorded"), ("without_sie", "off")):
            for perspective in ("after_merge", "at_merge"):
                rec = run_arm(case, mode, perspective, tmp / case / arm / perspective)
                row[f"{arm}/{perspective}"] = {"discovery": discovery_metrics(rec, label), "leakage": leakage(rec),
                                               "extraction": extraction_metrics(rec, label),
                                               "test_matching": test_matching(rec, label),
                                               "experiments": len(rec["experiments"]), "selected": rec["selected"],
                                               "sie": rec["sie"]["summary"]}
                if arm == "with_sie" and perspective == "after_merge":
                    row["replay_reproduces_live"] = {"selected": rec["selected"] == live["selected"],
                                                     "experiments": [e["id"] for e in rec["experiments"]] == [e["id"] for e in live["experiments"]],
                                                     "missing_recordings": rec["sie"]["summary"]["by_status"].get("missing_recording", 0)}
        # Ablation: the same recorded run without the experimental extraction and stance stages.
        full = run_arm(case, "recorded", "after_merge", tmp / case / "ablation" / "with", experimental=True)
        core = run_arm(case, "recorded", "after_merge", tmp / case / "ablation" / "without", experimental=False)
        row["experimental_stages_ablation"] = {
            "calls_with": len([c for c in full["sie"]["calls"] if c["stage"] in ("extraction.fields", "classification.stance")]),
            "calls_without": len([c for c in core["sie"]["calls"] if c["stage"] in ("extraction.fields", "classification.stance")]),
            "same_selection": full["selected"] == core["selected"],
            "same_experiments": [e["fingerprint"] if "fingerprint" in e else e["id"] for e in full["experiments"]]
            == [e["fingerprint"] if "fingerprint" in e else e["id"] for e in core["experiments"]],
            "same_plan_digest": (full.get("plan") or {}).get("scope_digest") == (core.get("plan") or {}).get("scope_digest"),
            "estimated_credits_saved": round(sum(c["estimated_credits"] for c in full["sie"]["calls"]
                                                 if c["stage"] in ("extraction.fields", "classification.stance")), 1)}
        row["executed_outcomes"] = outcome_metrics(ROOT / "evidence" / "v2" / case / "after_merge", label)
        results["cases"][case] = row
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "evidence" / "v2").glob("*/sie/*.json"))]
    results["sie_spend"] = {"recordings": len(recs), "credits_reported_by_sie": sum(r.get("credits") or 0 for r in recs),
                            "recordings_without_credit_figure": sum(1 for r in recs if r.get("credits") is None),
                            "ledger_requests": sum(1 for _ in open(ROOT / "evidence" / "v2" / "sie-budget.ledger.jsonl", encoding="utf-8"))}
    text = json.dumps(results, indent=1)
    if args.write:
        (ROOT / "benchmarks" / "v2" / "results.json").write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
