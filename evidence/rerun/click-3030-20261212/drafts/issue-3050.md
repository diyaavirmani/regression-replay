<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

We reproduced the reported behaviour on Click 8.2.2, where omitting `--a-flag-with-value` returned the string `'False'`. After PR #3030, the same configuration returned `None`, and so did Click 8.3.0 and Click 8.3.1. The evidence supports closure for this specific scenario.

No change to the issue is needed: it was already closed when the snapshot was recorded. If you still see this, could you share your Click version and the exact command?

**Limits:** This covers only the configuration above. Each version is an exact commit, run twice in an isolated, offline container.

**Evidence:** [container runs](executions/), [investigation record](investigation.json), [experiment definitions](test_rr_scenarios.py)

<details><summary>Full measurements</summary>

**`i3050_s1`** (control): omitting `--a-flag` with `click.option('-a', '--a-flag', is_flag=True)`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned False (bool) |
| `before-introducing-change` | returned False (bool) |
| `introducing-change` | returned False (bool) |
| Click 8.0.1 | returned False (bool) |
| Click 8.2.1 | returned False (bool) |
| the commit named in the discussion (`9caedb9`) | returned False (bool) |
| Click 8.2.2 | returned False (bool) |
| the commit just before PR #3030 (`d1ba34c`) | returned False (bool) |
| the merge commit of PR #3030 (`2170eec`) | returned False (bool) |
| the commit named in the discussion (`10b77f9`) | returned False (bool) |
| Click 8.3.0 | returned False (bool) |
| Click 8.3.1 | returned False (bool) |

**`i3050_s2`** (scenario): omitting `--a-flag-with-value` with `click.option('-av', '--a-flag-with-value', is_flag=True, flag_value='hello world')`. Outcome: `RESOLVED_FOR_SCENARIO`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned None (NoneType) |
| `before-introducing-change` | returned None (NoneType) |
| `introducing-change` | returned None (NoneType) |
| Click 8.0.1 | returned None (NoneType) |
| Click 8.2.1 | returned None (NoneType) |
| the commit named in the discussion (`9caedb9`) | returned 'False' (str) |
| Click 8.2.2 | returned 'False' (str) |
| the commit just before PR #3030 (`d1ba34c`) | returned 'False' (str) |
| the merge commit of PR #3030 (`2170eec`) | returned None (NoneType) |
| the commit named in the discussion (`10b77f9`) | returned None (NoneType) |
| Click 8.3.0 | returned None (NoneType) |
| Click 8.3.1 | returned None (NoneType) |

**`i3050_s2_given`** (control): passing `--a-flag-with-value` with `click.option('-av', '--a-flag-with-value', is_flag=True, flag_value='hello world')`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned 'hello world' (str) |
| `before-introducing-change` | returned 'hello world' (str) |
| `introducing-change` | returned 'hello world' (str) |
| Click 8.0.1 | returned 'hello world' (str) |
| Click 8.2.1 | returned 'hello world' (str) |
| the commit named in the discussion (`9caedb9`) | returned 'hello world' (str) |
| Click 8.2.2 | returned 'hello world' (str) |
| the commit just before PR #3030 (`d1ba34c`) | returned 'hello world' (str) |
| the merge commit of PR #3030 (`2170eec`) | returned 'hello world' (str) |
| the commit named in the discussion (`10b77f9`) | returned 'hello world' (str) |
| Click 8.3.0 | returned 'hello world' (str) |
| Click 8.3.1 | returned 'hello world' (str) |

**`i3050_s2_vs_flag_value`** (contrast): omitting `--a-flag-with-value` with `click.option('-av', '--a-flag-with-value', is_flag=True, flag_value='hello world')`. Outcome: not recorded


</details>
