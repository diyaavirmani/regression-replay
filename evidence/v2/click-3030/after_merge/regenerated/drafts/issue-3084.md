<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We could not safely reproduce this configuration because the current experiment template does not support the reported option combination (two options that share one destination and `type=click.Path(exists=True)`). Nothing was executed for this report. For 4 other configurations, the report does not name an affected version and none of the versions we selected was known to show the problem, so they were not run either.

A minimal reproduction or a maintainer-written regression test would help verify the fix.

**Limits:** The issue was already closed in the recorded snapshot (2025-11-20); nothing here confirms or contradicts that decision.

**Evidence:** [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/investigation.json)

<details><summary>Full measurements</summary>

- `i3084_s1` not executed: no version where the problem occurs is among the investigated versions
- `i3084_s2` not executed: no version where the problem occurs is among the investigated versions
- `i3084_s3` not executed: no version where the problem occurs is among the investigated versions
- `i3084_s4` not executed: the configuration uses features the safe template cannot express: shares the destination 'livereload' with another option (the template runs one option)
- `i3084_s5` not executed: the configuration uses features the safe template cannot express: shares the destination 'build_type' with another option (the template runs one option)
- `i3084_s6` not executed: no version where the problem occurs is among the investigated versions
- `i3084_s7` not executed: the configuration uses features the safe template cannot express: type=click.Path(exists=True) (only str, int, float and bool are supported)

</details>
