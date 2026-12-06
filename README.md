Workflow: Maintainers replay bug reports by hand to decide which issues a merged pull request fixes.<br>
Input: A merged PR or a bug report with two commits, plus a local clone and a repository profile.<br>
Action: A Superlinked SIE reranker helps select reports and tests. You approve the plan. The agent runs the checks in isolated containers and writes up the evidence.<br>
Proof: The test replay verified all 4 real fixes tried. When run on 4 control attempts covering 3 distinct tests, it gave 0 false verifications while a plain red-to-green check gave 2.

# Regression Replay

**The fix merged. Which issues can you close?**

When a pull request merges, a maintainer has to decide which bug reports it fixed. That usually means reading each
related report, rebuilding its example and running it on the old and new versions by hand. Reports filed after the
merge, or reports that never link the PR, are easy to miss.

Regression Replay does this work from one merged PR. It finds related reports with Superlinked SIE, turns the examples
it can run into small experiments and replays them in isolated containers on the versions people used. A person
approves the exact plan before anything runs. For each report, the maintainer gets a recommendation, the evidence and
a draft reply. Regression Replay never posts, closes or reopens anything.

## Links

| What | Link |
| --- | --- |
| **Demo video** | Recording and upload pending |
| **Deployed dashboard** | [Open Regression Replay](https://diyaavirmani.github.io/regression-replay/) |
| Closure Audit | [Click #3030](https://diyaavirmani.github.io/regression-replay/#audit/click) · [Issue #3085](https://diyaavirmani.github.io/regression-replay/#audit/click/3085) |
| Dashboard investigations | [Click #3030](https://diyaavirmani.github.io/regression-replay/#investigations/click) · [Kestra #231](https://diyaavirmani.github.io/regression-replay/#investigations/kestra) · [Humanize #479](https://diyaavirmani.github.io/regression-replay/#investigations/humanize) |
| Recorded reports | [Click #3030](evidence/v2/click-3030/after_merge/report.md) · [Kestra #231](evidence/kestra-231-blind-sie-20261204T111441Z-096b44/report.md) · [Humanize #479](evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.md) |
| Setup and reproduction | [Quick start](#quick-start) · [Reproduction guide](docs/reproduce.md) · [Demo script](docs/demo.md) |
| SIE models and usage | [Superlinked SIE Integration](#superlinked-sie-integration) · [SIE details](docs/sie-integration.md) · [Request ledger](evidence/v2/sie-budget.ledger.jsonl) |
| Evaluation results | [Results](#results) · [Details and screenshots](docs/results.md) · [With and without SIE](docs/results.md#with-and-without-sie) · [Verifier comparison](benchmarks/results/verifier_comparison.md) |
| Architecture | [How it works](#how-it-works) · [Architecture](#architecture) |
| Safety | [Approval and blocked actions](#safety-and-approval) |
| Deployment source | [Site builder](site/build.py) · [GitHub Pages workflow](.github/workflows/pages.yml) |

The deployed dashboard is an interactive walkthrough of recorded runs. It opens in your browser without installation, login or an API key.

## Closure Audit: Click #3030

[PR #3030](https://github.com/pallets/click/pull/3030) changed how Click handles `default` and `flag_value`. From a
GitHub snapshot retrieved on 2026-12-05, Regression Replay discovered 21 related reports and selected 9. Six ran with
valid evidence (3 with complete coverage, 3 partial). The other 3 (#3028, #3084, #1992) had no runnable experiment.
Each experiment ran twice on 10 Click versions and commits.

| Recommendation | Reports |
| --- | --- |
| Evidence supports closure for the tested scenario | #3024, #3050, #3025 |
| Clarify intended behaviour | #3054 |
| Review the closure decision | #3085 |
| Add a regression test for an uncovered scenario | #2012, #3028, #3084 |
| Request additional reproduction information | #1992 |

All 9 reports were already closed in the recorded snapshot. The audit shows where the evidence supports that decision
and where it suggests a second look.

- **One setting apart.** On Click 8.2.2, [#3050](https://github.com/pallets/click/issues/3050) and
  [#3054](https://github.com/pallets/click/issues/3054) both got the string `'False'` for an option left out. After
  the fix, #3050 gets `None`. #3054 set `default=False` explicitly and still gets `'False'`, and its discussion
  disagrees about the intended behaviour, so the agent asks the maintainer.
- **Found only through SIE.** Nothing links [#3085](https://github.com/pallets/click/issues/3085) to the PR. Its own
  scenario did not reproduce: the versions the reporter called bad (8.3.0) and good (8.2.1) behaved the same. A
  control, passing `--name` without a value, changed at the PR: `'Flag'` before, exit 2 with
  `Error: Option '--name' requires an argument.` after. The agent asks a maintainer to review the closure decision.

From the regenerated [draft reply for #3050](evidence/v2/click-3030/after_merge/regenerated/drafts/issue-3050.md),
which, like every draft, is a local file and never posted:

> We reproduced the reported behaviour on Click 8.2.2, where omitting `--a-flag-with-value` returned the string
> `'False'`. After PR #3030, the same configuration returned `None`, and so did Click 8.3.0 and Click 8.3.1. The
> evidence supports closure for this specific scenario.

Figures come from the regenerated [coverage](evidence/v2/click-3030/after_merge/regenerated/coverage.json) and
[recommendations](evidence/v2/click-3030/after_merge/regenerated/recommendations.json), recomputed from the recorded
run with the current rules. #3050, #3054 and #3085 were filed after the merge; `--perspective at_merge` limits a run
to what maintainers knew then.

[Open the Closure Audit](https://diyaavirmani.github.io/regression-replay/#audit/click) ·
[#3085 in the audit](https://diyaavirmani.github.io/regression-replay/#audit/click/3085) ·
[Original report](evidence/v2/click-3030/after_merge/report.md)

## Quick start

None of these steps needs Docker or an SIE API key.

**Browse the saved reports** with Git and Python 3.11 or later:

```bash
git clone https://github.com/diyaavirmani/regression-replay.git
cd regression-replay
python -m http.server 8000 --bind 127.0.0.1
```

Open [the evidence overview](http://localhost:8000/evidence/) or jump to the [Click report](http://localhost:8000/evidence/v2/click-3030/after_merge/report.html).
Serve from the repository root so the links to screenshots, reports and logs work. Press `Ctrl+C` to stop the server.

**Rebuild the Click plan offline.** The install and the Click clone need internet access once. The investigation
reads saved GitHub snapshots and recorded SIE responses.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
git clone https://github.com/pallets/click.git ../workspaces/click

rr investigate https://github.com/pallets/click/pull/3030 \
  --repo ../workspaces/click --profile profiles/pallets-click/profile.toml \
  --out runs/click-3030 --versions 8.2.1,8.2.2,8.3.0,8.3.1 \
  --sie recorded --sie-store evidence/v2/click-3030/sie \
  --snapshots evidence/v2/click-3030/github --offline
```

Look for **21 related issues, 9 investigated, 17 experiments and 0 live requests**.
The command stops at the approval step. Compare `runs/click-3030/plan.json` with the [original plan](evidence/v2/click-3030/after_merge/plan.json).

SIE modes: `--sie recorded` (the default) replays saved responses, sends nothing and stops if a discovery recording is
missing. `--sie off` uses BM25 keyword ranking and rule-based fallbacks; on Click it relates 18 reports and plans 14 experiments.
`--sie plan` estimates requests and credits without sending anything. `--sie live` sends requests within a budget a
person approved, and needs `SIE_API_KEY`.

**Run the tests** with `python -m pytest -q`. They run offline without Docker or SIE credentials.

To run the experiments in Docker, use live SIE, replay one existing test or recompute the evaluation, follow the
[reproduction guide](docs/reproduce.md).

## Superlinked SIE Integration

SIE helps the agent find related reports and choose what to test. It never decides an outcome. The agent runs the
code and checks its actual output before it recommends anything.

| Model on Superlinked SIE | Where it is called | What it changes |
| --- | --- | --- |
| `Qwen/Qwen3-Reranker-4B` | `/v1/score` · [issue ranking](src/regression_replay/investigate/discovery.py) `rank()` · [test matching](src/regression_replay/investigate/workflow.py) `_match_tests()` · [test ranking](src/regression_replay/ranking.py) `sie()` | **Core model.** Scores the PR against each shortlisted issue; an unlinked issue scoring at least 0.50 becomes a related report. Also ranks existing regression tests against a bug report; the top test is tried first. |
| `Qwen/Qwen3-Embedding-4B` | `/v1/encode` · [issue discovery](src/regression_replay/investigate/discovery.py) `rank()` | Shortlists the 15 candidate issues closest in meaning to the PR for the reranker. |
| `fastino/gliner2-large-v1` | `/v1/extract` · [field extraction](src/regression_replay/investigate/workflow.py) `_sie_fields()` | Suggests the trigger, component, symptoms, expected result and versions; only text traceable to the report is kept. **Off by default** (`--sie-experimental`). |
| `fastino/GLiNER2.5-Decide` | `/v1/extract` · [comment classification](src/regression_replay/investigate/workflow.py) `_sie_stances()` | Checks whether a maintainer disputes the expected result, which can only add a question. **Off by default** (`--sie-experimental`). |

We measured what SIE changed by rerunning the three recorded investigations offline, with and without SIE.

**What improved.** On Click #3030, the SIE arm related 21 reports and the keyword (BM25) arm 18. Four reports with no
link from the PR were found only with SIE: #3069, #3071, #3084 and #3085. #3085 is the report whose control caught the
behaviour change above. The SIE arm planned 17 experiments against 14; the extra 3 are #3085's.

**What did not.**

- Click: both arms selected all 4 labelled targets.
- Humanize #479: the SIE arm missed labelled target [#534](https://github.com/python-humanize/humanize/issues/534),
  which BM25 selected (1 of 2 targets against 2 of 2).
- Kestra #231: both arms found the target. SIE matched 0 of 2 labelled scenarios to the right PR test; BM25 matched 2 of 2.
- Test ranking: on 5 queries, SIE and BM25 chose the same first test every time.
- The GLiNER stages changed no selection, experiment or plan digest in any of the 3 cases. They stay experimental and
  off by default, which saves 35 calls, about 185 estimated credits.

These are 3 development cases, not holdouts. The without-SIE arm was never executed, so no executed outcome is
compared, and more planned experiments is not more accuracy. [Full comparison](docs/results.md#with-and-without-sie)

**Failures are explicit.** A failed SIE discovery call stops the PR investigation (V2) unless you pass
`--allow-sie-fallback` (a labelled BM25 fallback). In the test replay (V1), a failed ranking ends the run `UNVERIFIED`. Every call is logged with its model, latency, tokens and
credits. [How the reranker picks a test](docs/sie-reranker.md) ·
[Cold starts, rate limits and failures](docs/sie-reliability.md) · [Request formats, modes and costs](docs/sie-integration.md)

## How it works

The PR investigation (V2) has six steps.

1. **Read the PR.** Collect the diff, linked issues, comments and release tags. Choose what was known at merge time or include reports that arrived later.
2. **Find related reports.** Follow direct links and use SIE to find similar descriptions. Keep the source of each claim so a reviewer can check it.
3. **Turn each report into a check.** Extract the input, expected result and affected versions. Add a control that changes one detail, such as whether a flag has a default.
4. **Review the plan.** A person approves the exact commits, tests, container image and limits. Changing the plan requires fresh approval.
5. **Replay and compare.** Run each version in a fresh container. Check the result, the code that actually ran and whether repeated runs agree.
6. **Give the maintainer a next step.** Show which scenarios the fix covers, which still need checking and which need a clearer definition. Save the report and draft replies locally.

The same sandbox, approval policy and SIE client run the test replay (V1). Given a bug report and two commits, it
ranks the existing regression tests, runs the chosen test twice on each commit and returns `VERIFIED` only if the test
fails for the reported reason before the fix and passes after it.
[Investigation guide](docs/v2.md) · [Verification rules](docs/verification.md)

## Results

These are small counts on real cases, not benchmark rates. Per-case notes, the development history and screenshots
are in [docs/results.md](docs/results.md).

### Issue investigations · V2

| Project | Labelled reports found with SIE | Without SIE | Recommendations matching the labels |
| --- | --- | --- | --- |
| [Click #3030](https://github.com/pallets/click/pull/3030) | 4 of 4 | 4 of 4 | 4 of 4 |
| [Humanize #479](https://github.com/python-humanize/humanize/pull/479) | 1 of 2 | 2 of 2 | 1 of 2 |
| [Kestra MongoDB #231](https://github.com/kestra-io/plugin-mongodb/pull/231) | 1 of 1 | 1 of 1 | No labelled actions. V2 did not execute Java tests. |

The [labels](benchmarks/v2/labels.json) were written before live scoring. These are **development cases**: the same
discussions informed the selection and extraction rules, and three Click outcome rules were added after the first
executed run ([what changed during development](docs/results.md#what-changed-during-development)). The labelled
recommendations stayed the same. The [V2 ledger](evidence/v2/sie-budget.ledger.jsonl) lists 88 live SIE requests. The
84 recorded responses reported 880 credits in total, and 3 recordings had no credit figure.

### Existing regression tests · V1

Each replay put the same test on both commits. A verified run had to fail for the reported reason before the fix and pass afterwards.

| Check | Regression Replay | Plain fail-to-pass check |
| --- | --- | --- |
| False verifications on 4 control attempts | **0** | 2 |
| False verifications on 3 distinct control tests | **0** | 1 |
| Distinct acceptable tests verified | **4 of 4** | 4 of 4 |

Both false verifications came from the **same Kestra test** selected twice, once by BM25 and once by SIE. On
[Kestra #231](https://github.com/kestra-io/plugin-mongodb/pull/231) it failed before the fix and passed after it, but
its failure concerned a `null` **next to** a JSON wrapper, not **inside** one as reported. Regression Replay returned
`UNVERIFIED`. This small comparison shows one specific failure mode. [Evaluation method](docs/evaluation.md) · [Run records](evidence)

<details>
<summary>All 11 attempts, ranking results, costs and timing</summary>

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

- GitHub access is read-only. Drafts stay on disk; nothing is posted, closed or relabelled.
- A person approves the exact plan: commits, experiments, rendered test file, container image and limits. The approval
  is bound to the plan's digest, so any change needs a fresh approval.
- Experiments are typed templates with validated literal values. Text from issues, comments and models is never executed.
- Each version runs in a fresh container with no network, all capabilities dropped and no Docker socket. Pushes,
  production edits and arbitrary shell commands are blocked. The [audit log](evidence/v2/click-3030/after_merge/audit.jsonl) records decisions.

```bash
rr demo-blocked --runs-dir runs/demo
```

The [recorded demo](evidence/blocked-push-20261204T104424Z-1e1696/blocked.json) denied all four requests and launched zero workers,
even with approval for the attempted push. [View the safety report](docs/img/report-blocked.png)

## Limitations

- **Three profiles only:** Click, Humanize and the Kestra MongoDB plugin. Another repository needs a hand-written profile.
- **Safe templates express only some configurations:** one `click.option` with literal arguments, or one call to a
  public Python function. Shared destinations, callbacks, prompts, custom types and non-literal values become
  `NOT_EXECUTED`. On Click, 18 of 26 extracted scenarios did not run, 13 of them for this reason.
- **Java tests run only through V1.** V2 matches Kestra reports to the PR's tests but does not run them. V1 supports
  Gradle with JUnit 5 and pytest, and needs an existing regression test.
- **Small labelled samples:** three V2 development cases, and five V1 ranking queries over four fixes. The rules were
  developed on these cases. The without-SIE arm was never executed.
- **Recorded snapshots, not live issue status.** Issue states come from the snapshot (2026-12-05 for Click).
- **Drafts are never posted.** A maintainer decides what to post or close.
- **GLiNER stages are experimental** and off by default.
- **Extraction misses some invocations.** Shell transcripts such as `$ hello --name` are not read yet, which is why
  #3085's own scenario used the wrong invocation.
- **Two repeats per version** miss some flakiness. Intermittent handling has synthetic test coverage only.

[V2 known limits](docs/v2.md#known-limits) · [V1 limitations](docs/limitations.md)

## Architecture

The command-line tool has two entry points. A maintainer can investigate a whole PR (`rr investigate`) or check one
existing regression test (`rr plan`).

```mermaid
flowchart TD
    PR["Merged pull request"] --> Issues["Find related issues with SIE"]
    Claim["Bug report and two commits"] --> Tests["Rank existing tests"]
    Issues --> Cases["Build scenarios and controls"]
    Cases --> Plan{"Approve the exact plan?"}
    Tests --> Plan
    Plan -->|No| Stop["Stop and log the decision"]
    Plan -->|Yes| Run["Replay in isolated containers"]
    Run --> Verify["Check observed results"]
    Verify -->|Investigation| Advice["Issue recommendations and drafts"]
    Verify -->|Test replay| Verdict["Test verdict and failure evidence"]
    classDef model fill:#deebff,stroke:#5676aa,color:#173b73
    classDef check fill:#d6f3e7,stroke:#338162,color:#144f3b
    classDef human fill:#fff1cc,stroke:#b77b18,color:#704400
    class Issues,Tests model
    class Advice,Verdict check
    class Plan human
```

- **Design:** [Code map](docs/code-map.md) · [Investigation guide (V2)](docs/v2.md) · [Test replay architecture (V1)](docs/architecture.md) · [Verification rules](docs/verification.md)
- **SIE:** [Integration](docs/sie-integration.md) · [Reranker use](docs/sie-reranker.md) · [Reliability](docs/sie-reliability.md)
- **Evidence:** [Results in detail](docs/results.md) · [Evaluation method](docs/evaluation.md) · [V1 limitations](docs/limitations.md)
- **Running it:** [Reproduction guide](docs/reproduce.md) · [Demo script](docs/demo.md)

## Upstream projects

The upstream fixes, tests and excerpts belong to their authors. See [Pallets Click](https://github.com/pallets/click) (BSD-3-Clause),
[Python Humanize](https://github.com/python-humanize/humanize) (MIT) and
[Kestra MongoDB](https://github.com/kestra-io/plugin-mongodb) (Apache-2.0).
The evidence includes test excerpts, diffs, logs and JUnit XML. The [MongoDB test fixture](profiles/kestra-plugin-mongodb/MongoDbContainer.java) is adapted from upstream.

## License and permission

Built for **Superlinked × Geek Room Infer-a-Thon 2026 · Track 2, Agentic Engineering**.

Released under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example.
