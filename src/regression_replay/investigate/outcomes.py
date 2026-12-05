"""Deterministic V2 outcomes from recorded observations. No model and no case-specific rule decides anything here.

Per observation: ``symptom`` (matches what the reporter observed), ``expected`` (matches the expected behaviour),
``incompatible`` (the template could not be set up on this version), ``other``, or ``invalid``.
Per version: REPRODUCED, EXPECTED, OTHER, INTERMITTENT, INCOMPATIBLE, INCONCLUSIVE or NOT_RUN.
Per scenario: an ``Outcome`` from models.py, with reasons. A version that cannot run the experiment is never
read as unaffected, and the earliest working version is only ever chosen among the versions actually tested.
"""
from __future__ import annotations

from collections import Counter

from .models import Expectation, ExecutionRun, ExperimentSpec, Observation, ScenarioOutcome, VersionRef, VersionResult


def _type_of(e: Expectation) -> str:
    return e.type_name or type(e.value).__name__


def same_behaviour(a: Expectation | None, b: Expectation | None) -> bool:
    """Whether two concrete predicates describe the same behaviour, compared by meaning rather than by how they
    were written: a measured ``returns 5 (int)`` equals a literal ``returns 5``; ``returns 1`` never equals
    ``returns 10`` or ``returns True``; relative predicates are never equal to anything."""
    if a is None or b is None or a.relative or b.relative or a.kind != b.kind:
        return False
    if a.kind == "raises":
        return a.exception == b.exception
    if a.kind == "no_exception":
        return True
    return _type_of(a) == _type_of(b) and a.value == b.value


def satisfies(raw: dict, e: Expectation | None) -> bool:
    if e is None or e.relative:
        return False
    if e.kind == "raises":
        return raw.get("exception") == e.exception
    if e.kind == "no_exception":
        return raw.get("exception") is None
    value = e.value
    return (raw.get("exception") is None and raw.get("returned_type") == (e.type_name or type(value).__name__)
            and raw.get("returned_json") == value)


def classify(raw: dict, spec: ExperimentSpec) -> Observation:
    base = dict(experiment_id=spec.id, spec_digest=str(raw.get("spec_digest", "")), returned=raw.get("returned"),
                returned_type=raw.get("returned_type"), returned_json=raw.get("returned_json"),
                exception=raw.get("exception"), message=raw.get("message"),
                warnings=list(raw.get("warnings") or [])[:10], exit_code=raw.get("exit_code"),
                output=(raw.get("output") or None))
    if raw.get("phase") == "setup" and raw.get("exception"):
        return Observation(**base, classification="incompatible",
                           note=f"the experiment could not be set up on this version ({raw.get('exception')})")
    if satisfies(raw, spec.symptom):
        return Observation(**base, classification="symptom")
    if satisfies(raw, spec.expected):
        return Observation(**base, classification="expected")
    return Observation(**base, classification="other")


def measured(o: Observation) -> Expectation | None:
    """The concrete predicate one valid observation satisfies (used to resolve relative predicates)."""
    if o.classification in ("invalid", "incompatible"):
        return None
    if o.exception:
        return Expectation(kind="raises", exception=o.exception)
    if o.returned_type is None:
        return None
    return Expectation(kind="equals", value=o.returned_json, type_name=o.returned_type)


def resolve(spec: ExperimentSpec, runs: list[ExecutionRun]) -> tuple[ExperimentSpec, list[str]]:
    """Replace ``as_observed_on`` predicates with what was measured on that version. A side stays unresolved
    (None) when the version was not run, gave no valid evidence, or disagreed between repeats."""
    notes, update = [], {}
    for side in ("symptom", "expected"):
        e = getattr(spec, side)
        if e is None or not e.relative:
            continue
        obs = [o for r in runs if r.version == e.version for o in r.observations if o.experiment_id == spec.id]
        found = {m.model_dump_json(): m for m in (measured(o) for o in obs) if m is not None}
        if len(found) == 1:
            m = next(iter(found.values()))
            update[side] = m.model_copy(update={"resolved_from": e.version})
            notes.append(f"{side} resolved from {e.version}: {m.describe()}")
        else:
            update[side] = None
            notes.append(f"{side} could not be resolved from {e.version}: " +
                         ("no valid observation" if not found else "repeats disagreed"))
    if not update:
        return spec, notes
    return spec.model_copy(update=update), notes


