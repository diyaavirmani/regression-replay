# Regression Replay 
<br>

<strong><ins>Workflow</ins></strong>: Maintainers replay bug reports by hand to decide which issues a merged pull request fixes.<br>
<br>
<strong><ins>Input</ins></strong>: A merged PR or a bug report with two commits, plus a local clone and a repository profile.<br>
<br>
<strong><ins>Action</ins></strong>: A Superlinked SIE reranker helps select reports and tests. You approve the plan. The agent runs the checks in isolated containers and writes up the evidence.<br>
<br>
<strong><ins>Proof</ins></strong>: The test replay verified all 4 real fixes tried. When run on 4 control attempts covering 3 distinct tests, it gave 0 false verifications while a plain red-to-green check gave 2.


**The tests passed. Would they have caught the bug the user reported?**

In [Kestra #231](https://github.com/kestra-io/plugin-mongodb/pull/231), a test failed twice before the fix and passed twice afterwards. It checked a `null` **next to** a JSON wrapper. The user reported a `null` **inside** it. Regression Replay flagged the mismatch.

Give Regression Replay a merged pull request (PR) and a local copy of the project.

1. It finds related bug reports, including ones that never mention the PR.
2. It turns supported examples into tests and asks you to approve the plan.
3. It runs the same checks before and after the fix and compares the output.
4. It shows which issues can stay closed, which need another test and what to ask the reporter.

You get the evidence and an editable reply for each reviewed report. You decide what to post on GitHub.

## Links

| What | Link |
|---|---|
| **Demo video** | Video link pending |
| **Deployed dashboard** | [Open Regression Replay](https://diyaavirmani.github.io/regression-replay/) |
| Dashboard pages | [Overview](https://diyaavirmani.github.io/regression-replay/#overview), [Bug reports](https://diyaavirmani.github.io/regression-replay/#reports), [Test replays](https://diyaavirmani.github.io/regression-replay/#replays), [Benchmarks](https://diyaavirmani.github.io/regression-replay/#metrics), [How it works](https://diyaavirmani.github.io/regression-replay/#guide), [Run locally](https://diyaavirmani.github.io/regression-replay/#setup) |
| Dashboard screenshots | [Fix overview](#closure-audit-click-3030), [Issue review and draft reply](#issue-review-and-draft-reply), [Test replays](#test-replays) |
| Closure audit | [Click #3030](https://diyaavirmani.github.io/regression-replay/#audit/click), [Review #3085](https://diyaavirmani.github.io/regression-replay/#audit/click/3085) |
| Full investigations | [Click](https://diyaavirmani.github.io/regression-replay/#investigations/click), [Kestra](https://diyaavirmani.github.io/regression-replay/#investigations/kestra), [Humanize](https://diyaavirmani.github.io/regression-replay/#investigations/humanize) |
| Recorded reports | [Click #3030](evidence/v2/click-3030/after_merge/report.md), [Kestra #231](evidence/kestra-231-blind-sie-20261204T111441Z-096b44/report.md), [Humanize #479](evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.md) |
| Demo script | [Three cases and a blocked action](docs/demo.md) |
| Setup and tests | [Quick start](#quick-start), [Reproduce the runs](docs/reproduce.md), [Tests](#tests) |
| Superlinked SIE | [Models and code](#superlinked-sie-integration), [Request log](evidence/v2/sie-budget.ledger.jsonl), [Usage and costs](https://diyaavirmani.github.io/regression-replay/#sie) |
| Evaluation | [Results](#results), [With and without SIE](docs/results.md#with-and-without-sie), [Verification comparison](benchmarks/results/verifier_comparison.md) |
| Safety | [Approval rules](#safety-and-approval), [Blocked actions](evidence/blocked-push-20261204T104424Z-1e1696/blocked.json) |
| Architecture and deployment | [Architecture](#architecture), [Code map](docs/code-map.md), [Site builder](site/build.py), [GitHub Pages workflow](.github/workflows/pages.yml) |

The public dashboard uses recorded runs. Anyone can explore the evidence and export a CSV without signing in, installing software or using SIE credits.

## Closure Audit (Click #3030)

[Click PR #3030](https://github.com/pallets/click/pull/3030) changed what happens when a command-line option is left out. Regression Replay found **21 related reports** and reviewed **9**. All nine were already closed in the December 5, 2026 snapshot.

[![Click overview with 21 related reports, 9 reviewed, 6 tested and 3 fixed in tests](docs/img/fix-overview.png)](https://diyaavirmani.github.io/regression-replay/#overview)

*Select a number or a chart segment to see the reports behind it.*

| Outcome | Reports | What it means |
|---|---:|---|
| [Fixed in tests](https://diyaavirmani.github.io/regression-replay/#reports/fixed) | 3 | The reported problem disappeared in the tested configuration. |
| [Inconclusive](https://diyaavirmani.github.io/regression-replay/#reports/unclear) | 3 | A check ran, but the maintainer still needs more evidence or a decision on expected behavior. |
| [No test ran](https://diyaavirmani.github.io/regression-replay/#reports/none) | 3 | The agent needs a more specific example or a test it can safely run. |

### Issue review and draft reply

Open the [dashboard](https://diyaavirmani.github.io/regression-replay/#overview), select **Review issue #3085**, then open **Draft reply**.

The original replay left out `--name` and got the same result on every version. A second check supplied `--name` **without a value**. Before the merge, Click returned `'Flag'`. Afterwards it stopped with `Error: Option '--name' requires an argument.` The draft asks whether that change was intentional.

| Review the evidence | Edit the reply |
|---|---|
| ![Issue 3085 showing the change from command accepted to value required](docs/img/check-3085.png) | ![Local draft asking the maintainer to confirm the new behavior](docs/img/draft-3085.png) |

Edits stay in the browser tab until you refresh. [Inspect the recorded checks](https://diyaavirmani.github.io/regression-replay/#audit/click/3085) or [read the saved draft](evidence/v2/click-3030/after_merge/regenerated/drafts/issue-3085.md).

<details>
<summary>Why two similar reports got different recommendations</summary>

On Click 8.2.2, both reports returned the text `'False'` when the user left out an option. One setting changed the outcome.

| Report | Configuration | After the fix | Recommendation |
|---|---|---|---|
| [#3050](https://github.com/pallets/click/issues/3050) | No explicit default | `None` | Keep closed for this case. |
| [#3054](https://github.com/pallets/click/issues/3054) | Explicit `default=False` | Still `'False'` | Ask which result is intended. |

The agent ran 17 experiments twice on each of 10 versions and commits. Three reports had complete coverage and three had partial coverage. [Coverage](evidence/v2/click-3030/after_merge/regenerated/coverage.json) · [Recommendations](evidence/v2/click-3030/after_merge/regenerated/recommendations.json)

</details>

## Quick start

To browse the saved reports locally, use Git and Python 3.11 or newer.

```bash
git clone https://github.com/diyaavirmani/regression-replay.git
cd regression-replay
python -m http.server 8000 --bind 127.0.0.1
```

Open [the evidence index](http://localhost:8000/evidence/) or [the Click report](http://localhost:8000/evidence/v2/click-3030/after_merge/report.html). Press `Ctrl+C` to stop the server.

<details>
<summary>Rebuild the Click plan offline with no Docker or SIE key</summary>

From the repository root in a macOS or Linux shell, run the following commands. The install and initial clone need internet access. The investigation then uses saved GitHub snapshots and recorded SIE responses.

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

Expect **21 related issues, 9 reviewed, 17 experiments planned and 0 live requests**. The command stops for approval. Compare the versions and experiments in `runs/click-3030/plan.json` with the [recorded plan](evidence/v2/click-3030/after_merge/plan.json).

</details>

[Run the approved experiments in Docker](docs/reproduce.md) · [Configure live SIE](docs/sie-integration.md) · [Inspect an existing test](docs/verification.md)

## Superlinked SIE Integration

Superlinked Inference Engine (SIE) helps decide **what to check**. The agent uses observed failures and outputs to decide **what the fix proves**.

| Model | Where it runs | Job |
|---|---|---|
| `Qwen/Qwen3-Reranker-4B` | `/v1/score` · [Issue ranking](src/regression_replay/investigate/discovery.py), [test matching](src/regression_replay/investigate/workflow.py), [test ranking](src/regression_replay/ranking.py) | Scores shortlisted reports against the PR and picks which existing test to try first. |
| `Qwen/Qwen3-Embedding-4B` | `/v1/encode` · [Issue discovery](src/regression_replay/investigate/discovery.py) | Adds the 15 closest reports by meaning to the shortlist. |
| `fastino/gliner2-large-v1` | `/v1/extract` · [Field extraction](src/regression_replay/investigate/workflow.py) | Suggests inputs, symptoms and versions from the report. Off by default. |
| `fastino/GLiNER2.5-Decide` | `/v1/extract` · [Comment classification](src/regression_replay/investigate/workflow.py) | Flags disagreement about expected behavior for human review. Off by default. |

On Click, SIE found **21 related reports** and keyword search (BM25) found **18**. They shared 17. SIE alone surfaced four, including [#3085](https://github.com/pallets/click/issues/3085). BM25 alone surfaced one. Both found all four labelled targets.

<details>
<summary>Trade-offs, costs and operating modes</summary>

- On Humanize, SIE missed [#534](https://github.com/python-humanize/humanize/issues/534). On Kestra it matched 0 of 2 labelled scenarios to the right PR test. BM25 matched both.
- On five test-ranking queries, SIE and BM25 picked the same first test every time. The five SIE rankings took 1.4–2.2 seconds each and cost 567 credits in total.
- The two experimental stages left all three plans unchanged. Keeping them off saved 35 calls, an estimated 185 credits. Enable them with `--sie-experimental`.
- The default `--sie recorded` reuses saved responses. Use `--sie off` for keyword search, `--sie plan` for a cost estimate or `--sie live` with an approved budget and `SIE_API_KEY`.
- Missing discovery responses stop the investigation unless you opt into a labelled fallback with `--allow-sie-fallback`. A failed SIE ranking in test replay returns `UNVERIFIED`.

[Model calls and costs](docs/sie-integration.md) · [Reranker](docs/sie-reranker.md) · [Timeouts and retries](docs/sie-reliability.md)

</details>

## How it works

| If you have… | Start with | What you get |
|---|---|---|
| A merged PR and several bug reports | [`rr investigate`](docs/v2.md) | A plan of experiments, then a recommendation and draft reply per reviewed issue. |
| A bug report, two commits and an existing test | [`rr plan`](docs/architecture.md) | A ranked list of tests, then a verdict explaining whether the selected test proves the fix. |

Both paths pause for approval. The agent runs each check twice per version in fresh containers and saves the output, logs and decisions.

### Test replays

Open [Test replays](https://diyaavirmani.github.io/regression-replay/#replays) and expand **Test and recorded runs** to inspect the two failures and two passes for each case.

[![Kestra is unverified because the test failed for a different reason. Humanize is verified because the reported crash was reproduced.](docs/img/test-replays.png)](https://diyaavirmani.github.io/regression-replay/#replays)

- **[Kestra #231](evidence/kestra-231-blind-sie-20261204T111441Z-096b44/report.md) · UNVERIFIED.** SIE selected the test for a neighboring `null`. It left the reported case unproven.
- **[Humanize #479](evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.md) · VERIFIED.** Formatting December 31, 9999 raised the reported `OverflowError` before the fix. The same input worked afterwards.

## Results

Across 11 attempts, Regression Replay verified all four real fixes tested. A simple fail-to-pass rule would also have accepted the same misleading Kestra test twice, once when selected by SIE and once by BM25.

| Measure | Regression Replay | Simple fail-to-pass rule |
|---|---:|---:|
| Distinct valid tests verified | 4 of 4 | 4 of 4 |
| False verifications across control attempts | **0 of 4** | 2 of 4 |
| Distinct control tests incorrectly accepted | **0 of 3** | 1 of 3 |

These figures cover existing tests. The Click dashboard counts **bug reports** separately. [Explore benchmarks](https://diyaavirmani.github.io/regression-replay/#metrics) · [Evaluation method](docs/evaluation.md) · [Case-by-case results](docs/results.md)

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

- You approve the exact commits, tests, container image and limits. Changing the plan requires fresh approval.
- Each container runs without network access or the host Docker socket. The agent can add test files to a temporary checkout. It treats issue text as data.
- GitHub access is read-only. The agent saves drafts locally and logs its decisions in an [audit trail](evidence/v2/click-3030/after_merge/audit.jsonl).

Run `rr demo-blocked --runs-dir runs/demo` after installing the CLI to check the policy. The [recorded run](evidence/blocked-push-20261204T104424Z-1e1696/blocked.json) blocked a branch push, a force push, a production edit and access to the Docker socket. **Zero workers launched.**

## Limitations

- The included profiles cover Click, Humanize and the Kestra MongoDB plugin. Other repositories need a [profile](profiles).
- PR investigations run supported Python examples. They can match Java tests, but only the existing-test workflow runs them. On Click, 18 of 26 extracted scenarios could not run. A report may contain several scenarios.
- The three PR investigations helped shape the rules. The comparison without SIE covered discovery and planning only. Those plans were never executed.
- Issue status reflects the recorded snapshot. Two runs per version can miss intermittent failures.

[Investigation limits](docs/v2.md#known-limits) · [Test replay limits](docs/limitations.md)

## Architecture

```mermaid
flowchart TD
    PR["Merged PR"] --> Find["Find related reports with SIE"]
    Bug["Bug report and two commits"] --> Rank["Rank existing tests"]
    Find --> Plan["Build experiments and controls"]
    Plan --> Gate{"Plan approved?"}
    Rank --> Gate
    Gate -->|No| Stop["Stop before execution"]
    Gate -->|Yes| Run["Replay in isolated containers"]
    Run --> Check["Compare outputs and failure reasons"]
    Check --> Issues["Recommendations and drafts"]
    Check --> Verdict["Test verdict and logs"]
```

| Component | Code |
|---|---|
| GitHub snapshots and discovery | [GitHub reader](src/regression_replay/investigate/github.py), [Issue ranking](src/regression_replay/investigate/discovery.py) |
| Experiment builder | [Extraction](src/regression_replay/investigate/extract.py), [Test templates](src/regression_replay/investigate/templates.py) |
| Approval and execution | [Policy](src/regression_replay/policy.py), [Sandbox](src/regression_replay/sandbox.py), [Runner](src/regression_replay/investigate/execute.py) |
| Decisions | [Issue outcomes](src/regression_replay/investigate/outcomes.py), [Test verifier](src/regression_replay/verify.py) |

## Tests

From the repository root with your virtual environment active, run the offline suite and validate the dashboard build.

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check .
python site/build.py --out _site --check
```

## Upstream projects

The upstream fixes, tests and excerpts belong to their authors. See [Pallets Click](https://github.com/pallets/click) (BSD-3-Clause),
[Python Humanize](https://github.com/python-humanize/humanize) (MIT) and
[Kestra MongoDB](https://github.com/kestra-io/plugin-mongodb) (Apache-2.0).
The evidence includes test excerpts, diffs, logs and JUnit XML. The [MongoDB test fixture](profiles/kestra-plugin-mongodb/MongoDbContainer.java) is adapted from upstream.

## License and permission

Built for **Superlinked × Geek Room Infer-a-Thon 2026 · Track 2, Agentic Engineering**.

Released under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example.
