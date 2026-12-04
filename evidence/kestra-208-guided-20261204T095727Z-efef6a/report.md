# Regression Replay: kestra-io/plugin-mongodb

**Verdict: VERIFIED**. The same test fails on the baseline for the claimed reason and passes on the candidate.

- Claim: Find logs one warning naming store: true when rows with ObjectIds and dates pass 1 MiB as JSON, and returns all of those rows
- Source: https://github.com/kestra-io/plugin-mongodb/pull/208#issuecomment-6521679225
- Baseline: `c2c38c8bb414950f8fbe66ff9954b65590722147`
- Candidate: `69195f1de8f9113a422bb82990900197ae3acf50`
- Candidate pool: 94 tests; primary ranking: bm25

## Attempt 1: NOT_DEMONSTRATED

- Test: `io.kestra.plugin.mongodb.OutputsSizeWarningTest.findWarnsWhenTheRowsKeptInTheOutputsPassOneMiB` (guided, supplied by the reviewer)
- Test file sha256: `6c8355994ecc962e9047bf8b1e6677b8b252c66e7753287b8dedfefa869f9d97`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/OutputsSizeWarningTest.java (6c8355994ecc), service src/test/java/io/kestra/plugin/mongodb/MongoDbContainer.java (113658adfda1)
- Input coverage: not assessed (the claim names no literal input values to compare)

| Side | Run | Result | Exit | Duration | Failure |
|---|---|---|---|---|---|
| baseline `c2c38c8bb4` | 1 | ✓ PASSED | 0 | 126.265 s | - |
| candidate `69195f1de8` | 1 | ✓ PASSED | 0 | 66.93 s | - |
| baseline `c2c38c8bb4` | 2 | ✓ PASSED | 0 | 87.298 s | - |
| candidate `69195f1de8` | 2 | ✓ PASSED | 0 | 70.424 s | - |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- Find logs one warning naming store: true when rows with ObjectIds and dates pass 1 MiB as JSON, and returns all of those rows
- that an oversized task now completes on a Kestra server: the queue can still reject a result above its limit, and only the plugin warning and returned rows are exercised
- Aggregate and Trigger, unless the selected test exercises them
- documents of other shapes or sizes than the selected fixture

Next action: try one distinct candidate that covers the missing condition

## Attempt 2: VERIFIED

- Test: `io.kestra.plugin.mongodb.OutputsSizeWarningTest.findWarnsWhenTheJsonOfTheRowsPassesOneMiB` (rank 1 of 93 remaining by bm25 (bm25(k1=1.5,b=0.75)) after the first test passed on both revisions; missing condition: whose, passes, their, failed, every, stays, still, returns)
- Test file sha256: `6c8355994ecc962e9047bf8b1e6677b8b252c66e7753287b8dedfefa869f9d97`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/OutputsSizeWarningTest.java (6c8355994ecc), service src/test/java/io/kestra/plugin/mongodb/MongoDbContainer.java (113658adfda1)
- Input coverage: not assessed (the claim names no literal input values to compare)

| Side | Run | Result | Exit | Duration | Failure |
|---|---|---|---|---|---|
| baseline `c2c38c8bb4` | 1 | ✗ FAILED | 1 | 57.219 s | java.lang.AssertionError at OutputsSizeWarningTest.java:78 |
| candidate `69195f1de8` | 1 | ✓ PASSED | 0 | 78.179 s | - |
| baseline `c2c38c8bb4` | 2 | ✗ FAILED | 1 | 122.259 s | java.lang.AssertionError at OutputsSizeWarningTest.java:78 |
| candidate `69195f1de8` | 2 | ✓ PASSED | 0 | 83.901 s | - |

Reasons: baseline failed for the claimed reason: AssertionError at OutputsSizeWarningTest.java:78; candidate passed the identical test

**What this proves**
- Find logs one warning naming store: true when rows with ObjectIds and dates pass 1 MiB as JSON, and returns all of those rows (exercised by the selected test only)

**What remains unverified**
- that an oversized task now completes on a Kestra server: the queue can still reject a result above its limit, and only the plugin warning and returned rows are exercised
- Aggregate and Trigger, unless the selected test exercises them
- documents of other shapes or sizes than the selected fixture
- behaviour outside the inputs exercised by this test

Next action: the fix is demonstrated for this test; review the unproven claims before approving

