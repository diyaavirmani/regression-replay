# Can we close this issue? pallets/click #3030

PR: https://github.com/pallets/click/pull/3030 (Differentiate absence of value and value of absence for `default` and `flag_value` arguments)
Perspective: after_merge. Executed: yes, 20 runs.

## Recommendations

- #3054: **Clarify intended behaviour**. the expected behaviour is not defined or is disputed in the sources; observed 7.1.2: returned None (NoneType); 8.0.1: returned None (NoneType); 8.2.1: returned None (NoneType); reported-9caedb92: returned 'False' (str); 8.2.2: returned 'False' (str); pre-fix: returned 'False' (str); fix: returned 'False' (str); reported-10b77f98: returned 'False' (str); 8.3.0: returned 'False' (str); 8.3.1: returned 'False' (str); the issue is already closed; this finding suggests revisiting that decision or its explanation
- #3054: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: callback= is not supported by the click_option template; is_eager= is not supported by the click_option template
- #3024: **Evidence supports closure for the reported scenario**. i3024_s1: reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on 7.1.2, 8.0.1, 8.2.1, fix, reported-10b77f98, 8.3.0, 8.3.1
- #3024: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: shares the destination 'transformation' with another option (the template runs one option); the configuration uses features the safe template cannot express: flag_value=Mode.FOO is not a literal; type=click.UNPROCESSED (only str, int, float and bool are supported); shares the destination 'mo; the configuration uses features the safe template cannot express: type=ConfigParamType() (only str, int, float and bool are supported); shares the destination 'config' with another option (the templat
- #3050: **Evidence supports closure for the reported scenario**. i3050_s2: reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on 7.1.2, 8.0.1, 8.2.1, fix, reported-10b77f98, 8.3.0, 8.3.1
- #3025: **Evidence supports closure for the reported scenario**. i3025_s1: reproduced on reported-9caedb92, 8.2.2, pre-fix; expected behaviour on 7.1.2, 8.0.1, 8.2.1, fix, reported-10b77f98, 8.3.0, 8.3.1
- #3085: **Keep open for further investigation**. i3085_s1: NOT_REPRODUCED (the version the reporter called bad (8.3.0) and the version they called good (8.2.1) behaved the same here); the issue is already closed; this finding suggests revisiting that decision or its explanation; a control from this report changed behaviour at the PR (see the separate recommendation)
- #3085: **Review a behaviour change introduced by the PR**. i3085_s1_given: behaviour changed between the PR's parent and its merge commit: pre-fix returned 'Flag' (str); fix exited 2 before receiving a value: Error: Option '--name' requires an argument.
- #3028: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: type=click.Choice(MyOpt) (only str, int, float and bool are supported); prompt= is not supported by the click_option template; the issue is already closed; this finding suggests revisiting that decision or its explanation
- #3084: **Add a regression test for an uncovered scenario**. no version where the problem occurs is among the investigated versions; the configuration uses features the safe template cannot express: shares the destination 'livereload' with another option (the template runs one option); the configuration uses features the safe template cannot express: shares the destination 'build_type' with another option (the template runs one option)
- #2012: **Add a regression test for an uncovered scenario**. the configuration uses features the safe template cannot express: flag_value=Class1 is not a literal; shares the destination 'config_cls' with another option (the template runs one option); flag_value=Class2 is not a literal; the issue is already closed; this finding suggests revisiting that decision or its explanation
- #1992: **Request additional reproduction information**. no code the safe templates can parse (a call or option declaration); the issue is already closed; this finding suggests revisiting that decision or its explanation
- all: **Consider linking related issues**. i3024_s1 and i3025_s1 use the same normalised configuration
- all: **Consider linking related issues**. i3024_s5 and i3025_s1 use the same normalised configuration
- all: **Review whether a release backport is required**. 8.2.2: 4 scenario(s) reproduced, 0 showed the expected behaviour; Release support status unknown

## Outcomes

