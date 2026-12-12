# Regression Replay: andialbrecht/sqlparse

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: the reported CREATE TRIGGER ... END; text is one statement, not two
- Source: https://github.com/andialbrecht/sqlparse/issues/784
- Baseline: `073099d963e904ca45817e85d10bd81bf2b4373a`
- Candidate: `791e25de46f443597d99314cfd1a68217bcaf970`
- Candidate pool: 1 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_split.py::test_split_multiple_case_in_begin` (rank 1 of 1 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `28d8917cc41d1755e78416e79c9ad6bd9e781938ed0ad09a12e41d771fab3d48`
- Overlays: test tests/test_split.py (28d8917cc41d)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_split.py:209, but expected an assertion failure, observed FileNotFoundError |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `073099d963` | 1 | ✗ FAILED | 1 | 6.33 s | FileNotFoundError at test_split.py:209 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `791e25de46` | 1 | ✓ PASSED | 0 | 6.024 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `073099d963` | 2 | ✗ FAILED | 1 | 6.39 s | FileNotFoundError at test_split.py:209 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `791e25de46` | 2 | ✓ PASSED | 0 | 5.337 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- the reported CREATE TRIGGER ... END; text is one statement, not two
- the token structure printed by the report (pprint of tokens)

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

