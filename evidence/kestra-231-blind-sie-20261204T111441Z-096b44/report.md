# Regression Replay: kestra-io/plugin-mongodb

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- Source: https://github.com/kestra-io/plugin-mongodb/issues/216
- Baseline: `bd7150a511f624d2f55f0251ababa6f08307cfde`
- Candidate: `d7a43e9ca97d0b07470f140fc4a6a1abb3a985ff`
- Candidate pool: 123 tests; primary ranking: sie

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper` (rank 1 of 123 by sie (Qwen/Qwen3-Reranker-4B))
- Test file sha256: `a6a1f73a7481f06b6affc81c6495f85981a63caa7d708b667d328ef92cda9a51`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/LoadExtendedJsonTest.java (a6a1f73a7481)

| Evidence step | Finding |
|---|---|
| Text overlap (all) | the selected test's source mentions every literal value from the reported input: _id, value, $date. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at LoadExtendedJsonTest.java:294, but the failing assertion does not concern the claimed observable ['$date', '$numberLong']; the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

**Superlinked Inference Engine** (`Qwen/Qwen3-Reranker-4B`) ranked 123 of 123 discovered tests in 2236.131 ms (40,575 input tokens, 142 credits). Raw reranker relevance scores as returned by the model; they are not probabilities or calibrated confidence.

| Rank | Test | Raw score |
|---|---|---|
| 1 | `junit:io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper` | 0.99636829 |
| 2 | `junit:io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldFailWithRecordAndFieldWhenExtendedJsonWrapperIsMalformed` | 0.9921456 |
| 3 | `junit:io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull` | 0.99210781 |

Execution evidence supported the selection: no: the selected test ran cleanly, but its baseline failure concerns a different condition than the claim.

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `bd7150a511` | 1 | ✗ FAILED | 1 | 102.527 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:294 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 1 | ✓ PASSED | 0 | 103.875 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `bd7150a511` | 2 | ✗ FAILED | 1 | 105.481 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:294 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 2 | ✓ PASSED | 0 | 100.294 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: baseline failed, but not for the claimed reason: the failing assertion does not concern the claimed observable ['$date', '$numberLong']

**What remains unverified**
- Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- behaviour on a running Kestra server (only the plugin's Load.source path is exercised)
- the null-sibling case ({"$oid": ..., "x": null}), which is a separate symptom

Next action: inspect both excerpts; no claim is supported

