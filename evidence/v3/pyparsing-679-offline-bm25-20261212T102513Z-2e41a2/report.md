# Regression Replay: pyparsing/pyparsing

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: QuotedString('"', esc_char='\\\\').parse_string(r'"\\101"')[0] returns 'A'
- Source: https://github.com/pyparsing/pyparsing/issues/679
- Baseline: `d979037e1851d3535884989f00dd45f9ad6f28fd`
- Candidate: `cd15b715182d2f8eb31ea1d511c3f755209ef35f`
- Candidate pool: 6 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_unit.py::Test04_WithPackrat::testQuotedStringRawNumericEscapes` (rank 1 of 6 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `f5c4535b940e2fa55c1014589741f53bb9707eb02289f8b7cd2419b7e572d443`
- Overlays: test tests/test_unit.py (f5c4535b940e)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (", \\\\, "\\101", 101, A, "\\x41", x41); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_unit.py:6646, but the failing assertion does not show the claimed input (r'"\\101"'); it exercised: self.assertParseAndCheckList( quoted, src, [expected], f"failed to translate raw numeric escape {src!r}", ); the failing assertion and its message mention ", 101, A |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `d979037e18` | 1 | ✗ FAILED | 1 | 10.452 s | AssertionError at test_unit.py:6646 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `cd15b71518` | 1 | ✓ PASSED | 0 | 8.374 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `d979037e18` | 2 | ✗ FAILED | 1 | 10.819 s | AssertionError at test_unit.py:6646 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `cd15b71518` | 2 | ✓ PASSED | 0 | 9.749 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- QuotedString('"', esc_char='\\\\').parse_string(r'"\\101"')[0] returns 'A'
- the \\u and \\043 examples
- escapes written in non-raw literals

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

