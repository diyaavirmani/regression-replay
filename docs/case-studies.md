# Three ways to check a bug fix

[Back to the project](../README.md) · [Recorded dashboard](https://diyaavirmani.github.io/regression-replay/) · [How to reproduce the runs](reproduce.md)

## Click

**Which reports did one pull request resolve?** During [review of Click #3030](https://github.com/pallets/click/pull/3030#issuecomment-3208015805), a maintainer asked whether the change fixed issue #2012 or simply added tests for existing behavior. [The issue was reopened](https://github.com/pallets/click/issues/2012#issuecomment-3219000764). Regression Replay still needs a way to run the full configuration from that report.

### Follow a report from search to reply

1. Open [Bug reports](https://diyaavirmani.github.io/regression-replay/#reports) and search for **3050**. This is one of nine reports selected from 21 related issues in the recorded investigation.
2. Open the report. Leaving out an option on Click 8.2.2 produced the text `"False"`. Programs can treat that nonempty string as true. After the merge, Click returned `None` for the same input.
3. Choose **Draft reply**. Check the affected versions against the [saved measurements](../evidence/rerun/click-3030-20261212/drafts/issue-3050.md). Editing the draft changes only your browser tab.

### Why changing one argument matters

[Issue #3085](https://github.com/pallets/click/issues/3085) described an option that could be given without a value. The original dashboard recording used an empty argument list for its main check. A separate check captured the failure. The December 12 rerun used the reporter's arguments as the main check and kept two nearby examples for comparison.

| Command | Before #3030 | At the merge | What changed |
| --- | --- | --- | --- |
| `hello` | `Default` | `Default` | Omitting the option still worked. |
| `hello --name` | `Flag` | Exit code 2 | Click began requiring an argument. |
| `hello --name Diya` | `Diya` | `Diya` | An explicit value still worked. |

The rerun measured the option values in the reporter's configuration. The error persisted through Click 8.3.1, the last release tested. GitHub records [#3085](https://github.com/pallets/click/issues/3085) as a duplicate of [#3084](https://github.com/pallets/click/issues/3084). The test result alone cannot tell a maintainer whether to reopen a duplicate.

[Report discovery](sie-3085.md) · [Original investigation](../evidence/v2/click-3030/after_merge/regenerated/summary.md) · [Rerun and approvals](../evidence/rerun/README.md) · [All three commands across 12 revisions](../evidence/rerun/click-3030-20261212/drafts/issue-3085.md)

## Kestra

**Can two passing tests prove different things?** [Kestra MongoDB issue #216](https://github.com/kestra-io/plugin-mongodb/issues/216) described two places a missing value could appear. [PR #231](https://github.com/kestra-io/plugin-mongodb/pull/231) added a test for each. Both failed twice before the change and passed twice afterward.

Open the [recorded comparison](https://diyaavirmani.github.io/regression-replay/#replays/kestra-231/matrix). Switch between **Null inside** and **Null beside**. The same two tests stay on screen, but the matching test changes.

| Reported input | Which test exercises it? |
| --- | --- |
| `{"$date": null}` | The test with a null inside the date wrapper |
| `{"value": {"$oid": "64b7f0a1c2d3e4f5a6b7c8d9"}, "x": null}` | The test with a null in the neighboring field |

The comparison applies rules v2 to saved test results. In a [separate approved rerun](../evidence/rerun/README.md), the agent tried the neighboring test first, then used the missing condition to find the inside test. Rules v2 accepted the second attempt. Current rules v3 leave both unverified because the original Java claim lacks the structured input and expected result they require.

The project author contributed the Kestra issue and fixes. These examples motivated the tool. The [separate evaluation](evaluation-v3.md#executed-results-2026-12-12) covers five other repositories.

## Humanize

**Does the same exception mean the same bug?** Formatting December 31, 9999 used to raise an `OverflowError`. [Humanize #479](../evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.md) fixed that example. Passing infinity also raised `OverflowError`, and [the recorded checks for #524](../evidence/v2/humanize-479/after_merge/drafts/issue-524.md) still raised it on every tested version.

A maintainer can confirm the date fix and ask separately how the library should handle infinity. The two inputs need separate conclusions.

[Original results and screenshots](results.md#real-runs) · [How the verifier works](verification.md) · [Evidence checks](reproduce.md#re-check-every-recorded-replay-offline)
