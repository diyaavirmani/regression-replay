<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We could not safely reproduce this configuration because the current experiment template does not support the reported option combination (`type=frozenset`, `flag_value=frozenset()` and `default=frozenset(['git'])`). Nothing was executed for this report.

A minimal reproduction or a maintainer-written regression test would help verify the fix.

**Limits:** The issue was already closed in the recorded snapshot (2025-08-24); nothing here confirms or contradicts that decision.

**Evidence:** [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/at_merge/investigation.json)

<details><summary>Full measurements</summary>

- `i2610_s1` not executed: the configuration uses features the safe template cannot express: type=frozenset (only str, int, float and bool are supported); flag_value=frozenset() is not a literal; default=frozenset(['git']) is not a literal

</details>
