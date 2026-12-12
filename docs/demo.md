# Demo

About four minutes, three real cases, one live SIE request and one offline re-check. Every step is labelled:

- **Live**: run in the terminal during the demo. **Recorded**: a committed report from `evidence/`, with its date.
- **Autonomous**: a ranking chose the test. **Guided**: the operator chose it.

Never show the key, the environment or an `Authorization` header on screen. A recorded SIE response is never called
live.

## Before recording (off camera)

```bash
cd regression-replay && . .venv/bin/activate
export PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"   # macOS Docker Desktop CLI, if not on PATH
rr doctor                                    # git, Docker, SIE_API_KEY present (the key itself is never printed)
set -a; . ../private/sie.env; set +a         # load the key into this shell only
rr sie-warmup --spend                        # one tiny reranker request; waits out a cold start (5 to 15 min)
```

`rr sie-warmup` without `--spend` shows the request and sends nothing. With `--spend` the terminal shows
`provisioning` / `loading` while SIE starts the model, then `ready` with latency and credits, or `unavailable` with
the reason. Warm-up costs go to `runs/sie-warmup.ledger.jsonl`, apart from evaluation costs.

One-time setup for the Kestra case (skip it if the `rr-gradle-plugin-mongodb` Docker volume already exists):

```bash
git clone https://github.com/kestra-io/plugin-mongodb ../workspaces/plugin-mongodb
rr prepare --repo ../workspaces/plugin-mongodb --profile profiles/kestra-plugin-mongodb/profile.toml \
  --revision d7a43e9ca97d0b07470f140fc4a6a1abb3a985ff        # the only networked step; fills the Gradle cache
```

## 1. Kestra #231: a red-to-green test that proves the wrong bug (live, autonomous, SIE)

