# Regression Replay: andialbrecht/sqlparse

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: sqlparse.split(raw), called with no options, returns statements without the trailing semicolon
- Source: https://github.com/andialbrecht/sqlparse/issues/742
- Baseline: `6eca7aeb407235d7053508a49e2262a395d56b67`
- Candidate: `115e208bd340f175b23964524670418fe6f72c31`
- Candidate pool: 113 tests; primary ranking: bm25

## Attempt 1: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_grouping.py::test_comparison_with_strings[NOT LIKE]` (rank 1 of 113 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `dac344de41c6807b65fe476f1ca1f3b8ee939e54f30f71ac7c3ff03990d2c782`
- Overlays: none

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `6eca7aeb40` | 1 | ✓ PASSED | 0 | 5.902 s | - | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `115e208bd3` | 1 | ✓ PASSED | 0 | 6.211 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `6eca7aeb40` | 2 | ✓ PASSED | 0 | 6.412 s | - | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `115e208bd3` | 2 | ✓ PASSED | 0 | 6.014 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- sqlparse.split(raw), called with no options, returns statements without the trailing semicolon
- an opt-in option that strips semicolons (the report's alternative)

Next action: try one distinct candidate that covers the missing condition

## Attempt 2: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_split.py::test_split_strip_semicolon_procedure` (rank 1 of 112 remaining by bm25 (bm25(k1=1.5,b=0.75)) after the first test passed on both revisions; missing condition: after, default, sqlparse, splitting, end, statements, semicolon, list)
- Test file sha256: `607d832769a7e038da8290d7ec1aec9890422340823c4c9cf69a301a05c657ce`
- Overlays: test tests/test_split.py (607d832769a7)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_split.py:192, but expected an assertion failure, observed TypeError |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `6eca7aeb40` | 1 | ✗ FAILED | 1 | 8.465 s | TypeError at test_split.py:192 | [side.json](attempt-2/baseline-1/side.json) · [JUnit XML](attempt-2/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-1/stdout.tail.txt) |
| candidate `115e208bd3` | 1 | ✓ PASSED | 0 | 7.847 s | - | [side.json](attempt-2/candidate-1/side.json) · [JUnit XML](attempt-2/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-1/stdout.tail.txt) |
| baseline `6eca7aeb40` | 2 | ✗ FAILED | 1 | 8.707 s | TypeError at test_split.py:192 | [side.json](attempt-2/baseline-2/side.json) · [JUnit XML](attempt-2/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-2/stdout.tail.txt) |
| candidate `115e208bd3` | 2 | ✓ PASSED | 0 | 6.685 s | - | [side.json](attempt-2/candidate-2/side.json) · [JUnit XML](attempt-2/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- sqlparse.split(raw), called with no options, returns statements without the trailing semicolon
- an opt-in option that strips semicolons (the report's alternative)

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

