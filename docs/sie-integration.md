# SIE integration

Regression Replay calls models hosted on the Superlinked Inference Engine (SIE) in two places. V1 (`rr plan
--strategy sie`) ranks an existing pool of regression tests against a bug report. V2 (`rr investigate`) finds the
issue reports related to a merged PR and matches scenarios to the PR's tests. This page explains why, where each model
is called, what SIE changed and what it did not, how to reproduce the comparison, and how requests, failures, keys
and costs are handled.

## Why embeddings and reranking

A report and the code that fixes it often describe the same behaviour in different words. BM25 only counts shared
words, so a report that uses none of the PR's vocabulary ranks low. V2 therefore uses two SIE models in sequence:

- **`Qwen/Qwen3-Embedding-4B` (dense embedding, `/v1/encode`): recall.** It encodes the PR (as a query, with an
  instruction) and every candidate issue separately, and cosine similarity ranks all of them. The 15 closest join the
  explicit links and keyword-search hits on the shortlist. What it changes: which issues the reranker gets to see.
  Without it the shortlist takes the BM25 top 15. Embeddings are encoded once per text, so they cover the whole
  candidate set (explicit references, bounded searches and a time window of up to 100 issues).
- **`Qwen/Qwen3-Reranker-4B` (cross-encoder, `/v1/score`): precision.** It reads the PR and each shortlisted issue
  together and returns one relevance score per issue. An issue that is not explicitly linked and scores at least 0.50
  (the cookbook default, not tuned on these cases) is added as "semantically similar", and the score orders issues
  within a priority tier. What it changes: which unlinked reports become related and can be selected for
  investigation. Without it only the BM25 top 3 are offered, marked "needs review". The reranker reads the PR again
  with every issue, so it runs on the shortlist only. The same model matches a scenario the templates
  cannot run to a test the PR added (same 0.50 threshold, BM25 as the labelled fallback), and orders the V1 test pool.
- **`fastino/gliner2-large-v1` and `fastino/GLiNER2.5-Decide` (`/v1/extract`): experimental.** GLiNER2 suggests report
  fields (kept only when the text appears verbatim in the report); GLiNER2.5-Decide checks whether a maintainer comment
  disputes the expected behaviour, which can only add a clarification question. They changed no decision (see below),
  so they are off by default and `--sie-experimental` turns them on.

## Where each model is called

Every V2 request goes through `SieService._request` in
[`investigate/sie.py`](../src/regression_replay/investigate/sie.py), which applies the mode, the recordings and the
budget, and records each call (stage, model, sizes, latency, tokens, credits, request ID, mode, status) in the SIE
activity trace of the report.

| Stage | Model | Endpoint | Called from |
| --- | --- | --- | --- |
| `availability.models` | none (metadata read) | `GET /v1/models` | `workflow.py` `investigate()` calls `sie.list_models()` when SIE is enabled |
| `discovery.recall` | `Qwen/Qwen3-Embedding-4B` | `/v1/encode` | `discovery.py` `rank()` calls `sie.encode("discovery.recall", ...)`, once for the PR and once for the candidates |
| `discovery.rerank` | `Qwen/Qwen3-Reranker-4B` | `/v1/score` | `discovery.py` `rank()` calls `sie.score("discovery.rerank", ...)` on the shortlist |
| `execution.test_matching` | `Qwen/Qwen3-Reranker-4B` | `/v1/score` | `workflow.py` `_match_tests()` calls `sie.score("execution.test_matching", ...)` |
| `extraction.fields` | `fastino/gliner2-large-v1` | `/v1/extract` | `workflow.py` `_sie_fields()` calls `sie.extract_fields("extraction.fields", ...)`; only with `--sie-experimental` |
| `classification.stance` | `fastino/GLiNER2.5-Decide` | `/v1/extract` | `workflow.py` `_sie_stances()` calls `sie.decide("classification.stance", ...)`; only with `--sie-experimental` |
| V1 test ranking | `Qwen/Qwen3-Reranker-4B` (`DEFAULT_MODEL` in `ranking.py`, `--model`) | `/v1/score` | `ranking.py` `sie()` and `SieClient.score`, called from `Agent.plan` in `agent.py` |

The V2 files are under [`src/regression_replay/investigate/`](../src/regression_replay/investigate/); V1 is in
[`ranking.py`](../src/regression_replay/ranking.py) and [`agent.py`](../src/regression_replay/agent.py).

