"""The deterministic verdict. Rankers and language models never reach this function.

``decide`` recomputes whether each failure shows the claimed symptom from the parsed evidence. A ``failure_match``
flag stored on a run answers the claim it was computed for, so it is never used here: it is only compared with the
recomputation by :func:`stored_flag_notes`.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .evidence import FailureMatch, assess_failure
from .models import Claim, SideRun, Verdict

# Version of the matching and decision rules. A recorded decision without a ``rules`` field was made under rules v1
# (kept verbatim in rules_v1.py); v2 matches conditions against the failing assertion only, never trusts stored flags,
# and checks the runs against the approved attempt. docs/verification.md lists every change.
RULES = "2"


@dataclass
class Decision:
    verdict: Verdict
    reasons: list[str]
    proves: list[str] = field(default_factory=list)
    does_not_prove: list[str] = field(default_factory=list)
    next_action: str = ""
    missing_evidence: list[str] = field(default_factory=list)
    rules: str = RULES

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass(frozen=True)
class ApprovedScope:
    """What one approved attempt allows: the evidence must come from exactly this execution."""

    baseline: str
    candidate: str
    selector: str
    test_file: str
    test_file_sha256: str
    overlay_digest: str | None
    image: str
    repeats: int

    @classmethod
    def from_plan(cls, plan, attempt) -> ApprovedScope:
        """``plan`` is a ReplayPlan and ``attempt`` one of its AttemptPlans. The overlay digest a run records is that
        of the test overlay for the selected test file, or None when the attempt needs no overlay."""
        overlay = next((o.sha256 for o in attempt.overlays if o.kind == "test" and o.path == attempt.test_file), None)
        return cls(plan.baseline, plan.candidate, attempt.selector, attempt.test_file, attempt.test_file_sha256,
                   overlay, plan.image, plan.repeats)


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


def _assess(claim: Claim, run: SideRun) -> FailureMatch | None:
    if run.status != "failed":
        return None
    outcome = run.outcomes[0] if run.outcomes else None
    if outcome is None:
        return FailureMatch(None, "the failed run has no parsed outcome", ("the parsed test outcome",),
                            "restore the run's JUnit XML and re-check")
    return assess_failure(claim.expected_failure, outcome)


def stored_flag_notes(claim: Claim, runs: list[SideRun]) -> list[str]:
    """Consistency check only: where a stored ``failure_match`` flag disagrees with the recomputation."""
    notes = []
    for r in runs:
        result = _assess(claim, r)
        if result is None or r.failure_match is None:
            continue
        if r.failure_match != (result.matched is True):
            notes.append(f"{r.side} run {r.repeat}: stored failure_match={r.failure_match} disagrees with the "
                         f"recomputation ({result.matched}); the recomputation is used")
    return notes


def _side(claim: Claim, runs: list[SideRun]) -> tuple[str | None, FailureMatch | None, list[str]]:
    """Every repeat of one side must agree on status and on what its failure shows."""
    problems = [f"{r.side} run {r.repeat}: {p}" for r in runs for p in r.problems]
    if problems:
        return None, None, problems
    statuses = {r.status for r in runs}
    results = [_assess(claim, r) for r in runs]
    matched = {x.matched if x else None for x in results}
    if len(statuses) != 1 or len(matched) != 1:
        return None, None, [f"inconsistent repeated results on {runs[0].side}: statuses {sorted(statuses)}, "
                            f"symptom matched {sorted(map(str, matched))}"]
    return statuses.pop(), results[0], []


def decide(claim: Claim, runs: list[SideRun], scope: ApprovedScope | None = None) -> Decision:
    """The verdict for one attempt. Pass ``scope`` (the approved attempt) wherever it is known: the live runner and
    every re-check of saved evidence do. Without it only the runs' internal consistency can be checked."""
    behaviour = claim.observable_assertion
    out_of_scope = list(claim.out_of_scope)
    unproven = [behaviour] + out_of_scope
    if claim.clarification_required:
        return Decision("UNVERIFIED", ["the claim needs clarification: " + claim.clarification_required],
                        does_not_prove=unproven, next_action="answer the clarification question")
    invalid = [f"{r.side} run {r.repeat}: {p}" for r in runs for p in r.problems]
    identity = _identity_problems(runs) + (scope_problems(runs, scope) if scope else [])
    if invalid or identity:
        action = ("fix the environment or selector problem and rerun; no conclusion is possible" if invalid else
                  "rerun the approved attempt so both revisions run the identical, approved test")
        return Decision("UNVERIFIED", invalid + identity, does_not_prove=unproven, next_action=action)
    base, base_m, base_problems = _side(claim, [r for r in runs if r.side == "baseline"])
    cand, cand_m, cand_problems = _side(claim, [r for r in runs if r.side == "candidate"])
    if base_problems or cand_problems:
        return Decision("UNVERIFIED", base_problems + cand_problems, does_not_prove=unproven,
                        next_action="rerun the approved attempt; repeated runs disagree, so no conclusion is possible")
    notes = stored_flag_notes(claim, runs)
    if base == "passed" and cand == "passed":
        return Decision("NOT_DEMONSTRATED", ["the test passed on both revisions, so it cannot detect the reported bug"]
                        + notes, does_not_prove=unproven,
                        next_action="try one distinct candidate that covers the missing condition")
    if base == "failed" and base_m is not None and base_m.matched is None and cand in ("passed", "failed"):
        return Decision("UNVERIFIED", [f"baseline failed, but the evidence cannot tie it to the claim: {base_m.reason}",
                                       f"candidate {cand}"] + notes,
                        does_not_prove=unproven, next_action=base_m.next_action,
                        missing_evidence=list(base_m.missing))
    if base == "failed" and base_m is not None and base_m.matched and cand == "passed":
        return Decision("VERIFIED", [f"baseline failed for the claimed reason: {base_m.reason}",
                                     "candidate passed the identical test"] + notes,
                        proves=[f"{behaviour} (exercised by the selected test only)"],
                        does_not_prove=out_of_scope + ["behaviour outside the inputs exercised by this test"],
                        next_action="the fix is demonstrated for this test; review the unproven claims before approving")
    if base == "failed" and base_m is not None and base_m.matched and cand == "failed" and cand_m is not None:
        if cand_m.matched:
            return Decision("STILL_FAILING", [f"baseline: {base_m.reason}",
                                              f"candidate shows the same symptom: {cand_m.reason}"] + notes,
                            does_not_prove=unproven, next_action="the fix does not remove the symptom; stop and review")
    if base == "passed" and cand == "failed" and cand_m is not None:
        if cand_m.matched:
            return Decision("POSSIBLE_REGRESSION", [f"baseline passed; candidate fails with the claimed symptom: "
                                                    f"{cand_m.reason}"] + notes,
                            does_not_prove=unproven, next_action="stop and request human review")
        if cand_m.matched is None:
            return Decision("UNVERIFIED", [f"baseline passed; candidate fails and the evidence cannot tie it to the "
                                           f"claim: {cand_m.reason}"] + notes, does_not_prove=unproven,
                            next_action=cand_m.next_action or "inspect the candidate failure",
                            missing_evidence=list(cand_m.missing))
        return Decision("UNVERIFIED", [f"baseline passed; candidate fails for another reason: {cand_m.reason}"] + notes,
                        does_not_prove=unproven, next_action="inspect the candidate failure; no claim is supported")
    detail = []
    if base == "failed" and base_m is not None and base_m.matched is False:
        detail.append(f"baseline failed, but not for the claimed reason: {base_m.reason}")
    if cand == "failed" and cand_m is not None:
        detail.append(f"candidate failed: {cand_m.reason}")
    action = ("choose a test whose failing assertion exercises the claimed condition; this test's failure supports a "
              "different input or check" if base_m is not None and base_m.matched is False
              else "inspect both excerpts; no claim is supported")
    return Decision("UNVERIFIED", (detail or ["the evidence does not fit any supported pattern"]) + notes,
                    does_not_prove=unproven, next_action=action,
                    missing_evidence=sorted({m for x in (base_m, cand_m) if x for m in x.missing}))
