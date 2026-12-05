<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

Our experiment for this report (omitting `--name`) returned the string `'Default'` on all 10 tested versions, so it did not reproduce the report: our extracted scenario probably does not capture the invocation the report describes. A related control, passing `--name` without a value, did change at PR #3030: before the merge it returned the string `'Flag'`; after it, it exited with status 2 and the message `Error: Option '--name' requires an argument`. This change was found through a control, not by reproducing the report directly.

Could a maintainer confirm whether that change is intended?

**Limits:** The issue was already closed in the recorded snapshot (2025-09-24); the evidence above suggests reviewing that decision or its explanation. Each version is an exact commit, run twice in an isolated, offline container.

**Evidence:** [container runs](https://github.com/diyaavirmani/regression-replay/tree/main/evidence/v2/click-3030/after_merge/executions/), [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/investigation.json), [experiment definitions](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/test_rr_scenarios.py)

<details><summary>Full measurements</summary>

**`i3085_s1`** (scenario): omitting `--name` with `click.option('--name', is_flag=False, flag_value='Flag', default='Default')`. Outcome: `NOT_REPRODUCED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned 'Default' (str) |
| Click 8.0.1 | returned 'Default' (str) |
| Click 8.2.1 | returned 'Default' (str) |
| the commit named in the discussion (`9caedb9`) | returned 'Default' (str) |
| Click 8.2.2 | returned 'Default' (str) |
| the commit just before PR #3030 (`d1ba34c`) | returned 'Default' (str) |
| the merge commit of PR #3030 (`2170eec`) | returned 'Default' (str) |
| the commit named in the discussion (`10b77f9`) | returned 'Default' (str) |
| Click 8.3.0 | returned 'Default' (str) |
| Click 8.3.1 | returned 'Default' (str) |

**`i3085_s1_given`** (control): passing `--name` without a value with `click.option('--name', is_flag=False, flag_value='Flag', default='Default')`. Outcome: `INCONCLUSIVE`

| Version | Result |
| --- | --- |
| Click 7.1.2 | exited 2 before receiving a value: Error: --name option requires an argument |
| Click 8.0.1 | returned 'Flag' (str) |
| Click 8.2.1 | returned 'Flag' (str) |
| the commit named in the discussion (`9caedb9`) | returned 'Flag' (str) |
| Click 8.2.2 | returned 'Flag' (str) |
| the commit just before PR #3030 (`d1ba34c`) | returned 'Flag' (str) |
| the merge commit of PR #3030 (`2170eec`) | exited 2 before receiving a value: Error: Option '--name' requires an argument. |
| the commit named in the discussion (`10b77f9`) | exited 2 before receiving a value: Error: Option '--name' requires an argument. |
| Click 8.3.0 | exited 2 before receiving a value: Error: Option '--name' requires an argument. |
| Click 8.3.1 | exited 2 before receiving a value: Error: Option '--name' requires an argument. |

**`i3085_s1_vs_default`** (contrast): omitting `--name` with `click.option('--name', is_flag=False, flag_value='Flag', default='Default')`. Outcome: not recorded


</details>
