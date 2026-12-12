# Regression Replay: pypa/packaging

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: copy, deepcopy and pickle.loads(pickle.dumps(...)) of SpecifierSet("\>=1,\<2").to_range() do not raise TypeError
- Source: https://github.com/pypa/packaging/issues/1503
- Baseline: `ecf963ad0dccf246d1e774c7ede599241e9205b0`
- Candidate: `46167dcdb1c8ae42c2dd72d3fdb91564be65a0db`
- Candidate pool: 368 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_ranges.py::test_pickle_has_no_private_references` (rank 1 of 368 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `996deecf5d747c1de8cb76690595b8f49878f3b1b4b91b463801ff77c1492d55`
- Overlays: test tests/test_ranges.py (996deecf5d74)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (\>=1,\<2); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_ranges.py:3025, but expected ['TypeError'], observed AttributeError; the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `ecf963ad0d` | 1 | ✗ FAILED | 1 | 7.634 s | AttributeError at test_ranges.py:3025 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `46167dcdb1` | 1 | ✓ PASSED | 0 | 7.347 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `ecf963ad0d` | 2 | ✗ FAILED | 1 | 7.949 s | AttributeError at test_ranges.py:3025 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `46167dcdb1` | 2 | ✓ PASSED | 0 | 7.69 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report

**What remains unverified**
- copy, deepcopy and pickle.loads(pickle.dumps(...)) of SpecifierSet("\>=1,\<2").to_range() do not raise TypeError
- subclasses and complemented ranges
- other specifier sets than \>=1,\<2

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

