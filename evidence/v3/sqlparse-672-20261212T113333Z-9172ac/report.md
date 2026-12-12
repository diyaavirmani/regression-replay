# Regression Replay: andialbrecht/sqlparse

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: copy.deepcopy of the statement parsed from 'SELECT * FROM adults WHERE age \< 20' does not raise TypeError
- Source: https://github.com/andialbrecht/sqlparse/issues/672
- Baseline: `8ce446ed3f945f697a166551447f203510f25f2d`
- Candidate: `fac38cd03bea712e096222f16199a7482a4837da`
- Candidate pool: 268 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_regressions.py::test_copy_issue672` (rank 1 of 268 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `0fed8a726ab89d851cd6a4265de4ab592427f4b823f1e65a3f62b779092c47b8`
- Overlays: test tests/test_regressions.py (0fed8a726ab8)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (SELECT * FROM adults WHERE age \< 20); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_regressions.py:445, but TypeError was not raised from production code; the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `8ce446ed3f` | 1 | ✗ FAILED | 1 | 5.8 s | TypeError at test_regressions.py:445 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `fac38cd03b` | 1 | ✓ PASSED | 0 | 5.788 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `8ce446ed3f` | 2 | ✗ FAILED | 1 | 6.27 s | TypeError at test_regressions.py:445 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `fac38cd03b` | 2 | ✓ PASSED | 0 | 6.0 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report

**What remains unverified**
- copy.deepcopy of the statement parsed from 'SELECT * FROM adults WHERE age \< 20' does not raise TypeError
- copy.copy, pickling and other statements than the reported query

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

