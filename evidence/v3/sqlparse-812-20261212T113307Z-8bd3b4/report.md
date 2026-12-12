# Regression Replay: andialbrecht/sqlparse

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: sqlparse.split on the reported CREATE TASK ... END; EXECUTE TASK t1; text returns two statements
- Source: https://github.com/andialbrecht/sqlparse/issues/812
- Baseline: `149bebf06c788e93a9b0dbee0e5abbc8e347b8e6`
- Candidate: `e92a032c81d51a6645b4f8c32470481894818ba0`
- Candidate pool: 2 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_split.py::test_split_if_exists_in_begin_end` (rank 1 of 2 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `abd93fe666af6da618a71af574d8a94a7fdcb46f57580b026d782dc4819c2ed9`
- Overlays: test tests/test_split.py (abd93fe666af)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at test_split.py:222 for the claimed reason: AssertionError at test_split.py:222; input condition 'DROP TABLE IF EXISTS temp1;' found in "assert 1 == 2 + where 1 = len(['CREATE TASK t1 AS\\\\nBEGIN\\\\n CREATE OR REPLACE TABLE temp1;\\\\n DROP TABLE IF EXISTS temp..." |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `149bebf06c` | 1 | ✗ FAILED | 1 | 6.301 s | AssertionError at test_split.py:222 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `e92a032c81` | 1 | ✓ PASSED | 0 | 6.087 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `149bebf06c` | 2 | ✗ FAILED | 1 | 6.397 s | AssertionError at test_split.py:222 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `e92a032c81` | 2 | ✓ PASSED | 0 | 5.267 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- sqlparse.split on the reported CREATE TASK ... END; EXECUTE TASK t1; text returns two statements
- IF used as control flow inside BEGIN...END

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

