# Regression Replay: andialbrecht/sqlparse

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: sqlparse.split on the reported BEGIN TRANSACTION ... END TRANSACTION; text returns 4 statements
- Source: https://github.com/andialbrecht/sqlparse/issues/826
- Baseline: `acd8e5817b5be5f9b9a7b159c1bacc45179f4e44`
- Candidate: `5ca50a2ee9b39e9efeea33e01f132d628144fb69`
- Candidate pool: 2 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_split.py::test_split_begin_transaction_formatted` (rank 1 of 2 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `835302e74c62bccfb4376c9ce85227a3af6c72783e6fa8a818ee50a1dfb9cc7d`
- Overlays: test tests/test_split.py (835302e74c62)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (BEGIN TRANSACTION; DELETE FROM , ., USING , WHERE , = , ; INSERT INTO , SELECT * FROM , ; END TRANSACTION;); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_split.py:282, but the failing assertion does not show the claimed input (BEGIN TRANSACTION; \| END TRANSACTION;); it exercised: assert len(stmts) == 4; the failing assertion and its message mention ., USING , WHERE , = , SELECT * FROM |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `acd8e5817b` | 1 | ✗ FAILED | 1 | 6.35 s | AssertionError at test_split.py:282 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `5ca50a2ee9` | 1 | ✓ PASSED | 0 | 6.164 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `acd8e5817b` | 2 | ✗ FAILED | 1 | 6.445 s | AssertionError at test_split.py:282 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `5ca50a2ee9` | 2 | ✓ PASSED | 0 | 5.486 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- sqlparse.split on the reported BEGIN TRANSACTION ... END TRANSACTION; text returns 4 statements
- other BEGIN ... END block forms (procedures, triggers), which are separate reports

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

