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

## Status

The client, the request shape and the validation are covered by unit tests with a fake opener (`tests/unit/test_ranking.py`).
**No live SIE ranking appears in the evaluation yet**, because no key was available while the evaluation ran. The evaluation
reports SIE as "not measured" rather than as zero.