The bug report is [kestra-io/plugin-mongodb#216](https://github.com/kestra-io/plugin-mongodb/issues/216): `Load`
stores `{"$date": null}` as a plain object instead of rejecting it. The fix is
[PR #231](https://github.com/kestra-io/plugin-mongodb/pull/231). The claim in `examples/cases/kestra-231.claim.toml`
is written from the issue text only and names no test.

```bash
K=profiles/kestra-plugin-mongodb/profile.toml
rr plan --repo ../workspaces/plugin-mongodb --profile $K --runs-dir runs/demo --case kestra-231-live \
  --claim examples/cases/kestra-231.claim.toml \
  --baseline bd7150a511f624d2f55f0251ababa6f08307cfde \
  --candidate d7a43e9ca97d0b07470f140fc4a6a1abb3a985ff --strategy sie
```

The terminal shows, in order:
- the test discovery: 123 candidate tests from the diff and the test sources;
- the SIE request: `Qwen/Qwen3-Reranker-4B`, the live request ID, latency, credits and attempts;
- the top five tests by SIE, next to BM25 and changed-first on the same pool;
- the selected test and the approval screen: exact commits, image digest, test-only overlay diff, limits and scope
  digest.

```bash
rr approve runs/demo/<run-id> --by "<name>"       # human approval, bound to the scope digest
rr run runs/demo/<run-id> --repo ../workspaces/plugin-mongodb --profile $K --report
open runs/demo/<run-id>/report.html
```

`rr run` replays the identical test twice on the commit before the fix and twice on the fix, in fresh containers
with no network. The container runs take about 6 minutes, so cut that wait in the edit and say so. The report puts
the expected failure next to the observed one and gives the verdict.

**Why red-to-green is not enough.** In the recorded run (2026-12-04), SIE and BM25 both chose
`shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper`. It failed before the fix and passed after it,
so a plain red-to-green check calls the fix verified. But its failing assertion is about a null *next to* a wrapper
(`{"$oid": ..., "x": null}`), not a wrapper *holding* `null` (`{"$date": null}`), which is what the claim reports.
Regression Replay returns **UNVERIFIED**, because the test did not fail for the reported reason.

The live ranking may choose differently. Whatever it chooses, the verdict comes from execution: VERIFIED only if the
baseline fails for the reported reason and the fix passes.

**Recorded backup**, if SIE is unavailable (`rr sie-warmup` reports `unavailable`, or `rr plan` stops with
"the sie ranking is unavailable"): open
`evidence/kestra-231-blind-sie-20261204T111441Z-096b44/report.html` and say "recorded on 2026-12-04". Show the right
test verifying in `evidence/kestra-231-blind-changed_first-20261204T101742Z-21b075/report.html` (recorded, autonomous:
the changed-first ranking chose it; still VERIFIED when re-checked under rules v2).

## 2. The four-cell check (offline, a re-analysis)

```bash
python benchmarks/recheck.py          # no keys, Docker or clones; exits 1 on any mismatch
```

The first block re-evaluates the two recorded #231 replays under both claims from the issue: a null *inside* a
wrapper and a null *beside* one. Only the diagonal is VERIFIED. Say that this is a re-analysis of two recorded replays,
not four new runs, and that the verifier itself used to accept the bottom-left cell (beside claim, inside test); rules
v2 fixed that. The same matrix is on the [dashboard](https://diyaavirmani.github.io/regression-replay/#story-problem). The rest of the output re-checks all 11 recorded
replays from their original JUnit XML and compares Regression Replay with a plain red-to-green check on the controls.

## 3. Kestra #208: SIE picks the right test (recorded, autonomous, SIE)

Open `evidence/kestra-208-blind-sie-20261204T111447Z-483061/report.html`. The SIE panel shows the model, the 94 ranked
tests, the top raw scores (not probabilities), latency, tokens and credits, and whether execution supported the
choice. SIE chose the test that loads 7,000 documents. It failed on the baseline because the size warning was missing,
passed on the fix, and was recorded **VERIFIED** (rules v1). Say what changed since: the approved claim's only
condition was the word `warn`, which rules v2 no longer accept as evidence, so the re-check lists this run as
UNVERIFIED and names the missing evidence. A claim revised afterwards to quote `store: true` matches it, but that is
retrospective, not an approved run. The scope is plugin behaviour (the warning and the returned rows), not queue
acceptance on a running server.
`evidence/kestra-208-guided-20261204T095727Z-efef6a/report.html` shows the retry path, which is a separate run. A first
test that passed on both commits (NOT_DEMONSTRATED) led the agent to propose one alternative, which a person approved
and which was recorded VERIFIED (UNVERIFIED under rules v2, for the same reason).

## 4. Humanize #479: the frozen holdout (recorded, autonomous)

Open `evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.html`. The code was frozen at `b9e5def` and the
label committed at `9071db6` before any #479 ranking existed. The test failed twice with `OverflowError` before the fix
and passed twice after it, and the imported module hashes equal each revision's Git blobs. BM25 chose it, and it is
still VERIFIED under rules v2. A later SIE-led run chose the same test; it is labelled `post-freeze`, a reproduction
rather than a second holdout, and it is left out of the headline figures.

## 5. Audit trail and a blocked unsafe action (live)

```bash
rr demo-blocked --runs-dir runs/demo
tail -n 5 runs/demo/<run-id>/audit.jsonl
```

Even with an approval bound to the exact push scope, the push to `main`, the force push, the production-code edit and
the Docker-socket request are all denied, and no container is started. Every permitted and denied action is in the
run's `audit.jsonl`.

## 6. The measured numbers (recorded)

In `evidence/index.html` ("Verifier comparison" and "Test selection and SIE usage") and in the output of step 2:
- On the same recorded runs, Regression Replay made 0 false verifications on 4 control attempts (3 distinct
  control tests); a plain red-to-green check made 2. Re-checked under rules v2, it still makes 0.
- Rules v2 are stricter: 3 of the 7 recorded VERIFIED attempts stay VERIFIED (2 of the 4 real fixes). The other 4
  abstain as UNVERIFIED because their approved claims named no specific condition. The recorded verdicts are kept.
- SIE and BM25 chose the same top test on all 5 queries, so selection accuracy is tied. Verification accuracy is
  what differs.

## Optional: the V2 investigation (recorded)

`evidence/v2/click-3030/after_merge/report.html`: from one merged PR to which related issues can be closed, with
the SIE activity trace. [`docs/sie-3085.md`](sie-3085.md) shows why issue #3085 was reviewed at all: PR #3030 does
not link it, BM25 put it at rank 21 of 61, and SIE's reranker put it at rank 3 of the 18 shortlisted reports (a raw
score, not a probability). Its reporter had closed it as a duplicate of #3084; the replay found a behaviour change,
so the recommendation is to review that closure. See the V2 section of the README.

## Without a key

`rr plan ... --strategy bm25` runs the same flow with no SIE request and no credits.
