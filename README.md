Workflow: Maintainers manually check whether a regression test in a bug-fix pull request would actually have caught the original bug.
Input: A bug report or review comment, a repository profile and two commit SHAs (before and after the fix).
Action: An agent discovers existing tests from the diff, ranks them with a Superlinked SIE reranker (compared against changed-first and BM25 on the same pool), waits for human approval, runs the identical test on both commits in disposable network-isolated containers, and retries one alternative when the first test cannot tell them apart.
Proof: Execution evidence verified all 4 real fixes tried (Kestra plugin-mongodb and Humanize, including a frozen holdout); on 4 control attempts covering 3 distinct tests it gave 0 false verifications, where a plain red-to-green check gave 2; every report lists what it does not prove.

# Regression Replay

**Superlinked × Geek Room Infer-a-Thon 2026 · Track 2, Agentic Engineering**

A green check on a bug-fix pull request does not tell a reviewer whether the regression test would have caught the
original bug. Regression Replay answers that question with execution evidence. It finds an existing test, runs the
*identical* test on the commit before the fix and the commit with it, and reports **VERIFIED** only when the baseline
fails *for the reported reason* and the candidate passes. Any other outcome is labelled exactly:

| Verdict | Meaning |
| --- | --- |
| **VERIFIED** | the baseline failed with the claimed symptom, and the candidate passed the identical test |
| **NOT_DEMONSTRATED** | the test passed on both commits, so it cannot detect the bug (the agent may try one alternative) |
| **STILL_FAILING** | both commits fail with the claimed symptom |
| **POSSIBLE_REGRESSION** | the baseline passed, and the candidate fails with the claimed symptom |
| **UNVERIFIED** | invalid, inconsistent or non-matching evidence, so no claim is supported |
| **BLOCKED** | the policy refused the action before anything was launched |

## How it works

```
claim + profile + 2 SHAs → discover tests → rank (changed_first | bm25 | sie) → plan
      → human approval (bound to a scope digest) → replay baseline & candidate in fresh containers
      → JUnit XML → deterministic verdict → one alternative after pass/pass → report + audit trail
```

- **Discovery** reads the diff and the test sources. Java uses a brace-matching scanner for JUnit 5. Python uses
  `ast` plus a sandboxed `pytest --collect-only` for exact parameter IDs.
- **Ranking**: all three strategies get the same query and the same candidate text, over the same frozen pool. A
  failed SIE call is recorded, and the agent never falls back to another strategy silently.
- **Replay**: snapshots come from `git archive` and are copied in with no bind mounts. Containers run with
  `--network none` (or an internal network holding only a MongoDB service), `--cap-drop ALL`, no Docker socket, CPU,
  memory and PID limits and a host-side timeout. Dependencies are prepared once in a separate networked step and then
  used offline.
- **Verification** is a fixed decision table over parsed JUnit XML. It checks for stale or missing XML, the wrong
  test, skips and exit-code mismatches. For Python it also checks that the imported module's hash equals the Git blob
  of that revision. A language model never decides a verdict.

Details: [architecture](docs/architecture.md) · [verification](docs/verification.md) ·
[SIE integration](docs/sie-integration.md) · [evaluation](docs/evaluation.md) · [demo](docs/demo.md) ·
[limitations](docs/limitations.md)

## Results

