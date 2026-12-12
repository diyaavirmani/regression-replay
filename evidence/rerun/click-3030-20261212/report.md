# Can we close this issue? pallets/click #3030

PR: https://github.com/pallets/click/pull/3030 (Differentiate absence of value and value of absence for \`default\` and \`flag_value\` arguments)
Perspective: after_merge. Executed: yes, 24 runs.

## Decision

Scope: `complete`; execution `complete` (624 of 624 planned observations valid, 24 accepted of 24 recorded runs, 0 rejected, 0 duplicate).
Closure supported for 3 of 9 selected issues; 4 withheld; 6 need review. Suggestions only: maintainers own every disposition.

- #3054: `needs_clarification` (Expected behaviour disputed). Suggested action: **Clarify intended behaviour**. Evidence: 48 of 48 planned observations valid.
  - Disputed design choice: the discussion disputes the intended behaviour: a design question for maintainers, not a reproduced defect
- #3024: `verified_resolution` (Verified resolution for the tested scenario). Suggested action: **Evidence supports closure for the reported scenario**. Evidence: 96 of 96 planned observations valid.
  - Attribution: `fixed_by_pr` (the symptom was measured on the PR's parent and the expected behaviour on its merge commit, with the same experiment)
- #3050: `verified_resolution` (Verified resolution for the tested scenario). Suggested action: **Evidence supports closure for the reported scenario**. Evidence: 72 of 72 planned observations valid.
  - Attribution: `fixed_by_pr` (the symptom was measured on the PR's parent and the expected behaviour on its merge commit, with the same experiment)
- #3025: `verified_resolution` (Verified resolution for the tested scenario). Suggested action: **Evidence supports closure for the reported scenario**. Evidence: 48 of 48 planned observations valid.
  - Attribution: `fixed_by_pr` (the symptom was measured on the PR's parent and the expected behaviour on its merge commit, with the same experiment)
- #3085: `still_reproducible` (Still reproducible). Suggested action: **Review the closure decision**. Evidence: 72 of 72 planned observations valid.
  - Attribution: `regressed_by_pr` (the expected behaviour on the PR's parent became the symptom on its merge commit)
- #3028: `not_executable` (Not executable with the current templates). Suggested action: **Add a regression test for an uncovered scenario**. Evidence: nothing planned.
- #3084: `still_reproducible` (Still reproducible). Suggested action: **Review the closure decision**. Evidence: 144 of 144 planned observations valid.
  - Attribution: `regressed_by_pr` (the expected behaviour on the PR's parent became the symptom on its merge commit)
- #2012: `not_executable` (Not executable with the current templates). Suggested action: **Add a regression test for an uncovered scenario**. Evidence: 48 of 48 planned observations valid.
- #1992: `insufficient_information` (Insufficient reproduction information). Suggested action: **Request additional reproduction information**. Evidence: nothing planned.

## Recommendations

- #3054: **Clarify intended behaviour**. the expected behaviour is not defined or is disputed in the sources; observed 7.1.2: returned None (NoneType); before-introducing-change: returned None (NoneType); introducing-change: returned None (NoneType); 8.0.1: returned None (NoneType); 8.2.1: returned None (NoneType); reported-9caedb92: returned 'False' (str); 8.2.2: returned 'False' (str); pre-fix: returned '…; the issue is already closed; this finding suggests revisiting that decision or its explanation
- #3054: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: callback= is not supported by the click_option template; is_eager= is not supported by the click_option template
- #3024: **Evidence supports closure for the reported scenario**. i3024_s1: reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on 7.1.2, before-introducing-change, introducing-change, 8.0.1, 8.2.1, fix, reported-10b77f98, 8.3.0, 8.3.1
- #3024: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: shares the destination 'transformation' with another option (the template runs one option); the configuration uses features the safe template cannot express: flag_value=Mode.FOO is not a literal; type=click.UNPROCESSED (only str, int, float and bool are supported); shares the destination 'mo; the configuration uses features the safe template cannot express: type=ConfigParamType() (only str, int, float and bool are supported); shares the destination 'config' with another option (the templat
- #3050: **Evidence supports closure for the reported scenario**. i3050_s2: reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on 7.1.2, before-introducing-change, introducing-change, 8.0.1, 8.2.1, fix, reported-10b77f98, 8.3.0, 8.3.1
- #3025: **Evidence supports closure for the reported scenario**. i3025_s1: reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on 7.1.2, before-introducing-change, introducing-change, 8.0.1, 8.2.1, fix, reported-10b77f98, 8.3.0, 8.3.1
- #3085: **Review the closure decision**. i3085_s1: the reported symptom was measured on versions with the fix (7.1.2, fix, reported-10b77f98, 8.3.0, 8.3.1); the issue is already closed; this finding suggests revisiting that decision or its explanation
- #3028: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: type=click.Choice(MyOpt) (only str, int, float and bool are supported); prompt= is not supported by the click_option template; the issue is already closed; nothing executed here confirms or contradicts that decision
- #3084: **Review the closure decision**. i3084_s1: the reported symptom was measured on versions with the fix (7.1.2, fix, reported-10b77f98, 8.3.0, 8.3.1); the issue is already closed; this finding suggests revisiting that decision or its explanation
- #3084: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: shares the destination 'livereload' with another option (the template runs one option); the configuration uses features the safe template cannot express: shares the destination 'build_type' with another option (the template runs one option)
- #2012: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: flag_value=Class1 is not a literal; shares the destination 'config_cls' with another option (the template runs one option); flag_value=Class2 is not a literal; the issue is already closed; this finding suggests revisiting that decision or its explanation
- #1992: **Request additional reproduction information**. no code the safe templates can parse (a call or option declaration); the issue is already closed; nothing executed here confirms or contradicts that decision
- all: **Consider linking related issues**. i3024_s1 and i3025_s1 use the same normalised configuration
- all: **Consider linking related issues**. i3024_s5 and i3025_s1 use the same normalised configuration
- all: **Consider linking related issues**. i3085_s1 and i3084_s1 use the same normalised configuration
- all: **Review whether a release backport is required**. 7.1.2: 2 scenario(s) reproduced, 4 showed the expected behaviour; Release support status unknown; 8.2.2: 4 scenario(s) reproduced, 2 showed the expected behaviour; Release support status unknown

## Outcomes

- i3054_s2 `i3054_s2`: NEEDS_CLARIFICATION. the expected behaviour is not defined or is disputed in the sources; observed 7.1.2: returned None (NoneType); before-introducing-change: returned None (NoneType); introducing-change: returned None (NoneType); 8.0.1: returned None (NoneType); 8.2.1: returned None (NoneType); reported-9caedb92: returned 'False' (str); 8.2.2: returned 'False' (str); pre-fix: returned '…
- i3054_s2 `i3054_s2_given`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns 'like' (str)
- i3024_s1 `i3024_s1`: RESOLVED_FOR_SCENARIO. reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on every tested version with the fix: fix, reported-10b77f98, 8.3.0, 8.3.1; symptom resolved from 8.2.2: returns False (bool)
- i3024_s1 `i3024_s1_given`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns True (bool)
- i3024_s5 `i3024_s5`: RESOLVED_FOR_SCENARIO. reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on every tested version with the fix: fix, reported-10b77f98, 8.3.0, 8.3.1; symptom resolved from 8.2.2: returns False (bool)
- i3024_s5 `i3024_s5_given`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns True (bool)
- i3050_s1 `i3050_s1`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns False (bool)
- i3050_s2 `i3050_s2`: RESOLVED_FOR_SCENARIO. reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on every tested version with the fix: fix, reported-10b77f98, 8.3.0, 8.3.1; symptom resolved from 8.2.2: returns 'False' (str)
- i3050_s2 `i3050_s2_given`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns 'hello world' (str)
- i3025_s1 `i3025_s1`: RESOLVED_FOR_SCENARIO. reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on every tested version with the fix: fix, reported-10b77f98, 8.3.0, 8.3.1; symptom resolved from 8.2.2: returns False (bool)
- i3025_s1 `i3025_s1_given`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns True (bool)
- i3085_s1 `i3085_s1`: STILL_REPRODUCIBLE. the reported symptom was observed on versions that contain the fix: fix, reported-10b77f98, 8.3.0, 8.3.1; symptom resolved from 8.3.0: raises NoValueRecorded
- i3085_s1 `i3085_s1_absent`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns 'Default' (str)
- i3085_s1 `i3085_s1_value`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns 'Diya' (str)
- i3084_s1 `i3084_s1`: STILL_REPRODUCIBLE. the reported symptom was observed on versions that contain the fix: fix, reported-10b77f98, 8.3.0, 8.3.1; symptom resolved from 8.3.0: raises NoValueRecorded
- i3084_s1 `i3084_s1_absent`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns 'Default' (str)
- i3084_s1 `i3084_s1_value`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 8.2.1: returns 'Diya' (str)
- i3084_s2 `i3084_s2`: NEEDS_CLARIFICATION. the expected behaviour is not defined or is disputed in the sources; observed 7.1.2: returned None (NoneType); before-introducing-change: returned None (NoneType); introducing-change: returned None (NoneType); 8.0.1: returned None (NoneType); 8.2.1: returned None (NoneType); reported-9caedb92: returned None (NoneType); 8.2.2: returned None (NoneType); pre-fix: return…
- i3084_s3 `i3084_s3`: NEEDS_CLARIFICATION. the expected behaviour is not defined or is disputed in the sources; observed 7.1.2: returned False (bool); before-introducing-change: returned False (bool); introducing-change: returned False (bool); 8.0.1: returned False (bool); 8.2.1: returned False (bool); reported-9caedb92: returned False (bool); 8.2.2: returned False (bool); pre-fix: returned False (bool); fix:…
- i3084_s6 `i3084_s6`: NEEDS_CLARIFICATION. the expected behaviour is not defined or is disputed in the sources; observed 7.1.2: returned False (bool); before-introducing-change: returned False (bool); introducing-change: returned False (bool); 8.0.1: returned False (bool); 8.2.1: returned False (bool); reported-9caedb92: returned False (bool); 8.2.2: returned False (bool); pre-fix: returned False (bool); fix:…
- i2012_s4 `i2012_s4`: NOT_REPRODUCED. the version the reporter called bad (8.0.1) and the version they called good (7.1.2) behaved the same here; symptom resolved from 8.0.1: returns 1 (int)
- i2012_s4 `i2012_s4_given`: INCONCLUSIVE. the control behaviour differed on before-introducing-change, introducing-change; expected resolved from 7.1.2: returns 1 (int)
- i3054_s1 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: callback= is not supported by the click_option template; is_eager= is not supported by the click_option template
- i3024_s2 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'transformation' with another option (the template runs one option)
- i3024_s3 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: flag_value=Mode.FOO is not a literal; type=click.UNPROCESSED (only str, int, float and bool are supported); shares the destination 'mode' with another option (the template runs one option); flag_value=Mode.BAR is not a literal
- i3024_s4 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: type=ConfigParamType() (only str, int, float and bool are supported); shares the destination 'config' with another option (the template runs one option); flag_value=NO_CONFIG is not a literal
- i3028_s1 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: type=click.Choice(MyOpt) (only str, int, float and bool are supported); prompt= is not supported by the click_option template
- i3084_s4 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'livereload' with another option (the template runs one option)
- i3084_s5 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'build_type' with another option (the template runs one option)
- i2012_s1 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: flag_value=Class1 is not a literal; shares the destination 'config_cls' with another option (the template runs one option); flag_value=Class2 is not a literal
- i2012_s2 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: flag_value=EnumClass.FOO is not a literal
- i2012_s3 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: flag_value=EnumClass.FOO is not a literal; type=EnumClass (only str, int, float and bool are supported)
- i2012_s5 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'multitype_borked' with another option (the template runs one option)
- i2012_s6 `  `: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'multitype_borked2' with another option (the template runs one option)
- i1992_s1 `  `: NOT_EXECUTED. no code the safe templates can parse (a call or option declaration)

## SIE

`{"mode": "recorded", "calls": 4, "by_status": {"ok": 4}, "live_requests": 0, "recorded_reused": 4, "input_tokens_reported": 33171, "credits_reported": 0, "estimated_tokens": 30140, "estimated_credits": 158.05, "models": ["-", "Qwen/Qwen3-Embedding-4B", "Qwen/Qwen3-Reranker-4B"]}`
