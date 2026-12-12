# Regression Replay: pyparsing/pyparsing

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: W[0, 1\]("a").parse_string("5").as_dict() returns {'a': '5'} as in 3.3.2, not {'a': ['5']}
- Source: https://github.com/pyparsing/pyparsing/issues/674
- Baseline: `683f428cbff45b4d5751abb9d78ee71039f00cb6`
- Candidate: `850e787a59e6fe6b23ce541e5e163fbff674f64f`
- Candidate pool: 6 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_unit.py::Test04_WithPackrat::testSingleOptionalRepetitionKeepsScalarResultsName` (rank 1 of 6 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `dce895ffdc1b032216744f929698a99b09464ed3356e9453f0d4ffa96bee2549`
- Overlays: test tests/test_unit.py (dce895ffdc1b)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (a, 5, 3.3); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at test_unit.py:3692 for the claimed reason: AssertionError at test_unit.py:3692; input condition '[0, 1\]("a").parse_string("5")' found in '\<tests.test_unit.Test04_WithPackrat testMethod=testSingleOptionalRepetitionKeepsScalarResultsName\>.assertEqual(word[0...' |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `683f428cbf` | 1 | ✗ FAILED | 1 | 9.407 s | AssertionError at test_unit.py:3692 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `850e787a59` | 1 | ✓ PASSED | 0 | 8.166 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `683f428cbf` | 2 | ✗ FAILED | 1 | 8.604 s | AssertionError at test_unit.py:3692 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `850e787a59` | 2 | ✓ PASSED | 0 | 7.61 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- W[0, 1\]("a").parse_string("5").as_dict() returns {'a': '5'} as in 3.3.2, not {'a': ['5']}
- the empty-input line and W * (0, 1), W[..., 1]
- part 2 of the report (infix_notation)

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

