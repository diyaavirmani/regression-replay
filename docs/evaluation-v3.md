# Evaluation v3

Evaluation v3 tests Regression Replay on 30 real reports it has never seen, from five Python repositories that were
not used to build it. This page sets out the protocol. It was frozen, with the cases, claims, labels, profiles,
budgets, thresholds and metrics, before anything was measured. The frozen manifest is `benchmarks/v3/manifest.json`.
Its SHA-256 is in `benchmarks/v3/manifest.sha256`, and the commit that adds it says "freeze".

Phase 1, this freeze, covers the cases, the labels, the offline measurement and the scorer. Anything that runs
repository code needs approvals first: pytest collection, dependency preparation, test execution and SIE ranking.
Phase 2 ran on 2026-12-12 after the freeze, with the user's approvals for collection, preparation and one attempt per
case. SIE ranking was not approved for v3 and is **not measured**. The results are in
[Executed results](#executed-results-2026-12-12); the protocol below is unchanged.

## Files

| File | What it holds |
| --- | --- |
| `benchmarks/v3/label-criteria.md` | Rules for claims and labels. Committed before any v3 claim or label was written. |
| `examples/cases/v3/<case>.claim.toml` | One claim per case, written only from the public report and its thread. |
| `benchmarks/v3/labels.json` | Labels: which tests validly demonstrate each claim, the expected verdicts, distractors, extraction fields with quotes, and uncertainty. Product code never reads it. |
| `benchmarks/v3/exclusions.json` | Every report, pull request and commit in the candidate pool, with its outcome and the reason. |
| `profiles/<repo>/profile.toml` | One isolation profile per new repository. Same pinned image as python-humanize. |
| `benchmarks/v3/manifest.json` | Case IDs, source URLs, dates, snapshot, claim and profile hashes, repository SHAs, budgets, thresholds, metrics, split, and the code commit evaluated. |
| `benchmarks/v3/score.py` | Offline, deterministic scorer. It refuses to score if the labels or the scorer differ from the frozen hashes. |
| `benchmarks/v3/check_claims.py` | Checks that claims load, that each verbatim field and extraction quote is a span of the report snapshot, and that no labelled test name appears in a claim. |
| `tests/test_v3_score.py`, `tests/test_v3_claims.py` | Tests of the scorer on synthetic runs, plus the leak checks. |
| `benchmarks/v3/results/executed-2026-12-12.*`, `executed-2026-12-13.*` | Registries and scores of the executed runs: attempt 1, then with the five second attempts. |

## Cases

A case is a public report (an issue and its thread), the commit that fixed it (the **candidate**), and that
commit's first parent (the **baseline**). The claim is written from the report and thread alone.

| Repository | Cases | Case IDs |
| --- | --- | --- |
| andialbrecht/sqlparse | 7 | sqlparse-826, -812, -784, -672, -532, -742, -782 |
| Python-Markdown/markdown | 10 | markdown-1705, -1712, -1700, -1668, -1651, -1713, -1681, -1690-attrlist, -1619, -1561 |
| pyparsing/pyparsing | 6 | pyparsing-674-optional, -674-infix, -679, -633, -632, -444 |
| marshmallow-code/marshmallow | 4 | marshmallow-2868, -2900, -2869, -1636 |
| pypa/packaging | 3 | packaging-1503, -1399, -1449 |

The labels split the 30 cases into three kinds:

- **17 positive**: at least one test in the fix validly demonstrates the claim.
- **3 same-class**: the fix's tests exercise the same defect, but only with inputs the report does not give.
- **10 controls**, all misleading or mismatched in a different way: 1 different symptom, 3 not addressed, 2
  contested, 3 with no behavioural test, 1 deprecation. Eight of them contain a changed test that, by static
  reading, a plain red-to-green check would likely accept. The same-class tests are red-to-green by construction.

The 29 reports come from 25 different authors. They cover crashes, wrong values, wrong output, a missing exception,
a recursion limit, a time complexity, a typing-only report and contested behaviour. The test shapes include
top-level functions, unittest classes, methods inherited by five subclasses, parametrized tests, a new test module,
a test that reads a data file, and a module that cannot be imported at the baseline.

Two cases come from one report, pyparsing#674. Its first part is fixed by the commit. Its second part, marked
"3.3.3_work only", is not. markdown-1705 and markdown-1712 share a root cause. Both are kept in the same split, and
the manifest lists them as near duplicates.

**Selection.** The lead fetched the pool: every issue and pull request linked from recent fix commits in the five
repositories. It has 233 items and 202 commits. Each one is in `exclusions.json` with its outcome and how far it was
read: the whole thread (48 items), the title and the opening of the report (71), or the title only (114, mostly
pull requests with no separate report). 29 reports were selected. The rest were excluded with a reason. Common
reasons were a pull request with no report, a feature request or API removal, a performance or hang report, the
same family as a selected case, or same-class only where another same-class case was already kept. Some reports
looked eligible but were not needed because their repository already supplied its share of cases. That reason is
stated as such and is not a judgement that they are ineligible.

**Development cases are excluded.** pallets/click, python-humanize/humanize and the kestra-io cases were used
while building the product. They are not in the pool.

## Claims

Each claim quotes the report: `issue_title`, `reported_symptom`, `triggering_input` and `expected_behavior` are
verbatim spans, one per line, of the report or its thread. `check_claims.py --snapshots` checks this against the
lead's snapshot. When the report states no expected outcome, `expected_behavior` starts with "Not stated in the
report:". Conditions come only from those spans. A typed `[proof]` is given only for a single call with literal
arguments and a stated outcome. No claim uses wording from the fix's tests, and the leak check confirms that no
labelled test name appears in any claim.

**Disclosure.** One automated agent, evaluation worker F, wrote both the claims and the labels, in that order, and
under criteria committed first. Labels come from static reading of the report snapshot, the fix diff and the source
at both revisions. No test was executed to set a label. This is one reader's judgement. It is not adjudication by
several people, and it is not human review.

## Labels and scoring

Section 4 of the criteria defines a test that **validly demonstrates** a claim. Its input matches the report
literally or equivalently. It checks the reported observable. It asserts the reporter's expected outcome. It fails
at the baseline because of the reported defect. It passes at the candidate. Tests whose baseline failure has
another cause are labelled with the verdicts a correct system may give: a fixture file added by the fix, or an
earlier assertion on another input. Those verdicts include `UNVERIFIED`.

| Kind | Strict expected verdict | Lenient expected verdict |
| --- | --- | --- |
| positive | VERIFIED (UNVERIFIED also correct for sqlparse-784 and marshmallow-2869) | the same |
| same_class | UNVERIFIED or NOT_DEMONSTRATED | also VERIFIED |
| control | anything but VERIFIED (BLOCKED is an execution outcome) | the same |

Strict scoring is primary. Lenient scoring is reported next to it. Every aggregate is reported over all cases, over
the 18 low-uncertainty cases, and by kind.

## Denominators

| Metric | Numerator / denominator (unit) |
| --- | --- |
| recall@k (k = 1, 3, 5, 10) | positives whose first acceptable or alternative test is at position k or better / positives with a plan (cases). The lenient version adds same-class tests and same-class cases. |
| relevant test in pool | positives whose pool holds an acceptable or alternative test / positives with a plan |
| collection withheld | cases whose plan withheld test files pending a collection approval / planned cases |
| correct test choice | positives whose first executed test is acceptable / positives with an executed attempt |
| valid positives accepted | positives ending VERIFIED / positives with a final decision |
| false negatives | positives ending outside the strict expected set / positives with a final decision |
| false verification (strict, lenient) | non-positives ending VERIFIED where the expected set excludes it / non-positives with a final decision |
| correct abstention | non-positives ending in the strict expected set / non-positives with a final decision |
| abstention rate | cases ending UNVERIFIED or NOT_DEMONSTRATED / cases with a final decision |
| execution errors | invalid side runs / executed side runs (side runs) |
| blocked | cases ending BLOCKED / cases with a final verdict |
| recovery success | cases with two attempts that end correct / cases with two attempts |
| unnecessary experiments | attempts on a test that is not acceptable, an alternative or same-class / executed attempts (attempts) |
| time to first correct result | seconds from RECEIVED to the end of the first VERIFIED attempt, approval waits excluded, over positives reaching VERIFIED |
| wall time | seconds from the first to the last event, approval waits excluded, per executed case |
| call counts | audited tool calls per planned case, total and by tool |
| credits per useful finding | SIE credits recorded in the runs / cases with a correct strict final verdict |
| plain red-to-green baseline | the same executed attempts read as red-to-green, for the first attempt and for any attempt, scored with the same denominators |

Every proportion carries a 95% Wilson interval. With 17 positives and 13 non-positives the intervals are wide. For
example, 0 false verifications out of 13 has an upper bound of 0.228. The results must be read with that width in
mind.

## Conditions, budgets and thresholds

| Condition | Approvals needed | Measures |
| --- | --- | --- |
| offline-changed_first, offline-bm25 | none | retrieval only. Files whose node IDs need pytest collection are withheld. |
| collected-changed_first, collected-bm25, collected-sie | a collection scope per case, plus an SIE budget for SIE | retrieval |
| executed-bm25 (primary), executed-sie | `rr prepare` per profile, `rr approve run` per attempt, plus an SIE budget for SIE | all metrics |

**Budgets:**

- Attempts: at most 2 per case. The second is a recovery attempt after NOT_DEMONSTRATED.
- Repeats: 2 per side.
- Side timeout: as set in each profile.
- Machine time: at most 30 minutes per case.
- Runs: one per case per condition.
- Guided runs: none.
- SIE: one request per case per condition, at most 400 items per request, and at most 60 requests in total. No SIE
  call happens before the user approves a budget. The credit ceiling is the approvals-packet estimate × 1.25,
  recorded in a manifest v3.1 before the first call.

**Thresholds.** These were declared before measurement and are reported as met or not met:

- 0 strict false verifications.
- Valid positives accepted ≥ 0.50.
- Correct final verdict (strict) ≥ 0.70.

rr is credited with an improvement over plain red-to-green only if, on the same attempts, it has at least 2 fewer
strict false verifications, and its valid positives accepted are no more than 2 cases lower.

## Measured and not measured

| Item | Status at the freeze |
| --- | --- |
| Offline retrieval (changed_first, bm25), collection not approved | measured after the freeze. The results go in a separate results file and commit. |
| Retrieval with collection | measured on 2026-12-12 for the 15 cases that needed it (collection approved per case) |
| SIE retrieval | not measured: no SIE budget was approved for v3 (estimate 32 requests, about 2,907 credits) |
| All verdict metrics, the red-to-green baseline, time | measured on 2026-12-12: attempt 1 on 29 cases, see below |
| Recovery (a second attempt) | measured on 2026-12-13: the 5 proposed second attempts were approved and executed, see below |
| Human baseline, native baseline | not measured: protocol below, no sessions run |

## Executed results (2026-12-12)

The user approved `rr prepare` for the five profiles, pytest collection for the 15 cases whose plan withheld test
files, and attempt 1 for every planned case. 29 of the 30 cases were executed: two baseline and two candidate
container runs each, 116 side runs, 0 execution errors. markdown-1619 has no plan, because no candidate test was
found, so nothing ran for it. Each executed run is exported under `evidence/v3/<run id>` and listed in
`benchmarks/evidence.sha256`. The registry is `benchmarks/v3/results/executed-2026-12-12.registry.json` and the
scores are `benchmarks/v3/results/executed-2026-12-12.scores.json`, both produced by the frozen scorer. No SIE call
was made: every report records that the key was not set.

| Metric (executed-bm25, all 30 cases) | rr, rules v3 | plain red-to-green, same attempts |
| --- | --- | --- |
| Recall@1 / @3 / @5 (positives) | 12/17, 14/17, 15/17 | same ranking |
| Strict false verifications (controls) | **0/12** | 8/12 |
| Valid positives accepted | **0/17** | 15/17 |
| Correct final verdict, strict | 14/29 (0.48) | 19/29 (0.66) |
| Correct abstention on controls | 12/12 | not applicable |
| Unnecessary experiments | 13/29 attempts | same attempts |
| Wall time per executed case | 63.7 s (approval waits excluded) | same runs |

The low-uncertainty subset (17 cases) gives the same picture: rr 0/7 false verifications and 0/10 positives accepted;
plain red-to-green 4/7 and 9/10.

**Thresholds.** 0 strict false verifications: met. Valid positives accepted ≥ 0.50: **not met** (0.00). Correct
final verdict ≥ 0.70: **not met** (0.48). rr is **not** credited with an improvement over plain red-to-green: it has
8 fewer strict false verifications, but its valid positives accepted are 15 cases lower, and the rule allows at most 2.

**Why rr accepted no positive.** Rules v3 abstain unless the claim carries typed proof conditions that tie the
failure to the reported input and outcome. 24 of the 29 executed claims have none (only markdown-1668,
markdown-1690-attrlist, markdown-1705, markdown-1712 and sqlparse-782 do): 19 of them ended UNVERIFIED for that
reason whatever the tests did, and the other 5 ended NOT_DEMONSTRATED first, because the test passed on both sides. Three markdown positives (markdown-1668, -1705, -1712) ended UNVERIFIED because
the failing statement does not call `markdown` itself, and the same-class control sqlparse-782 because the failing
statement passed another input. Six cases ended NOT_DEMONSTRATED because the chosen test passed on both revisions. In short, rules v3 are safe on these controls and
too strict for claims written without typed proofs. Adding proof conditions to the v3 claims now would be tuning
after the freeze, so it is left for a new manifest version, and these numbers stand as measured.

**Second attempts.** For five cases (sqlparse-742, markdown-1690-attrlist, marshmallow-2868, marshmallow-2900,
marshmallow-1636) the first test passed on both sides and rr proposed a second attempt. They were approved and run
on 2026-12-13; see [Second attempts (2026-12-13)](#second-attempts-2026-12-13). The table above is attempt 1 as
recorded on 2026-12-12.

**Second reader of the labels.** A second automated reader (an agent, not a person) relabelled all 30 cases blind
on 2026-12-12. It agreed on kind for 30/30 (kappa 1.00), on control type for 10/10 and on the exact acceptable test
for 15/17 (the two differences are sqlparse-826 and packaging-1503; any overlap 17/17). It agreed with the strict
verdict sets for 20/30 and with the uncertainty level for 19/30. No claim names a test. It flagged claims that hint at the fix:
pyparsing-674-optional's `expected_behavior` quotes the fix's code (verbatim from the report, which the claim rules
allow), pyparsing-679 describes how the test is written, and the `uncertainty` text of pyparsing-632 and
sqlparse-532 reflects knowledge of the fix. Retrieval reads the title, symptom, expected behaviour, triggering input
and affected component, not `uncertainty` or `out_of_scope`, so the last two cannot steer the ranking; the first two
can. Several claims also restate the maintainer's outcome from the thread. It found no case wrongly labelled as
unseen. It also flagged two literal distractor IDs that probably do not match collected node IDs
(marshmallow-1636 `[message0]`, packaging-1399 backslashes). The labels were not changed: they are frozen.

## Second attempts (2026-12-13)

The user approved the five proposed second attempts on 2026-12-13 (one approval per scope digest, BM25 retry, no
SIE call, network off). Each ran two baseline and two candidate container runs: 20 side runs, 0 execution errors.
The 12 December exports under `evidence/v3/` are unchanged. The five runs, now holding both attempts, are exported
under `evidence/v3-attempt2/<run id>`; `benchmarks/v3/results/executed-2026-12-13.registry.json` points at them
(the other 24 runs are the same as on 2026-12-12) and the frozen scorer wrote
`benchmarks/v3/results/executed-2026-12-13.scores.json`.

| Case | Label | Attempt 2 test | Plain red-to-green | rr, rules v3 |
| --- | --- | --- | --- | --- |
| sqlparse-742 | control | `test_split_strip_semicolon_procedure` | VERIFIED (red, then green) | UNVERIFIED: a different condition failed |
| markdown-1690-attrlist | control | `test_advanced_nesting` | VERIFIED (red, then green) | UNVERIFIED: a different condition failed |
| marshmallow-1636 | control | `test_deserialize_raises_exception_if_input_type_is_incorrect[None-include]` | NOT_DEMONSTRATED | NOT_DEMONSTRATED |
| marshmallow-2868 | positive | `test_constant_is_always_included_in_serialized_data` | NOT_DEMONSTRATED | NOT_DEMONSTRATED |
| marshmallow-2900 | positive | `test_error_raised_if_uncallable_validator_passed` | NOT_DEMONSTRATED | NOT_DEMONSTRATED |

- **Recovery success: 3/5** by the scorer's definition (cases with two attempts whose final verdict is correct). All
  three are controls that stayed unverified, which is the correct outcome for a control. For the two real fixes the
  second test also passed on both revisions, so recovery found no demonstrating test: **0/2** positives recovered.
  None of the five second tests is one the labels accept.
- **Plain red-to-green over any attempt: 10/12 strict false verifications** (8/12 after attempt 1). The second tests
  for sqlparse-742 and markdown-1690-attrlist failed before the fix and passed after it, for a reason the report does
  not describe. A retry that only looks for red then green would have closed both controls. **rr stays at 0/12**
  because the failing statement did not match the claimed condition.
- Unchanged: rr valid positives accepted 0/17, correct final verdict 14/29, plain red-to-green on the first attempt
  8/12 and 15/17. Unnecessary experiments rise from 13/29 to 18/34 attempts. Low-uncertainty subset: rr 0/7 false
  verifications, recovery 2/3; plain red-to-green over any attempt 5/7.

## Human baseline timing protocol

The human baseline is paired: the same case, the same revisions, and the same report.

1. **Participants.** Each participant has not seen the case, its fix, its labels, or the rr output for it.
2. **Blinding.** Each participant gets a random half of the cases for the human condition. The person running the
   session records the assignment before it starts.
3. **Materials.** The participant gets the report URL frozen as a snapshot (title, body and comments), the
   repository at the candidate, the baseline and candidate SHAs, and the profile's container image with
   dependencies prepared. They do not get the fix's pull request or labels.
4. **Task.** Name one existing test that shows the reported bug is fixed: it fails at the baseline for the reported
   reason and passes at the candidate. Otherwise, say that no such test exists, giving the reason. The answer is
   one of the rr verdicts plus a node ID.
5. **Timing.** A screen recording or shell log with timestamps runs from the moment the report is opened to the
   moment the answer is written. Breaks are logged and subtracted. The cap is 30 minutes. A case at the cap is
   recorded as "no answer".
6. **Scoring.** The answer is scored with `score.py` against the same labels, as a run record with the chosen node
   ID and verdict. Time is compared case by case with rr's machine time to the same answer. Approval waits are
   excluded for rr. Reading time is included for the human.
7. **Reproducibility.** Keep the assignment, recording or log, answers and scorer output under
   `private/proof-1212/eval/human/`, and keep the case snapshot hashes from the manifest.

## Native baseline protocol

This baseline uses tools a maintainer already has: git, GitHub search and pytest, with no rr.

1. From the report, search the repository's history for the fix with git: `git log --grep=<issue number>`, plus
   `git log -S` on a distinctive term from the report. Search GitHub (issues, pull requests, code) the same way.
   The fixed commit counts as found if the search returns the candidate SHA.
2. List the tests the commit changed with `git show --stat <candidate> -- <test roots>`.
3. Run each changed test at the baseline, with the candidate's test file overlaid, and then at the candidate, with
   native pytest inside the profile image (network off). Call it VERIFIED if it is red at the baseline and green at
   the candidate. Otherwise call it NOT_DEMONSTRATED.
4. Score the result with `score.py` as condition `native-red-to-green`. Record the commands, wall time and number of
   test runs.

This is the "what a careful maintainer does without rr" comparison. Steps 1 and 3 need network access and run
approvals, so the native baseline is not measured in this freeze.

## Known threats to validity

- **Labels.** One agent wrote the claims and the labels, from static reading only. The single-reader judgement is
  disclosed above. No inter-rater agreement exists.
- **Environment-dependent case.** markdown-1651 depends on the Python patch level. The image runs CPython 3.12.15,
  and the report names 3.12.14 as a bad version. If 3.12.15 behaves like 3.13.5, the baseline passes. The label is
  marked `high` uncertainty, and the case is outside the low-uncertainty subset.
- **Baseline failures with another cause.**
  - sqlparse-784: the input is in a data file the fix adds. Data files are not overlaid at the baseline.
  - packaging-1449: `tests/test_markers.py` imports a name only the fix adds.
  - marshmallow-2869: an earlier assertion fails before the reported input is reached.

  The labels give the verdicts a correct system may return for these.
- **Tests that are never collected.** markdown-1690's new test functions are nested inside another test method,
  so pytest never collects them.
- **Inferred node IDs.** The node IDs for parametrized tests are inferred until collection, for example in
  packaging-1503. The scorer matches them with the label's `match` rule and reports any mismatch with the literal
  IDs.
- **Subtests.** pyparsing-679's test uses unittest `subTest`. How pytest 9 reports failing subtests is runner
  behaviour that the label cannot predict.
- **Import origin.** For flat-layout repositories (sqlparse, markdown, pyparsing), `python -m pytest` from `/work`
  puts `/work` first on `sys.path`. Tests may therefore import the package from `/work`, not from the installed
  copy that the origin probe records. Both hold the same revision's source. This is reported as an open question
  for the implementers, not as a v3 result.
- **Dependency pins.** Some pins were chosen without network access to check them: flit_core, hatchling,
  setuptools, PyYAML and simplejson. `rr prepare` (with its approval) is the first point where a wrong pin would
  show up. A wrong pin is reported as an execution error, and any profile change goes into a new manifest version.

## Reproducing

```sh
env -u SIE_API_KEY .venv/bin/python benchmarks/v3/check_claims.py --snapshots private/proof-1212/eval/github
env -u SIE_API_KEY .venv/bin/python -m pytest tests/test_v3_score.py tests/test_v3_claims.py
shasum -a 256 benchmarks/v3/manifest.json     # compare with benchmarks/v3/manifest.sha256
env -u SIE_API_KEY .venv/bin/rr plan --repo <clone> --profile profiles/<repo>/profile.toml --runs-dir <dir> \
    --claim examples/cases/v3/<case>.claim.toml --baseline <sha> --candidate <sha> --strategy bm25 --case <case>
env -u SIE_API_KEY .venv/bin/python benchmarks/v3/score.py --runs benchmarks/v3/results/<registry>.json --text
```