def reclassify(runs: list[ExecutionRun], spec: ExperimentSpec) -> list[ExecutionRun]:
    """Classify this experiment's valid observations again against (resolved) predicates."""
    out = []
    for r in runs:
        obs = []
        for o in r.observations:
            if o.experiment_id == spec.id and o.classification not in ("invalid", "incompatible"):
                raw = o.model_dump()
                cls = "symptom" if satisfies(raw, spec.symptom) else "expected" if satisfies(raw, spec.expected) else "other"
                o = o.model_copy(update={"classification": cls})
            obs.append(o)
        out.append(r.model_copy(update={"observations": obs}))
    return out


def observed_text(o: Observation) -> str:
    if o.exception == "NoValueRecorded" and o.exit_code not in (None, 0):
        last = next((line.strip() for line in reversed((o.output or "").splitlines()) if line.strip()), "")
        return f"exited {o.exit_code} before receiving a value" + (f": {last[:120]}" if last else "")
    if o.exception:
        return f"raised {o.exception}" + (f": {o.message[:120]}" if o.message else "")
    if o.returned is not None:
        return f"returned {o.returned} ({o.returned_type})"
    return o.note or o.classification


def version_results(spec: ExperimentSpec, versions: list[VersionRef], runs: list[ExecutionRun]) -> list[VersionResult]:
    out = []
    for v in versions:
        mine = [r for r in runs if r.version == v.label]
        obs = [o for r in mine for o in r.observations if o.experiment_id == spec.id]
        counts = Counter(o.classification for o in obs)
        valid = [o for o in obs if o.classification != "invalid"]
        kinds = {o.classification for o in valid}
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
        out.append(VersionResult(experiment_id=spec.id, version=v.label, sha=v.sha, executions=len(obs),
                                 symptom=counts["symptom"], expected=counts["expected"], other=counts["other"],
                                 incompatible=counts["incompatible"], invalid=counts["invalid"], status=status,
                                 observed=sorted({observed_text(o) for o in valid})[:4],
                                 evidence=sorted({r.evidence_dir for r in mine})))
    return out


def earliest_expected(results: list[VersionResult], versions: list[VersionRef]) -> str | None:
    """The earliest tested version from which every later tested version also showed the expected behaviour."""
    order = [v.label for v in versions]
    tested = [r for r in sorted(results, key=lambda r: order.index(r.version)) if r.status != "NOT_RUN"]
    answer = None
    for r in reversed(tested):
        if r.status == "EXPECTED":
            answer = r.version
        else:
            break
    return answer


def changed_by_pr(results: list[VersionResult], versions: list[VersionRef]) -> str | None:
    """Text describing a behaviour change between the PR's parent and its merge commit, when both gave one
    consistent valid result and those results differ. Holds for any experiment; for a control it means the PR
    changed behaviour the report did not ask to change."""
    kinds = {v.label: v.kind for v in versions}
    by_kind = {kinds.get(r.version): r for r in results}
    pre, fix = by_kind.get("pre_fix"), by_kind.get("fix")
    usable = ("REPRODUCED", "EXPECTED", "OTHER")
    if not pre or not fix or pre.status not in usable or fix.status not in usable:
        return None
    if len(pre.observed) != 1 or len(fix.observed) != 1 or pre.observed == fix.observed:
        return None
    return (f"behaviour changed between the PR's parent and its merge commit: {pre.version} {pre.observed[0]}; "
            f"{fix.version} {fix.observed[0]}")


