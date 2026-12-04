# Regression Replay: kestra-io/plugin-mongodb

**Verdict: VERIFIED**. The same test fails on the baseline for the claimed reason and passes on the candidate.

- Claim: Find logs one warning naming store: true when rows with ObjectIds and dates pass 1 MiB as JSON, and returns all of those rows
- Source: https://github.com/kestra-io/plugin-mongodb/pull/208#issuecomment-6521679225
- Baseline: `c2c38c8bb414950f8fbe66ff9954b65590722147`
- Candidate: `69195f1de8f9113a422bb82990900197ae3acf50`
- Candidate pool: 94 tests; primary ranking: sie

## Attempt 1: VERIFIED

The same test fails on the baseline for the claimed reason and passes on the candidate.

- Test: `io.kestra.plugin.mongodb.OutputsSizeWarningTest.findWarnsWhenTheJsonOfTheRowsPassesOneMiB` (rank 1 of 94 by sie (Qwen/Qwen3-Reranker-4B))
- Test file sha256: `6c8355994ecc962e9047bf8b1e6677b8b252c66e7753287b8dedfefa869f9d97`
- Overlays: test src/test/java/io/kestra/plugin/mongodb/OutputsSizeWarningTest.java (6c8355994ecc), service src/test/java/io/kestra/plugin/mongodb/MongoDbContainer.java (113658adfda1)

| Evidence step | Finding |
|---|---|
| Text overlap (not assessed) | the claim names no literal input values to compare. Text overlap alone does not show the input was exercised. |
| Observed failure (matches claim) | every baseline run failed at OutputsSizeWarningTest.java:78 for the claimed reason: AssertionError at OutputsSizeWarningTest.java:78 |
| Verdict | **VERIFIED** |

**Superlinked Inference Engine** (`Qwen/Qwen3-Reranker-4B`) ranked 94 of 94 discovered tests in 1878.164 ms (33,812 input tokens, 121 credits). Raw reranker relevance scores as returned by the model; they are not probabilities or calibrated confidence.

| Rank | Test | Raw score |
|---|---|---|
| 1 | `junit:io.kestra.plugin.mongodb.OutputsSizeWarningTest.findWarnsWhenTheJsonOfTheRowsPassesOneMiB` | 0.99992263 |
| 2 | `junit:io.kestra.plugin.mongodb.OutputsSizeWarningTest.findWarnsWhenTheRowsKeptInTheOutputsPassOneMiB` | 0.99985737 |
| 3 | `junit:io.kestra.plugin.mongodb.OutputsSizeWarningTest.findDoesNotWarnUnderOneMiBOrWhenStoring` | 0.99977797 |

Execution evidence supported the selection: yes: the baseline failed for the claimed reason and the candidate passed.

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `c2c38c8bb4` | 1 | ✗ FAILED | 1 | 101.767 s | java.lang.AssertionError at OutputsSizeWarningTest.java:78 | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.OutputsSizeWarningTest.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `69195f1de8` | 1 | ✓ PASSED | 0 | 75.201 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.OutputsSizeWarningTest.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `c2c38c8bb4` | 2 | ✗ FAILED | 1 | 110.112 s | java.lang.AssertionError at OutputsSizeWarningTest.java:78 | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.OutputsSizeWarningTest.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `69195f1de8` | 2 | ✓ PASSED | 0 | 79.849 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__build__test-results__test/test/TEST-io.kestra.plugin.mongodb.OutputsSizeWarningTest.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: baseline failed for the claimed reason: AssertionError at OutputsSizeWarningTest.java:78; candidate passed the identical test

**What this proves**
- Find logs one warning naming store: true when rows with ObjectIds and dates pass 1 MiB as JSON, and returns all of those rows (exercised by the selected test only)

**What remains unverified**
- that an oversized task now completes on a Kestra server: the queue can still reject a result above its limit, and only the plugin warning and returned rows are exercised
- Aggregate and Trigger, unless the selected test exercises them
- documents of other shapes or sizes than the selected fixture
- behaviour outside the inputs exercised by this test

Next action: the fix is demonstrated for this test; review the unproven claims before approving

