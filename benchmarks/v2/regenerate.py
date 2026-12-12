"""Regenerate evidence-aware summaries and draft replies for the recorded V2 investigations.

    python benchmarks/v2/regenerate.py          # write evidence/v2/<case>/<perspective>/regenerated/
    python benchmarks/v2/regenerate.py --check  # exit 1 if any regenerated file is missing or stale

The recorded files are inputs only: investigation.json, outcomes.json, plan.json, approvals.json,
executions/*/run-*/run.json and the GitHub snapshots are read, never written. Measurements, scenario outcomes, contrasts
and backport findings are reused exactly as recorded. Everything else goes through the same decision path as a run
(``finalize.decide``): the evidence ledger over the recorded runs and approvals, then the recommendations, the decision
record (``decision.json``, schema rr.decision/1), the coverage summary and the draft replies, all from that one record.
Everything goes into a separate ``regenerated/`` folder labelled as such, and the original ``drafts/`` and
``report.*`` files stay as they were. No network, no Docker and no SIE requests.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from regression_replay.investigate import decision as decision_mod  # noqa: E402
from regression_replay.investigate.finalize import decide  # noqa: E402
from regression_replay.investigate.models import BackportFinding, Contrast, ScenarioOutcome  # noqa: E402
from regression_replay.investigate.replies import DRAFT_NOTE, KINDS  # noqa: E402
from regression_replay.text import md_text  # noqa: E402

REPO_URL = "https://github.com/diyaavirmani/regression-replay"
EVIDENCE = ROOT / "evidence" / "v2"
LABEL = ("REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current "
         "evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged.")


def investigations() -> list[Path]:
    return sorted(p.parent for p in EVIDENCE.glob("*/*/investigation.json") if (p.parent / "outcomes.json").exists())


def snapshot_times(case: Path, repository: str) -> dict[int, str]:
    """When each issue's GitHub snapshot was retrieved, read from the recorded snapshot files."""
    out = {}
    prefix = f"https://api.github.com/repos/{repository}/issues/"
    for p in sorted((case / "github").glob("*.json")):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        url = str(rec.get("url") or "")
        tail = url[len(prefix):] if url.startswith(prefix) else ""
        if tail.isdigit() and rec.get("retrieved_at"):
            out[int(tail)] = rec["retrieved_at"]
    return out


def regenerate(inv_dir: Path) -> dict[str, str]:
    """The regenerated files for one investigation, as {relative path: text}. Pure: nothing is written here."""
    def read(name: str, default):
        path = inv_dir / name
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

    record, stored, plan = read("investigation.json", None), read("outcomes.json", None), read("plan.json", {})
    runs, folders = decision_mod.read_runs(inv_dir)  # raw run.json objects, read strictly by the ledger as finalize does
    rel = inv_dir.relative_to(ROOT).as_posix()

    def link(path: str) -> str:
        kind = "tree" if path.endswith("/") else "blob"
        return f"{REPO_URL}/{kind}/main/{quote(rel + '/' + path)}"

    led = decision_mod.ledger(record, plan, runs, read("approvals.json", []), folders=folders)
    d = decide(record, [ScenarioOutcome.model_validate(o) for o in stored["outcomes"]],
               [BackportFinding.model_validate(b) for b in stored.get("backport", [])],
               [Contrast.model_validate(c) for c in stored.get("contrasts", [])], plan, runs, led, link=link,
               retrieved=snapshot_times(inv_dir.parent, record["repository"]))
    dec, cov, replies = d["decision"], d["coverage"], d["replies"]
    files: dict[str, str] = {}
    for issue in cov["issues"]:
        reply = replies[issue["number"]]
        issue["reply"] = {"kind": reply["kind"], "modifiers": reply["modifiers"], "labels": reply["labels"],
                          "path": f"regenerated/drafts/issue-{issue['number']}.md"}
        files[f"drafts/issue-{issue['number']}.md"] = f"<!-- {DRAFT_NOTE} -->\n<!-- {LABEL} -->\n\n{reply['text']}"
    recs = d["recommendations"]
    for r in recs:
        r["draft_response"] = ""  # the drafts are the files above; they are not duplicated here
    files["decision.json"] = decision_mod.dumps({"label": LABEL, "source": rel, **dec})
    files["coverage.json"] = json.dumps({"label": LABEL, "source": rel, **cov}, indent=1, sort_keys=True) + "\n"
    files["recommendations.json"] = json.dumps({"label": LABEL, "source": rel, "recommendations": recs}, indent=1) + "\n"
    files["summary.md"] = summary(record, cov, dec, replies)
    files["README.md"] = (f"# Regenerated outputs\n\n{LABEL}\n\n"
                          "* `decision.json`: the decision record (schema `rr.decision/1`): per issue, the status, the "
                          "suggested action, whether closure is supported or withheld, and the evidence it rests on. Every "
                          "other file here is written from it.\n"
                          "* `coverage.json`: what was discovered, selected, planned, observed and shown, per issue and in total.\n"
                          "* `recommendations.json`: the deterministic recommendations under the current rules.\n"
                          "* `drafts/`: evidence-aware draft replies. Drafts are never posted.\n"
                          "* `summary.md`: the same, readable.\n\n"
                          "Measurements, scenario outcomes, snapshots and execution logs are the recorded ones; nothing in "
                          "the parent folder was rewritten.\n")
    return files


