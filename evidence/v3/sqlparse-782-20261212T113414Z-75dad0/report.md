# Regression Replay: andialbrecht/sqlparse

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: sqlparse.format of the reported CTE query with strip_whitespace=True returns the text without the space before ')'
- Source: https://github.com/andialbrecht/sqlparse/issues/782
- Baseline: `a8de06e16d3b3bbf7fdb2f176e1e5153ca3f98a0`
- Candidate: `0c4902f3f7aafa8c2e63a375ec307c210842f543`
- Candidate pool: 1 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_format.py::test_strip_ws_removes_trailing_ws_in_groups` (rank 1 of 1 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `1c69983ac0ae0769dc3abcdfc4a3c4319739ee82dff2978b55fab79a8c1d127f`
- Overlays: test tests/test_format.py (1c69983ac0ae)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_format.py:754, but the failing assertion does not show the claimed input (with cte as ( select * from t1 where col1 = col2 ) select * from cte); it exercised: assert formatted == expected |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `a8de06e16d` | 1 | ✗ FAILED | 1 | 5.98 s | AssertionError at test_format.py:754 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `0c4902f3f7` | 1 | ✓ PASSED | 0 | 6.699 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `a8de06e16d` | 2 | ✗ FAILED | 1 | 6.582 s | AssertionError at test_format.py:754 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `0c4902f3f7` | 2 | ✓ PASSED | 0 | 7.654 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the baseline failure does not show the claim: the failing statement exercised another input: argument 0 of sqlparse.format('( where foo = bar ) from', strip_whitespace=True) is str '( where foo = bar ) from', not str 'with cte as ( select * from t1 where col1 = col2 ) select * from cte'; candidate passed

**Proof chain (rules 3)**
- input: contradicted. the failing statement exercised another input: argument 0 of sqlparse.format('( where foo = bar ) from', strip_whitespace=True) is str '( where foo = bar ) from', not str 'with cte as ( select * from t1 where col1 = col2 ) select * from cte' Observed: argument 0 of sqlparse.format('( where foo = bar ) from', strip_whitespace=True) is str '( where foo = bar ) from', not str 'with cte as ( select * from t1 where col1 = col2 ) select * from cte'. Evidence: baseline run 1: test_format.py:754, statement \`assert formatted == expected\`.
- failure: contradicted. the failure is not tied to the reported invocation Evidence: baseline run 1: test_format.py:754, statement \`assert formatted == expected\`.
- input: contradicted. no statement calls format("with cte as ( select * from t1 where col1 = col2 ) select * from cte", strip_whitespace=True): argument 0 of sqlparse.format('( where foo = bar ) from', strip_whitespace=True) is str '( where foo = bar ) from', not str 'with cte as ( select * from t1 where col1 = col2 ) select * from cte'; argument 0 of sqlparse.format('( where foo = bar ) from', strip_whitespace=True) is str '( where foo = bar ) from', not str 'with cte as ( select * from t1 where col1 = col2 ) select * from cte' Evidence: candidate run 1: approved test source.
- outcome: undetermined. input not exercised Evidence: candidate run 1.
- completeness: established. approved revisions, selector, test file hash, overlay, image and repeat count match, and every repeat agrees Evidence: 2 baseline and 2 candidate repeats against the approved attempt.

**What remains unverified**
- sqlparse.format of the reported CTE query with strip_whitespace=True returns the text without the space before ')'
- reindent=True
- other queries with a space before a closing parenthesis

Next action: choose a test whose failing assertion exercises the reported input and outcome

