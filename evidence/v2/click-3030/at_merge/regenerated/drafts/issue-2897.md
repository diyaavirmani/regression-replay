<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We planned 7 experiments for this report (omitting `--version`), but they were not run in this investigation, so there is no result yet.

Running the approved experiments would show whether PR #3030 changes this behaviour.

**Limits:** The issue was already closed in the recorded snapshot (2025-05-20); nothing here confirms or contradicts that decision.

**Evidence:** [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/at_merge/investigation.json)

<details><summary>Full measurements</summary>

**`i2897_s1`** (scenario): omitting `--version` with `click.option('-v', '--version', type=click.BOOL, default=False, is_flag=True)`. Outcome: `NOT_EXECUTED`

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

**`i2897_s1_given`** (control): passing `--version` with `click.option('-v', '--version', type=click.BOOL, default=False, is_flag=True)`. Outcome: `NOT_EXECUTED`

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

**`i2897_s2`** (scenario): omitting `--help` with `click.option('-h', '--help', type=click.BOOL, default=False, is_flag=True)`. Outcome: `NOT_EXECUTED`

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

**`i2897_s2_given`** (control): passing `--help` with `click.option('-h', '--help', type=click.BOOL, default=False, is_flag=True)`. Outcome: `NOT_EXECUTED`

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

**`i2897_s3`** (scenario): omitting `--name` with `click.option('-n', '--name', type=click.STRING, default='John Doe')`. Outcome: `NOT_EXECUTED`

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

**`i2897_s5`** (scenario): omitting `--insecure` with `click.option('--insecure', is_flag=True, required=False, help='insecure', type=bool, default=False)`. Outcome: `NOT_EXECUTED`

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

**`i2897_s5_given`** (control): passing `--insecure` with `click.option('--insecure', is_flag=True, required=False, help='insecure', type=bool, default=False)`. Outcome: `NOT_EXECUTED`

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

- `i2897_s4` not executed: the configuration uses features the safe template cannot express: envvar= is not supported by the click_option template

</details>
