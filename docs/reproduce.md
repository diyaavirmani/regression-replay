# Reproduce the runs

The [README quick start](../README.md#quick-start) opens the saved reports and rebuilds the Click plan offline. This
page has the longer walkthroughs: running the experiments with Docker, using live Superlinked SIE, replaying one
existing test, and recomputing the evaluation. Run every command from the repository root in a macOS or Linux shell.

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

Look for **21 related issues, 9 investigated, 17 experiments and 0 live requests**.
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
rr doctor
rr prepare --repo ../workspaces/click --profile "$P" --revision 00fadb8904387158ce6e9aa1573be770446895c1
rr investigation-approve runs/click-3030 --by "Your Name" --channel terminal
rr investigation-run runs/click-3030 --repo ../workspaces/click --profile "$P"
```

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

## Recompute the evaluation

To reproduce both search strategies of the issue investigations, keep full clones with tags under `../workspaces/`.
If you already cloned Click and Humanize above, only the MongoDB plugin clone remains.

```bash
git clone https://github.com/kestra-io/plugin-mongodb.git ../workspaces/plugin-mongodb
python benchmarks/v2/evaluate.py          # with and without SIE, plus the GLiNER ablation
python benchmarks/v2/sie_comparison.py    # which reports each arm found, selected and planned
```

The scripts read local clones, snapshots and saved outcomes. They recompute discovery, planning and scoring without
rerunning the containers, and they send no SIE request. The test replay figures are recomputed with
`python benchmarks/evaluate.py metrics` and `python benchmarks/evaluate.py verifiers`; see
[evaluation.md](evaluation.md#reproducing) for every subcommand.

## Run the tests

```bash
python -m pytest -q
```

The product tests run offline without Docker or SIE credentials. They also check the model list, benchmark numbers
and report links.
