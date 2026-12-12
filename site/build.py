#!/usr/bin/env python3
"""Build the public dashboard: an interactive walkthrough of recorded Regression Replay runs.

Standard library only. The build reads committed evidence and results files and copies an explicit set of public
files into the output directory. It never calls SIE, GitHub or Docker, and nothing on the site runs an investigation.

    python site/build.py                     # build into _site/
    python site/build.py --out DIR --check   # build, then validate links, figures and artifact contents

Every figure the site shows comes from ``assets/data.js``, which this script derives from:
  evidence/                        recorded runs (V1 replays, V2 investigations, the blocked-action demo)
  benchmarks/results/metrics.json  V1 metrics          benchmarks/results/verifier_comparison.json
  benchmarks/v2/results.json       V2 evaluation       benchmarks/runs.json (how each V1 run chose its first test)
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(__file__).resolve().parent
REPO = "diyaavirmani/regression-replay"
REPO_URL = f"https://github.com/{REPO}"

# Public files copied into the site, relative to the repository root. Nothing else is published.
PUBLISH_DIRS = ["evidence", "docs/img", "benchmarks/results"]
PUBLISH_FILES = ["benchmarks/v2/results.json", "benchmarks/v2/labels.json", "benchmarks/v2/sie_comparison.json", "benchmarks/labels.json",
                 "benchmarks/runs.json", "LICENSE"]
SITE_ASSETS = ["index.html", "assets/app.js", "assets/shared.js",
               "assets/landing.css", "assets/landing.js", "assets/console.css", "assets/console.js",
               "assets/fonts/InstrumentSans-latin.woff2", "assets/fonts/InstrumentSans-OFL.txt",
               "assets/fonts/JetBrainsMono-latin.woff2", "assets/fonts/JetBrainsMono-OFL.txt"]
# Hidden directories that recorded runs legitimately contain (pytest JUnit output); any other dot-path fails the check.
ALLOWED_DOT_NAMES = {".rr-out"}
FORBIDDEN_PARTS = {"private", "runs", ".git", ".github", ".venv", "node_modules", "__pycache__", ".pytest_cache"}
FORBIDDEN_NAME = re.compile(r"(^\.env|\.env$|\.pem$|\.key$|id_rsa|credentials|secret|\.DS_Store$)", re.I)
SECRET_TEXT = re.compile(r"(Authorization:\s*Bearer\s+\S{8,}|SIE_API_KEY\s*=\s*\S{8,}|gh[pousr]_[A-Za-z0-9]{30,})")

V1_FEATURED = {
    "kestra": "kestra-231-blind-sie-20261204T111441Z-096b44",
    "humanize": "humanize-479-holdout-bm25-20261204T104059Z-869338",
}
V1_RELATED = {
    "kestra": ["kestra-231-blind-changed_first-20261204T101742Z-21b075", "kestra-231-guided-20261204T093818Z-b4ddbe",
               "kestra-231-blind-bm25-20261204T101745Z-807013", "kestra-231-guided-20261204T093822Z-cba8af"],
    "humanize": ["humanize-479-postfreeze-sie-20261204T111453Z-2b17f1"],
}
V2_CASES = {"click": "click-3030", "humanize": "humanize-479", "kestra": "kestra-231"}
BLOCKED_RUN = "blocked-push-20261204T104424Z-1e1696"
# Stages gated by SieService(experimental=...) in investigate/workflow.py: GLiNER2 extraction and GLiNER2.5-Decide.
EXPERIMENTAL_CAPABILITIES = {"structured_extraction", "classification"}




def _load_coverage(name: str = "coverage"):
    """investigate/coverage.py and decision.py use only the standard library; they are loaded by path so the build
    needs no install."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(f"rr_{name}", ROOT / f"src/regression_replay/investigate/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COVERAGE = _load_coverage()
DECISION = _load_coverage("decision")
# The decision record (regenerated/decision.json, schema rr.decision/1) as the dashboard receives it: per issue, the
# status, the suggested action, closure and the evidence they rest on. Every other per-issue figure must agree with it.
DECISION_FIELDS = ("number", "title", "url", "recorded_state", "status", "status_label", "action", "closure",
                   "review_required", "review_reasons", "follow_up_actions", "reasons", "remaining_checks", "contradictions",
                   "unrelated_scenarios", "uncovered_scenarios", "scenarios", "attribution", "dispute")
EVIDENCE_FIELDS = ("planned", "complete", "required_experiments", "planned_observations", "settled_observations",
                   "valid_observations", "stages", "repeats_by_version", "inconsistent", "uncomparable")
ISSUE_FIELDS = ("number", "title", "url", "recorded_state", "discovered_by", "discovery_label", "relationships", "ranks",
                "scores", "after_merge", "reproduction_info", "scenarios", "experiments", "counts", "planned", "observed",
                "valid_evidence", "coverage", "gaps", "controls_changed", "action", "secondary_actions", "reasons", "group",
                "flags", "reply")


# --------------------------------------------------------------------------------------------------------- helpers
def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True, encoding="utf-8").stdout
    except (OSError, subprocess.CalledProcessError):
        return ""


def git_info() -> dict:
    head = git("rev-parse", "HEAD").strip()
    shallow = git("rev-parse", "--is-shallow-repository").strip() == "true"
    return {"commit": head or None, "short": head[:7] if head else None, "shallow": shallow,
            "tree_url": f"{REPO_URL}/tree/{head}" if head else REPO_URL}


def first_commits(paths: list[str]) -> dict[str, dict]:
    """The commit that first added each path (oldest commit touching it with status A). Needs full history."""
    out = {}
    for p in paths:
        log = git("log", "--diff-filter=A", "--format=%H %cI", "--", p).strip().splitlines()
        if log:
            sha, date = log[-1].split(" ", 1)
            out[p] = {"commit": sha, "short": sha[:7], "date": date, "url": f"{REPO_URL}/commit/{sha}"}
    return out


def blob_url(path: str, commit: str | None) -> str:
    return f"{REPO_URL}/blob/{commit or 'main'}/{quote(path)}"


def tree_url(path: str, commit: str | None) -> str:
    return f"{REPO_URL}/tree/{commit or 'main'}/{quote(path)}"


def short_test(candidate_id: str) -> str:
    name = candidate_id.split(":", 1)[-1]
    if "::" in name:
        return name.split("::", 1)[1]
    return name.rsplit(".", 1)[-1]


def clip(text, n: int = 600):
    if text is None:
        return None
    text = str(text)
    return text if len(text) <= n else text[: n - 1] + "…"


def method_from_diff(diff: str, name: str) -> str | None:
    """The added lines of one test method in an overlay diff (the test source the replay applied)."""
    lines = [ln[1:] if ln[:1] in "+ " else None for ln in diff.splitlines()]
    lines = [ln for ln in lines if ln is not None]
    start = next((i for i, ln in enumerate(lines) if re.search(rf"\b(void|def)\s+{re.escape(name)}\b", ln)), None)
    if start is None:
        return None
    java = re.search(rf"\bvoid\s+{re.escape(name)}\b", lines[start]) is not None
    if start > 0 and lines[start - 1].strip().startswith("@"):
        start -= 1
    end = len(lines)
    depth, opened = 0, False
    for i in range(start, len(lines)):
        if java:
            # a Java method ends where its braces balance; the overlay diff can hold unrelated hunks after it
            depth += lines[i].count("{") - lines[i].count("}")
            opened = opened or "{" in lines[i]
            if opened and depth <= 0:
                end = i + 1
                break
            continue
        s = lines[i].strip()
        if i >= start + 2 and (s.startswith("@Test") or (s.startswith("def ") and lines[i].startswith("def "))):
            end = i
            break
    body = "\n".join(lines[start:end]).rstrip()
    return body or None


