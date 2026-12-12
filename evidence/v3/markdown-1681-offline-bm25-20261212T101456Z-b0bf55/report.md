# Regression Replay: Python-Markdown/markdown

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: the reported text renders [^2] as its own footnote item \<li id="fn:2"\>
- Source: https://github.com/Python-Markdown/markdown/issues/1681
- Baseline: `27c014198021f71442301319981a3ed366ae2ad1`
- Candidate: `b818f419a14b871efc93f18249790456375646c6`
- Candidate pool: 3 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_syntax/extensions/test_footnotes.py::TestFootnotes::test_indented_footnote_definition_within_footnote_definition` (rank 1 of 3 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `f77f0057bae09d3f8953b6368edcfc0523bdbe430bb325ca11da190f6c7e77f5`
- Overlays: test tests/test_syntax/extensions/test_footnotes.py (f77f0057bae0)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (footnotes); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at test_footnotes.py:642, but the failing assertion does not show the claimed observable (\<li id="fn:2"\>); it exercised: Main[^1]. [^1\]: First [^2\]: Second; \<p\>Main\<sup id="fnref:1"\>\<a class="footnote-ref" href="#fn:1"\>1\</a\>\</sup\>.\</p\>; the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `27c0141980` | 1 | ✗ FAILED | 1 | 8.385 s | AssertionError at test_footnotes.py:642 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `b818f419a1` | 1 | ✓ PASSED | 0 | 7.954 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `27c0141980` | 2 | ✗ FAILED | 1 | 8.525 s | AssertionError at test_footnotes.py:642 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `b818f419a1` | 2 | ✓ PASSED | 0 | 8.388 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report; the claim states no typed outcome: a legacy assertion_mismatch claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- the reported text renders [^2] as its own footnote item \<li id="fn:2"\>
- the referenced variant ([^1\]: First [^2])

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

