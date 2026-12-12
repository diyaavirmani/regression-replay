# Demo video transcript

The [80-second narrated demo](https://diyaavirmani.github.io/regression-replay/docs/img/regression-replay-demo.mp4)
([file](img/regression-replay-demo.mp4), 1920x1080, captions embedded) shows recorded runs only. Every figure in it
comes from the committed evidence and matches the [live dashboard](https://diyaavirmani.github.io/regression-replay/).

| Time | Chapter | Narration |
| --- | --- | --- |
| 0:00 | Opening | The test passed. Is the bug gone? Regression Replay checks what users reported, before and after a fix. |
| 0:07 | Click: finding issue #3085 with Superlinked | Take this merge in Click. 61 reports could be related. With Superlinked, one report jumps from 21st place to 3rd. |
| 0:17 | Click: what changed at the merge | With approval, the agent replays the same inputs across ten revisions. Without this flag, Click used to return the word "False" as a string. Now you get the expected value. None. Remember the report Superlinked found? The same merge broke that command. Six reports still need review. |
| 0:37 | Kestra: wrong condition and retry | In Kestra, location matters. The approved test fails before the change, then passes twice. But it checks for a null beside the wrapper, instead of inside. The agent asks permission to try another test. Still no proof. It holds back. |
| 0:55 | Humanize: verifying a far-future date | In Humanize, formatting this far-future date raised an overflow error. After the fix, the same test confirms the exact wording. Twice. |
| 1:05 | Safety: blocked push | Push to a shared branch? Blocked before anything runs. |
| 1:10 | The maintainer decides | Back in Click, 340 observations support three closures. Regression Replay. The final call is yours. |

Sources for the figures: [#3085 ranks](sie-3085.md) (BM25 21 of 61, SIE dense recall 3 of 61), the Click
[rerun report](../evidence/rerun/click-3030-20261212/report.md) (#3085 still reproducible at the merge), the archived
Click decision record (340 observations, 3 closures supported, 6 for review), the
[Kestra #231 recovery run](../evidence/rerun/kestra-231-recovery-20261212T115420Z-6dea10/) and the Humanize #479
holdout replay.