def scenario_outcome(spec: ExperimentSpec, versions: list[VersionRef], runs: list[ExecutionRun]) -> ScenarioOutcome:
    original = spec
    spec, notes = resolve(spec, runs)
    runs = reclassify(runs, spec)
    results = version_results(spec, versions, runs)
    fix = {v.label: v.contains_fix for v in versions}
    executed = [r for r in results if r.status not in ("NOT_RUN",)]
    reasons: list[str] = list(notes)
    change = changed_by_pr(results, versions)
    if change and spec.role == "control":
        reasons.insert(0, change)

    def done(outcome, *why):
        return ScenarioOutcome(scenario_id=spec.scenario_id, experiment_id=spec.id, outcome=outcome,
                               reasons=list(why) + reasons, versions=results, changed_by_pr=change,
                               resolved_symptom=spec.symptom.describe() if spec.symptom else None,
                               resolved_expected=spec.expected.describe() if spec.expected else None,
                               earliest_expected_tested=earliest_expected(results, versions) if spec.expected else None)

    if not executed:
        return done("NOT_EXECUTED", "the experiment was not executed")
    intermittent = [r for r in executed if r.status == "INTERMITTENT"]
    if intermittent:
        return done("INTERMITTENT", *[f"{r.version}: symptom in {r.symptom} of {r.executions} runs, expected in {r.expected}"
                                      for r in intermittent])
    usable = [r for r in executed if r.status in ("REPRODUCED", "EXPECTED", "OTHER")]
    for r in executed:
        if r.status == "INCOMPATIBLE":
            reasons.append(f"{r.version}: the experiment could not be set up, so this version is not assessed (not 'unaffected')")
        elif r.status == "INCONCLUSIVE":
            reasons.append(f"{r.version}: no valid evidence (infrastructure, setup or validation problem)")
    if not usable:
        statuses = {r.status for r in executed}
        return done("INCOMPATIBLE" if statuses == {"INCOMPATIBLE"} else "INCONCLUSIVE", "no version produced usable evidence")
    if spec.role == "control":
        if all(r.status == "EXPECTED" for r in usable):
            return done("PRESERVED", "the control behaviour was observed on every tested version")
        changed = [r.version for r in usable if r.status != "EXPECTED"]
        return done("INCONCLUSIVE", "the control behaviour differed on " + ", ".join(changed))
    if original.symptom is not None and original.symptom.relative and same_behaviour(spec.symptom, spec.expected):
        return done("NOT_REPRODUCED", f"the version the reporter called bad ({original.symptom.version}) and the version "
                    f"they called good ({original.expected.version if original.expected else '?'}) behaved the same here")
    if spec.expected is None or (original.symptom is not None and original.symptom.relative and spec.symptom is None):
        seen = "; ".join(f"{r.version}: {', '.join(r.observed)}" for r in usable)
        why = ("the expected behaviour is not defined or is disputed in the sources" if original.expected is None or
               not original.expected.relative else "the relative predicate could not be resolved from a measurement")
        return done("NEEDS_CLARIFICATION", why, "observed " + seen)
    before = [r for r in usable if fix.get(r.version) is False]
    after = [r for r in usable if fix.get(r.version) is True]
    still = [r for r in after if r.status == "REPRODUCED"]
    if still:
        return done("STILL_REPRODUCIBLE", "the reported symptom was observed on versions that contain the fix: " +
                    ", ".join(r.version for r in still))
    reproduced_before = [r for r in before if r.status == "REPRODUCED"]
    if reproduced_before and after and all(r.status == "EXPECTED" for r in after):
        return done("RESOLVED_FOR_SCENARIO", "reproduced on " + ", ".join(r.version for r in reproduced_before) +
                    "; expected behaviour on every tested version with the fix: " + ", ".join(r.version for r in after))
    if reproduced_before and not after:
        return done("REPRODUCED", "reproduced on " + ", ".join(r.version for r in reproduced_before) +
                    "; no tested version contains the fix")
    if reproduced_before:
        return done("INCONCLUSIVE", "reproduced before the fix, but versions with the fix showed neither the symptom nor "
                    "the expected behaviour: " + ", ".join(f"{r.version} {r.observed}" for r in after if r.status != "EXPECTED"))
    if any(r.status == "OTHER" for r in usable):
        return done("INCONCLUSIVE", "some versions showed behaviour that matches neither the symptom nor the expectation: " +
                    "; ".join(f"{r.version}: {', '.join(r.observed)}" for r in usable if r.status == "OTHER"))
    return done("NOT_REPRODUCED", f"the symptom was not observed in {sum(r.executions for r in usable)} recorded runs; "
                "this does not prove it cannot occur")


def contrast_finding(left: ExperimentSpec, right: ExperimentSpec, versions: list[VersionRef], runs: list[ExecutionRun]) -> tuple[bool | None, str]:
    """Compare a controlled pair that differs in one field, version by version."""
    changed, same, unknown = [], [], []
    for v in versions:
        def seen(spec, v=v):
            obs = [o for r in runs if r.version == v.label for o in r.observations
                   if o.experiment_id == spec.id and o.classification not in ("invalid", "incompatible")]
            return {observed_text(o) for o in obs}
        a, b = seen(left), seen(right)
        if not a or not b or len(a) > 1 or len(b) > 1:
            unknown.append(v.label)
        elif a != b:
            changed.append(f"{v.label}: {next(iter(a))} vs {next(iter(b))}")
        else:
            same.append(v.label)
    if changed:
        return True, "changing only this condition changed the behaviour on " + "; ".join(changed) + \
                     (f"; no change on {', '.join(same)}" if same else "")
    if same and not unknown:
        return False, "changing only this condition did not change the behaviour on any tested version"
    return None, "not enough consistent evidence to compare (" + ", ".join(unknown) + ")"
