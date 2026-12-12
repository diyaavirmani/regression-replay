# Regression Replay: Python-Markdown/markdown

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: markdown.markdown('term\\n: definition\\n' * 600, extensions=['def_list']) returns HTML instead of raising RecursionError
- Source: https://github.com/Python-Markdown/markdown/issues/1700
- Baseline: `86d1e46b40673a85b68b75bb88a96d553647d07c`
- Candidate: `26e43de464fb2d682df917d4fcaf4d376f767564`
- Candidate pool: 3 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_syntax/extensions/test_def_list.py::TestDefListNestingLimit::test_nesting_stops_short_of_the_recursion_limit` (rank 1 of 3 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `0597d448563bf225f05343f4022051b79fc12320ba8d0d3f1553a1a720c0a621`
- Overlays: test tests/test_syntax/extensions/test_def_list.py (0597d448563b)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (term\\n: definition\\n, def_list, 600); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_def_list.py:339, but expected ['RecursionError'], observed AssertionError; the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `86d1e46b40` | 1 | ✗ FAILED | 1 | 10.681 s | AssertionError at test_def_list.py:339 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `26e43de464` | 1 | ✓ PASSED | 0 | 9.08 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `86d1e46b40` | 2 | ✗ FAILED | 1 | 17.801 s | AssertionError at test_def_list.py:339 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `26e43de464` | 2 | ✓ PASSED | 0 | 9.334 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report

**What remains unverified**
- markdown.markdown('term\\n: definition\\n' * 600, extensions=['def_list']) returns HTML instead of raising RecursionError
- lists and blockquotes, which the report says are already guarded

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

