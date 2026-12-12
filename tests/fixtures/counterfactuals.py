"""Synthetic counterfactuals built from disposable copies of the recorded Click #3030 investigation.

The recorded folder under evidence/ is read, never written. Every copy lives in a temporary directory and carries a
``COUNTERFACTUAL.json`` marker so that every surface can label it as synthetic. Each mutation edits only the copied
``run.json`` files, so the actual report path (finalize, report, drafts) runs on the result unchanged.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLICK = ROOT / "evidence" / "v2" / "click-3030" / "after_merge"
COPIED = ("investigation.json", "plan.json", "approvals.json", "test_rr_scenarios.py")


class StubRepo:
    """Release ancestry is not needed for the decisions under test: every file looks identical everywhere."""

    def show(self, revision: str, path: str) -> str:
        return ""


def copy_click(tmp: Path, label: str, description: str = "") -> Path:
    d = tmp / label
    (d / "executions").mkdir(parents=True)
    for name in COPIED:
        shutil.copy2(CLICK / name, d / name)
    for p in sorted(CLICK.glob("executions/*/run-*/run.json")):
        target = d / p.relative_to(CLICK)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    marker = {"synthetic": True, "label": label, "description": description or label,
              "derived_from": CLICK.relative_to(ROOT).as_posix()}
    (d / "COUNTERFACTUAL.json").write_text(json.dumps(marker, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return d


def run_path(d: Path, version: str, repeat: int) -> Path:
    return d / "executions" / version / f"run-{repeat}" / "run.json"


def runs(d: Path) -> list[Path]:
    return sorted(d.glob("executions/*/run-*/run.json"))


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def save(p: Path, data: dict) -> None:
    p.write_text(json.dumps(data, indent=2), encoding="utf-8", newline="\n")


def drop_run(d: Path, version: str, repeat: int) -> None:
    shutil.rmtree(run_path(d, version, repeat).parent)


def keep_only(d: Path, keep: set[tuple[str, int]]) -> None:
    for p in runs(d):
        r = load(p)
        if (r["version"], r["repeat"]) not in keep:
            shutil.rmtree(p.parent)


def edit_run(d: Path, version: str, repeat: int, **fields) -> None:
    p = run_path(d, version, repeat)
    r = load(p)
    r.update(fields)
    save(p, r)


def drop_observation(d: Path, version: str, repeat: int, experiment_id: str) -> None:
    p = run_path(d, version, repeat)
    r = load(p)
    r["observations"] = [o for o in r["observations"] if o["experiment_id"] != experiment_id]
    save(p, r)


def edit_observation(d: Path, version: str, repeat: int, experiment_id: str, **fields) -> None:
    p = run_path(d, version, repeat)
    r = load(p)
    for o in r["observations"]:
        if o["experiment_id"] == experiment_id:
            o.update(fields)
    save(p, r)


def copy_observation(d: Path, experiment_id: str, src: tuple[str, int], dst: tuple[str, int]) -> None:
    """Make ``dst`` record exactly what ``src`` recorded for one experiment (same value, type and output)."""
    obs = next(o for o in load(run_path(d, *src))["observations"] if o["experiment_id"] == experiment_id)
    keep = {k: obs[k] for k in ("returned", "returned_type", "returned_json", "exception", "message", "exit_code", "output")}
    edit_observation(d, *dst, experiment_id, **keep)


def duplicate_run(d: Path, version: str, src_repeat: int, dst_repeat: int, relabel: bool) -> None:
    """Replace run ``dst_repeat`` with a byte-for-byte copy of ``src_repeat``. With ``relabel`` the copy claims to be
    repeat ``dst_repeat``; without it, both files say they are repeat ``src_repeat``."""
    src = load(run_path(d, version, src_repeat))
    dst = run_path(d, version, dst_repeat)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if relabel:
        src["repeat"] = dst_repeat
    save(dst, src)


def drafts(d: Path) -> dict[int, str]:
    return {int(p.stem.split("-")[1]): p.read_text(encoding="utf-8") for p in sorted((d / "drafts").glob("issue-*.md"))}


def report_path(d: Path) -> dict:
    """Run the actual recompute path (finalize, then the report) on a copy and return what every surface says."""
    from regression_replay.investigate.finalize import finalize
    from regression_replay.investigate.report import write
    finalize(d, StubRepo())
    write(d)
    out = load(d / "outcomes.json")
    main = {}
    for r in out["recommendations"]:
        if r["issue"] is not None and r["issue"] not in main:
            main[r["issue"]] = r
    decision = load(d / "decision.json") if (d / "decision.json").exists() else None
    return {"outcomes": out, "main": main, "drafts": drafts(d), "md": (d / "report.md").read_text(encoding="utf-8"),
            "html": (d / "report.html").read_text(encoding="utf-8"), "decision": decision}


def observation_count(d: Path) -> int:
    return sum(len(load(p)["observations"]) for p in runs(d))