- i3054_s2 `i3054_s2`: NEEDS_CLARIFICATION. the expected behaviour is not defined or is disputed in the sources; observed 7.1.2: returned None (NoneType); 8.0.1: returned None (NoneType); 8.2.1: returned None (NoneType); reported-9caedb92: returned 'False' (str); 8.2.2: returned 'False' (str); pre-fix: returned 'False' (str); fix: returned 'False' (str); reported-10b77f98: returned 'False' (str); 8.3.0: returned 'False' (str); 8.3.1: returned 'False' (str)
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
- i3085_s1 `i3085_s1`: NOT_REPRODUCED. the version the reporter called bad (8.3.0) and the version they called good (8.2.1) behaved the same here; symptom resolved from 8.3.0: returns 'Default' (str)
- i3085_s1 `i3085_s1_given`: INCONCLUSIVE. the control behaviour differed on 7.1.2, fix, reported-10b77f98, 8.3.0, 8.3.1; behaviour changed between the PR's parent and its merge commit: pre-fix returned 'Flag' (str); fix exited 2 before receiving a value: Error: Option '--name' requires an argument.
- i2012_s4 `i2012_s4`: NOT_REPRODUCED. the version the reporter called bad (8.0.1) and the version they called good (7.1.2) behaved the same here; symptom resolved from 8.0.1: returns 1 (int)
- i2012_s4 `i2012_s4_given`: PRESERVED. the control behaviour was observed on every tested version; expected resolved from 7.1.2: returns 1 (int)
- i3054_s1 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: callback= is not supported by the click_option template; is_eager= is not supported by the click_option template
- i3024_s2 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'transformation' with another option (the template runs one option)
- i3024_s3 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: flag_value=Mode.FOO is not a literal; type=click.UNPROCESSED (only str, int, float and bool are supported); shares the destination 'mode' with another option (the template runs one option); flag_value=Mode.BAR is not a literal
- i3024_s4 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: type=ConfigParamType() (only str, int, float and bool are supported); shares the destination 'config' with another option (the template runs one option); flag_value=NO_CONFIG is not a literal
- i3028_s1 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: type=click.Choice(MyOpt) (only str, int, float and bool are supported); prompt= is not supported by the click_option template
- i3084_s1 `None`: NOT_EXECUTED. no version where the problem occurs is among the investigated versions
- i3084_s2 `None`: NOT_EXECUTED. no version where the problem occurs is among the investigated versions
- i3084_s3 `None`: NOT_EXECUTED. no version where the problem occurs is among the investigated versions
- i3084_s4 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'livereload' with another option (the template runs one option)
- i3084_s5 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'build_type' with another option (the template runs one option)
- i3084_s6 `None`: NOT_EXECUTED. no version where the problem occurs is among the investigated versions
- i3084_s7 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: type=click.Path(exists=True) (only str, int, float and bool are supported)
- i2012_s1 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: flag_value=Class1 is not a literal; shares the destination 'config_cls' with another option (the template runs one option); flag_value=Class2 is not a literal
- i2012_s2 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: flag_value=EnumClass.FOO is not a literal
- i2012_s3 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: flag_value=EnumClass.FOO is not a literal; type=EnumClass (only str, int, float and bool are supported)
- i2012_s5 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'multitype_borked' with another option (the template runs one option)
- i2012_s6 `None`: NOT_EXECUTED. the configuration uses features the safe template cannot express: shares the destination 'multitype_borked2' with another option (the template runs one option)
- i1992_s1 `None`: NOT_EXECUTED. no code the safe templates can parse (a call or option declaration)

## SIE

{"mode": "live", "calls": 37, "by_status": {"ok": 37}, "live_requests": 25, "recorded_reused": 12, "input_tokens_reported": 38830, "credits_reported": 104.0, "estimated_tokens": 37227, "estimated_credits": 323.48, "models": ["-", "Qwen/Qwen3-Embedding-4B", "Qwen/Qwen3-Reranker-4B", "fastino/GLiNER2.5-Decide", "fastino/gliner2-large-v1"]}
