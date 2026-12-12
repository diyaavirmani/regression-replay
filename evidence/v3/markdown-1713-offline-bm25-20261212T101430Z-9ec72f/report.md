# Regression Replay: Python-Markdown/markdown

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: a fenced block with {.lang linenums=true}, rendered with fenced_code and attr_list but not codehilite, does not raise TypeError
- Source: https://github.com/Python-Markdown/markdown/issues/1713
- Baseline: `b818f419a14b871efc93f18249790456375646c6`
- Candidate: `6c359afebabad18c6c4cc54b92f3c9787f2b19cc`
- Candidate pool: 11 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_syntax/extensions/test_fenced_code.py::TestFencedCode::testFencedCodeFalseBooleanAttrWithoutCodehilite` (rank 1 of 11 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `529393019ebc1d23f15f2bd9125efda5b099dfdfc54134a199abc7cd6715bf49`
- Overlays: test tests/test_syntax/extensions/test_fenced_code.py (529393019ebc)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (fenced_code, attr_list); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_fenced_code.py:478, but the failing assertion does not show the claimed input (linenums=true); it exercised: \`\`\`{.py linenums=false} # Some python code \`\`\`; \<pre\>\<code class="language-py"\># Some python code \</code\>\</pre\>; the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `b818f419a1` | 1 | ✗ FAILED | 1 | 8.913 s | TypeError at test_fenced_code.py:478 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `6c359afeba` | 1 | ✓ PASSED | 0 | 8.532 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `b818f419a1` | 2 | ✗ FAILED | 1 | 8.635 s | TypeError at test_fenced_code.py:478 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `6c359afeba` | 2 | ✓ PASSED | 0 | 8.903 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report

**What remains unverified**
- a fenced block with {.lang linenums=true}, rendered with fenced_code and attr_list but not codehilite, does not raise TypeError
- bare linenums, guess_lang and noclasses
- output with codehilite enabled

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

