"""The deterministic verdict (rules v3). Rankers and language models never reach this function.

A positive verdict means exactly what the typed proof chain (proof.py) established: the reported invocation, its
reported symptom at the baseline, the claimed outcome at the candidate, at the same statement and parameter instance,
in every repeat of the approved attempt. Where a step cannot be established the verdict abstains (UNVERIFIED) and
names the missing evidence. A ``failure_match`` flag stored on a run is never used.

Rules v1 and v2 are frozen in rules_v1.py and rules_v2.py; :func:`decide_under` reproduces a verdict under the rules
it was recorded with. docs/verification.md lists every change.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .models import EVIDENCE_SCHEMA, WORKFLOW_VERSION, Claim, SideRun, Verdict, digest
from .proof import CONTRADICTED, ESTABLISHED, RunProof, Step, describe_input, run_proof, spec_for

# Version of the verifier rules. A recorded decision without a ``rules`` field was made under rules v1.
RULES = "3"


@dataclass
class Decision:
    verdict: Verdict
    reasons: list[str]
    proves: list[str] = field(default_factory=list)
    does_not_prove: list[str] = field(default_factory=list)
    next_action: str = ""
    missing_evidence: list[str] = field(default_factory=list)
    rules: str = RULES
    proof: list[dict] = field(default_factory=list)
    versions: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass(frozen=True)
class ApprovedScope:
    """What one approved attempt allows: the evidence must come from exactly this execution.

    ``test_source`` is the approved test file's text; rules v3 read the selected test from it and use it only when it
    hashes to ``test_file_sha256``."""

    baseline: str
    candidate: str
    selector: str
    test_file: str
    test_file_sha256: str
    overlay_digest: str | None
    image: str
    repeats: int
    test_source: str | None = field(default=None, repr=False, compare=False)

    @classmethod
    def from_plan(cls, plan, attempt, test_source: str | None = None) -> ApprovedScope:
        """``plan`` is a ReplayPlan and ``attempt`` one of its AttemptPlans. The overlay digest a run records is that
        of the test overlay for the selected test file, or None when the attempt needs no overlay."""
        overlay = next((o.sha256 for o in attempt.overlays if o.kind == "test" and o.path == attempt.test_file), None)
        return cls(plan.baseline, plan.candidate, attempt.selector, attempt.test_file, attempt.test_file_sha256,
                   overlay, plan.image, plan.repeats, test_source)


def _identity_problems(runs: list[SideRun]) -> list[str]:
    """Problems visible from the runs alone: both sides must run the identical test in the same configuration."""
    problems = []
    selectors = {r.selector for r in runs}
    if len(selectors) != 1:
        problems.append("different selectors ran on the two sides")
    hashes = {r.test_file_sha256 for r in runs}
    if len(hashes) != 1:
        problems.append("test source differs between runs (hash mismatch)")
    overlays = {r.overlay_digest for r in runs}
    if len(overlays) > 1:
        detail = "missing on some runs and present on others" if None in overlays else "differs between runs"
        problems.append(f"overlay digest {detail}")
    for side in ("baseline", "candidate"):
        revisions = {r.revision for r in runs if r.side == side}
        if len(revisions) > 1:
            problems.append(f"{side} runs used different revisions")
    if {r.side for r in runs} != {"baseline", "candidate"}:
        problems.append("both revisions must be executed")
    repeats = {side: [r.repeat for r in runs if r.side == side] for side in ("baseline", "candidate")}
    for side, ids in repeats.items():
        duplicated = sorted(k for k, n in Counter(ids).items() if n > 1)
        if duplicated:
            problems.append(f"{side} repeat ids are duplicated: {duplicated}")
    if repeats["baseline"] and repeats["candidate"] and set(repeats["baseline"]) != set(repeats["candidate"]):
        problems.append(f"the two sides ran different repeats: baseline {sorted(set(repeats['baseline']))}, "
                        f"candidate {sorted(set(repeats['candidate']))}")
    return problems


def scope_problems(runs: list[SideRun], scope: ApprovedScope) -> list[str]:
    """Differences between the recorded runs and the attempt the human approved."""
    problems = []
    for r in runs:
        expected_revision = scope.baseline if r.side == "baseline" else scope.candidate
        label = f"{r.side} run {r.repeat}"
        if r.revision != expected_revision:
            problems.append(f"{label} used revision {r.revision[:12]}, not the approved {expected_revision[:12]}")
        if r.selector != scope.selector:
            problems.append(f"{label} ran {r.selector}, not the approved selector")
        if r.test_file != scope.test_file or r.test_file_sha256 != scope.test_file_sha256:
            problems.append(f"{label} test source does not match the approved test file and hash")
        if r.overlay_digest != scope.overlay_digest:
            problems.append(f"{label} overlay digest {str(r.overlay_digest)[:12]} does not match the approved "
                            f"{str(scope.overlay_digest)[:12]}")
        if r.container_image != scope.image:
            problems.append(f"{label} ran in {r.container_image}, not the approved image")
    if any(r.status == "invalid" for r in runs):
        return problems  # the runner stops repeating after an invalid pair; that run's own problem is the reason
    expected = set(range(1, scope.repeats + 1))
    for side in ("baseline", "candidate"):
        ids = [r.repeat for r in runs if r.side == side]
        if set(ids) != expected or len(ids) != len(expected):
            missing, unexpected = sorted(expected - set(ids)), sorted(set(ids) - expected)
            parts = ([f"missing {missing}"] if missing else []) + ([f"unexpected {unexpected}"] if unexpected else [])
            if len(ids) != len(set(ids)):
                parts.append("duplicated ids")
            problems.append(f"{side} repeats do not match the approved {scope.repeats}: {', '.join(parts)}")
    return problems


def language_of(test_file: str) -> str:
    return "python" if test_file.endswith(".py") else "java"


def _test_name(run: SideRun) -> str:
    outcome = run.outcomes[0] if run.outcomes else None
    if outcome is not None:
        return outcome.name
    return run.selector.split("::", 1)[-1] if "::" in run.selector else run.selector.rsplit(".", 1)[-1]


def _versions(claim: Claim, runs: list[SideRun]) -> dict:
    return {"workflow": WORKFLOW_VERSION, "rules": RULES,
            "evidence_schema": EVIDENCE_SCHEMA if any(r.observations for r in runs) else "1",
            "claim_fingerprint": claim.fingerprint()}


def decide(claim: Claim, runs: list[SideRun], scope: ApprovedScope | None = None) -> Decision:
    """The verdict for one attempt under rules v3. ``scope`` is the approved attempt, with the approved test source;
    the live runner and every re-check pass it. Without it no positive verdict is possible."""
    behaviour = claim.observable_assertion
    out_of_scope = list(claim.out_of_scope)
    unproven = [behaviour] + out_of_scope
    versions = _versions(claim, runs)

    def result(verdict, reasons, steps=(), **kw) -> Decision:
        return Decision(verdict, reasons, proof=[s.to_dict() for s in steps], versions=versions,
                        does_not_prove=kw.pop("does_not_prove", unproven), **kw)

    if claim.clarification_required:
        return result("UNVERIFIED", ["the claim needs clarification: " + claim.clarification_required],
                      next_action="answer the clarification question")
    invalid = [f"{r.side} run {r.repeat}: {p}" for r in runs for p in r.problems]
    identity = _identity_problems(runs) + (scope_problems(runs, scope) if scope else [])
    if invalid or identity:
        action = ("fix the environment or selector problem and rerun; no conclusion is possible" if invalid else
                  "rerun the approved attempt so both revisions run the identical, approved test")
        step = Step("completeness", CONTRADICTED, "the recorded runs and the approved attempt", "; ".join(invalid + identity))
        return result("UNVERIFIED", invalid + identity, [step], next_action=action)
    statuses = {side: {r.status for r in runs if r.side == side} for side in ("baseline", "candidate")}
    if any(len(s) != 1 for s in statuses.values()):
        return result("UNVERIFIED", [f"inconsistent repeated results: baseline {sorted(statuses['baseline'])}, "
                                     f"candidate {sorted(statuses['candidate'])}"],
                      next_action="rerun the approved attempt; repeated runs disagree, so no conclusion is possible")
    base, cand = statuses["baseline"].pop(), statuses["candidate"].pop()
    if base == "passed" and cand == "passed":
        return result("NOT_DEMONSTRATED", ["the test passed on both revisions, so it cannot detect the reported bug"],
                      next_action="try one distinct candidate that covers the missing condition")
    if scope is None:
        return result("UNVERIFIED", ["the approved attempt is not known, so revisions, test identity and environment "
                                     "cannot be checked"], missing_evidence=["the approved attempt (plan) and its test source"],
                      next_action="decide against the approved attempt (rr recheck does)")
    source = scope.test_source
    if source is None or digest(source) != scope.test_file_sha256:
        why = "was not provided" if source is None else "does not hash to the approved test_file_sha256"
        return result("UNVERIFIED", [f"the approved test source {why}, so the asserted call cannot be read"],
                      missing_evidence=["the approved test source, matched by SHA-256"],
                      next_action="re-check with the approved test source (rr recheck reads evidence/sources/)")
    language = language_of(scope.test_file)
    spec, notes = spec_for(claim, language)
    if spec is None:
        return result("UNVERIFIED", ["the claim has no typed proof conditions, so the failure cannot be tied to the "
                                     "reported input and outcome: " + "; ".join(notes)],
                      missing_evidence=notes,
                      next_action="write a new claim version with typed [proof] conditions quoted from the report, "
                                  "have it approved, and re-evaluate the recorded evidence")
    proofs = [run_proof(spec, r, source, _test_name(r), language) for r in runs]
    disagree = []
    for side in ("baseline", "candidate"):
        keys = {p.key() for p in proofs if p.side == side}
        if len(keys) > 1:
            shown = "; ".join(f"{p.label}: {p.result.status} ({p.observed or p.result.reason[:80]})"
                              for p in proofs if p.side == side)
            disagree.append(f"the {side} repeats disagree about the reported call: {shown}")
    b = next(p for p in proofs if p.side == "baseline")
    c = next(p for p in proofs if p.side == "candidate")
    n_base = sum(p.side == "baseline" for p in proofs)
    completeness = Step("completeness", CONTRADICTED if disagree else ESTABLISHED,
                        f"{n_base} baseline and {len(proofs) - n_base} candidate repeats against the approved attempt",
                        "; ".join(disagree) or "approved revisions, selector, test file hash, overlay, image and "
                                               "repeat count match, and every repeat agrees")
    steps = [b.input, b.result, c.input, c.result, completeness]
    if disagree:
        return result("UNVERIFIED", disagree, steps, next_action="rerun the approved attempt; repeats disagree")
    if notes:
        steps = steps + [Step("completeness", ESTABLISHED, "claim", "; ".join(notes))]
    wanted = describe_input(spec.input)
    if base == "failed":
        if b.input.status != ESTABLISHED or b.result.status != ESTABLISHED:
            failing = b.input if b.input.status != ESTABLISHED else b.result
            contradicted = failing.status == CONTRADICTED
            lead = ("the baseline failure does not show the claim" if contradicted else
                    "the evidence cannot tie the baseline failure to the claim")
            return result("UNVERIFIED", [f"{lead}: {failing.reason}", f"candidate {cand}"], steps,
                          missing_evidence=[failing.missing] if failing.missing else [],
                          next_action=failing.next_action or (
                              "choose a test whose failing assertion exercises the reported input and outcome"
                              if contradicted else "inspect the baseline failure"))
        if cand == "passed":
            if c.input.status != ESTABLISHED:
                return result("UNVERIFIED", [f"the candidate's passing test does not exercise {wanted}: {c.input.reason}"],
                              steps, next_action="inspect the selected test")
            if c.statement != b.statement:
                return result("UNVERIFIED", [f"the baseline failed at line {b.statement} but the candidate's evidence "
                                             f"comes from line {c.statement}; they are not the same invocation"], steps,
                              next_action="select a test with one statement that exercises the reported call")
            if c.result.status == ESTABLISHED:
                proved = (f"{wanted}: at baseline {scope.baseline[:12]} the call {b.observed}; at candidate "
                          f"{scope.candidate[:12]} {c.result.reason} ({scope.selector}, line {b.statement}, "
                          f"{n_base} repeats per side)")
                return result("VERIFIED", [f"baseline: {b.result.reason}", f"candidate: {c.result.reason}"], steps,
                              proves=[proved],
                              does_not_prove=out_of_scope + [f"anything beyond {wanted} {spec.expected.describe()}, "
                                                             f"including the claim's wording: {behaviour}"],
                              next_action="the typed claim is demonstrated for this call; review what it does not prove")
            if c.result.status == CONTRADICTED:
                return result("STILL_FAILING", [f"baseline: the call {b.observed}",
                                                f"candidate passed the selected test, but {c.result.reason}"], steps,
                              next_action="the fix does not produce the claimed outcome; stop and review")
            return result("UNVERIFIED", [f"baseline: {b.result.reason}", f"candidate passed, but {c.result.reason}"],
                          steps, missing_evidence=[c.result.missing] if c.result.missing else [],
                          next_action=c.result.next_action)
        if c.input.status == ESTABLISHED and c.result.status == CONTRADICTED and c.statement == b.statement:
            return result("STILL_FAILING", [f"baseline: the call {b.observed}", f"candidate: {c.result.reason}"], steps,
                          next_action="the fix does not remove the symptom; stop and review")
        return result("UNVERIFIED", [f"baseline: {b.result.reason}",
                                     f"candidate failed for another reason: {c.result.reason or c.input.reason}"], steps,
                      next_action="inspect the candidate failure; no claim is supported")
    # baseline passed, candidate failed
    if c.input.status == ESTABLISHED and c.result.status == CONTRADICTED:
        return result("POSSIBLE_REGRESSION", [f"baseline passed; candidate: {c.result.reason}"], steps,
                      next_action="stop and request human review")
    return result("UNVERIFIED", [f"baseline passed; candidate fails and the failure is not tied to the claim: "
                                 f"{c.result.reason or c.input.reason}"], steps,
                  missing_evidence=[c.result.missing] if c.result.missing else [],
                  next_action="inspect the candidate failure; no claim is supported")


def decide_under(rules: str, claim: Claim, runs: list[SideRun], scope: ApprovedScope | None = None):
    """The verdict under the named rules version: "1" and "2" are frozen and reproduce recorded verdicts exactly."""
    if rules == "1":
        from . import rules_v1
        return rules_v1.decide(claim, runs)
    if rules == "2":
        from . import rules_v2
        return rules_v2.decide(claim, runs, scope)
    if rules == RULES:
        return decide(claim, runs, scope)
    raise ValueError(f"unknown rules version {rules!r}")


__all__ = ["RULES", "ApprovedScope", "Decision", "RunProof", "decide", "decide_under", "scope_problems"]
