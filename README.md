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

## Superlinked SIE Integration

Superlinked SIE does the language work in both versions; every decision that follows from it is deterministic and
recorded. All SIE calls go through one layer (`src/regression_replay/investigate/sie.py` for V2,
`src/regression_replay/ranking.py` for V1). Each call becomes a row in the SIE activity trace shown in every V2
report: capability, model, stage, items in and out, tokens and credits as SIE reports them, latency, request ID,
mode (live, recorded, plan, off) and what the result changed.

| Model | Capability | Workflow stage | Input | Output | Engineering decision | Implementation link |
| --- | --- | --- | --- | --- | --- | --- |
| `Qwen/Qwen3-Reranker-4B` | Rerank (`POST /v1/score`) | V1 test ranking; V2 `discovery.rerank` and `execution.test_matching` | the claim and candidate tests (V1); the PR and shortlisted issues, or a data record and the PR's tests (V2) | one relevance score per item, mapped back by `item_id` | V1 ranks the frozen pool against changed-first and BM25. V2 marks an issue "semantically similar" at 0.50 or more (the cookbook default, not tuned); below that, or on any SIE failure, BM25 is used and labelled | [`ranking.py`](src/regression_replay/ranking.py), [`discovery.py`](src/regression_replay/investigate/discovery.py) |
| `Qwen/Qwen3-Embedding-4B` | Dense embedding (`POST /v1/encode`) | V2 `discovery.recall` | the PR (as a query) and every candidate issue from search and the time window | one vector per text | Cosine similarity picks a 15-issue shortlist for the reranker, so reports that share no keywords with the code still reach it | [`discovery.py`](src/regression_replay/investigate/discovery.py) |
| `fastino/gliner2-large-v1` | Structured extraction (`POST /v1/extract`, `output_schema`) | V2 `extraction.fields` | the first 1,600 characters of each investigated report | component, observed, expected, trigger, versions | A value is kept only if it appears verbatim in the report; kept values fill empty fields as `inferred`. HTTP 500 on an empty result (a documented quirk) falls back to the deterministic extractor | [`workflow.py`](src/regression_replay/investigate/workflow.py) |
| `fastino/GLiNER2.5-Decide` | Classification (`POST /v1/extract`, choice question) | V2 `classification.stance` | maintainer comments, with quoted text removed | a probability for disputes, fixed, confirms bug, asks for information, other | It can only add caution: "disputes" at 0.5 or more adds a clarification question. It never supports closing an issue | [`workflow.py`](src/regression_replay/investigate/workflow.py) |

Considered and not used: `Qwen/Qwen3Guard-Gen-4B` for screening untrusted text. No model output is executed or
acted on as an instruction (untrusted text is only parsed), so a guard model would not change any decision.

**Status.** All four models are implemented and were measured with live calls (88 requests, listed in the ledger).
None is waiting for live evaluation and none is experimental. To reproduce without spending credits, the command
in the V2 section replays the sanitized recordings in `evidence/v2/<case>/sie/` (only SIE's `x-*` timing and
credit headers are kept). For Click it rebuilds the approved plan with the same scope digest. `python
benchmarks/v2/evaluate.py` reruns the with-SIE and without-SIE comparison. A live run needs `SIE_API_KEY` in the
environment, `--sie live` and a budget approved with `rr sie-approve --budget <file>`. Without SIE (`--sie off`, or
any SIE failure) discovery falls back to BM25 and extraction to the deterministic rules, and each fallback is
labelled.

**How SIE changed V2 decisions** (measured; the with-SIE and without-SIE reruns replay the recorded live responses,
see [`benchmarks/v2/results.json`](benchmarks/v2/results.json)):

- **It widened discovery on Click #3030.** Dense recall plus rerank added four reports opened after the merge that
  the PR does not link: #3085 (0.99), #3084 (0.96), #3069 (0.94) and #3071 (0.88). None of them is reachable
  without SIE. #3085 mattered: running it showed that #3030 itself changed the behaviour that issue reports (see
  the V2 results below).
