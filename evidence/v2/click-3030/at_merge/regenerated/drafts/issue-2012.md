<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We planned 2 experiments for this report (omitting `--integer`), but they were not run in this investigation, so there is no result yet.

Running the approved experiments would show whether PR #3030 changes this behaviour.

**Limits:** The issue was already closed in the recorded snapshot (2026-04-29); nothing here confirms or contradicts that decision.

**Evidence:** [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/at_merge/investigation.json)

<details><summary>Full measurements</summary>

**`i2012_s4`** (scenario): omitting `--integer` with `click.option('--integer', flag_value=1, default=True)`. Outcome: `NOT_EXECUTED`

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

**`i2012_s4_given`** (control): passing `--integer` with `click.option('--integer', flag_value=1, default=True)`. Outcome: `NOT_EXECUTED`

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

- `i2012_s1` not executed: the configuration uses features the safe template cannot express: flag_value=Class1 is not a literal; shares the destination 'config_cls' with another option (the template runs one option); flag_value=Class2 is not a literal
- `i2012_s2` not executed: the configuration uses features the safe template cannot express: flag_value=EnumClass.FOO is not a literal
- `i2012_s3` not executed: the configuration uses features the safe template cannot express: flag_value=EnumClass.FOO is not a literal; type=EnumClass (only str, int, float and bool are supported)
- `i2012_s5` not executed: the configuration uses features the safe template cannot express: shares the destination 'multitype_borked' with another option (the template runs one option)
- `i2012_s6` not executed: the configuration uses features the safe template cannot express: shares the destination 'multitype_borked2' with another option (the template runs one option)

</details>
