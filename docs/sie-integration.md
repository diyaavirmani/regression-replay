# SIE integration

The `sie` strategy reranks the discovered test pool with a reranker hosted on the Superlinked Inference Engine.

## Request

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
Unknown IDs, duplicates, omissions, booleans, NaN or infinity raise `RankingError`. HTTP errors, timeouts and non-JSON bodies
also raise `RankingError`. The error message includes the `X-SIE-Error-Code` header, never the key. A failed SIE ranking is
recorded in `rankings.json` and in the audit log, and if `sie` is the primary strategy the run stops as `UNVERIFIED`. It never
falls back to BM25 silently.

The recorded data are the latency, the returned `usage`, any `x-…` timing headers and the trace ID when the server sends one.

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
- Credits are reported as SIE returned them. They are not converted to money, because no verified price is recorded here.

## In reports

When SIE chose the replayed test, the run's report adds a panel with the model, the discovered and ranked counts, the
three highest raw scores, the latency, the tokens and credits from the response, the verdict, and whether the execution
evidence supported the selection. The scores are the raw relevance values the reranker returned. They are not
probabilities or calibrated confidence, and the report says so.

## SIE-led runs

The SIE-primary blind runs (`*-blind-sie-*`, `humanize-479-postfreeze-sie-*`) are full agent runs in which the SIE
ranking chose the test that was replayed. The unit tests (`tests/unit/test_ranking.py`) still use a fake opener, so the
offline suite needs no key.
