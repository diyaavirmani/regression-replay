<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

We ran the configuration from this report (passing `--name` without a value). It still exited with status 2 and the message `Error: Option '--name' requires an argument` on every tested version from the merge commit of PR #3030 (`2170eec`) to Click 8.3.1 (4 versions), which contain PR #3030, so the evidence suggests that change does not resolve it.

Suggested next step: review whether the closure should stand, because the reported behaviour was still measured on versions that contain the fix.

**Limits:** The issue was already closed in the recorded snapshot (2025-09-24); the evidence above suggests reviewing that decision or its explanation. Each version is an exact commit, run twice in an isolated, offline container.

**Evidence:** [container runs](executions/), [investigation record](investigation.json), [experiment definitions](test_rr_scenarios.py)

<details><summary>Full measurements</summary>

**`i3085_s1`** (scenario): passing `--name` without a value with `click.option('--name', is_flag=False, flag_value='Flag', default='Default')`. Outcome: `STILL_REPRODUCIBLE`

| Version | Result |
| --- | --- |
| Click 7.1.2 | exited 2 before receiving a value: Error: --name option requires an argument |
| `before-introducing-change` | returned 'Flag' (str) |
| `introducing-change` | returned 'Flag' (str) |
| Click 8.0.1 | returned 'Flag' (str) |
| Click 8.2.1 | returned 'Flag' (str) |
| the commit named in the discussion (`9caedb9`) | returned 'Flag' (str) |
| Click 8.2.2 | returned 'Flag' (str) |
| the commit just before PR #3030 (`d1ba34c`) | returned 'Flag' (str) |
| the merge commit of PR #3030 (`2170eec`) | exited 2 before receiving a value: Error: Option '--name' requires an argument. |
| the commit named in the discussion (`10b77f9`) | exited 2 before receiving a value: Error: Option '--name' requires an argument. |
| Click 8.3.0 | exited 2 before receiving a value: Error: Option '--name' requires an argument. |
| Click 8.3.1 | exited 2 before receiving a value: Error: Option '--name' requires an argument. |

**`i3085_s1_absent`** (control): omitting `--name` with `click.option('--name', is_flag=False, flag_value='Flag', default='Default')`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned 'Default' (str) |
| `before-introducing-change` | returned 'Default' (str) |
| `introducing-change` | returned 'Default' (str) |
| Click 8.0.1 | returned 'Default' (str) |
| Click 8.2.1 | returned 'Default' (str) |
| the commit named in the discussion (`9caedb9`) | returned 'Default' (str) |
| Click 8.2.2 | returned 'Default' (str) |
| the commit just before PR #3030 (`d1ba34c`) | returned 'Default' (str) |
| the merge commit of PR #3030 (`2170eec`) | returned 'Default' (str) |
| the commit named in the discussion (`10b77f9`) | returned 'Default' (str) |
| Click 8.3.0 | returned 'Default' (str) |
| Click 8.3.1 | returned 'Default' (str) |

**`i3085_s1_value`** (control): running with the arguments `--name Diya` with `click.option('--name', is_flag=False, flag_value='Flag', default='Default')`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned 'Diya' (str) |
| `before-introducing-change` | returned 'Diya' (str) |
| `introducing-change` | returned 'Diya' (str) |
| Click 8.0.1 | returned 'Diya' (str) |
| Click 8.2.1 | returned 'Diya' (str) |
| the commit named in the discussion (`9caedb9`) | returned 'Diya' (str) |
| Click 8.2.2 | returned 'Diya' (str) |
| the commit just before PR #3030 (`d1ba34c`) | returned 'Diya' (str) |
| the merge commit of PR #3030 (`2170eec`) | returned 'Diya' (str) |
| the commit named in the discussion (`10b77f9`) | returned 'Diya' (str) |
| Click 8.3.0 | returned 'Diya' (str) |
| Click 8.3.1 | returned 'Diya' (str) |

**`i3085_s1_vs_default`** (contrast): passing `--name` without a value with `click.option('--name', is_flag=False, flag_value='Flag', default='Default')`. Outcome: not recorded


</details>
