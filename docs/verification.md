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
| `missing_exception` | an assertion failure saying an expected exception was not thrown |
| `assertion_mismatch` | an assertion failure on a value, not an expected-exception check |
| `exception_raised` | one of the claim's `exception_types`, raised from a production frame (a frame matching the profile's `production_markers`) |

For both assertion observables, when the claim lists `assertion_terms`, the failing line or the message must contain one of
them. This is what stops a neighbouring test from verifying the wrong claim. In #231, a sibling test's
`null ==> Expected ... but nothing was thrown` does not satisfy a claim about `$date`. The failure location must be in the
selected test file. A compilation error, a setup failure or a different exception is
not a match.

## Decision table

Identity checks run first. Every run must have the same selector and the same test file hash, every repeat must use the same
overlay digest, each side must keep one revision, and both sides must have run. Repeats of one side must agree on status and
on the match result.

| Baseline | Candidate | Verdict |
|---|---|---|
| failed, matches claim | passed | **VERIFIED** |
| passed | passed | **NOT_DEMONSTRATED** (the agent may propose one alternative) |
| failed, matches claim | failed, matches claim | **STILL_FAILING** |
| passed | failed, matches claim | **POSSIBLE_REGRESSION** |
| passed | failed, other reason | UNVERIFIED |
| failed, other reason | anything | UNVERIFIED |
| invalid, inconsistent or non-identical evidence | | UNVERIFIED |
| policy refused before launch | | BLOCKED |

## What a VERIFIED result proves

It proves that the claimed behaviour, *as exercised by the selected test*, was broken at the baseline and works at the
candidate. It does not prove other inputs, other code paths, or the out-of-scope statements in the claim. Every report lists
these limits under "does not prove". For example, the #208 report states that queue acceptance on a running Kestra server is
not proven, because only the plugin warning and the returned rows are exercised.
