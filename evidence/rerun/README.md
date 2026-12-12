# Executed again on 2026-12-12, after the original submission

These two runs were executed with the post-submission code, under approvals the project owner gave on 2026-12-12.
They are not part of the frozen evaluation: `benchmarks/runs.json`, the 11 recorded attempts and every figure derived
from them are unchanged. `benchmarks/evidence.sha256` lists these files too (new lines only).

## `kestra-231-recovery-20261212T115420Z-6dea10`: bounded recovery after a wrong first test

Exported with `rr export`. Kestra plugin-mongodb #231, baseline `bd7150a5`, candidate `d7a43e9c`, claim
`examples/cases/kestra-231.claim.toml`, primary strategy BM25 (zero SIE requests in the whole run).

| Attempt | Test | Chosen by | Container runs | Baseline / candidate | Rules v2 | Rules v3 (current) |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper` | BM25 rank 1 of 123 | 4 | failed twice, not for the claimed condition / passed twice | UNVERIFIED | UNVERIFIED |
| 2 | `shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull` | `rr next-attempt --strategy bm25` (rank 1 of 122 for the claim plus the missing condition) | 4 | failed twice for the claimed condition / passed twice | VERIFIED | UNVERIFIED |

Rules v3 abstains on both because this claim predates typed `[proof]` conditions (a legacy Java claim is not
converted). `rr recheck evidence/rerun/kestra-231-recovery-20261212T115420Z-6dea10 --sources
evidence/rerun/kestra-231-recovery-20261212T115420Z-6dea10/sources` recomputes both attempts offline;
`rr trace` on the folder prints each ranking and verification step. Each attempt has its own approval, bound to its
scope digest (`approvals.json`).

## `click-3030-20261212`: the Click #3030 investigation, rebuilt and executed

Rebuilt with `rr investigate` from the saved GitHub snapshots and recorded SIE responses (no live request), approved
as one scope (26 experiments, 12 versions, at most 24 container runs, no network) and run with
`rr investigation-run`: 24 runs in 182 seconds, decision complete. #3024, #3050 and #3025 have closure supported;
#3085 and #3084 still reproduce and need review; #3054 needs clarification; #2012 is not executable as planned;
#3028 and #1992 were not planned. The archived run in `evidence/v2/click-3030/after_merge` (17 experiments, 20 runs)
is unchanged.

## Paths inside these files

`evidence_dir` and `artifacts` record where each run wrote its files at the time, relative to the working copy it
ran from (`../../private/proof-1212/real-runs/...`). They are kept as recorded rather than rewritten; nothing reads
them to find files.
