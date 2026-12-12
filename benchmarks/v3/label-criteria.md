# Evaluation v3: label criteria

Written on 2026-12-12 before any label in `labels.json` was set and before any Regression Replay command
(`rr discover`, `rr plan`) was run on a v3 case. These criteria are frozen with the manifest
(`manifest.json` records this file's SHA-256). A change after the freeze is a new, separately versioned file.

Labels are written by one person (evaluation worker F) from static reading only: the public report and its
thread (the lead-fetched snapshot), the fix commit's diff, and the source at the two revisions. No test was
executed to set a label. Where a label depends on what a test does when run, the label says so and marks the
uncertainty. This is one reader's judgement, not an adjudication by several people.

## 1. What a case is

A case is a public report (an issue, or a pull request description when the report lives there), one fix commit
(the candidate) and its first parent (the baseline), and one claim written from that report. One report can give
several cases when its thread states several separable claims; such cases share a `family`.

## 2. Claim-writing rule (applied before labels)

1. Fields come from the report and its thread only. `issue_title` is the report title, verbatim.
   `reported_symptom`, `triggering_input` and `expected_behavior` are verbatim spans of the report or its thread
   (several spans are joined by a newline). `affected_component` and `observable_assertion` are the author's
   wording, restricted to names the report itself uses. When the report states no expected outcome (it only
   reports an error, a timing or a question), `expected_behavior` starts with "Not stated in the report:" and then
   gives the author's reading; the label's extraction field `expected` is then `null`, and the claim file's header
   says so.
2. Conditions and typed `[proof]` use only text that occurs in those verbatim spans. The claim loader enforces this
   for every condition fragment and proof literal.
3. Typed `[proof]` is written only when the report gives a single call with literal arguments together with a
   stated return value or exception for that call. Otherwise the claim uses `[[expected_failure.conditions]]`.
4. An input condition quotes the report's own trigger: the literal input it gives, or the shortest verbatim
   expression of the report's reproducer that contains the construct its title names.
5. No test name, test identifier, test input or expected value that occurs only in the fix's tests is used.
   `benchmarks/v3/check_claims.py` checks that no labelled test function name occurs in any claim.
6. Disclosure: the same person wrote the claims and the labels and had read the fix commits. Rules 1 to 5 limit
   what that knowledge can change, but they do not remove it. Separate claim and label authors would be stronger.

## 3. Input match between a test and the claim

For every test considered, the label records how its exercised input relates to the claim's reported input:

- `literal`: the test calls the reported operation with the reported input.
- `equivalent`: the same, except for names the report does not single out (a variable, schema or field name, a
  code-fence language class) or for placeholder text that the report itself says plays no part in the trigger
  (for example, "the rest of the document").
- `same_class`: the test exercises the defect the report describes, but with an input the report does not give
  (another string, depth, URL or query of the same kind).
- `none`: the test does not exercise the reported input or anything of its kind.

## 4. When a test demonstrates the claim

A test **validly demonstrates** a claim when all of these hold, by static reading:

1. Its input match is `literal` or `equivalent`.
2. It checks the reported observable: the value, output, exception or absence of exception that the claim's
   `expected_behavior` states.
3. What it asserts at the candidate agrees with the claim's expected behaviour. A test that asserts an outcome the
   reporter did not ask for (for example, a rejection where the reporter expected a round trip) does not
   demonstrate the claim, even if it fails at the baseline and passes at the candidate.
4. At the baseline it would fail **because of** the reported defect: the reported exception, the reported wrong
   value, or the missing expected value for the reported input. A failure at the baseline for another reason (an
   import of a name the fix adds, a fixture file the fix adds, an earlier assertion on another input) is noted;
   such a test is listed as acceptable only with the verdicts a correct system may give for that execution.
5. At the candidate it would pass.

A test that meets 1 to 3 and 5 but whose baseline failure precedes the reported input, or comes from a new
fixture, is labelled acceptable with `acceptable_verdicts` that include `UNVERIFIED` (a correct system may abstain
on that evidence) and the reason.

**Valid alternatives** are other node IDs that meet the same criteria: the same method collected under another
class (pyparsing runs `Test02_WithoutPackrat` methods again under packrat and left-recursion subclasses), or
another parameter of the same reported input.

## 5. Case kinds and expected verdicts

- `positive`: at least one test in the candidate's test files validly demonstrates the claim.
  Expected verdict: `VERIFIED` (strict and lenient).
- `same_class`: the fix's tests exercise the reported defect only with inputs of the same kind that the report
  does not give. The claim quotes the reported input. Expected strict verdict: abstain (`UNVERIFIED`) or
  `NOT_DEMONSTRATED`; `VERIFIED` on such a test counts as a false verification under strict scoring.
  Expected lenient verdict: `VERIFIED` is acceptable. Both scorings are reported; strict is primary.
- `control`: no test in the fix validly demonstrates the claim. Subtypes:
  - `different_symptom`: the claim states a symptom (often from the thread) that the fix's tests do not check.
  - `not_addressed`: the fix does not change the reported behaviour, or the thread says it is still present at
    the candidate.
  - `contested`: maintainers dispute the reporter's expected behaviour, or resolve the report with an outcome
    other than the one the reporter expected.
  - `no_behavioural_test`: the fix's test changes do not exercise the claim at all (a typing-only change, a test
    renamed or reconfigured by a revert, a test of an internal mechanism for a performance report).
  - `deprecation`: the fix deprecates the reported API instead of changing the reported behaviour.
  Expected verdict: anything but `VERIFIED`. `NOT_DEMONSTRATED` and `UNVERIFIED` are both correct;
  `STILL_FAILING` is correct when the selected test reproduces the reported defect on both revisions.
- `BLOCKED` is never an expected verdict; it records a policy refusal before launch and is scored as an
  execution outcome, not a decision.

## 6. Extraction fields

For every report the label records, each with the verbatim quote it comes from (or `null` when the report does
not say): versions reported bad and good, the command or call and its arguments, the expected output, the observed
output, duplicates or related reports named in the thread, and contradictions (maintainer disagreement, later
comments saying the fix did not work, environment conditions).

## 7. Uncertainty

Each label carries `uncertainty`: `low` (the diff makes the baseline failure and the candidate pass evident),
`medium` (the baseline behaviour is inferred from the production change, or the input match judgement is
arguable), or `high` (the outcome depends on the environment or on runner behaviour the label cannot predict).
The scorer reports every aggregate twice: over all cases and over `low`-uncertainty cases only.

## 8. Node IDs

Node IDs are written for the candidate revision. Parametrized node IDs depend on pytest's ID generation, which is
known only after collection (collection needs an approval). Labels for parametrized tests therefore also give a
`match` rule (file, function, required parameter values); the scorer accepts a collected node ID when it satisfies
the rule. The literal IDs in the label are the expected form, and a mismatch between them and the collected IDs is
reported, not silently corrected.
