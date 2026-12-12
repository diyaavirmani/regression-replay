"""JUnit XML parsing and the per-side validity rules (synthetic product checks, not historical cases)."""
from pathlib import Path

import pytest

from regression_replay.evidence import EvidenceError, match_failure, parse_junit_xml, validate_side
from regression_replay.models import ExpectedFailure, SideRun, TestOutcome

TEST_SOURCE = "\n".join(["line"] * 40 + ["        var e = assertThrows(IllegalArgumentException.class, () -> parse());"] + ["x"] * 20)

GRADLE_FAIL = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="pkg.FooTest" tests="1" skipped="0" failures="1" errors="0" timestamp="2026-12-04T10:00:30.000Z" time="1.2">
  <testcase name="bar()" classname="pkg.FooTest" time="0.4">
    <failure message="$date ==&gt; Expected java.lang.IllegalArgumentException to be thrown, but nothing was thrown." type="org.opentest4j.AssertionFailedError">org.opentest4j.AssertionFailedError: $date ==&gt; Expected java.lang.IllegalArgumentException to be thrown, but nothing was thrown.
	at org.junit.jupiter.api.AssertThrows.assertThrows(AssertThrows.java:73)
	at pkg.FooTest.bar(FooTest.java:41)
</failure>
  </testcase>
</testsuite>"""

GRADLE_PASS = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="pkg.FooTest" tests="1" timestamp="2026-12-04T10:00:30Z"><testcase name="bar()" classname="pkg.FooTest" time="0.1"/></testsuite>"""

PYTEST_OVERFLOW = """<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests"><testsuite name="pytest" errors="0" failures="1" skipped="0" tests="1" time="0.2" timestamp="2026-12-04T10:00:31.5" hostname="h">
<testcase classname="tests.test_time" name="test_far[case]" time="0.01"><failure message="OverflowError: date value out of range">tests/test_time.py:41: in test_far
    assert humanize.naturaltime(value) == expected
/tmp/rr-site/humanize/time.py:120: in naturaltime
    delta = now - value
E   OverflowError: date value out of range</failure></testcase></testsuite></testsuites>"""


def write(tmp_path: Path, text: str, name="TEST-pkg.FooTest.xml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def run(side="baseline", exit_code=1, timed_out=False, started="2026-12-04T10:00:00+00:00", finished="2026-12-04T10:01:00+00:00",
        test_file="src/test/java/pkg/FooTest.java") -> SideRun:
    return SideRun(side=side, repeat=1, revision="b" * 40, selector="pkg.FooTest.bar", test_file=test_file,
                   test_file_sha256="t" * 64, overlay_digest=None, started_at=started, finished_at=finished, duration_s=60,
                   exit_code=exit_code, timed_out=timed_out, container_image="img")


# The fixture's assertion message names the wrapper ("$date ==> ..."), the evidence tied to the failing assertion.
MISSING = ExpectedFailure(observable="missing_exception", assertion_terms=["$date"])


def test_gradle_failure_matches_missing_exception(tmp_path):
    result = validate_side(run(), [write(tmp_path, GRADLE_FAIL)], "pkg.FooTest", "bar", TEST_SOURCE, MISSING, ["pkg."])
    assert result.status == "failed" and not result.problems
    assert result.failure_match is True
    assert result.outcomes[0].failure_location == "FooTest.java:41"
    assert "assertThrows" in result.outcomes[0].failing_line


def test_missing_exception_is_not_a_value_mismatch(tmp_path):
    result = validate_side(run(), [write(tmp_path, GRADLE_FAIL)], "pkg.FooTest", "bar", TEST_SOURCE,
                           ExpectedFailure(observable="assertion_mismatch"), ["pkg."])
    assert result.failure_match is False


def test_pass_needs_exit_zero(tmp_path):
    ok = validate_side(run(exit_code=0), [write(tmp_path, GRADLE_PASS)], "pkg.FooTest", "bar", "", MISSING, [])
    assert ok.status == "passed"
    broken = validate_side(run(exit_code=1), [write(tmp_path, GRADLE_PASS)], "pkg.FooTest", "bar", "", MISSING, [])
    assert broken.status == "invalid" and "build or teardown" in broken.problems[0]


def test_failure_with_exit_zero_is_invalid(tmp_path):
    result = validate_side(run(exit_code=0), [write(tmp_path, GRADLE_FAIL)], "pkg.FooTest", "bar", TEST_SOURCE, MISSING, [])
    assert result.status == "invalid"


def test_missing_xml(tmp_path):
    result = validate_side(run(), [], "pkg.FooTest", "bar", "", MISSING, [])
    assert result.status == "invalid" and "missing JUnit XML" in result.problems[0]


def test_stale_xml_is_rejected(tmp_path):
    stale = GRADLE_PASS.replace("2026-12-04T10:00:30Z", "2026-12-03T09:00:00Z")
    result = validate_side(run(exit_code=0), [write(tmp_path, stale)], "pkg.FooTest", "bar", "", MISSING, [])
    assert result.status == "invalid" and "stale result" in result.problems[0]


def test_empty_execution(tmp_path):
    empty = '<testsuite name="pkg.FooTest" tests="0" timestamp="2026-12-04T10:00:30Z"></testsuite>'
    result = validate_side(run(exit_code=0), [write(tmp_path, empty)], "pkg.FooTest", "bar", "", MISSING, [])
    assert "empty execution" in " ".join(result.problems)


