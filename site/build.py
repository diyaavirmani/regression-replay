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
SITE_ASSETS = ["index.html", "assets/site.css", "assets/app.js", "assets/favicon.svg",
               "assets/fonts/PlusJakartaSans-latin.woff2", "assets/fonts/OFL.txt",
               "assets/review.css", "assets/review.js", "assets/replay.svg"]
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




def _load_coverage():
    """investigate/coverage.py uses only the standard library; it is loaded by path so the build needs no install."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("rr_coverage", ROOT / "src/regression_replay/investigate/coverage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COVERAGE = _load_coverage()
ISSUE_FIELDS = ("number", "title", "url", "recorded_state", "discovered_by", "discovery_label", "relationships", "ranks",
                "scores", "after_merge", "reproduction_info", "scenarios", "experiments", "counts", "planned", "observed",
                "valid_evidence", "coverage", "gaps", "controls_changed", "action", "secondary_actions", "reasons", "group",
                "flags", "reply")


# --------------------------------------------------------------------------------------------------------- helpers
def load(path: Path):
    return json.loads(path.read_text())


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout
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
    if start > 0 and lines[start - 1].strip().startswith("@"):
        start -= 1
    end = len(lines)
    for i in range(start + 2, len(lines)):
        s = lines[i].strip()
        if s.startswith("@Test") or (s.startswith("def ") and lines[i].startswith("def ")):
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
        "audit": [json.loads(x) for x in (d / "audit.jsonl").read_text().splitlines() if x.strip()][:40],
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
        text = p.read_text()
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
    coverage, regenerated = v2_coverage(d, base, inv, out, plan)
    runs = [(rel(p.parent) + "/", load(p)) for p in sorted((d / "executions").glob("*/run-*/run.json"))]
    return {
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
        "approvals": approvals, "coverage": coverage, "regenerated": regenerated,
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


def v2_coverage(d: Path, base: str, inv: dict, out: dict, plan: dict) -> tuple[dict, dict]:
    """The coverage summary and the regenerated drafts for one investigation. The committed regenerated/coverage.json
    must match a fresh computation from the recorded files, or the build stops: the dashboard never shows stale totals."""
    regen = d / "regenerated"
    if not (regen / "coverage.json").exists() or not (regen / "recommendations.json").exists():
        raise SystemExit(f"{rel(regen)} is missing; run python benchmarks/v2/regenerate.py")
    stored = load(regen / "coverage.json")
    recs = load(regen / "recommendations.json")["recommendations"]
    runs = [load(p) for p in sorted((d / "executions").glob("*/run-*/run.json"))]
    times = {i["number"]: i["recorded_state"].get("retrieved_at") for i in stored["issues"]}
    fresh = COVERAGE.summarise(inv, out, recs, runs, plan, times)
    if fresh["counts"] != stored["counts"] or [i["coverage"] for i in fresh["issues"]] != [i["coverage"] for i in stored["issues"]]:
        raise SystemExit(f"{rel(regen)} is stale; run python benchmarks/v2/regenerate.py")
    if fresh["checks"]:
        raise SystemExit(f"{rel(regen)}: inconsistent coverage: {'; '.join(fresh['checks'])}")
    drafts = {}
    for p in sorted((regen / "drafts").glob("issue-*.md")):
        text = re.sub(r"^(<!--.*?-->\s*)+", "", p.read_text(), flags=re.S)
        drafts[p.stem.split("-", 1)[1]] = {"text": text.strip(), "path": base + "regenerated/drafts/" + p.name}
    coverage = {"execution_status": stored["execution_status"], "counts": stored["counts"], "label": stored.get("label"),
                "issues": [{k: i.get(k) for k in ISSUE_FIELDS} for i in stored["issues"]]}
    regenerated = {"drafts": drafts, "folder": base + "regenerated/", "summary": base + "regenerated/summary.md",
                   "coverage": base + "regenerated/coverage.json", "recommendations": base + "regenerated/recommendations.json",
                   "label": stored.get("label")}
    return coverage, regenerated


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
    audit = [json.loads(x) for x in (d / "audit.jsonl").read_text().splitlines() if x.strip()]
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
    audit = (ROOT / "evidence" / BLOCKED_RUN / "audit.jsonl").read_text().splitlines()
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
    sie_src = (ROOT / "src/regression_replay/investigate/sie.py").read_text()
    rank_src = (ROOT / "src/regression_replay/ranking.py").read_text()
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
        lines = (ROOT / path).read_text().splitlines()
        line = next((i for i, text in enumerate(lines, 1) if re.search(pattern, text)), None)
        if line is None:
            raise SystemExit(f"model call site for {capability} not found in {path}; update CALL_SITES")
        out.append((path, line, what))
    return out


# --------------------------------------------------------------------------------------------------------- build
def build_data(info: dict) -> dict:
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
    ledger = [json.loads(x) for x in (ROOT / "evidence/v2/sie-budget.ledger.jsonl").read_text().splitlines() if x]
    # Use the same offline quick start as the reproduction guide. Never embed a live or spending command.
    guide = (ROOT / "docs/reproduce.md").read_text()
    command = guide.split("```bash\n", 1)[1].split("\n```", 1)[0]
    if "--sie recorded" not in command or "--offline" not in command or "--sie live" in command:
        raise ValueError("The first reproduction example must be the offline Click plan")
    return {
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
    }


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
        text = page.read_text()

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
            page.write_text(new_text)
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
                f'<title>{html.escape(relpath)} · Regression Replay evidence</title><style>{LISTING_CSS}</style></head>'
                f'<body><main><p class="crumbs">{" / ".join(crumbs)}</p><h1><code>{html.escape(relpath)}/</code></h1>'
                f'<p class="note">Recorded evidence, published as committed. '
                f'<a href="{tree_url(relpath, commit)}">View this folder on GitHub</a>.</p>'
                f'<table><thead><tr><th>Name</th><th>Size</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
                f'</main></body></html>')
        (d / "index.html").write_text(page)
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
    data = build_data(info)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=False)
    (out / "assets/data.js").write_text("window.RR_DATA = " + payload.replace("</", "<\\/") + ";\n")
    (out / "assets/data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    page = (out / "index.html").read_text()
    page = page.replace("{{BUILD_COMMIT}}", info["short"] or "unknown").replace(
        "{{BUILD_TREE_URL}}", info["tree_url"])
    (out / "index.html").write_text(page)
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


def check(out: Path) -> list[str]:
    problems = []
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
                if SECRET_TEXT.search(p.read_text(errors="replace")):
                    problems.append(f"credential-like text in {relp}")
    if total > 200 * 1024 * 1024:
        problems.append(f"artifact is {total / 1e6:.0f} MB; expected well under 200 MB")
    # every relative link in every page resolves inside the artifact, and no link escapes the project subpath
    for page in root.rglob("*.html"):
        text = page.read_text(errors="replace")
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
    data = json.loads((root / "assets/data.json").read_text())
    for p in sorted(data_paths(data)):
        target = root / unquote(p.rstrip("/"))
        if not target.exists():
            problems.append(f"data points at a missing file: {p}")
        elif target.is_dir() and not (target / "index.html").exists():
            problems.append(f"data points at a folder without an index page: {p}")
    for asset in ("assets/app.js", "assets/site.css", "assets/review.js", "assets/review.css", "index.html"):
        text = (root / asset).read_text()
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
