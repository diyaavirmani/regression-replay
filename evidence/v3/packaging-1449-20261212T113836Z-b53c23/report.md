# Regression Replay: pypa/packaging

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: Marker and Requirement given the reported 500-level nested marker raise InvalidMarker / InvalidRequirement, not RecursionError
- Source: https://github.com/pypa/packaging/issues/1449
- Baseline: `7f97c257563e57a85627bb7e2d6b165ccee67fbf`
- Candidate: `4d7875f85e64aa9d56fe69af5eb017e796659fd1`
- Candidate pool: 5 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_requirements.py::TestRequirementParsing::test_error_when_marker_too_deeply_nested` (rank 1 of 5 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `17eca3c6fc7204a1dc8ba156e3e7a3aea169fca19815f9fc02125e66e13b42a9`
- Overlays: test tests/test_requirements.py (17eca3c6fc72)

| Evidence step | Finding |
|---|---|
| Text overlap (some) | the selected test's source mentions ) but not (, python_version \> "3", foo; , 500. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_requirements.py:317, but the failing assertion does not show the claimed input ("(" * 500); it exercised: Requirement(f"name; {marker}"); the failing assertion and its message mention ) |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `7f97c25756` | 1 | ✗ FAILED | 1 | 6.349 s | RecursionError at test_requirements.py:317 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `4d7875f85e` | 1 | ✓ PASSED | 0 | 6.121 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `7f97c25756` | 2 | ✗ FAILED | 1 | 5.841 s | RecursionError at test_requirements.py:317 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `4d7875f85e` | 2 | ✓ PASSED | 0 | 5.297 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report

**What remains unverified**
- Marker and Requirement given the reported 500-level nested marker raise InvalidMarker / InvalidRequirement, not RecursionError
- Metadata.from_email and resolve_dependency_groups
- depths below 496

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

