<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->
<!-- REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged. -->

We could not turn this report into a runnable experiment: our parser found no option declaration or function call it can execute safely, so nothing was run.

If a minimal example that shows the problem can be added, it can be tested on the affected versions; a maintainer-written regression test would also cover it.

**Limits:** The issue was already closed in the recorded snapshot (2025-08-24); nothing here confirms or contradicts that decision.

**Evidence:** [investigation record](https://github.com/diyaavirmani/regression-replay/blob/main/evidence/v2/click-3030/after_merge/investigation.json)

<details><summary>Full measurements</summary>

- `i1992_s1` not executed: no code the safe templates can parse (a call or option declaration)

</details>
