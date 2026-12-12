# Verification

The verdict comes from a fixed table (`verify.decide`), not from a model. A language model never sees the test results.

## What counts as a valid side result

`evidence.validate_side` rejects a run, which makes the attempt `UNVERIFIED`, when any of these holds:

- the JUnit XML is missing or empty, or it predates the container start (outside a 5 second window)
- the XML reports a different test, extra tests, the selected test more than once, a skipped test, or a setup error
- the process exit code disagrees with the XML (exit 0 while the XML reports a failure, or a passing test with a non-zero exit from a build or teardown failure)
- the run timed out or was killed
- Python only: the imported module did not come from the installed revision, meaning its path is not under the per-run
  install, or the per-file SHA-256 of the installed package differs from the Git blob of that revision

## Matching the failure to the claim

A baseline failure counts only if it fails *for the claimed reason*:

| Observable | Required |
|---|---|
| `missing_exception` | an assertion failure saying an expected exception was not thrown, plus a specific condition |
| `assertion_mismatch` | an assertion failure on a value, not an expected-exception check, plus a specific condition |
| `exception_raised` | one of the claim's `exception_types`, raised from a production frame (a frame matching the profile's `production_markers`) |

The two assertion observables look the same for any failing assertion of that kind, so the claim must also name a
**condition** (`expected_failure.conditions`, or the older flat `assertion_terms`):

```toml
[[expected_failure.conditions]]
kind = "input"            # or "observable": text the failing check must concern
describe = "an $oid wrapper with a sibling field whose value is null, inside one object"
any_of = ["{\"$oid\": ..., \"x\": null}"]   # quoted from the report; "..." is a wildcard inside one object
```

Every fragment must be quoted from the report text (the claim refuses to load otherwise), so it cannot be copied from a
test. A condition is matched only in evidence tied to the **failing assertion**, never elsewhere in the test method or
file:

- the whole failing statement, read from the approved test source at the failing line (not just its first line);
- the assertion's message, and the values the report recorded for that invocation: JUnit prints a message argument
  before `==>` (`$date ==> Expected ...` binds `wrapper = "$date"`), pytest prints the test function's arguments;
- the inputs the statement builds, evaluated with those values (`"{\"value\": {\"" + wrapper + "\": null}}"` becomes
  `{"value": {"$date": null}}`), and the parameter id.

If the evidence shows another input, the failure does not match. If it cannot tell (no condition, only generic single
words such as `null`, `warn` or `fractional`, a value the report did not record, or only the first line of the
statement), the result is UNVERIFIED with the missing evidence and a next action. The failure location must be in the
selected test file. A compilation error, a setup failure or a different exception is not a match.

## Rules v2

Rules v2 (2026-12-07) fixed a false positive found in review: the null-beside claim of Kestra #216 was VERIFIED by the
test that puts a null *inside* a wrapper. Two causes: an empty condition list accepted any missing exception, and
`decide` trusted `failure_match` flags stored for another claim. Every change:

1. Conditions are matched only against the failing assertion's evidence (above). v1 searched the first line of the
   failing statement plus the message, and accepted an empty term list.
2. A generic observable with no condition, or with only generic single words, is UNVERIFIED with the missing evidence
   named.
3. Claims may state structured `input` and `observable` conditions quoted from the report.
4. `decide` recomputes every match from the parsed evidence. Stored `failure_match` flags are only compared, and a
   disagreement is listed in the reasons.
5. Runs are checked against the approved attempt: both revisions, selector, test file and hash, overlay digest (mixed
   present and missing digests are rejected; a legitimate attempt with no overlay passes), image, and the plan's repeat
   count (missing, duplicate or unexpected repeat ids are rejected; a one-repeat profile is not held to two).
6. The claim fingerprint is recomputed from the claim and bound into the approval scope, so an edited claim cannot reuse
   an approval by keeping its old stored fingerprint; execution is BLOCKED.
7. The runner records the whole failing statement and the recorded values with each failed outcome.

