# Regression Replay: marshmallow-code/marshmallow

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: list(OneOf(choices=[], labels=["extra"]).options()) returns []
- Source: https://github.com/marshmallow-code/marshmallow/issues/2869
- Baseline: `070dde08bad456e743a0d2e1842c142a799a9568`
- Candidate: `65374df0c31cdc45acc4435741779298201306a2`
- Candidate pool: 251 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_validate.py::test_oneof_options` (rank 1 of 251 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `cab3859a14947bef09affb42e03f099068a7d62f0b785d3320dfa99a2083dedb`
- Overlays: test tests/test_validate.py (cab3859a1494)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (extra); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_validate.py:730, but the failing assertion does not show the claimed input (OneOf(choices=[], labels=["extra"])); it exercised: assert list(oneof.options()) == expected; the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `070dde08ba` | 1 | ✗ FAILED | 1 | 6.772 s | AssertionError at test_validate.py:730 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `65374df0c3` | 1 | ✓ PASSED | 0 | 6.871 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `070dde08ba` | 2 | ✗ FAILED | 1 | 7.248 s | AssertionError at test_validate.py:730 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `65374df0c3` | 2 | ✓ PASSED | 0 | 7.285 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- list(OneOf(choices=[], labels=["extra"]).options()) returns []
- raising or warning when labels outnumber choices

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

