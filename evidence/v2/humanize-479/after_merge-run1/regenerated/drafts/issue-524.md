<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We ran the 6 planned experiments for this report, but our validation rejected every observation (observation does not carry the approved spec digest), so there is no usable result. This says nothing about the fix either way.

The experiments should be re-run with a fresh approval.

**Limits:** 6 experiments did not produce valid results on every planned version.

**Evidence:** [container runs](https://github.com/diyaavirmani/regression-replay/tree/main/evidence/v2/humanize-479/after_merge-run1/executions/), [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/humanize-479/after_merge-run1/investigation.json), [experiment definitions](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/humanize-479/after_merge-run1/test_rr_scenarios.py)

<details><summary>Full measurements</summary>

**`i524_s1`** (control): calling `humanize.naturaldelta(float('inf'))`. Outcome: `INCONCLUSIVE`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | INCONCLUSIVE |
| Humanize 4.16.0 | INCONCLUSIVE |
| the commit just before PR #479 (`d16e635`) | INCONCLUSIVE |
| the merge commit of PR #479 (`318888d`) | INCONCLUSIVE |
| Humanize 4.17.0 | INCONCLUSIVE |

**`i524_s2`** (control): calling `humanize.naturaldelta(float('nan'))`. Outcome: `INCONCLUSIVE`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | INCONCLUSIVE |
| Humanize 4.16.0 | INCONCLUSIVE |
| the commit just before PR #479 (`d16e635`) | INCONCLUSIVE |
| the merge commit of PR #479 (`318888d`) | INCONCLUSIVE |
| Humanize 4.17.0 | INCONCLUSIVE |

**`i524_s3`** (scenario): calling `humanize.naturaltime(float('inf'))`. Outcome: `INCONCLUSIVE`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | INCONCLUSIVE |
| Humanize 4.16.0 | INCONCLUSIVE |
| the commit just before PR #479 (`d16e635`) | INCONCLUSIVE |
| the merge commit of PR #479 (`318888d`) | INCONCLUSIVE |
| Humanize 4.17.0 | INCONCLUSIVE |

**`i524_s4`** (control): calling `humanize.naturaltime(float('nan'))`. Outcome: `INCONCLUSIVE`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | INCONCLUSIVE |
| Humanize 4.16.0 | INCONCLUSIVE |
| the commit just before PR #479 (`d16e635`) | INCONCLUSIVE |
| the merge commit of PR #479 (`318888d`) | INCONCLUSIVE |
| Humanize 4.17.0 | INCONCLUSIVE |

**`i524_s5`** (scenario): calling `humanize.precisedelta(float('inf'))`. Outcome: `INCONCLUSIVE`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | INCONCLUSIVE |
| Humanize 4.16.0 | INCONCLUSIVE |
| the commit just before PR #479 (`d16e635`) | INCONCLUSIVE |
| the merge commit of PR #479 (`318888d`) | INCONCLUSIVE |
| Humanize 4.17.0 | INCONCLUSIVE |

**`i524_s6`** (control): calling `humanize.precisedelta(float('nan'))`. Outcome: `INCONCLUSIVE`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | INCONCLUSIVE |
| Humanize 4.16.0 | INCONCLUSIVE |
| the commit just before PR #479 (`d16e635`) | INCONCLUSIVE |
| the merge commit of PR #479 (`318888d`) | INCONCLUSIVE |
| Humanize 4.17.0 | INCONCLUSIVE |


</details>