# ----------------------------------------------------------------------------------------------------- V1 replays
def v1_run(run_id: str, registry: dict) -> dict:
    d = ROOT / "evidence" / run_id
    rep = load(d / "report.json")
    plan = rep["plan"] or {}
    base = f"evidence/{run_id}/"
    reg = registry.get(run_id, {})
    attempts = []
    for a in rep["attempts"]:
        at = a["attempt"]
        runs = []
        for r in a["runs"]:
            o = r.get("outcome") or {}
            ev = r.get("evidence") or {}
            im = r.get("imported_module") or {}
            runs.append({
                "side": r["side"], "repeat": r["repeat"], "status": r["status"], "revision": r["revision"],
                "exit_code": r["exit_code"], "duration_s": r["duration_s"], "started_at": r.get("started_at"),
                "test_file_sha256": r["test_file_sha256"], "problems": r.get("problems", []),
                "failure_match": r.get("failure_match"), "failure_match_reason": r.get("failure_match_reason"),
                "failure_type": o.get("failure_type"), "failure_message": clip(o.get("failure_message"), 700),
                "failure_location": o.get("failure_location"), "failing_line": o.get("failing_line"),
                "production_frames": o.get("production_frames") or [],
                "junit": [base + p for p in ev.get("junit", [])],
                "stdout": base + ev["stdout"] if ev.get("stdout") else None,
                "stderr": base + ev["stderr"] if ev.get("stderr") else None,
                "side_json": base + ev["side_json"] if ev.get("side_json") else None,
                "dir": base + ev["dir"] + "/" if ev.get("dir") else None,
                "imported_files": im.get("files") or {},
            })
        origin_markers = ("imported", "which package")
        module_mismatch = any(any(m in p for m in origin_markers) for r in runs for p in r["problems"])
        test_shas = sorted({r["test_file_sha256"] for r in runs})
        overlay = (at.get("overlays") or [{}])[0]
        attempts.append({
            "number": at["attempt"], "test": at["name"], "classname": at.get("classname"), "selector": at["selector"],
            "test_file": at["test_file"], "test_file_sha256": at["test_file_sha256"],
            "selected_by": at.get("selected_by"), "selection_reason": at.get("selection_reason"),
            "guided": at.get("guided"), "overlay_reason": overlay.get("reason"),
            "test_source": method_from_diff(overlay.get("diff", ""), at["name"].split("[")[0]),
            "verdict": a["decision"]["verdict"], "reasons": a["decision"]["reasons"],
            "proves": a["decision"].get("proves", []), "does_not_prove": a["decision"].get("does_not_prove", []),
            "next_action": a["decision"].get("next_action"), "headline": a.get("headline"),
            "observed": a.get("observed"), "overlap": a.get("overlap"), "consistent": a.get("consistent"),
            "identity": {"same_test_file_on_every_run": len(test_shas) == 1, "test_file_sha256": test_shas,
                         "modules_checked": bool(runs and runs[0]["imported_files"]),
                         "module_mismatch": module_mismatch,
                         "problems": [p for r in runs for p in r["problems"]]},
            "sie": a.get("sie"), "runs": runs,
        })
    rankings = []
    rk_path = d / "rankings.json"
    for rk in (load(rk_path) if rk_path.exists() else []):
        usage = rk.get("usage") or {}
        rankings.append({
            "strategy": rk["strategy"], "model": rk["model"], "candidate_count": rk["candidate_count"],
            "latency_ms": rk.get("latency_ms"), "request_id": rk.get("request_id"),
            "input_tokens": usage.get("input_tokens"), "credits": usage.get("credits_charged"),
            "server_timing": usage.get("server_timing") or {},
            "top": [{"rank": e["rank"] + 1, "id": e["candidate_id"], "test": short_test(e["candidate_id"]),
                     "score": e["score"]} for e in rk["entries"][:10]],
        })
    approvals = [{"by": x.get("approved_by"), "at": x.get("approved_at"), "channel": x.get("channel"),
                  "digest": x.get("scope_digest")} for x in rep.get("approvals") or []]
    claim = plan.get("claim") or {}
    labels = load(ROOT / "benchmarks/labels.json").get(reg.get("query_id"), {})
    return {
        "run_id": run_id, "query_id": reg.get("query_id"),
        "labels": {"acceptable": labels.get("acceptable", []), "controls": labels.get("controls", []),
                   "source": "benchmarks/labels.json"}, "created_at": plan.get("created_at"), "repository": plan.get("repository"),
        "repository_url": plan.get("repository_url"), "baseline": plan.get("baseline"),
        "candidate": plan.get("candidate"), "image": plan.get("image"), "limits": plan.get("limits"),
        "repeats": plan.get("repeats"), "permitted_operations": plan.get("permitted_operations", []),
        "notes": plan.get("notes", []), "primary_strategy": plan.get("primary_strategy"),
        "pool_size": rep.get("pool_size"), "verdict": rep["final_verdict"], "headline": rep["headline"],
        "mode": reg.get("mode"), "strategy": reg.get("strategy"), "purpose": reg.get("purpose"),
        "claim": {k: claim.get(k) for k in ("source_url", "issue_title", "reported_symptom", "triggering_input",
                                             "expected_behavior", "affected_component", "observable_assertion",
                                             "out_of_scope")} | {"expected_failure": claim.get("expected_failure")},
        "attempts": attempts, "rankings": rankings, "approvals": approvals,
        "audit": [json.loads(x) for x in (d / "audit.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()][:40],
        "links": {"report": base + "report.html", "report_md": blob_url(base + "report.md", None),
                  "folder": base, "plan": base + "plan.json", "rankings": base + "rankings.json",
                  "pool": base + "pool.json", "claim": base + "claim.json", "audit": base + "audit.jsonl",
                  "events": base + "events.jsonl", "approvals": base + "approvals.json"},
    }


def v1_brief(run_id: str, registry: dict) -> dict:
    full = v1_run(run_id, registry)
    a = full["attempts"][0] if full["attempts"] else {}
    return {k: full[k] for k in ("run_id", "created_at", "verdict", "headline", "mode", "strategy", "purpose",
                                  "baseline", "candidate", "links")} | {
        "test": a.get("test"), "selected_by": a.get("selected_by"), "selection_reason": a.get("selection_reason"),
        "attempt_verdicts": [x["verdict"] for x in full["attempts"]],
        "tests": [x["test"] for x in full["attempts"]],
        "sie": next(({"credits": r["credits"], "latency_ms": r["latency_ms"], "request_id": r["request_id"],
                      "input_tokens": r["input_tokens"], "model": r["model"]}
                     for r in full["rankings"] if r["strategy"] == "sie" and full["primary_strategy"] == "sie"), None)}


# ---------------------------------------------------------------------------------------- test replays (workspace)
def run_role(reg: dict) -> str:
    """How a recorded V1 run is labelled on the site, read from its registry entry in benchmarks/runs.json."""
    if reg.get("role") == "post-freeze":
        return "post_freeze"
    if (reg.get("purpose") or "").startswith("holdout"):
        return "holdout"
    return "guided" if reg.get("mode") == "guided" else "blind"


def _selection(rankings: list[dict], attempt: dict, earlier: set[str]) -> dict:
    """Where the attempt's test stood in the ranking that chose it. A retry is chosen from a ranking recorded with the
    earlier attempts' tests excluded, so the ranking is matched on its strategy and its exclusions."""
    by = (attempt.get("selected_by") or "").split(" ")[0]
    for rk in rankings:
        if rk["strategy"] != by or set(rk.get("excluded") or []) != earlier:
            continue
        entry = next((e for e in rk["entries"] if e["candidate_id"] == attempt["candidate_id"]), None)
        if entry:
            return {"strategy": by, "model": rk["model"], "rank": entry["rank"] + 1, "candidates": rk["candidate_count"],
                    "score": entry["score"], "excluded": len(rk.get("excluded") or [])}
    return {"strategy": by or None, "model": None, "rank": None, "candidates": None, "score": None, "excluded": None}


CHECKED_TEXT = re.compile(r'a string containing "([^"]+)"')


def replay_run(run_id: str, registry: dict) -> dict:
    """One recorded V1 run, reduced to what the test replay pages show. Every value is read from the run's files."""
    d = ROOT / "evidence" / run_id
    full, reg = v1_run(run_id, registry), registry.get(run_id, {})
    rep, plan = load(d / "report.json"), load(d / "plan.json")
    rankings = load(d / "rankings.json") if (d / "rankings.json").exists() else []
    pool = {c["id"]: c for c in load(d / "pool.json")["candidates"]} if (d / "pool.json").exists() else {}
    for rk in rankings:
        if not rk.get("excluded") and rk["candidate_count"] != plan["candidate_count"]:
            raise SystemExit(f"evidence/{run_id}: the {rk['strategy']} ranking holds {rk['candidate_count']} candidates "
                             f"but the plan records {plan['candidate_count']}")
    approvals = [{"by": x.get("approved_by"), "at": x.get("approved_at"), "channel": x.get("channel"),
                  "note": x.get("note") or None} for x in rep.get("approvals") or []]
    attempts, earlier = [], set()
    for raw, a in zip(rep["attempts"], full["attempts"], strict=True):
        at = raw["attempt"]
        cand = pool.get(at["candidate_id"], {})
        assertions = cand.get("assertions") or []
        sizes = [int(n) for x in assertions for n in re.findall(r"hasSize\((\d+)\)", x)]
        base = [r for r in a["runs"] if r["side"] == "baseline"]
        fix = [r for r in a["runs"] if r["side"] == "candidate"]
        first_fail = next((r for r in base if r["status"] == "failed"), None)
        checked = sorted({m for r in base for m in CHECKED_TEXT.findall(r.get("failure_message") or "")})
        attempts.append({
            "number": a["number"], "test": a["test"], "test_id": at["candidate_id"], "classname": a["classname"],
            "selected_by": a["selected_by"], "selection_reason": a["selection_reason"], "guided": a["guided"],
            "selection": _selection(rankings, at, earlier), "assertions": [clip(x, 240) for x in assertions],
            "rows": sizes[0] if sizes else None, "checked": checked,
            "verdict": a["verdict"], "reasons": a["reasons"], "proves": a["proves"], "does_not_prove": a["does_not_prove"],
            "observed": a["observed"], "next_action": a["next_action"],
            "baseline": [r["status"] for r in base], "candidate": [r["status"] for r in fix],
            "baseline_exit": [r["exit_code"] for r in base], "candidate_exit": [r["exit_code"] for r in fix],
            "red_to_green": bool(base and fix) and all(r["status"] == "failed" for r in base)
            and all(r["status"] == "passed" for r in fix),
            "failure": {"type": first_fail["failure_type"], "location": first_fail["failure_location"],
                        "line": first_fail["failing_line"], "message": first_fail["failure_message"],
                        "matches_claim": first_fail["failure_match"]} if first_fail else None,
            "approval": approvals[len(attempts)] if len(approvals) == len(rep["attempts"]) else None,
            "test_source": a["test_source"],
        })
        earlier.add(at["candidate_id"])
    return {"run_id": run_id, "role": run_role(reg), "mode": reg.get("mode"), "strategy": reg.get("strategy"),
            "purpose": reg.get("purpose"), "registry_role": reg.get("role"), "query_id": reg.get("query_id"),
            "created_at": full["created_at"], "verdict": full["verdict"], "headline": full["headline"],
            "primary_strategy": full["primary_strategy"], "candidates": plan["candidate_count"],
            "notes": full["notes"], "repeats": full["repeats"], "baseline": full["baseline"],
            "candidate": full["candidate"], "repository_url": full["repository_url"], "approvals": approvals,
            "attempts": attempts, "links": {k: full["links"][k] for k in ("report", "folder", "plan", "rankings", "pool")}}


# The test replays the workspace lists. The first run of each is the one its card summarises; later runs are shown
# beside it as separate records (a retry, or a reproduction after a frozen holdout), never merged into it.
REPLAYS = [
    ("kestra-231", ["kestra-231-blind-sie-20261204T111441Z-096b44"]),
    ("kestra-208", ["kestra-208-blind-sie-20261204T111447Z-483061", "kestra-208-guided-20261204T095727Z-efef6a"]),
    ("humanize-479", ["humanize-479-holdout-bm25-20261204T104059Z-869338",
                      "humanize-479-postfreeze-sie-20261204T111453Z-2b17f1"]),
]
REPO_NAMES = {"kestra-io/plugin-mongodb": "Kestra MongoDB", "python-humanize/humanize": "Humanize", "pallets/click": "Click"}


def replays(registry: dict) -> dict:
    out = []
    for key, run_ids in REPLAYS:
        runs = [replay_run(r, registry) for r in run_ids]
        main = runs[0]
        rep = load(ROOT / "evidence" / main["run_id"] / "report.json")
        claim, repo = rep["plan"]["claim"], rep["plan"]["repository"]
        number = int(re.match(r"[a-z]+-(\d+)/", main["query_id"]).group(1))
        same_claim = [r for r in registry.values() if r.get("query_id") == main["query_id"] and r["run_id"] not in run_ids]
        detail = next((k for k, rid in V1_FEATURED.items() if rid == main["run_id"]), None)
        out.append({
            "key": key, "number": number, "repository": repo, "label": f"{REPO_NAMES.get(repo, repo)} #{number}",
            "claim": {k: claim.get(k) for k in ("source_url", "issue_title", "reported_symptom", "triggering_input",
                                                 "expected_behavior", "affected_component", "observable_assertion",
                                                 "out_of_scope")},
            "verdict": main["verdict"], "red_to_green": main["attempts"][-1]["red_to_green"], "runs": runs,
            "others": [v1_brief(r["run_id"], registry) | {"role": run_role(r)} for r in same_claim],
            "full_view": f"#investigations/{detail}/decisions" if detail else None,
        })
    return {"items": out, "count": len(out), "red_to_green": sum(1 for r in out if r["red_to_green"]),
            "verified": sum(1 for r in out if r["verdict"] == "VERIFIED")}


# ------------------------------------------------------------------------------------------------- V2 investigations
def _recording(case_dir: Path, name: str | None):
    if not name:
        return None
    p = case_dir / "sie" / name
    return load(p) if p.exists() else None


def _call_output(call: dict, rec: dict | None, titles: dict[str, str]) -> dict | None:
    if not rec:
        return None
    resp = rec.get("response") or {}
    cap = call["capability"]
    if cap == "rerank":
        return {"kind": "scores", "items": [
            {"id": s["item_id"], "score": s["score"], "rank": s["rank"] + 1,
             "label": titles.get(str(s["item_id"]))} for s in resp.get("scores", [])]}
    if cap == "dense_embedding":
        items = resp.get("items", [])
        dims = (items[0].get("dense") or {}).get("dims") if items else None
        return {"kind": "vectors", "count": len(items), "dims": dims}
    if cap in ("structured_extraction", "classification"):
        return {"kind": "data", "items": [it.get("data") for it in resp.get("items", [])]}
    if cap == "model_listing":
        return {"kind": "models", "count": len(resp.get("data", []))}
    return None


def v2_case(key: str, slug: str, perspective: str = "after_merge") -> dict:
    case = ROOT / "evidence" / "v2" / slug
    d = case / perspective
    base = f"evidence/v2/{slug}/{perspective}/"
    inv, out = load(d / "investigation.json"), load(d / "outcomes.json")
    plan = load(d / "plan.json") if (d / "plan.json").exists() else {}
    pr = inv["pr"]
    titles = {str(c["number"]): c.get("title") for c in inv["discovery"].get("candidates", [])}
    titles.update({str(r["number"]): r.get("title") for r in inv["related"]})
    selected = set(inv["selected"])
    related = [{
        "number": r["number"], "title": r.get("title"), "url": r.get("url"), "state": r.get("state"),
        "created_at": r.get("created_at"), "after_merge": r.get("after_merge"), "explicit": r.get("explicit"),
        "relationships": r.get("relationships", []), "evidence": r.get("evidence", []),
        "reproduction_info": r.get("reproduction_info"), "scores": r.get("scores", {}), "ranks": r.get("ranks", {}),
        "reported_symptom": clip(r.get("reported_symptom"), 600), "closed_at": r.get("closed_at"),
        "investigated": r["number"] in selected} for r in inv["related"]]
    scenarios = {}
    for s in inv["scenarios"]:
        def facts(field, s=s):
            return [{"value": f.get("value"), "basis": f.get("basis"), "quote": clip(f.get("quote"), 400),
                     "source_url": f.get("source_url"), "field": f.get("field")} for f in s.get(field, [])]
        scenarios[s["id"]] = {"id": s["id"], "title": s.get("title"), "sources": s.get("sources", []),
                              "configuration": facts("configuration"), "actions": facts("actions"),
                              "observed": facts("observed"), "expected": facts("expected"),
                              "reported_versions": facts("reported_versions"), "component": facts("component"),
                              "trigger": facts("trigger"), "questions": s.get("questions", []),
                              "role": (s.get("extraction") or {}).get("role"),
                              "origin": (s.get("extraction") or {}).get("origin"),
                              "code": clip(((s.get("extraction") or {}).get("option") or {}).get("code"), 400),
                              "missing": s.get("missing", [])}
    experiments = [{"id": e["id"], "scenario_id": e["scenario_id"], "role": e["role"], "template": e["template"],
                    "params": e["params"], "varies": e.get("varies"), "rationale": e.get("rationale"),
                    "symptom": e.get("symptom"), "expected": e.get("expected"), "derived_from": e.get("derived_from")}
                   for e in inv["experiments"]]
    outcomes = [{"scenario_id": o["scenario_id"], "experiment_id": o["experiment_id"], "outcome": o["outcome"],
                 "reasons": o.get("reasons", []), "changed_by_pr": bool(o.get("changed_by_pr")),
                 "versions": [{"version": v["version"], "sha": v["sha"], "status": v["status"],
                               "observed": v.get("observed", []), "executions": v.get("executions"),
                               "evidence": [p + "/" for p in v.get("evidence", [])]}
                              for v in o.get("versions", [])]}
                for o in out["outcomes"]]
    drafts = {}
    for p in sorted((d / "drafts").glob("issue-*.md")):
        text = p.read_text(encoding="utf-8")
        text = re.sub(r"^<!--.*?-->\s*", "", text, flags=re.S)
        drafts[p.stem.split("-", 1)[1]] = {"text": text.strip(), "path": base + "drafts/" + p.name,
                                            "github": blob_url(base + "drafts/" + p.name, None)}
    recs = [{"issue": r.get("issue"), "action": r["action"], "reasons": r.get("reasons", []),
             "scenario_ids": r.get("scenario_ids", []), "draft": str(r.get("issue")) in drafts}
            for r in out["recommendations"]]
    calls = []
    for c in inv["sie"]["calls"]:
        rec = _recording(case, c.get("recording"))
        calls.append({k: c.get(k) for k in ("call_id", "stage", "capability", "model", "endpoint", "mode", "status",
                                            "input_items", "input_chars", "output_items", "input_tokens", "credits",
                                            "estimated_credits", "latency_ms", "request_id", "recorded_at",
                                            "purpose", "influence", "error", "attempts", "waited_s")} | {
            "recording": f"evidence/v2/{slug}/sie/{c['recording']}" if rec else None,
            "server_timing": {k: v for k, v in ((rec or {}).get("headers") or {}).items() if "time" in k.lower()},
            "output": _call_output(c, rec, titles)})
    versions = [{"label": v["label"], "sha": v["sha"], "kind": v.get("kind"), "date": v.get("date"),
                 "contains_fix": v.get("contains_fix"), "ref": v.get("ref")} for v in inv["versions"]]
    approvals = [{"by": x.get("approved_by"), "at": x.get("approved_at"), "channel": x.get("channel"),
                  "digest": x.get("scope_digest")} for x in load(d / "approvals.json")] \
        if (d / "approvals.json").exists() else []
    perspectives = sorted(p.name for p in case.iterdir() if (p / "report.html").exists())
    coverage, regenerated, decision = v2_coverage(d, base, inv, out, plan)
    runs = [(rel(p.parent) + "/", load(p)) for p in sorted((d / "executions").glob("*/run-*/run.json"))]
    result = {
        "key": key, "slug": slug, "perspective": perspective, "created_at": inv.get("created_at"),
        "repository": inv["repository"], "repository_url": plan.get("repository_url"),
        "pr": {k: pr.get(k) for k in ("number", "title", "author", "created_at", "merged_at", "merge_sha", "base_sha")}
        | {"url": inv["pr_url"], "files": pr.get("files", [])},
        "discovery": {"strategy": inv["discovery"].get("strategy"),
                      "candidates": len(inv["discovery"].get("candidates", [])),
                      "queries": inv["discovery"].get("queries", [])},
        "related": related, "selected": inv["selected"], "scenarios": scenarios, "experiments": experiments,
        "not_executed": {k: v for k, v in (inv.get("not_executed") or {}).items()},
        "outcomes": outcomes, "contrasts": out.get("contrasts", []), "backport": out.get("backport", []),
        "contrast_runs": contrast_results(inv, runs),
        "experiments_per_run": sorted({len({o.get("experiment_id") for o in r.get("observations", [])}) for _, r in runs}),
        "recommendations": recs, "drafts": drafts, "versions": versions, "runs": out.get("runs"),
        "executed": out.get("executed"), "sie_summary": inv["sie"]["summary"], "sie_calls": calls,
        "approvals": approvals, "coverage": coverage, "regenerated": regenerated, "decision": decision,
        "focus": focus_issue(d, base, inv, coverage),
        "plan": {k: plan.get(k) for k in ("image", "limits", "repeats", "max_repeats", "time_budget_s",
                                          "max_executions", "test_file_sha256", "operations", "notes")},
        "counts": {"related": len(inv["related"]), "investigated": len(inv["selected"]),
                   "scenarios": len(inv["scenarios"]), "experiments": len(inv["experiments"]),
                   "runs": out.get("runs"), "versions": len(inv["versions"]),
                   "recommendations": len(out["recommendations"]), "sie_calls": len(inv["sie"]["calls"])},
        "perspectives": {p: f"evidence/v2/{slug}/{p}/report.html" for p in perspectives},
        "links": {k: v for k, v in {
            "report": base + "report.html", "report_md": blob_url(base + "report.md", None), "folder": base,
            "investigation": base + "investigation.json", "outcomes": base + "outcomes.json",
            "plan": base + "plan.json", "audit": base + "audit.jsonl", "approvals": base + "approvals.json",
            "tests": base + "test_rr_scenarios.py", "executions": base + "executions/",
            "github_snapshots": f"evidence/v2/{slug}/github/", "sie_recordings": f"evidence/v2/{slug}/sie/"}.items()
            if v.startswith("https:") or (ROOT / v.rstrip("/")).exists()},
    }
    result["briefs"] = issue_briefs(case, result)
    return result


# --------------------------------------------------------------------------- generated, evidence-backed case briefs
# The tone of each decision status (rr.decision/1). The dashboard colours a status only through this table.
STATUS_TONE = {"verified_resolution": "ok", "resolved_before_pr": "ok",
               "partial_execution": "warn", "needs_clarification": "warn", "insufficient_information": "warn",
               "partial_resolution": "bad", "mixed_evidence": "bad", "intermittent": "bad", "still_reproducible": "bad",
               "control_not_preserved": "bad",
               "not_executed": "muted", "insufficient_evidence": "muted", "not_executable": "muted",
               "not_reproduced": "info"}
if set(STATUS_TONE) != set(DECISION.STATUS):
    raise SystemExit(f"STATUS_TONE does not cover the decision statuses: {sorted(set(DECISION.STATUS) ^ set(STATUS_TONE))}")
TRANSCRIPT = re.compile(r"^\$ (.+)$", re.M)
DUPLICATE = re.compile(r"\bduplicate of #(\d+)", re.I)


def snapshot_index(case: Path) -> dict[str, tuple[str, object]]:
    """The saved read-only GitHub responses of one investigation, by request URL."""
    out = {}
    for p in sorted((case / "github").glob("*.json")):
        s = load(p)
        if isinstance(s, dict) and s.get("url"):
            out[s["url"]] = (rel(p), s.get("data"))
    return out


def _input_text(e: dict | None) -> str:
    """How an experiment invoked the code, in words, from its typed parameters."""
    if not e:
        return "no experiment"
    p = e.get("params") or {}
    if e.get("template") == "click_option":
        decls = p.get("decls") or []
        opt = next((d.split("/")[0] for d in decls if str(d).startswith("--")), decls[0] if decls else "the option")
        argv = p.get("argv") or []
        if not argv:
            return f"leaving `{opt}` out"
        if argv == [opt]:
            return f"passing `{opt}` with no value" if (p.get("kwargs") or {}).get("is_flag") is False else f"passing `{opt}`"
        return f"running with `{' '.join(argv)}`"
    if e.get("template") == "python_call":
        def lit(a):
            if isinstance(a, dict) and len(a) == 1:
                (k, v), = a.items()
                return f"{k}('{v}')" if k == "float" else f"{k}({v!r})"
            return repr(a)
        args = [lit(a) for a in p.get("args") or []] + [f"{k}={lit(v)}" for k, v in (p.get("kwargs") or {}).items()]
        return f"calling `{p.get('module')}.{p.get('function')}({', '.join(args)})`"
    return f"the `{e.get('template')}` template"


def _origin(sc: dict, issue_url: str, comments: list, comments_src: str | None) -> dict:
    """Where a scenario's configuration came from: the report body, a comment, or a file a comment links to. Read
    from the configuration fact's source URL and the saved comments, never from the scenario's origin flag alone."""
    cfg = next(iter(sc.get("configuration") or []), {})
    src = cfg.get("source_url") or (sc.get("sources") or [issue_url])[0]
    if src == issue_url or not src:
        return {"kind": "report", "label": "the report body", "url": issue_url, "quote": cfg.get("quote")}
    for cm in comments:
        if src in (cm.get("body") or "") or str(cm.get("html_url")) == src:
            who, when_ = (cm.get("user") or {}).get("login"), str(cm.get("created_at") or "")[:10]
            if str(cm.get("html_url")) == src:
                return {"kind": "comment", "label": f"a comment by {who} on {when_}", "url": src, "quote": cfg.get("quote"),
                        "via": comments_src}
            path = re.sub(r"^https://github\.com/[^/]+/[^/]+/blob/[0-9a-f]+/", "", src)
            return {"kind": "linked_file", "label": f"`{path}`, linked from a comment by {who} on {when_}",
                    "url": src, "via_url": cm.get("html_url"), "via": comments_src, "quote": cfg.get("quote")}
    return {"kind": "linked_file", "label": "a linked file", "url": src, "quote": cfg.get("quote")}


def issue_briefs(case: Path, c: dict) -> dict:
    """The parts of each issue's generated description that the rest of the site data does not already hold: where
    each scenario's input came from (report body, comment, or a file a comment links to, read from the saved
    comments), the report's own command lines, how each check invoked the code, the duplicate chain and which
    versions the report names. The page joins these with the decision record and the recorded outcomes; nothing is
    written by hand, and what is missing is shown as missing."""
    snaps = snapshot_index(case)
    api = "https://api.github.com/repos/" + c["repository"]
    exps = {e["id"]: e for e in c["experiments"]}
    outs = {o["experiment_id"]: o for o in c["outcomes"]}
    selected = {i["number"] for i in c["decision"]["issues"]}
    briefs = {}
    for d in c["decision"]["issues"]:
        n = d["number"]
        body_src, body = snaps.get(f"{api}/issues/{n}", (None, None))
        com_src, comments = snaps.get(f"{api}/issues/{n}/comments?page=1&per_page=100", (None, []))
        comments = comments if isinstance(comments, list) else []
        sources: dict[tuple, dict] = {}
        named: list[str] = []
        for sid in dict.fromkeys(s["scenario_id"] for s in d["scenarios"]):
            sc = c["scenarios"].get(sid)
            if not sc:
                continue
            org = _origin(sc, d["url"], comments, com_src)
            key = (org["kind"], org["label"], org["url"])
            sources.setdefault(key, {k: org.get(k) for k in ("kind", "label", "url", "via_url")} | {"scenarios": []})
            sources[key]["scenarios"].append(sid)
            named += [str(f["value"]) for f in sc.get("reported_versions") or [] if str(f["value"]) not in named]
        checks = []
        for s in d["scenarios"]:
            e = exps.get(s.get("experiment_id") or "")
            if e:
                checks.append({"experiment_id": e["id"], "role": s["role"], "input": _input_text(e), "state": s["state"],
                               "changed_by_pr": bool((outs.get(e["id"]) or {}).get("changed_by_pr"))})
        text = (body or {}).get("body") if isinstance(body, dict) else None
        dup = None
        for cm in comments:
            m = DUPLICATE.search(cm.get("body") or "")
            if m:
                target = int(m.group(1))
                t_src, t_body = snaps.get(f"{api}/issues/{target}", (None, None))
                t_body = t_body if isinstance(t_body, dict) else {}
                dup = {"of": target, "by": (cm.get("user") or {}).get("login"), "at": cm.get("created_at"),
                       "comment": clip((cm.get("body") or "").strip(), 200), "source": com_src, "selected": target in selected,
                       "target": {"state": t_body.get("state"), "closed_at": t_body.get("closed_at"),
                                  "title": t_body.get("title"), "source": t_src}}
                break
        ran = [ch for ch in checks if (outs.get(ch["experiment_id"]) or {}).get("versions")]
        prim = next((ch for ch in ran if ch["role"] == "scenario"), None)
        ctl = next((ch for ch in ran if ch["role"] == "control" and ch["changed_by_pr"]), None) or \
            next((ch for ch in ran if ch["role"] == "control"), None)
        briefs[str(n)] = {
            "number": n, "sources": list(sources.values()), "named_versions": named,
            "transcripts": list(dict.fromkeys(TRANSCRIPT.findall(text or "")))[:6], "report_source": body_src,
            "checks": checks, "duplicate": dup,
            "timeline": {"primary": prim and prim["experiment_id"], "control": ctl and ctl["experiment_id"]} if ran else None,
        }
    # the other side of each duplicate chain: which selected reports were closed as a duplicate of this one
    for b in briefs.values():
        b["duplicates"] = [x["number"] for x in briefs.values() if (x["duplicate"] or {}).get("of") == b["number"]]
    return briefs


def observed_text(o: dict) -> str:
    """One recorded observation in words, exactly as investigate/outcomes.observed_text writes it (that module needs
    pydantic, which the build does not install; tests/test_site.py compares the two)."""
    if o.get("exception") == "NoValueRecorded" and o.get("exit_code") not in (None, 0):
        last = next((line.strip() for line in reversed((o.get("output") or "").splitlines()) if line.strip()), "")
        return f"exited {o['exit_code']} before receiving a value" + (f": {last[:120]}" if last else "")
    if o.get("exception"):
        return f"raised {o['exception']}" + (f": {o['message'][:120]}" if o.get("message") else "")
    if o.get("returned") is not None:
        return f"returned {o['returned']} ({o.get('returned_type')})"
    return o.get("note") or o.get("classification") or ""


def contrast_results(inv: dict, runs: list[tuple[str, dict]]) -> list[dict]:
    """Per-version results of the contrast experiments. outcomes.json keeps only a one-line finding for them, so the
    rows are rebuilt from the recorded run.json files the way investigate/outcomes.version_results builds them."""
    out = []
    for e in inv.get("experiments", []):
        if e.get("role") != "contrast":
            continue
        versions = []
        for v in inv.get("versions", []):
            mine = [(path, r) for path, r in runs if r.get("version") == v["label"]]
            obs = [o for _, r in mine for o in r.get("observations", []) if o.get("experiment_id") == e["id"]]
            valid = [o for o in obs if o.get("classification") != "invalid"]
            kinds = {o.get("classification") for o in valid}
            if not mine:
                status = "NOT_RUN"
            elif not valid:
                status = "INCONCLUSIVE"
            elif kinds == {"incompatible"}:
                status = "INCOMPATIBLE"
            elif len(kinds) > 1:
                status = "INTERMITTENT"
            else:
                status = {"symptom": "REPRODUCED", "expected": "EXPECTED", "other": "OTHER"}.get(kinds.pop(), "INCONCLUSIVE")
            versions.append({"version": v["label"], "sha": v["sha"], "status": status,
                             "observed": sorted({observed_text(o) for o in valid})[:4], "executions": len(obs),
                             "evidence": sorted({path for path, _ in mine})})
        out.append({"experiment_id": e["id"], "derived_from": e.get("derived_from"), "varies": e.get("varies"),
                    "versions": versions})
    return out


INVOCATION_LABELS = {"scenario": "Original check", "control": "Control"}


def _last_line(o: dict) -> str:
    return next((x.strip() for x in reversed((o.get("output") or "").splitlines()) if x.strip()), "")


def _result_text(o: dict) -> str:
    """One recorded result in a few words: the returned value and exit code, or the exit code and the last output line."""
    if o.get("returned") is not None:
        return f"{o['returned']}, exit {o.get('exit_code')}"
    if o.get("exit_code") not in (None, 0):
        return f"exit {o['exit_code']}" + (f": {_last_line(o)}" if _last_line(o) else "")
    return observed_text(o)


def _short_text(o: dict) -> str:
    if o.get("returned") is not None:
        return f"{o['returned']}, exit {o.get('exit_code')}"
    return f"exit {o['exit_code']}" if o.get("exit_code") not in (None, 0) else observed_text(o)


def focus_issue(d: Path, base: str, inv: dict, coverage: dict) -> dict | None:
    """The report whose control changed behaviour at the merge, with the original check beside that control.

    Both invocations are rebuilt from the recorded run.json files: the call, then for every version the exit codes and
    output the container recorded. The one-line summaries are written here from those values, never by hand."""
    issue = next((i for i in coverage["issues"] if i.get("controls_changed")), None)
    if not issue:
        return None
    exps = {e["id"]: e for e in inv["experiments"]}
    control = exps[issue["controls_changed"][0]["experiment_id"]]
    original = exps.get(control.get("derived_from") or "")
    if not original:
        return None
    runs = [(p, load(p)) for p in sorted((d / "executions").glob("*/run-*/run.json"))]
    versions = inv["versions"]
    before = next(v for v in versions if v.get("kind") == "pre_fix")
    after = next(v for v in versions if v.get("kind") == "fix")

    def invocation(e: dict) -> dict:
        p = e["params"]
        opt = next((x for x in p.get("decls", []) if x.startswith("--")), (p.get("decls") or [""])[0])
        argv = p.get("argv") or []
        results = []
        for v in versions:
            obs = [(path, o) for path, r in runs if r["version"] == v["label"]
                   for o in r["observations"] if o["experiment_id"] == e["id"]]
            results.append({"version": v["label"], "kind": v.get("kind"), "sha": v["sha"],
                            "contains_fix": v.get("contains_fix"), "runs": len(obs),
                            "exit_codes": sorted({o.get("exit_code") for _, o in obs}, key=str),
                            "returned": sorted({o["returned"] for _, o in obs if o.get("returned") is not None}),
                            "output": sorted({_last_line(o) for _, o in obs if _last_line(o)}),
                            "result": " / ".join(sorted({_result_text(o) for _, o in obs})),
                            "short": " / ".join(sorted({_short_text(o) for _, o in obs})),
                            "observed": sorted({observed_text(o) for _, o in obs}),
                            "evidence": sorted({rel(path.parent) + "/" for path, _ in obs})})
        at = {r["version"]: r for r in results}
        b, a = at[before["label"]], at[after["label"]]
        same = len({r["result"] for r in results}) == 1 and all(r["runs"] for r in results)
        with_fix = [r for r in results if r["contains_fix"]]
        if same:
            summary = f"{results[0]['short']} on all {len(results)} versions"
        else:
            later = "from the merge on" if all(r["short"] == a["short"] for r in with_fix) else "after the merge"
            summary = f"{b['short']} before the merge, {a['short']} {later}"
        # versions without the fix that still differ from the value before the merge (an older release, for example)
        others = [] if same else [{"version": r["version"], "result": r["result"]} for r in results
                                  if r["contains_fix"] is False and r["short"] != b["short"]]
        kwargs = ", ".join(f"{k}={v!r}" for k, v in (p.get("kwargs") or {}).items())
        return {"experiment_id": e["id"], "role": e["role"], "label": INVOCATION_LABELS.get(e["role"], e["role"]),
                "option": opt, "argv": argv, "command": f"CliRunner().invoke(cli, {argv!r})",
                "input": f"{opt} omitted" if not argv else " ".join(argv) + (" with no value" if argv[-1] == opt else ""),
                "definition": f"@click.option({', '.join(repr(x) for x in p.get('decls', []))}{', ' + kwargs if kwargs else ''})",
                "rationale": e.get("rationale"), "same_on_every_version": same, "summary": summary,
                "differs_without_fix": others, "before": b, "after": a, "results": results}

    return {"number": issue["number"], "title": issue.get("title"), "url": issue.get("url"), "action": issue.get("action"),
            "finding": issue["controls_changed"][0]["finding"],
            "before_version": {"label": before["label"], "sha": before["sha"]},
            "after_version": {"label": after["label"], "sha": after["sha"]},
            "invocations": [invocation(original), invocation(control)],
            "tests": base + "test_rr_scenarios.py", "executions": base + "executions/"}


SIE_STORY = "benchmarks/v2/sie_story.json"
SIE_STORY_SCHEMA = "regression-replay/sie-story/1"
STORY_STEP_FIELDS = ("id", "step", "model", "endpoint", "pool", "rank", "raw_score", "score_kind", "included", "rule",
                     "source")
STORY_OUTCOME_FIELDS = ("state_at_recording", "opened_at", "closed_at", "closed_by_reporter", "closing_comment",
                        "conclusion", "action", "draft_path", "draft_posted", "scenario_outcome", "control_outcome")


def committed(path: str, tracked: set[str] | None) -> bool:
    """A generated input the site may use: it exists and, in a Git checkout, is committed."""
    return (ROOT / path).exists() and (tracked is None or path in tracked)


def code_link(ref: str | None, commit: str | None) -> str | None:
    """A ``path#L123`` reference into the repository, as a GitHub link at the build commit."""
    if not ref:
        return None
    path, _, line = ref.partition("#")
    return blob_url(path, commit) + (f"#{line}" if line else "")


def sie_story(tracked: set[str] | None, commit: str | None, focus: dict | None) -> dict | None:
    """benchmarks/v2/sie_story.json, the reasoning behind the focus report, when it is committed. Absent: None.
    Its recorded invocations must agree with the run.json files the side-by-side view is built from."""
    if not committed(SIE_STORY, tracked):
        return None
    s = load(ROOT / SIE_STORY)
    if s.get("schema") != SIE_STORY_SCHEMA:
        raise SystemExit(f"{SIE_STORY}: expected schema {SIE_STORY_SCHEMA!r}, found {s.get('schema')!r}")
    if focus and s.get("issue") not in (None, focus["number"]):
        raise SystemExit(f"{SIE_STORY} describes #{s.get('issue')}, but the focus report is #{focus['number']}")
    mine = {i["experiment_id"]: i for i in (focus or {}).get("invocations", [])}
    for inv in s.get("invocations") or []:
        ref = mine.get(inv.get("experiment_id"))
        if not ref:
            continue
        got = [(r["version"], r["exit_code"], r["runs"]) for r in inv.get("results") or []]
        want = [(r["version"], r["exit_codes"][0] if len(r["exit_codes"]) == 1 else r["exit_codes"], r["runs"])
                for r in ref["results"]]
        if got != want:
            raise SystemExit(f"{SIE_STORY}: {inv['experiment_id']} disagrees with the recorded run.json files")
    retrieval, outcome = s.get("retrieval") or {}, s.get("outcome") or {}
    return {"schema": s["schema"], "path": SIE_STORY, "issue": s.get("issue"),
            "retrieval": {"steps": [{k: st.get(k) for k in STORY_STEP_FIELDS} | {"code": code_link(st.get("code"), commit)}
                                    for st in retrieval.get("steps") or []],
                          "note": retrieval.get("note")},
            "outcome": {k: outcome.get(k) for k in STORY_OUTCOME_FIELDS}
            | {"duplicate_of": (outcome.get("duplicate_of") or {}).get("issue")}}


RECHECK = "benchmarks/results/recheck.json"
RECHECK_SCHEMA = "regression-replay/recheck/1"
RECHECK_ATTEMPT_FIELDS = ("run_id", "attempt", "recorded_verdict", "recomputed_verdict", "changed", "reasons",
                          "missing_evidence", "next_action", "selected_test", "control", "acceptable_test", "evidence_path")


def recheck(tracked: set[str] | None, commit: str | None) -> dict | None:
    """benchmarks/results/recheck.json (python benchmarks/recheck.py), when it is committed. Absent: None.

    It re-decides every recorded V1 attempt with the current rules. The Kestra #231 diagnostic is a retrospective
    re-analysis of two recorded attempts against two claims; the cells and verdicts are copied, never recomputed."""
    if not committed(RECHECK, tracked):
        return None
    r = load(ROOT / RECHECK)
    if r.get("schema") != RECHECK_SCHEMA:
        raise SystemExit(f"{RECHECK}: expected schema {RECHECK_SCHEMA!r}, found {r.get('schema')!r}")
    attempts = []
    for a in r.get("attempts") or []:
        retro, v3 = a.get("retrospective_under_current_claim"), a.get("v3")
        attempts.append({k: a.get(k) for k in RECHECK_ATTEMPT_FIELDS}
                        | {"retrospective": {"claim": retro.get("claim"), "verdict": retro.get("verdict")} if retro else None,
                           "red_to_green_verdict": a.get("red_to_green_verdict"), "query_id": a.get("query_id"),
                           "v3": {"verdict": v3.get("verdict"), "reason": (v3.get("reasons") or [None])[0],
                                  "missing": (v3.get("missing_evidence") or [None])[0]} if v3 else None})
    matrix = None
    diag = (r.get("diagnostics") or {}).get("kestra-231")
    if diag:
        recordings = {}
        for side, rec in diag["recordings"].items():
            a = rec["assertion"]
            line = a["location"].rsplit(":", 1)[-1]
            recordings[side] = {
                "label": rec["label"], "run_id": rec["run_id"], "attempt": rec.get("attempt"),
                "selected_test": rec["selected_test"], "test": short_test(rec["selected_test"]),
                "evidence_path": rec["evidence_path"] + "/", "test_source": rec["test_source"],
                "source_url": blob_url(rec["test_source"], commit) + f"#L{line}", "location": a["location"],
                "statement": a["statement"], "message": a.get("message"), "bindings": a.get("bindings") or {},
                "inputs": a.get("inputs") or [], "parameter": a.get("parameter"),
                "baseline": [x["status"] for x in rec["runs"] if x["side"] == "baseline"],
                "candidate": [x["status"] for x in rec["runs"] if x["side"] == "candidate"],
                "provenance": rec.get("provenance") or []}
        claims = {side: {k: c.get(k) for k in ("label", "example", "path", "conditions", "observable",
                                               "observable_assertion")} for side, c in diag["claims"].items()}
        cells = [{k: c.get(k) for k in ("claim", "recording", "verdict", "required", "before_fix", "reasons",
                                        "missing_evidence", "next_action", "approved_claim")} for c in diag["cells"]]
        supports = {side: [c["recording"] for c in cells if c["claim"] == side and c["verdict"] == "VERIFIED"]
                    for side in claims}
        latest = {(c["claim"], c["recording"]): c["verdict"] for c in diag.get("cells_v3") or []}
        for c in cells:
            c["verdict_latest"] = latest.get((c["claim"], c["recording"]))
        matrix = {"title": diag.get("title"), "kind": diag["kind"], "before_fix_source": diag.get("before_fix_source"),
                  "order": [k for k in diag.get("order") or sorted(claims) if k in claims],
                  "claims": claims, "recordings": recordings, "cells": cells, "supports": supports}
    syn = (r.get("diagnostics") or {}).get("synthetic")
    synthetic = {"title": syn.get("title"), "kind": syn.get("kind"),
                 "cells": [{k: c.get(k) for k in ("claim", "recording", "verdict", "required")} for c in syn.get("cells") or []]} \
        if syn else None
    script = "benchmarks/recheck.py"
    return {"schema": r["schema"], "path": RECHECK, "synthetic": synthetic, "command": f"python {script}" if (ROOT / script).exists() else None,
            "scope": r.get("scope"), "rules": r.get("rules"), "rechecked": r.get("rechecked") or [],
            "counts": r.get("counts"), "controls": r.get("controls"), "acceptance": r.get("acceptance"),
            "distinct_fixes": r.get("distinct_fixes"),
            "changed": sum(1 for a in attempts if a["changed"]), "attempts": attempts, "matrix": matrix}


# ------------------------------------------------------------------------------------- one versioned metrics source
MEASUREMENTS_SCHEMA = "regression-replay/measurements/1"
# What each provenance label on a measurement means. A measurement carries every label that applies, never a stronger one.
MEASUREMENT_BASIS = {
    "approved": "judged against the claim a person approved before the containers ran",
    "retrospective": "judged afterwards against a claim written after the recording; shown, never counted as a result",
    "simulated": "a synthetic fixture or a counterfactual copy; nothing real was executed",
    "recorded": "the containers ran once, on the recorded date; this site replays the saved evidence",
    "newly_executed": "executed again for this measurement after the original recording",
    "offline": "recomputed from saved files with no network, Docker or SIE call",
    "live": "measured with live requests at recording time",
    "planned_only": "planned but never executed; no outcome is compared",
}


def _of(count: int, total: int) -> dict:
    return {"count": count, "of": total}


def measurements(metrics: dict, verifier: dict, rc: dict | None, v2: dict, v2res: dict, ledger_requests: int) -> dict:
    """Every figure the site, the README tables and the demo quote, with its rule version and provenance, from the
    committed results files only. The archived V1 figures (metrics.json, rules v1) must equal the recorded column of
    recheck.json, or the build stops: one number never has two sources."""
    att = verifier["attempt_level"]
    dist = verifier["distinct_level"]
    rows = []
    v1_src = ["benchmarks/results/metrics.json", "benchmarks/results/verifier_comparison.json"]
    archived = {"verified": _of(metrics["verified_executions"]["all"], att["attempts"]),
                "distinct_fixes": _of(len(metrics["distinct_fixes_verified"]), len(metrics["distinct_fixes_executed"])),
                "false_on_control_attempts": dict(att["regression_replay"]["false_verifications_on_controls"]),
                "false_on_distinct_controls": dict(dist["regression_replay"]["false_verifications_on_controls"]),
                "acceptable_verified": dict(att["regression_replay"]["verified_on_acceptable_tests"])}
    if rc:
        counts = rc["counts"]
        rec = counts.get("recorded") or {}
        if (rec.get("VERIFIED"), counts.get("attempts")) != (archived["verified"]["count"], archived["verified"]["of"]):
            raise SystemExit("benchmarks/results/recheck.json and metrics.json disagree on the recorded V1 verdicts; "
                             "rerun python benchmarks/evaluate.py and python benchmarks/recheck.py")
    rows.append({"id": "v1-recorded", "family": "test_verification", "rules": "1", "label": "As recorded (rules v1)",
                 "basis": ["approved", "recorded"], "counted": True, "sources": v1_src,
                 "values": archived | {"verdicts": (rc or {}).get("counts", {}).get("recorded"),
                                       "abstentions_on_acceptable": _of(0, archived["acceptable_verified"]["of"])},
                 "note": (f"the archived measurement: {archived['verified']['of']} attempts on "
                          f"{archived['distinct_fixes']['of']} real fixes and {archived['false_on_control_attempts']['of']} "
                          f"control attempts on {archived['false_on_distinct_controls']['of']} control tests")})
    rows.append({"id": "red-to-green", "family": "test_verification", "rules": None, "label": "Plain red-to-green check",
                 "basis": ["recorded", "offline"], "counted": True, "sources": ["benchmarks/results/verifier_comparison.json"],
                 "values": {"verified": _of(att["red_to_green"]["verified"], att["attempts"]),
                            "false_on_control_attempts": dict(att["red_to_green"]["false_verifications_on_controls"]),
                            "false_on_distinct_controls": dict(dist["red_to_green"]["false_verifications_on_controls"]),
                            "acceptable_verified": dict(att["red_to_green"]["verified_on_acceptable_tests"])},
                 "note": "the same recorded runs judged only by fail-before, pass-after"})
    if rc:
        attempts = rc["attempts"]
        cases = (rc.get("distinct_fixes") or {}).get("cases") or []
        ctrl = [a for a in attempts if a.get("control")]
        good = [a for a in attempts if not a.get("control")]
        ctl_tests = {a.get("selected_test") for a in ctrl}

        def column(verdict_of, counts_key, label, rules_v, rid, note):
            ver = {a["run_id"] + "/" + str(a["attempt"]): verdict_of(a) for a in attempts}
            ok = [a for a in good if verdict_of(a) == "VERIFIED"]
            false = [a for a in ctrl if verdict_of(a) == "VERIFIED"]
            tally = counts.get(counts_key) or {}
            if sum(1 for v in ver.values() if v == "VERIFIED") != tally.get("VERIFIED", 0):
                raise SystemExit(f"{RECHECK}: counts.{counts_key} disagrees with its attempts")
            rows.append({"id": rid, "family": "test_verification", "rules": rules_v, "label": label,
                         "basis": ["approved", "recorded", "offline"], "counted": True, "sources": [RECHECK],
                         "values": {"verified": _of(tally.get("VERIFIED", 0), counts["attempts"]), "verdicts": tally,
                                    "distinct_fixes": _of(len({a["query_id"].split("/")[0] for a in ok}), len(cases)),
                                    "false_on_control_attempts": _of(len(false), len(ctrl)),
                                    "false_on_distinct_controls": _of(len({a["selected_test"] for a in false}), len(ctl_tests)),
                                    "acceptable_verified": _of(len(ok), len(good)),
                                    "abstentions_on_acceptable": _of(len(good) - len(ok), len(good))},
                         "note": note})

        rules = rc.get("rules") or {}
        column(lambda a: a.get("recomputed_verdict"), "recomputed", f"Re-checked (rules v{rules.get('current', '2')})",
               rules.get("current", "2"), "v2-recheck",
               "the recorded evidence re-decided offline under the approved claims; stricter, so it abstains more")
        if counts.get("recomputed_v3"):
            column(lambda a: (a.get("v3") or {}).get("verdict"), "recomputed_v3",
                   f"Re-checked (rules v{rules.get('latest', '3')}, typed proof chain)", rules.get("latest", "3"),
                   "v3-recheck", "a positive verdict needs a typed proof chain at one invocation; legacy claims abstain")
        retro = counts.get("retrospective_under_current_claims")
        if retro:
            rows.append({"id": "retrospective", "family": "test_verification", "rules": rules.get("current", "2"),
                         "label": "Under claims revised after the recordings", "basis": ["retrospective", "recorded", "offline"],
                         "counted": False, "sources": [RECHECK],
                         "values": {"verdicts": retro.get("verdicts"), "attempts": retro.get("attempts")},
                         "note": retro.get("note")})
    rows.extend(_v2_measurements(v2, v2res, ledger_requests))
    rows.extend(_retrieval_measurements())
    if rc and rc.get("synthetic"):
        s = rc["synthetic"]
        rows.append({"id": "synthetic", "family": "test_verification", "rules": None, "label": s["title"],
                     "basis": ["simulated", "offline"], "counted": False, "sources": [RECHECK],
                     "values": {"cells": len(s["cells"]), "verified": sum(1 for c in s["cells"] if c["verdict"] == "VERIFIED"),
                                "as_required": sum(1 for c in s["cells"] if c["verdict"] == c.get("required"))},
                     "note": s["kind"]})
    return {"schema": MEASUREMENTS_SCHEMA, "basis": MEASUREMENT_BASIS, "rows": rows,
            "scope": (rc or {}).get("scope")}


ABLATION = "benchmarks/results/retrieval_ablation.json"
ABLATION_STORE = "benchmarks/results/sie-ablation"
RECOVERY = "benchmarks/results/recovery_kestra231.json"


def _retrieval_measurements() -> list[dict]:
    """The retrieval ablation (development data) and the recovery rerank, from their committed results; the charged
    credits are summed from the recordings, the estimates from the approved budget's ledger."""
    rows = []
    path = ROOT / ABLATION
    if path.exists():
        ab = json.loads(path.read_text(encoding="utf-8"))
        def arms(section: str, key: str) -> str:
            return ", ".join(f"{name} {_pair(a[key])}" for name, a in ab[section]["arms"].items() if a.get(key))
        rows.append({"id": "retrieval-v1", "family": "retrieval", "rules": None,
                     "label": "Test ranking on the development queries (V1): acceptable test ranked first",
                     "basis": ["recorded", "live", "offline"], "counted": False, "sources": [ABLATION],
                     "values": {"figures": arms("v1", "top1_hits")},
                     "note": "development data only (4 queries); local arms computed, SIE arms from recordings"})
        rows.append({"id": "retrieval-v2", "family": "retrieval", "rules": None,
                     "label": "Issue discovery (V2): labelled target issues in the first 15",
                     "basis": ["recorded", "live", "offline"], "counted": False, "sources": [ABLATION],
                     "values": {"figures": arms("v2", "hits_at_15")},
                     "note": "development data only (3 investigations, 7 targets)"})
        cost = _ablation_cost()
        if cost:
            rows.append({"id": "retrieval-sie-cost", "family": "retrieval", "rules": None,
                         "label": "Live SIE requests for the retrieval ablation",
                         "basis": ["live"], "counted": False,
                         "sources": cost["sources"],
                         "values": {"figures": f"{cost['requests']} requests under an approved budget; {cost['charged']:.1f} "
                                               f"credits charged against {cost['estimated']:.1f} estimated"},
                         "note": "the site and the offline commands replay the recordings and send nothing"})
    path = ROOT / RECOVERY
    if path.exists():
        sie = json.loads(path.read_text(encoding="utf-8")).get("sie_rerank_with_missing_condition") or {}
        if sie.get("status") == "measured":
            same = "the same next test as BM25" if sie["same_choice_as_bm25"] else "a different next test from BM25"
            rows.append({"id": "recovery-sie", "family": "retrieval", "rules": None,
                         "label": "Recovery after a wrong first test (Kestra #231): SIE rerank of the untried tests",
                         "basis": ["live", "offline"], "counted": False, "sources": [RECOVERY, sie["source"]],
                         "values": {"figures": f"{same} ({sie['chosen'].rsplit('.', 1)[-1]}); "
                                               f"{sie['credits_charged']} credits charged against "
                                               f"{sie['estimated_credits']} estimated; nothing executed"},
                         "note": "one request on a copy of the recorded run"})
    return rows


def _pair(v: dict) -> str:
    return f"{v['numerator']}/{v['denominator']}"


def _ablation_cost() -> dict | None:
    """Requests, charged credits (summed from the recordings) and estimated credits (from the approved budget's
    ledger) of the live retrieval ablation."""
    store = ROOT / ABLATION_STORE
    ledgers = sorted(store.glob("*.ledger.jsonl"))
    if not ledgers:
        return None
    estimated = sum(json.loads(line)["estimated_credits"] for f in ledgers
                    for line in f.read_text(encoding="utf-8").splitlines() if line.strip())
    recs = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(store.glob("*.json"))
            if not f.name.startswith("budget-")]
    return {"requests": len(recs), "charged": round(sum(float(r.get("credits") or 0) for r in recs), 1),
            "estimated": round(estimated, 1), "sources": [f.relative_to(ROOT).as_posix() for f in ledgers]}


# ------------------------------------------------------------------------------------------- the landing page
# The landing page tells the story with the same build data. Nothing on it is typed into the HTML or JS: quotes are
# cited in QUOTE_SOURCE and checked word for word against the saved GitHub snapshots, the replay film is a slice of a
# committed run, and every figure is copied from a committed results file.
QUOTE_SNAPSHOTS = "evidence/v2/click-3030/github"
# The two Click maintainer citations, in the form the README used until 2026-12-12. The build checks each one
# against QUOTE_SNAPSHOTS, so a quote that drifts from the saved comment stops the build.
QUOTE_SOURCE = """\
[davidism on PR #3030, 2025-08-20](https://github.com/pallets/click/pull/3030#issuecomment-3208015805):

> I was trying to figure out exactly what you did to address #2012, and I think you just added tests for what's already happening, didn't change anything? Can you confirm how you addressed it.

Issue #2012 was [reopened on 2025-08-25](https://github.com/pallets/click/issues/2012#issuecomment-3219000764): "Looks like some details pointed here are not completely solved by #3030."
"""
FILM_RUN = "evidence/rerun/kestra-231-recovery-20261212T115420Z-6dea10"
# The rebuilt Click #3030 investigation executed on 2026-12-12 (the run the README shows). The archived run of
# 2026-12-05 stays the source of the audit chart; the console lists this rerun's decisions.
CLICK_RERUN = "evidence/rerun/click-3030-20261212"
V3_SCORES = "benchmarks/v3/results/executed-2026-12-12.scores.json"
V3_GROUP = "executed-bm25#1"
EXTRACTION_SCENARIO = "i3054_s2"
QUOTE_PATTERNS = (
    # [davidism on PR #3030, 2025-08-20](...#issuecomment-N): then a blockquote
    re.compile(r"\[(?P<who>[\w-]+) on PR #(?P<on>\d+), (?P<date>\d{4}-\d{2}-\d{2})\]\((?P<url>https://github\.com/"
               r"pallets/click/pull/\d+#issuecomment-(?P<id>\d+))\):\s*\n\s*\n> (?P<text>[^\n]+)"),
    # Issue #2012 was [reopened on 2025-08-25](...#issuecomment-N): "quote"
    re.compile(r"Issue #(?P<on>\d+) was \[reopened on (?P<date>\d{4}-\d{2}-\d{2})\]\((?P<url>https://github\.com/"
               r"pallets/click/issues/\d+#issuecomment-(?P<id>\d+))\): \"(?P<text>[^\"]+)\""),
)


def maintainer_quotes(source: str | None = None) -> list[dict]:
    """The two Click maintainer quotes in QUOTE_SOURCE. Each must appear verbatim in the saved comment it links to,
    by the same date, or the build stops; the author is read from the snapshot. A reopening is also checked against
    the saved issue timeline."""
    source = QUOTE_SOURCE if source is None else source
    snapshots = [(p, load(p)) for p in sorted((ROOT / QUOTE_SNAPSHOTS).glob("*.json"))]
    comments = {c.get("id"): (p, c) for p, s in snapshots if "/comments" in s.get("url", "")
                for c in s.get("data") or [] if isinstance(c, dict)}
    out = []
    for kind, pattern in zip(("comment", "reopened"), QUOTE_PATTERNS, strict=True):
        m = pattern.search(source)
        if not m:
            raise SystemExit(f"QUOTE_SOURCE: the {kind} quote from Click is missing; the landing page cites it")
        path, c = comments.get(int(m["id"]), (None, None))
        if c is None:
            raise SystemExit(f"QUOTE_SOURCE quotes comment {m['id']}, which is not in {QUOTE_SNAPSHOTS}")
        if m["text"] not in (c.get("body") or "") or not str(c.get("created_at", "")).startswith(m["date"]):
            raise SystemExit(f"QUOTE_SOURCE quote from comment {m['id']} does not appear verbatim in {rel(path)}, "
                             f"dated {m['date']}")
        login = (c.get("user") or {}).get("login")
        if kind == "comment" and login != m["who"]:
            raise SystemExit(f"QUOTE_SOURCE attributes comment {m['id']} to {m['who']}; the snapshot says {login}")
        if kind == "reopened":
            events = [e for p, s in snapshots if f"/issues/{m['on']}/timeline" in s.get("url", "")
                      for e in s.get("data") or [] if e.get("event") == "reopened"
                      and str(e.get("created_at", "")).startswith(m["date"])]
            if not events:
                raise SystemExit(f"no reopened event for #{m['on']} on {m['date']} in {QUOTE_SNAPSHOTS}")
        out.append({"kind": kind, "text": m["text"], "author": login, "role": c.get("author_association"),
                    "date": m["date"], "url": c.get("html_url") or m["url"], "on": int(m["on"]),
                    "on_kind": "pull request" if kind == "comment" else "issue", "snapshot": rel(path)})
    return out


def _clock(ts: str) -> str:
    return ts[11:19]


def _short_digest(d: str) -> str:
    return d[:12]


def replay_film() -> dict:
    """A slice of one committed run, line by line, for the landing page player: the Kestra #231 recovery run
    executed on 2026-12-12. Every line quotes its file; long reasons are cut at their first clause."""
    d = ROOT / FILM_RUN
    events = [json.loads(x) for x in (d / "events.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    approvals = {a["scope_digest"]: a for a in load(d / "approvals.json")}
    report, claim, plan = load(d / "report.json"), load(d / "claim.json"), load(d / "plan.json")
    attempts = {a["attempt"]["attempt"]: a for a in report["attempts"]}
    first = lambda s: str(s).split(": ", 1)[0]  # noqa: E731
    test = lambda s: s.rsplit(".", 1)[-1]  # noqa: E731
    lines, attempt = [], 0
    src_events, src_side, src_report = rel(d / "events.jsonl"), None, rel(d / "report.json")

    def add(state, text, tone="", chapter="", src=src_events, ts=None):
        lines.append({"t": _clock(ts) if ts else "", "state": state, "text": text, "tone": tone, "chapter": chapter,
                      "source": src})
    for e in events:
        s, ts = e["state"], e["timestamp"]
        if s == "RECEIVED":
            add(s, f"{claim['repository']}#{claim['source_url'].rsplit('/', 1)[-1]}: {claim['issue_title']}", "", "plan", ts=ts)
        elif s == "REPOSITORY_RESOLVED":
            add(s, f"baseline {e['baseline'][:7]} · candidate {e['candidate'][:7]}", "", "plan", ts=ts)
        elif s == "CLAIM_EXTRACTED":
            add(s, f"{e['detail']}: {', '.join(claim['expected_failure']['assertion_terms'])}", "", "plan", ts=ts)
        elif s == "TESTS_DISCOVERED":
            add(s, e["detail"], "", "plan", ts=ts)
        elif s == "PLAN_CREATED":
            attempt += 1
            add(s, f"attempt {attempt}: {test(e['selector'])} · chosen by {e['selected_by']}", "", "plan", ts=ts)
        elif s == "AWAITING_APPROVAL":
            add(s, e["detail"], "warn", "approve", ts=ts)
        elif s == "APPROVED":
            if e["scope_digest"] not in approvals:
                raise SystemExit(f"{FILM_RUN}: approval {e['scope_digest']} is not in approvals.json")
            add(s, f"{e['detail']} · scope {_short_digest(e['scope_digest'])}", "ok", "approve", ts=ts)
        elif s == "BASELINE_RUNNING":
            sides = [load(p) for p in sorted((d / f"attempt-{attempt}").glob("*/side.json"))]
            for side in sorted(sides, key=lambda x: x["started_at"]):
                src_side = rel(d / f"attempt-{attempt}" / f"{side['side']}-{side['repeat']}" / "side.json")
                add(side["side"].upper(), f"{side['side']} {side['repeat']} · {side['revision'][:7]} · {side['status']}"
                    f" (exit {side['exit_code']}, {side['duration_s']:.0f} s)",
                    "bad" if side["status"] == "failed" else "ok", "run", src=src_side, ts=side["started_at"])
        elif s == "EVIDENCE_COLLECTED":
            add(s, f"{e['detail']} in {e['elapsed_s']:.0f} s", "", "run", ts=ts)
            obs = attempts[attempt]["observed"]
            add("OBSERVED", f"{obs['status']}: {obs['detail'].split('; ', 1)[0]}", "ok" if obs["status"] == "matches claim" else "bad",
                "decide", src=src_report, ts=ts)
        elif s in ("UNVERIFIED", "VERIFIED", "NOT_DEMONSTRATED"):
            add(s, first(e["detail"]), "ok" if s == "VERIFIED" else "bad", "decide", ts=ts)
        elif s == "ALTERNATIVE_REQUIRED":
            add(s, e["detail"].split(": the failing", 1)[0], "warn", "decide", ts=ts)
    network = next((op for op in plan.get("permitted_operations") or [] if "network" in op), None)
    statuses = [[x.split(":")[1] for x in e["statuses"]] for e in events if e["state"] == "EVIDENCE_COLLECTED"]
    return {"run_id": d.name, "path": rel(d) + "/", "repository": claim["repository"], "issue_url": claim["source_url"],
            "pr": 231, "final_verdict": report["final_verdict"], "headline": report["headline"],
            "attempts": [{"number": n, "test": test(a["attempt"]["selector"]), "observed": a["observed"]["status"],
                          "verdict": a["decision"]["verdict"]} for n, a in sorted(attempts.items())],
            "side_runs": sum(len(s) for s in statuses),
            "verified": sum(1 for a in attempts.values() if a["decision"]["verdict"] == "VERIFIED"),
            "red_then_green": sum(1 for e in events if e["state"] == "EVIDENCE_COLLECTED"
                                  and all(x.split(":")[1] == ("failed" if x.startswith("baseline") else "passed")
                                          for x in e["statuses"])),
            "approvals": [_short_digest(a) for a in approvals], "network": network, "lines": lines}


def click_rerun(archived: dict) -> dict:
    """The decision record of the Click #3030 rerun, per issue, and the issues whose status differs from the archived
    run the audit chart shows."""
    d = ROOT / CLICK_RERUN
    dec = load(d / "decision.json")
    if dec.get("schema") != DECISION.SCHEMA:
        raise SystemExit(f"{CLICK_RERUN}/decision.json is not a {DECISION.SCHEMA} record")
    keep = ("number", "title", "url", "status", "status_label", "action", "reasons")
    issues = [{k: i.get(k) for k in keep} for i in dec["issues"]]
    before = {i["number"]: i for i in archived["issues"]}
    changed = [{"number": i["number"], "archived": before[i["number"]]["status_label"], "rerun": i["status_label"]}
               for i in issues if i["number"] in before and before[i["number"]]["status"] != i["status"]]
    return {"path": CLICK_RERUN + "/", "report": CLICK_RERUN + "/report.html",
            "created_at": load(d / "investigation.json").get("created_at"),
            "counts": {k: dec["counts"][k] for k in ("selected", "closure_supported", "still_reproducible")},
            "issues": issues, "changed": changed}


def v3_scores(tracked: set[str] | None = None) -> dict | None:
    """Evaluation v3 on reports the rules never saw: the executed BM25 group, all cases, against a plain
    red-to-green check on the same first attempt."""
    if not committed(V3_SCORES, tracked):
        return None
    s = load(ROOT / V3_SCORES)
    g = s["groups"][V3_GROUP]
    a = g["aggregate"]["all"]
    rg = a["red_to_green_baseline"]["plain_first"]
    of = lambda m: {"count": m["numerator"], "of": m["denominator"], "unit": m.get("unit")}  # noqa: E731
    return {"path": V3_SCORES, "group": V3_GROUP, "schema": s["schema"], "manifest_version": s["manifest_version"],
            "cases": g["cases_scored"],
            "false_verification": {"rr": of(a["false_verification_strict"]), "red_to_green": of(rg["false_verification_strict"])},
            "valid_positives": {"rr": of(a["valid_positives_accepted"]), "red_to_green": of(rg["valid_positives_accepted"])},
            "abstention": of(a["abstention_rate"]), "execution_errors": of(a["execution_errors"])}


def extraction_example(v2click: dict) -> dict:
    """A real report and what the planner extracted from it: the lines of the saved issue body that hold the
    scenario's quotes, with every quoted value marked where it appears verbatim."""
    sc = v2click["scenarios"][EXTRACTION_SCENARIO]
    url = sc["sources"][0]
    number = int(url.rsplit("/", 1)[-1])
    snap = next(((p, s) for p in sorted((ROOT / QUOTE_SNAPSHOTS).glob("*.json"))
                 for s in [load(p)] if s.get("url", "").endswith(f"/issues/{number}")), None)
    if not snap:
        raise SystemExit(f"no saved snapshot of issue #{number} in {QUOTE_SNAPSHOTS}")
    body = snap[1]["data"]["body"].replace("\r\n", "\n")
    fields = [(k, f) for k in ("configuration", "actions", "observed", "expected", "reported_versions", "component")
              for f in sc.get(k) or []]
    needles = []
    for k, f in fields:
        if f.get("quote") and f["quote"] in body and "\n" not in f["quote"]:
            needles.append((f["quote"], k, f.get("field")))
        if isinstance(f.get("value"), str) and f["value"] in body:
            needles.append((f["value"], k, f.get("field")))
    lines = [ln for ln in body.split("\n") if any(n in ln for n, _, _ in needles)]
    out = []
    for ln in lines:
        marks, taken = [], []
        for n, k, field in sorted(needles, key=lambda x: -len(x[0])):
            for m in re.finditer(re.escape(n), ln):
                if any(m.start() < e and s < m.end() for s, e in taken):
                    continue
                taken.append((m.start(), m.end()))
                marks.append({"start": m.start(), "end": m.end(), "kind": k, "field": field})
        out.append({"text": ln, "marks": sorted(marks, key=lambda x: x["start"])})
    chips = [{"kind": k, "field": f.get("field"), "value": f.get("value")} for k, f in fields]
    return {"issue": number, "url": url, "title": sc["title"].split(": ", 1)[-1], "snapshot": rel(snap[0]),
            "scenario": sc["id"], "lines": out, "fields": chips}


def quickstart() -> list[dict]:
    """The offline commands, copied from the README quick start and docs/reproduce.md."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    guide = (ROOT / "docs/reproduce.md").read_text(encoding="utf-8")
    blocks = lambda t: [b.split("\n```", 1)[0] for b in t.split("```bash\n")[1:]]  # noqa: E731
    lines = [ln.strip() for t in (readme, guide) for b in blocks(t) for ln in b.splitlines()]

    def find(prefix: str) -> str:
        hit = next((ln for ln in lines if ln.startswith(prefix)), None)
        if not hit:
            raise SystemExit(f"README.md or docs/reproduce.md no longer shows a command starting with {prefix!r}")
        return hit
    clone = find("git clone https://github.com/" + REPO)
    folder = find("cd regression-replay")
    return [{"step": "Clone", "command": f"{clone} && {folder}"},
            {"step": "Install", "command": find('python -m pip install -e ".[dev]"')},
            {"step": "Watch it refuse an unsafe action", "command": find("rr demo-blocked")},
            {"step": "Re-check every recorded replay", "command": find("python benchmarks/recheck.py")}]


def landing(data: dict, tracked: set[str] | None) -> dict:
    """Everything the landing page shows that the rest of the build data does not already hold."""
    ab = load(ROOT / ABLATION)
    rec = load(ROOT / RECOVERY).get("sie_rerank_with_missing_condition") or {}
    v1a, v2a = ab["v1"]["arms"], ab["v2"]["arms"]
    of = lambda v: {"count": v["numerator"], "of": v["denominator"]}  # noqa: E731
    sie = {"discovery": {"sie": of(v2a["hybrid_rerank"]["hits_at_15"]), "bm25": of(v2a["bm25"]["hits_at_15"]),
                         "sie_arm": "hybrid_rerank", "bm25_arm": "bm25", "cases": len(ab["v2"]["cases"])},
           "ranking": {"sie": of(v1a["rerank"]["top1_hits"]), "bm25": of(v1a["bm25"]["top1_hits"]),
                       "sie_arm": "rerank", "bm25_arm": "bm25"},
           "recovery": {"same_choice": rec.get("same_choice_as_bm25"), "charged": rec.get("credits_charged"),
                        "estimated": rec.get("estimated_credits"), "model": rec.get("model"),
                        "chosen": (rec.get("chosen") or "").rsplit(".", 1)[-1]} if rec.get("status") == "measured" else None,
           "cost": _ablation_cost(), "found_only_through_sie": data["v2"]["click"]["coverage"]["counts"]["found_through_sie"],
           "sources": [ABLATION, RECOVERY]}
    return {"quotes": maintainer_quotes(), "film": replay_film(), "v3": v3_scores(tracked), "sie": sie,
            "extraction": extraction_example(data["v2"]["click"]), "quickstart": quickstart(),
            "click_rerun": click_rerun(data["v2"]["click"]["decision"])}


def _v2_measurements(v2: dict, v2res: dict, ledger_requests: int) -> list[dict]:
    """Issue-level figures: the regenerated decision record of each executed investigation, the with/without-SIE
    planning comparison and the live SIE requests."""
    rows = []
    for key, c in v2.items():
        dec = c["decision"]
        k, ex = dec["counts"], dec.get("execution") or {}
        rows.append({"id": f"decision-{key}", "family": "issue_investigation", "rules": None,
                     "label": f"{REPO_NAMES.get(c['repository'], c['repository'])} #{c['pr']['number']} decision record",
                     "case": key,
                     "basis": (["approved", "recorded", "offline"] if ex.get("accepted_runs") else ["planned_only", "offline"]),
                     "counted": True, "sources": [dec["path"]],
                     "values": {"selected": k["selected"], "closure_supported": k["closure_supported"],
                                "closure_withheld": k["closure_withheld"], "review_required": k["review_required"],
                                "container_runs": _of(ex.get("accepted_runs", 0), ex.get("planned_runs", 0)),
                                "observations": _of(ex.get("settled_observations", 0), ex.get("planned_observations", 0)),
                                "experiments": c["counts"]["experiments"], "scope_status": dec["scope_status"]},
                     "note": "regenerated offline from the recorded runs with the current decision rules"})
    for slug, row in v2res["cases"].items():
        w, wo = row["with_sie/after_merge"], row["without_sie/after_merge"]
        rows.append({"id": f"sie-arms-{slug}", "family": "issue_investigation", "rules": None,
                     "label": f"{slug}: with and without SIE (discovery and planning)", "case": slug,
                     "basis": ["recorded", "offline", "planned_only"], "counted": False, "sources": ["benchmarks/v2/results.json"],
                     "values": {"related_with_sie": w["discovery"]["related"], "related_without_sie": wo["discovery"]["related"],
                                "targets": w["discovery"]["targets"],
                                "targets_with_sie": w["discovery"]["targets_in_investigated"],
                                "targets_without_sie": wo["discovery"]["targets_in_investigated"],
                                "experiments_with_sie": w["experiments"], "experiments_without_sie": wo["experiments"]},
                     "note": "both arms replay saved snapshots; the without-SIE plan was never executed"})
    spend = v2res.get("sie_spend") or {}
    rows.append({"id": "sie-live", "family": "issue_investigation", "rules": None, "label": "Live SIE requests (V2 ledger)",
                 "basis": ["live"], "counted": False, "sources": ["evidence/v2/sie-budget.ledger.jsonl", "benchmarks/v2/results.json"],
                 "values": {"requests": ledger_requests, "spend": spend},
                 "note": "the site and the offline commands send none"})
    return rows


def v2_coverage(d: Path, base: str, inv: dict, out: dict, plan: dict) -> tuple[dict, dict, dict]:
    """The coverage summary, the regenerated drafts and the decision record for one investigation. The committed
    regenerated/coverage.json must match a fresh computation from the recorded files, and regenerated/decision.json
    must give every issue the action its recommendation names, or the build stops: the dashboard never shows stale
    totals or two answers for one issue."""
    regen = d / "regenerated"
    if not all((regen / name).exists() for name in ("coverage.json", "recommendations.json", "decision.json")):
        raise SystemExit(f"{rel(regen)} is missing; run python benchmarks/v2/regenerate.py")
    stored = load(regen / "coverage.json")
    recs = load(regen / "recommendations.json")["recommendations"]
    runs = [load(p) for p in sorted((d / "executions").glob("*/run-*/run.json"))]
    times = {i["number"]: i["recorded_state"].get("retrieved_at") for i in stored["issues"]}
    approvals = load(d / "approvals.json") if (d / "approvals.json").exists() else []
    fresh = COVERAGE.summarise(inv, out, recs, runs, plan, times, ledger=DECISION.ledger(inv, plan, runs, approvals))
    if fresh["counts"] != stored["counts"] or [i["coverage"] for i in fresh["issues"]] != [i["coverage"] for i in stored["issues"]]:
        raise SystemExit(f"{rel(regen)} is stale; run python benchmarks/v2/regenerate.py")
    dec = load(regen / "decision.json")
    main: dict = {}
    for r in recs:
        if r.get("issue") is not None:
            main.setdefault(r["issue"], r["action"])
    if dec.get("schema") != DECISION.SCHEMA or main != {i["number"]: i["action"] for i in dec["issues"]} \
            or [i["number"] for i in dec["issues"]] != [i["number"] for i in stored["issues"]] \
            or dec["counts"]["closure_supported"] != stored["counts"]["closure_supported"]:
        raise SystemExit(f"{rel(regen)}/decision.json disagrees with its recommendations; run python benchmarks/v2/regenerate.py")
    if fresh["checks"]:
        raise SystemExit(f"{rel(regen)}: inconsistent coverage: {'; '.join(fresh['checks'])}")
    drafts = {}
    for p in sorted((regen / "drafts").glob("issue-*.md")):
        text = re.sub(r"^(<!--.*?-->\s*)+", "", p.read_text(encoding="utf-8"), flags=re.S)
        drafts[p.stem.split("-", 1)[1]] = {"text": text.strip(), "path": base + "regenerated/drafts/" + p.name}
    coverage = {"execution_status": stored["execution_status"], "counts": stored["counts"], "label": stored.get("label"),
                "issues": [{k: i.get(k) for k in ISSUE_FIELDS} for i in stored["issues"]]}
    regenerated = {"drafts": drafts, "folder": base + "regenerated/", "summary": base + "regenerated/summary.md",
                   "coverage": base + "regenerated/coverage.json", "recommendations": base + "regenerated/recommendations.json",
                   "decision": base + "regenerated/decision.json", "label": stored.get("label")}
    decision = {k: dec.get(k) for k in ("schema", "label", "scope_status", "incomplete_issues", "approval", "plan", "checks",
                                        "checks_skipped", "execution", "consistency", "counts", "note")} | {
        "path": base + "regenerated/decision.json", "status_labels": dict(DECISION.STATUS), "tones": STATUS_TONE,
        "issues": [{k: i[k] for k in DECISION_FIELDS} | {"evidence": {k: i["evidence"][k] for k in EVIDENCE_FIELDS}}
                   for i in dec["issues"]]}
    return coverage, regenerated, decision


# ---------------------------------------------------------------------------------------------- results and safety
def results(metrics: dict, verifier: dict, v2: dict) -> dict:
    sel = metrics["selection_top1"]
    v2cases = {}
    for slug, c in v2["cases"].items():
        w, wo = c["with_sie/after_merge"], c["without_sie/after_merge"]
        eo = c.get("executed_outcomes", {})
        v2cases[slug] = {
            "targets": w["discovery"]["targets"],
            "found_with_sie": w["discovery"]["targets_in_investigated"],
            "found_without_sie": wo["discovery"]["targets_in_investigated"],
            "missed_with_sie": w["discovery"]["missed_targets"], "missed_without_sie": wo["discovery"]["missed_targets"],
            "related_with_sie": w["discovery"]["related"], "related_without_sie": wo["discovery"]["related"],
            "added_as_similar": w["discovery"]["added_as_similar"],
            "executed": eo.get("executed"), "runs": eo.get("runs"), "issues_labelled": eo.get("issues_labelled"),
            "matches": eo.get("matches"), "rows": eo.get("rows", []),
            "test_matching": w.get("test_matching") or {},
            "ablation": c.get("experimental_stages_ablation"),
            "replay_reproduces_live": c.get("replay_reproduces_live"),
            "leakage_at_merge": {k: c[a]["leakage"] for a in ("with_sie/at_merge", "without_sie/at_merge")
                                 for k in [a.split("/")[0]]},
        }
    ablation = [c["ablation"] for c in v2cases.values() if c["ablation"]]
    return {
        "v1": {
            "selection": {s: {"main": [sel[s]["hits"], sel[s]["queries"]],
                              "development": [sel[s]["by_role"]["development"]["hits"],
                                              sel[s]["by_role"]["development"]["queries"]],
                              "holdout": [sel[s]["by_role"]["holdout"]["hits"],
                                          sel[s]["by_role"]["holdout"]["queries"]]}
                          for s in ("changed_first", "bm25", "sie")},
            "top1_agreement": metrics["top1_agreement"],
            "verifier": {"attempt_level": verifier["attempt_level"], "distinct_level": {
                k: v for k, v in verifier["distinct_level"].items() if k != "examples_detail"},
                "disagreements": verifier.get("disagreements", []), "note": verifier.get("note"),
                "disagreement_tests": sorted({x["selected_test"] for x in verifier.get("disagreements", [])}),
                "dedup_rule": verifier.get("dedup_rule")},
            "verified_executions": metrics["verified_executions"],
            "distinct_fixes_verified": metrics["distinct_fixes_verified"],
            "distinct_fixes_executed": metrics["distinct_fixes_executed"],
            "control_attempts": metrics["control_attempts"], "distinct_control_tests": metrics["distinct_control_tests"],
            "sie_costs": metrics["sie_costs"],
            "median_execution_seconds": metrics["median_execution_seconds_per_verified_run"],
            "infrastructure_failures": metrics["infrastructure_failures"],
            "repositories": metrics["repositories"],
        },
        "v2": {"note": v2.get("note"), "cases": v2cases, "spend": v2.get("sie_spend"),
               "ablation_total": {"calls_removed": sum(a["calls_with"] - a["calls_without"] for a in ablation),
                                  "estimated_credits_saved": round(sum(a["estimated_credits_saved"]
                                                                       for a in ablation), 1),
                                  "all_identical": all(a["same_selection"] and a["same_experiments"]
                                                       and a["same_plan_digest"] for a in ablation),
                                  "cases": len(ablation)}},
    }


def safety() -> dict:
    d = ROOT / "evidence" / BLOCKED_RUN
    b = load(d / "blocked.json")
    audit = [json.loads(x) for x in (d / "audit.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    rep = load(d / "report.json")
    return {"run_id": BLOCKED_RUN, "requests": b["requests"], "approval_present_for_push_scope":
            b.get("approval_present_for_push_scope"), "execution_launches": b.get("execution_launches"),
            "audit": audit, "created_at": audit[0]["timestamp"] if audit else None,
            "headline": rep.get("headline"),
            "links": {"report": f"evidence/{BLOCKED_RUN}/report.html", "blocked": f"evidence/{BLOCKED_RUN}/blocked.json",
                      "audit": f"evidence/{BLOCKED_RUN}/audit.jsonl", "folder": f"evidence/{BLOCKED_RUN}/"}}


def runs_index(registry: dict, commits: dict) -> list[dict]:
    rows = []
    for run_id, reg in registry.items():
        rep_path = ROOT / "evidence" / run_id / "report.json"
        if not rep_path.exists():
            continue
        rep = load(rep_path)
        plan = rep.get("plan") or {}
        rows.append({"run_id": run_id, "kind": "V1 test replay", "created_at": plan.get("created_at"),
                     "repository": plan.get("repository"), "verdict": rep.get("final_verdict"),
                     "selection": reg.get("strategy") or reg.get("mode"), "purpose": reg.get("purpose"),
                     "baseline": plan.get("baseline"), "candidate": plan.get("candidate"),
                     "report": f"evidence/{run_id}/report.html",
                     "evidence_commit": commits.get(f"evidence/{run_id}/report.json")})
    s = load(ROOT / "evidence" / BLOCKED_RUN / "report.json")
    audit = (ROOT / "evidence" / BLOCKED_RUN / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    rows.append({"run_id": BLOCKED_RUN, "kind": "Blocked-action demo", "created_at": json.loads(audit[0])["timestamp"],
                 "repository": None, "verdict": s.get("final_verdict") or "BLOCKED", "selection": None,
                 "purpose": "unsafe requests with an approval present", "baseline": None, "candidate": None,
                 "report": f"evidence/{BLOCKED_RUN}/report.html",
                 "evidence_commit": commits.get(f"evidence/{BLOCKED_RUN}/report.json")})
    for slug in sorted(V2_CASES.values()):
        for p in sorted((ROOT / "evidence" / "v2" / slug).iterdir()):
            if not (p / "investigation.json").exists():
                continue
            inv = load(p / "investigation.json")
            out = load(p / "outcomes.json") if (p / "outcomes.json").exists() else {}
            rows.append({"run_id": f"{slug}/{p.name}", "kind": "V2 investigation", "created_at": inv.get("created_at"),
                         "repository": inv.get("repository"), "verdict": f"{out.get('runs', 0)} runs"
                         if out.get("executed") else "planned, not executed",
                         "selection": f"perspective {inv.get('perspective')}", "purpose": None,
                         "baseline": inv["pr"].get("base_sha"), "candidate": inv["pr"].get("merge_sha"),
                         "report": rel(p / "report.html"),
                         "evidence_commit": commits.get(rel(p / "investigation.json"))})
    rows.sort(key=lambda r: r["created_at"] or "")
    return rows


def models() -> list[dict]:
    """The SIE models the code is configured with (read from source so the site cannot drift from the code)."""
    sie_src = (ROOT / "src/regression_replay/investigate/sie.py").read_text(encoding="utf-8")
    rank_src = (ROOT / "src/regression_replay/ranking.py").read_text(encoding="utf-8")
    m = re.search(r"MODELS\s*=\s*\{(.*?)\}", sie_src, re.S)
    configured = dict(re.findall(r'"([a-z_]+)"\s*:\s*"([^"]+)"', m.group(1))) if m else {}
    default = re.search(r'DEFAULT_MODEL\s*=\s*"([^"]+)"', rank_src)
    flag = re.search(r"experimental:\s*bool\s*=\s*(True|False)", sie_src)
    experimental_on = flag is not None and flag.group(1) == "True"
    rows = [{"capability": k, "model": v,
             "default_on": experimental_on if k in EXPERIMENTAL_CAPABILITIES else True,
             "experimental": k in EXPERIMENTAL_CAPABILITIES} for k, v in configured.items()]
    if default and all(r["model"] != default.group(1) for r in rows):
        rows.append({"capability": "rerank", "model": default.group(1), "default_on": True, "experimental": False})
    recordings = [load(p) for p in sorted((ROOT / "evidence/v2").glob("*/sie/*.json"))]
    for r in rows:
        mine = [x for x in recordings if x.get("model") == r["model"]]
        lat = sorted(x["latency_ms"] for x in mine if isinstance(x.get("latency_ms"), (int, float)))
        r["recorded"] = {"requests": len(mine), "endpoints": sorted({x.get("endpoint") for x in mine if x.get("endpoint")}),
                         "stages": sorted({x.get("stage") for x in mine if x.get("stage")}),
                         "median_latency_ms": lat[len(lat) // 2] if lat else None,
                         "credits_reported": sum(x.get("credits") or 0 for x in mine),
                         "without_credit_figure": sum(1 for x in mine if x.get("credits") is None)}
        r["implementation"] = [{"path": path, "line": line, "what": what} for path, line, what in model_call_sites(r["capability"])]
    return rows


# where each capability is called, found in the source at build time so the links follow the code
CALL_SITES = {
    "dense_embedding": [("src/regression_replay/investigate/discovery.py", r'sie\.encode\("discovery\.recall"', "discovery recall")],
    "rerank": [("src/regression_replay/investigate/discovery.py", r'sie\.score\("discovery\.rerank"', "discovery rerank"),
               ("src/regression_replay/investigate/workflow.py", r'sie\.score\("execution\.test_matching"', "existing-test matching"),
               ("src/regression_replay/ranking.py", r"DEFAULT_MODEL\s*=", "V1 test ranking")],
    "structured_extraction": [("src/regression_replay/investigate/workflow.py", r'extract_fields\("extraction\.fields"', "report field extraction")],
    "classification": [("src/regression_replay/investigate/workflow.py", r'sie\.decide\("classification\.stance"', "comment stance")],
}


def model_call_sites(capability: str) -> list[tuple[str, int, str]]:
    out = []
    for path, pattern, what in CALL_SITES.get(capability, []):
        lines = (ROOT / path).read_text(encoding="utf-8").splitlines()
        line = next((i for i, text in enumerate(lines, 1) if re.search(pattern, text)), None)
        if line is None:
            raise SystemExit(f"model call site for {capability} not found in {path}; update CALL_SITES")
        out.append((path, line, what))
    return out


# --------------------------------------------------------------------------------------------------------- build
def build_data(info: dict, tracked: set[str] | None = None) -> dict:
    registry = {r["run_id"]: r for r in load(ROOT / "benchmarks/runs.json")["runs"]}
    v1_ids = list(registry) + [BLOCKED_RUN]
    v2_files = [rel(p) for slug in V2_CASES.values()
                for p in sorted((ROOT / "evidence/v2" / slug).glob("*/investigation.json"))]
    commits = {} if info["shallow"] else first_commits(
        [f"evidence/{r}/report.json" for r in v1_ids] + v2_files)
    v1 = {k: v1_run(rid, registry) for k, rid in V1_FEATURED.items()}
    for k, rid in V1_FEATURED.items():
        v1[k]["evidence_commit"] = commits.get(f"evidence/{rid}/report.json")
    related_v1 = {k: [v1_brief(r, registry) | {"evidence_commit": commits.get(f"evidence/{r}/report.json")}
                      for r in ids] for k, ids in V1_RELATED.items()}
    v2 = {k: v2_case(k, slug) for k, slug in V2_CASES.items()}
    for k, slug in V2_CASES.items():
        v2[k]["evidence_commit"] = commits.get(f"evidence/v2/{slug}/after_merge/investigation.json")
    metrics = load(ROOT / "benchmarks/results/metrics.json")
    verifier = load(ROOT / "benchmarks/results/verifier_comparison.json")
    v2res = load(ROOT / "benchmarks/v2/results.json")
    rc = recheck(tracked, info["commit"])
    ledger = [json.loads(x) for x in (ROOT / "evidence/v2/sie-budget.ledger.jsonl").read_text(encoding="utf-8").splitlines() if x]
    # Use the same offline quick start as the reproduction guide. Never embed a live or spending command.
    guide = (ROOT / "docs/reproduce.md").read_text(encoding="utf-8")
    command = guide.split("```bash\n", 1)[1].split("\n```", 1)[0]
    if "--sie recorded" not in command or "--offline" not in command or "--sie live" in command:
        raise ValueError("The first reproduction example must be the offline Click plan")
    data = {
        "schema": "regression-replay/dashboard/1",
        "offline_plan": command,
        "build": {"commit": info["commit"], "short": info["short"], "tree_url": info["tree_url"],
                  "repo_url": REPO_URL, "shallow_history": info["shallow"]},
        "models": models(),
        "v1": v1, "v1_related": related_v1, "v2": v2,
        "results": results(metrics, verifier, v2res),
        "sie_ledger": {"requests": len(ledger), "path": "evidence/v2/sie-budget.ledger.jsonl"},
        "safety": safety(), "runs": runs_index(registry, commits),
        "sie_comparison": sie_comparison(v2res),
        "replays": replays(registry),
        "sie_story": sie_story(tracked, info["commit"], v2["click"].get("focus")),
        "recheck": rc,
        "discovery": discovery_settings(),
        "measurements": measurements(metrics, verifier, rc, v2, v2res, len(ledger)),
    }
    data = attach_recheck(data, rc)
    data["landing"] = landing(data, tracked)
    return data


def attach_recheck(data: dict, rc: dict | None) -> dict:
    """Put each recorded V1 attempt's recomputed verdict next to the recorded one wherever the site shows it."""
    # a slim copy where the site shows it; the full entry stays in data.recheck.attempts and in recheck.json
    slim = ("run_id", "attempt", "recorded_verdict", "recomputed_verdict", "changed")
    by = {(a["run_id"], a["attempt"]): {k: a[k] for k in slim} | {
        "reasons": (a.get("reasons") or [])[:1], "missing_evidence": (a.get("missing_evidence") or [])[:1],
        "v3": {"verdict": a["v3"]["verdict"]} if a.get("v3") else None} for a in (rc or {}).get("attempts", [])}
    pick = (lambda rid, n: by.get((rid, n))) if rc else (lambda rid, n: None)
    for r in data["v1"].values():
        for a in r["attempts"]:
            a["recheck"] = pick(r["run_id"], a["number"])
    for briefs in data["v1_related"].values():
        for b in briefs:
            b["recheck"] = [x for x in (by.get((b["run_id"], n)) for n in range(1, len(b["attempt_verdicts"]) + 1)) if x]
    for item in data["replays"]["items"]:
        for run in item["runs"]:
            for a in run["attempts"]:
                a["recheck"] = pick(run["run_id"], a["number"])
        for o in item["others"]:
            o["recheck"] = [x for x in (by.get((o["run_id"], n)) for n in range(1, len(o["attempt_verdicts"]) + 1)) if x]
    for row in data["runs"]:
        row["recheck"] = [a for (rid, _), a in sorted(by.items(), key=lambda kv: kv[0][1]) if rid == row["run_id"]]
    rec = [i["runs"][0]["attempts"][-1].get("recheck") for i in data["replays"]["items"]]
    data["replays"]["verified_recomputed"] = (sum(1 for x in rec if x and x["recomputed_verdict"] == "VERIFIED")
                                              if rc and all(rec) else None)
    return data


def discovery_settings() -> dict:
    """Constants of V2 discovery, read from the source so the explanation cannot drift from the code."""
    src = (ROOT / "src/regression_replay/investigate/discovery.py").read_text(encoding="utf-8")
    m = re.search(r"^SHORTLIST\s*=\s*(\d+)", src, re.M)
    if not m:
        raise SystemExit("SHORTLIST not found in investigate/discovery.py")
    py = re.search(r'requires-python\s*=\s*">=\s*([\d.]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return {"shortlist": int(m.group(1)), "python": py.group(1) if py else None}


def sie_comparison(v2res: dict) -> dict:
    """benchmarks/v2/sie_comparison.json, checked against results.json so the two can never disagree on the site."""
    comp = load(ROOT / "benchmarks/v2/sie_comparison.json")
    for case, row in comp["cases"].items():
        for arm in ("with_sie", "without_sie"):
            ref = v2res["cases"][case][f"{arm}/after_merge"]
            if (len(row[arm]["related"]), row[arm]["experiments"], row[arm]["selected"]) != \
                    (ref["discovery"]["related"], ref["experiments"], ref["selected"]):
                raise SystemExit(f"benchmarks/v2/sie_comparison.json disagrees with results.json for {case} {arm}")
    return comp


def tracked_files() -> set[str] | None:
    """Paths Git tracks, so a local build publishes the same files as CI. None outside a Git checkout."""
    listing = git("ls-files", "-z")
    return {p for p in listing.split("\0") if p} or None


def copy_public(out: Path, tracked: set[str] | None) -> None:
    for d in PUBLISH_DIRS:
        if tracked is None:
            shutil.copytree(ROOT / d, out / d, symlinks=False, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns(".DS_Store", "__pycache__"))
            continue
        for p in sorted(t for t in tracked if t.startswith(d + "/")):
            if (ROOT / p).is_symlink() or not (ROOT / p).is_file():
                continue
            (out / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / p, out / p)
    for f in PUBLISH_FILES:
        (out / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, out / f)
    for a in SITE_ASSETS:
        (out / a).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SRC / a, out / a)


LINK = re.compile(r"""(?P<attr>\b(?:href|src))=(?P<q>["'])(?P<url>[^"']*)(?P=q)""")


def rewrite_outbound(out: Path, commit: str | None, tracked: set[str] | None = None) -> int:
    """In the copied evidence pages, point links to repository files that are not published at GitHub instead."""
    changed = 0
    for page in (out / "evidence").rglob("*.html"):
        text = page.read_text(encoding="utf-8")

        def fix(m, page=page):
            nonlocal changed
            url = m.group("url")
            if not url or url.startswith(("http:", "https:", "mailto:", "#", "data:", "javascript:")):
                return m.group(0)
            path, _, frag = url.partition("#")
            target = (page.parent / unquote(path)).resolve()
            if target.exists():
                return m.group(0)
            try:
                repo_path = target.relative_to(out.resolve()).as_posix()
            except ValueError:
                return m.group(0)
            if (repo_path in tracked) if tracked is not None else (ROOT / repo_path).exists():
                changed += 1
                new = blob_url(repo_path, commit) + (f"#{frag}" if frag else "")
                return f'{m.group("attr")}={m.group("q")}{new}{m.group("q")}'
            return m.group(0)

        new_text = LINK.sub(fix, text)
        if new_text != text:
            page.write_text(new_text, encoding="utf-8", newline="\n")
    return changed


LISTING_CSS = (":root{--bg:#f7f7f4;--panel:#fff;--ink:#1d2125;--muted:#5d6670;--line:#dfe2e5;--accent:#2457c5}"
               "@media (prefers-color-scheme:dark){:root{--bg:#15181b;--panel:#1d2125;--ink:#e8eaed;--muted:#9aa3ad;"
               "--line:#30363d;--accent:#8ab4ff}}*{box-sizing:border-box}body{margin:0;background:var(--bg);"
               "color:var(--ink);font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}main{max-width:960px;"
               "margin:0 auto;padding:20px 16px 48px}a{color:var(--accent)}code{font-family:ui-monospace,SFMono-Regular,"
               "Menlo,Consolas,monospace;font-size:.86em}.crumbs{color:var(--muted);font-size:.9rem;overflow-wrap:anywhere}"
               "table{border-collapse:collapse;width:100%;font-size:.9rem;background:var(--panel);border:1px solid var(--line)}"
               "th,td{border-bottom:1px solid var(--line);padding:6px 10px;text-align:left}th{color:var(--muted)}"
               "td.n{text-align:right;color:var(--muted);white-space:nowrap}td a{overflow-wrap:anywhere}"
               ".note{color:var(--muted);font-size:.9rem}a:focus-visible{outline:3px solid var(--accent);outline-offset:2px}")


# The folder pages carry their own policy: no script at all, and only their one inline stylesheet, pinned by hash.
LISTING_CSP = ("default-src 'none'; style-src 'sha256-" + base64.b64encode(hashlib.sha256(LISTING_CSS.encode()).digest()).decode()
               + "'; img-src 'self'; base-uri 'none'; form-action 'none'")


def write_listings(out: Path, commit: str | None) -> int:
    """GitHub Pages has no directory listings, so every evidence folder without an index page gets one."""
    count = 0
    for d in sorted(p for p in (out / "evidence").rglob("*") if p.is_dir()):
        if (d / "index.html").exists():
            continue
        relpath = d.relative_to(out).as_posix()
        depth = len(d.relative_to(out).parts)
        up = "../" * depth
        parts = d.relative_to(out).parts
        crumbs = [f'<a href="{up}index.html">Dashboard</a>']
        for i, part in enumerate(parts):
            href = "../" * (len(parts) - i - 1)
            crumbs.append(html.escape(part) if i == len(parts) - 1 else f'<a href="{href or "./"}">{html.escape(part)}</a>')
        rows = ['<tr><td><a href="../">../</a></td><td class="n">parent folder</td></tr>']
        for child in sorted(d.iterdir(), key=lambda p: (p.is_file(), p.name)):
            name = child.name + ("/" if child.is_dir() else "")
            size = "folder" if child.is_dir() else f"{child.stat().st_size:,} bytes"
            rows.append(f'<tr><td><a href="{quote(child.name)}{"/" if child.is_dir() else ""}">'
                        f'<code>{html.escape(name)}</code></a></td><td class="n">{size}</td></tr>')
        page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<meta http-equiv="Content-Security-Policy" content="{LISTING_CSP}">'
                f'<title>{html.escape(relpath)} · Regression Replay evidence</title><style>{LISTING_CSS}</style></head>'
                f'<body><main><p class="crumbs">{" / ".join(crumbs)}</p><h1><code>{html.escape(relpath)}/</code></h1>'
                f'<p class="note">Recorded evidence, published as committed. '
                f'<a href="{tree_url(relpath, commit)}">View this folder on GitHub</a>.</p>'
                f'<table><thead><tr><th>Name</th><th>Size</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
                f'</main></body></html>')
        (d / "index.html").write_text(page, encoding="utf-8", newline="\n")
        count += 1
    return count


SITE_MARKERS = ("index.html", "assets/app.js", "assets/data.js")


def replaceable(out: Path) -> str | None:
    """Why ``out`` must not be deleted, or None. Only an empty folder or a previous site build is replaced."""
    target = out.resolve()
    protected = {Path("/").resolve(), Path.home().resolve(), ROOT.resolve(), *ROOT.resolve().parents}
    if target in protected:
        return f"refusing to replace {out}: it is the repository, one of its parents, the home folder or /"
    if not target.exists():
        return None
    if not target.is_dir():
        return f"refusing to replace {out}: it is not a folder"
    entries = list(target.iterdir())
    if not entries:
        return None
    if all((target / m).is_file() for m in SITE_MARKERS) and not any((target / x).exists() for x in (".git", "pyproject.toml", "src")):
        return None
    return f"refusing to replace {out}: it is not empty and is not a previous site build"


def build(out: Path) -> dict:
    info = git_info()
    problem = replaceable(out)
    if problem:
        raise SystemExit(problem)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    tracked = tracked_files()
    copy_public(out, tracked)
    data = build_data(info, tracked)
    for generated, used in ((SIE_STORY, data["sie_story"]), (RECHECK, data["recheck"]), (V3_SCORES, data["landing"]["v3"])):
        if used and not (out / generated).exists():
            (out / generated).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / generated, out / generated)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=False)
    (out / "assets/data.js").write_text("window.RR_DATA = " + payload.replace("</", "<\\/") + ";\n", encoding="utf-8", newline="\n")
    # The JSON copy is for people and tools inspecting the figures (the page loads data.js); compact, same content.
    (out / "assets/data.json").write_text(payload + "\n", encoding="utf-8", newline="\n")
    page = (out / "index.html").read_text(encoding="utf-8")
    page = page.replace("{{BUILD_COMMIT}}", info["short"] or "unknown").replace(
        "{{BUILD_TREE_URL}}", info["tree_url"])
    (out / "index.html").write_text(page, encoding="utf-8", newline="\n")
    rewritten = rewrite_outbound(out, info["commit"], tracked)
    listings = write_listings(out, info["commit"])
    return {"out": str(out), "commit": info["commit"], "rewritten_links": rewritten, "listings": listings,
            "tracked_only": tracked is not None}