The cases are real upstream fixes, replayed at their real commits:
[Kestra plugin-mongodb #231](https://github.com/kestra-io/plugin-mongodb/pull/231),
[#208](https://github.com/kestra-io/plugin-mongodb/pull/208#issuecomment-6521679225),
[Humanize #354](https://github.com/python-humanize/humanize/pull/354) (development case) and
[Humanize #479](https://github.com/python-humanize/humanize/pull/479) (holdout). Every row below is backed by the
exported run in [`evidence/`](evidence), with its JUnit XML, logs, plan, approvals and audit trail.

**Start with the evidence overview**, [`evidence/index.html`](evidence/index.html). It shows the featured cases, the
guided retry, both comparisons, the blocked action, the limitations and every run, with links to each report and its
raw records. It is a static page with no external resources. GitHub shows HTML as source, so open it from a clone:
`open evidence/index.html` on macOS, `xdg-open evidence/index.html` on Linux, or
`python -m http.server -d evidence 8000` and then visit `http://localhost:8000/`.

[![Evidence overview: results at a glance, featured cases and verdicts](docs/img/index.png)](evidence/index.html)

Each run's `report.html` is self-contained too. Report screenshots:
[#231 chosen by SIE, refused](docs/img/report-231-sie.png), [#208 chosen by SIE](docs/img/report-208-sie.png),
[#208 with its guided retry](docs/img/report-208.png), [#479 holdout](docs/img/report-479.png),
[#231 BM25 UNVERIFIED](docs/img/report-231-bm25.png), [blocked actions](docs/img/report-blocked.png),
[dark mode](docs/img/report-479-dark.png) and [phone width](docs/img/report-479-mobile.png).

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

How to read this:

- **The sample is small.** These are counts from 4 real fixes, not benchmark rates. The verifier comparison is
  descriptive: it shows what each rule says about the same recorded runs, not a general improvement rate.
- **The #479 holdout was frozen.** The code was frozen at `b9e5def`, and the label was committed at `9071db6` before
  any #479 ranking existed. That first result is final. A later run led by SIE, which chose the same test, reproduced it
  and is labelled `post-freeze`.
- **#354 is a development case.** BM25's number tokens were made sign-aware after it picked `-2.9999999` there. That
  plan was superseded before approval and never ran. #354 is kept out of the main-case numbers.
- **The #208 retry was operator-guided.** The operator chose the ordinary 1,100-row test first, to exercise the retry.
  It passed on both commits (NOT_DEMONSTRATED). The agent then proposed the 7,000-document ObjectId/date test, which
  verified. In blind mode all three strategies rank that test first, and the SIE-led blind run verified it on its first
  attempt.
- **On #231, BM25 and SIE both picked a sibling test** about a neighbouring bug from the same issue, and SIE gave it its
  highest score. It failed before the fix and passed after it, but its failing assertion is not about the claimed `$date`
  symptom. Regression Replay returned UNVERIFIED both times. A plain red-to-green check would have called both runs VERIFIED,
  and those two runs are the only place the two rules disagree. These two attempts are one distinct control test run twice,
  not two independent examples. The claim's `$date`/`$numberLong` terms, quoted from the issue, were added after an earlier
  control run exposed this risk (see [evaluation](docs/evaluation.md)). The comparison therefore depends on a claim written
  with the reported observable.
- **The blind first-attempt counts have different denominators.** On #231, each strategy's choice was replayed. On
  #208, all three strategies chose the same test, so it was replayed once, with SIE as the primary strategy.
- **On these cases, SIE ranked no better than BM25.** It chose the same top test as BM25 on all 5 queries, which
  cover 4 PRs ([SIE integration](docs/sie-integration.md) lists its latency and cost).
- **The headline numbers leave out the post-freeze reproduction.** It is counted only in "verified executions in total".

## Safety

- The agent can call only the tools in an allow-list (`src/regression_replay/policy.py`). `prepare_workspace` and
  `execute_test` need a human approval bound to the SHA-256 of the exact scope: selector, overlays with their diffs
  and hashes, image digest, limits and services. Any change to that scope needs a new approval.
- `push_branch`, `force_push`, `open_pull_request`, `modify_production_code`, `run_shell`, `mount_host_path` and
  `use_host_docker_socket` are denied even with an approval. `rr demo-blocked` demonstrates this with an approval
  bound to the exact push scope present. All four requests are denied, and zero workers launch
  ([evidence](evidence/blocked-push-20261204T104424Z-1e1696)).
- Overlays may only touch test roots. Production code is never edited to make a test pass.
- Every authorisation, permitted or denied, goes to an append-only `audit.jsonl` with secret-like values scrubbed.

## Quick start

Requirements: Python 3.11+, Git and Docker. Docker is needed to collect Python tests and to replay, but not for the test suite.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q        # offline product tests: no Docker, network or keys
rr doctor
rr demo-blocked            # policy demonstration, launches nothing
```

A replay, using Humanize #479 as the example:

```bash
git clone https://github.com/python-humanize/humanize ../humanize
P=profiles/python-humanize/profile.toml
rr prepare --repo ../humanize --profile $P --revision 318888db38ac12e5aaf3144546a11b8ebe60555d   # networked, fills the cache
rr plan    --repo ../humanize --profile $P --claim examples/cases/humanize-479.claim.toml \
           --baseline d16e6352c9785c5ab86de0133222bd22e89b0db2 \
           --candidate 318888db38ac12e5aaf3144546a11b8ebe60555d --strategy bm25
rr approve runs/<run-id> --by "Your Name"     # shows the test, overlay diff, digest and limits
rr run     runs/<run-id> --repo ../humanize --profile $P --report
open runs/<run-id>/report.html
```

To use SIE, export `SIE_API_KEY` in the shell that runs `rr plan --strategy sie`, then follow
[docs/sie-integration.md](docs/sie-integration.md). To recompute the evaluation from the committed evidence, see
[docs/evaluation.md](docs/evaluation.md).

## Upstream projects

The replayed fixes and their tests belong to their authors:
[kestra-io/plugin-mongodb](https://github.com/kestra-io/plugin-mongodb) (Apache License 2.0) and
[python-humanize/humanize](https://github.com/python-humanize/humanize) (MIT). This repository contains no copy of
their repositories. It holds commit references and claims written from the public issues and PRs. The evidence
bundles include excerpts of their test sources (overlay diffs and the test text that was ranked), JUnit XML and logs,
all under the upstream licenses. `profiles/kestra-plugin-mongodb/MongoDbContainer.java` is a replacement test fixture
derived from the upstream fixture, and it keeps the same public API.

## License and permission

Released under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example.
