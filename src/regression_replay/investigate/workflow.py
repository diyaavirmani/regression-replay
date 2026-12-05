"""The V2 investigation workflow: "Can we close this issue?"

    investigate  read the PR and related issues (read-only), discover and rank related issues, extract
                 scenarios with provenance, ask SIE to assist where configured, resolve versions to SHAs,
                 generate experiments and write a plan for human approval. Nothing executes here.
    execute      after approval: run the approved experiments on every version, in fresh containers.
    finalize     compute outcomes, contrasts, backport findings and recommendations; write the report.
"""
from __future__ import annotations

import dataclasses
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from ..gitrepo import Repo
from ..models import digest
from ..policy import AuditLog, Policy
from . import discovery as disc
from .experiments import generate
from .extract import extract_issue, extract_pr
from .github import GitHub, parse_pr_url
from .ingest import fetch_permalink, historical_view, ingest_issue, ingest_pr, permalinks
from .models import RelatedIssue, Scenario, VersionRef
from .plan import InvestigationPlan
from .public_refs import PublicRefs
from .sie import SieService
from .templates import TEST_FILE, render
from .versions import commit_date, is_ancestor, resolve_ref

STANCE_CRITERIA = {
    "disputes": "says the reported behaviour is intended, unsupported, or not a bug",
    "fixed": "says a change fixed it or will fix it",
    "confirms_bug": "agrees it is a bug that needs fixing",
    "asks_information": "asks the reporter for more information",
    "other": "anything else",
}
FIELD_SCHEMA = {"type": "object", "properties": {
    "component": {"type": "string", "description": "the library function, option or feature involved"},
    "observed": {"type": "string", "description": "what actually happens"},
    "expected": {"type": "string", "description": "what the reporter expected to happen"},
    "trigger": {"type": "string", "description": "the input or action that triggers the problem"},
    "versions": {"type": "array", "items": {"type": "string"}, "description": "library versions mentioned"}}}


# Files and folders an investigation writes. Their presence means --out already holds results.
RESULT_FILES = ("investigation.json", "plan.json", "test_rr_scenarios.py", "approvals.json", "outcomes.json",
                "executions", "drafts", "report.html", "report.md", "audit.jsonl")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def list_tags(repo: Repo) -> set[str]:
    out = subprocess.run(["git", "-C", str(repo.path), "tag", "--list"], capture_output=True, text=True).stdout
    return {t.strip() for t in out.splitlines() if t.strip()}


def reproduction_info(scenarios: list[Scenario]) -> str:
    if any(s.extraction.get("template") and not any("cannot express" in m for m in s.missing)
           and s.extraction.get("bad_versions") for s in scenarios):
        return "sufficient"
    if any(s.extraction.get("template") or s.extraction.get("bad_versions") for s in scenarios):
        return "partial"
    return "insufficient"


def _sie_stances(sie: SieService, docs_by_issue: dict[int, list], scenarios: list[Scenario], limit: int = 24) -> list[dict]:
    """SIE classifies maintainer comments. It can only add caution: a dispute it finds that the deterministic
    rules missed adds a clarification question; it never by itself supports closing an issue."""
    rows, used = [], 0
    for number, docs in docs_by_issue.items():
        for d in docs[1:]:
            if d.source.author_association not in ("MEMBER", "OWNER", "COLLABORATOR") or used >= limit:
                continue
            used += 1
            text = "\n".join(line for line in (d.text or "").splitlines() if not line.lstrip().startswith(">"))
            probs, call = sie.decide("classification.stance", text, "stance",
                                     "How does this maintainer comment respond to the issue report?", STANCE_CRITERIA,
                                     purpose=f"classify a maintainer comment on #{number}")
            if probs is None:
                continue
            label = max(probs, key=probs.get)
            rows.append({"issue": number, "url": d.source.url, "label": label, "p": round(probs[label], 3), "call": call.call_id})
            if label == "disputes" and probs[label] >= 0.5:
                touched = []
                for sc in scenarios:
                    if sc.id.startswith(f"i{number}_") and sc.extraction.get("origin") == "report" and not sc.extraction.get("disputed"):
                        sc.extraction["sie_disputed"] = {"p": round(probs[label], 3), "url": d.source.url}
                        sc.questions.append("SIE classified a maintainer comment as disputing the expected behaviour "
                                            f"(p={probs[label]:.2f}); please confirm the intended behaviour.")
                        touched.append(sc.id)
                sie.note(call, f"classified as 'disputes' (p={probs[label]:.2f}); added a clarification question to "
                               + (", ".join(touched) or "no scenario (already disputed by the rules)"))
            else:
                sie.note(call, f"classified as '{label}' (p={probs[label]:.2f}); no change")
    return rows


