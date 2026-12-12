# Limitations

These are known and are stated here rather than left for a reviewer to discover.

## Scope

- **Existing tests only.** The agent never writes a new test. If no existing test exercises the claim, the result is
  `UNVERIFIED` or `NOT_DEMONSTRATED`.
- **Test-only overlays.** The baseline receives the candidate's test file. A test that depends on new *production* API
  added by the fix will not compile on the baseline. That compile failure is a non-matching failure, so the result is
  `UNVERIFIED`, never `VERIFIED`.
- **Two ecosystems.** Gradle with JUnit 5 and pytest. Profiles are written per repository. `rr profile init` drafts a
  pytest profile from a clone's committed files and `rr profile check` validates it, but test dependencies, services
  and pins beyond the build backend are still chosen by a person. No other language or build system is supported, and
  a repository is supported only once a profile for it has prepared and replayed successfully.
- **Investigations execute Python only.** Investigation experiments have templates for Click options and plain Python
  calls. For the Kestra MongoDB plugin (Java) an investigation matches reports to the PR's tests but plans no
  experiment (`kestra-231`: scope `not_planned`, #216 `not_executable`). Such a match is not an execution result; Java
  tests are executed only by test replays (`rr run`).
- **One test per attempt, at most two attempts.** A claim that needs several tests together is out of scope.

## Evidence

- A `VERIFIED` result proves the behaviour only as the selected test exercises it. Out-of-scope statements are listed in
  every report.
- Failure matching uses claim-supplied conditions (or the older `assertion_terms`) and exception types, matched only in
  evidence tied to the failing assertion. A poorly written claim can still make matching too loose or too strict; a
  claim with no specific condition abstains. The claim is frozen before execution, and its fingerprint is recomputed
  and bound into the approval.
- Assertion evidence is read from the approved test source with a small tokenizer for Java and Python, not a compiler.
  It understands string literals, `+` concatenation and the values a report printed (a JUnit message argument, pytest
  arguments). Values built by helper methods, data providers or loops without a message stay unresolved, and the
  result is UNVERIFIED with the missing evidence rather than a guess.
- A reported call's result read through a local variable counts only when the local is assigned once, from exactly
  that call, at the top level of the test, and is not used in between (other calls in between are allowed only for
  immutable values). A walrus assignment inside the assertion, checks of an attribute or method of the result
  (`result.output`, `got.strip() == x`) and Java locals still abstain.
- Rules v2 were written after a review found the #231 cross-claim false positive, so after every recording. They are
  stricter: 4 of the 7 recorded VERIFIED verdicts now abstain. The revised #208, #354 and null-beside claims were also
  written after their runs; their matches are reported as retrospective and are not counted.
- The four-cell #231 matrix re-analyses two recorded replays; it is not four approved executions. With one synthetic
  fixture, it is the only challenge set, and it is small.
- The offline re-check needs the approved test sources committed in `evidence/sources/`, matched by SHA-256. The
  recorded approvals predate `profile_fingerprint` in the scope, so that field cannot be checked for them.
- Reports show *text overlap*: whether the selected test's source mentions the literal values of the reported input.
  That is only text. It does not show that the failing assertion exercised those values. On #231 the SIE-chosen sibling
  test mentions every reported value, yet its baseline failure concerns a different condition. The verdict rests on
  the observed failure, never on the overlap.
- The comparison with a plain red-to-green check differs only on #231's sibling test, which ran twice (BM25-led and
  SIE-led). That is one distinct control test. The refusal depends on the claim quoting the reported observable
  (`$date`/`$numberLong`), and those terms were added after a control run exposed the risk.
- Two repeats per revision catch some flakiness but not all of it. A test that fails 1 time in 10 can still look stable.
- The #208 replay uses a service overlay, not the upstream Testcontainers fixture. Both revisions get the same overlay, and
  its digest is in the approval, but it is still a change to test infrastructure.

## Ranking and retry

- The retry's "missing condition" terms come from claim fields. In the #208 run they were mostly generic words, and the
  correct alternative still ranked first. The extraction has not been tuned.
- BM25 is lexical. On #231 its top choice for the null-wrapper claim is a sibling test about a nearby bug in the same issue.
- The evaluation is small (five queries over four real fixes), so the rates in [evaluation.md](evaluation.md) are
  counts on a small sample, not benchmark numbers.
- On the main cases, the SIE reranker (`Qwen/Qwen3-Reranker-4B`) chose the same top tests as BM25, including BM25's
  miss on #231. With this few queries, the evaluation cannot show that one strategy is better than another.
- SIE scores are raw relevance values. They are not probabilities, and close scores (the #231 top three are all
  above 0.99) do not mean the top choice is certain.
- SIE credits are totalled from recorded responses only. A model-listing call and two warm-up calls made during
  development are not in the repository, and credits are not converted to money.
- The #479 post-freeze SIE run reproduces the holdout result but is not a second holdout. It is excluded from headline
  figures.

## Environment

- Service containers (the MongoDB replica set for Kestra) get the test container's restrictions: every capability
  dropped, `no-new-privileges`, memory without swap, CPU and PID limits, a read-only image file system with a private
  `/tmp`, and the image's own non-root user (`999:999` for `mongo`). Their data lives in anonymous volumes removed with
  the container. They share an internal network with the test container and nothing else. A profile may add back only
  `CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `SETUID` or `SETGID`; none of the current profiles does.

- Docker Desktop on macOS, which uses a Linux VM. Images are pinned by digest. Gradle runs take about 1 to 2 minutes each.
- Dependency preparation needs network access and runs the repository's build configuration in a sandbox with network,
  without credentials. A malicious build script could still use that network.
- A Gradle build can contact remote build caches. Replays pass `--offline --no-build-cache`, and the test container has no
  network.
