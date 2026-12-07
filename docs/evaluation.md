# Evaluation

The results table in the [README](../README.md#results) is generated from `benchmarks/results/` by
`python benchmarks/evaluate.py readme`. `tests/unit/test_readme_numbers.py` fails if the README, the results files
and the exported evidence disagree, or if any stored verdict differs from the verdict recomputed from its side results.

## Cases

| Query | Fix | Role | Baseline → candidate |
| --- | --- | --- | --- |
| `kestra-231/null-wrapper` | [plugin-mongodb #231](https://github.com/kestra-io/plugin-mongodb/pull/231): an Extended JSON wrapper holding `null` must fail with the record and field | main | `bd7150a5` → `d7a43e9c` |
| `kestra-231/null-sibling` | same PR, the neighbouring symptom (null next to a wrapper); ranking only | main | same |
| `kestra-208/json-size` | [plugin-mongodb #208 review](https://github.com/kestra-io/plugin-mongodb/pull/208#issuecomment-6521679225): the size warning must measure JSON, not BSON | main | `c2c38c8b` → `69195f1d` |
| `humanize-354/fractional` | [humanize #354](https://github.com/python-humanize/humanize/pull/354): `fractional(2.9999999)` | development | `e1a5c7c9` → `08cf2c30` |
| `humanize-479/far-future` | [humanize #479](https://github.com/python-humanize/humanize/pull/479): `naturaltime(datetime(9999, 12, 31))` raised `OverflowError` | holdout | `d16e6352` → `318888db` |

`benchmarks/cases.json` lists the inputs the agent receives: the claim file, the profile and the SHAs. Claims were
written from the public issue or PR text and contain no test names. The answers are in `benchmarks/labels.json`.
Product code never reads that file, and `tests/unit/test_isolation.py` enforces this along with the rule that no
labelled test name appears in a claim or profile.

## What is measured

- **Top-1 selection** (`evaluate.py rank`): for each query, each strategy ranks the same frozen pool with the same
  query text. A hit means the top-ranked test is a labelled acceptable test. Main, development and holdout cases are
  reported separately.
- **Replays** (`evaluate.py metrics`): each executed attempt in `benchmarks/runs.json` is read from `evidence/`.
  - *Blind first attempts verified*: the strategy chose the test. Only main cases count, and a blind choice of a
    labelled control stays in the denominator.
  - *False verifications on controls*: any executed attempt whose test is a labelled control, meaning one that should
    not verify the claim.
  - *Alternative rescue*: the runs whose first attempt passed on both commits and whose proposed alternative was
    approved and executed. A proposed alternative that never ran is counted separately.
  - *Execution time*: the sum of all repeats on both commits. *Total time*: wall clock from the request to the
    VERIFIED decision, including time spent waiting for a human approval.
- **Verifier comparison** (`evaluate.py verifiers`): see below.

## Verifier comparison

`red_to_green` in `benchmarks/evaluate.py` is a plain red-to-green check. It exists for evaluation only, and the
product never imports it. It applies the same identity, validity and repeat-consistency checks as `verify.decide`. It
then accepts any attempt whose baseline repeats all failed and whose candidate repeats all passed. The only difference
is that it ignores whether the baseline failure matches the reported symptom.

Both rules are applied to the same recorded runs at two levels:

- **Attempt level**: every executed attempt in `benchmarks/runs.json`.
- **Distinct level**: one example per claim query, selector, baseline SHA, candidate SHA and test-file SHA-256.
  Repeated executions of the same test for the same claim, such as the BM25-led and SIE-led #231 runs, count once. If
  the executions of one example disagreed, it would be reported as `MIXED`.

The output is `benchmarks/results/verifier_comparison.{json,md}`, and the README table is generated from it. It is a
description of what each rule says about the same small set of runs, not a measured improvement rate.

## Accounting rules

- **Verified executions**: every VERIFIED attempt. The headline figure leaves out runs whose registry role is
  `post-freeze`, and the totals are broken down by role (main, development, holdout, post-freeze).
- **Distinct fixes verified**: the upstream fixes (PRs) with at least one VERIFIED attempt, excluding post-freeze runs.
- **Controls**: control attempts are counted per executed attempt. Distinct control tests use the deduplication rule
  above. Both counts are reported.
- **Selection denominators**: the two #231 queries come from one PR, so the main cases are 3 queries from 2 PRs. All
  5 queries cover 4 PRs. The README states both counts.
- **SIE usage**: each recorded response is counted once. The details are in
  [SIE integration](sie-integration.md#cost-accounting).
- **Median execution time**: computed per repository over verified attempts, excluding post-freeze runs.
- **Re-checked verdicts**: [`benchmarks/recheck.py`](../benchmarks/recheck.py) recomputes every attempt under rules v2
  against the claim that was approved for it. Recorded verdicts are never overwritten; both are reported side by side,
  with the same denominators. A match under a claim revised after the run is reported as retrospective and is not
  counted. The #231 four-cell matrix and the synthetic fixture are challenge cases, reported apart from the
  benchmark.

`tests/unit/test_benchmark_math.py`, `test_verifier_baseline.py` and `test_readme_numbers.py` check these rules against
synthetic rows and against the committed evidence.

## Development history (disclosed)

These changes were made after seeing case results. All of them happened before the holdout freeze.

1. **#354, number tokens.** BM25 dropped minus signs, so `-2.9999999` tied with `2.9999999`, and the ID tie-break
   picked the negative case. Number tokens became sign-aware, and the report's input text check (now called text
   overlap) became boundary-aware. The
   first plan was superseded before approval and never ran. For that reason #354 is a development case.
2. **#231, assertion terms.** The control run (a test that should pass on both commits) correctly ended
   NOT_DEMONSTRATED. Its proposed alternative was the null-sibling test, because the retry terms came from the issue
   title, which names both symptoms. Two changes followed:
   - `assertion_terms` now also constrain `missing_exception` claims, and claim v2 quotes `$date`/`$numberLong` from
     the issue.
   - Retry terms come from the claim-specific fields.

   That alternative was never approved or run. The guided run was recorded VERIFIED under claim v1, which names no
   condition, so rules v2 abstain on it (UNVERIFIED). Its evidence matches claim v2, which
   [`recheck.json`](../benchmarks/results/recheck.json) reports as retrospective and does not count.
3. **Runner fixes** that do not affect selection or verdicts: lowercase service network names (a crash before any
   container started is preserved in the #208 evidence), ANSI stripping in JUnit messages, and cleaner CLI errors.

## Holdout protocol (humanize #479)

1. The code was frozen at `b9e5def` and pushed. No #479 ranking or replay existed before that commit.
2. The label was set from the regression test that `318888db` adds, matched to the claim's input
   `datetime(9999, 12, 31)`, and committed at `9071db6` before ranking. The two added `timedelta(days=-800_000)`
   parameters exercise an input the claim does not name, so they are not acceptable.
3. The plan was blind with BM25 (SIE was unavailable). Changed-first and BM25 agreed, so one replay ran, with approval.
4. The first result is final. Any later change is development, and any later #479 run would be labelled as such.
5. When the SIE key became available, SIE ranked the frozen #479 pool. Discovery, ranking and verification code was
   unchanged since `b9e5def`; only report rendering had changed. SIE chose the same test, and an SIE-led run of it is
   registered with the role `post-freeze`. It reproduced the result, and it is kept out of the holdout and headline
   numbers.

## Reproducing

```bash
python benchmarks/evaluate.py rank --work .. --include-holdout   # needs workspaces/ clones; Docker for Python collection
python benchmarks/evaluate.py metrics                            # reads benchmarks/runs.json + evidence/
python benchmarks/evaluate.py verifiers                          # prints the verifier comparison
python benchmarks/evaluate.py reports                            # re-renders evidence/*/report.{json,md,html}
python benchmarks/evaluate.py readme                             # rewrites the README results block
python benchmarks/evaluate.py index                              # rewrites evidence/index.html
# with SIE_API_KEY exported in this shell (never on the command line or in a file inside the repository):
python benchmarks/evaluate.py rank --work .. --include-holdout --append   # appends a ranking run that includes SIE
```

Pools are cached in `benchmarks/results/pools/` with their fingerprints, so each strategy ranks byte-identical
candidate text.