def _sie_fields(sie: SieService, issue_docs: dict[int, list], scenarios: list[Scenario]) -> list[dict]:
    """SIE structured extraction of report fields. A value is kept only when it appears verbatim in the report
    (grounding check); kept values fill empty observed/expected/component fields as ``inferred`` facts."""
    from .models import Fact
    rows = []
    for number, docs in issue_docs.items():
        body = docs[0]
        data, call = sie.extract_fields("extraction.fields", body.text or "", FIELD_SCHEMA, purpose=f"extract report fields from #{number}")
        if data is None:
            continue
        grounded = {k: v for k, v in data.items() if isinstance(v, str) and v.strip() and v.strip()[:60] in (body.text or "")}
        rows.append({"issue": number, "fields": data, "grounded": sorted(grounded), "call": call.call_id})
        filled = []
        for sc in scenarios:
            if not sc.id.startswith(f"i{number}_") or sc.extraction.get("origin") != "report":
                continue
            for name in ("observed", "expected", "component", "trigger"):
                if name in grounded and not getattr(sc, name):
                    getattr(sc, name).append(Fact(field=name, value=grounded[name][:300], basis="inferred",
                                                  source_url=body.source.url, quote="SIE structured extraction (grounded)"))
                    filled.append(f"{sc.id}.{name}")
        sie.note(call, f"{len(grounded)} of {len(data)} fields grounded in the text; filled " + (", ".join(filled[:6]) or "nothing new"))
    return rows


