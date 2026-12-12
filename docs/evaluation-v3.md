# Evaluation v3

Evaluation v3 tests Regression Replay on 30 real reports it has never seen, from five Python repositories that were
not used to build it. This page sets out the protocol. It was frozen, with the cases, claims, labels, profiles,
budgets, thresholds and metrics, before anything was measured. The frozen manifest is `benchmarks/v3/manifest.json`.
Its SHA-256 is in `benchmarks/v3/manifest.sha256`, and the commit that adds it says "freeze".

Phase 1, this freeze, covers the cases, the labels, the offline measurement and the scorer. Anything that runs
repository code needs approvals first: pytest collection, dependency preparation, test execution and SIE ranking.
None of those has been done. Every number they would produce is reported as **not measured** until the runs exist.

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
| Retrieval with collection, SIE retrieval | not measured: needs collection approvals and an SIE budget |
| All verdict metrics, the red-to-green baseline, time, credits | not measured: needs `rr prepare` and run approvals |
| Human baseline, native baseline | not measured: protocol below, no sessions run |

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
