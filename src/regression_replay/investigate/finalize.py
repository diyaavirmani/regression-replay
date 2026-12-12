"""Outcomes, contrasts, claim checks, backport findings and maintainer recommendations from recorded runs.

Everything here is deterministic. Recommendations are advisory text for a maintainer; draft responses are
written to local files and never posted. A closure recommendation needs executed evidence for every
report-derived scenario of that issue: SIE results can widen the investigation or add caution, but never
produce a closure recommendation on their own.

Coverage comes first: ``decision.ledger`` matches every recorded observation to an approved experiment, version and
repeat and rejects stale, duplicate, conflicting and out-of-scope evidence; outcomes are computed from the accepted
evidence only, and the per-issue recommendations, drafts, ``outcomes.json`` and ``decision.json`` all come from the
same decision record (decision.py). The ledger reads the raw run.json objects (``decision.read_runs``), exactly as the
report, the regeneration script and the dashboard build do; only the runs it accepts are then read as ExecutionRun.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..gitrepo import Repo
from .models import (BackportFinding, Contrast, ExecutionRun, Expectation, ExperimentSpec, Recommendation, ScenarioOutcome,
                     VersionRef)
from . import coverage as coverage_mod
from . import decision as decision_mod
from .coverage import reason_category
from .outcomes import comparison_key, contrast_finding, measured, same_behaviour, scenario_outcome
from .replies import DRAFT_NOTE, compose
from .versions import backport_findings


def claim_checks(scenario: dict, spec: ExperimentSpec, runs: list[ExecutionRun]) -> list[dict]:
    """Compare what the reporter said a version returned with what was measured on that version. Values are
    compared as values with their types (``returns 1`` is not confirmed by a measured ``returns 10``)."""
    out = []
    for c in scenario.get("extraction", {}).get("claims", []):
        obs = [o for r in runs if r.version == c["version"] for o in r.observations if o.experiment_id == spec.id]
        found = {comparison_key(m): m for m in (measured(o) for o in obs) if m is not None}
        if c.get("exception"):
            stated_e = Expectation(kind="raises", exception=c["exception"])
            stated = f"raises {c['exception']}"
        else:
            stated_e = Expectation(kind="equals", value=c["value"], type_name=c.get("type_name"))
            stated = f"returns {c['value']!r} ({c.get('type_name')})"
        if not obs:
            verdict = "not measured (version not run)"
        elif len(found) != 1:
            verdict = "not measured consistently"
        else:
            verdict = "confirmed" if same_behaviour(stated_e, next(iter(found.values()))) else "differs"
        out.append({"version": c["version"], "subject": c["subject"], "stated": stated,
                    "measured": sorted(m.describe() for m in found.values()),
                    "verdict": verdict, "quote": c.get("quote", ""), "source_url": c.get("source_url", "")})
    return out


def _read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def finalize(inv_dir: Path, repo: Repo) -> dict:
    record = json.loads((inv_dir / "investigation.json").read_text(encoding="utf-8"))
    # the recorded files are the evidence: the raw run.json objects, checked strictly by the ledger (never coerced)
    raw, folders = decision_mod.read_runs(inv_dir)
    plan = _read(inv_dir / "plan.json", {})
    led = decision_mod.ledger(record, plan, raw, _read(inv_dir / "approvals.json", []), folders=folders)
    # outcomes are computed from accepted evidence only: rejected runs and duplicate copies never count, and every
    # accepted run is a well-formed record, so reading it as an ExecutionRun changes nothing
    runs = [ExecutionRun.model_validate(r, strict=True) for r in decision_mod.accepted_runs(raw, led)]
    versions = [VersionRef.model_validate(v) for v in record["versions"]]
    specs = [ExperimentSpec.model_validate(e) for e in record["experiments"]]
    scen = {s["id"]: s for s in record["scenarios"]}
    outcomes: list[ScenarioOutcome] = []
    executed = bool(runs)
    for spec in specs:
        if spec.role == "contrast":
            continue
        o = scenario_outcome(spec, versions, runs)
        if spec.scenario_id in scen:
            o = o.model_copy(update={"claim_checks": claim_checks(scen[spec.scenario_id], spec, runs)})
        outcomes.append(o)
    for sid, why in record["not_executed"].items():
        outcomes.append(ScenarioOutcome(scenario_id=sid, experiment_id=None, outcome="NOT_EXECUTED", reasons=[why]))
    by_id = {s.id: s for s in specs}
    contrasts = []
    for pair in record.get("contrast_pairs", []):
        left, variant = by_id[pair["experiments"][0]], by_id[pair["experiments"][1]]
        changed, text = contrast_finding(left, variant, versions, runs) if executed else (None, "not executed")
        contrasts.append(Contrast(left=pair["left"], right=pair["right"], field=pair["field"], left_value=pair["left_value"],
                                  right_value=pair["right_value"], experiments=pair["experiments"], finding=text,
                                  behaviour_changed=changed))
    backport: list[BackportFinding] = []
    fix = next((v for v in versions if v.kind == "fix"), None)
    pre = next((v for v in versions if v.kind == "pre_fix"), None)
    if fix and pre and executed:
        production = [f for f in record["pr"]["files"] if f.endswith(".py") and "test" not in f.lower() and not f.startswith("docs")]
        # Only scenarios whose symptom and expected behaviour are defined and distinct count towards a release's
        # symptom tally; a NOT_REPRODUCED or NEEDS_CLARIFICATION scenario says nothing about whether a release is affected.
        scenario_outcomes = [o for o in outcomes if o.experiment_id and by_id[o.experiment_id].role == "scenario"
                             and o.outcome not in ("NOT_REPRODUCED", "NEEDS_CLARIFICATION")]
        backport = backport_findings(repo, versions, fix.sha, pre.sha, production, scenario_outcomes)
    synthetic = decision_mod.synthetic_marker(inv_dir)
    d = decide(record, outcomes, backport, contrasts, plan, raw, led, synthetic=synthetic)
    dec, cov = d["decision"], d["coverage"]
    result = {"executed": executed, "runs": len(raw), "outcomes": d["outcomes"],
              "contrasts": [c.model_dump() for c in contrasts], "backport": [b.model_dump() for b in backport],
              "recommendations": d["recommendations"]}
    for r in result["recommendations"]:
        main = _main(result["recommendations"], r["issue"])
        r["draft_response"] = d["replies"][r["issue"]]["text"] if r is main and r["issue"] in d["replies"] else ""
    result["coverage"] = {"execution_status": cov["execution_status"], "counts": cov["counts"], "checks": cov["checks"]}
    result["decision"] = {"path": "decision.json", "schema": dec["schema"], "scope_status": dec["scope_status"],
                          "execution_status": dec["execution"]["status"], "incomplete_issues": dec["incomplete_issues"],
                          "counts": dec["counts"], "synthetic": synthetic}
    (inv_dir / "decision.json").write_text(decision_mod.dumps(dec), encoding="utf-8", newline="\n")
    (inv_dir / "outcomes.json").write_text(json.dumps(result, indent=1), encoding="utf-8", newline="\n")
    drafts = inv_dir / "drafts"
    drafts.mkdir(exist_ok=True)
    label = f"<!-- Synthetic counterfactual: {synthetic['label']}. Not recorded evidence. -->\n" if synthetic else ""
    for number, reply in d["replies"].items():
        (drafts / f"issue-{number}.md").write_text(f"<!-- {DRAFT_NOTE} -->\n{label}\n{reply['text']}", encoding="utf-8",
                                                  newline="\n")
    return result


def _main(recs: list[dict], issue) -> dict | None:
    """The first recommendation for an issue is its main one; follow-ups for the same issue come after it."""
    return next((r for r in recs if r.get("issue") == issue), None) if issue is not None else None


def decide(record: dict, outcomes: list[ScenarioOutcome], backport: list[BackportFinding], contrasts: list[Contrast],
           plan: dict | None, runs: list[dict], ledger: dict, synthetic: dict | None = None, link=None,
           retrieved: dict | None = None) -> dict:
    """The one decision path, shared by finalize, the report and the regeneration script: evidence ledger ->
    recommendations -> decision record -> coverage and drafts. ``runs`` are the recorded run dicts and ``ledger`` is
    ``decision.ledger`` over them; ``outcomes`` are the scenario outcomes computed from the ledger's accepted runs
    (or, when regenerating, the recorded ones). Nothing is written here."""
    specs = {e["id"]: ExperimentSpec.model_validate(e) for e in record["experiments"]}
    recs = [r.model_dump() for r in recommendations(record, outcomes, specs, backport, contrasts, ledger)]
    dicts = [o.model_dump() for o in outcomes]
    dec = decision_mod.build(record, ledger, dicts, recs, synthetic)
    replies, cov = draft_replies(record, {"outcomes": dicts, "recommendations": recs}, runs, plan, dec, ledger, link, retrieved)
    return {"outcomes": dicts, "recommendations": recs, "decision": dec, "coverage": cov, "replies": replies}


def draft_replies(record: dict, result: dict, runs: list[dict], plan: dict | None, decision: dict, ledger: dict,
                  link=None, retrieved: dict | None = None) -> tuple[dict[int, dict], dict]:
    """Evidence-aware drafts for every selected issue, each written from that issue's entry in the decision record
    (status, actual repeat counts, contradictions), and the coverage they were written from."""
    cov = coverage_mod.summarise(record, result, result["recommendations"], runs, plan, retrieved, ledger=ledger)
    by_number = {i["number"]: i for i in decision["issues"]}
    replies = {i["number"]: compose(i, record, result["outcomes"], ledger["execution"]["accepted_runs"], link,
                                    decision=by_number[i["number"]], synthetic=decision.get("synthetic"),
                                    checks_skipped=decision.get("checks_skipped"))
               for i in cov["issues"]}
    return replies, cov


def recommendations(record: dict, outcomes: list[ScenarioOutcome], specs: dict[str, ExperimentSpec],
                    backport: list[BackportFinding], contrasts: list[Contrast], evidence: dict) -> list[Recommendation]:
    """The main recommendation per selected issue comes from ``decision.assess_issue``, the same function the
    decision record uses. ``evidence`` is the ledger (``decision.ledger``) and is required: incomplete required evidence
    withholds closure for that issue only, and no recommendation is made without it."""
    dicts = [o.model_dump() for o in outcomes]
    recs: list[Recommendation] = []
    for number in record["selected"]:
        mine = [o for o in outcomes if o.scenario_id.startswith(f"i{number}_")
                and (o.experiment_id is None or specs[o.experiment_id].role == "scenario")]
        ev = decision_mod.issue_evidence(number, evidence, record.get("versions"))
        a = decision_mod.assess_issue(number, record, dicts, ev, {k: v.role for k, v in specs.items()})
        action, ids = a["action"], [o.scenario_id for o in mine]
        controls = [o for o in outcomes if o.scenario_id.startswith(f"i{number}_") and o.experiment_id
                    and specs[o.experiment_id].role == "control"]
        changed = [o for o in controls if o.changed_by_pr]
        recs.append(Recommendation(issue=number, scenario_ids=ids, action=action, reasons=a["reasons"][:6]))
        if changed:
            recs.append(Recommendation(issue=number, scenario_ids=[o.scenario_id for o in changed],
                                       action="Review a behaviour change introduced by the PR",
                                       reasons=[f"{o.experiment_id}: {o.changed_by_pr}" for o in changed][:4]))
        uncovered = [o for o in mine if o.outcome == "NOT_EXECUTED" and not o.experiment_id
                     and any(reason_category(r) in ("unsupported_configuration", "unsupported_project") for r in o.reasons)]
        if uncovered and action != "Add a regression test for an uncovered scenario":
            recs.append(Recommendation(issue=number, scenario_ids=[o.scenario_id for o in uncovered],
                                       action="Add a regression test for an uncovered scenario",
                                       reasons=list(dict.fromkeys(o.reasons[0][:200] for o in uncovered))[:4]))
    for a, b in record.get("same_configuration", []):
        recs.append(Recommendation(issue=None, scenario_ids=[a, b], action="Consider linking related issues",
                                   reasons=[f"{a} and {b} use the same normalised configuration"]))
    unfixed = [b for b in backport if not b.contains_fix and "reproduced" in b.symptom and not b.symptom.startswith("0 scenario")]
    if unfixed:
        recs.append(Recommendation(issue=None, scenario_ids=[], action="Review whether a release backport is required",
                                   reasons=[f"{b.version}: {b.symptom}; {b.recommendation}" for b in unfixed][:6]))
    return recs

