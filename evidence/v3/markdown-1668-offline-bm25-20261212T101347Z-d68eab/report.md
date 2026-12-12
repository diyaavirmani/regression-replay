# Regression Replay: Python-Markdown/markdown

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: markdown.markdown("a \`\`\` b \`\`\`\`\` c") returns \<p\>a \`\`\` b \`\`\`\`\` c\</p\>
- Source: https://github.com/Python-Markdown/markdown/issues/1668
- Baseline: `3d70cfccdc0b54c0783edd5e7d168c5d8bfc0b1e`
- Candidate: `59f6dbc53bf4688c66ca832abb66c6a424f0626f`
- Candidate pool: 2 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `tests/test_syntax/inline/test_code.py::TestCode::test_bigger_end` (rank 1 of 2 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `316dc0e53b759159d758d6edbfaac65f195c915ddbde83adbe7691cca5142bf6`
- Overlays: test tests/test_syntax/inline/test_code.py (316dc0e53b75)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (a \`\`\` b \`\`\`\`\` c); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at test_code.py:86 for the claimed reason: AssertionError at test_code.py:86; input condition 'a \`\`\` b \`\`\`\`\` c' found in "\<tests.test_syntax.inline.test_code.TestCode testMethod=test_bigger_end\>.assertMarkdownRenders( 'a \`\`\` b \`\`\`\`\` c', '\<..." |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `3d70cfccdc` | 1 | ✗ FAILED | 1 | 8.764 s | AssertionError at test_code.py:86 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `59f6dbc53b` | 1 | ✓ PASSED | 0 | 15.707 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `3d70cfccdc` | 2 | ✗ FAILED | 1 | 8.902 s | AssertionError at test_code.py:86 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `59f6dbc53b` | 2 | ✓ PASSED | 0 | 8.246 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the baseline failure does not show the claim: the failing statement does not call markdown; candidate passed

**Proof chain (rules 3)**
- input: contradicted. the failing statement does not call markdown Evidence: baseline run 1: test_code.py:86, statement \`self.assertMarkdownRenders( 'a \`\`\` b \`\`\`\`\` c', '\<p\>a \`\`\` b \`\`\`\`\` c\</p\>' )\`.
- failure: contradicted. the failure is not tied to the reported invocation Evidence: baseline run 1: test_code.py:86, statement \`self.assertMarkdownRenders( 'a \`\`\` b \`\`\`\`\` c', '\<p\>a \`\`\` b \`\`\`\`\` c\</p\>' )\`.
- input: undetermined. no statement calls markdown("a \`\`\` b \`\`\`\`\` c") Evidence: candidate run 1: approved test source.
- outcome: undetermined. input not exercised Evidence: candidate run 1.
- completeness: established. approved revisions, selector, test file hash, overlay, image and repeat count match, and every repeat agrees Evidence: 2 baseline and 2 candidate repeats against the approved attempt.

**What remains unverified**
- markdown.markdown("a \`\`\` b \`\`\`\`\` c") returns \<p\>a \`\`\` b \`\`\`\`\` c\</p\>
- the report's two other inputs (\`a\`\` b and \`\`\`abc\`\`\`\`\`)

Next action: choose a test whose failing assertion exercises the reported input and outcome