def test_wrong_test_detected(tmp_path):
    other = GRADLE_PASS.replace('name="bar()"', 'name="baz()"')
    result = validate_side(run(exit_code=0), [write(tmp_path, other)], "pkg.FooTest", "bar", "", MISSING, [])
    assert result.status == "invalid" and "wrong test" in result.problems[0]


def test_unexpected_additional_tests(tmp_path):
    extra = GRADLE_PASS.replace("</testsuite>", '<testcase name="baz()" classname="pkg.FooTest" time="0.1"/></testsuite>')
    result = validate_side(run(exit_code=0), [write(tmp_path, extra)], "pkg.FooTest", "bar", "", MISSING, [])
    assert result.status == "invalid" and "unexpected additional tests" in result.problems[0]


def test_skipped_test_is_invalid(tmp_path):
    skipped = GRADLE_PASS.replace('time="0.1"/>', 'time="0.1"><skipped/></testcase>')
    result = validate_side(run(exit_code=0), [write(tmp_path, skipped)], "pkg.FooTest", "bar", "", MISSING, [])
    assert result.status == "invalid" and "skipped" in result.problems[0]


def test_timeout_is_invalid(tmp_path):
    result = validate_side(run(timed_out=True, exit_code=None), [], "pkg.FooTest", "bar", "", MISSING, [])
    assert any("timeout" in p for p in result.problems)


def test_unreadable_xml(tmp_path):
    with pytest.raises(EvidenceError):
        parse_junit_xml(write(tmp_path, "<testsuite"))


def test_pytest_overflow_from_production_frame(tmp_path):
    path = write(tmp_path, PYTEST_OVERFLOW, "junit.xml")
    outcomes, stamps = parse_junit_xml(path)
    assert outcomes[0].failure_type == "OverflowError" and stamps
    result = validate_side(run(test_file="tests/test_time.py"), [path], "tests.test_time", "test_far[case]",
                           "\n".join(["x"] * 40 + ["    assert humanize.naturaltime(value) == expected"]),
                           ExpectedFailure(observable="exception_raised", exception_types=["OverflowError"]), ["humanize"])
    assert result.failure_match is True
    assert result.outcomes[0].production_frames == ["/tmp/rr-site/humanize/time.py:120"]


def test_exception_without_production_frame_does_not_match():
    outcome = TestOutcome(classname="t", name="n", status="failed", failure_type="OverflowError",
                          failure_location="test_time.py:3", production_frames=[])
    ok, reason = match_failure(ExpectedFailure(observable="exception_raised", exception_types=["OverflowError"]), outcome)
    assert not ok and "not raised from production code" in reason


def test_failure_outside_the_test_file_does_not_match():
    outcome = TestOutcome(classname="t", name="n", status="failed", failure_type="java.lang.AssertionError",
                          failure_message="Expected x to be thrown, but nothing was thrown", failure_location=None)
    ok, _ = match_failure(MISSING, outcome)
    assert not ok


def test_assertion_terms_must_concern_the_observable():
    outcome = TestOutcome(classname="t", name="n", status="failed", failure_type="java.lang.AssertionError",
                          failure_message="Expected: a collection with size <7000>", failure_location="T.java:9",
                          failing_line="assertThat(rows, hasSize(7000));")
    expected = ExpectedFailure(observable="assertion_mismatch", assertion_terms=["store: true"])
    assert match_failure(expected, outcome)[0] is False
    warned = outcome.model_copy(update={"failing_line": "assertThat(warnings, contains(\"store: true\"));"})
    assert match_failure(expected, warned)[0] is True
    # a generic word such as "warn" is not enough on its own, even where it appears in the failing line
    generic = ExpectedFailure(observable="assertion_mismatch", assertion_terms=["warn"])
    assert match_failure(generic, warned.model_copy(update={"failing_line": "assertThat(warnings, empty());"}))[0] is False


def test_terminal_colour_codes_are_removed(tmp_path):
    coloured = PYTEST_OVERFLOW.replace('message="OverflowError: date value out of range"',
                                       'message="OverflowError: #x1B[91mdate#x1B[0m value out of range"')
    outcomes, _ = parse_junit_xml(write(tmp_path, coloured, "junit.xml"))
    assert outcomes[0].failure_message == "OverflowError: date value out of range"


def test_missing_exception_must_concern_the_reported_input():
    outcome = TestOutcome(classname="t", name="n", status="failed", failure_type="org.opentest4j.AssertionFailedError",
                          failure_message="null ==> Expected java.lang.IllegalArgumentException to be thrown, but nothing was thrown.",
                          failure_location="T.java:9", failing_line="var e = assertThrows(")
    expected = ExpectedFailure(observable="missing_exception", assertion_terms=["$date", "$numberLong"])
    ok, reason = match_failure(expected, outcome)
    assert not ok and "cannot show" in reason  # only the first line was recorded: undetermined, not a match
    reported = outcome.model_copy(update={"failure_message": "$date ==> Expected java.lang.IllegalArgumentException to be thrown, but nothing was thrown."})
    assert match_failure(expected, reported)[0] is True
