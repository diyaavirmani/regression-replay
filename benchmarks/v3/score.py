"""Score evaluation v3 runs against the frozen labels. Offline and deterministic: it reads run directories written by
``rr plan`` / ``rr run`` and never runs a test, contacts a network or reads the current time.

    python benchmarks/v3/score.py --runs benchmarks/v3/results/<registry>.json [--out scores.json] [--text]

The registry lists the runs to score:

    {"schema": "regression-replay/v3-runs",
     "runs": [{"case": "sqlparse-826", "condition": "offline-bm25", "strategy": "bm25",
               "run_dir": "/tmp/rr-F/runs/<run id>", "note": "optional, for example why no plan exists"}]}

``condition`` groups runs (one run per case per condition and repeat; add ``"repeat": 2`` for repeats). The scorer
checks that labels.json and the scorer itself hash to the values frozen in manifest.json before it scores anything.
Every proportion carries its numerator, denominator, unit and a 95% Wilson interval; a metric whose inputs do not
exist in the runs is reported as "not measured" with the reason, never estimated.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
Z95 = 1.959963984540054
VERIFIED = "VERIFIED"
ABSTAIN = {"UNVERIFIED", "NOT_DEMONSTRATED"}
DECISIONS = {"VERIFIED", "NOT_DEMONSTRATED", "STILL_FAILING", "POSSIBLE_REGRESSION", "UNVERIFIED"}
NEVER_MEASURED = {
    "human_baseline": "no paired human sessions have been run; the protocol is in docs/evaluation-v3.md",
    "native_baseline": "no native (git + GitHub search + pytest) sessions have been run; the protocol is in "
                       "docs/evaluation-v3.md",
}


# ----------------------------------------------------------------------------------------------------------- helpers
def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wilson(k: int, n: int, z: float = Z95) -> list[float] | None:
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def proportion(num: int, den: int, unit: str, why_empty: str) -> dict:
    if den == 0:
        return not_measured(why_empty)
    return {"numerator": num, "denominator": den, "unit": unit, "value": round(num / den, 4), "wilson_95": wilson(num, den)}


def quantity(values: list[float], unit: str, why_empty: str) -> dict:
    """A non-proportion (time, calls, credits): total over cases, count, mean, median. No Wilson interval."""
    if not values:
        return not_measured(why_empty)
    return {"numerator": round(sum(values), 3), "denominator": len(values), "unit": unit,
            "value": round(sum(values) / len(values), 3), "median": round(statistics.median(values), 3),
            "wilson_95": "not applicable (not a proportion)"}


def not_measured(reason: str) -> dict:
    return {"status": "not measured", "reason": reason}


def ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def find_numbers(obj, key: str) -> list[float]:
    """Every numeric value stored under ``key`` anywhere in ``obj``."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(float(v))
            else:
                out.extend(find_numbers(v, key))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(find_numbers(v, key))
    return out


# ------------------------------------------------------------------------------------------------------- label match
def node_of(candidate_id: str) -> str:
    return candidate_id.split(":", 1)[1] if candidate_id.startswith("pytest:") else candidate_id


def matches(node: str, entry: dict) -> bool:
    """A collected node ID satisfies a label entry: the exact ID, or the entry's ``match`` rule (criteria section 8).
    Parameter values must each occur as a whole '-'-delimited segment run of the parameter ID ('*' is a wildcard)."""
    if node == entry["node_id"]:
        return True
    rule = entry.get("match")
    if not rule:
        return False
    path, *parts = node.split("::")
    if path != rule["file"] or not parts:
        return False
    name, _, params = parts[-1].partition("[")
    if name != rule["function"] or ("class" in rule and (len(parts) < 2 or parts[-2] != rule["class"])):
        return False
    wanted = [str(v) for v in (rule.get("params") or {}).values() if str(v) != "*"]
    if wanted and not params:
        return False
    padded = "-" + params[:-1] + "-" if params.endswith("]") else "-" + params + "-"
    return all("-" + v + "-" in padded for v in wanted)


