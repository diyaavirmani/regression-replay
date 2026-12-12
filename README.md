<h1 align="center">Regression Replay</h1>

<p align="center">
  <b>The tests passed. Which bugs did the change actually fix?</b><br>
  Run the same user-reported example before and after a change to see which issues can stay closed.
</p>

<p align="center">
  <a href="#superlinked-sie-integration"><img alt="Superlinked Inference Engine" src="https://img.shields.io/badge/Superlinked-SIE-285ff6?style=flat-square"></a>
  <a href="pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776ab?style=flat-square&amp;logo=python&amp;logoColor=white"></a>
  <a href="docs/architecture.md#approvals"><img alt="Docker isolated runs" src="https://img.shields.io/badge/Docker-isolated%20runs-1769c2?style=flat-square&amp;logo=docker&amp;logoColor=white"></a>
  <a href="docs/verification.md"><img alt="pytest and JUnit" src="https://img.shields.io/badge/tests-pytest%20%2B%20JUnit-49556b?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-17875b?style=flat-square"></a>
</p>

<p align="center">
  <a href="https://diyaavirmani.github.io/regression-replay/"><b>Live dashboard</b></a> ·
  <a href="https://diyaavirmani.github.io/regression-replay/docs/img/regression-replay-demo.mp4"><b>Demo video</b></a> ·
  <a href="#use-case"><b>Use case</b></a> ·
  <a href="#superlinked-sie-integration"><b>How it uses Superlinked</b></a> ·
  <a href="#results"><b>Results</b></a> ·
  <a href="#where-the-evidence-lives"><b>Evidence</b></a>
</p>

**Regression Replay is an AI agent for software maintainers.** Give it a merged pull request and it finds related GitHub issues, runs the same examples on both versions, and drafts a reply for each report. You can see what changed, what still breaks and what needs another test.

<p align="center">
  <a href="evidence/rerun/click-3030-20261212/drafts/issue-3085.md">
    <img alt="Click #3085. Only hello --name changed after the merge, from Flag to an argument error. Omitting the option and supplying a value still worked." src="docs/img/click-3085-comparison.svg" width="100%">
  </a>
</p>

