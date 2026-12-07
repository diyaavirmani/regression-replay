"""Parse machine-readable test reports and decide whether one side's run is valid evidence.

Nothing here trusts process output or a model. A side counts only when fresh JUnit XML,
produced inside the run's own container, shows exactly the requested test.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .assertion import assertion_evidence, assertion_message, instantiate, parameter_of
from .models import GENERIC_OBSERVABLES, ExpectedFailure, SideRun, TestOutcome, digest, fragment_pieces, is_specific, squash

ASSERTION_TYPES = {
    "org.opentest4j.AssertionFailedError", "java.lang.AssertionError", "org.opentest4j.MultipleFailuresError",
    "junit.framework.AssertionFailedError", "org.junit.ComparisonFailure", "AssertionError",
}
_JAVA_FRAME = re.compile(r"^\s*at\s+([\w$.]+)\.([\w$<>]+)\(([\w$.-]+\.java):(\d+)\)", re.MULTILINE)
_PY_FRAME = re.compile(r"^([^\s:][^:\n]*\.py):(\d+):", re.MULTILINE)
_PY_EXC = re.compile(r"^E\s+([A-Za-z_][\w.]*(?:Error|Exception|Warning|Exit|Interrupt)):", re.MULTILINE)
_MISSING_EXCEPTION = re.compile(r"Expected [\w.$]+ to be thrown, but nothing was thrown|DID NOT RAISE")
_CLOCK_SKEW = timedelta(seconds=5)
_ANSI = re.compile(r"(?:\x1b|#x1B)\[[0-9;]*[A-Za-z]")


def _clean(text: str) -> str:
    """Drop terminal colour codes that some runners write into reports."""
    return _ANSI.sub("", text)


class EvidenceError(ValueError):
    pass


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:  # containers run in UTC
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _strip_call(name: str) -> str:
    return name[:-2] if name.endswith("()") else name


def parse_junit_xml(path: Path) -> tuple[list[TestOutcome], list[datetime]]:
    """Parse one JUnit XML file (Gradle or pytest), including nested suites."""
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise EvidenceError(f"unreadable XML {path.name}: {exc}") from exc
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    if root.tag not in ("testsuite", "testsuites"):
        raise EvidenceError(f"{path.name} is not a JUnit report")
    outcomes: list[TestOutcome] = []
    stamps: list[datetime] = []
    for suite in suites:
        stamp = _parse_timestamp(suite.get("timestamp"))
        if stamp:
            stamps.append(stamp)
        for case in suite.findall("testcase"):
            outcomes.append(_outcome(case))
    return outcomes, stamps


def _seconds(value: str | None) -> float:
    """A JUnit ``time`` attribute; anything that is not a finite, non-negative number counts as 0."""
    try:
        seconds = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return seconds if seconds == seconds and 0 <= seconds < 1e9 else 0.0


def _outcome(case: ET.Element) -> TestOutcome:
    name = _strip_call(case.get("name", ""))
    classname = case.get("classname", "")
    duration = _seconds(case.get("time"))
    failure, error, skipped = case.find("failure"), case.find("error"), case.find("skipped")
    if skipped is not None:
        return TestOutcome(classname=classname, name=name, status="skipped", duration_s=duration,
                           failure_message=(skipped.get("message") or "")[:500])
    node, status = (failure, "failed") if failure is not None else (error, "error") if error is not None else (None, "passed")
    if node is None:
        return TestOutcome(classname=classname, name=name, status="passed", duration_s=duration)
    text = _clean(node.text or "")
    message = _clean(node.get("message") or "")
    ftype = node.get("type")
    if not ftype:
        exc = _PY_EXC.findall(text)
        ftype = exc[-1] if exc else (message.split(":", 1)[0] if re.match(r"^[A-Za-z_][\w.]*:", message) else None)
    # pytest reports errors in setup/teardown as <error>; an exception in the test call is a <failure>
    return TestOutcome(classname=classname, name=name, status=status, duration_s=duration,
                       failure_type=ftype, failure_message=message[:2000],
                       trace_excerpt=text[:6000])


def locate_failure(outcome: TestOutcome, test_file: str, production_markers: list[str]) -> TestOutcome:
    """Find the failing frame inside the test file and any production frames in the trace."""
    trace = outcome.trace_excerpt or ""
    test_name = Path(test_file).name
    location, production = None, []
    for cls, method, file, line in _JAVA_FRAME.findall(trace):
        frame = f"{cls}.{method}({file}:{line})"
        if file == test_name and location is None:
            location = f"{test_name}:{line}"
        elif file != test_name and any(cls.startswith(m) for m in production_markers):
            production.append(frame)
    for file, line in _PY_FRAME.findall(trace):
        norm = file.replace("\\", "/")
        if norm.endswith(test_file) or Path(norm).name == test_name and "/tests/" in "/" + norm:
            location = location or f"{test_name}:{line}"
        elif any(f"/{m}/" in "/" + norm for m in production_markers):
            production.append(f"{norm}:{line}")
    return outcome.model_copy(update={"failure_location": location, "production_frames": production[:20]})


def source_line(test_source: str, location: str | None) -> str | None:
    if not location or ":" not in location:
        return None
    try:
        number = int(location.rsplit(":", 1)[1])
    except ValueError:
        return None
    lines = test_source.splitlines()
    return lines[number - 1].strip()[:300] if 0 < number <= len(lines) else None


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


def _matches_selector(outcome: TestOutcome, classname: str, name: str) -> bool:
    return outcome.classname == classname and outcome.name == name


def validate_side(run: SideRun, xml_paths: list[Path], classname: str, name: str,
                  test_source: str, expected: ExpectedFailure, production_markers: list[str]) -> SideRun:
    """Turn raw artifacts into a validated side record. Any doubt makes the side invalid."""
    problems: list[str] = list(run.problems)
    outcomes: list[TestOutcome] = []
    files = []
    started = _parse_timestamp(run.started_at)
    finished = _parse_timestamp(run.finished_at)
    if run.timed_out:
        problems.append("timeout: the run exceeded its time limit")
    for path in xml_paths:
        files.append({"name": path.name, "sha256": digest(path.read_bytes())})
        try:
            parsed, stamps = parse_junit_xml(path)
        except (EvidenceError, ValueError, OSError) as exc:
            problems.append(str(exc))
            continue
        for stamp in stamps:
            if started and finished and not (started - _CLOCK_SKEW <= stamp <= finished + _CLOCK_SKEW):
                problems.append(f"stale result: {path.name} timestamp {stamp.isoformat()} is outside this run")
        outcomes.extend(parsed)
    if not xml_paths:
        problems.append("missing JUnit XML: the runner produced no machine-readable result")
    elif not outcomes:
        problems.append("empty execution: the report contains no test case")
    selected = [o for o in outcomes if _matches_selector(o, classname, name)]
    others = [o for o in outcomes if not _matches_selector(o, classname, name)]
    if outcomes and not selected:
        problems.append(f"wrong test: {classname}::{name} did not run (saw {', '.join(o.name for o in outcomes[:3])})")
    if others and selected:
        problems.append(f"unexpected additional tests executed: {len(others)}")
    if len(selected) > 1:
        problems.append("the selected test ran more than once in one report")
    status, match, reason = "invalid", None, None
    if len(selected) == 1:
        outcome = selected[0]
        if outcome.status == "skipped":
            problems.append("the selected test was skipped")
        elif outcome.status == "error" and outcome.trace_excerpt and "setup" in (outcome.failure_message or "").lower():
            problems.append("setup error before the test body ran")
        if outcome.status in ("failed", "error"):
            outcome = locate_failure(outcome, run.test_file, production_markers)
            outcome = outcome.model_copy(update={"failing_line": source_line(test_source, outcome.failure_location),
                                                 "assertion": assertion_evidence(outcome, test_source)})
            match, reason = match_failure(expected, outcome)
            selected = [outcome]
        if outcome.status == "passed" and run.exit_code not in (0,):
            problems.append(f"the test passed but the process exited with {run.exit_code} (build or teardown failure)")
        if outcome.status in ("failed", "error") and run.exit_code == 0:
            problems.append("the process exited 0 although the report shows a failure")
        status = "passed" if outcome.status == "passed" else "failed" if outcome.status in ("failed", "error") else "invalid"
    if problems:
        status = "invalid"
    return run.model_copy(update={"outcomes": selected + others[:5], "xml_files": files, "problems": problems,
                                  "status": status, "failure_match": match, "failure_match_reason": reason})