- **It narrowed discovery on Humanize #479.** SIE kept #524 (1.00) and left out the labelled distractor #423, which
  BM25 includes. It also left out target #534, which BM25 finds. With SIE, 1 of 2 targets and no distractor;
  without SIE, 2 of 2 targets plus the distractor.
- **It missed things too.** The reranker scored the linked Click target #3024 at 0.23; it is investigated only
  because the PR links it. On Kestra, SIE test matching chose the wrong PR test for both labelled records (0 of 2),
  where BM25 chose the right one (2 of 2). Test matching stays advisory.
- **Extraction and stance changed no decision.** GLiNER2 extraction filled no field in any current investigation.
  Grounded values only repeated what the deterministic extractor already had. 4 of 21 live calls returned errors
  and fell back to the deterministic extractor; the two whose records survive are HTTP 500, the documented quirk. GLiNER2.5-Decide made 47 live classifications. In the current
  investigations none scored "disputes" at 0.5 or more, so it added no question. One recording from the first live
  Click run scores 0.65. That run's investigation record was replaced when the selection rule changed (see the
  disclosures below), so which comment it refers to is not in the current evidence.
- **Spend.** 88 live requests under an approved budget of 150 requests and 2,000 estimated credits, all in the
  ledger [`evidence/v2/sie-budget.ledger.jsonl`](evidence/v2/sie-budget.ledger.jsonl). SIE reported 880 credits
  across the 84 recorded responses (about $0.009 at $0.00001 per credit); the pre-call estimate was 916. Every
  rerun since then replays recordings and sends nothing.

## V2: can we close this issue?

V2 starts from a merged pull request URL. It reads the PR and its related issues (read-only), finds related reports
(explicit links, bounded search and SIE ranking), extracts each report's scenario with provenance, runs typed
test-only experiments on exact commits after human approval, and recommends an action per issue with a draft reply
that is never posted. Details: [docs/v2.md](docs/v2.md).

```
rr investigate https://github.com/pallets/click/pull/3030 --repo ../workspaces/click \
   --profile profiles/pallets-click/profile.toml --out /tmp/rr-click-3030 \
   --versions 8.2.1,8.2.2,8.3.0,8.3.1 --sie recorded --sie-store evidence/v2/click-3030/sie \
   --snapshots evidence/v2/click-3030/github --offline
```

### V2 results (development cases, not holdouts; kept separate from the V1 numbers below)

The labels in [`benchmarks/v2/labels.json`](benchmarks/v2/labels.json) were frozen (commit 1913425) before any
live SIE call or execution. The same three cases were also used to develop the extraction and selection rules,
so these are development scores. Dashboards: [Click](evidence/v2/click-3030/after_merge/report.html) ·
[Humanize](evidence/v2/humanize-479/after_merge/report.html) ·
[Kestra](evidence/v2/kestra-231/after_merge/report.html) (screenshots:
[Click](docs/img/v2-click-3030.png), [Humanize](docs/img/v2-humanize-479.png), [Kestra](docs/img/v2-kestra-231.png)).

| Case | Execution (approved plan, network none, 2 repeats) | Labelled issue actions matched | Notes |
| --- | --- | --- | --- |
| Click #3030 | 20 runs: 10 exact commits × 2 | 4 of 4 | closure supported for #3024, #3025, #3050; #3054 needs clarification |
| Humanize #479 | 10 runs: 5 exact commits × 2 | 1 of 2 | #524 needs clarification; #534 was not investigated because SIE left it out; the PR's 3 scenarios are RESOLVED_FOR_SCENARIO and its 4 controls PRESERVED |
| Kestra plugin-mongodb #231 | not executed by V2 (Java; V1 runs its tests) | none labelled | #216 found; V1 verdicts shown as historical and unchanged: blind-sie UNVERIFIED, blind-bm25 UNVERIFIED, blind-changed_first VERIFIED |

