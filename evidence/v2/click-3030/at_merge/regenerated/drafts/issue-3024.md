<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We planned 4 experiments for this report (omitting `--reload`), but they were not run in this investigation, so there is no result yet.

Running the approved experiments would show whether PR #3030 changes this behaviour.

**Limits:** The issue was already closed in the recorded snapshot (2025-08-24); nothing here confirms or contradicts that decision.

**Evidence:** [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/at_merge/investigation.json)

<details><summary>Full measurements</summary>

**`i3024_s1`** (scenario): omitting `--reload` with `click.option('--reload/--no-reload', default=None, help='Enable or disable the reloader. By default the reloader is active if debug is enabled.')`. Outcome: `NOT_EXECUTED`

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

**`i3024_s1_given`** (control): passing `--reload` with `click.option('--reload/--no-reload', default=None, help='Enable or disable the reloader. By default the reloader is active if debug is enabled.')`. Outcome: `NOT_EXECUTED`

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

**`i3024_s5`** (scenario): omitting `--var` with `click.option('--var/--no-var', default=None, show_default=True, is_flag=True)`. Outcome: `NOT_EXECUTED`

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

**`i3024_s5_given`** (control): passing `--var` with `click.option('--var/--no-var', default=None, show_default=True, is_flag=True)`. Outcome: `NOT_EXECUTED`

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

- `i3024_s2` not executed: the configuration uses features the safe template cannot express: shares the destination 'transformation' with another option (the template runs one option)
- `i3024_s3` not executed: the configuration uses features the safe template cannot express: flag_value=Mode.FOO is not a literal; type=click.UNPROCESSED (only str, int, float and bool are supported); shares the destination 'mode' with another option (the template ru…
- `i3024_s4` not executed: the configuration uses features the safe template cannot express: type=ConfigParamType() (only str, int, float and bool are supported); shares the destination 'config' with another option (the template runs one option); flag_value=NO_CONFIG…

</details>
