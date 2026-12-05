# pallets/click PR #3030: after_merge coverage (regenerated)

REGENERATED. Recomputed from the recorded evidence by benchmarks/v2/regenerate.py with the current evidence-aware rules. The original outcomes.json, drafts/ and report files from the run are unchanged.

Execution status: **complete** (20 of 20 planned container runs, 10 versions x 2 repeats).

| Stage | Reports |
| --- | --- |
| Discovered | 21 |
| Selected for investigation | 9 |
| With planned experiments | 6 |
| With execution observations | 6 |
| With valid evidence | 6 |
| Complete coverage | 3 |
| Partial coverage | 3 |
| Nothing executed | 3 |
| Without an executable scenario | 3 |
| Closure supported for the tested scenario | 3 |
| Clarification needed | 1 |
| Further investigation needed | 5 |

17 experiments, 26 scenarios (18 not executable), 20 container runs.

| Issue | Recorded status | Coverage | Draft kind | Recommendation |
| --- | --- | --- | --- | --- |
| #3054 flag_value:str and default=False produces str value | closed (snapshot, retrieved 2026-12-05) | partial | Expected behaviour disputed, Partial execution, Already closed: review recommended | Clarify intended behaviour |
| #3024 Click 8.2.2 breaks auto-reloader-active on flask --debug | closed (snapshot, retrieved 2026-12-05) | partial | Reproduced and resolved, Partial execution | Evidence supports closure for the reported scenario |
| #3050 flag_value is a string "False" | closed (snapshot, retrieved 2026-12-05) | complete | Reproduced and resolved | Evidence supports closure for the reported scenario |
| #3025 MkDocs \`use_directory_urls: true\` bug with \`click==8.2.2\` | closed (snapshot, retrieved 2026-12-05) | complete | Reproduced and resolved | Evidence supports closure for the reported scenario |
| #3085 Optional Value does not work anymore | closed (snapshot, retrieved 2026-12-05) | complete | Behaviour change found through a control, Already closed: review recommended | Keep open for further investigation |
| #3028 \`click.Choice\` prompt with \`StrEnum\` displays enum values but requires enum name… | closed (snapshot, retrieved 2026-12-05) | none | Unsupported configuration, Already closed in the recorded snapshot | Add a regression test for an uncovered scenario |
| #3084 Bug: Optional value not optional anymore | closed (snapshot, retrieved 2026-12-05) | none | Unsupported configuration, Already closed in the recorded snapshot | Add a regression test for an uncovered scenario |
| #2012 \`flag_value\` is passed through \`ParamType.convert\` | closed (snapshot, retrieved 2026-12-05) | partial | Partial execution, Already closed: review recommended | Add a regression test for an uncovered scenario |
| #1992 Binary flags vs \`default=None\`: semantics and issue with prompt | closed (snapshot, retrieved 2026-12-05) | none | Insufficient reproduction information, Already closed in the recorded snapshot | Request additional reproduction information |

Draft kinds: reproduced_and_resolved = Reproduced and resolved; still_reproducible = Still reproducible; expected_disputed = Expected behaviour disputed; insufficient_information = Insufficient reproduction information; unsupported_configuration = Unsupported configuration; no_execution = No execution; partial_execution = Partial execution; infrastructure_failure = Infrastructure failure; invalid_evidence = No valid evidence; behaviour_change_via_control = Behaviour change found through a control; already_closed_review = Already closed: review recommended; already_closed = Already closed in the recorded snapshot; not_reproduced = Not reproduced
