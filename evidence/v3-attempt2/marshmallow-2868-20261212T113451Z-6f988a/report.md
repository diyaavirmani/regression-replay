# Regression Replay: marshmallow-code/marshmallow

**Verdict: NOT_DEMONSTRATED**. The test passes on both revisions, so it cannot show that the fix changed anything.

- Claim: loading {field: None} into a schema whose field is fields.Constant(None) returns None for that field instead of raising ValidationError
- Source: https://github.com/marshmallow-code/marshmallow/issues/2868
- Baseline: `213ee3a020e24fb26ead3a2285ba0402c90080ce`
- Candidate: `19ca8dce2d5bde94509a4a89e495f35c695442d5`
- Candidate pool: 657 tests; primary ranking: bm25

## Attempt 1: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_deserialization.py::TestSchemaDeserialization::test_nested_single_none_not_allowed` (rank 1 of 657 by bm25 (bm25(k1=1.5,b=0.75)))
- Test file sha256: `617ac086bfdd2531766c93e7036b1c455cf0d1bac4e5ead71b373c3261cd859c`
- Overlays: test tests/test_deserialization.py (617ac086bfdd)

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (sentinel); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `213ee3a020` | 1 | ✓ PASSED | 0 | 8.242 s | - | [side.json](attempt-1/baseline-1/side.json) · [JUnit XML](attempt-1/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-1/stdout.tail.txt) |
| candidate `19ca8dce2d` | 1 | ✓ PASSED | 0 | 7.976 s | - | [side.json](attempt-1/candidate-1/side.json) · [JUnit XML](attempt-1/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-1/stdout.tail.txt) |
| baseline `213ee3a020` | 2 | ✓ PASSED | 0 | 7.521 s | - | [side.json](attempt-1/baseline-2/side.json) · [JUnit XML](attempt-1/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/baseline-2/stdout.tail.txt) |
| candidate `19ca8dce2d` | 2 | ✓ PASSED | 0 | 7.483 s | - | [side.json](attempt-1/candidate-2/side.json) · [JUnit XML](attempt-1/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-1/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- loading {field: None} into a schema whose field is fields.Constant(None) returns None for that field instead of raising ValidationError
- dumping
- constants other than None

Next action: try one distinct candidate that covers the missing condition

## Attempt 2: NOT_DEMONSTRATED

The test passes on both revisions, so it cannot show that the fix changed anything.

- Test: `tests/test_serialization.py::TestFieldSerialization::test_constant_is_always_included_in_serialized_data` (rank 1 of 656 remaining by bm25 (bm25(k1=1.5,b=0.75)) after the first test passed on both revisions; missing condition: loading, always, constant, returns, input, dump, load, validation)
- Test file sha256: `0a8e39b44c579a332bdb4fe11e6007883f2867e6f877a1edefae67fe8469bab6`
- Overlays: none

| Evidence step | Finding |
|---|---|
| Text overlap (none) | the selected test's source mentions none of the reported input values (sentinel); a result would concern a related input, not the reported one. Text overlap alone does not show the input was exercised. |
| Observed failure (no failure) | the test passed on the baseline, so there is no failure to compare with the claim |
| Verdict | **NOT_DEMONSTRATED** |

| Side | Run | Result | Exit | Duration | Failure | Evidence |
|---|---|---|---|---|---|---|
| baseline `213ee3a020` | 1 | ✓ PASSED | 0 | 9.042 s | - | [side.json](attempt-2/baseline-1/side.json) · [JUnit XML](attempt-2/baseline-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-1/stdout.tail.txt) |
| candidate `19ca8dce2d` | 1 | ✓ PASSED | 0 | 8.695 s | - | [side.json](attempt-2/candidate-1/side.json) · [JUnit XML](attempt-2/candidate-1/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-1/stdout.tail.txt) |
| baseline `213ee3a020` | 2 | ✓ PASSED | 0 | 8.137 s | - | [side.json](attempt-2/baseline-2/side.json) · [JUnit XML](attempt-2/baseline-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/baseline-2/stdout.tail.txt) |
| candidate `19ca8dce2d` | 2 | ✓ PASSED | 0 | 9.232 s | - | [side.json](attempt-2/candidate-2/side.json) · [JUnit XML](attempt-2/candidate-2/export/work__.rr-out/.rr-out/junit.xml) · [stdout](attempt-2/candidate-2/stdout.tail.txt) |

Reasons: the test passed on both revisions, so it cannot detect the reported bug

**What remains unverified**
- loading {field: None} into a schema whose field is fields.Constant(None) returns None for that field instead of raising ValidationError
- dumping
- constants other than None

Next action: try one distinct candidate that covers the missing condition