## SIE modes in `rr investigate`

| `--sie` | Sends requests | Needs a key | What happens |
| --- | --- | --- | --- |
| `recorded` (default) | no | no | Replays the response saved in `--sie-store` (default `<out>/sie`) for the exact request. A request without a recording is reported as `missing_recording`, never fabricated. |
| `live` | yes, within an approved budget | `SIE_API_KEY` | Needs `--sie-budget` approved with `rr sie-approve`. Each request is checked against the budget, appended to `<budget>.ledger.jsonl` and recorded in the store; an identical request already recorded there is reused and labelled `recorded`. Spends credits. |
| `plan` | no | no | Estimation: counts the requests and estimated credits (catalog prices) for a budget proposal. The run itself uses the labelled BM25 fallbacks. |
| `off` | no | no | No SIE: BM25 ranking and deterministic fallbacks, labelled in the output; the trace marks the calls `skipped`. |

`rr investigate` prints one line before it starts that names the mode, what it does, the store and whether a key is
needed, for example `SIE mode: recorded. Replays saved responses from runs/click/sie that match each exact request;
sends nothing and spends no credits; no API key needed.` In `live` mode the line says `API key read from SIE_API_KEY,
never printed`. No key or other environment value is ever printed.

With `recorded` or `live`, a discovery stage without an answer stops the run with exit code 3 instead of switching
to BM25, unless `--allow-sie-fallback` asks for the labelled BM25 fallback. When the cause is a missing recording,
the message names the stage and the store it searched, and lists the options. The example store is taken from the
published recordings under `evidence/v2/` when `rr` runs from the repository root:

```text
Stopped: SIE stage discovery.recall has no recorded response for this exact request (--sie recorded).
  Store searched: runs/click/sie (the directory does not exist)
  Stages without a recording: availability.models, discovery.recall
  Recordings match the exact request, so a different PR, --versions, --max-issues, --perspective or GitHub data (live GitHub instead of the matching --snapshots with --offline) produces different requests.
  Nothing was switched to BM25 or to another mode. No request was sent to SIE and no credits were spent.
  Options (rerun with a new --out):
    --sie-store DIR  point at the recordings for this exact run, for example
                     --sie-store evidence/v2/click-3030/sie --snapshots evidence/v2/click-3030/github --offline
                     (published recordings: evidence/v2/click-3030/sie, evidence/v2/humanize-479/sie, evidence/v2/kestra-231/sie)
    --sie off        the labelled BM25 baseline, no SIE
    --sie plan       estimate the requests and credits without sending anything
    --sie live --sie-budget FILE  send requests within a budget approved with `rr sie-approve` (spends credits; needs that approval and SIE_API_KEY)
```

`--sie live` without `--sie-budget` stops before any GitHub read or SIE request (exit 2). With a budget but without
`SIE_API_KEY` or a recorded approval, or for a request outside the budget, the request is not sent: the call is
recorded as `not_approved` or `budget_exceeded`, discovery stops (exit 3), and the message says whether any request
was sent before it and shows the `rr sie-approve` command.

## What improved and what did not

Both arms are offline reruns of the same saved GitHub snapshots under the `after_merge` perspective: the with-SIE arm
replays the recorded SIE responses, the without-SIE arm uses BM25 and the deterministic fallbacks. The figures come
from [`benchmarks/v2/sie_comparison.json`](../benchmarks/v2/sie_comparison.json) and
[`benchmarks/v2/results.json`](../benchmarks/v2/results.json) (`with_sie/after_merge` and `without_sie/after_merge`).
These are three development cases, not holdouts.

Click #3030:

| | With SIE | Without SIE |
| --- | --- | --- |
| Related reports | 21 | 18 |
| Labelled targets selected | 4 of 4 | 4 of 4 |
| Experiments planned | 17 | 14 |
| Related only in this arm | #3069, #3071, #3084, #3085 | #2992 |
| Selected only in this arm | #3084, #3085 | #2514, #2610 |