def summary(record: dict, cov: dict, dec: dict, replies: dict) -> str:
    c = cov["counts"]
    by_number = {i["number"]: i for i in dec["issues"]}
    skipped = decision_mod.skipped_line(dec.get("checks_skipped") or [], bool(dec["plan"]["experiments"]))
    pr = (record.get("pr") or {}).get("number")
    lines = [f"# {md_text(record['repository'])} PR #{pr}: {cov['perspective']} coverage (regenerated)", "", LABEL, "",
             f"Execution status: **{cov['execution_status'].replace('_', ' ')}** "
             f"({c['container_runs']} of {c['expected_container_runs']} planned container runs, "
             f"{c['versions']} versions x {c['repeats']} repeats; {dec['execution']['settled_observations']} of "
             f"{dec['execution']['planned_observations']} planned observations with a valid result).", "",
             "| Stage | Reports |", "| --- | --- |",
             f"| Discovered | {c['discovered']} |", f"| Selected for investigation | {c['selected']} |",
             f"| With planned experiments | {c['with_planned_experiments']} |",
             f"| With execution observations | {c['with_observations']} |",
             f"| With valid evidence | {c['with_valid_evidence']} |",
             f"| Complete coverage | {c['complete_coverage']} |", f"| Partial coverage | {c['partial_coverage']} |",
             f"| Nothing executed | {c['not_executed']} |",
             f"| Without an executable scenario | {c['without_executable_scenarios']} |",
             f"| Closure supported for the tested scenario | {c['closure_supported']} |",
             f"| Clarification needed | {c['clarification']} |", f"| Further investigation needed | {c['further_investigation']} |",
             "", f"{c['experiments']} experiments, {c['scenarios']} scenarios ({c['scenarios_not_executed']} not executable), "
             f"{c['container_runs']} container runs.", "",
             f"Decision record (`decision.json`): scope **{dec['scope_status'].replace('_', ' ')}**; closure supported for "
             f"{dec['counts']['closure_supported']} of {dec['counts']['selected']} selected issues, withheld for "
             f"{dec['counts']['closure_withheld']}; {dec['counts']['review_required']} need review."
             + (" " + md_text(skipped, 2000) if skipped else ""), "",
             "| Issue | Recorded status | Coverage | Decision | Draft kind | Recommendation |",
             "| --- | --- | --- | --- | --- | --- |"]
    for i in cov["issues"]:
        r = replies[i["number"]]
        d = by_number[i["number"]]
        ev = d["evidence"]
        evidence = (f"{ev['settled_observations']} of {ev['planned_observations']} planned observations valid"
                    if ev["planned"] else "nothing planned")
        state = i["recorded_state"]
        retrieved = f", retrieved {state['retrieved_at'][:10]}" if state.get("retrieved_at") else ""
        lines.append(f"| #{i['number']} {md_text(i['title'], 80)} | {state['state']} ({state['as_of']}{retrieved}) | {i['coverage']} | "
                     f"{md_text(d['status_label'])} ({evidence}; closure {d['closure'].replace('_', ' ')}) | "
                     f"{', '.join(r['labels'])} | {md_text(d['action'])} |")
    if cov["checks"]:
        lines += ["", "Consistency problems: " + "; ".join(cov["checks"])]
    lines += ["", "Draft kinds: " + "; ".join(f"{k} = {v}" for k, v in KINDS.items()), ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="only verify that the committed regenerated files are current")
    args = ap.parse_args(argv)
    stale = []
    for inv_dir in investigations():
        out = inv_dir / "regenerated"
        files = regenerate(inv_dir)
        for rel, text in files.items():
            path = out / rel
            if args.check:
                if not path.exists() or path.read_text(encoding="utf-8") != text:
                    stale.append(path.relative_to(ROOT).as_posix())
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
        existing = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} if out.exists() else set()
        for extra in sorted(existing - set(files)):
            if args.check:
                stale.append((out / extra).relative_to(ROOT).as_posix())
            else:
                (out / extra).unlink()
        if not args.check:
            print(f"regenerated {out.relative_to(ROOT)} ({len(files)} files)")
    if stale:
        print("stale or missing regenerated files (run benchmarks/v2/regenerate.py):\n  " + "\n  ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
