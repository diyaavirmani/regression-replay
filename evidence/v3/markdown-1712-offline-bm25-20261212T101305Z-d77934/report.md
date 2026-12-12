# Regression Replay: Python-Markdown/markdown

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: markdown.markdown("# Hello {: data-toc-label }", extensions=["toc", "attr_list"]) returns \<h1 id="hello"\>Hello\</h1\>
- Source: https://github.com/Python-Markdown/markdown/issues/1712
- Baseline: `4177c1b8f38541b40111f0258919e000d1a76a50`
- Candidate: `2c96e36ba4750cf18583d62e2fcecff49e077419`
- Candidate pool: 3 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_syntax/extensions/test_toc.py::TestTOCWithAttrList::testBareDataTocLabelAttribute` (rank 1 of 3 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `21e81328d9a3fc226f2807dc7a77ace5af32c27dd515b7bb808dab4b676f0b9d`
- Overlays: test tests/test_syntax/extensions/test_toc.py (21e81328d9a3)

| Evidence step | Finding |
|---|---|
| Text overlap (some) | the selected test's source mentions toc but not # Hello {: data-toc-label }, attr_list. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at test_toc.py:1618 for the claimed reason: TypeError raised from markdown/treeprocessors.py:470 via test_toc.py:1618; input condition '# Hello {: data-toc-label }' found in '\<tests.test_syntax.extensions.test_toc.TestTOCWithAttrList testMethod=testBareDataTocLabelAttribute\>.assertMarkdownRe...' |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `4177c1b8f3` | 1 | ✗ FAILED | 1 | 8.324 s | TypeError at test_toc.py:1618 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `2c96e36ba4` | 1 | ✓ PASSED | 0 | 9.473 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `4177c1b8f3` | 2 | ✗ FAILED | 1 | 9.371 s | TypeError at test_toc.py:1618 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `2c96e36ba4` | 2 | ✓ PASSED | 0 | 9.862 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the baseline failure does not show the claim: the failing statement does not call markdown; candidate passed

**Proof chain (rules 3)**
- input: contradicted. the failing statement does not call markdown Evidence: baseline run 1: test_toc.py:1618, statement \`self.assertMarkdownRenders( '# Hello {: data-toc-label }', '\<h1 id="hello"\>Hello\</h1\>', expected_attrs={ 'toc_tokens': [{ 'level': 1, 'id': 'hello', 'name': 'He\`.
- failure: contradicted. the failure is not tied to the reported invocation Evidence: baseline run 1: test_toc.py:1618, statement \`self.assertMarkdownRenders( '# Hello {: data-toc-label }', '\<h1 id="hello"\>Hello\</h1\>', expected_attrs={ 'toc_tokens': [{ 'level': 1, 'id': 'hello', 'name': 'He\`.
- input: undetermined. no statement calls markdown("# Hello {: data-toc-label }", extensions=["toc", "attr_list"]) Evidence: candidate run 1: approved test source.
- outcome: undetermined. input not exercised Evidence: candidate run 1.
- completeness: established. approved revisions, selector, test file hash, overlay, image and repeat count match, and every repeat agrees Evidence: 2 baseline and 2 candidate repeats against the approved attempt.

**What remains unverified**
- markdown.markdown("# Hello {: data-toc-label }", extensions=["toc", "attr_list"]) returns \<h1 id="hello"\>Hello\</h1\>
- a valueless id attribute (#1705)
- an explicit empty data-toc-label=""

Next action: choose a test whose failing assertion exercises the reported input and outcome

