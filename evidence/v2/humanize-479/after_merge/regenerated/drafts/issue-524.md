<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We ran the configuration from this report (calling `humanize.naturaltime(float('inf'))`) on 5 versions: it raised `OverflowError` (cannot convert float infinity to integer) on every tested version from Humanize 4.15.0 to Humanize 4.17.0 (5 versions). The report does not settle which of these is the intended behaviour, so the measurements alone cannot support closing or reopening this issue.

Could a maintainer confirm the intended behaviour for this configuration?

**Limits:** Each version is an exact commit, run twice in an isolated, offline container.

**Evidence:** [container runs](https://github.com/diyaavirmani/regression-replay/tree/main/evidence/v2/humanize-479/after_merge/executions/), [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/humanize-479/after_merge/investigation.json), [experiment definitions](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/humanize-479/after_merge/test_rr_scenarios.py)

<details><summary>Full measurements</summary>

**`i524_s1`** (control): calling `humanize.naturaldelta(float('inf'))`. Outcome: `INCONCLUSIVE`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | raised OverflowError: cannot convert float infinity to integer |
| Humanize 4.16.0 | raised OverflowError: cannot convert float infinity to integer |
| the commit just before PR #479 (`d16e635`) | returned 'inf' (str) |
| the merge commit of PR #479 (`318888d`) | returned 'inf' (str) |
| Humanize 4.17.0 | returned 'inf' (str) |

**`i524_s2`** (control): calling `humanize.naturaldelta(float('nan'))`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | returned 'nan' (str) |
| Humanize 4.16.0 | returned 'nan' (str) |
| the commit just before PR #479 (`d16e635`) | returned 'nan' (str) |
| the merge commit of PR #479 (`318888d`) | returned 'nan' (str) |
| Humanize 4.17.0 | returned 'nan' (str) |

**`i524_s3`** (scenario): calling `humanize.naturaltime(float('inf'))`. Outcome: `NEEDS_CLARIFICATION`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | raised OverflowError: cannot convert float infinity to integer |
| Humanize 4.16.0 | raised OverflowError: cannot convert float infinity to integer |
| the commit just before PR #479 (`d16e635`) | raised OverflowError: cannot convert float infinity to integer |
| the merge commit of PR #479 (`318888d`) | raised OverflowError: cannot convert float infinity to integer |
| Humanize 4.17.0 | raised OverflowError: cannot convert float infinity to integer |

**`i524_s4`** (control): calling `humanize.naturaltime(float('nan'))`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | returned 'nan' (str) |
| Humanize 4.16.0 | returned 'nan' (str) |
| the commit just before PR #479 (`d16e635`) | returned 'nan' (str) |
| the merge commit of PR #479 (`318888d`) | returned 'nan' (str) |
| Humanize 4.17.0 | returned 'nan' (str) |

**`i524_s5`** (scenario): calling `humanize.precisedelta(float('inf'))`. Outcome: `NEEDS_CLARIFICATION`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | raised OverflowError: cannot convert float infinity to integer |
| Humanize 4.16.0 | raised OverflowError: cannot convert float infinity to integer |
| the commit just before PR #479 (`d16e635`) | raised OverflowError: cannot convert float infinity to integer |
| the merge commit of PR #479 (`318888d`) | raised OverflowError: cannot convert float infinity to integer |
| Humanize 4.17.0 | raised OverflowError: cannot convert float infinity to integer |

**`i524_s6`** (control): calling `humanize.precisedelta(float('nan'))`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Humanize 4.15.0 | returned 'nan' (str) |
| Humanize 4.16.0 | returned 'nan' (str) |
| the commit just before PR #479 (`d16e635`) | returned 'nan' (str) |
| the merge commit of PR #479 (`318888d`) | returned 'nan' (str) |
| Humanize 4.17.0 | returned 'nan' (str) |


</details>
