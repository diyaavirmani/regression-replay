# Regression Replay: pyparsing/pyparsing

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: after leave_whitespace(recursive=True), scan_string("1:2") finds no match
- Source: https://github.com/pyparsing/pyparsing/issues/633
- Baseline: `77c50a89cd0b91005b570a1c926900f484ca4421`
- Candidate: `d0673488e389b36989f495d5006b78f0b9ff9527`
- Candidate pool: 22 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_issue_633.py::test_issue_633_recursive_whitespace_bug` (rank 1 of 22 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `011776e169bd3850721c60768b18c31186b0bacc88ebee0ef897253e90f64b0c`
- Overlays: test tests/test_issue_633.py (011776e169bd)

| Evidence step | Finding |
|---|---|
| Text overlap (some) | the selected test's source mentions 1:1, 1:2, 1:a but not :. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at test_issue_633.py:9 for the claimed reason: AssertionError at test_issue_633.py:9; input condition '"1:2"' found in 'assert not list(expr.scan_string("1:2"))' |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `77c50a89cd` | 1 | ✗ FAILED | 1 | 7.405 s | AssertionError at test_issue_633.py:9 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `d0673488e3` | 1 | ✓ PASSED | 0 | 7.378 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `77c50a89cd` | 2 | ✗ FAILED | 1 | 9.159 s | AssertionError at test_issue_633.py:9 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `d0673488e3` | 2 | ✓ PASSED | 0 | 8.082 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- after leave_whitespace(recursive=True), scan_string("1:2") finds no match
- leave_whitespace without recursion, which the report says already works

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