def investigate(pr_url: str, repo_path: Path, out: Path, perspective: str = "after_merge", cutoff: str | None = None,
                release_tags: list[str] = (), max_issues: int = 6, max_related: int = 30, sie: SieService | None = None,
                offline: bool = False, snapshots: Path | None = None, profile=None, repeats: int = 2, max_repeats: int = 2,
                time_budget_s: int = 900, v1_runs: list[Path] = (), log=print) -> dict:
    owner, name, number = parse_pr_url(pr_url)
    leftovers = [n for n in RESULT_FILES if (out / n).exists()]
    if leftovers:
        raise ValueError(f"{out} already holds an investigation ({', '.join(leftovers[:4])}); use a new --out so "
                         "earlier and new results are never mixed (saved GitHub snapshots and SIE recordings may be "
                         "reused through --snapshots and --sie-store)")
    out.mkdir(parents=True, exist_ok=True)
    gh = GitHub(snapshot_dir=snapshots or out / "github", offline=offline, home=(owner, name))
    public = PublicRefs((snapshots or out / "github").parent / "public-refs", offline=offline)
    audit = AuditLog(out / "audit.jsonl", f"{name}-{number}")
    policy = Policy(audit)
    sie = sie or SieService("off", None)
    retrieved = _now()
    for tool in ("read_github", "search_issues", "extract_scenarios", "generate_experiment", "read_public_reference"):
        policy.authorize(tool)
    if sie.enabled():
        sie.list_models()
    raw = gh.pull(owner, name, number)
    if perspective == "at_merge" and not cutoff:
        cutoff = raw.get("merged_at") or raw.get("created_at")
    pr = ingest_pr(gh, owner, name, number, cutoff if perspective == "at_merge" else None, retrieved)
    log(f"PR #{number}: {pr.title} (merged {pr.merged_at}); {len(pr.explicit)} explicit references")
    d = disc.gather(gh, pr, cutoff if perspective == "at_merge" else None, 45, 30, retrieved)
    disc.rank(d, pr, sie)
    disc.relate(d, pr, max_related)
    log(f"discovery: {len(d.candidates)} candidates, {len(d.related)} related ({d.strategy})")
    repo = Repo(repo_path)
    tags = list_tags(repo)
    issue_docs, events, scenarios, stances, linked_docs = {}, {}, [], {}, {}
    extraction_errors: dict[int, str] = {}
    history: dict[int, dict] = {}
    queue = list(d.related)
    seen: set[int] = set()
    while queue:
        rel = queue.pop(0)
        if rel.number in seen:
            continue
        seen.add(rel.number)
        issue, docs, evs = ingest_issue(gh, owner, name, rel.number, cutoff if perspective == "at_merge" else None, retrieved)
        issue_docs[rel.number], events[rel.number] = docs, evs
        title = rel.title
        if perspective == "at_merge" and cutoff:
            history[rel.number] = historical_view(gh, owner, name, rel.number, issue, cutoff)
            title = history[rel.number]["title"] or rel.title
        urls = list(dict.fromkeys(u for doc in docs if doc.source.author_association not in ("MEMBER", "OWNER", "COLLABORATOR")
                                  for u in permalinks(doc.text)))[:6]
        linked = [x for u in urls for x in [fetch_permalink(gh, u, retrieved, public=public, home=(owner, name))] if x]
        linked_docs[rel.number] = linked
        try:
            scs, st = extract_issue(rel.number, title, docs, linked, perspective, _package(profile, name),
                                    tags, rel.author)
        except (RecursionError, MemoryError, TypeError, ValueError) as exc:
            # hostile or malformed report text: this issue gets no scenarios, the investigation continues
            scs, st = [], []
            extraction_errors[rel.number] = f"{type(exc).__name__}: {str(exc)[:160]}"
            log(f"  #{rel.number}: report text could not be parsed safely ({type(exc).__name__}); no scenarios")
        scenarios += scs
        stances[rel.number] = st
        strong = any(k in " ".join(rel.relationships) for k in ("closing keyword", "cross-referenced"))
        if rel in d.related and strong:
            for n in disc.add_linked(d, pr, rel.number, evs, gh, cutoff if perspective == "at_merge" else None):
                queue.append(next(r for r in d.related if r.number == n))
    for ref in public.records:
        audit.record("read_public_reference", "permitted" if ref["status"] == "used" else "denied", "not required",
                     ref["reason"], result=ref["status"], inputs={"url": ref["url"], "access": "anonymous"})
    by_issue: dict[int, list[Scenario]] = {}
    for sc in scenarios:
        by_issue.setdefault(int(sc.id[1:].split("_")[0]), []).append(sc)
    related = [r.model_copy(update={"reproduction_info": reproduction_info(by_issue.get(r.number, [])),
                                    "reported_symptom": _symptom(issue_docs.get(r.number)),
                                    **_as_of_cutoff(history.get(r.number), perspective)}) for r in d.related]
    since = _last_release_before(repo, tags, pr.merged_at or retrieved)
    related.sort(key=lambda r: disc.priority(r, since))
    selected = select_issues(related, since, max_issues)
    sel_docs = {n: issue_docs[n] for n in selected if n in issue_docs}
    sel_scen = [s for n in selected for s in by_issue.get(n, [])]
    # Experimental, opt-in (--sie-experimental): measured on the three cases, neither stage changed a decision.
    experimental = (sie.enabled() or sie.mode == "plan") and sie.experimental
    sie_fields = _sie_fields(sie, sel_docs, sel_scen) if experimental else []
    sie_stance = _sie_stances(sie, sel_docs, sel_scen) if experimental else []
    # PR-derived scenarios (the PR's own new test rows) when the PR changed tests
    pr_scen: list[Scenario] = []
    if pr.merge_sha and profile is not None:
        tests = {f["filename"]: repo.show(pr.merge_sha, f["filename"]) or "" for f in pr.files
                 if f["filename"].endswith(".py") and "test" in f["filename"].lower()}
        pr_scen = extract_pr(pr, _package(profile, name), tests, None)
    test_matches = _match_tests(sie, pr, sel_scen + pr_scen)
    versions = _versions(repo, pr, release_tags, sel_scen)
    labels = {v.label for v in versions}
    gen = generate(sel_scen + pr_scen, labels, _package(profile, name))
    test_source = render(gen.specs, _package(profile, name)) if gen.specs else ""
    record = {
        "schema": "regression-replay/v2-investigation", "created_at": retrieved, "pr_url": pr_url,
        "repository": f"{owner}/{name}", "perspective": perspective, "cutoff": cutoff,
        "pr": {"number": pr.number, "title": pr.title, "author": pr.author, "created_at": pr.created_at,
               "merged_at": pr.merged_at, "merge_sha": pr.merge_sha, "base_sha": pr.base_sha,
               "files": [f["filename"] for f in pr.files], "symbols": pr.symbols, "explicit": pr.explicit},
        "discovery": {"strategy": d.strategy, "queries": d.queries, "candidates": d.candidates,
                      "excluded_after_cutoff": d.excluded_after_cutoff, "skipped_pull_requests": d.skipped_pull_requests,
                      "notes": d.notes},
        "related": [r.model_dump() for r in related], "selected": selected,
        "scenarios": [s.model_dump() for s in sel_scen + pr_scen],
        "other_scenarios": [s.model_dump() for s in scenarios if s not in sel_scen],
        "stances": {str(k): v for k, v in stances.items()}, "events": {str(k): v for k, v in events.items()},
        "sie_fields": sie_fields, "sie_stances": sie_stance, "test_matches": test_matches,
        "v1_evidence": _v1_evidence(v1_runs),
        "experiments": [e.model_dump() for e in gen.specs], "not_executed": gen.not_executed,
        "same_configuration": gen.same_configuration, "contrast_pairs": gen.contrast_pairs,
        "versions": [v.model_dump() for v in versions],
        "github_requests": len(gh.requests), "github_from_snapshot": sum(1 for r in gh.requests if r.get("from") == "snapshot"),
        "external_references": public.records, "extraction_errors": {str(k): v for k, v in extraction_errors.items()},
    }
    plan = None
    if gen.specs and profile is not None:
        from ..adapters import pytest_adapter
        plan = InvestigationPlan(investigation_id=f"{name}-{number}", created_at=retrieved, repository=f"{owner}/{name}",
                                 repository_url=f"https://github.com/{owner}/{name}", pr_url=pr_url, perspective=perspective,
                                 package=_package(profile, name), versions=versions, experiments=gen.specs, test_file=TEST_FILE,
                                 test_file_sha256=digest(test_source), image=profile.runtime.image,
                                 profile_fingerprint=profile.fingerprint(), cache_volume=profile.runtime.cache_volume, limits=dataclasses.asdict(pytest_adapter.limits(profile)),
                                 repeats=repeats, max_repeats=max_repeats, time_budget_s=time_budget_s,
                                 notes=["every version is an immutable commit SHA", "network: none during execution"])
        (out / "plan.json").write_text(plan.model_dump_json(indent=2))
        (out / "test_rr_scenarios.py").write_text(test_source)
        record["plan"] = {"scope_digest": digest(plan.scope()), "executions_max": plan.max_executions}
    record["sie"] = {"summary": sie.summary(), "calls": [c.model_dump() for c in sie.calls]}
    (out / "investigation.json").write_text(json.dumps(record, indent=1, default=str))
    return record


