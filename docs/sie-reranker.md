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
- **Hybrid.** `--strategy hybrid` fuses the reranker's order with BM25 (identifiers kept whole) by reciprocal rank
  ([sie-integration.md](sie-integration.md#retrieval-ablation-development-data)). It reuses an SIE ranking already made
  for the same query and pool, so `--compare` costs one request in all. On the 2 development queries with full recorded
  scores it chose the acceptable test first on 1 (the reranker alone also 1 of 2).

## When the first test is the wrong one: bounded recovery

`rr next-attempt RUN --repo ... --profile ...` reads the verdict of the last attempt and either proposes one new
attempt, which needs a new approval because its scope digest is new, or stops and says why
([`recovery.py`](../src/regression_replay/recovery.py)).

- **What it uses.** For `UNVERIFIED` because the baseline failed for another condition, the failing assertion's
  statement, inputs and recorded values (from the run, or rebuilt from the original JUnit XML and the approved test
  source with `--sources evidence/sources`) give the claimed fragments the test did not show and what it exercised
  instead. For `NOT_DEMONSTRATED`, every claimed condition is still missing. The claim plus that missing condition
  becomes the query for ranking the untried tests.
- **How it chooses.** The highest-ranked untried test whose text covers part of the missing condition. A BM25 score of
  zero is never evidence. The step records why it chose the test, the top of the ranking and what each covers.
- **Limits.** No test is tried twice. At most `--max-attempts` attempts in the plan (default 3, the first included),
  `--max-credits` SIE credits (default 300, charged so far plus the estimate for the next request, checked before
  anything is sent) and `--max-elapsed` seconds of recorded execution (default 3600). With `--strategy bm25` the step
  sends nothing.
- **When it stops.** `VERIFIED` (nothing to recover); `STILL_FAILING` or `POSSIBLE_REGRESSION` (an actual
  contradiction: review it, do not search for another test); invalid runs, timeouts or a failed ranking (inconclusive
  infrastructure); a verdict that names no missing condition; no untried test covers it; any budget exhausted. Every
  step, including the stops and errors, is kept in `recovery.json` next to the earlier attempts.
- **What it never does.** It never changes a verdict, never executes anything, and never looks for a test only
  because it might pass.

**Kestra #231, reconstructed from the recorded blind run** (`python benchmarks/recovery_reconstruction.py`, which
runs the step on a copy of `evidence/kestra-231-blind-sie-20261204T111441Z-096b44` with BM25 and sends nothing;
[`recovery_kestra231.json`](../benchmarks/results/recovery_kestra231.json)). This is a reconstruction, not an
executed second attempt:

1. Wrong choice: the reranker put `shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper` first of 123 at
   0.9964 (raw score, not a probability); the wrapper-null test was third at 0.9921. BM25 put the same wrong test first.
2. Precise mismatch: the baseline failed, but the failing assertion exercised
   `{"_id": 2, "o": {"$oid": "64b7f0a1c2d3e4f5a6b7c8d9", "x": null}}`, a null next to an `$oid` wrapper, and did not
   show `$date` or `$numberLong`: `UNVERIFIED`.
3. Evidence-informed next choice: BM25 over the 122 untried tests for the claim plus the missing condition puts
   `shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull` first (43.21) and it covers the claim's "holds";
   zero SIE requests. Without that evidence the recorded SIE order's next test would have been
   `...WrapperIsMalformed` (0.9921456 against 0.9921078). With BM25 the next test is the same with or without the
   evidence, so here the evidence changes the choice only against the recorded SIE order.
4. Approval request: attempt 2 has a new scope digest (`5bcde50bdd0e79f5...`), so it needs a new approval. The recorded
   plan's profile fingerprint differs from today's profile, so executing it on the recorded plan would be `BLOCKED`;
   the lead's executed demonstration starts from a new `rr plan` (commands in the JSON's `pending.lead_commands`).

Measured since (one live request on a copy of the run, approved on 2026-12-12; nothing was executed): the SIE rerank of
the same 122 untried tests for the claim plus the missing condition also puts
`shouldFailWithRecordAndFieldWhenExtendedJsonWrapperHoldsNull` first (raw score 0.9895), so it proposes the same
attempt 2 with the same scope digest as BM25. It was charged 161 credits against an estimate of 153.8 (44,995 input
tokens, request `01a269fe-0bba-7033-882e-c49f94e32e35`). A first try with `--max-credits 250` stopped before sending
anything, because the limit counts the 142 credits the run had already been charged. On this case the reranker cost
credits without changing the choice
([`kestra231-rerank.json`](../benchmarks/results/recovery-sie/kestra231-rerank.json); the reconstruction reads it and
checks that it was made for exactly this request).

## Why two models are off by default

We replayed all three investigations from the recordings with and without GLiNER2 extraction
(`fastino/gliner2-large-v1`) and GLiNER2.5-Decide classification (`fastino/GLiNER2.5-Decide`). Both versions chose
the same issues, planned the same experiments and produced the same plan digests. Without them the agent makes 35
fewer calls, about 185 estimated credits (`experimental_stages_ablation` in
[`benchmarks/v2/results.json`](../benchmarks/v2/results.json): 33 calls and 165.4 credits on Click, 1 call and 9.7
credits each on Humanize and Kestra). The published runs used both models. `--sie-experimental` turns them on.

During the live runs, 4 of 21 extraction calls failed and fell back to rules. Successful calls added no new fields in
the current cases. The 47 live classifications added no clarification question to the current investigations.

**Validated proposals.** Each GLiNER output is now a typed proposal
([`investigate/proposals.py`](../src/regression_replay/investigate/proposals.py)) of one of eight kinds: version,
invocation, expected, observed, duplicate, fix claim, contradiction, intent. It is accepted only when its quote appears
verbatim in the cited document, the author may make that kind of statement (fix claims and statements of intent only
from a maintainer), the document predates the cutoff, versions are known tags and issues are known, it fits the schema,
and an invocation is one call of a function the templates already use, with literal arguments. A stance probability is
recorded but never accepted on its own: a fix claim needs the `#N` quote the deterministic rules find. Only a version
can change a plan, and then the plan's scope digest changes, so it needs a new approval. No kind can carry a verdict,
an outcome, an approval or a closure: SIE never awards a verification and never authorises execution.

Measured on every recorded GLiNER response (`python benchmarks/v2/gliner_proposals.py`,
[`gliner_proposals.json`](../benchmarks/v2/gliner_proposals.json); tags from the committed
[`release_tags.json`](../benchmarks/v2/release_tags.json)), Click `after_merge`: 9 extraction calls gave 18 proposals,
16 accepted, 15 of them already known to the deterministic extraction; 24 stance calls gave 19 proposals (5 labels have
no proposal kind), 7 accepted, all already known. The one new accepted item is the version `8.2.1` for #3028 (quoted from
"Click version: 8.2.1" in its environment section; the rules say "no version where the problem occurs is stated"). The
plan already holds 8.2.1, so no plan changed. Click `at_merge` repeats it (1 new, no plan change). Humanize: 2 version
proposals ("Windows 11", "3.14.7"), both rejected as unknown versions. Kestra: the one extraction call failed. So both
stages stay experimental and off by default. Duplicate and contradiction were never asked for by any recorded request:
not measured. Measuring them needs a schema with `duplicate_of` and `contradicts`, which changes every extraction
request (21 requests, 41,931 input characters, about 195 estimated credits for the six recorded runs).

We considered `Qwen/Qwen3Guard-Gen-4B` and left it out, because the agent never executes model output or follows it as
an instruction.
