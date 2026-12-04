# Regression Replay: kestra-io/plugin-mongodb

**Verdict: VERIFIED**. The same test fails on the baseline for the claimed reason and passes on the candidate.

- Claim: Find logs one warning naming store: true when rows with ObjectIds and dates pass 1 MiB as JSON, and returns all of those rows
- Source: https://github.com/kestra-io/plugin-mongodb/pull/208#issuecomment-6521679225
- Baseline: `c2c38c8bb414950f8fbe66ff9954b65590722147`
- Candidate: `69195f1de8f9113a422bb82990900197ae3acf50`
- Candidate pool: 94 tests; primary ranking: sie

## Attempt 1: VERIFIED

- Test: `io.kestra.plugin.mongodb.OutputsSizeWarningTest.findWarnsWhenTheJsonOfTheRowsPassesOneMiB` (rank 1 of 94 by sie (Qwen/Qwen3-Reranker-4B))
- Test file sha256: `6c8355994ecc962e9047bf8b1e6677b8b252c66e7753287b8dedfefa869f9d97`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/OutputsSizeWarningTest.java (6c8355994ecc), service src/test/java/io/kestra/plugin/mongodb/MongoDbContainer.java (113658adfda1)
- Input coverage: not assessed (the claim names no literal input values to compare)

| Side | Run | Result | Exit | Duration | Failure |
|---|---|---|---|---|---|
| baseline `c2c38c8bb4` | 1 | ✗ FAILED | 1 | 101.767 s | java.lang.AssertionError at OutputsSizeWarningTest.java:78 |
| candidate `69195f1de8` | 1 | ✓ PASSED | 0 | 75.201 s | - |
| baseline `c2c38c8bb4` | 2 | ✗ FAILED | 1 | 110.112 s | java.lang.AssertionError at OutputsSizeWarningTest.java:78 |
| candidate `69195f1de8` | 2 | ✓ PASSED | 0 | 79.849 s | - |

Reasons: baseline failed for the claimed reason: AssertionError at OutputsSizeWarningTest.java:78; candidate passed the identical test

**What this proves**
- Find logs one warning naming store: true when rows with ObjectIds and dates pass 1 MiB as JSON, and returns all of those rows (exercised by the selected test only)

**What remains unverified**
- that an oversized task now completes on a Kestra server: the queue can still reject a result above its limit, and only the plugin warning and returned rows are exercised
- Aggregate and Trigger, unless the selected test exercises them
- documents of other shapes or sizes than the selected fixture
- behaviour outside the inputs exercised by this test

Next action: the fix is demonstrated for this test; review the unproven claims before approving

