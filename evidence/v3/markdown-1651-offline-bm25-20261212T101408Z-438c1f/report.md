# Regression Replay: Python-Markdown/markdown

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: the reported text renders the code span and keeps the following paragraph
- Source: https://github.com/Python-Markdown/markdown/issues/1651
- Baseline: `7a29324e03725fe279790c2f59d13ebda0eecbe1`
- Candidate: `7c265bc79d8946ac42bb61a39f9052c8e261340f`
- Candidate pool: 3 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_syntax/blocks/test_html_blocks.py::TestHTMLBlocks::test_unterminated_endtag_in_code_span` (rank 1 of 3 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `d780289300af3bcafbba6ac1f828db7cd4660943fbecd586c5c24d6b79343c82`
- Overlays: test tests/test_syntax/blocks/test_html_blocks.py (d780289300af)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at test_html_blocks.py:1795 for the claimed reason: AssertionError at test_html_blocks.py:1795; input condition 'Run \`cmd 2\</dev/null\` here.' found in '\<tests.test_syntax.blocks.test_html_blocks.TestHTMLBlocks testMethod=test_unterminated_endtag_in_code_span\>.assertMar...' |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `7a29324e03` | 1 | ✗ FAILED | 1 | 8.982 s | AssertionError at test_html_blocks.py:1795 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `7c265bc79d` | 1 | ✓ PASSED | 0 | 14.507 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `7a29324e03` | 2 | ✗ FAILED | 1 | 8.623 s | AssertionError at test_html_blocks.py:1795 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `7c265bc79d` | 2 | ✓ PASSED | 0 | 8.107 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- the reported text renders the code span and keeps the following paragraph
- other unterminated tags than the reported \`\</dev/null\` inside a code span

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

