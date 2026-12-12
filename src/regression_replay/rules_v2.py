"""Matching and decision rules v2, frozen verbatim from commit 8873a48 (src/regression_replay/{evidence,verify}.py).

Rules v2 (2026-12-07) matched hand-written condition fragments against text tied to the failing assertion. A review
on 2026-12-12 showed that input and observable roles collapse into one whitespace-squashed text search there: a test
of ``drink("mint")`` could verify a claim about ``drink("iced tea")`` because "iced tea" was the expected operand, and
``"ab"`` matched ``"a b"``. Rules v3 (verify.py, proof.py) replace them for every new decision. These functions are
kept only so that every verdict computed under rules v2 (the published re-check and the #231 diagnostic) can
be reproduced exactly; they never decide a new run. The assertion evidence they read is built by ``assertion.py``, which
is kept unchanged for the same reason.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .assertion import assertion_message, instantiate, parameter_of
from .models import GENERIC_OBSERVABLES, Claim, ExpectedFailure, SideRun, TestOutcome, Verdict, fragment_pieces, is_specific, squash

ASSERTION_TYPES = {
    "org.opentest4j.AssertionFailedError", "java.lang.AssertionError", "org.opentest4j.MultipleFailuresError",
    "junit.framework.AssertionFailedError", "org.junit.ComparisonFailure", "AssertionError",
}
_MISSING_EXCEPTION = re.compile(r"Expected [\w.$]+ to be thrown, but nothing was thrown|DID NOT RAISE")

if TYPE_CHECKING:
    from .verify import ApprovedScope

RULES = "2"


@dataclass(frozen=True)
class FailureMatch:
    """Whether one failure shows the claimed symptom.

    ``matched`` is True (it does), False (the evidence shows something else) or None (the evidence cannot tell;
    ``missing`` names what would settle it and ``next_action`` how to get it)."""

    matched: bool | None
    reason: str
    missing: tuple[str, ...] = ()
    next_action: str = ""
    evidence: str = ""  # "statement" when the whole failing statement was available, else "message and line only"


def _observable(expected: ExpectedFailure, outcome: TestOutcome) -> tuple[bool, str]:
    """The kind of failure, before any condition: a missing exception, a value check or a production exception."""
    message = outcome.failure_message or ""
    trace = outcome.trace_excerpt or ""
    ftype = outcome.failure_type or ""
    simple = ftype.rsplit(".", 1)[-1]
    missing = bool(_MISSING_EXCEPTION.search(message) or _MISSING_EXCEPTION.search(trace[:800]))
    if expected.observable == "missing_exception":
        if (ftype in ASSERTION_TYPES or simple in {"AssertionFailedError", "AssertionError", "Failed"}) and missing:
            return True, f"{simple}: the expected exception was not raised (at {outcome.failure_location})"
        return False, f"expected a missing-exception assertion, observed {simple or 'unknown failure'}"
    if expected.observable == "assertion_mismatch":
        if not (ftype in ASSERTION_TYPES or simple in {"AssertionFailedError", "AssertionError"}):
            return False, f"expected an assertion failure, observed {simple or 'unknown failure'}"
        if missing:
            return False, "the assertion that failed was an expected-exception check, not a value check"
        return True, f"{simple} at {outcome.failure_location}"
    if simple not in {t.rsplit('.', 1)[-1] for t in expected.exception_types}:
        return False, f"expected {expected.exception_types}, observed {simple or 'unknown failure'}"
    if not outcome.production_frames:
        return False, f"{simple} was not raised from production code"
    return True, f"{simple} raised from {outcome.production_frames[-1]} via {outcome.failure_location}"


def _scope(outcome: TestOutcome) -> tuple[list[str], list[str], bool]:
    """The texts a condition may be found in, all tied to the failing assertion, plus unresolved names.

    With the whole statement: the statement with recorded values filled in, every string it builds, its message,
    the recorded values and the parameter id. Without it (older records keep only the first line): the message, that
    line and the parameter id. Never the rest of the test method or file."""
    ev = outcome.assertion
    if ev is not None:
        texts = [instantiate(ev.statement, ev.bindings), *ev.inputs, ev.message, *ev.bindings.values()]
        if ev.parameter:
            texts.append(ev.parameter)
        return texts, list(ev.unresolved), True
    texts = [assertion_message(outcome), outcome.failing_line or ""]
    if parameter_of(outcome):
        texts.append(parameter_of(outcome) or "")
    return texts, [], False


def _found(fragment: str, texts: list[str]) -> str | None:
    """The text containing every literal piece of the fragment in order (whitespace-insensitive). A ``...`` gap
    stays inside one JSON object or list, so two pieces can never be joined across separate values."""
    pieces = fragment_pieces(fragment)
    if not pieces:
        return None
    pattern = re.compile("[^{}\\[\\]]*?".join(re.escape(p) for p in pieces))
    return next((t for t in texts if pattern.search(squash(t))), None)


def _show(text: str, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit - 3] + "..."


def assess_failure(expected: ExpectedFailure, outcome: TestOutcome) -> FailureMatch:
    """Does this failure show the claimed symptom? Decided only from parsed evidence tied to the failing assertion."""
    if outcome.status not in ("failed", "error"):
        return FailureMatch(False, "the test did not fail")
    if not outcome.failure_location:
        return FailureMatch(False, "no failing frame inside the selected test file")
    ok, base = _observable(expected, outcome)
    if not ok:
        return FailureMatch(False, base)
    conditions = expected.all_conditions()
    generic_observable = expected.observable in GENERIC_OBSERVABLES
    texts, unresolved, whole = _scope(outcome)
    scope_kind = "statement" if whole else "message and line only"
    if not conditions:
        if not generic_observable:
            return FailureMatch(True, base, evidence=scope_kind)
        return FailureMatch(None, f"{base}; but the claim names no input or observable condition, so this failure "
                                  "cannot be told apart from any other failing assertion of the same kind",
                            ("a condition quoted from the report that the failing assertion must show, such as the "
                             "distinguishing input",),
                            "write a new claim version with the report's distinguishing input as a condition, have "
                            "it approved, and re-evaluate the recorded evidence", scope_kind)
    matched, contradicted, undetermined = [], [], []
    for cond in conditions:
        hit = next(((f, t) for f in cond.any_of if (t := _found(f, texts))), None)
        if hit:
            matched.append((cond, hit[0], hit[1]))
        elif whole and not unresolved:
            contradicted.append(cond)
        else:
            undetermined.append(cond)
    if contradicted:
        shown = "; ".join(_show(x) for x in (outcome.assertion.inputs if outcome.assertion else [])[:2]) or \
            _show(outcome.assertion.statement if outcome.assertion else "")
        cond = contradicted[0]
        return FailureMatch(False, f"the failing assertion does not show the claimed {cond.kind} "
                                   f"({' | '.join(cond.any_of)}); it exercised: {shown}", evidence=scope_kind)
    if undetermined:
        cond = undetermined[0]
        if not whole:
            missing = ("the whole failing statement and the values it used (this record keeps only its first line "
                       "and message)",)
            action = ("re-check against the approved test source (rr recheck), or rerun with the "
                      "current runner, which records the whole statement")
        else:
            missing = (f"the value of {', '.join(unresolved)} when the assertion failed",)
            action = "rerun so the assertion message or the test parameter records that value"
        return FailureMatch(None, f"{base}; the evidence cannot show whether the failing assertion used the claimed "
                                  f"{cond.kind} ({' | '.join(cond.any_of)})", missing, action, scope_kind)
    if generic_observable and not any(is_specific(fragment) for _, fragment, _ in matched):
        words = sorted({fragment for _, fragment, _ in matched})
        return FailureMatch(None, f"{base}; only generic words matched ({', '.join(words)}), which many unrelated "
                                  "assertions would also show",
                            ("a specific condition quoted from the report, such as the distinguishing input or the "
                             "exact text the check should produce",),
                            "write a new claim version with a specific condition, have it approved, and re-evaluate",
                            scope_kind)
    detail = "; ".join(f"{c.kind} condition {f!r} found in {_show(t, 120)!r}" for c, f, t in matched)
    return FailureMatch(True, f"{base}; {detail}", evidence=scope_kind)


def match_failure(expected: ExpectedFailure, outcome: TestOutcome) -> tuple[bool, str]:
    """Compatibility form of :func:`assess_failure`: True only when the evidence shows the claimed symptom."""
    result = assess_failure(expected, outcome)
    return result.matched is True, result.reason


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
