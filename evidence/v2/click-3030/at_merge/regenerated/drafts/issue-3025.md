<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We planned 2 experiments for this report (omitting `--use-directory-urls`), but they were not run in this investigation, so there is no result yet.

Running the approved experiments would show whether PR #3030 changes this behaviour.

**Limits:** The issue was already closed in the recorded snapshot (2025-08-02); nothing here confirms or contradicts that decision.

**Evidence:** [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/at_merge/investigation.json)

<details><summary>Full measurements</summary>

**`i3025_s1`** (scenario): omitting `--use-directory-urls` with `click.option('--use-directory-urls/--no-directory-urls', is_flag=True, default=None, help=use_directory_urls_help)`. Outcome: `NOT_EXECUTED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | not run |
| Click 8.0.1 | not run |
| Click 8.1.8 | not run |
| Click 8.2.0 | not run |
| Click 8.2.1 | not run |
| Click 8.2.2 | not run |
| the commit just before PR #3030 (`d1ba34c`) | not run |
| the merge commit of PR #3030 (`2170eec`) | not run |
| Click 8.3.0 | not run |
| Click 8.3.1 | not run |

**`i3025_s1_given`** (control): passing `--use-directory-urls` with `click.option('--use-directory-urls/--no-directory-urls', is_flag=True, default=None, help=use_directory_urls_help)`. Outcome: `NOT_EXECUTED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | not run |
| Click 8.0.1 | not run |
| Click 8.1.8 | not run |
| Click 8.2.0 | not run |
| Click 8.2.1 | not run |
| Click 8.2.2 | not run |
| the commit just before PR #3030 (`d1ba34c`) | not run |
| the merge commit of PR #3030 (`2170eec`) | not run |
| Click 8.3.0 | not run |
| Click 8.3.1 | not run |


</details>
