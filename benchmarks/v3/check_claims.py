"""Check the v3 claims: they load, their verbatim fields are spans of the report snapshot, and no labelled test
name leaks into them.

    python benchmarks/v3/check_claims.py                         # load + leak checks (no private files needed)
    python benchmarks/v3/check_claims.py --snapshots <dir>       # also check every verbatim span against the
                                                                 # lead-fetched snapshot <dir>/<repo>/<n>.json

Verbatim fields: issue_title, reported_symptom, triggering_input and expected_behavior (unless it starts with
"Not stated in the report:"). Each non-empty line of a field must occur, whitespace-normalised, in the snapshot's
title, body or comments. With --snapshots, every extraction quote in labels.json is checked the same way.
Offline; reads no network and runs no repository code.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLAIMS = ROOT / "examples" / "cases" / "v3"
LABELS = Path(__file__).resolve().parent / "labels.json"
NOT_STATED = "Not stated in the report:"
VERBATIM = ("issue_title", "reported_symptom", "triggering_input", "expected_behavior")
SNAPSHOT_LINE = re.compile(r"private/proof-1212/eval/github/(\S+\.json)")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def snapshot_text(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    item = data["item"]
    parts = [item.get("title") or "", item.get("body") or ""] + [c.get("body") or "" for c in data.get("comments", [])]
    return norm("\n".join(parts))


def labelled_names(labels: dict) -> set[str]:
    """Test function names from every acceptable, alternative, same-class and distractor node ID in labels.json."""
    names = set()
    for case in labels.get("cases", {}).values():
        for key in ("acceptable", "alternatives", "same_class", "distractors"):
            for entry in case.get(key, []):
                node = entry["node_id"] if isinstance(entry, dict) else entry
                names.add(node.split("::")[-1].split("[")[0])
    return names


def extraction_quotes(case: dict) -> list[tuple[str, str]]:
    ex = case.get("extraction") or {}
    out = []
    for side in ("bad", "good"):
        if (ex.get("versions") or {}).get(side):
            out.append((f"versions.{side}", ex["versions"][side]["quote"]))
    for key in ("call", "expected", "observed"):
        if ex.get(key):
            out.append((key, ex[key]["quote"]))
    for key in ("duplicates", "contradictions"):
        for i, item in enumerate(ex.get(key) or []):
            out.append((f"{key}[{i}]", item["quote"]))
    return out


def check(snapshots: Path | None) -> list[str]:
    sys.path.insert(0, str(ROOT / "src"))
    from regression_replay.agent import load_claim

    problems = []
    files = sorted(CLAIMS.glob("*.claim.toml"))
    if not files:
        return ["no v3 claims found"]
    labels = json.loads(LABELS.read_text(encoding="utf-8")) if LABELS.exists() else {}
    names = labelled_names(labels)
    for path in files:
        text = path.read_text(encoding="utf-8")
        try:
            load_claim(path)
        except Exception as exc:  # noqa: BLE001 - report every failure
            problems.append(f"{path.name}: does not load: {exc}")
            continue
        for name in names:
            if re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text):
                problems.append(f"{path.name}: labelled test name {name!r} occurs in the claim")
        if snapshots is None:
            continue
        found = SNAPSHOT_LINE.search(text)
        if not found:
            problems.append(f"{path.name}: names no snapshot")
            continue
        snap = snapshots / found.group(1)
        if not snap.is_file():
            problems.append(f"{path.name}: snapshot {snap} is missing")
            continue
        report = snapshot_text(snap)
        data = tomllib.loads(text)
        for field in VERBATIM:
            value = data.get(field) or ""
            if field == "expected_behavior" and value.startswith(NOT_STATED):
                continue
            for line in value.splitlines():
                if norm(line) and norm(line) not in report:
                    problems.append(f"{path.name}: {field} line is not a span of the report: {line.strip()[:90]!r}")
        case_id = path.name.removesuffix(".claim.toml")
        for where, quote in extraction_quotes(labels.get("cases", {}).get(case_id, {})):
            if norm(quote) not in report:
                problems.append(f"labels.json {case_id}: extraction {where} quote is not a span of the report: {quote[:90]!r}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--snapshots", type=Path,
                        help="the snapshot directory holding <repo>/<n>.json (private/proof-1212/eval/github)")
    args = parser.parse_args()
    problems = check(args.snapshots)
    for p in problems:
        print(p)
    print(f"{len(list(CLAIMS.glob('*.claim.toml')))} claims, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
