<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We reproduced the reported behaviour on Click 8.2.2, where omitting `--use-directory-urls` returned `False`. After PR #3030, the same configuration returned `None`, and so did Click 8.3.0 and Click 8.3.1. The evidence supports closure for this specific scenario.

No change to the issue is needed: it was already closed when the snapshot was recorded. If you still see this, could you share your Click version and the exact command?

**Limits:** This covers only the configuration above. Each version is an exact commit, run twice in an isolated, offline container.

**Evidence:** [container runs](https://github.com/diyaavirmani/regression-replay/tree/main/evidence/v2/click-3030/after_merge/executions/), [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/investigation.json), [experiment definitions](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/test_rr_scenarios.py)

<details><summary>Full measurements</summary>

**`i3025_s1`** (scenario): omitting `--use-directory-urls` with `click.option('--use-directory-urls/--no-directory-urls', is_flag=True, default=None, help=use_directory_urls_help)`. Outcome: `RESOLVED_FOR_SCENARIO`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned None (NoneType) |
| Click 8.0.1 | returned None (NoneType) |
| Click 8.2.1 | returned None (NoneType) |
| the commit named in the discussion (`9caedb9`) | returned False (bool) |
| Click 8.2.2 | returned False (bool) |
| the commit just before PR #3030 (`d1ba34c`) | returned False (bool) |
| the merge commit of PR #3030 (`2170eec`) | returned None (NoneType) |
| the commit named in the discussion (`10b77f9`) | returned None (NoneType) |
| Click 8.3.0 | returned None (NoneType) |
| Click 8.3.1 | returned None (NoneType) |

**`i3025_s1_given`** (control): passing `--use-directory-urls` with `click.option('--use-directory-urls/--no-directory-urls', is_flag=True, default=None, help=use_directory_urls_help)`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned True (bool) |
| Click 8.0.1 | returned True (bool) |
| Click 8.2.1 | returned True (bool) |
| the commit named in the discussion (`9caedb9`) | returned True (bool) |
| Click 8.2.2 | returned True (bool) |
| the commit just before PR #3030 (`d1ba34c`) | returned True (bool) |
| the merge commit of PR #3030 (`2170eec`) | returned True (bool) |
| the commit named in the discussion (`10b77f9`) | returned True (bool) |
| Click 8.3.0 | returned True (bool) |
| Click 8.3.1 | returned True (bool) |


</details>