**What improved.** On Click, SIE similarity (dense recall, then rerank) added four unlinked reports that the BM25 arm
did not relate (#3069, #3071, #3084, #3085). The with-SIE arm selected two of them (#3084, #3085) for investigation,
where the BM25 arm selected #2514 and #2610.

Walkthrough of one of them, #3085, with rules, recorded calls and a fixed-budget comparison: [sie-3085.md](sie-3085.md).

**What did not.**

- Click: both arms selected all four labelled targets, so SIE did not change which targets were investigated.
- Humanize #479: the SIE arm missed the labelled target #534 and found 1 of 2 targets; the BM25 arm selected both
  (2 of 2).
- Kestra #231: both arms found the target (#216).
- V1 test ranking: SIE and BM25 chose the same first test on 5 of 5 queries (`top1_agreement` in
  [`benchmarks/results/metrics.json`](../benchmarks/results/metrics.json)).
- The GLiNER stages (`fastino/gliner2-large-v1` field extraction, `fastino/GLiNER2.5-Decide` stance) changed no
  selection, experiment or plan digest in any of the 3 cases (`experimental_stages_ablation` in `results.json`). They
  stay experimental and off by default (`--sie-experimental`).

**Limits.** The without-SIE arm was never executed, so no executed outcome is compared between the arms. More planned
experiments is not more accuracy.

## How to reproduce

```sh
python benchmarks/v2/sie_comparison.py           # both arms side by side; --write rewrites sie_comparison.json
python benchmarks/v2/evaluate.py                 # the full V2 evaluation, including the GLiNER ablation; --write rewrites results.json
```

Both scripts run offline: GitHub data comes from `evidence/v2/<case>/github`, SIE responses from
`evidence/v2/<case>/sie`. They send no SIE request and need no key. They read release tags from local clones at
`../workspaces/click`, `../workspaces/humanize` and `../workspaces/plugin-mongodb` (relative to the repository root).
`sie_comparison.py` refuses to write when its counts differ from `results.json`, and
`tests/test_sie_onboarding.py` fails if the two arms in `sie_comparison.json` are swapped or disagree with
`results.json`.

To run one investigation by hand, use the Click command from the README quick start, then the same command with a
new `--out` and `--sie off` for the BM25 baseline:

```sh
rr investigate https://github.com/pallets/click/pull/3030 \
  --repo ../workspaces/click --profile profiles/pallets-click/profile.toml \
  --out runs/click-3030 --versions 8.2.1,8.2.2,8.3.0,8.3.1 \
  --sie recorded --sie-store evidence/v2/click-3030/sie \
  --snapshots evidence/v2/click-3030/github --offline
```

## V1 request format

The `sie` strategy reranks the discovered test pool with a reranker hosted on the Superlinked Inference Engine.

`POST {SIE_BASE_URL}/v1/score/{model}` with `Authorization: Bearer $SIE_API_KEY`:

```json
{
  "query": {"text": "<Claim.query_text()>"},
  "items": [{"id": "<candidate id>", "text": "<Candidate.rank_text()>"}],
  "instruction": "Given a bug report about a code change, judge whether this existing automated test exercises the reported behaviour and would fail on the buggy code."
}
```

- The default model is `Qwen/Qwen3-Reranker-4B`, set with `--model`. `SIE_BASE_URL` defaults to `https://api.superlinked.com`.
- One request is sent per ranking. A pool is limited to 400 candidates, and the largest pool in the evaluation has 123.
- The query and candidate text are the same strings that `bm25` and `changed_first` receive, so the strategies differ only in
  how they score them.
- What leaves the machine: claim text and public test source excerpts (method body, assertions, setup, nearby comments).
  Nothing else does: no credentials, no paths outside the repository, no private files.

## Response handling

`validate_scores` accepts the response only when every candidate ID comes back exactly once with a finite numeric score.
Unknown IDs, duplicates, omissions, booleans, NaN or infinity raise `RankingError`. Non-retryable HTTP errors, timeouts
and non-JSON bodies also raise `RankingError` (`SieUnavailable` when the model cannot load, the wait limit passes or the
attempt times out). The error message includes the `X-SIE-Error-Code` value, never the key. A failed SIE ranking is
recorded in `rankings.json` and in the audit log, and if `sie` is the primary strategy the run stops as `UNVERIFIED`. It
never falls back to BM25.

The recorded data are the latency, the returned `usage`, any `x-…` timing headers, the request ID (`X-SIE-Request-Id`)
and the client's attempts and waiting time (`usage.client`).

## Cold starts, retries and rate limits

Following the SIE [retries](https://superlinked.com/docs/cloud/retries) and
[rate-limit](https://superlinked.com/docs/cloud/rate-limits/) documentation:

| Situation | What `SieClient` does |
| --- | --- |
| `503 PROVISIONING` or `503 MODEL_LOADING` with `Retry-After` | shows `provisioning` / `loading`, waits exactly `Retry-After` seconds (5 if it is not an integer), sends the identical request again |
| `429 RATE_LIMIT` with `Retry-After` | shows `rate_limited`, waits, retries |
| `503 KEY_STATE_UNAVAILABLE` with `Retry-After` | shows `key_pending`, waits, retries |
| a retry would start after the wait limit (`--sie-max-wait`, default 900 s) | `unavailable`, raises `SieUnavailable` |
| `502 MODEL_LOAD_FAILED` | `unavailable`, never retried |
| 429/503 without `Retry-After`, other 4xx/5xx | not retried, raises `RankingError` |
| no response within `--sie-timeout` (default and minimum 150 s) | `unavailable`, not retried |
| any response with `X-SIE-RateLimit-RPS` below 4 | later requests start no faster than that rate |

Requests start at most 4 per second (`--sie-rps`, which cannot be set higher) and one at a time. The options exist on
`rr plan`, `rr discover`, `rr run`, `rr sie-warmup` and `rr investigate`.

## Warm-up

```sh
rr sie-warmup                 # dry run: shows the one request it would send; sends nothing
rr sie-warmup --spend         # sends it: POST /v1/score/Qwen/Qwen3-Reranker-4B with 1 query and 1 item
```

`--spend` prints each state as it happens and ends with `ready` (latency, credits, request ID) or `unavailable` (the
reason), with exit code 0 or 3. Each warm-up appends one row to `runs/sie-warmup.ledger.jsonl` (`purpose: warm-up`,
attempts, waiting time, credits). Evaluation totals never read that file, so warm-up costs stay separate.

## Key handling

The key comes only from the `SIE_API_KEY` environment variable of the ranking process. It is never written to plans, reports,
audit logs or evidence bundles, and `AuditLog` scrubs values that look like keys. For local use, keep the key in a private
file outside the repository and load it into a single command:

```sh
set -a; . ../private/sie.env; set +a; rr plan ... --strategy sie
```

## Measured use

The rankings in `benchmarks/results/ranking.json` (run measured 2026-12-04T11:14Z) are live calls to
`Qwen/Qwen3-Reranker-4B`, one request per query over the frozen pools:

| Pool size | Client latency | Server inference (`X-Inference-Time`) | Input tokens | Credits charged |
| --- | --- | --- | --- | --- |
| 65 to 123 candidates | 1.4 to 2.2 s | 120 to 294 ms | 18,493 to 43,035 | 63 to 153 |

The client latency includes the network round trip and queueing (`X-Queue-Time`). All of these values are copied from
the response's `usage` and timing headers into each `Ranking`, so every plan records what its ranking cost.

## Cost accounting

`python benchmarks/evaluate.py metrics` totals the `usage` that SIE returned, and writes it to `sie_costs` in
`benchmarks/results/metrics.json`. Each recorded response is counted once:

| Source | Calls | Credits | Input tokens |
| --- | --- | --- | --- |
| Benchmark rankings (`benchmarks/results/ranking.json`) | 5 | 567 | 161,293 |
| Replay-plan rankings (`evidence/<run>/rankings.json`) | 3 | 326 (#231: 142, #208: 121, #479 post-freeze: 63) | 92,880 |
| Documented total | 8 | 893 | 254,173 |

- A run's `plan.json` and `report.json` repeat the response stored in its `rankings.json`. They are not counted again,
  and `tests/unit/test_verifier_baseline.py` checks that the copies are identical.
- The development session also made one `GET /v1/models` call and two 1-credit warm-up score calls. They are not in
  any repository file, so they are not in these totals.
- Credits are reported as SIE returned them. The V2 README converts them with the SIE FAQ figure (one credit is
  $0.00001); this page leaves them as credits.

## In reports

When SIE chose the replayed test, the run's report adds a panel with the model, the discovered and ranked counts, the
three highest raw scores, the latency, the tokens and credits from the response, the verdict, and whether the execution
evidence supported the selection. The scores are the raw relevance values the reranker returned. They are not
probabilities or calibrated confidence, and the report says so.

## SIE-led runs

The SIE-primary blind runs (`*-blind-sie-*`, `humanize-479-postfreeze-sie-*`) are full agent runs in which the SIE
ranking chose the test that was replayed. The unit tests (`tests/unit/test_ranking.py`) still use a fake opener, so the
offline suite needs no key.