def select_issues(related: list[RelatedIssue], since: str | None, max_issues: int) -> list[int]:
    """Alternate between reports opened after the merge (does the fix hold? did it cause new reports?) and the
    issues the PR links (did it fix them?), so neither group crowds out the other; then fill with the rest.
    Issues without enough reproduction information are skipped unless a closing keyword links them."""
    usable = [r for r in related if r.reproduction_info != "insufficient"]
    after = [r for r in usable if r.after_merge]
    linked = [r for r in usable if not r.after_merge and disc.priority(r, since)[0] <= 2]
    rest = [r for r in usable if r not in after and r not in linked]
    picked: list[int] = []
    while (after or linked) and len(picked) < max_issues:
        for group in (after, linked):
            if group and len(picked) < max_issues:
                picked.append(group.pop(0).number)
    picked += [r.number for r in rest][:max(0, max_issues - len(picked))]
    picked += [r.number for r in related if r.number not in picked and any("closing keyword" in x for x in r.relationships)][:2]
    return picked


def _last_release_before(repo: Repo, tags: set[str], when: str) -> str | None:
    """Commit date of the newest version-like tag dated before ``when`` (used to find recent reports)."""
    dated = []
    for t in tags:
        if re.match(r"^v?\d+\.\d+(\.\d+)?$", t):
            sha = resolve_ref(repo, t)
            date = commit_date(repo, sha)
            if date and _utc(date) <= _utc(when):
                dated.append(_utc(date))
    return max(dated) if dated else None


