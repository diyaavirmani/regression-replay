# Results in detail

The [README](../README.md#results) gives the headline figures. This page keeps the per-case notes, the comparison
with and without SIE, the development history and the screenshots. Every case is small. Read the figures as counts on
a few real cases, not as benchmark rates. The commands that recompute them are in [reproduce.md](reproduce.md#recompute-the-evaluation).

## Issue investigations (V2)

The evaluation compares the saved reports with [labels](../benchmarks/v2/labels.json) written before live scoring.
These are **development cases**. The same discussions informed the selection and extraction rules.

| Project | Labelled reports found with SIE | Without SIE | Recommendations matching the labels |
| --- | --- | --- | --- |
| [Click #3030](https://github.com/pallets/click/pull/3030) | 4 of 4 | 4 of 4 | 4 of 4 |
| [Humanize #479](https://github.com/python-humanize/humanize/pull/479) | 1 of 2 | 2 of 2 | 1 of 2 |
| [Kestra MongoDB #231](https://github.com/kestra-io/plugin-mongodb/pull/231) | 1 of 1 | 1 of 1 | No labelled actions. V2 did not execute Java tests. |

The [V2 ledger](../evidence/v2/sie-budget.ledger.jsonl) lists **88 live requests**. The 84 recorded responses reported
**880 credits** in total. Three recordings had no credit figure.
The [offline comparison](../benchmarks/v2/results.json) reuses the responses and sends no new requests.

## With and without SIE

Both arms are offline reruns of the same saved GitHub snapshots, with reports available after the merge. The with-SIE
arm replays the recorded SIE responses. The without-SIE arm uses BM25 and the rule-based fallbacks. Figures come from
[`sie_comparison.json`](../benchmarks/v2/sie_comparison.json) and [`results.json`](../benchmarks/v2/results.json).

| Case | Measure | With SIE | Without SIE |
| --- | --- | --- | --- |
| Click #3030 | Related reports | 21 | 18 |
| Click #3030 | Labelled targets selected | 4 of 4 | 4 of 4 |
| Click #3030 | Experiments planned | 17 | 14 |
| Click #3030 | Related only in this arm | #3069, #3071, #3084, #3085 | #2992 |
| Click #3030 | Selected only in this arm | #3084, #3085 | #2514, #2610 |
| Humanize #479 | Labelled targets selected | 1 of 2 (missed #534) | 2 of 2 |
| Humanize #479 | Experiments planned | 13 | 16 |
| Kestra #231 | Labelled target selected | 1 of 1 (#216) | 1 of 1 (#216) |
| Kestra #231 | Labelled scenarios matched to the right PR test | 0 of 2 | 2 of 2 |

On Click, the three extra experiments are #3085's. On Humanize, the three extra experiments without SIE are #534's.

- **The without-SIE arm was never executed.** No executed outcome is compared between the arms, and more planned
  experiments is not more accuracy.
- **Test ranking (V1).** SIE and BM25 chose the same first test on 5 of 5 queries.
- **GLiNER stages.** With and without GLiNER2 extraction and GLiNER2.5-Decide classification, all three cases chose
  the same issues, planned the same experiments and produced the same plan digests (`experimental_stages_ablation`).
  Both stay experimental and off by default. See [sie-reranker.md](sie-reranker.md#why-two-models-are-off-by-default).
- **Rerunning with the current code.** The table is the archived measurement, computed with the planner of December 5
  (commit 8873a48), and its files are unchanged. The current planner reads the command line a report gives (so it can
  plan #3084), plans controls next to it, and marks a scenario whose only runnable code comes from a comment as
  comment-sourced. On this branch `python benchmarks/v2/evaluate.py` therefore differs in five places, and
  `sie_comparison.py` declines to overwrite the archived comparison:
  - Click with SIE plans 26 experiments after the merge (archived 17): #3084, which only this arm selects, gains four
    scenarios, two controls and a contrast; #3085 gains a control and #3050 a contrast. The without-SIE arm stays at 14.
  - Click plans 17 experiments at merge in both arms (archived 15).
  - Click #3025 counts as not extracted from the report in all four arms: its runnable code is in a comment's link.
  - The at-merge selection is the same nine reports in a different order.
  - The recorded rerun still reproduces the live run's selection, but no longer its experiment list.

## What changed during development

- **Timing matters.** The tables use reports available after the merge. At merge time, only two Click targets, no
  Humanize targets and one Kestra target existed. The six cutoff checks found no later evidence.
- **Click discovery.** The initial selection crowded out linked issues. Selection now alternates linked issues and
  later reports. SIE scored linked target #3024 at 0.23, below the 0.50 similarity threshold. The direct link kept it
  in consideration.
- **Click outcomes.** After the first run, three rules were added. Flag a change in a control at merge time, require
  preserved controls for closure, and exclude unreproduced or disputed cases from backport counts. The labelled
  recommendations stayed the same. The four additional SIE reports were #3085, #3084, #3069 and #3071.
- **Humanize.** SIE omitted target #534 and excluded unrelated #423. In
  [the superseded run](../evidence/v2/humanize-479/after_merge-run1/report.md), a test generator wrote the wrong
  experiment identifier for #524. The corrected plan was approved and run again.
- **Kestra.** SIE matched 0 of 2 labelled input records to the right PR tests, compared with 2 of 2 for BM25. Matching
  is advisory. One failed extraction has no recording.
- **Extraction and classification.** Four of 21 live extraction calls failed and fell back to rules. Successful calls
  added no new fields in the current cases. The 47 live classifications added no clarification question to the
  current investigations. An earlier Click recording crossed the dispute threshold, but its replaced investigation no
  longer identifies the comment. Both models are now off by default.
- **Backports.** Click 8.2.2 and Humanize 4.15.0 and 4.16.0 reproduced the relevant scenarios. Release support policy
  was unknown, so the agent left backport decisions to maintainers.
- **Regenerated outputs.** The recorded Click and Humanize investigations predate the current draft and coverage
  rules. `benchmarks/v2/regenerate.py` recomputes the recommendations, coverage and drafts from the recorded evidence
  into a separate `regenerated/` folder, for example
  [Click #3030](../evidence/v2/click-3030/after_merge/regenerated/summary.md). The recorded outcomes, drafts and
  reports are not rewritten.

## Existing regression tests (V1)

Each replay put the same test on both commits. A verified run had to fail for the reported reason before the fix and
pass afterwards. The full table of all 11 attempts is generated into the README by `python benchmarks/evaluate.py readme`.

- **Humanize [#479](https://github.com/python-humanize/humanize/pull/479)** was the frozen V1 holdout. The code was
  frozen at `b9e5def` and the label committed at `9071db6`. Its later SIE reproduction is counted separately. The V2
  investigation uses #479 as a development case.
- **Humanize [#354](https://github.com/python-humanize/humanize/pull/354)** was a development case. BM25's treatment
  of negative numbers changed after an initial ranking mistake. Recorded VERIFIED; under rules v2 it abstains, because
  the approved claim's only condition was `fractional`.
- **Kestra [#208](https://github.com/kestra-io/plugin-mongodb/pull/208)** included a [guided retry](img/report-208.png).
  An operator picked the 1,100-row test first. It passed on both revisions. The approved alternative was recorded
  VERIFIED. In the blind runs all three strategies picked the 7,000-document test first, so it ran once under SIE. Both
  VERIFIED runs abstain under [rules v2](verification.md#rules-v2): the approved claim's only condition was `warn`.
- **Kestra #231** used assertion terms `$date` and `$numberLong` from the issue. Those terms were added after a
  control run exposed the ambiguity. The refusal depends on how precisely the claim describes the symptom. A later
  review found that the claim for the *other* symptom (a null beside a wrapper) was wrongly accepted by the null-inside
  test; [rules v2](verification.md#rules-v2) fixed it, and `python benchmarks/recheck.py` checks all four pairings.
- **Scope.** A successful test covers only the input it exercises. Repeated runs can miss intermittent failures. The
  motivating [Kestra #20852](https://github.com/kestra-io/kestra/issues/20852) was not reproduced here. Intermittent
  handling has synthetic test coverage only.

[Verification rules](verification.md) · [Replay architecture](architecture.md) · [Known limits](limitations.md) ·
[Evaluation method](evaluation.md) · [Evidence overview](img/index.png)

## Real runs

These screenshots come from the saved reports. Select an image to open it at full size.

### Click and Humanize · Which reports did the fix cover?

| [Click #3030](../evidence/v2/click-3030/after_merge/report.md) | [Humanize #479](../evidence/v2/humanize-479/after_merge/report.md) |
| --- | --- |
| [![Click report with separate recommendations for each issue](img/v2-click-3030.png)](img/v2-click-3030.png) | [![Humanize report comparing dates, time intervals and infinity](img/v2-humanize-479.png)](img/v2-humanize-479.png) |
| **20 runs on 10 commits.** The agent found 21 related issues, investigated 9 and planned 17 experiments. | **10 runs on 5 commits.** The three PR scenarios were resolved. An infinite input in [#524](../evidence/v2/humanize-479/after_merge/drafts/issue-524.md) still raised `OverflowError` on every version tested. |

### Kestra MongoDB · Would the test have caught the original bug?

In [#231](https://github.com/kestra-io/plugin-mongodb/pull/231), two tests each failed twice before the fix and passed
twice afterwards. Only one caught the bug under review. The claim concerned a `null` **inside** a JSON wrapper. The
test SIE picked failed on a `null` **next to** it. The
[test picked in diff order](../evidence/kestra-231-blind-changed_first-20261204T101742Z-21b075/report.md) caught the
right failure.

```mermaid
flowchart LR
    Pool["123 tests"] --> A["SIE and BM25"]
    Pool --> B["Diff order"]
    A --> C["Null beside wrapper"]
    B --> D["Null inside wrapper"]
    C --> E["UNVERIFIED"]
    D --> F["VERIFIED"]
    style E fill:#fff1cc,stroke:#b77b18,color:#704400
    style F fill:#d6f3e7,stroke:#338162,color:#144f3b
```

| [#231 · Wrong failure](../evidence/kestra-231-blind-sie-20261204T111441Z-096b44/report.md) | [#208 · Matching failure](../evidence/kestra-208-blind-sie-20261204T111447Z-483061/report.md) |
| --- | --- |
| [![The failing assertion checks a different null condition](img/report-231-sie.png)](img/report-231-sie.png) | [![The selected test reproduces the reported JSON size warning](img/report-208-sie.png)](img/report-208-sie.png) |
| SIE ranked 123 tests. The first choice exercised a neighbouring bug in the same issue. | SIE ranked 94 tests. The first choice used 7,000 documents and was recorded VERIFIED for the missing size warning (UNVERIFIED under rules v2: the approved claim named only `warn`). |

The original test replay engine (V1) ran these Java tests. The issue investigation engine (V2)
[links the earlier Kestra evidence](img/v2-kestra-231.png) and marks its own unsupported scenarios `NOT_EXECUTED`.