Recorded verdicts were not rewritten. Each attempt keeps the verdict the rules in force at the time gave it; those rules
are kept verbatim in [`rules_v1.py`](../src/regression_replay/rules_v1.py) so every recorded verdict can be reproduced.
Four recorded VERIFIED verdicts are UNVERIFIED under rules v2 because their approved claims named no specific condition
(one named none; three named only `warn` or `fractional`). See [Results](../README.md#results).

## Re-check the recorded evidence

```bash
python benchmarks/recheck.py           # exits 1 on any mismatch; runs in CI
rr recheck evidence/<run_id>           # one recorded run, any claim file with --claim (a re-analysis, not a new run)
```

For every attempt in `benchmarks/runs.json`, without keys, Docker or upstream clones, it:

- re-parses the **original JUnit XML** after checking each file against its recorded SHA-256 (the saved parsed outcome
  is only compared with the re-parse; all 11 attempts have their XML committed, none fell back to saved outcomes);
- reads the failing statement from the approved test source, stored by SHA-256 in
  [`evidence/sources/`](../evidence/sources/README.md), and uses a file only when it hashes to the recorded
  `test_file_sha256`;
- recomputes each claim fingerprint and matches the approved scope recorded before execution to a recorded approval
  digest and to the plan, field by field (these older approvals predate `profile_fingerprint` in the scope; every field
  they did cover must agree);
- reproduces each recorded verdict with the rules it was recorded under, then recomputes it with rules v2 against the
  approved attempt, using the same `decide` as the live runner;
- compares Regression Replay with a plain red-to-green check on the labelled controls, as recorded and as re-checked;
- prints the four-cell #231 diagnostic and a synthetic one with unrelated names and inputs, and fails if any cell
  differs from [`benchmarks/diagnostics.json`](../benchmarks/diagnostics.json);
- fails if [`benchmarks/results/recheck.json`](../benchmarks/results/recheck.json) differs from a fresh computation.

It does not rerun any test, contact GitHub or SIE, or re-decide the V2 issue outcomes, which are separate
([`benchmarks/v2/results.json`](../benchmarks/v2/results.json)).

## Decision table

Identity checks run first. Every run must have the same selector and the same test file hash, every repeat must use the same
overlay digest (or none), each side must keep one revision, both sides must have run the same repeat ids, and every run
must match the approved attempt. Repeats of one side must agree on status and on the match result.

| Baseline | Candidate | Verdict |
|---|---|---|
| failed, matches claim | passed | **VERIFIED** |
| passed | passed | **NOT_DEMONSTRATED** (the agent may propose one alternative) |
| failed, matches claim | failed, matches claim | **STILL_FAILING** |
| passed | failed, matches claim | **POSSIBLE_REGRESSION** |
| passed | failed, other reason | UNVERIFIED |
| failed, other reason | anything | UNVERIFIED |
| failed, evidence cannot tie it to the claim | anything | UNVERIFIED, with the missing evidence and a next action |
| invalid, inconsistent or non-identical evidence | | UNVERIFIED |
| policy refused before launch | | BLOCKED |

## After a verdict that names a missing condition

`rr next-attempt RUN` can propose one more attempt when the last one was `NOT_DEMONSTRATED`, or `UNVERIFIED` because
the baseline failed for another condition (the failing assertion did not show the claimed fragments). It ranks the
untried tests for the claim plus what was missing, proposes the highest-ranked one that covers it, and stops instead on
`VERIFIED`, on `STILL_FAILING` or `POSSIBLE_REGRESSION`, on invalid or timed-out runs, on a ranking failure, or when a
limit on attempts, credits or time is reached ([sie-reranker.md](sie-reranker.md#when-the-first-test-is-the-wrong-one-bounded-recovery)).
The new attempt has a new scope digest and needs a new approval, and its verdict comes from this table like any other:
the ranking, SIE or BM25, never decides a verdict.

## What a VERIFIED result proves

It proves that the claimed behaviour, *as exercised by the selected test*, was broken at the baseline and works at the
candidate. It does not prove other inputs, other code paths, or the out-of-scope statements in the claim. Every report lists
these limits under "does not prove". For example, the #208 report states that queue acceptance on a running Kestra server is
not proven, because only the plugin warning and the returned rows are exercised.
