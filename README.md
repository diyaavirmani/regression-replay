Workflow: Maintainers replay bug reports by hand to decide which issues a merged pull request fixes.<br>
Input: A merged PR or a bug report with two commits, plus a local clone and a repository profile.<br>
Action: A Superlinked SIE reranker helps select reports and tests. You approve the plan. The agent runs the checks in isolated containers and writes up the evidence.<br>
Proof: The test replay verified all 4 real fixes tried. When run on 4 control attempts covering 3 distinct tests, it gave 0 false verifications while a plain red-to-green check gave 2.

# Regression Replay

**The fix merged. Which issues can you close?**

Give Regression Replay a merged pull request. It finds related GitHub issues, replays the examples it can run
on the versions people used, and drafts a reply for each issue. You decide what to post or close.

## Links

| What | Link |
| --- | --- |
| **Demo video** | Recording and upload pending |
| **Deployed dashboard** | [Open Regression Replay](https://diyaavirmani.github.io/regression-replay/) |
| Dashboard investigations | [Click #3030](https://diyaavirmani.github.io/regression-replay/#investigations/click) · [Kestra #231](https://diyaavirmani.github.io/regression-replay/#investigations/kestra) · [Humanize #479](https://diyaavirmani.github.io/regression-replay/#investigations/humanize) |
| Recorded reports | [Click #3030](evidence/v2/click-3030/after_merge/report.md) · [Kestra #231](evidence/kestra-231-blind-sie-20261204T111441Z-096b44/report.md) · [Humanize #479](evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.md) |
| Screenshots | [Real runs](#real-runs) |
| Demo script | [docs/demo.md](docs/demo.md) |
| Setup and reproduction | [Quick start](#quick-start) · [Rebuild the Click investigation](#rebuild-the-click-plan) |
| SIE models and usage | [Superlinked SIE Integration](#superlinked-sie-integration) · [Request ledger](evidence/v2/sie-budget.ledger.jsonl) |
| Evaluation results | [Results](#results) · [With and without SIE](benchmarks/v2/results.json) · [Verifier comparison](benchmarks/results/verifier_comparison.md) |
| Architecture | [How it works](#how-it-works) · [Architecture](#architecture) |
| Deployment source | [Site builder](site/build.py) · [GitHub Pages workflow](.github/workflows/pages.yml) |
| Safety | [Approval and blocked actions](#safety) |

The deployed dashboard is an interactive walkthrough of recorded runs. It opens in your browser without installation, login or an API key.

## A real investigation

Two Click users left a command-line option out. In version 8.2.2, both got the text `'False'`.
One had set `default=False` explicitly. That one setting changed what happened after [PR #3030](https://github.com/pallets/click/pull/3030).

| Report | Before the fix | After the fix | What the maintainer gets |
| --- | --- | --- | --- |
| [#3050](https://github.com/pallets/click/issues/3050) · no explicit default | `'False'` | `None` | [Evidence supporting closure](evidence/v2/click-3030/after_merge/drafts/issue-3050.md) for this scenario |
| [#3054](https://github.com/pallets/click/issues/3054) · `default=False` | `'False'` | `'False'` | [A question for the maintainer](evidence/v2/click-3030/after_merge/drafts/issue-3054.md) about the intended behaviour |

Regression Replay found a third case through Superlinked SIE. In [#3085](https://github.com/pallets/click/issues/3085),
a user **supplied** `--name` but left out its value. Before the merge, Click returned `'Flag'`. After the merge,
it exited with an error. The agent [flagged the change for review](evidence/v2/click-3030/after_merge/drafts/issue-3085.md).

All three reports were filed after the merge. Use `--perspective at_merge` to limit the investigation to what maintainers knew at the time.

## Superlinked SIE Integration

SIE helps the agent find reports and choose what to test. The agent checks the actual output of the code before it recommends closing anything.

| Model on Superlinked SIE | What it does | Where it runs |
| --- | --- | --- |
| `Qwen/Qwen3-Reranker-4B` | **Core model.** Ranks existing regression tests against the reported problem, and related issues against the PR. | [Test ranking](src/regression_replay/ranking.py) · [Issue ranking](src/regression_replay/investigate/discovery.py) · `/v1/score` |
| `Qwen/Qwen3-Embedding-4B` | Compares the PR with candidate issues and shortlists up to 15 by meaning. | [Issue discovery](src/regression_replay/investigate/discovery.py) · `/v1/encode` |
| `fastino/gliner2-large-v1` | Suggests the trigger, component, symptoms, expected result and versions. The agent keeps only text it can trace to the report. **Off by default**; `--sie-experimental` turns it on. | [Field extraction](src/regression_replay/investigate/workflow.py) · `/v1/extract` |
| `fastino/GLiNER2.5-Decide` | Checks whether a maintainer disputes the expected result. A dispute can add a question. **Off by default**; `--sie-experimental` turns it on. | [Comment classification](src/regression_replay/investigate/workflow.py) · `/v1/extract` |

**Where SIE helped.** On Click, both searches found all four labelled issues. SIE also surfaced four unlinked
reports that the keyword search missed, including #3085. The first experiment left out the option entirely and
missed the symptom. A second check passed `--name` without a value and caught the change at the merge.

**Where it missed.** On Humanize, SIE filtered out an unrelated report but also missed [#534](https://github.com/python-humanize/humanize/issues/534).
On the five original test-ranking queries, SIE and BM25 picked the same first test every time.
[See the full comparison](#results).

**Why two models are off by default.** We replayed all three investigations from the recordings with and without
GLiNER2 extraction and GLiNER2.5-Decide classification. Both versions chose the same issues, planned the same
experiments and produced the same plan digests. Without them the agent makes 35 fewer calls, about 185 estimated
credits ([`experimental_stages_ablation`](benchmarks/v2/results.json)). The published runs used both models. We
considered `Qwen/Qwen3Guard-Gen-4B` and left it out, because the agent never executes model output or follows it as
an instruction.

### How the reranker picks a test

- **Input.** One `POST /v1/score/Qwen/Qwen3-Reranker-4B` request per bug report. The query is the public report
  only: title, symptom, expected result, trigger and component (`Claim.query_text()`). It never names a test. The
  items are every test discovered for the changed code (123 for Kestra #231, 94 for #208), each described by its
  name, parameters, symbols, setup and assertions (`Candidate.rank_text()`).
- **Output.** One relevance score per test, matched back by ID. If a test is missing, repeated or scored with a
  non-finite number, the agent rejects the whole ranking (`validate_scores`).
- **Decision.** The top test becomes the first attempt in the plan a person approves. If it passes on both commits,
  the agent proposes the next untried test. The score never decides the verdict. The verdict comes from running the
  test twice on each commit.
- **Why a reranker.** A report and a test describe the same behaviour in different words. Issue #216 says `Load`
  stores `{"$date": null}` as a plain object. The fix's test is called
  `shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull`. A cross-encoder reads the report and each test
  together. BM25 only counts shared words, and an embedding model encodes each text on its own. The pool is small
  and fixed, so one request scores every test with no index to build. The five benchmark rankings scored 65 to 123
  tests each in 1.4 to 2.2 s, for 63 to 153 credits.
- **What it measured.** SIE and BM25 chose the same first test on all 5 frozen queries, so these cases show no
  selection advantage for SIE. Choosing a test and judging it are measured separately. On #231 both rankers chose a
  sibling test that a red-to-green check accepts, and Regression Replay returned `UNVERIFIED`.
- **Code.** [`ranking.py`](src/regression_replay/ranking.py) (`sie()`, `SieClient.score`, `validate_scores`),
  called from `Agent.plan` in [`agent.py`](src/regression_replay/agent.py).

### Cold starts, rate limits and failures

The [SIE client](src/regression_replay/ranking.py) follows the SIE [retry](https://superlinked.com/docs/cloud/retries)
and [rate-limit](https://superlinked.com/docs/cloud/rate-limits/) guidance. Its [tests](tests/test_sie_reliability.py)
use fake transports and a local fake server, so they send nothing to SIE.

- **Warm-up.** `rr sie-warmup` shows the one request it would send. `rr sie-warmup --spend` sends it, waits through a
  cold start (usually about 5 minutes, up to 15) and prints `ready` or `unavailable`. Warm-up costs go to
  `runs/sie-warmup.ledger.jsonl`, never into the evaluation.
- **Timeouts.** Each attempt waits up to 150 s (`--sie-timeout`, minimum 150). A timed-out attempt fails and is not
  retried.
- **Retries.** Only a 429 or 503 with `Retry-After` is retried, such as `PROVISIONING`, `MODEL_LOADING`,
  `KEY_STATE_UNAVAILABLE` or a rate limit. The client waits for that many seconds (5 if the value is not a whole
  number) and starts no new attempt after 900 s (`--sie-max-wait`). `502 MODEL_LOAD_FAILED` is never retried.
- **Rate.** At most 4 requests per second (`--sie-rps` cannot go higher), or the server's `X-SIE-RateLimit-RPS` if
  that is lower. One request runs at a time.
- **States.** The terminal shows `provisioning`, `loading`, `key_pending`, `rate_limited`, `ready` or
  `unavailable`. V2 reports record each call's attempts and waiting time.
- **Explicit failure.** In V1, a failed SIE ranking ends the run `UNVERIFIED` and never switches to BM25. V2
  discovery stops with an error unless you pass `--allow-sie-fallback`, which uses a labelled BM25 fallback.

## How it works

1. **Read the PR.** Collect the diff, linked issues, comments and release tags. Choose what was known at merge time or include reports that arrived later.
2. **Find related reports.** Follow direct links and use SIE to find similar descriptions. Keep the source of each claim so a reviewer can check it.
3. **Turn each report into a check.** Extract the input, expected result and affected versions. Add a control that changes one detail, such as whether a flag has a default.
4. **Review the plan.** A person approves the exact commits, tests, container image and limits. Changing the plan requires fresh approval.
5. **Replay and compare.** Run each version in a fresh container. Check the result, the code that actually ran and whether repeated runs agree.
6. **Give the maintainer a next step.** Show which scenarios the fix covers, which still need checking and which need a clearer definition. Save the report and draft replies locally.

## Architecture

The command-line tool has two entry points. A maintainer can investigate a whole PR or check one existing regression test.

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

| Part | Code | Responsibility |
| --- | --- | --- |
| GitHub reader | [GitHub client](src/regression_replay/investigate/github.py) · [Discovery](src/regression_replay/investigate/discovery.py) | Read approved GitHub paths and save snapshots for offline replay. |
| Model calls | [SIE client and budget](src/regression_replay/investigate/sie.py) · [Ranking](src/regression_replay/ranking.py) | Record model, latency, usage and how each result affected the plan. |
| Experiment builder | [Extraction](src/regression_replay/investigate/extract.py) · [Templates](src/regression_replay/investigate/templates.py) | Turn supported inputs into tests. Record why other cases could not run. |
| Approval and execution | [Policy](src/regression_replay/policy.py) · [Sandbox](src/regression_replay/sandbox.py) · [Runner](src/regression_replay/investigate/execute.py) | Bind approval to the plan, isolate the run and validate its output. |
| Decisions | [Investigation outcomes](src/regression_replay/investigate/outcomes.py) · [Test verifier](src/regression_replay/verify.py) | Apply fixed rules to the observed behaviour and flag conflicting evidence. |

## Real runs

These screenshots come from the saved reports. Select an image to open it at full size.

### Click and Humanize · Which reports did the fix cover?

| [Click #3030](evidence/v2/click-3030/after_merge/report.md) | [Humanize #479](evidence/v2/humanize-479/after_merge/report.md) |
| --- | --- |
| [![Click report with separate recommendations for each issue](docs/img/v2-click-3030.png)](docs/img/v2-click-3030.png) | [![Humanize report comparing dates, time intervals and infinity](docs/img/v2-humanize-479.png)](docs/img/v2-humanize-479.png) |
| **20 runs on 10 commits.** The agent found 21 related issues, investigated 9 and planned 17 experiments. | **10 runs on 5 commits.** The three PR scenarios were resolved. An infinite input in [#524](evidence/v2/humanize-479/after_merge/drafts/issue-524.md) still raised `OverflowError` on every version tested. |

### Kestra MongoDB · Would the test have caught the original bug?

In [#231](https://github.com/kestra-io/plugin-mongodb/pull/231), two tests each failed twice before the fix and passed twice afterwards.
Only one caught the bug under review. The claim concerned a `null` **inside** a JSON wrapper. The test SIE picked failed
on a `null` **next to** it. The [test picked in diff order](evidence/kestra-231-blind-changed_first-20261204T101742Z-21b075/report.md) caught the right failure.

```mermaid
flowchart LR
    Pool["123 tests"] --> A["SIE and BM25"]
    Pool --> B["Diff order"]
    A --> C["Null beside wrapper"]
    B --> D["Null inside wrapper"]
    C --> E["UNVERIFIED"]
    D --> F["VERIFIED"]
    style E fill:#fff1cc,stroke:#b77b18,color:#704400
    style F fill:#d6f3e7,stroke:#338162,color:#144f3b
```

| [#231 · Wrong failure](evidence/kestra-231-blind-sie-20261204T111441Z-096b44/report.md) | [#208 · Matching failure](evidence/kestra-208-blind-sie-20261204T111447Z-483061/report.md) |
| --- | --- |
| [![The failing assertion checks a different null condition](docs/img/report-231-sie.png)](docs/img/report-231-sie.png) | [![The selected test reproduces the reported JSON size warning](docs/img/report-208-sie.png)](docs/img/report-208-sie.png) |
| SIE ranked 123 tests. The first choice exercised a neighbouring bug in the same issue. | SIE ranked 94 tests. The first choice used 7,000 documents and verified the missing size warning. |

The original test replay engine (V1) ran these Java tests. The issue investigation engine (V2) [links the earlier Kestra evidence](docs/img/v2-kestra-231.png) and marks its own unsupported scenarios `NOT_EXECUTED`.

## Quick start

### Open the reports

With Git and Python 3.11 or later, you can browse all the saved runs without Docker or an API key.

```bash
git clone https://github.com/diyaavirmani/regression-replay.git
cd regression-replay
python -m http.server 8000 --bind 127.0.0.1
```

Open [the evidence overview](http://localhost:8000/evidence/) or jump to the [Click dashboard](http://localhost:8000/evidence/v2/click-3030/after_merge/report.html).
Serve from the repository root so the links to screenshots, reports and logs work. Press `Ctrl+C` to stop the server.

### Rebuild the Click plan

Run these commands from the repository root in a macOS or Linux shell. The install and clone need internet access.
The investigation uses saved GitHub snapshots and recorded SIE responses.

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
The command stops at the approval step. Compare `runs/click-3030/plan.json` with the [original plan](evidence/v2/click-3030/after_merge/plan.json)
or read the [completed run](evidence/v2/click-3030/after_merge/report.md).

<details>
<summary>Run the experiments yourself with Docker</summary>

Review `runs/click-3030/plan.json` and `runs/click-3030/test_rr_scenarios.py` first.
Dependency preparation uses the network. The approved experiments run offline. The terminal asks you to confirm the plan.

```bash
P=profiles/pallets-click/profile.toml
rr doctor
rr prepare --repo ../workspaces/click --profile "$P" --revision 00fadb8904387158ce6e9aa1573be770446895c1
rr investigation-approve runs/click-3030 --by "Your Name" --channel terminal
rr investigation-run runs/click-3030 --repo ../workspaces/click --profile "$P"
```

Open `runs/click-3030/report.html` to inspect your results. See the [investigation guide](docs/v2.md) for supported cases and outcomes.

</details>

<details>
<summary>Use live Superlinked SIE or compare against keyword search</summary>

| Mode | Behaviour |
| --- | --- |
| `--sie recorded` | Reuse saved responses. Stop if a discovery recording is missing. |
| `--sie off` | Use BM25 keyword ranking and rule-based extraction. |
| `--sie plan` | Estimate requests and cost without sending them. |
| `--sie live` | Send approved requests and label any reused responses. New requests can spend credits. |

For a live investigation, keep `SIE_API_KEY` in your environment and run `rr sie-warmup --spend` first, because a
cold model can take 5 to 15 minutes to load. Review the [example budget](evidence/v2/sie-budget.json)
and create your own copy under `runs/` with your chosen limits. Approve it with
`rr sie-approve --budget runs/budget.json --by "Your Name" --channel terminal`.
In the example above, choose a fresh output directory and replace `--sie recorded --sie-store evidence/v2/click-3030/sie`
with `--sie live --sie-budget runs/budget.json`. The `--offline` flag controls GitHub snapshots only.
A fresh output directory keeps new SIE recordings separate from the published evidence.

The [SIE client](src/regression_replay/investigate/sie.py) logs each call. If an SIE discovery call fails, V2 stops unless you pass `--allow-sie-fallback`, which uses labelled BM25 ranking.
Add `--sie-experimental` to run GLiNER2 extraction and GLiNER2.5-Decide classification.
In V1, a failed primary SIE ranking stops the run with `UNVERIFIED`. [V1 request format and costs](docs/sie-integration.md) · [Live SIE demo on Kestra #231](docs/demo.md)

</details>

<details>
<summary>Replay one existing test with Humanize #479</summary>

With Docker running, prepare the dependencies and plan the replay. Leave `SIE_API_KEY` unset for this example.
It uses the same BM25 strategy as the frozen holdout.

```bash
git clone https://github.com/python-humanize/humanize.git ../workspaces/humanize
P=profiles/python-humanize/profile.toml
BASE=d16e6352c9785c5ab86de0133222bd22e89b0db2
FIX=318888db38ac12e5aaf3144546a11b8ebe60555d
rr prepare --repo ../workspaces/humanize --profile "$P" --revision "$FIX"
rr plan --repo ../workspaces/humanize --profile "$P" \
  --claim examples/cases/humanize-479.claim.toml \
  --baseline "$BASE" --candidate "$FIX" --strategy bm25
```

Review the test, diff and limits. Use the run directory printed by `rr plan` in place of `runs/RUN_ID`.

```bash
rr approve runs/RUN_ID --by "Your Name"
rr run runs/RUN_ID --repo ../workspaces/humanize --profile "$P" --report
```

The [frozen replay](evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.md) and
[later SIE replay](evidence/humanize-479-postfreeze-sie-20261204T111453Z-2b17f1/report.md) are separate runs.

</details>

## Safety

GitHub access is read-only. The agent keeps drafts on disk and blocks pushes, production edits, arbitrary shell commands and access to the host Docker socket.
Every approval is tied to the exact plan. The [audit log](evidence/v2/click-3030/after_merge/audit.jsonl) records decisions.

```bash
rr demo-blocked --runs-dir runs/demo
```

The [recorded demo](evidence/blocked-push-20261204T104424Z-1e1696/blocked.json) denied all four requests and launched zero workers,
even with approval for the attempted push. [View the safety report](docs/img/report-blocked.png)

## Tests

```bash
python -m pytest -q
```

The product tests run offline without Docker or SIE credentials. They also check the model list, benchmark numbers and report links.

## Results

### Issue investigations · V2

The evaluation compares the saved reports with [labels](benchmarks/v2/labels.json) written before live scoring.
These are **development cases**. The same discussions informed the selection and extraction rules.

| Project | Labelled reports found with SIE | Without SIE | Recommendations matching the labels |
| --- | --- | --- | --- |
| [Click #3030](https://github.com/pallets/click/pull/3030) | 4 of 4 | 4 of 4 | 4 of 4 |
| [Humanize #479](https://github.com/python-humanize/humanize/pull/479) | 1 of 2 | 2 of 2 | 1 of 2 |
| [Kestra MongoDB #231](https://github.com/kestra-io/plugin-mongodb/pull/231) | 1 of 1 | 1 of 1 | No labelled actions. V2 did not execute Java tests. |

The [V2 ledger](evidence/v2/sie-budget.ledger.jsonl) lists **88 live requests**. The 84 recorded responses reported **880 credits** in total. Three recordings had no credit figure.
The [offline comparison](benchmarks/v2/results.json) reuses the responses and sends no new requests.

<details>
<summary>What changed during development and how to reproduce the comparison</summary>

- **Timing matters.** The table uses reports available after the merge. At merge time, only two Click targets, no Humanize targets and one Kestra target existed. The six cutoff checks found no later evidence.
- **Click discovery.** The initial selection crowded out linked issues. Selection now alternates linked issues and later reports. SIE scored linked target #3024 at 0.23, below the 0.50 similarity threshold. The direct link kept it in consideration.
- **Click outcomes.** After the first run, three rules were added. Flag a change in a control at merge time, require preserved controls for closure, and exclude unreproduced or disputed cases from backport counts. The labelled recommendations stayed the same. The four additional SIE reports were #3085, #3084, #3069 and #3071.
- **Humanize.** SIE omitted target #534 and excluded unrelated #423. In [the superseded run](evidence/v2/humanize-479/after_merge-run1/report.md), a test generator wrote the wrong experiment identifier for #524. The corrected plan was approved and run again.
- **Kestra.** SIE matched 0 of 2 labelled input records to the right PR tests, compared with 2 of 2 for BM25. Matching is advisory. One failed extraction has no recording.
- **Extraction and classification.** Four of 21 live extraction calls failed and fell back to rules. Successful calls added no new fields in the current cases. The 47 live classifications added no clarification question to the current investigations. An earlier Click recording crossed the dispute threshold, but its replaced investigation no longer identifies the comment. Both models are now off by default.
- **Backports.** Click 8.2.2 and Humanize 4.15.0 and 4.16.0 reproduced the relevant scenarios. Release support policy was unknown, so the agent left backport decisions to maintainers.

To reproduce both search strategies, keep full clones with tags under `../workspaces/`. If you already cloned Click and Humanize above, only the MongoDB plugin clone remains.

```bash
git clone https://github.com/kestra-io/plugin-mongodb.git ../workspaces/plugin-mongodb
python benchmarks/v2/evaluate.py
```

The script reads local clones, snapshots and saved outcomes. It recomputes discovery, planning and scoring without rerunning the containers.

</details>

### Existing regression tests · V1

Each replay put the same test on both commits. A verified run had to fail for the reported reason before the fix and pass afterwards.

| Check | Regression Replay | Plain fail-to-pass check |
| --- | --- | --- |
| False verifications on 4 control attempts | **0** | 2 |
| False verifications on 3 distinct control tests | **0** | 1 |
| Distinct acceptable tests verified | **4 of 4** | 4 of 4 |

Both false verifications came from the **same Kestra test** selected twice, once by BM25 and once by SIE.
This small comparison shows one specific failure mode. [Evaluation method](docs/evaluation.md) · [Run records](evidence)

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

<details>
<summary>How to read the test results</summary>

- **Humanize [#479](https://github.com/python-humanize/humanize/pull/479)** was the frozen V1 holdout. The code was frozen at `b9e5def` and the label committed at `9071db6`. Its later SIE reproduction is counted separately. The V2 investigation uses #479 as a development case.
- **Humanize [#354](https://github.com/python-humanize/humanize/pull/354)** was a development case. BM25's treatment of negative numbers changed after an initial ranking mistake.
- **Kestra [#208](https://github.com/kestra-io/plugin-mongodb/pull/208)** included a [guided retry](docs/img/report-208.png). An operator picked the 1,100-row test first. It passed on both revisions. The approved alternative verified the fix. In the blind runs all three strategies picked the 7,000-document test first, so it ran once under SIE.
- **Kestra #231** used assertion terms `$date` and `$numberLong` from the issue. Those terms were added after a control run exposed the ambiguity. The refusal depends on how precisely the claim describes the symptom.
- **Scope.** A successful test covers only the input it exercises. Repeated runs can miss intermittent failures. The motivating [Kestra #20852](https://github.com/kestra-io/kestra/issues/20852) was not reproduced here. Intermittent handling has synthetic test coverage only.

[Verification rules](docs/verification.md) · [Replay architecture](docs/architecture.md) · [Known limits](docs/limitations.md) · [Evidence overview](docs/img/index.png)

</details>

## Upstream projects

The upstream fixes, tests and excerpts belong to their authors. See [Pallets Click](https://github.com/pallets/click) (BSD-3-Clause),
[Python Humanize](https://github.com/python-humanize/humanize) (MIT) and
[Kestra MongoDB](https://github.com/kestra-io/plugin-mongodb) (Apache-2.0).
The evidence includes test excerpts, diffs, logs and JUnit XML. The [MongoDB test fixture](profiles/kestra-plugin-mongodb/MongoDbContainer.java) is adapted from upstream.

## License and permission

Built for **Superlinked × Geek Room Infer-a-Thon 2026 · Track 2, Agentic Engineering**.

Released under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example.
