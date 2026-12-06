<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We reproduced the reported behaviour on Click 8.2.2, where omitting `--reload` returned `False`. After PR #3030, the same configuration returned `None`, and so did Click 8.3.0 and Click 8.3.1. The evidence supports closure for this specific scenario.

No change to the issue is needed: it was already closed when the snapshot was recorded. If you still see this, could you share your Click version and the exact command?

**Limits:** This covers only the configuration above. We did not run 3 other configurations from the comments: the current experiment template does not support two options that share one destination, `flag_value=Mode.FOO` and `type=click.UNPROCESSED`. Each version is an exact commit, run twice in an isolated, offline container.

**Evidence:** [container runs](https://github.com/diyaavirmani/regression-replay/tree/main/evidence/v2/click-3030/after_merge/executions/), [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/investigation.json), [experiment definitions](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/test_rr_scenarios.py)

<details><summary>Full measurements</summary>

**`i3024_s1`** (scenario): omitting `--reload` with `click.option('--reload/--no-reload', default=None, help='Enable or disable the reloader. By default the reloader is active if debug is enabled.')`. Outcome: `RESOLVED_FOR_SCENARIO`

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

**`i3024_s1_given`** (control): passing `--reload` with `click.option('--reload/--no-reload', default=None, help='Enable or disable the reloader. By default the reloader is active if debug is enabled.')`. Outcome: `PRESERVED`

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

**`i3024_s5`** (scenario): omitting `--var` with `click.option('--var/--no-var', default=None, show_default=True, is_flag=True)`. Outcome: `RESOLVED_FOR_SCENARIO`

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

**`i3024_s5_given`** (control): passing `--var` with `click.option('--var/--no-var', default=None, show_default=True, is_flag=True)`. Outcome: `PRESERVED`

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

- `i3024_s2` not executed: the configuration uses features the safe template cannot express: shares the destination 'transformation' with another option (the template runs one option)
- `i3024_s3` not executed: the configuration uses features the safe template cannot express: flag_value=Mode.FOO is not a literal; type=click.UNPROCESSED (only str, int, float and bool are supported); shares the destination 'mode' with another option (the template ru…
- `i3024_s4` not executed: the configuration uses features the safe template cannot express: type=ConfigParamType() (only str, int, float and bool are supported); shares the destination 'config' with another option (the template runs one option); flag_value=NO_CONFIG…

</details>
