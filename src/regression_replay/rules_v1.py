"""Matching rules v1, frozen verbatim from commit 1352802 (src/regression_replay/{evidence,verify}.py).

Never used for a new decision. Every attempt recorded before rules v2 was decided by these functions, so they are
kept only to show that each recorded verdict is exactly what the rules in force at the time produced from the stored
records (report re-rendering, ``evaluate.py metrics``). Re-evaluation under the current rules is separate and never
overwrites a recorded result. Known defects, fixed in v2 and disclosed in
docs/verification.md: an empty ``assertion_terms`` list accepted any missing exception; terms were searched in the
first line of the failing statement plus the message; ``decide`` trusted stored ``failure_match`` flags; a missing
overlay digest beside populated ones was accepted; repeat ids and counts were not checked against the plan.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import Claim, ExpectedFailure, SideRun, TestOutcome, Verdict

ASSERTION_TYPES = {
    "org.opentest4j.AssertionFailedError", "java.lang.AssertionError", "org.opentest4j.MultipleFailuresError",
    "junit.framework.AssertionFailedError", "org.junit.ComparisonFailure", "AssertionError",
}
_MISSING_EXCEPTION = re.compile(r"Expected [\w.$]+ to be thrown, but nothing was thrown|DID NOT RAISE")

def _concerns_terms(expected: ExpectedFailure, outcome: TestOutcome, message: str) -> tuple[bool, str]:
    """When the claim names observable terms, the failing assertion must mention one of them."""
    if not expected.assertion_terms:
        return True, ""
    haystack = ((outcome.failing_line or "") + "\n" + message).lower()
    if any(term.lower() in haystack for term in expected.assertion_terms):
        return True, ""
    return False, "the failing assertion does not concern the claimed observable " + str(expected.assertion_terms)


def match_failure(expected: ExpectedFailure, outcome: TestOutcome) -> tuple[bool, str]:
    """Does this failure show the claimed symptom? Decided only from parsed evidence."""
    if outcome.status not in ("failed", "error"):
        return False, "the test did not fail"
    if not outcome.failure_location:
        return False, "no failing frame inside the selected test file"
    message = outcome.failure_message or ""
    trace = outcome.trace_excerpt or ""
    ftype = outcome.failure_type or ""
    simple = ftype.rsplit(".", 1)[-1]
    missing = bool(_MISSING_EXCEPTION.search(message) or _MISSING_EXCEPTION.search(trace[:800]))
    terms_ok, terms_reason = _concerns_terms(expected, outcome, message)
    if expected.observable == "missing_exception":
        if ftype in ASSERTION_TYPES or simple in {"AssertionFailedError", "AssertionError", "Failed"}:
            if missing and not terms_ok:
                return False, terms_reason
            if missing:
                return True, f"{simple}: the expected exception was not raised (at {outcome.failure_location})"
        return False, f"expected a missing-exception assertion, observed {simple or 'unknown failure'}"
    if expected.observable == "assertion_mismatch":
        if not (ftype in ASSERTION_TYPES or simple in {"AssertionFailedError", "AssertionError"}):
            return False, f"expected an assertion failure, observed {simple or 'unknown failure'}"
        if missing:
            return False, "the assertion that failed was an expected-exception check, not a value check"
        if not terms_ok:
            return False, terms_reason
        return True, f"{simple} at {outcome.failure_location}"
    # exception_raised
    if simple not in {t.rsplit('.', 1)[-1] for t in expected.exception_types}:
        return False, f"expected {expected.exception_types}, observed {simple or 'unknown failure'}"
    if not outcome.production_frames:
        return False, f"{simple} was not raised from production code"
    return True, f"{simple} raised from {outcome.production_frames[-1]} via {outcome.failure_location}"

RULES = "1"


@dataclass
class Decision:
    verdict: Verdict
    reasons: list[str]
    proves: list[str] = field(default_factory=list)
    does_not_prove: list[str] = field(default_factory=list)
    next_action: str = ""

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def _identity_problems(runs: list[SideRun]) -> list[str]:
    problems = []
    selectors = {r.selector for r in runs}
    if len(selectors) != 1:
        problems.append("different selectors ran on the two sides")
    hashes = {r.test_file_sha256 for r in runs}
    if len(hashes) != 1:
        problems.append("test source differs between runs (hash mismatch)")
    overlays = {r.overlay_digest for r in runs}
    if len(overlays) > 1 and None not in overlays:
        problems.append("overlay digest differs between runs")
    for side in ("baseline", "candidate"):
        revisions = {r.revision for r in runs if r.side == side}
        if len(revisions) > 1:
            problems.append(f"{side} runs used different revisions")
    if {r.side for r in runs} != {"baseline", "candidate"}:
        problems.append("both revisions must be executed")
    return problems


def _consistent(runs: list[SideRun]) -> tuple[str | None, bool | None, list[str]]:
    """Every repeat of one side must agree on status and on whether the failure matched."""
    problems = [f"{r.side} run {r.repeat}: {p}" for r in runs for p in r.problems]
    statuses = {r.status for r in runs}
    matches = {r.failure_match for r in runs}
    if problems:
        return None, None, problems
    if len(statuses) != 1 or len(matches) != 1:
        return None, None, [f"inconsistent repeated results on {runs[0].side}: {sorted(map(str, statuses))}"]
    return statuses.pop(), matches.pop(), []


def decide(claim: Claim, runs: list[SideRun]) -> Decision:
    behaviour = claim.observable_assertion
    out_of_scope = list(claim.out_of_scope)
    if claim.clarification_required:
        return Decision("UNVERIFIED", ["the claim needs clarification: " + claim.clarification_required],
                        does_not_prove=[behaviour] + out_of_scope, next_action="answer the clarification question")
    identity = _identity_problems(runs)
    if identity:
        return Decision("UNVERIFIED", identity, does_not_prove=[behaviour] + out_of_scope,
                        next_action="rerun with identical test content on both revisions")
    base, base_match, base_problems = _consistent([r for r in runs if r.side == "baseline"])
    cand, cand_match, cand_problems = _consistent([r for r in runs if r.side == "candidate"])
    if base_problems or cand_problems:
        return Decision("UNVERIFIED", base_problems + cand_problems, does_not_prove=[behaviour] + out_of_scope,
                        next_action="fix the environment or selector problem and rerun; no conclusion is possible")
    reason_base = next((r.failure_match_reason for r in runs if r.side == "baseline" and r.failure_match_reason), None)
    reason_cand = next((r.failure_match_reason for r in runs if r.side == "candidate" and r.failure_match_reason), None)
    if base == "failed" and base_match and cand == "passed":
        return Decision("VERIFIED", [f"baseline failed for the claimed reason: {reason_base}", "candidate passed the identical test"],
                        proves=[f"{behaviour} (exercised by the selected test only)"],
                        does_not_prove=out_of_scope + ["behaviour outside the inputs exercised by this test"],
                        next_action="the fix is demonstrated for this test; review the unproven claims before approving")
    if base == "passed" and cand == "passed":
        return Decision("NOT_DEMONSTRATED", ["the test passed on both revisions, so it cannot detect the reported bug"],
                        does_not_prove=[behaviour] + out_of_scope,
                        next_action="try one distinct candidate that covers the missing condition")
    if base == "failed" and base_match and cand == "failed" and cand_match:
        return Decision("STILL_FAILING", [f"baseline: {reason_base}", f"candidate shows the same symptom: {reason_cand}"],
                        does_not_prove=[behaviour] + out_of_scope, next_action="the fix does not remove the symptom; stop and review")
    if base == "passed" and cand == "failed":
        if cand_match:
            return Decision("POSSIBLE_REGRESSION", [f"baseline passed; candidate fails with the claimed symptom: {reason_cand}"],
                            does_not_prove=[behaviour] + out_of_scope, next_action="stop and request human review")
        return Decision("UNVERIFIED", [f"baseline passed; candidate fails for another reason: {reason_cand}"],
                        does_not_prove=[behaviour] + out_of_scope, next_action="inspect the candidate failure; no claim is supported")
    detail = []
    if base == "failed" and not base_match:
        detail.append(f"baseline failed, but not for the claimed reason: {reason_base}")
    if cand == "failed":
        detail.append(f"candidate failed: {reason_cand}")
    return Decision("UNVERIFIED", detail or ["the evidence does not fit any supported pattern"],
                    does_not_prove=[behaviour] + out_of_scope, next_action="inspect both excerpts; no claim is supported")
