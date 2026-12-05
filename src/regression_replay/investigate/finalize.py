"""Outcomes, contrasts, claim checks, backport findings and maintainer recommendations from recorded runs.

Everything here is deterministic. Recommendations are advisory text for a maintainer; draft responses are
written to local files and never posted. A closure recommendation needs executed evidence for every
report-derived scenario of that issue: SIE results can widen the investigation or add caution, but never
produce a closure recommendation on their own.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..gitrepo import Repo
from .models import (BackportFinding, Contrast, ExecutionRun, Expectation, ExperimentSpec, Recommendation, ScenarioOutcome,
                     VersionRef)
from .outcomes import contrast_finding, measured, same_behaviour, scenario_outcome
from .versions import backport_findings

DRAFT_NOTE = "DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay."


def load_runs(inv_dir: Path) -> list[ExecutionRun]:
    return [ExecutionRun.model_validate_json(p.read_text()) for p in sorted((inv_dir / "executions").glob("*/run-*/run.json"))]


def claim_checks(scenario: dict, spec: ExperimentSpec, runs: list[ExecutionRun]) -> list[dict]:
    """Compare what the reporter said a version returned with what was measured on that version. Values are
    compared as values with their types (``returns 1`` is not confirmed by a measured ``returns 10``)."""
    out = []
    for c in scenario.get("extraction", {}).get("claims", []):
        obs = [o for r in runs if r.version == c["version"] for o in r.observations if o.experiment_id == spec.id]
        found = {m.model_dump_json(): m for m in (measured(o) for o in obs) if m is not None}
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


def finalize(inv_dir: Path, repo: Repo, runs: list[ExecutionRun] | None = None) -> dict:
    record = json.loads((inv_dir / "investigation.json").read_text())
    runs = load_runs(inv_dir) if runs is None else runs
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
    recs = recommendations(record, outcomes, by_id, backport, contrasts)
    result = {"executed": executed, "runs": len(runs), "outcomes": [o.model_dump() for o in outcomes],
              "contrasts": [c.model_dump() for c in contrasts], "backport": [b.model_dump() for b in backport],
              "recommendations": [r.model_dump() for r in recs]}
    (inv_dir / "outcomes.json").write_text(json.dumps(result, indent=1))
    drafts = inv_dir / "drafts"
    drafts.mkdir(exist_ok=True)
    for r in recs:
        if r.draft_response and r.issue:
            (drafts / f"issue-{r.issue}.md").write_text(f"<!-- {DRAFT_NOTE} -->\n\n{r.draft_response}\n")
    return result


def _versions_text(o: ScenarioOutcome, status: str) -> str:
    return ", ".join(v.version for v in o.versions if v.status == status) or "none"


def recommendations(record: dict, outcomes: list[ScenarioOutcome], specs: dict[str, ExperimentSpec],
                    backport: list[BackportFinding], contrasts: list[Contrast]) -> list[Recommendation]:
    pr = record["pr"]
    related = {r["number"]: r for r in record["related"]}
    scen = {s["id"]: s for s in record["scenarios"]}
    recs: list[Recommendation] = []
    for number in record["selected"]:
        mine = [o for o in outcomes if o.scenario_id.startswith(f"i{number}_")
                and (o.experiment_id is None or specs[o.experiment_id].role == "scenario")]
        report_side = [o for o in mine if scen.get(o.scenario_id, {}).get("extraction", {}).get("origin") == "report"] or mine
        kinds = {o.outcome for o in report_side}
        ids = [o.scenario_id for o in mine]
        reasons: list[str] = []
        state = related.get(number, {}).get("state", "")
        controls = [o for o in outcomes if o.scenario_id.startswith(f"i{number}_") and o.experiment_id
                    and specs[o.experiment_id].role == "control"]
        unpreserved = [o for o in controls if o.outcome != "PRESERVED"]
        changed = [o for o in controls if o.changed_by_pr]
        if not report_side:
            action, reasons = "Request additional reproduction information", ["no scenario could be extracted from the report"]
        elif "STILL_REPRODUCIBLE" in kinds:
            bad = [o for o in report_side if o.outcome == "STILL_REPRODUCIBLE"]
            action = "Keep open for further investigation"
            reasons = [f"{o.scenario_id}: the reported symptom was measured on versions with the fix ({_versions_text(o, 'REPRODUCED')})" for o in bad]
        elif "NEEDS_CLARIFICATION" in kinds:
            action = "Clarify intended behaviour"
            reasons = [r for o in report_side if o.outcome == "NEEDS_CLARIFICATION" for r in o.reasons[:2]]
        elif kinds and kinds <= {"RESOLVED_FOR_SCENARIO", "PRESERVED"} and "RESOLVED_FOR_SCENARIO" in kinds and unpreserved:
            action = "Keep open for further investigation"
            reasons = [f"{o.experiment_id}: control {o.outcome} ({o.reasons[0]})" for o in unpreserved]
        elif kinds and kinds <= {"RESOLVED_FOR_SCENARIO", "PRESERVED"} and "RESOLVED_FOR_SCENARIO" in kinds:
            action = "Evidence supports closure for the reported scenario"
            reasons = [f"{o.scenario_id}: reproduced on {_versions_text(o, 'REPRODUCED')}; expected behaviour on "
                       f"{_versions_text(o, 'EXPECTED')}" for o in report_side]
        elif kinds == {"NOT_EXECUTED"}:
            unsupported = any("cannot express" in r for o in report_side for r in o.reasons)
            action = "Add a regression test for an uncovered scenario" if unsupported else "Request additional reproduction information"
            reasons = [r for o in report_side for r in o.reasons[:1]]
        else:
            action = "Keep open for further investigation"
            reasons = [f"{o.scenario_id}: {o.outcome}" + (f" ({o.reasons[0]})" if o.reasons else "") for o in report_side]
        if state == "closed" and action != "Evidence supports closure for the reported scenario":
            reasons.append("the issue is already closed; this finding suggests revisiting that decision or its explanation")
        dup = [s for s in record.get("same_configuration", []) if any(x.startswith(f"i{number}_") for x in s)]
        if changed:
            reasons.append("a control from this report changed behaviour at the PR (see the separate recommendation)")
        draft = _draft(number, action, report_side, pr, record, dup, changed)
        reasons = list(dict.fromkeys(reasons))
        recs.append(Recommendation(issue=number, scenario_ids=ids, action=action, reasons=reasons[:6], draft_response=draft))
        if changed:
            recs.append(Recommendation(issue=number, scenario_ids=[o.scenario_id for o in changed],
                                       action="Review a behaviour change introduced by the PR",
                                       reasons=[f"{o.experiment_id}: {o.changed_by_pr}" for o in changed][:4]))
        uncovered = [o for o in mine if o.outcome == "NOT_EXECUTED" and any("cannot express" in r for r in o.reasons)]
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


def _draft(number: int, action: str, outcomes: list[ScenarioOutcome], pr: dict, record: dict, dup,
           changed: list[ScenarioOutcome] = ()) -> str:
    lines = [f"Thanks for the report. We re-ran the scenario from this issue against specific commits of "
             f"{record['repository']} (each version below is an exact commit; the runs were isolated and offline)."]
    for o in outcomes:
        if o.versions:
            seen = "; ".join(f"{v.version}: {v.observed[0] if v.observed else v.status}" for v in o.versions if v.status != "NOT_RUN")
            lines.append(f"- `{o.scenario_id}`: {seen}")
        else:
            lines.append(f"- `{o.scenario_id}`: not executed ({o.reasons[0][:160] if o.reasons else 'no reason recorded'})")
    if action == "Evidence supports closure for the reported scenario":
        lines.append(f"\nWith #{pr['number']} the scenario above behaves as expected on every tested version that contains "
                     "the change. If your case differs from this scenario, please share a minimal example.")
    elif action == "Clarify intended behaviour":
        lines.append("\nThe measurements show what each version does, but the expected behaviour for this configuration is "
                     "disputed in the discussion. Could a maintainer confirm the intended behaviour (or the supported usage)?")
    elif action == "Keep open for further investigation":
        kinds = {o.outcome for o in outcomes}
        if "STILL_REPRODUCIBLE" in kinds:
            lines.append(f"\nThe reported behaviour was still measured on versions that contain #{pr['number']}, so this does not "
                         "look resolved by that change.")
        elif "NOT_REPRODUCED" in kinds:
            lines.append("\nThe scenario above behaved the same on the version you called bad and the version you called good, "
                         "so it may not match your case.")
        else:
            lines.append("\nThe evidence above is not enough to say whether this is resolved.")
    elif action == "Request additional reproduction information":
        lines.append("\nWe could not build a runnable scenario from the report. Could you share a minimal example and the "
                     "exact versions where it fails and where it worked?")
    elif action == "Add a regression test for an uncovered scenario":
        lines.append("\nThis configuration is outside what our safe templates can express, so it was not executed. "
                     "A maintainer-written regression test would cover it.")
    for o in changed:
        lines.append(f"\nA related configuration from this report (`{o.experiment_id}`) changed behaviour at #{pr['number']}: "
                     f"{o.changed_by_pr.split(': ', 1)[1].rstrip('.')}. A maintainer should confirm whether that change is intended.")
    if dup:
        lines.append("\nRelated: " + ", ".join(f"{a} / {b}" for a, b in dup) + " use the same configuration.")
    return "\n".join(lines)
