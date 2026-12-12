"""What changed because of SIE: the with-SIE and without-SIE arms of the V2 evaluation, side by side, as sets.

    python benchmarks/v2/sie_comparison.py          # print
    python benchmarks/v2/sie_comparison.py --write  # write benchmarks/v2/sie_comparison.json

Both arms are the ones benchmarks/v2/evaluate.py scores: offline reruns from the saved GitHub snapshots, the with-SIE
arm replaying recorded SIE responses (no new requests, no key needed), the without-SIE arm using BM25. This script
adds what results.json only counts: which reports each arm found and selected, which reports only SIE similarity
found, and how many experiments each arm planned.

It compares discovery and planning only. Neither arm is executed here and the without-SIE arm was never executed at
all, so no executed outcome is compared; a larger number of planned experiments is not a measure of accuracy. The
script refuses to write if its counts differ from the committed results.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from evaluate import ROOT, run_arm  # noqa: E402

NOTE = ("Derived from offline reruns of the recorded evidence (with SIE: recorded responses replayed; without SIE: BM25). "
        "Discovery and planning only: the without-SIE arm was never executed, so no executed outcome is compared, and "
        "more planned experiments does not mean more accuracy.")


def basis(r: dict) -> str:
    rel = " ".join(r.get("relationships") or [])
    if r.get("explicit"):
        return "explicit"
    if "links to related issue" in rel:
        return "linked"
    if "semantically similar" in rel:
        return "sie_similarity" if "SIE" in rel else "keyword_similarity"
    return "other"


def arm_summary(rec: dict) -> dict:
    per_issue: dict[int, int] = {}
    for e in rec["experiments"]:
        sid = e["scenario_id"]
        if sid.startswith("i"):
            n = int(sid[1:].split("_")[0])
            per_issue[n] = per_issue.get(n, 0) + 1
    return {"related": [{"number": r["number"], "title": r["title"], "basis": basis(r),
                         "rerank": r.get("scores", {}).get("rerank"), "rerank_rank": r.get("ranks", {}).get("rerank"),
                         "bm25_rank": r.get("ranks", {}).get("bm25")} for r in rec["related"]],
            "selected": rec["selected"], "experiments": len(rec["experiments"]),
            "experiments_by_issue": {str(k): v for k, v in sorted(per_issue.items())},
            "sie_mode": rec["sie"]["summary"]["mode"], "sie_calls": rec["sie"]["summary"]["calls"],
            "live_requests": rec["sie"]["summary"].get("live_requests", 0)}


def compare(case: str, label: dict, w: dict, wo: dict) -> dict:
    rw, rwo = {r["number"] for r in w["related"]}, {r["number"] for r in wo["related"]}
    sw, swo = set(w["selected"]), set(wo["selected"])
    targets = set(label["target_issues"])
    return {
        "with_sie": w, "without_sie": wo,
        "related_only_with_sie": sorted(rw - rwo), "related_only_without_sie": sorted(rwo - rw), "related_in_both": len(rw & rwo),
        "selected_only_with_sie": sorted(sw - swo), "selected_only_without_sie": sorted(swo - sw),
        "found_by_sie_similarity": [r["number"] for r in w["related"] if r["basis"] == "sie_similarity"],
        "targets": sorted(targets),
        "targets_selected_with_sie": sorted(targets & sw), "targets_selected_without_sie": sorted(targets & swo),
        "targets_related_with_sie": sorted(targets & rw), "targets_related_without_sie": sorted(targets & rwo),
    }


def consistent(case: str, row: dict, results: dict) -> list[str]:
    """Differences from the committed results.json; the comparison is only published when there are none."""
    problems = []
    for arm, key in (("with_sie", "with_sie/after_merge"), ("without_sie", "without_sie/after_merge")):
        ref = results["cases"][case][key]
        got = row[arm]
        if len(got["related"]) != ref["discovery"]["related"]:
            problems.append(f"{case} {arm}: {len(got['related'])} related, results.json says {ref['discovery']['related']}")
        if got["experiments"] != ref["experiments"]:
            problems.append(f"{case} {arm}: {got['experiments']} experiments, results.json says {ref['experiments']}")
        if got["selected"] != ref["selected"]:
            problems.append(f"{case} {arm}: selection differs from results.json")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    labels = json.loads((HERE / "labels.json").read_text(encoding="utf-8"))["cases"]
    results = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp(prefix="rr-v2-sie-compare-"))
    out = {"schema": "regression-replay/v2-sie-comparison", "note": NOTE, "perspective": "after_merge", "cases": {}}
    problems = []
    for case, label in labels.items():
        w = arm_summary(run_arm(case, "recorded", "after_merge", tmp / case / "with"))
        wo = arm_summary(run_arm(case, "off", "after_merge", tmp / case / "without"))
        if w["live_requests"] or wo["live_requests"]:
            raise SystemExit("a comparison arm sent a live SIE request; refusing to continue")
        row = compare(case, label, w, wo)
        problems += consistent(case, row, results)
        out["cases"][case] = row
    text = json.dumps(out, indent=1) + "\n"
    if problems:
        print("not written: the reruns differ from benchmarks/v2/results.json:\n  " + "\n  ".join(problems))
        return 1
    if args.write:
        (HERE / "sie_comparison.json").write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {(HERE / 'sie_comparison.json').relative_to(ROOT)}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
