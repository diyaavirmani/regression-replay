# Regression Replay: Python-Markdown/markdown

**Verdict: NOT_DEMONSTRATED**. The test passes on both revisions, so it cannot show that the fix changed anything.

- Claim: footnotes referenced from a list item and a block quote in the reported text are numbered in the order of their references, as in 3.8.2
- Source: https://github.com/Python-Markdown/markdown/issues/1561
- Baseline: `5354daf618149f92580a1407c036115753c5df73`
- Candidate: `a5ee2b4aad05531898ab8fd726c7ece31ddadf8b`
- Candidate pool: 1 tests; primary ranking: bm25

## Attempt 1: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_syntax/extensions/test_footnotes.py::TestFootnotes::test_footnote_order_by_doc_order` (rank 1 of 1 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `1fa66805cef0bed1c46352ce2e12dee112fe5d045c2ccee9464a5b377289c7df`
- Overlays: test tests/test_syntax/extensions/test_footnotes.py (1fa66805cef0)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `5354daf618` | 1 | ✓ PASSED | 0 | 8.422 s | - | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `a5ee2b4aad` | 1 | ✓ PASSED | 0 | 8.286 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `5354daf618` | 2 | ✓ PASSED | 0 | 8.341 s | - | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `a5ee2b4aad` | 2 | ✓ PASSED | 0 | 8.381 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- footnotes referenced from a list item and a block quote in the reported text are numbered in the order of their references, as in 3.8.2
- USE_DEFINITION_ORDER set explicitly to False
- rendering through mkdocs

Next action: try one distinct candidate that covers the missing condition

