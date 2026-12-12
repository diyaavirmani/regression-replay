# Regression Replay: pyparsing/pyparsing

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: parser2.parse_string('').as_dict() returns {'fubar': {}} (an empty dict under the name), not {'fubar': []}
- Source: https://github.com/pyparsing/pyparsing/issues/632
- Baseline: `6f2fbcbd359fcf0e66038fa7f57470a30d597c59`
- Candidate: `a6ae98ba59b993d0b6d0475e7cb3b0a33c853f22`
- Candidate pool: 134 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_unit.py::Test04_WithPackrat::testEmptyDictReturnsDictWhenCallingAsDict` (rank 1 of 134 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `4532d92890106c98f45c15cc5e576911fc1c4fca10eae80c887ab10f5d97e15c`
- Overlays: test tests/test_unit.py (4532d9289010)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (fubar); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_unit.py:9527, but the failing assertion does not show the claimed input (parser2.parse_string('').as_dict()); it exercised: fubar; the failing assertion and its message mention fubar |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `6f2fbcbd35` | 1 | ✗ FAILED | 1 | 9.291 s | AssertionError at test_unit.py:9527 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `a6ae98ba59` | 1 | ✓ PASSED | 0 | 8.602 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `6f2fbcbd35` | 2 | ✗ FAILED | 1 | 9.861 s | AssertionError at test_unit.py:9527 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `a6ae98ba59` | 2 | ✓ PASSED | 0 | 8.829 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- parser2.parse_string('').as_dict() returns {'fubar': {}} (an empty dict under the name), not {'fubar': []}
- the non-empty input 'foo bar', which the report says is fine

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

