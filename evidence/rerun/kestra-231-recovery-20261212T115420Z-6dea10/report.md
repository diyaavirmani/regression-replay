# Regression Replay: kestra-io/plugin-mongodb

**Verdict: UNVERIFIED**. The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Claim: Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- Source: https://github.com/kestra-io/plugin-mongodb/issues/216
- Baseline: `bd7150a511f624d2f55f0251ababa6f08307cfde`
- Candidate: `d7a43e9ca97d0b07470f140fc4a6a1abb3a985ff`
- Candidate pool: 123 tests; primary ranking: bm25

## Attempt 1: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper` (rank 1 of 123 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `a6a1f73a7481f06b6affc81c6495f85981a63caa7d708b667d328ef92cda9a51`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/LoadExtendedJsonTest.java (a6a1f73a7481)

| Evidence step | Finding |
|---|---|
| Text overlap (all) | the selected test's source mentions every literal value from the reported input: _id, value, $date. Text overlap alone does not show the input was exercised. |
| Observed failure (different condition) | every baseline run failed at LoadExtendedJsonTest.java:294, but the failing assertion does not show the claimed observable ($date \| $numberLong); it exercised: {"_id": 2, "o": {"$oid": "64b7f0a1c2d3e4f5a6b7c8d9", "x": null}}; the failing assertion and its message mention none of the reported input values |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `bd7150a511` | 1 | ✗ FAILED | 1 | 57.519 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:294 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 1 | ✓ PASSED | 0 | 51.707 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `bd7150a511` | 2 | ✗ FAILED | 1 | 49.726 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:294 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 2 | ✓ PASSED | 0 | 44.18 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report (legacy claims are not converted for java tests); the claim states no typed outcome: a legacy missing_exception claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- behaviour on a running Kestra server (only the plugin's Load.source path is exercised)
- the null-sibling case ({"$oid": ..., "x": null}), which is a separate symptom

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

## Attempt 2: UNVERIFIED

The test failed before the fix and passed after it, but the baseline failure concerns a different condition than the reported bug, so this red-to-green result does not support the claim.

- Test: `io.kestra.plugin.mongodb.LoadExtendedJsonTest.shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull` (recovery: attempt 1 (shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper) failed on the baseline for another input: its failing assertion exercised {"_id": 2, "o": {"$oid": "64b7f0a1c2d3e4f5a6b7c8d9", "x": null}}, not $date \| $numberLong. Rank 1 of 122 remaining by bm25 (bm25(k1=1.5,b=0.75)) for the claim plus the missing condition; it covers holds)
- Test file sha256: `a6a1f73a7481f06b6affc81c6495f85981a63caa7d708b667d328ef92cda9a51`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/LoadExtendedJsonTest.java (a6a1f73a7481)

| Evidence step | Finding |
|---|---|
| Text overlap (some) | the selected test's source mentions _id, value but not $date. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at LoadExtendedJsonTest.java:279 for the claimed reason: AssertionFailedError: the expected exception was not raised (at LoadExtendedJsonTest.java:279); observable condition '$date' found in 'var e = assertThrows( IllegalArgumentException.class, () -\> encodeLines("{\\\\"_id\\\\": 1, \\\\"name\\\\": \\\\"valid\\\\"}", "{\\\\"_id\\\\...' |
| Verdict | **UNVERIFIED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `bd7150a511` | 1 | ✗ FAILED | 1 | 46.48 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:279 | [side.json](attempt-2/baseline-1/side.json) · [JUnit XML](attempt-2/baseline-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-2/baseline-1/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 1 | ✓ PASSED | 0 | 48.154 s | - | [side.json](attempt-2/candidate-1/side.json) · [JUnit XML](attempt-2/candidate-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-2/candidate-1/stdout.tail.txt) |
| baseline `bd7150a511` | 2 | ✗ FAILED | 1 | 51.216 s | org.opentest4j.AssertionFailedError at LoadExtendedJsonTest.java:279 | [side.json](attempt-2/baseline-2/side.json) · [JUnit XML](attempt-2/baseline-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-2/baseline-2/stdout.tail.txt) |
| candidate `d7a43e9ca9` | 2 | ✓ PASSED | 0 | 48.752 s | - | [side.json](attempt-2/candidate-2/side.json) · [JUnit XML](attempt-2/candidate-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.LoadExtendedJsonTest.xml) · [stdout](attempt-2/candidate-2/stdout.tail.txt) |

Reasons: the claim has no typed proof conditions, so the failure cannot be tied to the reported input and outcome: the claim states no typed input: add [proof.input] with the callable, the argument position or keyword and its typed value, quoted from the report (legacy claims are not converted for java tests); the claim states no typed outcome: a legacy missing_exception claim names no value or exception the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)

**What remains unverified**
- Load rejects a null-valued Extended JSON wrapper with an error that identifies the record and field
- behaviour on a running Kestra server (only the plugin's Load.source path is exercised)
- the null-sibling case ({"$oid": ..., "x": null}), which is a separate symptom

Next action: write a new claim version with typed [proof] conditions quoted from the report, have it approved, and re-evaluate the recorded evidence

