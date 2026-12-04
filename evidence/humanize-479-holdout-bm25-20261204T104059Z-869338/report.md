# Regression Replay: python-humanize/humanize

**Verdict: VERIFIED**. The same test fails on the baseline for the claimed reason and passes on the candidate.

- Claim: formatting datetime(9999, 12, 31) returns the expected text without OverflowError
- Source: https://github.com/python-humanize/humanize/pull/479
- Baseline: `d16e6352c9785c5ab86de0133222bd22e89b0db2`
- Candidate: `318888db38ac12e5aaf3144546a11b8ebe60555d`
- Candidate pool: 65 tests; primary ranking: bm25

## Attempt 1: VERIFIED

The same test fails on the baseline for the claimed reason and passes on the candidate.

- Test: `tests/test_time.py::test_naturaltime[test_input29-7,995 years from now]` (rank 1 of 65 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `1b9cdf76249080e9238050a29e04cf36979e9b5b7f65d56e4c85d62785d2fa2b`
- Overlays: test tests/test_time.py (1b9cdf762490)

| Evidence step | Finding |
|---|---|
| Text overlap (all) | the selected test's source mentions every literal value from the reported input: 9999. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at test_time.py:213 for the claimed reason: OverflowError raised from /tmp/rr-site/humanize/time.py:66 via test_time.py:213 |
| Verdict | **VERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `d16e6352c9` | 1 | ✗ FAILED | 1 | 7.043 s | OverflowError at test_time.py:213 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `318888db38` | 1 | ✓ PASSED | 0 | 5.94 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `d16e6352c9` | 2 | ✗ FAILED | 1 | 6.305 s | OverflowError at test_time.py:213 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `318888db38` | 2 | ✓ PASSED | 0 | 5.469 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: baseline failed for the claimed reason: OverflowError raised from /tmp/rr-site/humanize/time.py:66 via test_time.py:213; candidate passed the identical test

**What this proves**
- formatting datetime(9999, 12, 31) returns the expected text without OverflowError (exercised by the selected test only)

**What remains unverified**
- other far-future dates or functions than the parameter exercised by the selected test
- behaviour outside the inputs exercised by this test

Next action: the fix is demonstrated for this test; review the unproven claims before approving

