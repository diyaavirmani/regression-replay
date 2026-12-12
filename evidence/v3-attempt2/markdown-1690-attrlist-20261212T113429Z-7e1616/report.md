# Regression Replay: Python-Markdown/markdown

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: markdown.markdown('__[A\](u){target="_blank"}__: x', extensions=['attr_list']) renders the link inside \<strong\> with target="_blank"
- Source: https://github.com/Python-Markdown/markdown/issues/1690
- Baseline: `0bfd8c3efb728fd47e910a7564d80503f6dac9b8`
- Candidate: `a198bb39b2cfd0c6a976bc5498a31224fe3f05a0`
- Candidate pool: 2 tests; primary ranking: bm25

## Attempt 1: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_syntax/inline/test_emphasis.py::TestCommonMark::test_commonmark` (rank 1 of 2 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `78e0118f7055b9c37f714d59dba025ffa659a7ee699874ecaef3484be6f51804`
- Overlays: test tests/test_syntax/inline/test_emphasis.py (78e0118f7055)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (__[A\](u){target="_blank"}__: x, attr_list); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `0bfd8c3efb` | 1 | ✓ PASSED | 0 | 8.178 s | - | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `a198bb39b2` | 1 | ✓ PASSED | 0 | 7.602 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `0bfd8c3efb` | 2 | ✓ PASSED | 0 | 8.517 s | - | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `a198bb39b2` | 2 | ✓ PASSED | 0 | 8.163 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- markdown.markdown('__[A\](u){target="_blank"}__: x', extensions=['attr_list']) renders the link inside \<strong\> with target="_blank"
- the same input without attr_list
- \`__foo _bar__\` and the other inputs without an attribute list

Next action: try one distinct candidate that covers the missing condition

## Attempt 2: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_syntax/inline/test_emphasis.py::TestEmphasis::test_advanced_nesting` (rank 1 of 1 remaining by bm25 (bm25(k1=1.5,b=0.75)) after the first test passed on both revisions; missing condition: way, hit, link, target, blank, inside, strong, text)
- Test file sha256: `78e0118f7055b9c37f714d59dba025ffa659a7ee699874ecaef3484be6f51804`
- Overlays: test tests/test_syntax/inline/test_emphasis.py (78e0118f7055)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (__[A\](u){target="_blank"}__: x, attr_list); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_emphasis.py:344, but AssertionError at test_emphasis.py:344; the evidence cannot show whether the failing assertion used the claimed input ('__[A\](u){target="_blank"}__: x', extensions=['attr_list']); the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `0bfd8c3efb` | 1 | ✗ FAILED | 1 | 9.805 s | AssertionError at test_emphasis.py:344 | [side.json](attempt-2/baseline-1/side.json) · [JUnit XML](attempt-2/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-1/stdout.tail.txt) |
| candidate `a198bb39b2` | 1 | ✓ PASSED | 0 | 9.886 s | - | [side.json](attempt-2/candidate-1/side.json) · [JUnit XML](attempt-2/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-1/stdout.tail.txt) |
| baseline `0bfd8c3efb` | 2 | ✗ FAILED | 1 | 8.354 s | AssertionError at test_emphasis.py:344 | [side.json](attempt-2/baseline-2/side.json) · [JUnit XML](attempt-2/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-2/stdout.tail.txt) |
| candidate `a198bb39b2` | 2 | ✓ PASSED | 0 | 9.193 s | - | [side.json](attempt-2/candidate-2/side.json) · [JUnit XML](attempt-2/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-2/stdout.tail.txt) |

Reasons: the baseline failure does not show the claim: the failing statement does not call markdown; candidate passed

**Proof chain (rules 3)**
- input: contradicted. the failing statement does not call markdown Evidence: baseline run 1: test_emphasis.py:344, statement \`self.assertMarkdownRenders( self.dedent( """ **a*bc** *a**b**c**d**e**f* ***a**b*cd**e*f*** ***a**b*cd*e**f*** ***a**b*cd*e**f*g*h*** ***a***bc**d*e*** *a**b**c\`.
- failure: contradicted. the failure is not tied to the reported invocation Evidence: baseline run 1: test_emphasis.py:344, statement \`self.assertMarkdownRenders( self.dedent( """ **a*bc** *a**b**c**d**e**f* ***a**b*cd**e*f*** ***a**b*cd*e**f*** ***a**b*cd*e**f*g*h*** ***a***bc**d*e*** *a**b**c\`.
- input: undetermined. no statement calls markdown('__[A\](u){target="_blank"}__: x', extensions=['attr_list']) Evidence: candidate run 1: approved test source.
- outcome: undetermined. input not exercised Evidence: candidate run 1.
- completeness: established. approved revisions, selector, test file hash, overlay, image and repeat count match, and every repeat agrees Evidence: 2 baseline and 2 candidate repeats against the approved attempt.

**What remains unverified**
- markdown.markdown('__[A\](u){target="_blank"}__: x', extensions=['attr_list']) renders the link inside \<strong\> with target="_blank"
- the same input without attr_list
- \`__foo _bar__\` and the other inputs without an attribute list

Next action: choose a test whose failing assertion exercises the reported input and outcome

