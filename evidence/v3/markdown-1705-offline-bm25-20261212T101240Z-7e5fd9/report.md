# Regression Replay: Python-Markdown/markdown

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: markdown.markdown("#d {id}") with the toc and attr_list extensions renders the heading with a generated id instead of raising TypeError
- Source: https://github.com/Python-Markdown/markdown/issues/1705
- Baseline: `a4d442886060b28f5b51458b00c9c48ca27fe82c`
- Candidate: `dc26ab5c5926bcce53bddf715c590511c8a55dce`
- Candidate pool: 3 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_syntax/extensions/test_toc.py::TestTOCWithAttrList::testBareIdAttribute` (rank 1 of 3 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `898f977e20ade77254b9d70db61f8e137e33bcb080c98eab598f00e0b44545ae`
- Overlays: test tests/test_syntax/extensions/test_toc.py (898f977e20ad)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (#d {id}); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at test_toc.py:1593 for the claimed reason: TypeError raised from markdown/treeprocessors.py:470 via test_toc.py:1593; input condition '#d {id}' found in "\<tests.test_syntax.extensions.test_toc.TestTOCWithAttrList testMethod=testBareIdAttribute\>.assertMarkdownRenders( '#d..." |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `a4d4428860` | 1 | ✗ FAILED | 1 | 8.719 s | TypeError at test_toc.py:1593 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `dc26ab5c59` | 1 | ✓ PASSED | 0 | 9.738 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `a4d4428860` | 2 | ✗ FAILED | 1 | 9.243 s | TypeError at test_toc.py:1593 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `dc26ab5c59` | 2 | ✓ PASSED | 0 | 9.68 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the baseline failure does not show the claim: the failing statement does not call markdown; candidate passed

**Proof chain (rules 3)**
- input: contradicted. the failing statement does not call markdown Evidence: baseline run 1: test_toc.py:1593, statement \`self.assertMarkdownRenders( '#d {id}', '\<h1 id="d"\>d\</h1\>' )\`.
- failure: contradicted. the failure is not tied to the reported invocation Evidence: baseline run 1: test_toc.py:1593, statement \`self.assertMarkdownRenders( '#d {id}', '\<h1 id="d"\>d\</h1\>' )\`.
- input: undetermined. no statement calls markdown("#d {id}", ...) Evidence: candidate run 1: approved test source.
- outcome: undetermined. input not exercised Evidence: candidate run 1.
- completeness: established. approved revisions, selector, test file hash, overlay, image and repeat count match, and every repeat agrees Evidence: 2 baseline and 2 candidate repeats against the approved attempt.

**What remains unverified**
- markdown.markdown("#d {id}") with the toc and attr_list extensions renders the heading with a generated id instead of raising TypeError
- other valueless attributes than id (see #1712 for data-toc-label)

Next action: choose a test whose failing assertion exercises the reported input and outcome

