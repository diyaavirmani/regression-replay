# SIE cold starts, rate limits and failures

The [SIE client](../src/regression_replay/ranking.py) follows the SIE [retry](https://superlinked.com/docs/cloud/retries)
and [rate-limit](https://superlinked.com/docs/cloud/rate-limits/) guidance. Its [tests](../tests/test_sie_reliability.py)
use fake transports and a local fake server, so they send nothing to SIE. V2 calls go through the
[SIE service](../src/regression_replay/investigate/sie.py), which logs each call.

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

For live runs, the budget approval, key handling and cost accounting, see [sie-integration.md](sie-integration.md)
and the live SIE steps in [reproduce.md](reproduce.md#use-live-superlinked-sie).
