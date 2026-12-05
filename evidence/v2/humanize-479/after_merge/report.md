# Can we close this issue? python-humanize/humanize #479

PR: https://github.com/python-humanize/humanize/pull/479 (Fix `OverflowError` in `naturaltime`/`precisedelta` for far-future dates)
Perspective: after_merge. Executed: yes, 10 runs.

## Recommendations

- #524: **Clarify intended behaviour**. the expected behaviour is not defined or is disputed in the sources; observed 4.15.0: raised OverflowError: cannot convert float infinity to integer; 4.16.0: raised OverflowError: cannot convert float infinity to integer; pre-fix: raised OverflowError: cannot convert float infinity to integer; fix: raised OverflowError: cannot convert float infinity to integer; 4.17.0: raised OverflowError: cannot convert float infinity to integer; the expected behaviour is not defined or is disputed in the sources
- all: **Review whether a release backport is required**. 4.15.0: 3 scenario(s) reproduced, 0 showed the expected behaviour; Release support status unknown; 4.16.0: 3 scenario(s) reproduced, 0 showed the expected behaviour; Release support status unknown

## Outcomes

- i524_s1 `i524_s1`: INCONCLUSIVE. the control behaviour differed on 4.15.0, 4.16.0
- i524_s2 `i524_s2`: PRESERVED. the control behaviour was observed on every tested version
- i524_s3 `i524_s3`: NEEDS_CLARIFICATION. the expected behaviour is not defined or is disputed in the sources; observed 4.15.0: raised OverflowError: cannot convert float infinity to integer; 4.16.0: raised OverflowError: cannot convert float infinity to integer; pre-fix: raised OverflowError: cannot convert float infinity to integer; fix: raised OverflowError: cannot convert float infinity to integer; 4.17.0: raised OverflowError: cannot convert float infinity to integer
- i524_s4 `i524_s4`: PRESERVED. the control behaviour was observed on every tested version
- i524_s5 `i524_s5`: NEEDS_CLARIFICATION. the expected behaviour is not defined or is disputed in the sources; observed 4.15.0: raised OverflowError: cannot convert float infinity to integer; 4.16.0: raised OverflowError: cannot convert float infinity to integer; pre-fix: raised OverflowError: cannot convert float infinity to integer; fix: raised OverflowError: cannot convert float infinity to integer; 4.17.0: raised OverflowError: cannot convert float infinity to integer
- i524_s6 `i524_s6`: PRESERVED. the control behaviour was observed on every tested version
- pr479_t1 `pr479_t1`: RESOLVED_FOR_SCENARIO. reproduced on 4.15.0, 4.16.0, pre-fix; expected behaviour on every tested version with the fix: fix, 4.17.0; symptom resolved from pre-fix: raises OverflowError
- pr479_t2 `pr479_t2`: RESOLVED_FOR_SCENARIO. reproduced on 4.15.0, 4.16.0, pre-fix; expected behaviour on every tested version with the fix: fix, 4.17.0; symptom resolved from pre-fix: raises OverflowError
- pr479_t3 `pr479_t3`: RESOLVED_FOR_SCENARIO. reproduced on 4.15.0, 4.16.0, pre-fix; expected behaviour on every tested version with the fix: fix, 4.17.0; symptom resolved from pre-fix: raises OverflowError
- pr479_c4 `pr479_c4`: PRESERVED. the control behaviour was observed on every tested version
- pr479_c5 `pr479_c5`: PRESERVED. the control behaviour was observed on every tested version
- pr479_c6 `pr479_c6`: PRESERVED. the control behaviour was observed on every tested version
- pr479_c7 `pr479_c7`: PRESERVED. the control behaviour was observed on every tested version

## SIE

{"mode": "live", "calls": 5, "by_status": {"ok": 5}, "live_requests": 0, "recorded_reused": 5, "input_tokens_reported": 14440, "credits_reported": 0, "estimated_tokens": 11887, "estimated_credits": 68.75, "models": ["-", "Qwen/Qwen3-Embedding-4B", "Qwen/Qwen3-Reranker-4B", "fastino/gliner2-large-v1"]}
