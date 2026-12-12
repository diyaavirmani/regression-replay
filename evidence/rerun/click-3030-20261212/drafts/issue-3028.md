<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

We could not safely reproduce this configuration because the current experiment template does not support the reported option combination (`type=click.Choice(MyOpt)` and `prompt=`). Nothing was executed for this report.

A minimal reproduction or a maintainer-written regression test would help verify the fix.

**Limits:** The issue was already closed in the recorded snapshot (2025-08-06); nothing here confirms or contradicts that decision.

**Evidence:** [investigation record](investigation.json)

<details><summary>Full measurements</summary>

- `i3028_s1` not executed: the configuration uses features the safe template cannot express: type=click.Choice(MyOpt) (only str, int, float and bool are supported); prompt= is not supported by the click_option template

</details>
