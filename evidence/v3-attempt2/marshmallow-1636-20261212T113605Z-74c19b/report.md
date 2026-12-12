# Regression Replay: marshmallow-code/marshmallow

**Verdict: NOT_DEMONSTRATED**. The test passes on both revisions, so it cannot show that the fix changed anything.

- Claim: Field's error_messages parameter is annotated to accept dict and list values, not only str
- Source: https://github.com/marshmallow-code/marshmallow/issues/1636
- Baseline: `c530f85f05a99665c7b803533734069b79a00c84`
- Candidate: `3bc191ab3c8cac8356839bcde0918cb6aed4d3a1`
- Candidate pool: 670 tests; primary ranking: bm25

## Attempt 1: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_deserialization.py::test_deserialize_raises_exception_if_input_type_is_incorrect[None-exclude]` (rank 1 of 670 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `939f16aec3c2a2fcb7086b6b7b20d3f34374a6b853e8b49d09d29c23220422e7`
- Overlays: test tests/test_deserialization.py (939f16aec3c2)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `c530f85f05` | 1 | ✓ PASSED | 0 | 7.252 s | - | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `3bc191ab3c` | 1 | ✓ PASSED | 0 | 7.519 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `c530f85f05` | 2 | ✓ PASSED | 0 | 7.179 s | - | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `3bc191ab3c` | 2 | ✓ PASSED | 0 | 7.739 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- Field's error_messages parameter is annotated to accept dict and list values, not only str
- Url and Email fields, which pass the message to validators that expect a string

Next action: try one distinct candidate that covers the missing condition

## Attempt 2: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_deserialization.py::test_deserialize_raises_exception_if_input_type_is_incorrect[None-include]` (rank 1 of 669 remaining by bm25 (bm25(k1=1.5,b=0.75)) after the first test passed on both revisions; missing condition: appear, used, passing, does, allow, accept, str, only)
- Test file sha256: `939f16aec3c2a2fcb7086b6b7b20d3f34374a6b853e8b49d09d29c23220422e7`
- Overlays: test tests/test_deserialization.py (939f16aec3c2)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `c530f85f05` | 1 | ✓ PASSED | 0 | 6.838 s | - | [side.json](attempt-2/baseline-1/side.json) · [JUnit XML](attempt-2/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-1/stdout.tail.txt) |
| candidate `3bc191ab3c` | 1 | ✓ PASSED | 0 | 6.375 s | - | [side.json](attempt-2/candidate-1/side.json) · [JUnit XML](attempt-2/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-1/stdout.tail.txt) |
| baseline `c530f85f05` | 2 | ✓ PASSED | 0 | 6.256 s | - | [side.json](attempt-2/baseline-2/side.json) · [JUnit XML](attempt-2/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-2/stdout.tail.txt) |
| candidate `3bc191ab3c` | 2 | ✓ PASSED | 0 | 5.643 s | - | [side.json](attempt-2/candidate-2/side.json) · [JUnit XML](attempt-2/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- Field's error_messages parameter is annotated to accept dict and list values, not only str
- Url and Email fields, which pass the message to validators that expect a string

Next action: try one distinct candidate that covers the missing condition