def relevant(label: dict, lenient: bool) -> list[dict]:
    entries = list(label.get("acceptable", [])) + list(label.get("alternatives", []))
    return entries + list(label.get("same_class", [])) if lenient else entries


def in_set(node: str, entries: list[dict]) -> bool:
    return any(matches(node, e) for e in entries)


def correct(label: dict, verdict: str | None, lenient: bool = False) -> bool:
    return verdict in label["expected"]["lenient" if lenient else "strict"]


# ---------------------------------------------------------------------------------------------------------- run read
def plain_verdict(statuses: dict[str, set[str]]) -> str:
    """The plain red-to-green reading of one attempt's side statuses (no failure matching, no claim)."""
    base, cand = statuses.get("baseline", set()), statuses.get("candidate", set())
    if not base or not cand or "invalid" in base | cand or len(base) != 1 or len(cand) != 1:
        return "UNVERIFIED"
    b, c = next(iter(base)), next(iter(cand))
    return {("failed", "passed"): "VERIFIED", ("passed", "passed"): "NOT_DEMONSTRATED",
            ("failed", "failed"): "STILL_FAILING", ("passed", "failed"): "POSSIBLE_REGRESSION"}[(b, c)]


def load_run(run_dir: Path) -> dict:
    plan = read_json(run_dir / "plan.json")
    report = read_json(run_dir / "report.json")
    attempts = []
    for adir in sorted(run_dir.glob("attempt-*"), key=lambda p: int(p.name.split("-")[1])):
        record = read_json(adir / "attempt.json") or {}
        sides = [read_json(s) for s in sorted(adir.glob("*/side.json"))]
        sides = [s for s in sides if s]
        if not sides:
            continue  # planned or approved but never executed
        statuses: dict[str, set[str]] = {}
        for s in sides:
            statuses.setdefault(s.get("side"), set()).add(s.get("status"))
        finished = [ts(s.get("finished_at")) for s in sides if s.get("finished_at")]
        att = record.get("attempt") or {}
        attempts.append({
            "attempt": att.get("attempt", int(adir.name.split("-")[1])),
            "candidate_id": att.get("candidate_id"),
            "verdict": (record.get("decision") or {}).get("verdict"),
            "plain_verdict": plain_verdict(statuses),
            "side_runs": len(sides),
            "invalid_side_runs": sum(s.get("status") == "invalid" for s in sides),
            "finished_at": max(finished) if finished else None,
            "credits": sum(find_numbers(record, "credits_charged")),
        })
    events = read_jsonl(run_dir / "events.jsonl")
    audit = read_jsonl(run_dir / "audit.jsonl")
    return {"plan": plan, "report": report, "attempts": attempts, "events": events, "audit": audit}


def approval_waits(events: list[dict]) -> list[tuple[datetime, datetime]]:
    waits, start = [], None
    for e in events:
        if e.get("state") == "AWAITING_APPROVAL" and start is None:
            start = ts(e.get("timestamp"))
        elif e.get("state") == "APPROVED" and start is not None:
            waits.append((start, ts(e.get("timestamp"))))
            start = None
    return waits


def machine_seconds(events: list[dict], end: datetime) -> float | None:
    """Seconds from RECEIVED to ``end``, minus the time spent waiting for a person's approval before ``end``."""
    received = next((ts(e["timestamp"]) for e in events if e.get("state") == "RECEIVED"), None)
    if received is None or end is None:
        return None
    waited = sum(((min(b, end) - a).total_seconds() for a, b in approval_waits(events) if a < end), 0.0)
    return round((end - received).total_seconds() - waited, 3)


