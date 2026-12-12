# Regression Replay: marshmallow-code/marshmallow

**Verdict: NOT_DEMONSTRATED**. The test passes on both revisions, so it cannot show that the fix changed anything.

- Claim: declaring fields.Constant(..., required=True) in a schema does not raise, and loading it returns the constant
- Source: https://github.com/marshmallow-code/marshmallow/issues/2900
- Baseline: `fea5428567960f15be0c9a3a4b99c0d9bb63848c`
- Candidate: `070dde08bad456e743a0d2e1842c142a799a9568`
- Candidate pool: 662 tests; primary ranking: bm25

## Attempt 1: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_fields.py::TestField::test_error_raised_if_missing_is_set_on_required_field` (rank 1 of 662 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `6c70d42f1fd7cb6bfefb6785005cbe7b785e93fba34601412c281e8c516e1b13`
- Overlays: none

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `fea5428567` | 1 | ✓ PASSED | 0 | 7.303 s | - | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `070dde08ba` | 1 | ✓ PASSED | 0 | 7.203 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `fea5428567` | 2 | ✓ PASSED | 0 | 6.26 s | - | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `070dde08ba` | 2 | ✓ PASSED | 0 | 6.308 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- declaring fields.Constant(..., required=True) in a schema does not raise, and loading it returns the constant
- Constant(None) loading (#2868)

Next action: try one distinct candidate that covers the missing condition

## Attempt 2: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_fields.py::TestField::test_error_raised_if_uncallable_validator_passed` (rank 1 of 661 remaining by bm25 (bm25(k1=1.5,b=0.75)) after the first test passed on both revisions; missing condition: 97, has, loading, now, https, code, does, com)
- Test file sha256: `6c70d42f1fd7cb6bfefb6785005cbe7b785e93fba34601412c281e8c516e1b13`
- Overlays: none

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `fea5428567` | 1 | ✓ PASSED | 0 | 7.076 s | - | [side.json](attempt-2/baseline-1/side.json) · [JUnit XML](attempt-2/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-1/stdout.tail.txt) |
| candidate `070dde08ba` | 1 | ✓ PASSED | 0 | 5.449 s | - | [side.json](attempt-2/candidate-1/side.json) · [JUnit XML](attempt-2/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-1/stdout.tail.txt) |
| baseline `fea5428567` | 2 | ✓ PASSED | 0 | 5.237 s | - | [side.json](attempt-2/baseline-2/side.json) · [JUnit XML](attempt-2/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-2/stdout.tail.txt) |
| candidate `070dde08ba` | 2 | ✓ PASSED | 0 | 5.203 s | - | [side.json](attempt-2/candidate-2/side.json) · [JUnit XML](attempt-2/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- declaring fields.Constant(..., required=True) in a schema does not raise, and loading it returns the constant
- Constant(None) loading (#2868)

Next action: try one distinct candidate that covers the missing condition

