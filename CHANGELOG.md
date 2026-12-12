# Changelog

All notable changes to Regression Replay are listed here, in the style of [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Nothing has been tagged or published to a package index; the version in `pyproject.toml` is still 0.2.0.

## Unreleased

Post-deadline work after the submission commit `8873a48`, on `main` since 2026-12-12. List it with `git log --oneline 8873a48..HEAD`.
The archived figures are unchanged: 7 of 11 recorded attempts VERIFIED and 0 of 4 false verifications on control
attempts. Re-decided under stricter rules, the same recordings give 3 VERIFIED (rules v2) and 2 VERIFIED (rules v3);
see `counts` in [`benchmarks/results/recheck.json`](benchmarks/results/recheck.json).

### Added

- An 80-second narrated demo video, [`docs/img/regression-replay-demo.mp4`](docs/img/regression-replay-demo.mp4),
  with captions and a [transcript](docs/demo-transcript.md), linked from the README.
- Rules v3: a typed proof chain behind every positive verdict, re-checked next to rules v1 and v2; rules v2 is frozen
  verbatim in [`rules_v2.py`](src/regression_replay/rules_v2.py) (`a1c1c86`, `f33c647`, `4131925`).
- Closure is withheld when an issue's required evidence is incomplete, and those commands exit with status 4
  (`ed096ae`, `26b9c94`).
- One decision record, `rr.decision/1`, read by every surface of every recorded investigation (`180a591`, `16c9d6c`).
- Windows offline proof: CI on `windows-latest` with the default and a CRLF checkout, a path with spaces and a negative
  control (`dfec737`, `2342f23`, `a2672b0`).
- Byte manifest [`benchmarks/evidence.sha256`](benchmarks/evidence.sha256): every recorded file is bound to the bytes of
  the submission, and new evidence only adds lines (`a85de6b`, `ce2de61`).
- Hybrid retrieval ablation, zero SIE calls for local strategies, hardened SIE modes, bounded recovery with
  `rr next-attempt`, a per-inference trace and validated GLiNER proposals (`cc504dd`); SIE measurements of the
  ablation arms and of the Kestra #231 recovery rerank (`1bf123b`, `926277e`, `299fd00`).
- Two runs executed on 2026-12-12: Kestra #231 bounded recovery and the rebuilt Click #3030 investigation
  ([`evidence/rerun/README.md`](evidence/rerun/README.md), `965a919`).
- Evaluation v3 on 30 unseen reports from five Python repositories, frozen before measurement
  ([`docs/evaluation-v3.md`](docs/evaluation-v3.md), `d1d5b9b`), and attempt 1 executed on 29 of them with approvals
  (`2dbb6be`). Rules v3 gave 0 of 12 strict false verifications (plain red-to-green: 8) but accepted 0 of 17 valid
  positives (plain: 15), so two of the three declared thresholds are not met. The five proposed second attempts ran
  on 2026-12-13: no real fix recovered (0 of 2), and on two controls the second test went red then green, so plain
  red-to-green over any attempt reaches 10 of 12 false verifications while rules v3 stay at 0 of 12
  ([`docs/evaluation-v3.md`](docs/evaluation-v3.md#second-attempts-2026-12-13)).
- Closure checks every run against its folder, its start and finish times, its approval time and the approved plan's
  scope digest; copied, retimed, stale or malformed runs leave their slot missing (`6d257d6`, `acca8c0`, `c92ac8f`).
- Dashboard: a story-first landing page and a read-only console with one page per sidebar item (Overview, Decisions,
  Replays, Evaluation, SIE). Every figure and quote comes from the build data and is checked by
  `tests/browser/landing.cjs` and `tests/browser/console.cjs`. The earlier workspace and its viewer are removed;
  their old links open the console (`66b7388`, `57e6346`, `8af83f2`, `f507d3a`).
- Approvals bound to the exact run, test identity, bytes and image, with networked preparation gated (`a3bcef3`);
  dynamic pytest collection only after an approved preview (`17ca2a6`).
- `rr profile init` and `rr profile check`, and profile readiness in `rr doctor` (`9067129`, `c0e6a96`).
- CI jobs for the installed wheel and for real containers on fixture code (`2f7541f`).
- Report extraction clause by clause, version history, the reported command as the primary experiment with controls,
  and the recorded reason why a comment scenario is unrelated (`1b4d714`, `6f1a045`, `d0899d3`, `80f68a9`).
- Discovery and selection of pytest tests inside classes (`118abf1`).

### Changed

- Text is read and written as UTF-8 with LF everywhere (`bff2360`, `2c651f8`, `2133584`).
- Container output and exports are capped, and the dependency cache is mounted read-only for test stages (`9c7c5e6`).
- Validators use full matches, the SIE endpoint is https only without redirects, and helper overlays are import based
  (`f0363d1`).
- The legacy planned-count path is retired (`180a591`).
- CI actions are pinned to checkout v6.1.0 and setup-python v6.3.0 (`7f8b6b8`).
- Documentation: Windows use, profile readiness, offline wheels, approvals by stage, adding a repository and a
  template, and the Java investigation gap (`44d9064`, `cd3de0c`, `1487715`, `d3f5907`).

### Fixed

- Recorded evidence stays byte-identical on Windows checkouts, whatever `core.autocrlf` and `core.eol` say
  (`89c7f97`, `5805e4e`).
- The approved test source is kept as the committed blob, byte for byte (`88921a0`).
- Runs that recorded only invalid observations count as insufficient evidence, not as a result (`d1e24bf`).
- A comment is marked unrelated only on a plain statement about its own case (`f3c6b07`, `66e701f`).
- JSON pattern parsing and two proof-chain reason texts (`b6e5244`).
- The container driver compares exactly as the host does (`99830b5`).
- The synthetic challenge writes its hashed files as exact bytes (`7ba707c`).

## 0.2.0 (submission, commit 8873a48, 2026-12-07)

- `rr plan`, `rr approve`, `rr run` and `rr report`: replay an existing test before and after a fix in isolated
  containers and decide whether its failure matches the reported claim.
- `rr investigate`: from a merged PR, find related bug reports, plan experiments and draft replies (Click #3030).
- Superlinked SIE: `Qwen/Qwen3-Reranker-4B` and `Qwen/Qwen3-Embedding-4B`, with two GLiNER stages off by default.
- 11 recorded attempts on Kestra plugin-mongodb and Humanize, and `benchmarks/recheck.py`, which re-checks them offline
  under rules v1 and v2.
- `rr demo-blocked`: the policy refuses a push, a force push, a production edit and Docker socket access.
- Repository profiles for Click, Humanize and the Kestra MongoDB plugin.
- The dashboard, built from the recorded runs by `site/build.py` and deployed with GitHub Pages.
