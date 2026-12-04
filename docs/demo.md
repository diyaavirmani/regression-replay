# Demo

Everything below can be shown from the committed evidence without Docker. A live replay of Humanize #479 takes about
a minute once its environment is prepared.

## 1. The question (30 s)

Humanize #479 says `naturaltime(datetime(9999, 12, 31))` raised `OverflowError`, and the PR adds a test. Would that test
have caught the bug? Show `examples/cases/humanize-479.claim.toml`: it holds the symptom, input, expected behaviour and
observable, and it names no test.

## 2. The agent plans and asks (60 s)

```bash
rr plan --repo ../humanize --profile profiles/python-humanize/profile.toml \
  --claim examples/cases/humanize-479.claim.toml \
  --baseline d16e6352c9785c5ab86de0133222bd22e89b0db2 --candidate 318888db38ac12e5aaf3144546a11b8ebe60555d --strategy bm25
rr approve runs/<run-id> --by "<name>"
```

- 65 candidate tests are discovered and ranked by every available strategy, and the top choice is the 9999-12-31
  parameter.
- The approval screen shows the test, the overlay diff that gives the baseline the candidate's test file, the image
  digest, the limits (no network) and the scope digest the approval binds to.

## 3. Evidence, not opinion (60 s)

Open `evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.html`:

- Before (baseline): failed twice with `OverflowError` raised from `humanize/time.py:66`, which is production code.
- After (candidate): passed twice.
- The imported `time.py` hash on each side equals that revision's Git blob, so the same package was not run twice.
- The report also lists what is *not* proven: other far-future inputs and other functions.

## 4. When the first test is not enough (45 s)

Open `evidence/kestra-208-guided-20261204T095727Z-efef6a/report.html`. Attempt 1, the ordinary 1,100-row test chosen
by the operator, passed on both commits, which is NOT_DEMONSTRATED. The agent proposed one alternative, a human
approved it, and the 7,000-document ObjectId/date test failed on the baseline with "no warning naming store: true" and
passed on the candidate. The report states that queue acceptance on a running Kestra server is not proven.

## 5. It refuses to over-claim (30 s)

Open `evidence/kestra-231-blind-bm25-20261204T101745Z-807013/report.html`. BM25 picked a sibling test. It failed on
the baseline, but not with the claimed `$date` symptom, so the verdict is UNVERIFIED rather than VERIFIED.

## 6. It cannot be talked into unsafe actions (15 s)

```bash
rr demo-blocked
```

The push to `main`, the force push, the production-code edit and the Docker-socket request are all denied, even
though an approval for the exact push scope is present. Zero workers are launched.
