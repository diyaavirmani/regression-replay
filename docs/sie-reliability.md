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
- **Untrusted recordings.** A recording that is not readable JSON, was saved for another request or holds no response
  is reported as `corrupt_recording` with its file name; it is never replayed and nothing is sent in its place.
- **Untrusted ledger.** If any row of the spend ledger is not a JSON object with non-negative numeric `chars` and
  `estimated_credits`, spending so far is unknown: `--sie live` sends nothing new (`ledger_corrupt`) and never rewrites
  the file. Replays of identical recorded requests and `--sie plan` estimates still work. Blank lines are ignored.
- **Partial and invalid responses.** A score response that omits, repeats or invents an item, or has a non-finite
  score, and an embedding response with fewer items, items in another order, vectors of different sizes or a
  non-finite value, are `invalid_response`: the stage has no answer and is never reported as `ok`.
- **Local strategies.** `rr plan --strategy bm25` (or `changed_first`) sends nothing even with `SIE_API_KEY` set;
  SIE rankings are added only with `--compare`, and are labelled comparison only.

Every case above is covered by fakes in [`tests/test_sie_modes.py`](../tests/test_sie_modes.py) and
[`tests/unit/test_local_strategies.py`](../tests/unit/test_local_strategies.py): the four modes, the fallback opt-in,
missing and corrupt recordings, malformed ledger rows, an unavailable model, timeouts, 429 and 503 with and without
`Retry-After`, invalid and partial responses, reuse of an identical recording, and exhausted budgets.

For live runs, the budget approval, key handling and cost accounting, see [sie-integration.md](sie-integration.md)
and the live SIE steps in [reproduce.md](reproduce.md#use-live-superlinked-sie).
