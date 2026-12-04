# Regression Replay: kestra-io/plugin-mongodb

**Verdict: UNVERIFIED**. The evidence is missing, inconsistent or environmental; no claim is supported.

- Claim: Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- Source: https://github.com/kestra-io/plugin-mongodb/issues/216
- Baseline: `bd7150a511f624d2f55f0251ababa6f08307cfde`
- Candidate: `d7a43e9ca97d0b07470f140fc4a6a1abb3a985ff`
- Candidate pool: 123 tests; primary ranking: sie

## Attempt 1: UNVERIFIED

- Test: `io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper` (rank 1 of 123 by sie (Qwen/Qwen3-Reranker-4B))
- Test file sha256: `a6a1f73a7481f06b6affc81c6495f85981a63caa7d708b667d328ef92cda9a51`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/LoadExtendedJsonTest.java (a6a1f73a7481)
- Input coverage: reported input (the test uses the reported values: _id, value, $date)

| Side | Run | Result | Exit | Duration | Failure |
|---|---|---|---|---|---|
| baseline `bd7150a511` | 1 | ✗ FAILED | 1 | 102.527 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:294 |
| candidate `d7a43e9ca9` | 1 | ✓ PASSED | 0 | 103.875 s | - |
| baseline `bd7150a511` | 2 | ✗ FAILED | 1 | 105.481 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:294 |
| candidate `d7a43e9ca9` | 2 | ✓ PASSED | 0 | 100.294 s | - |

Reasons: baseline failed, but not for the claimed reason: the failing assertion does not concern the claimed observable ['$date', '$numberLong']

**What remains unverified**
- Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- behaviour on a running Kestra server (only the plugin's Load.source path is exercised)
- the null-sibling case ({"$oid": ..., "x": null}), which is a separate symptom

Next action: inspect both excerpts; no claim is supported

