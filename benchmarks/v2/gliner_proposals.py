"""GLiNER stages measured as validated proposals, on the recorded GLiNER responses only (nothing is sent).

    python benchmarks/v2/gliner_proposals.py                 # write benchmarks/v2/gliner_proposals.json
    python benchmarks/v2/gliner_proposals.py --check         # exit 1 if it differs from a fresh computation
    python benchmarks/v2/gliner_proposals.py --refresh-tags  # rewrite benchmarks/v2/release_tags.json from the local
                                                             # clones in ../workspaces (git tag reads only)

Every recorded ``extraction.fields`` (GLiNER2) and ``classification.stance`` (GLiNER2.5-Decide) result of the
recorded V2 investigations becomes typed proposals (``regression_replay.investigate.proposals``). Each proposal is
validated against its source document (GitHub snapshots, read offline), its author and time, the repository's known
tags (``release_tags.json``, a committed snapshot of the clones' tags so the check needs no clone), the investigation's
known issues and the callables its own templates use. An accepted proposal is "new" only when the deterministic
extraction of the same issue did not already have it. Only a new accepted version can change a plan, and the file
says whether any did. A stance probability without a quote found by the deterministic rules is never evidence.

Kinds no recorded request produced (duplicate and contradiction) are listed as not measured, with the requests a
schema that asks for them would need. The extraction schema itself is not changed here: changing it changes every
recorded extraction request, so none of the recordings would match any more.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from regression_replay.investigate import proposals as P  # noqa: E402
from regression_replay.investigate.github import GitHub, parse_pr_url  # noqa: E402
from regression_replay.investigate.ingest import ingest_issue  # noqa: E402
from regression_replay.investigate.plan import InvestigationPlan  # noqa: E402
from regression_replay.investigate.sie import PRICE_PER_M_TOKENS, CREDIT_USD  # noqa: E402
from regression_replay.investigate.version_text import TagIndex  # noqa: E402
from regression_replay.investigate.workflow import FIELD_SCHEMA  # noqa: E402

OUT = "benchmarks/v2/gliner_proposals.json"
TAGS = "benchmarks/v2/release_tags.json"
RUNS = ("click-3030/after_merge", "click-3030/at_merge", "humanize-479/after_merge", "humanize-479/at_merge",
        "kestra-231/after_merge", "kestra-231/at_merge")
CLONES = {"click-3030": "click", "humanize-479": "humanize", "kestra-231": "plugin-mongodb"}
STAGES = ("extraction.fields", "classification.stance")
MAINTAINERS = ("MEMBER", "OWNER", "COLLABORATOR")
# What a schema asking for the kinds no recorded request produced would add to every extraction request.
EXTRA_FIELDS = {"duplicate_of": {"type": "array", "items": {"type": "string"},
                                 "description": "issue numbers this report says it duplicates, as written (#N)"},
                "contradicts": {"type": "string", "description": "a statement that the reported behaviour does not "
                                                                 "happen (cannot reproduce, works for me), quoted"}}


def read(rel: str):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def refresh_tags() -> int:
    out = {}
    for case, clone in CLONES.items():
        path = ROOT.parent / "workspaces" / clone
        fmt = "%(refname:short)\t%(creatordate:iso-strict)\t%(*objectname)\t%(objectname)"
        text = subprocess.run(["git", "-C", str(path), "for-each-ref", f"--format={fmt}", "refs/tags"], check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout
        rows = {}
        for line in text.splitlines():
            name, date, peeled, obj = line.split("\t")
            rows[name] = {"date": date, "sha": peeled or obj}
        out[case] = dict(sorted(rows.items()))
    (ROOT / TAGS).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {TAGS}")
    return 0


def _utc(ts: str) -> str:
    from datetime import datetime, timezone
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stripped(text: str) -> str:
    """The comment text the stance stage classified: quoted lines removed (as in workflow._sie_stances)."""
    return "\n".join(line for line in (text or "").splitlines() if not line.lstrip().startswith(">"))


def facts(scenarios: list[dict], issue: int, field: str) -> list:
    return [f for s in scenarios if s["id"].startswith(f"i{issue}_") for f in s.get(field) or []]


def known_versions(scenarios: list[dict], issue: int) -> set[str]:
    out = set()
    for f in facts(scenarios, issue, "reported_versions"):
        v = str(f["value"])
        out |= {v, TagIndex.number(v) or v}
    return out


def already_known(p: P.Proposal, scenarios: list[dict], stances: list[dict]) -> bool:
    """True when the deterministic extraction of the same issue already had what the proposal adds."""
    if p.kind == "version":
        return (TagIndex.number(p.value) or str(p.value).split()[-1]) in known_versions(scenarios, p.issue) or \
            p.value in known_versions(scenarios, p.issue)
    if p.kind in ("observed", "expected"):
        return bool(facts(scenarios, p.issue, p.kind))
    if p.kind == "invocation":
        return any(s["id"].startswith(f"i{p.issue}_") and s["extraction"].get("template") for s in scenarios)
    if p.kind == "fix_claim":
        return any(p.value in (st.get("fixed_by") or []) for st in stances)
    if p.kind == "intent":
        return any(st.get("url") == p.source_url and st.get("disputes_expected") for st in stances)
    return False


def measure(run: str, tags: dict) -> dict:
    case, perspective = run.split("/")
    inv = read(f"evidence/v2/{run}/investigation.json")
    owner, name, number = parse_pr_url(inv["pr_url"])
    cutoff = inv.get("cutoff")
    gh = GitHub(snapshot_dir=ROOT / "evidence" / "v2" / case / "github", offline=True, home=(owner, name))
    calls = {c["call_id"]: c for c in inv["sie"]["calls"]}
    scenarios = inv["scenarios"] + inv.get("other_scenarios", [])
    known_issues = ({c["number"] for c in inv["discovery"]["candidates"]} | {r["number"] for r in inv["related"]} |
                    {int(n) for n in inv["pr"]["explicit"]} | {number})
    allowed = {f["value"] for s in scenarios for f in s.get("component") or [] if f["field"] == "api"}
    visible_tags = {t for t, v in tags[case].items() if not cutoff or _utc(v["date"]) <= _utc(cutoff)}
    issues = sorted({r["issue"] for r in inv.get("sie_fields", []) + inv.get("sie_stances", [])})
    docs: dict[str, P.SourceDoc] = {}
    for n in issues:
        _, ds, _ = ingest_issue(gh, owner, name, n, cutoff, "-")
        for d in ds:
            docs[d.source.url] = P.SourceDoc(url=d.source.url, author=d.source.author,
                                             association=d.source.author_association, created_at=d.source.created_at,
                                             text=d.text or "")
    ctx = P.Context(docs=docs, cutoff=cutoff, tags=visible_tags, known_issues=known_issues, allowed_callables=allowed,
                    package=name)
    body_of = {n: next((d for u, d in docs.items() if re.search(rf"/issues/{n}$", u)), None) for n in issues}
    out_props: dict[str, list[P.Proposal]] = {s: [] for s in STAGES}
    for row in inv.get("sie_fields", []):
        doc = body_of[row["issue"]]
        out_props["extraction.fields"] += [P.validate(p, ctx) for p in
                                           P.from_fields(row["issue"], row["call"], row["fields"], doc)]
    for row in inv.get("sie_stances", []):
        doc = docs.get(row["url"])
        text = stripped(doc.text if doc else "")
        quote, refs = P.fix_quote(text) if row["label"] == "fixed" else (P.intent_quote(text), [])
        out_props["classification.stance"] += [P.validate(p, ctx) for p in
                                               P.from_stance(row["issue"], row["call"], row["label"], row["p"], doc,
                                                             rule_quote=quote, rule_refs=refs)] if doc else []
    stages = {}
    plan_path = ROOT / "evidence" / "v2" / run / "plan.json"
    plan = InvestigationPlan.model_validate_json(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else None
    plan_change = None
    new_versions: list[P.Proposal] = []
    for stage in STAGES:
        stage_calls = [c for c in calls.values() if c["stage"] == stage]
        props = out_props[stage]
        accepted = [p for p in props if p.status == "accepted"]
        new = [p for p in accepted if not already_known(p, scenarios, inv["stances"].get(str(p.issue), []))]
        new_versions += [p for p in new if p.kind in P.PLAN_FIELDS]
        reasons: dict[str, int] = {}
        for p in props:
            for r in p.reasons:
                key = re.sub(r"'[^']*'|#\d+|\d{4}-\d\d-\d\dT[\d:]+Z", "…", r)[:90]
                reasons[key] = reasons.get(key, 0) + 1
        stages[stage] = {
            "calls": {"recorded": len(stage_calls), "ok": sum(1 for c in stage_calls if c["status"] == "ok"),
                      "failed": sum(1 for c in stage_calls if c["status"] != "ok")},
            "labels_without_a_proposal_kind": (sum(1 for r in inv.get("sie_stances", []) if r["label"] not in P.STANCE_KINDS)
                                               if stage == "classification.stance" else 0),
            "proposals": len(props), "accepted": len(accepted), "rejected": len(props) - len(accepted),
            "accepted_known": len(accepted) - len(new), "accepted_new": len(new),
            "by_kind": {k: {"proposed": sum(1 for p in props if p.kind == k),
                            "accepted": sum(1 for p in accepted if p.kind == k),
                            "new": sum(1 for p in new if p.kind == k)} for k in P.KINDS if any(p.kind == k for p in props)},
            "rejection_reasons": dict(sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
            "new": [p.to_dict() for p in new],
        }
    if plan is not None:
        shas = {t: v["sha"] for t, v in tags[case].items()}
        _, change = P.plan_with(plan, new_versions, lambda v: shas.get(TagIndex(visible_tags).tag(TagIndex.number(v) or v)
                                                                       or v))
        plan_change = {k: change[k] for k in ("added_versions", "already_present", "needs_new_approval")}
    return {"case": case, "perspective": perspective, "stages": stages, "plan_change": plan_change,
            "plan": f"evidence/v2/{run}/plan.json" if plan is not None else None}


def not_measured(runs: dict) -> dict:
    """Requests a schema with the missing kinds would need: one extraction per selected report, as recorded."""
    extra = len(json.dumps({**FIELD_SCHEMA, "properties": {**FIELD_SCHEMA["properties"], **EXTRA_FIELDS}})) - \
        len(json.dumps(FIELD_SCHEMA))
    requests, chars = 0, 0
    for run in runs:
        inv = read(f"evidence/v2/{run}/investigation.json")
        for c in inv["sie"]["calls"]:
            if c["stage"] == "extraction.fields":
                requests += 1
                chars += c["input_chars"] + extra
    price = PRICE_PER_M_TOKENS["fastino/gliner2-large-v1"]
    return {"kinds": ["duplicate", "contradiction"],
            "why": "no recorded request asked for them: the recorded extraction schema has versions, trigger, observed, "
                   "expected and component, and the stance labels are disputes, fixed, confirms_bug, "
                   "asks_information and other",
            "pending": {"requests": requests, "input_chars": chars,
                        "estimated_credits": round(chars / 4 * price / 1e6 / CREDIT_USD, 1),
                        "model": "fastino/gliner2-large-v1",
                        "command": "add " + ", ".join(EXTRA_FIELDS) + " to FIELD_SCHEMA (investigate/workflow.py), then "
                                   "for each case: rr investigate <PR URL> --repo ../workspaces/<clone> --out <new dir> "
                                   "--snapshots evidence/v2/<case>/github --offline --sie live --sie-budget "
                                   "<approved budget.json> --sie-experimental --perspective <after_merge|at_merge>",
                        "runs": list(runs)}}


def build() -> dict:
    tags = read(TAGS)
    runs = {run: measure(run, tags) for run in RUNS}
    total_new = sum(r["stages"][s]["accepted_new"] for r in runs.values() for s in r["stages"])
    changed = any((r["plan_change"] or {}).get("needs_new_approval") for r in runs.values())
    return {"schema": "rr.gliner-proposals/1",
            "note": "recorded GLiNER responses only; nothing sent. A proposal is accepted only when quoted from its "
                    "source, by an allowed author, before the cutoff, about known refs, within the schema and (for an "
                    "invocation) an allowed experiment. Stance probabilities are recorded, never used to accept.",
            "sie_requests_sent": 0, "known_tags": TAGS,
            "cases": runs, "accepted_new_total": total_new, "changed_a_plan": changed,
            "recommendation": ("keep experimental: the validated proposals added nothing the deterministic extraction "
                               "did not already have, and changed no plan" if total_new == 0 else
                               "keep experimental, opt-in: validated proposals added "
                               f"{total_new} item(s) the deterministic extraction lacked"
                               + ("; a plan changed, which needs a new approval" if changed else "; no plan changed")),
            "not_measured": not_measured(runs)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--refresh-tags", action="store_true")
    args = ap.parse_args(argv)
    if args.refresh_tags:
        return refresh_tags()
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    path = ROOT / OUT
    if args.check:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            print(f"{OUT} differs from a fresh computation; run python benchmarks/v2/gliner_proposals.py")
            return 1
        print(f"{OUT} matches a fresh computation")
        return 0
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
