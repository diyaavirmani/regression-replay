# Regression Replay: andialbrecht/sqlparse

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: sqlparse.format(query, reindent=True) aligns '[number] DESC NULLS FIRST' under '[name]' after ORDER BY
- Source: https://github.com/andialbrecht/sqlparse/issues/532#issuecomment-2183010744
- Baseline: `0c4902f3f7aafa8c2e63a375ec307c210842f543`
- Candidate: `b126ba5b2004474e9ad899456c077f976b761319`
- Candidate pool: 9 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_tokenize.py::test_parse_order[ASC NULLS FIRST]` (rank 1 of 9 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `a26ee60a83832e0dee1420ef2f7df84de3d19ce8a92e69fc4f2cc39c91fa8db3`
- Overlays: test tests/test_tokenize.py (a26ee60a8383)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_tokenize.py:180, but the failing assertion does not show the claimed input (sqlparse.format(query, reindent=True)); it exercised: assert len(p.tokens) == 1 |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `0c4902f3f7` | 1 | ✗ FAILED | 1 | 4.983 s | AssertionError at test_tokenize.py:180 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `b126ba5b20` | 1 | ✓ PASSED | 0 | 5.477 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `0c4902f3f7` | 2 | ✗ FAILED | 1 | 5.911 s | AssertionError at test_tokenize.py:180 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `b126ba5b20` | 2 | ✓ PASSED | 0 | 6.005 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- sqlparse.format(query, reindent=True) aligns '[number] DESC NULLS FIRST' under '[name]' after ORDER BY
- the token grouping printed in the original report
- formatting options other than reindent=True

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

