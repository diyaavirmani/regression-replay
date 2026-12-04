# Regression Replay: kestra-io/plugin-mongodb

**Verdict: VERIFIED**. The same test fails on the baseline for the claimed reason and passes on the candidate.

- Claim: Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- Source: https://github.com/kestra-io/plugin-mongodb/issues/216
- Baseline: `bd7150a511f624d2f55f0251ababa6f08307cfde`
- Candidate: `d7a43e9ca97d0b07470f140fc4a6a1abb3a985ff`
- Candidate pool: 123 tests; primary ranking: changed_first

## Attempt 1: VERIFIED

The same test fails on the baseline for the claimed reason and passes on the candidate.

- Test: `io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull` (rank 1 of 123 by changed_first (diff-order))
- Test file sha256: `a6a1f73a7481f06b6affc81c6495f85981a63caa7d708b667d328ef92cda9a51`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/LoadExtendedJsonTest.java (a6a1f73a7481)

| Evidence step | Finding |
|---|---|
| Text overlap (some) | the selected test's source mentions _id, value but not $date. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at LoadExtendedJsonTest.java:279 for the claimed reason: AssertionFailedError: the expected exception was not raised (at LoadExtendedJsonTest.java:279) |
| Verdict | **VERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `bd7150a511` | 1 | ✗ FAILED | 1 | 60.812 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:279 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 1 | ✓ PASSED | 0 | 50.856 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `bd7150a511` | 2 | ✗ FAILED | 1 | 45.971 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:279 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 2 | ✓ PASSED | 0 | 51.437 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: baseline failed for the claimed reason: AssertionFailedError: the expected exception was not raised (at LoadExtendedJsonTest.java:279); candidate passed the identical test

**What this proves**
- Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field (exercised by the selected test only)

**What remains unverified**
- behaviour on a running Kestra server (only the plugin's Load.source path is exercised)
- the null-sibling case ({"$oid": ..., "x": null}), which is a separate symptom
- behaviour outside the inputs exercised by this test

Next action: the fix is demonstrated for this test; review the unproven claims before approving

