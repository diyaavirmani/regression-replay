<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We could not run the configuration in the report: the current experiment template does not support `flag_value=Class1`, two options that share one destination and `flag_value=Class2`. We ran a related configuration from the comments (omitting `--integer`); it returned `1` on every tested version from Click 7.1.2 to Click 8.3.1 (10 versions). This does not show whether PR #3030 resolves the configuration in the report.

A maintainer-written regression test for the reported configuration would verify the fix.

**Limits:** The issue was already closed in the recorded snapshot (2026-04-29); the evidence above suggests reviewing that decision or its explanation. Each version is an exact commit, run twice in an isolated, offline container.

**Evidence:** [container runs](https://github.com/diyaavirmani/regression-replay/tree/main/evidence/v2/click-3030/after_merge/executions/), [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/investigation.json), [experiment definitions](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/test_rr_scenarios.py)

<details><summary>Full measurements</summary>

**`i2012_s4`** (scenario): omitting `--integer` with `click.option('--integer', flag_value=1, default=True)`. Outcome: `NOT_REPRODUCED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned 1 (int) |
| Click 8.0.1 | returned 1 (int) |
| Click 8.2.1 | returned 1 (int) |
| the commit named in the discussion (`9caedb9`) | returned 1 (int) |
| Click 8.2.2 | returned 1 (int) |
| the commit just before PR #3030 (`d1ba34c`) | returned 1 (int) |
| the merge commit of PR #3030 (`2170eec`) | returned 1 (int) |
| the commit named in the discussion (`10b77f9`) | returned 1 (int) |
| Click 8.3.0 | returned 1 (int) |
| Click 8.3.1 | returned 1 (int) |

**`i2012_s4_given`** (control): passing `--integer` with `click.option('--integer', flag_value=1, default=True)`. Outcome: `PRESERVED`

| Version | Result |
| --- | --- |
| Click 7.1.2 | returned 1 (int) |
| Click 8.0.1 | returned 1 (int) |
| Click 8.2.1 | returned 1 (int) |
| the commit named in the discussion (`9caedb9`) | returned 1 (int) |
| Click 8.2.2 | returned 1 (int) |
| the commit just before PR #3030 (`d1ba34c`) | returned 1 (int) |
| the merge commit of PR #3030 (`2170eec`) | returned 1 (int) |
| the commit named in the discussion (`10b77f9`) | returned 1 (int) |
| Click 8.3.0 | returned 1 (int) |
| Click 8.3.1 | returned 1 (int) |

- `i2012_s1` not executed: the configuration uses features the safe template cannot express: flag_value=Class1 is not a literal; shares the destination 'config_cls' with another option (the template runs one option); flag_value=Class2 is not a literal
- `i2012_s2` not executed: the configuration uses features the safe template cannot express: flag_value=EnumClass.FOO is not a literal
- `i2012_s3` not executed: the configuration uses features the safe template cannot express: flag_value=EnumClass.FOO is not a literal; type=EnumClass (only str, int, float and bool are supported)
- `i2012_s5` not executed: the configuration uses features the safe template cannot express: shares the destination 'multitype_borked' with another option (the template runs one option)
- `i2012_s6` not executed: the configuration uses features the safe template cannot express: shares the destination 'multitype_borked2' with another option (the template runs one option)

</details>
