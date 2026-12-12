"""A synthetic, unrelated challenge fixture (EVALUATION ONLY; product code never reads it).

A made-up duration parser has two reported bugs with one test each, in one test file:
  A  "negative durations are accepted"   the test loops over inputs and names each one in the assertion message;
  B  "unitless numbers are accepted"     the test also holds a nested example with a negative duration, so a
                                         method-wide keyword search would wrongly tie it to A.
Each test fails before the fix and passes after it. ``build`` writes both recordings as complete run folders (plan,
approval, events, JUnit XML, attempt record) plus the content-addressed test source, so they go through exactly the
same re-check path as the real recordings. Names, inputs and the framework layout differ from the Kestra case.
"""
from __future__ import annotations

import json
from pathlib import Path

from regression_replay.models import Claim, SideRun, digest
from regression_replay.plan import AttemptPlan, Overlay, ReplayPlan
from regression_replay.policy import scope_digest
from regression_replay.verify import decide

def _utf8(text: str) -> bytes:
    """Exact UTF-8 bytes with LF line endings on every platform (these files are hashed or compared)."""
    return text.encode("utf-8")


TEST_PATH = "src/test/java/org/example/time/DurationParserTest.java"
CLASS = "org.example.time.DurationParserTest"
SOURCE = """package org.example.time;

import static org.junit.jupiter.api.Assertions.assertThrows;

import java.time.DateTimeException;
import java.util.List;
import org.junit.jupiter.api.Test;

class DurationParserTest {
    @Test
    void rejectsNegativeDurations() {
        for (var text : List.of("-5s", "-90m")) {
            var e = assertThrows(
                DateTimeException.class,
                () -> Durations.parse("timeout: " + text),
                text
            );
        }
    }

    @Test
    void rejectsUnitlessNumbers() {
        var e = assertThrows(DateTimeException.class, () -> Durations.parse("timeout: 30"));

        var nested = assertThrows(
            DateTimeException.class,
            () -> Durations.parse("retry: {delay: -5s, timeout: 30s}")
        );
    }
}
"""
LINES = {"rejectsNegativeDurations": 13, "rejectsUnitlessNumbers": 23}
MESSAGES = {"rejectsNegativeDurations": "-5s ==> Expected java.time.DateTimeException to be thrown, but nothing was thrown.",
            "rejectsUnitlessNumbers": "Expected java.time.DateTimeException to be thrown, but nothing was thrown."}


def claims() -> dict[str, Claim]:
    common = dict(repository="example/durations", source_url="https://example.invalid/durations/issues",
                  affected_component="Durations.parse", out_of_scope=["other configuration keys"])
    negative = Claim.model_validate(common | {
        "issue_title": "A negative timeout is accepted", "reported_symptom": "timeout: -5s parses as a valid duration.",
        "triggering_input": "timeout: -5s", "expected_behavior": "timeout: -5s is rejected with a DateTimeException.",
        "observable_assertion": "Durations.parse rejects a negative duration",
        "expected_failure": {"observable": "missing_exception", "conditions": [
            {"kind": "input", "describe": "a negative duration value", "any_of": ["timeout: -5s"]}]}})
    unitless = Claim.model_validate(common | {
        "issue_title": "A timeout without a unit is accepted", "reported_symptom": "timeout: 30 parses although no unit is given.",
        "triggering_input": "timeout: 30", "expected_behavior": "timeout: 30 is rejected with a DateTimeException.",
        "observable_assertion": "Durations.parse rejects a number without a unit",
        "expected_failure": {"observable": "missing_exception", "conditions": [
            {"kind": "input", "describe": "a number with no unit", "any_of": ["timeout: 30"]}]}})
    return {"negative": negative, "unitless": unitless}


def _trace(method: str) -> str:
    return (f"org.opentest4j.AssertionFailedError: {MESSAGES[method]}\n"
            "\tat org.junit.jupiter.api.AssertThrows.assertThrows(AssertThrows.java:73)\n"
            f"\tat {CLASS}.{method}(DurationParserTest.java:{LINES[method]})\n")


def _xml(method: str, failed: bool, stamp: str) -> str:
    body = ""
    if failed:
        body = (f'<failure message="org.opentest4j.AssertionFailedError: {MESSAGES[method]}" '
                f'type="org.opentest4j.AssertionFailedError">{_trace(method)}</failure>')
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuite name="{CLASS}" tests="1" failures="{int(failed)}" '
            f'timestamp="{stamp}"><testcase name="{method}()" classname="{CLASS}" time="0.1">{body}</testcase></testsuite>\n')