# ---------------------------------------------------------------------------------------------------------- per case
def score_case(case_id: str, label: dict, run: dict | None, entry: dict, ranks: list[int]) -> dict:
    out = {"case": case_id, "kind": label["kind"], "uncertainty": label["uncertainty"], "note": entry.get("note")}
    if run is None or run["plan"] is None:
        out.update(planned=False, retrieval=None, executed=False)
        return out
    plan = run["plan"]
    strategy = entry.get("strategy") or plan.get("primary_strategy")
    ranking = next((r for r in plan.get("rankings", []) if r.get("strategy") == strategy and not r.get("excluded")), None)
    retrieval = None
    if ranking is not None:
        entries = sorted(ranking.get("entries", []), key=lambda e: e["rank"])
        nodes = [node_of(e["candidate_id"]) for e in entries]

        def first(lenient: bool) -> int | None:
            rel = relevant(label, lenient)
            return next((i + 1 for i, n in enumerate(nodes) if in_set(n, rel)), None)

        distractors = label.get("distractors", [])
        retrieval = {"strategy": strategy, "candidate_count": len(nodes), "first_relevant_position": first(False),
                     "first_relevant_position_lenient": first(True),
                     "first_distractor_position": next((i + 1 for i, n in enumerate(nodes)
                                                        if in_set(n, distractors) or _distractor_rule(n, label)), None),
                     "credits": sum(find_numbers(ranking, "credits_charged")),
                     "unmatched_label_ids": _unmatched_ids(label, nodes)}
    notes = [n for n in plan.get("notes", []) if isinstance(n, str)]
    withheld = [n for n in notes if "dynamic collection not approved" in n]
    attempts = run["attempts"]
    report = run["report"] or {}
    final = report.get("final_verdict") if attempts or report.get("final_verdict") == "BLOCKED" else None
    rel_strict, rel_lenient = relevant(label, False), relevant(label, True)
    first_correct_end = None
    for a in attempts:
        if label["kind"] == "positive" and a["verdict"] == VERIFIED and a["finished_at"] is not None:
            first_correct_end = a["finished_at"]
            break
    events = run["events"]
    times = [ts(e["timestamp"]) for e in events if e.get("timestamp")]
    out.update(
        planned=True, retrieval=retrieval, collection_withheld=bool(withheld),
        executed=bool(attempts), final_verdict=final,
        correct_strict=correct(label, final) if final in DECISIONS else None,
        correct_lenient=correct(label, final, lenient=True) if final in DECISIONS else None,
        attempts=[{"attempt": a["attempt"], "candidate_id": a["candidate_id"], "verdict": a["verdict"],
                   "plain_verdict": a["plain_verdict"],
                   "test_role": ("acceptable" if in_set(node_of(a["candidate_id"] or ""), rel_strict) else
                                 "same_class" if in_set(node_of(a["candidate_id"] or ""), rel_lenient) else "other")}
                  for a in attempts],
        side_runs=sum(a["side_runs"] for a in attempts),
        invalid_side_runs=sum(a["invalid_side_runs"] for a in attempts),
        plain_first=attempts[0]["plain_verdict"] if attempts else None,
        plain_any=(VERIFIED if any(a["plain_verdict"] == VERIFIED for a in attempts) else
                   attempts[0]["plain_verdict"]) if attempts else None,
        seconds_to_first_correct=machine_seconds(events, first_correct_end) if first_correct_end else None,
        machine_wall_seconds=machine_seconds(events, max(times)) if times and attempts else None,
        calls=dict(sorted(Counter(a.get("tool") for a in run["audit"] if a.get("tool")).items())),
        credits=round(sum(find_numbers(plan.get("rankings", []), "credits_charged"))
                      + sum(a["credits"] for a in attempts), 4),
    )
    return out


def _distractor_rule(node: str, label: dict) -> bool:
    rule = label.get("distractor_match")
    return bool(rule) and matches(node, {"node_id": "", "match": rule})


def _unmatched_ids(label: dict, nodes: list[str]) -> list[str]:
    """Labelled literal IDs that are absent from the pool although their match rule found a pooled ID (criteria 8)."""
    out = []
    for e in relevant(label, True):
        if e.get("match") and e["node_id"] not in nodes and any(matches(n, e) for n in nodes):
            out.append(e["node_id"])
    return out


