# Reproduce the runs

The [README quick start](../README.md#quick-start) opens the saved reports; the offline rebuild of the Click plan is
[below](#rebuild-the-click-plan). This page has the longer walkthroughs: running the experiments with Docker, using live Superlinked SIE, replaying one
existing test, and recomputing the evaluation. Run every command from the repository root in a macOS or Linux shell.
On Windows, start with [Windows (PowerShell)](#windows-powershell).

## Rebuild the Click plan

The install and the clone need internet access. The investigation itself uses saved GitHub snapshots and recorded
SIE responses, so it sends no SIE request and needs no API key.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
git clone https://github.com/pallets/click.git ../workspaces/click

rr investigate https://github.com/pallets/click/pull/3030 \
  --repo ../workspaces/click --profile profiles/pallets-click/profile.toml \
  --out runs/click-3030 --versions 8.2.1,8.2.2,8.3.0,8.3.1 \
  --sie recorded --sie-store evidence/v2/click-3030/sie \
  --snapshots evidence/v2/click-3030/github --offline
```

Look for **21 related issues, 9 investigated, 26 experiments and 0 live requests**. The recorded run planned 17;
the current planner can also plan #3084's scenarios and adds control commands.
The command stops at the approval step. Compare `runs/click-3030/plan.json` with the
[original plan](../evidence/v2/click-3030/after_merge/plan.json) or read the
[completed run](../evidence/v2/click-3030/after_merge/report.md).

Add `--perspective at_merge` to limit the investigation to what maintainers knew when the PR merged. The
[investigation guide](v2.md) explains the perspectives, the supported cases and the outcomes.

## Run the experiments with Docker

Review `runs/click-3030/plan.json` and `runs/click-3030/test_rr_scenarios.py` first.
Dependency preparation uses the network. The approved experiments run offline. The terminal asks you to confirm the
plan.

```bash
P=profiles/pallets-click/profile.toml
rr doctor --profile "$P" --repo ../workspaces/click
rr prepare --repo ../workspaces/click --profile "$P" --revision 00fadb8904387158ce6e9aa1573be770446895c1
rr investigation-approve runs/click-3030 --by "Your Name" --channel terminal
rr investigation-run runs/click-3030 --repo ../workspaces/click --profile "$P"
```

`rr doctor --profile` checks what this profile needs here: the Docker daemon, the pinned image and its platform, the
prepared dependency cache and its pins, the clone's history and free disk space. It leads with the first problem and
its remedy, and it runs no repository code. `rr prepare` prints a preview (image, network, command, cache volume,
limits and a scope digest) and runs nothing until you type `approve`, or pass
`--confirm <first 12+ characters of the digest> --by "Your Name"`. If preparation fails, it prints the first
actionable error with a remedy and the path of the full log.

- Behind a proxy that intercepts TLS, pass that network's CA bundle: `rr prepare ... --ca-bundle corp-ca.pem`. pip
  and Python trust it; certificate verification stays on, and the bundle's SHA-256 is part of the approval.
- Without network access, prepare a pytest profile from local wheels: `rr prepare ... --wheels ./wheels`. The
  container has no network, pip installs only those wheels (`--no-index`, binary only), and each wheel's SHA-256 is
  listed in the preview and bound to the approval.

Open `runs/click-3030/report.html` to inspect your results.

## SIE modes

| Mode | Behaviour |
| --- | --- |
| `--sie recorded` | Reuse saved responses. Stop if a discovery recording is missing. |
| `--sie off` | Use BM25 keyword ranking and rule-based extraction. |
| `--sie plan` | Estimate requests and cost without sending them. |
| `--sie live` | Send approved requests and label any reused responses. New requests can spend credits. |

With `--sie off`, the Click command above relates 18 reports and plans 14 experiments: the without-SIE arm of the
[comparison](results.md#with-and-without-sie).

## Use live Superlinked SIE

For a live investigation, keep `SIE_API_KEY` in your environment and run `rr sie-warmup --spend` first, because a
cold model can take 5 to 15 minutes to load. Review the [example budget](../evidence/v2/sie-budget.json)
and create your own copy under `runs/` with your chosen limits. Approve it with
`rr sie-approve --budget runs/budget.json --by "Your Name" --channel terminal`.
In the Click example, choose a fresh output directory and replace `--sie recorded --sie-store evidence/v2/click-3030/sie`
with `--sie live --sie-budget runs/budget.json`. The `--offline` flag controls GitHub snapshots only.
A fresh output directory keeps new SIE recordings separate from the published evidence.

The [SIE client](../src/regression_replay/investigate/sie.py) logs each call. If an SIE discovery call fails, V2 stops
unless you pass `--allow-sie-fallback`, which uses labelled BM25 ranking.
Add `--sie-experimental` to run GLiNER2 extraction and GLiNER2.5-Decide classification.
In V1, a failed primary SIE ranking stops the run with `UNVERIFIED`. See [V1 request format and costs](sie-integration.md),
[cold starts, rate limits and failures](sie-reliability.md) and the [live SIE demo on Kestra #231](demo.md).

## Replay one existing test with Humanize #479

This is the test replay (V1). With Docker running, prepare the dependencies and plan the replay. Leave `SIE_API_KEY`
unset for this example. It uses the same BM25 strategy as the frozen holdout.

```bash
git clone https://github.com/python-humanize/humanize.git ../workspaces/humanize
P=profiles/python-humanize/profile.toml
BASE=d16e6352c9785c5ab86de0133222bd22e89b0db2
FIX=318888db38ac12e5aaf3144546a11b8ebe60555d
rr prepare --repo ../workspaces/humanize --profile "$P" --revision "$FIX"
rr plan --repo ../workspaces/humanize --profile "$P" \
  --claim examples/cases/humanize-479.claim.toml \
  --baseline "$BASE" --candidate "$FIX" --strategy bm25
```

`tests/test_time.py` is parametrized, so its test IDs come from `pytest --collect-only`, which imports the
repository's test modules. `rr plan` does not do that on its own: it prints the files it withheld, a preview of the
network-less collection container and a scope digest, and the plan has no candidate yet. After reviewing the preview,
run the same `rr plan` command again with `--allow-collection <first 12+ characters of that digest> --by "Your Name"`.
The approval is recorded in the run's audit log.

Review the test, diff and limits. Use the run directory printed by `rr plan` in place of `runs/RUN_ID`.

```bash
rr approve runs/RUN_ID --by "Your Name"
rr run runs/RUN_ID --repo ../workspaces/humanize --profile "$P" --report
```

The [frozen replay](../evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.md) and
[later SIE replay](../evidence/humanize-479-postfreeze-sie-20261204T111453Z-2b17f1/report.md) are separate runs.

## Show a blocked unsafe action

```bash
rr demo-blocked --runs-dir runs/demo
```

The [recorded demo](../evidence/blocked-push-20261204T104424Z-1e1696/blocked.json) denied all four requests and
launched zero workers, even with approval for the attempted push. [View the safety report](img/report-blocked.png)

## Re-check every recorded replay offline

```bash
python benchmarks/recheck.py
```

No keys, Docker or upstream clones. It verifies every committed XML, test source, claim fingerprint and approval,
reproduces each recorded verdict, recomputes it under the current rules, prints the Kestra #231 four-cell diagnostic and
the control comparison, and exits 1 on any mismatch. [What it recomputes](verification.md#re-check-the-recorded-evidence).

It also checks every recorded file byte for byte against `benchmarks/evidence.sha256`: each file under `evidence/`
(except the `regenerated/` folders, which `benchmarks/v2/regenerate.py --check` covers) and `benchmarks/runs.json`.
That includes the files the verdicts are not recomputed from, such as `report.json`, `events.jsonl` and
`approvals.json`, so a changed record cannot reach the dashboard either: `site/build.py --check` runs the same check.
The manifest lists the bytes of the original submission (commit `8873a48`); an existing line is never rewritten, and
new evidence only adds lines (`python benchmarks/evidence_manifest.py --add <folder>`). The same check needs no Python:

```bash
shasum -a 256 -c --quiet benchmarks/evidence.sha256      # macOS; on Linux: sha256sum -c --quiet benchmarks/evidence.sha256
```

```powershell
Get-Content benchmarks\evidence.sha256 | ForEach-Object { $h, $p = $_ -split '  ', 2
  if ((Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower() -ne $h) { "MISMATCH $p" } }
```

## Recompute the evaluation

To reproduce both search strategies of the issue investigations, keep full clones with tags under `../workspaces/`.
If you already cloned Click and Humanize above, only the MongoDB plugin clone remains.

```bash
git clone https://github.com/kestra-io/plugin-mongodb.git ../workspaces/plugin-mongodb
python benchmarks/v2/evaluate.py          # with and without SIE, plus the GLiNER ablation
python benchmarks/v2/sie_comparison.py    # which reports each arm found, selected and planned
```

On the current code `sie_comparison.py` exits 1: the planner changed after the submission, so the Click #3030 reruns
plan more experiments than the recorded `results.json`. The differences are listed in
[sie-integration.md](sie-integration.md#how-to-reproduce).

The scripts read local clones, snapshots and saved outcomes. They recompute discovery, planning and scoring without
rerunning the containers, and they send no SIE request. The test replay figures are recomputed with
`python benchmarks/evaluate.py metrics` and `python benchmarks/evaluate.py verifiers`; see
[evaluation.md](evaluation.md#reproducing) for every subcommand.

## Add a repository

A repository needs a profile before anything runs. Draft one from a full clone; the draft reads `pyproject.toml` and
the file tree with Git, so no repository code runs:

```bash
git clone https://github.com/OWNER/REPO.git ../workspaces/REPO
rr profile init --repo ../workspaces/REPO --name OWNER/REPO --out profiles/REPO/profile.toml
rr profile check profiles/REPO/profile.toml --repo ../workspaces/REPO
rr doctor --profile profiles/REPO/profile.toml --repo ../workspaces/REPO
rr prepare --repo ../workspaces/REPO --profile profiles/REPO/profile.toml --revision FULL_SHA
```

Resolve every `TODO` line in the draft first: it lists the test dependencies the project declares, which you pin to
versions that fit the revisions you will replay. `rr profile check` names each problem with a remedy (unpinned
requirements, missing source or test folders, a build backend that is not pinned, an image without a digest). Use a
full clone: a shallow one cannot answer ancestry, version or backport questions, and `rr doctor` reports it.

## Add a template

Generated experiments come from a closed set of templates, `click_option` and `python_call` (plus `existing_test`,
which runs a test the project already has). A template turns typed, reviewed parameters into one test-only file; it
never accepts free text as code. To add one:

1. Add its name to `ExperimentSpec.template` in `src/regression_replay/investigate/models.py`.
2. Write a `validate_<name>` function in `investigate/templates.py` that accepts only named fields with allow-listed
   shapes (identifiers by pattern, values as JSON literals or the typed forms `_value` knows) and refuses everything
   else with `TemplateError`. Call it from `validate`.
3. Add its rendering to `render`. Put every parameter into the file with `repr()` or an allow-listed mapping, and
   record the approved spec's fingerprint, as the existing templates do.
4. Add the template to `CASES` in `tests/unit/test_template_contract.py`: a valid example, a copy with hostile text
   in a literal, and the inputs it must refuse. Until then, that test fails.
5. Never change what an existing rendering produces. Recorded plans are re-rendered byte for byte to check their
   approved test file hash. If the output of a template already in use must change, add a new rendering number to
   `templates.RENDERINGS`, keep the old one, and add its digest to `GOLDEN` in the same test.

```bash
python -m pytest -q tests/unit/test_template_contract.py tests/test_v2_container_comparison.py
```

The contract test checks that each template refuses fields outside its schema, keeps hostile text as data (the
rendered test has the same syntax tree with or without it), renders the same file twice, compiles, defines exactly
one test per experiment and leaves every existing rendering unchanged.

## Windows (PowerShell)

The offline proof and the test suite run on Windows; CI checks both on `windows-latest`, with the default checkout
and with `core.autocrlf=true`, from a folder whose path contains a space. The Docker stages (`rr prepare`, `rr run`,
`rr investigation-run`) are tested on macOS and Linux only.

```powershell
git clone https://github.com/diyaavirmani/regression-replay.git C:\src\regression-replay
cd C:\src\regression-replay
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python benchmarks\recheck.py
python -m pytest -q
```

`recheck.py` should end with `Attempts 11:` and exit 0. Nothing needs `PYTHONUTF8`: every file is read and written
as UTF-8 explicitly.

- **Line endings.** `.gitattributes` tells Git never to convert `evidence/` or `benchmarks/results/`, whatever
  `core.autocrlf` says, because the proof compares those files byte for byte with their recorded SHA-256 digests
  (`benchmarks/results/recheck.json` too: a changed line ending is a change).
  When `rr` exports a revision to run its tests, it overrides `core.autocrlf` and `core.eol` for that export, so the
  test that runs has exactly the bytes that were hashed and approved, whatever your own Git settings are.
- **Long paths.** The deepest recorded file is 184 characters below the repository root, and Windows limits a path to
  260 characters unless long paths are enabled. Keep the clone's full path under 70 characters (as above), or enable
  long paths in Windows and run `git config --global core.longpaths true` before cloning.

### Repair a copy whose line endings were converted

A copy cloned before `.gitattributes` existed, or one rewritten by an editor or a sync tool, can carry CRLF line
endings. `recheck.py` then prints `MISMATCH: ... does not match its recorded SHA-256` and exits 1. Git does not
rewrite those files on its own because it treats them as unchanged, so remove and restore them. This touches only
the recorded evidence and results, never your own files:

```powershell
git pull
Remove-Item -Recurse -Force evidence, benchmarks\results
git checkout -- evidence benchmarks/results
python benchmarks\recheck.py
```

A fresh clone into a short path works as well.

## Run the tests

```bash
python -m pytest -q
```

The product tests run offline without Docker or SIE credentials. They also check the model list, benchmark numbers
and report links.
