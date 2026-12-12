# Regression Replay: pyparsing/pyparsing

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: expr.validate() on the reported simpleArith-style infixNotation grammar does not raise RecursiveGrammarException
- Source: https://github.com/pyparsing/pyparsing/issues/444
- Baseline: `e9b0b1ba2a0c3e21dc46e16ae5274ae7aa3cb044`
- Candidate: `b3df5294d6f51748868aa8b517add2dd3a5a3313`
- Candidate pool: 6 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_unit.py::Test02_WithoutPackrat::testValidateCorrectlyDetectsInvalidLeftRecursion` (rank 1 of 6 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `a68f63403a792f49cfd0235e37c8d41acf410265a00c3bc4057cf7b52a8f56ef`
- Overlays: test tests/test_unit.py (a68f63403a79)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_unit.py:9126, but expected ['RecursiveGrammarException'], observed AssertionError |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `e9b0b1ba2a` | 1 | ✗ FAILED | 1 | 8.657 s | AssertionError at test_unit.py:9126 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `b3df5294d6` | 1 | ✓ PASSED | 0 | 7.423 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `e9b0b1ba2a` | 2 | ✗ FAILED | 1 | 7.889 s | AssertionError at test_unit.py:9126 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `b3df5294d6` | 2 | ✓ PASSED | 0 | 7.205 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report

**What remains unverified**
- expr.validate() on the reported simpleArith-style infixNotation grammar does not raise RecursiveGrammarException
- left-recursive grammars, which validate() is meant to reject

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