# --------------------------------------------------------------------------------------------------------- aggregate
def aggregate(cases: list[dict], labels: dict, ranks: list[int]) -> dict:
    lab = {c["case"]: labels[c["case"]] for c in cases}
    pos = [c for c in cases if c["kind"] == "positive"]
    nonpos = [c for c in cases if c["kind"] != "positive"]
    lenient_pool = [c for c in cases if c["kind"] in ("positive", "same_class")]
    m: dict[str, dict] = {}

    # retrieval
    no_rank = "no positive case in this group has a ranking"
    for k in ranks:
        planned = [c for c in pos if c.get("planned")]
        m[f"recall_at_{k}"] = proportion(sum(1 for c in planned if (c["retrieval"] or {}).get("first_relevant_position")
                                             and c["retrieval"]["first_relevant_position"] <= k), len(planned), "cases",
                                         no_rank)
        planned_l = [c for c in lenient_pool if c.get("planned")]
        m[f"recall_at_{k}_lenient"] = proportion(
            sum(1 for c in planned_l if (c["retrieval"] or {}).get("first_relevant_position_lenient")
                and c["retrieval"]["first_relevant_position_lenient"] <= k), len(planned_l), "cases", no_rank)
    planned = [c for c in pos if c.get("planned")]
    m["relevant_test_in_pool"] = proportion(sum(1 for c in planned if (c["retrieval"] or {}).get("first_relevant_position")),
                                            len(planned), "cases", no_rank)
    m["collection_withheld"] = proportion(sum(1 for c in cases if c.get("collection_withheld")),
                                          sum(1 for c in cases if c.get("planned")), "cases", "no case was planned")
    m["not_planned"] = {"count": sum(1 for c in cases if not c.get("planned")), "unit": "cases",
                        "cases": sorted(c["case"] for c in cases if not c.get("planned"))}

    # decisions (BLOCKED is an execution outcome, not a decision: criteria section 5)
    decided = [c for c in cases if c.get("final_verdict") in DECISIONS]
    no_exec = "no case in this group has an executed attempt (execution needs approvals)"
    pos_d = [c for c in decided if c["kind"] == "positive"]
    non_d = [c for c in decided if c["kind"] != "positive"]
    pos_x = [c for c in pos if c.get("executed")]
    m["correct_test_choice_first_attempt"] = proportion(
        sum(1 for c in pos_x if c["attempts"][0]["test_role"] == "acceptable"), len(pos_x), "cases", no_exec)
    m["valid_positives_accepted"] = proportion(sum(1 for c in pos_d if c["final_verdict"] == VERIFIED), len(pos_d),
                                               "cases", no_exec)
    m["false_negatives"] = proportion(sum(1 for c in pos_d if not c["correct_strict"]), len(pos_d), "cases", no_exec)
    m["false_verification_strict"] = proportion(
        sum(1 for c in non_d if c["final_verdict"] == VERIFIED and VERIFIED not in lab[c["case"]]["expected"]["strict"]),
        len(non_d), "cases", no_exec)
    m["false_verification_lenient"] = proportion(
        sum(1 for c in non_d if c["final_verdict"] == VERIFIED and VERIFIED not in lab[c["case"]]["expected"]["lenient"]),
        len(non_d), "cases", no_exec)
    m["correct_abstention"] = proportion(sum(1 for c in non_d if c["correct_strict"]), len(non_d), "cases", no_exec)
    m["abstention_rate"] = proportion(sum(1 for c in decided if c["final_verdict"] in ABSTAIN), len(decided), "cases",
                                      no_exec)
    m["correct_final_verdict_strict"] = proportion(sum(1 for c in decided if c["correct_strict"]), len(decided),
                                                   "cases", no_exec)
    m["correct_final_verdict_lenient"] = proportion(sum(1 for c in decided if c["correct_lenient"]), len(decided),
                                                    "cases", no_exec)
    side_runs = sum(c.get("side_runs", 0) for c in cases)
    m["execution_errors"] = proportion(sum(c.get("invalid_side_runs", 0) for c in cases), side_runs, "side runs",
                                       no_exec)
    m["blocked"] = proportion(sum(1 for c in cases if c.get("final_verdict") == "BLOCKED"),
                              sum(1 for c in cases if c.get("final_verdict")), "cases", no_exec)
    multi = [c for c in decided if len(c.get("attempts", [])) >= 2]
    m["recovery_success"] = proportion(sum(1 for c in multi if c["correct_strict"]), len(multi), "cases",
                                       "no case in this group used a second attempt")
    atts = [a for c in cases for a in c.get("attempts", [])]
    m["unnecessary_experiments"] = proportion(sum(1 for a in atts if a["test_role"] == "other"), len(atts),
                                              "attempts", no_exec)
    m["time_to_first_correct_result"] = quantity(
        [c["seconds_to_first_correct"] for c in pos if c.get("seconds_to_first_correct") is not None],
        "seconds per positive case reaching VERIFIED (approval waits excluded)",
        "no positive case in this group reached VERIFIED")
    m["wall_time"] = quantity([c["machine_wall_seconds"] for c in cases if c.get("machine_wall_seconds") is not None],
                              "seconds per executed case (approval waits excluded)", no_exec)
    calls = [sum(c.get("calls", {}).values()) for c in cases if c.get("planned")]
    m["call_counts"] = quantity(calls, "audited tool calls per planned case", "no case was planned")
    m["call_counts"]["by_tool"] = dict(sorted(sum((Counter(c.get("calls", {})) for c in cases), Counter()).items())) \
        if calls else None
    useful = sum(1 for c in decided if c["correct_strict"])
    credits = round(sum(c.get("credits", 0.0) for c in cases), 4)
    if not decided:
        m["credits_per_useful_finding"] = not_measured(no_exec + f"; credits spent in this group: {credits}")
    elif useful == 0:
        m["credits_per_useful_finding"] = not_measured(f"no useful finding (correct strict verdict); credits spent: {credits}")
    else:
        m["credits_per_useful_finding"] = {"numerator": credits, "denominator": useful,
                                           "unit": "SIE credits per case with a correct strict final verdict",
                                           "value": round(credits / useful, 4),
                                           "wilson_95": "not applicable (not a proportion)"}

    # plain red-to-green baseline over the same executed attempts
    plain: dict[str, dict] = {}
    for which in ("plain_first", "plain_any"):
        pos_p = [c for c in pos if c.get(which)]
        non_p = [c for c in nonpos if c.get(which)]
        plain[which] = {
            "valid_positives_accepted": proportion(sum(1 for c in pos_p if c[which] == VERIFIED), len(pos_p), "cases", no_exec),
            "false_verification_strict": proportion(
                sum(1 for c in non_p if c[which] == VERIFIED and VERIFIED not in lab[c["case"]]["expected"]["strict"]),
                len(non_p), "cases", no_exec),
            "correct_final_verdict_strict": proportion(
                sum(1 for c in pos_p + non_p if correct(lab[c["case"]], c[which])), len(pos_p) + len(non_p), "cases",
                no_exec),
        }
    m["red_to_green_baseline"] = plain
    for key, reason in NEVER_MEASURED.items():
        m[key] = not_measured(reason)
    return m