def _utc(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


TEST_DEF = re.compile(r"^\+\s*(?:(?:public|private|protected)\s+)?void\s+(\w+)\s*\(|^\+\s*(?:async\s+)?def\s+(test_\w+)\s*\(")


def added_tests(pr) -> list[dict]:
    out = []
    for f in pr.files:
        if "test" not in f["filename"].lower():
            continue
        for line in (f.get("patch") or "").splitlines():
            m = TEST_DEF.match(line)
            if m:
                out.append({"file": f["filename"], "name": m.group(1) or m.group(2)})
    return out


def _words(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|_", " ", name).lower()


def _match_tests(sie: SieService, pr, scenarios: list[Scenario]) -> list[dict]:
    """Match scenarios that the templates cannot run to tests the PR added (which the V1 engine can run).
    SIE rerank decides at the cookbook threshold; BM25 is the labelled fallback."""
    from ..ranking import bm25_scores
    from .sie import RERANK_THRESHOLD
    tests = added_tests(pr)
    todo = [s for s in scenarios if s.extraction.get("template") is None and s.extraction.get("record") is not None]
    if not tests or not todo:
        return []
    docs = {t["name"]: _words(t["name"]) for t in tests}
    rows = []
    for sc in todo:
        query = sc.title + " " + " ".join(str(f.value) for f in sc.observed)
        bm = sorted(bm25_scores(query, docs), key=lambda kv: -kv[1])
        scores, call = sie.score("execution.test_matching", query, list(docs.items()),
                                 "Does this test check the behaviour described by the data record and its observed result?",
                                 purpose=f"match {sc.id} to the PR's tests")
        best = max(scores.items(), key=lambda kv: kv[1]) if scores else None
        covered = best[0] if best and best[1] >= RERANK_THRESHOLD else None
        if scores:
            sie.note(call, f"{sc.id}: " + (f"matched {covered} ({best[1]:.2f})" if covered else
                                         f"no test at or above {RERANK_THRESHOLD} (best {best[1]:.2f}); add a regression test"))
        sc.extraction["test_match"] = {"test": covered, "strategy": "sie" if scores else "bm25",
                                       "best_sie": round(best[1], 3) if best else None,
                                       "bm25_top": bm[0][0] if bm and bm[0][1] > 0 else None}
        rows.append({"scenario": sc.id, **sc.extraction["test_match"]})
    return rows


def _v1_evidence(run_dirs) -> list[dict]:
    """Recorded V1 runs supplied by the operator, shown as historical evidence (never re-scored)."""
    out = []
    for d in run_dirs:
        p = Path(d) / "report.json"
        if not p.exists():
            continue
        r = json.loads(p.read_text())
        out.append({"run_id": r.get("run_id"), "state": r.get("state"), "verdict": r.get("final_verdict"),
                    "headline": r.get("headline", "")[:240], "dir": str(d), "label": "historical (V1 recorded run)"})
    return out


def _as_of_cutoff(view: dict | None, perspective: str) -> dict:
    """Under at_merge, an issue's state and title are what the timeline says they were at the cutoff (or unknown),
    never today's values."""
    if perspective != "at_merge":
        return {}
    if not view:
        return {"state": "unknown", "closed_at": None,
                "historical": {"state_basis": "the issue was not read, so its state at the cutoff is unknown"}}
    out = {"state": view["state"], "closed_at": view["closed_at"], "historical": view}
    if view.get("title"):
        out["title"] = view["title"]
    return out


def _package(profile, fallback: str) -> str:
    return (profile.adapter.package if profile is not None and profile.adapter.package else fallback)


def _symptom(docs) -> str:
    if not docs:
        return ""
    text = re.sub(r"```.*?```", " ", docs[0].text or "", flags=re.S)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    first = next((s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) > 20 and not s.strip().startswith("#")), "")
    return first[:240]


def _versions(repo: Repo, pr, release_tags, scenarios: list[Scenario]) -> list[VersionRef]:
    """Requested releases, versions the reports name as bad or good, the PR's pre-fix parent and its merge
    commit, and up to two commit SHAs the reports cite. Everything is resolved to a commit SHA."""
    fix = repo.resolve(pr.merge_sha)
    parents = subprocess.run(["git", "-C", str(repo.path), "rev-parse", f"{fix}^1"], capture_output=True, text=True).stdout.strip()
    pre = repo.resolve(parents or pr.base_sha)
    tags = set(release_tags)
    for sc in scenarios:
        tags |= {v for v in sc.extraction.get("bad_versions", []) + sc.extraction.get("good_versions", [])
                 if re.match(r"^\d", v)}
    refs: dict[str, VersionRef] = {}
    for tag in sorted(tags):
        try:
            sha = resolve_ref(repo, tag)
        except Exception:  # noqa: BLE001 - a version the local clone does not have is skipped and reported
            continue
        refs[tag] = VersionRef(label=tag, ref=f"refs/tags/{tag}", sha=sha, kind="release", date=commit_date(repo, sha),
                               contains_fix=is_ancestor(repo, fix, sha))
    refs["pre-fix"] = VersionRef(label="pre-fix", ref=pre, sha=pre, kind="pre_fix", date=commit_date(repo, pre), contains_fix=False)
    refs["fix"] = VersionRef(label="fix", ref=fix, sha=fix, kind="fix", date=commit_date(repo, fix), contains_fix=True)
    cited = []
    for sc in scenarios:
        cited += [s for s in sc.extraction.get("reported_shas", []) if s not in cited]
    for sha in cited[:2]:
        try:
            full = repo.resolve(sha)
        except Exception:  # noqa: BLE001
            continue
        label = f"reported-{full[:8]}"
        refs[label] = VersionRef(label=label, ref=full, sha=full, kind="reported", date=commit_date(repo, full),
                                 contains_fix=is_ancestor(repo, fix, full))
    return sorted(refs.values(), key=lambda v: (v.date, v.label))