# --------------------------------------------------------------------------------------------------------- checks
def data_paths(obj, found=None):
    """Every site-relative path that the data file points at."""
    found = set() if found is None else found
    if isinstance(obj, dict):
        for v in obj.values():
            data_paths(v, found)
    elif isinstance(obj, list):
        for v in obj:
            data_paths(v, found)
    elif isinstance(obj, str) and re.match(r"^(evidence|docs/img|benchmarks)/[^\s]*$", obj):
        found.add(obj)
    return found


def evidence_bytes(out: Path) -> list[str]:
    """The recorded evidence in the repository is byte for byte what benchmarks/evidence.sha256 lists, and so is
    every published record except the HTML pages, where rewrite_outbound points links to unpublished repository
    files at GitHub. The dashboard never shows a changed record."""
    sys.path.insert(0, str(ROOT / "benchmarks"))
    import evidence_manifest
    problems = evidence_manifest.check(ROOT)
    if problems:
        return problems
    for rel, digest in evidence_manifest.read(ROOT).items():
        copy = out / rel
        if (rel.startswith("evidence/") and not rel.endswith(".html") and copy.is_file()
                and hashlib.sha256(copy.read_bytes()).hexdigest() != digest):
            problems.append(f"published copy of {rel} does not match its SHA-256 in benchmarks/evidence.sha256")
    return problems