# --------------------------------------------------------------------------------------------------------------- main
def check_frozen(manifest_path: Path, labels_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sidecar = manifest_path.with_name("manifest.sha256")
    problems = []
    if sidecar.is_file() and sidecar.read_text(encoding="utf-8").split()[0] != sha256_file(manifest_path):
        problems.append("manifest.json does not hash to manifest.sha256")
    if manifest["labels"]["sha256"] != sha256_file(labels_path):
        problems.append("labels.json differs from the frozen labels")
    scorer = manifest.get("scorer") or {}
    if scorer.get("sha256") and scorer["sha256"] != sha256_file(Path(__file__)):
        problems.append("score.py differs from the frozen scorer")
    if problems:
        raise SystemExit("refusing to score: " + "; ".join(problems))
    return manifest


def score(registry: dict, labels: dict, manifest: dict) -> dict:
    ranks = manifest["metrics"]["retrieval_ranks"]
    case_ids = [c["id"] for c in manifest["cases"]]
    groups: dict[str, list[dict]] = {}
    seen = set()
    for entry in registry["runs"]:
        if entry["case"] not in labels:
            raise SystemExit(f"unknown case {entry['case']!r}")
        key = f"{entry['condition']}#{entry.get('repeat', 1)}"
        if (key, entry["case"]) in seen:
            raise SystemExit(f"two runs for {entry['case']} in {key}")
        seen.add((key, entry["case"]))
        run_dir = Path(entry["run_dir"]) if entry.get("run_dir") else None
        run = load_run(run_dir) if run_dir and run_dir.is_dir() else None
        groups.setdefault(key, []).append(score_case(entry["case"], labels[entry["case"]], run, entry, ranks))
    out = {"schema": "regression-replay/v3-scores", "manifest_version": manifest.get("version"),
           "labels_sha256": manifest["labels"]["sha256"], "groups": {}}
    for key in sorted(groups):
        cases = sorted(groups[key], key=lambda c: case_ids.index(c["case"]) if c["case"] in case_ids else 10 ** 6)
        missing = sorted(set(case_ids) - {c["case"] for c in cases})
        low = [c for c in cases if c["uncertainty"] == "low"]
        out["groups"][key] = {
            "cases_scored": len(cases), "cases_missing_from_registry": missing,
            "aggregate": {"all": aggregate(cases, labels, ranks), "low_uncertainty": aggregate(low, labels, ranks)},
            "by_kind": {kind: aggregate([c for c in cases if c["kind"] == kind], labels, ranks)
                        for kind in ("positive", "same_class", "control")},
            "per_case": cases,
        }
    return out


def _fmt(metric: dict) -> str:
    if metric.get("status") == "not measured":
        return "not measured (" + metric["reason"] + ")"
    ci = metric.get("wilson_95")
    ci = f" [{ci[0]:.2f}, {ci[1]:.2f}]" if isinstance(ci, list) else ""
    return f"{metric['numerator']}/{metric['denominator']} {metric['unit']} = {metric['value']}{ci}"


def text(scores: dict) -> str:
    lines = []
    for key, g in scores["groups"].items():
        lines.append(f"== {key}: {g['cases_scored']} cases" +
                     (f"; missing {', '.join(g['cases_missing_from_registry'])}" if g["cases_missing_from_registry"] else ""))
        for name, metric in g["aggregate"]["all"].items():
            if isinstance(metric, dict) and ("numerator" in metric or metric.get("status")):
                lines.append(f"  {name}: {_fmt(metric)}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=Path, required=True, help="run registry JSON")
    parser.add_argument("--manifest", type=Path, default=HERE / "manifest.json")
    parser.add_argument("--labels", type=Path, default=HERE / "labels.json")
    parser.add_argument("--out", type=Path, help="write the scores JSON here (default: stdout)")
    parser.add_argument("--text", action="store_true", help="print a short summary instead of JSON")
    args = parser.parse_args(argv)
    manifest = check_frozen(args.manifest, args.labels)
    labels = json.loads(args.labels.read_text(encoding="utf-8"))["cases"]
    scores = score(json.loads(args.runs.read_text(encoding="utf-8")), labels, manifest)
    payload = json.dumps(scores, indent=1, sort_keys=False, default=str) + "\n"
    if args.out:
        args.out.write_text(payload, encoding="utf-8")
    print(text(scores) if args.text else ("" if args.out else payload), end="" if not args.text else "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
