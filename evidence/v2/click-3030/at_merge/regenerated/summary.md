# pallets/click PR #3030: at_merge coverage (regenerated)

REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged.

Execution status: **not executed** (0 of 20 planned container runs, 10 versions x 2 repeats; 0 of 300 planned observations with a valid result).

| Stage | Reports |
| --- | --- |
| Discovered | 15 |
| Selected for investigation | 9 |
| With planned experiments | 4 |
| With execution observations | 0 |
| With valid evidence | 0 |
| Complete coverage | 0 |
| Partial coverage | 0 |
| Nothing executed | 9 |
| Without an executable scenario | 5 |
| Closure supported for the tested scenario | 0 |
| Clarification needed | 0 |
| Further investigation needed | 9 |

15 experiments, 22 scenarios (14 not executable), 0 container runs.

Decision record (`decision.json`): scope **incomplete**; closure supported for 0 of 9 selected issues, withheld for 4; 9 need review.

| Issue | Recorded status | Coverage | Decision | Draft kind | Recommendation |
| --- | --- | --- | --- | --- | --- |
| #3024 Click 8.2.2 breaks auto-reloader-active on flask --debug | closed (snapshot, retrieved 2026-12-05) | none | Not executed (0 of 80 planned observations valid; closure withheld) | No execution, Already closed in the recorded snapshot | Run the planned experiments before deciding |
| #3025 MkDocs \`use_directory_urls: true\` bug with \`click==8.2.2\` | closed (snapshot, retrieved 2026-12-05) | none | Not executed (0 of 40 planned observations valid; closure withheld) | No execution, Already closed in the recorded snapshot | Run the planned experiments before deciding |
| #3028 \`click.Choice\` prompt with \`StrEnum\` displays enum values but requires enum name… | closed (snapshot, retrieved 2026-12-05) | none | Not executable with the current templates (nothing planned; closure not applicable) | Unsupported configuration, Already closed in the recorded snapshot | Add a regression test for an uncovered scenario |
| #2012 \`flag_value\` is passed through \`ParamType.convert\` | closed (snapshot, retrieved 2026-12-05) | none | Not executable with the current templates (0 of 40 planned observations valid; closure withheld) | No execution, Already closed in the recorded snapshot | Add a regression test for an uncovered scenario |
| #2514 make \`flag_value=None\` actually set flag value to \`None\` | closed (snapshot, retrieved 2026-12-05) | none | Not executable with the current templates (nothing planned; closure not applicable) | Unsupported configuration, Already closed in the recorded snapshot | Add a regression test for an uncovered scenario |
| #2610 The \`flag_value\` shadows \`default\` in \`click.option()\` | closed (snapshot, retrieved 2026-12-05) | none | Not executable with the current templates (nothing planned; closure not applicable) | Unsupported configuration, Already closed in the recorded snapshot | Add a regression test for an uncovered scenario |
| #2897 Boolean flags are always False | closed (snapshot, retrieved 2026-12-05) | none | Not executed (0 of 140 planned observations valid; closure withheld) | No execution, Already closed in the recorded snapshot | Run the planned experiments before deciding |
| #2894 Click 8.2.0 ignores is_flag options that have a type | closed (snapshot, retrieved 2026-12-05) | none | Insufficient reproduction information (nothing planned; closure not applicable) | No execution, Already closed in the recorded snapshot | Request additional reproduction information |
| #1992 Binary flags vs \`default=None\`: semantics and issue with prompt | closed (snapshot, retrieved 2026-12-05) | none | Insufficient reproduction information (nothing planned; closure not applicable) | Insufficient reproduction information, Already closed in the recorded snapshot | Request additional reproduction information |

Draft kinds: reproduced_and_resolved = Reproduced and resolved; still_reproducible = Still reproducible; expected_disputed = Expected behaviour disputed; insufficient_information = Insufficient reproduction information; unsupported_configuration = Unsupported configuration; no_execution = No execution; partial_execution = Partial execution; infrastructure_failure = Infrastructure failure; invalid_evidence = No valid evidence; behaviour_change_via_control = Behaviour change found through a control; already_closed_review = Already closed: review recommended; already_closed = Already closed in the recorded snapshot; not_reproduced = Not reproduced; evidence_incomplete = Evidence incomplete: partial execution; mixed_evidence = Mixed evidence: review required; intermittent = Intermittent: review required; partial_resolution = Partial resolution: review required; resolved_before_pr = Already working before this PR
