# Regression Replay: kestra-io/plugin-mongodb

**Verdict: NOT_DEMONSTRATED**. The test passes on both revisions, so it cannot show that the fix changed anything.

- Claim: Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- Source: https://github.com/kestra-io/plugin-mongodb/issues/216
- Baseline: `bd7150a511f624d2f55f0251ababa6f08307cfde`
- Candidate: `d7a43e9ca97d0b07470f140fc4a6a1abb3a985ff`
- Candidate pool: 123 tests; primary ranking: bm25

## Attempt 1: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldKeepNullWhenDriverReadsWrapperKeyAsDocument` (guided, supplied by the reviewer)
- Test file sha256: `a6a1f73a7481f06b6affc81c6495f85981a63caa7d708b667d328ef92cda9a51`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/LoadExtendedJsonTest.java (a6a1f73a7481)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (_id, value, $date); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `bd7150a511` | 1 | ✓ PASSED | 0 | 75.317 s | - | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 1 | ✓ PASSED | 0 | 76.374 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `bd7150a511` | 2 | ✓ PASSED | 0 | 86.746 s | - | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 2 | ✓ PASSED | 0 | 62.856 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- behaviour on a running Kestra server (only the plugin's Load.source path is exercised)
- the null-sibling case ({"$oid": ..., "x": null}), which is a separate symptom

Next action: try one distinct candidate that covers the missing condition

