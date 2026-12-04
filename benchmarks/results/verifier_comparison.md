| Measure | Regression Replay | Plain red-to-green |
| --- | --- | --- |
| Executed attempts compared | 11 | 11 |
| Attempts verified | 7 | 9 |
| False verifications on control attempts | **0 of 4** | **2 of 4** |
| Attempts with an acceptable test that verified | 7 of 7 | 7 of 7 |
| Distinct claim-and-test examples | 7 | 7 |
| False verifications on distinct control tests | **0 of 3** | **1 of 3** |
| Distinct acceptable tests that verified | 4 of 4 | 4 of 4 |

Where they disagree: `kestra-231-blind-bm25-20261204T101745Z-807013` attempt 1 (UNVERIFIED vs red-to-green VERIFIED); `kestra-231-blind-sie-20261204T111441Z-096b44` attempt 1 (UNVERIFIED vs red-to-green VERIFIED).

Deduplication: one distinct example per (claim query, selector, baseline SHA, candidate SHA, test file SHA-256). Descriptive comparison on a small set of recorded real executions; not a statistical result.