def build(dest: Path) -> dict:
    """Write the two synthetic recordings under ``dest``; returns {"runs": {test: run_dir}, "sources": dir}."""
    sources = dest / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    sha = digest(SOURCE)
    (sources / f"{sha}.java").write_bytes(_utf8(SOURCE))
    tested = {"negative": "rejectsNegativeDurations", "unitless": "rejectsUnitlessNumbers"}
    runs = {}
    for key, method in tested.items():
        claim = claims()[key]
        run_id = f"synthetic-{key}"
        run_dir = dest / run_id
        attempt = AttemptPlan(attempt=1, candidate_id=f"junit:{CLASS}.{method}", selector=f"{CLASS}.{method}",
                              classname=CLASS, name=method, test_file=TEST_PATH, test_file_sha256=sha,
                              overlays=[Overlay(path=TEST_PATH, kind="test", applies_to="baseline", sha256=sha,
                                                reason="synthetic")],
                              selected_by="synthetic", selection_reason="synthetic challenge fixture")
        plan = ReplayPlan(run_id=run_id, created_at="2026-12-07T00:00:00+00:00", repository=claim.repository,
                          repository_url="https://example.invalid/durations", baseline="a" * 40, candidate="f" * 40,
                          claim=claim, claim_fingerprint=claim.fingerprint(), profile_fingerprint="p" * 64,
                          pool_fingerprint="q" * 64, candidate_count=2, primary_strategy="synthetic", attempts=[attempt],
                          image="example/jdk@sha256:" + "0" * 64, limits={"cpus": 2}, repeats=2)
        scope = plan.scope(attempt)
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "plan.json").write_bytes(_utf8(plan.model_dump_json(indent=2)))
        (run_dir / "approvals.json").write_bytes(_utf8(json.dumps([{"scope_digest": scope_digest(scope), "plan_run_id": run_id,
                                                             "approved_by": "synthetic", "approved_at": "2026-12-07T00:00:01+00:00",
                                                             "channel": "fixture"}])))
        (run_dir / "events.jsonl").write_bytes(_utf8(json.dumps({"state": "AWAITING_APPROVAL", "scope": scope}) + "\n"))
        records = []
        for repeat in (1, 2):
            for side in ("baseline", "candidate"):
                failed = side == "baseline"
                side_dir = run_dir / "attempt-1" / f"{side}-{repeat}" / "export"
                side_dir.mkdir(parents=True, exist_ok=True)
                xml = _xml(method, failed, "2026-12-07T00:00:30Z")
                name = f"TEST-{CLASS}.xml"
                (side_dir / name).write_bytes(_utf8(xml))
                outcome = {"classname": CLASS, "name": method, "status": "failed" if failed else "passed"}
                if failed:
                    outcome |= {"failure_type": "org.opentest4j.AssertionFailedError",
                                "failure_message": "org.opentest4j.AssertionFailedError: " + MESSAGES[method],
                                "failure_location": f"DurationParserTest.java:{LINES[method]}",
                                "failing_line": SOURCE.splitlines()[LINES[method] - 1].strip(),
                                "trace_excerpt": _trace(method)}
                records.append({"side": side, "repeat": repeat, "revision": ("a" if failed else "f") * 40,
                                "selector": attempt.selector, "test_file": TEST_PATH, "test_file_sha256": sha,
                                "overlay_digest": sha, "started_at": "2026-12-07T00:00:00+00:00",
                                "finished_at": "2026-12-07T00:01:00+00:00", "duration_s": 60.0,
                                "exit_code": 1 if failed else 0, "timed_out": False, "container_image": plan.image,
                                "xml_files": [{"name": name, "sha256": digest(xml.encode())}], "outcomes": [outcome],
                                "status": "failed" if failed else "passed"})
        decision = decide(claim, [SideRun.model_validate(r) for r in records])
        (run_dir / "attempt-1" / "attempt.json").write_bytes(_utf8(json.dumps(
            {"attempt": attempt.model_dump(), "decision": decision.to_dict(), "runs": records}, indent=2)))
        runs[key] = run_dir
    return {"runs": runs, "sources": sources}


def typed_claims() -> dict[str, Claim]:
    """The same two claims with typed proof conditions (rules v3), quoted from the same report text. Written after
    rules v3 existed; on these recordings they are retrospective re-analyses."""
    out = {}
    for key, claim in claims().items():
        value = claim.triggering_input
        out[key] = Claim.model_validate(claim.model_dump() | {"proof": {
            "input": {"callable": "Durations.parse", "language": "java", "quote": value, "exact": True,
                      "arguments": [{"position": 0, "value": '"' + value + '"'}]},
            "expected": {"kind": "raises", "type": "DateTimeException"}}})
    return out