def check(out: Path) -> list[str]:
    problems = evidence_bytes(out.resolve())
    root = out.resolve()
    total = 0
    for p in root.rglob("*"):
        relp = p.relative_to(root)
        if p.is_symlink():
            problems.append(f"symlink in artifact: {relp}")
        if any(part in FORBIDDEN_PARTS for part in relp.parts):
            problems.append(f"forbidden path in artifact: {relp}")
        if any(part.startswith(".") and part not in ALLOWED_DOT_NAMES for part in relp.parts):
            problems.append(f"unexpected hidden path in artifact: {relp}")
        if p.is_file():
            total += p.stat().st_size
            if FORBIDDEN_NAME.search(p.name):
                problems.append(f"forbidden file name in artifact: {relp}")
            if p.suffix in {".html", ".js", ".json", ".jsonl", ".md", ".txt", ".log", ".xml", ".py", ".css", ".csv"}:
                if SECRET_TEXT.search(p.read_text(errors="replace", encoding="utf-8")):
                    problems.append(f"credential-like text in {relp}")
    if total > 200 * 1024 * 1024:
        problems.append(f"artifact is {total / 1e6:.0f} MB; expected well under 200 MB")
    # every relative link in every page resolves inside the artifact, and no link escapes the project subpath
    for page in root.rglob("*.html"):
        text = page.read_text(errors="replace", encoding="utf-8")
        for m in LINK.finditer(text):
            url = m.group("url")
            if not url or url.startswith(("http:", "https:", "mailto:", "#", "data:", "javascript:")):
                continue
            if url.startswith("/"):
                problems.append(f"root-relative link breaks the /regression-replay/ subpath: {page.relative_to(root)} -> {url}")
                continue
            target = (page.parent / unquote(url.split("#")[0].split("?")[0])).resolve()
            if not str(target).startswith(str(root)):
                problems.append(f"link leaves the site: {page.relative_to(root)} -> {url}")
            elif target.is_dir() and not (target / "index.html").exists():
                problems.append(f"folder link without an index page: {page.relative_to(root)} -> {url}")
            elif not target.exists():
                problems.append(f"broken link: {page.relative_to(root)} -> {url}")
    data = json.loads((root / "assets/data.json").read_text(encoding="utf-8"))
    for p in sorted(data_paths(data)):
        target = root / unquote(p.rstrip("/"))
        if not target.exists():
            problems.append(f"data points at a missing file: {p}")
        elif target.is_dir() and not (target / "index.html").exists():
            problems.append(f"data points at a folder without an index page: {p}")
    for asset in ("assets/app.js", "assets/shared.js", "assets/landing.css", "assets/landing.js", "assets/console.css",
                  "assets/console.js", "index.html"):
        text = (root / asset).read_text(encoding="utf-8")
        for m in re.finditer(r"""(?:url\(|fetch\(|src=|href=)\s*["']?(/[^/"'][^"')]*)""", text):
            problems.append(f"root-relative reference in {asset}: {m.group(1)}")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "_site"), help="output directory (default _site/)")
    ap.add_argument("--check", action="store_true", help="validate the built site and fail on any problem")
    args = ap.parse_args(argv)
    out = Path(args.out)
    summary = build(out)
    files = sum(1 for p in out.rglob("*") if p.is_file())
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"built {files} files ({size / 1e6:.1f} MB) into {out} from commit {summary['commit']}; "
          f"{summary['listings']} folder pages; {summary['rewritten_links']} links pointed at GitHub; "
          f"{'Git-tracked files only' if summary['tracked_only'] else 'not a Git checkout: copied the working tree'}")
    if args.check:
        problems = check(out)
        for p in problems:
            print("problem:", p)
        print(f"check: {len(problems)} problem(s)")
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
