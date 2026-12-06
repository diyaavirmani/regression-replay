# How the SIE reranker is used

The [README](../README.md#superlinked-sie-integration) lists the four SIE models, where each one is called and what
it changed. This page explains how `Qwen/Qwen3-Reranker-4B` picks a regression test in the test replay (V1), and why
the two GLiNER models are off by default. Request handling, cold starts and failures are in
[sie-reliability.md](sie-reliability.md). Request formats, modes and costs are in
[sie-integration.md](sie-integration.md).

## How the reranker picks a test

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
- **Code.** [`ranking.py`](../src/regression_replay/ranking.py) (`sie()`, `SieClient.score`, `validate_scores`),
  called from `Agent.plan` in [`agent.py`](../src/regression_replay/agent.py).

## Why two models are off by default

We replayed all three investigations from the recordings with and without GLiNER2 extraction
(`fastino/gliner2-large-v1`) and GLiNER2.5-Decide classification (`fastino/GLiNER2.5-Decide`). Both versions chose
the same issues, planned the same experiments and produced the same plan digests. Without them the agent makes 35
fewer calls, about 185 estimated credits (`experimental_stages_ablation` in
[`benchmarks/v2/results.json`](../benchmarks/v2/results.json): 33 calls and 165.4 credits on Click, 1 call and 9.7
credits each on Humanize and Kestra). The published runs used both models. `--sie-experimental` turns them on.

During the live runs, 4 of 21 extraction calls failed and fell back to rules. Successful calls added no new fields in
the current cases. The 47 live classifications added no clarification question to the current investigations.

We considered `Qwen/Qwen3Guard-Gen-4B` and left it out, because the agent never executes model output or follows it as
an instruction.
