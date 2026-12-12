# Regression Replay

Regression Replay is an AI agent that helps software maintainers decide **which bugs a code change actually fixed**. It finds related GitHub issues, runs each supported example before and after the change, and drafts a reply with the results.

[**Watch the 28-second demo**](docs/img/dashboard-tour.mp4) · [**Explore the dashboard**](https://diyaavirmani.github.io/regression-replay/) · [Try it locally](#quick-start)

| Step | What happens |
| --- | --- |
| **Workflow** | Several people report similar problems. After merging a fix, the maintainer needs to know which issues can stay closed. |
| **Input** | Give the agent a merged pull request or a bug report with two commits. It uses a local copy of the project and a [profile](profiles) that explains how to run it. |
| **Action** | Superlinked ranks the reports and tests. You approve the plan, then the agent runs each check in isolation. |
| **Proof** | For Click, the agent found evidence to keep **3 of 9** issues closed. Each recommendation links to the test results. |

[![Recorded Click investigation. Of nine reviewed reports, three have evidence supporting closure. The maintainer opens issue 3050 and reviews a draft reply.](docs/img/click-review.gif)](https://diyaavirmani.github.io/regression-replay/#reports)

## Links

| What | Where to start |
| --- | --- |
| **Demo video** | [Click and Kestra walkthrough · 28 seconds, captioned MP4](docs/img/dashboard-tour.mp4) |
| **Deployed dashboard** | [Open Regression Replay](https://diyaavirmani.github.io/regression-replay/) |
| **Recorded runs** | [Click](evidence/rerun/click-3030-20261212/report.md) · [Kestra](evidence/rerun/README.md) · [Humanize](evidence/v2/humanize-479/after_merge/report.md) |
| **For developers** | [Setup](docs/reproduce.md) · [Windows](docs/reproduce.md#windows-powershell) · [Superlinked models](#superlinked-sie-integration) · [Results](#results) |

The dashboard and video show the December 5 recording. You can explore it without an account, Docker or API keys.

## Which bugs did Click #3030 fix?

[Click](https://github.com/pallets/click/pull/3030) is a Python library for building command-line tools. One change to how it handles optional arguments fixed a problem for some users and broke a command for others.

| What the user tried | Before the merge | After the merge | Recommendation |
| --- | --- | --- | --- |
| [#3050](evidence/rerun/click-3030-20261212/drafts/issue-3050.md) · Leave out an optional flag | Got the text `"False"` | Got `None`, as expected | Keep closed for this case |
| [#3085](evidence/rerun/click-3030-20261212/drafts/issue-3085.md) · Run `hello --name` with no value | Got `Flag` | Click required an argument | Review the regression |

The [December 12 rerun](evidence/rerun/README.md) covered **26 experiments across 12 revisions** through Click 8.3.1. Of **9 reports**, the evidence supported keeping **3** closed. **2** reports showed the same regression. The remaining **4** needed clarification, a better example or a new test.

[See all nine decisions](evidence/rerun/click-3030-20261212/report.md) · [Follow the examples step by step](docs/case-studies.md)

## Quick start

**In your browser**, open [Bug reports](https://diyaavirmani.github.io/regression-replay/#reports), search for `3050`, and open **Draft reply** to see the exact versions behind the recommendation.

**On your machine**, use Git and Python 3.11 or newer. Follow the [Windows PowerShell instructions](docs/reproduce.md#windows-powershell) or run these commands on macOS or Linux.

```bash
git clone https://github.com/diyaavirmani/regression-replay.git
cd regression-replay
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python benchmarks/recheck.py
```

The last command runs offline. It checks the saved files and recomputes the verdicts without running the upstream tests again. Look for `Attempts 11` and a final `OK`.

[Rebuild the Click plan](docs/reproduce.md#rebuild-the-click-plan) · [Run approved experiments](docs/reproduce.md#run-the-experiments-with-docker) · [Add your repository](docs/reproduce.md#add-a-repository)

To browse the saved HTML reports locally, run `python -m http.server 8000 --bind 127.0.0.1` from the repository root and open the [evidence index](http://localhost:8000/evidence/).

## Superlinked SIE Integration

The Superlinked Inference Engine (SIE) helps decide **what to test**. For Click, [issue #3085](docs/sie-3085.md) ranked **21st of 61** with keyword search (BM25) and **3rd of 61** with SIE embeddings. The Superlinked SIE reranker kept it third on the 18-report shortlist. The command output determined the recommendation.

| Model | Where it runs | What it does |
| --- | --- | --- |
| `Qwen/Qwen3-Embedding-4B` | [Issue search](src/regression_replay/investigate/discovery.py) · `/v1/encode` | Finds reports that describe similar behavior in different words. |
| `Qwen/Qwen3-Reranker-4B` | [Report ranking](src/regression_replay/investigate/discovery.py) and [test ranking](src/regression_replay/ranking.py) · `/v1/score` | Orders the shortlist and suggests a test to try first. |
| `fastino/gliner2-large-v1` | [Field extraction](src/regression_replay/investigate/workflow.py) · `/v1/extract` | Suggests inputs, symptoms and versions. Optional. |
| `fastino/GLiNER2.5-Decide` | [Comment review](src/regression_replay/investigate/workflow.py) · `/v1/extract` | Flags disagreement over expected behavior. Optional. |

On seven labeled development reports, SIE placed **6 of 7** in the top 15, compared with **5 of 7** for BM25. Both ranked the right test first on **3 of 4** queries. [Comparison data](benchmarks/results/retrieval_ablation.json) · [Recorded and live modes](docs/reproduce.md#sie-modes) · [Costs](docs/sie-integration.md)

## How it works

- **Investigate a pull request** with [`rr investigate`](docs/v2.md). The agent finds related reports, builds checks for supported examples, and drafts a recommendation for each issue.
- **Check an existing test** with [`rr plan`](docs/architecture.md). The agent compares the failure before the change with the user's complaint, then checks the result after the change.

For example, two [Kestra tests](docs/case-studies.md#kestra) both failed before the fix and passed afterward. One placed a `null` **inside** a JSON object. The other placed it **beside** that object. [Switch between the two inputs](https://diyaavirmani.github.io/regression-replay/#replays/kestra-231/matrix) to see which test matched each report under rules v2.

## Results

**Why did fewer tests qualify under stricter rules?** The verifier now requires evidence that the reported input triggered the original failure and produced the expected result after the fix. If either link is missing, it leaves the claim unverified.

| Evaluation | What we learned |
| --- | --- |
| [11 original test replays](benchmarks/results/recheck.json) | The original rules verified 7 attempts, v2 verified 3, and the current rules (v3) verified 2. Both v3 successes cover the same Humanize fix. |
| [30 previously unseen reports](docs/evaluation-v3.md#executed-results-2026-12-12) | 29 ran. The verifier accepted 0 of 12 misleading cases and **0 of 17 valid cases**. A simple fail-then-pass check accepted 8 and 15 respectively. |

The main limitation is coverage. In the second evaluation, 24 of the 29 executed cases lacked the structured input and outcome details v3 needs. This evaluation used BM25 for test selection.

<details>
<summary>Original benchmark and stricter checks on the same recordings</summary>

On 4 control attempts covering 3 distinct tests, Regression Replay gave 0 false verifications while a plain red-to-green check gave 2. Both mistakes involved the same Kestra test. The [offline command](#quick-start) re-checks all 11 recorded replays.

Rules v2 changed four recorded verdicts. Under those rules, 2 of the 4 real fixes stay verified because the original descriptions of the other two were too broad to distinguish the reported bug from a different failure.

<!-- recheck-results:start (generated by benchmarks/recheck.py --readme) -->
| Measure | As recorded (rules v1) | Re-checked (rules v2) | Plain red-to-green |
|---|---:|---:|---:|
| False verifications on control attempts | **0 of 4** | **0 of 4** | 2 of 4 |
| Distinct control tests accepted | 0 of 3 | 0 of 3 | 1 of 3 |
| Distinct real fixes verified under the approved claim | 4 of 4 | 2 of 4 | n/a |
| Attempts VERIFIED / UNVERIFIED / NOT_DEMONSTRATED | 7 / 2 / 2 | 3 / 6 / 2 | n/a |

Verdicts that changed under rules v2 (originals unchanged in `evidence/`):

| Run | Attempt | Recorded | Re-checked | Why |
|---|---:|---|---|---|
| [`kestra-231-guided-20261204T093818Z-b4ddbe`](evidence/kestra-231-guided-20261204T093818Z-b4ddbe/attempt-1/attempt.json) | 1 | VERIFIED | UNVERIFIED | the claim names no input or observable condition, so this failure cannot be told apart from any other failing assertion of the same kind |
| [`kestra-208-guided-20261204T095727Z-efef6a`](evidence/kestra-208-guided-20261204T095727Z-efef6a/attempt-2/attempt.json) | 2 | VERIFIED | UNVERIFIED | only generic words matched (warn), which many unrelated assertions would also show |
| [`humanize-354-20261204T094750Z-4c84ae`](evidence/humanize-354-20261204T094750Z-4c84ae/attempt-1/attempt.json) | 1 | VERIFIED | UNVERIFIED | only generic words matched (fractional), which many unrelated assertions would also show |
| [`kestra-208-blind-sie-20261204T111447Z-483061`](evidence/kestra-208-blind-sie-20261204T111447Z-483061/attempt-1/attempt.json) | 1 | VERIFIED | UNVERIFIED | only generic words matched (warn), which many unrelated assertions would also show |
<!-- recheck-results:end -->

</details>

<details>
<summary>Kestra comparison under rules v2</summary>

This table compares two recorded tests against two descriptions of the bug. The current v3 rules leave both tests unverified under the original Java claim. [Why the result changed](evidence/rerun/README.md)

<!-- recheck-matrix:start (generated by benchmarks/recheck.py --readme) -->
| Claim ↓ · test exercised → | Null inside test | Null beside test |
|---|---|---|
| Null inside `{"$date": null}` | **VERIFIED** | **UNVERIFIED** |
| Null beside `{"$oid": "64b7f0a1c2d3e4f5a6b7c8d9", "x": null}` | **UNVERIFIED** (was VERIFIED before the fix) | **VERIFIED** |
<!-- recheck-matrix:end -->

</details>

<details>
<summary>All original attempts, timings and SIE costs under rules v1</summary>

<!-- results:start (generated by benchmarks/evaluate.py readme) -->

**Replays** (each attempt ran 2 fresh containers per revision):

| Case | Role | First test chosen by | Attempt | Test | Baseline | Candidate | Verdict | Plain red-to-green |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| kestra-231/null-wrapper | main | operator (guided) | 1 | `shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull` | failed/failed | passed/passed | **VERIFIED** | VERIFIED |
| kestra-231/null-wrapper | main | operator (guided) | 1 | `shouldKeepNullWhenDriverReadsWrapperKeyAsDocument` (control) | passed/passed | passed/passed | **NOT_DEMONSTRATED** | NOT_DEMONSTRATED |
| kestra-231/null-wrapper | main | changed_first | 1 | `shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull` | failed/failed | passed/passed | **VERIFIED** | VERIFIED |
| kestra-231/null-wrapper | main | bm25 | 1 | `shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper` (control) | failed/failed | passed/passed | **UNVERIFIED** | VERIFIED |
| kestra-208/json-size | main | operator (guided) | 1 | `findWarnsWhenTheRowsKeptInTheOutputsPassOneMiB` (control) | passed/passed | passed/passed | **NOT_DEMONSTRATED** | NOT_DEMONSTRATED |
| kestra-208/json-size | main | bm25 (retry) | 2 | `findWarnsWhenTheJsonOfTheRowsPassesOneMiB` | failed/failed | passed/passed | **VERIFIED** | VERIFIED |
| humanize-354/fractional | development | bm25 | 1 | `test_fractional[2.9999999-3]` | failed/failed | passed/passed | **VERIFIED** | VERIFIED |
| humanize-479/far-future | holdout | bm25 | 1 | `test_naturaltime[test_input29-7,995 years from now]` | failed/failed | passed/passed | **VERIFIED** | VERIFIED |
| kestra-231/null-wrapper | main | sie | 1 | `shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper` (control) | failed/failed | passed/passed | **UNVERIFIED** | VERIFIED |
| kestra-208/json-size | main | sie | 1 | `findWarnsWhenTheJsonOfTheRowsPassesOneMiB` | failed/failed | passed/passed | **VERIFIED** | VERIFIED |
| humanize-479/far-future | post-freeze | sie | 1 | `test_naturaltime[test_input29-7,995 years from now]` | failed/failed | passed/passed | **VERIFIED** | VERIFIED |

**Verification compared with a plain red-to-green check** on the same recorded runs (`python benchmarks/evaluate.py verifiers`):

| Measure | Regression Replay | Plain red-to-green |
| --- | --- | --- |
| Executed attempts compared | 11 | 11 |
| Attempts verified | 7 | 9 |
| False verifications on control attempts | **0 of 4** | **2 of 4** |
| Attempts with an acceptable test that verified | 7 of 7 | 7 of 7 |
| Distinct claim-and-test examples | 7 | 7 |
| False verifications on distinct control tests | **0 of 3** | **1 of 3** |
| Distinct acceptable tests that verified | 4 of 4 | 4 of 4 |

Where they disagree: `kestra-231-blind-bm25-20261204T101745Z-807013` attempt 1 (UNVERIFIED vs red-to-green VERIFIED); `kestra-231-blind-sie-20261204T111441Z-096b44` attempt 1 (UNVERIFIED vs red-to-green VERIFIED).

Deduplication: one distinct example per (claim query, selector, baseline SHA, candidate SHA, test file SHA-256). Descriptive comparison on a small set of recorded real executions; not a statistical result.

**Test selection**: top-1 hits on identical candidate pools (labels in `benchmarks/labels.json`). Main cases are 3 queries from 2 PRs; all 5 queries cover 4 PRs.

| Strategy | Main cases | Development (#354) | Holdout (#479) |
| --- | --- | --- | --- |
| changed_first | 2 of 3 | 0 of 1 | 1 of 1 |
| bm25 | 2 of 3 | 1 of 1 | 1 of 1 |
| sie | 2 of 3 | 1 of 1 | 1 of 1 |

- Verified executions: **7** in total. 6 excluding post-freeze reproductions (4 main, 1 development, 1 holdout), plus 1 post-freeze reproduction. Distinct real fixes verified: 4 of 4, in 2 repositories.
- Controls: 4 control attempts covering 3 distinct control tests; Regression Replay falsely verified 0 of 4 control attempts (0 of 3 distinct control tests).
- SIE and BM25 chose the same top-ranked test on 5 of 5 queries.
- SIE credits recorded in responses: 567 for 5 benchmark rankings, 326 for 3 replay-plan rankings, 893 in total.
- Alternatives that verified after a pass/pass first attempt: 1 of 1 (1 proposed alternative not executed).
- Blind first attempts on main cases, verified: bm25 0 of 1, changed_first 1 of 1, sie 1 of 2.
- Median execution time per verified attempt (4 container runs), excluding post-freeze: kestra-io/plugin-mongodb 350.5 s; python-humanize/humanize 32.6 s.
- Attempts with an infrastructure failure: 0 of 11.

<!-- results:end -->

</details>

## Safety and approval

You approve the commits, tests, container image and limits. If the plan changes, the agent asks again. Tests run in temporary copies with networking disabled. Missing required evidence blocks a recommendation to close the affected issue. Drafts stay local.

[Approval rules](docs/architecture.md#approvals) · [Blocked operations](evidence/blocked-push-20261204T104424Z-1e1696/blocked.json) · [Click audit log](evidence/rerun/click-3030-20261212/audit.jsonl)

## Limitations

The agent can generate experiments for supported Python examples and replay existing Python and Java tests. A result applies to the versions and configurations tested. Two runs can miss intermittent failures. [Full limitations](docs/limitations.md)

## Architecture

```mermaid
flowchart LR
    A[Bug report or pull request] --> B[Find relevant tests]
    B --> C{Approved?}
    C -->|Yes| D[Run before and after]
    C -->|No| E[Stop]
    D --> F[Review evidence and draft reply]
```

[Code map](docs/code-map.md) · [Run the tests](docs/reproduce.md#run-the-tests) · [Original submission](https://github.com/diyaavirmani/regression-replay/tree/8873a483810fce5518d8e6f43a2d1e1cdfc5fc40) · [Changes since submission](CHANGELOG.md)

## Upstream projects

The upstream fixes, tests and excerpts belong to their authors. See [Pallets Click](https://github.com/pallets/click) (BSD-3-Clause),
[Python Humanize](https://github.com/python-humanize/humanize) (MIT) and
[Kestra MongoDB](https://github.com/kestra-io/plugin-mongodb) (Apache-2.0).
The evidence includes test excerpts, diffs, logs and JUnit XML. The [MongoDB test fixture](profiles/kestra-plugin-mongodb/MongoDbContainer.java) is adapted from upstream.

## License and permission

Built for **Superlinked × Geek Room Infer-a-Thon 2026 · Track 2, Agentic Engineering**.

Released under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example.