| Discovery (after merge) | with SIE | without SIE |
| --- | --- | --- |
| Click #3030 | 4 of 4 targets, plus 4 unlinked post-merge reports | 4 of 4 targets |
| Humanize #479 | 1 of 2 targets (#534 left out), distractor left out | 2 of 2 targets, distractor #423 included |
| Kestra #231 | 1 of 1 | 1 of 1 |

From the at-merge perspective only issues that already existed can be found: Click 2 of 2 (#3050 and #3054 were
opened later), Humanize 0 of 0 (both targets were opened later), Kestra 1 of 1. The leakage check found nothing
after the cutoff in any of the 6 at-merge runs. Rerunning with recordings reproduces the live selection and
experiments for all three cases. On Kestra one call has no recording: it is the GLiNER2 call that returned HTTP
500 live, and errors are not recorded. No run showed disagreeing repeats. Intermittent handling is exercised
only by synthetic unit tests (kestra-io/kestra#20852 was not reproduced).

**Findings worth a maintainer's attention:**

- **Click #3085** (not labelled; found only with SIE). The scenario I extracted from the report (option omitted)
  behaved the same on every version, so it is NOT_REPRODUCED: the extractor chose the wrong invocation. Its
  control (`--name` passed without a value) returned `'Flag'` on 8.2.1, 8.2.2 and the PR's parent commit. On
  #3030's merge commit, 8.3.0 and 8.3.1 it exited 2 with `Error: Option '--name' requires an argument.`, which is
  what #3085 reports. The dashboard raises "Review a behaviour change introduced by the PR".
- **Click #3054** needs clarification. It returns `None` on 7.1.2, 8.0.1 and 8.2.1, and `'False'` (a string) from
  8.2.2 on, including the fix, and a maintainer disputes what the expected behaviour should be. In the contrast
  with #3050, changing only `default=False` changes the result on every tested version that has the fix.
- **Humanize #524** needs clarification. An `inf` input raises `OverflowError: cannot convert float infinity to
  integer` on every tested version, including 4.17.0, so #479 does not change it. The `nan` controls are
  preserved.
- **Backport.** Click 8.2.2 reproduces all 4 resolved scenarios and does not contain the fix; 8.3.0 and 8.3.1 are
  verified. Humanize 4.15.0 and 4.16.0 reproduce the PR's 3 scenarios; 4.17.0 is verified. No support policy was
  supplied, so support status is "unknown" and backporting is a human decision. Draft replies are local files and
  are never posted.

**Disclosures.**
- **Selection rule revised.** The first live Click run's selection let SIE-similar post-merge reports crowd out
  #3024 and #3025. I changed selection to alternate between post-merge and linked issues and investigated again.
- **Humanize run 1 superseded.** Run 1 is kept unchanged in
  [`after_merge-run1`](evidence/v2/humanize-479/after_merge-run1/report.html). Its #524 observations were invalid
  because the renderer stamped the wrong spec digest. The bug was fixed and the corrected plan was approved again
  and re-run.
- **Outcome rules added after seeing the Click run.** Three generic, unit-tested rules: a control that changes
  between the PR's parent and its merge commit is named, a closure needs preserved controls, and NOT_REPRODUCED
  or NEEDS_CLARIFICATION scenarios are left out of backport tallies. None of them changed a labelled action.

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
  `--network none`, or, when a test needs MongoDB, a per-run Docker `--internal` network that only the test
  container and its MongoDB service container join (no route to the host network or the internet; both are
  removed after the run). Test containers get `--cap-drop ALL`, no Docker socket, CPU,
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
`open evidence/index.html` on macOS, `xdg-open evidence/index.html` on Linux, or serve the repository root with
`python -m http.server 8000` and visit `http://localhost:8000/evidence/`. Serve the root, not `evidence/`: the
overview links to `../docs` and the V2 dashboards, which a server rooted at `evidence/` cannot reach.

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