*Three nearly identical commands, one regression.* In [Click #3085](https://github.com/pallets/click/issues/3085), the user supplied `--name` without a value. Running `hello` alone would have missed the bug.

| Step | What happens |
| --- | --- |
| **Workflow** | A maintainer reviews several bug reports after merging a fix. |
| **Input** | A pull request or a bug report with two commits, a local repository and its [run settings](profiles). |
| **Action** | Superlinked ranks reports and tests. You approve the plan, then the agent runs each check in an isolated container. |
| **Proof** | On Click, the [recorded results](evidence/rerun/click-3030-20261212/report.md) supported keeping **3 of 9** issues closed for the cases tested. |

## Use case

During the review of [Click #3030](https://github.com/pallets/click/pull/3030#issuecomment-3208015805), a maintainer asked whether the change had fixed issue #2012 or simply added tests for behavior that already worked. [The issue was reopened](https://github.com/pallets/click/issues/2012#issuecomment-3219000764) five days later.

Regression Replay helps maintainers answer three questions about a change like this one.

- **Which reports did it fix?** In [#3050](evidence/rerun/click-3030-20261212/drafts/issue-3050.md), leaving out a flag returned the text `"False"`. Python treats that nonempty string as true. After the merge, the same input returned `None`, as expected.
- **What broke along the way?** In [#3085](evidence/rerun/click-3030-20261212/drafts/issue-3085.md), `hello --name` worked immediately before the merge and failed immediately after it. The error persisted through Click 8.3.1, the last release tested.
- **Where do we need another test?** For [#2012](evidence/rerun/click-3030-20261212/drafts/issue-2012.md), the agent could run a related example from the comments. The original report used two options that shared a destination. The draft asks for a regression test covering that exact setup.

The [December 12 rerun](evidence/rerun/README.md) covered **26 experiments across 12 revisions**. Of **9 reports**, the evidence supported keeping **3** closed. **2** reports showed the same regression. The remaining **4** needed clarification, a better example or a new test.

[Read all nine decisions](evidence/rerun/click-3030-20261212/report.md) · [Explore the Click, Kestra and Humanize examples](docs/case-studies.md)

## Superlinked SIE Integration

**How did the agent find #3085?** The pull request never linked to the report. Keyword search (BM25) ranked it **21st of 61**. The Superlinked Inference Engine (SIE) ranked it **3rd of 61** by meaning. The Superlinked SIE reranker kept it third on the 18-report shortlist. The agent selected the report for investigation. The December 12 rerun tested the exact command shown above.

| Model | Where it runs | What it does |
| --- | --- | --- |
| `Qwen/Qwen3-Embedding-4B` | [Issue search](src/regression_replay/investigate/discovery.py) · `/v1/encode` | Finds reports that describe similar behavior in different words. |
| `Qwen/Qwen3-Reranker-4B` | [Report ranking](src/regression_replay/investigate/discovery.py) and [test ranking](src/regression_replay/ranking.py) · `/v1/score` | Orders the shortlist and suggests a test to try first. |
| `fastino/gliner2-large-v1` | [Field extraction](src/regression_replay/investigate/workflow.py) · `/v1/extract` | Suggests inputs, symptoms and versions. Optional. |
| `fastino/GLiNER2.5-Decide` | [Comment review](src/regression_replay/investigate/workflow.py) · `/v1/extract` | Flags disagreement over expected behavior. Optional. |

On seven labeled development reports, SIE placed **6 of 7** in the top 15, compared with **5 of 7** for BM25. Both ranked the right test first on **3 of 4** queries. [How #3085 ranked](docs/sie-3085.md) · [Comparison data](benchmarks/results/retrieval_ablation.json) · [Recorded and live modes](docs/reproduce.md#sie-modes) · [Costs](docs/sie-integration.md)

## Results

**Can the agent tell when a passing test proves the wrong thing?** In [Kestra #231](docs/case-studies.md#kestra), two tests failed before the fix and passed afterward. One put a `null` inside a JSON wrapper. The other put it beside the wrapper. Only one exercised the specific input the maintainer wanted to check.

We compared the current verifier with a simple rule that accepts any test that fails before the change and passes afterward. The [evaluation covered 30 previously unseen reports](docs/evaluation-v3.md#executed-results-2026-12-12) across five Python projects. The agent ran 29 cases and found no candidate test for one. Both methods used the same test runs, with BM25 selecting the tests.

| Method | Misleading cases accepted ↓ | Valid cases accepted ↑ |
| --- | ---: | ---: |
| Regression Replay (rules v3) | **0 of 12** | 0 of 17 |
| Simple fail-then-pass check | 8 of 12 | **15 of 17** |

**What the results mean.** The stricter rules avoided eight false confirmations but also missed every valid case. In 24 of the 29 runs, the bug description lacked the structured input and expected result the verifier needs. Improving that coverage is the main open problem.

The [original 11 replays](benchmarks/results/recheck.json) are a separate, smaller sample. The original rules verified 7 attempts, v2 verified 3, and the current rules (v3) verified 2. Both v3 successes cover the same [Humanize date fix](docs/case-studies.md#humanize).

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

## How it works

| What you want to check | Command | What you get |
| --- | --- | --- |
| Which issues a pull request resolved | [`rr investigate`](docs/v2.md) | A plan of experiments, version-by-version results and a draft reply for each issue |
| Whether an existing test catches a reported bug | [`rr plan`](docs/architecture.md) | Ranked tests and a plan for running the selected test on two commits |
| Whether the saved evidence supports a verdict | [`rr recheck`](docs/verification.md) | A fresh decision from recorded test results, with the reasons behind it |

**Safety and approval.** You approve the commits, tests, container image and limits. Changes require fresh approval. Tests run in temporary copies with networking disabled. The agent withholds a closure recommendation if required evidence is missing. Replies stay local for a maintainer to review.

[Approval rules](docs/architecture.md#approvals) · [Blocked operations](evidence/blocked-push-20261204T104424Z-1e1696/blocked.json) · [Click audit log](evidence/rerun/click-3030-20261212/audit.jsonl)

## Quick start

Use Git and Python 3.11 or newer. Follow the [Windows PowerShell instructions](docs/reproduce.md#windows-powershell) or run these commands on macOS or Linux.

```bash
git clone https://github.com/diyaavirmani/regression-replay.git
cd regression-replay
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python benchmarks/recheck.py
```

The last command checks the saved files and recomputes the 11 original verdicts offline. It needs no Docker, API keys or upstream repositories. Look for `Attempts 11` and a final `OK`.

To browse the saved HTML reports, run `python -m http.server 8000 --bind 127.0.0.1` from the repository root and open the [evidence index](http://localhost:8000/evidence/).

[Rebuild the Click plan](docs/reproduce.md#rebuild-the-click-plan) · [Run approved experiments](docs/reproduce.md#run-the-experiments-with-docker) · [Add a repository](docs/reproduce.md#add-a-repository) · [Run the tests](docs/reproduce.md#run-the-tests)

## Where the evidence lives

- [`evidence/`](evidence/) holds the test output, approvals, reports and draft replies. The [December 12 reruns](evidence/rerun/README.md) are separate from the [original submission](https://github.com/diyaavirmani/regression-replay/tree/8873a483810fce5518d8e6f43a2d1e1cdfc5fc40).
- [`benchmarks/evidence.sha256`](benchmarks/evidence.sha256) lists the file hashes that the offline check verifies.
- [`benchmarks/v3/`](benchmarks/v3/) contains the frozen cases and scoring rules for the new evaluation. [Reproduce the measurements](docs/evaluation-v3.md#reproducing).

## Architecture

![Superlinked surfaced Click #3085. An approved Docker replay showed hello --name working on the parent commit and failing on the merge commit, prompting a recommendation to review the issue.](docs/img/click-3085-architecture.png)

The agent can generate checks for supported Python examples and replay existing Python and Java tests. Each decision covers the versions and configurations tested. Two runs can miss intermittent failures.

[Code map](docs/code-map.md) · [Limitations](docs/limitations.md) · [Changelog](CHANGELOG.md)

## Upstream projects

The upstream fixes, tests and excerpts belong to their authors. See [Pallets Click](https://github.com/pallets/click) (BSD-3-Clause),
[Python Humanize](https://github.com/python-humanize/humanize) (MIT) and
[Kestra MongoDB](https://github.com/kestra-io/plugin-mongodb) (Apache-2.0).
The evidence includes test excerpts, diffs, logs and JUnit XML. The [MongoDB test fixture](profiles/kestra-plugin-mongodb/MongoDbContainer.java) is adapted from upstream.

## License and permission

Built for **Superlinked × Geek Room Infer-a-Thon 2026 · Track 2, Agentic Engineering**.

Released under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example.
