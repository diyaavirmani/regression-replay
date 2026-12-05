# Can we close this issue? python-humanize/humanize #479

PR: https://github.com/python-humanize/humanize/pull/479 (Fix `OverflowError` in `naturaltime`/`precisedelta` for far-future dates)
Perspective: after_merge. Executed: yes, 10 runs.

## Recommendations

- #524: **Keep open for further investigation**. i524_s3: INCONCLUSIVE (no version produced usable evidence); i524_s5: INCONCLUSIVE (no version produced usable evidence)
- all: **Review whether a release backport is required**. 4.15.0: 3 scenario(s) reproduced, 0 showed the expected behaviour; Release support status unknown; 4.16.0: 3 scenario(s) reproduced, 0 showed the expected behaviour; Release support status unknown

## Outcomes

- i524_s1 `i524_s1`: INCONCLUSIVE. no version produced usable evidence; 4.15.0: no valid evidence (infrastructure, setup or validation problem)
- i524_s2 `i524_s2`: INCONCLUSIVE. no version produced usable evidence; 4.15.0: no valid evidence (infrastructure, setup or validation problem)
- i524_s3 `i524_s3`: INCONCLUSIVE. no version produced usable evidence; 4.15.0: no valid evidence (infrastructure, setup or validation problem)
- i524_s4 `i524_s4`: INCONCLUSIVE. no version produced usable evidence; 4.15.0: no valid evidence (infrastructure, setup or validation problem)
- i524_s5 `i524_s5`: INCONCLUSIVE. no version produced usable evidence; 4.15.0: no valid evidence (infrastructure, setup or validation problem)
- i524_s6 `i524_s6`: INCONCLUSIVE. no version produced usable evidence; 4.15.0: no valid evidence (infrastructure, setup or validation problem)
- pr479_t1 `pr479_t1`: RESOLVED_FOR_SCENARIO. reproduced on 4.15.0, 4.16.0, pre-fix; expected behaviour on every tested version with the fix: fix, 4.17.0; symptom resolved from pre-fix: raises OverflowError
- pr479_t2 `pr479_t2`: RESOLVED_FOR_SCENARIO. reproduced on 4.15.0, 4.16.0, pre-fix; expected behaviour on every tested version with the fix: fix, 4.17.0; symptom resolved from pre-fix: raises OverflowError
- pr479_t3 `pr479_t3`: RESOLVED_FOR_SCENARIO. reproduced on 4.15.0, 4.16.0, pre-fix; expected behaviour on every tested version with the fix: fix, 4.17.0; symptom resolved from pre-fix: raises OverflowError
- pr479_c4 `pr479_c4`: PRESERVED. the control behaviour was observed on every tested version
- pr479_c5 `pr479_c5`: PRESERVED. the control behaviour was observed on every tested version
- pr479_c6 `pr479_c6`: PRESERVED. the control behaviour was observed on every tested version
- pr479_c7 `pr479_c7`: PRESERVED. the control behaviour was observed on every tested version

## SIE

{"mode": "live", "calls": 5, "by_status": {"ok": 5}, "live_requests": 5, "recorded_reused": 0, "input_tokens_reported": 14440, "credits_reported": 78.0, "estimated_tokens": 11887, "estimated_credits": 68.75, "models": ["-", "Qwen/Qwen3-Embedding-4B", "Qwen/Qwen3-Reranker-4B", "fastino/gliner2-large-v1"]}
