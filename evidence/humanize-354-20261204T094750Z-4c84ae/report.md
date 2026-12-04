# Regression Replay: python-humanize/humanize

**Verdict: VERIFIED**. The same test fails on the baseline for the claimed reason and passes on the candidate.

- Claim: fractional(2.9999999) returns '3'
- Source: https://github.com/python-humanize/humanize/pull/354
- Baseline: `e1a5c7c9efe9f82edc89a2df8c2b599516a87dcb`
- Candidate: `08cf2c3026cfd7c553e397e1d91ea069eb2a4978`
- Candidate pool: 82 tests; primary ranking: bm25

## Attempt 1: VERIFIED

- Test: `tests/test_number.py::test_fractional[2.9999999-3]` (rank 1 of 82 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `c0c824cd81c93edd0dc17d94f30c34edb4e9c9d2b08d14cae3f5d68a61e5b211`
- Overlays: test tests/test_number.py (c0c824cd81c9)
- Input coverage: reported input (the test uses the reported values: 2.9999999)

| Side | Run | Result | Exit | Duration | Failure |
|---|---|---|---|---|---|
| baseline `e1a5c7c9ef` | 1 | ✗ FAILED | 1 | 9.75 s | AssertionError at test_number.py:198 |
| candidate `08cf2c3026` | 1 | ✓ PASSED | 0 | 9.959 s | - |
| baseline `e1a5c7c9ef` | 2 | ✗ FAILED | 1 | 9.658 s | AssertionError at test_number.py:198 |
| candidate `08cf2c3026` | 2 | ✓ PASSED | 0 | 11.091 s | - |

Reasons: baseline failed for the claimed reason: AssertionError at test_number.py:198; candidate passed the identical test

**What this proves**
- fractional(2.9999999) returns '3' (exercised by the selected test only)

**What remains unverified**
- other inputs than the parameter exercised by the selected test
- behaviour outside the inputs exercised by this test

Next action: the fix is demonstrated for this test; review the unproven claims before approving

