"""The deterministic verdict. Rankers and language models never reach this function."""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import Claim, SideRun, Verdict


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
