# Demo

A walk-through of about four minutes. Most of it uses committed evidence and needs no Docker, network or keys. Each
step is labelled:

- **Recorded**: a committed report opened from `evidence/`. **Live**: run in the terminal.
- **Autonomous**: a ranking strategy chose the test. **Guided**: the operator chose it.

Open the overview first: `open evidence/index.html` (macOS), `xdg-open evidence/index.html` (Linux), or
`python -m http.server -d evidence 8000`.

## 1. A green test that tested a different bug (recorded, autonomous, SIE-led)

Open `evidence/kestra-231-blind-sie-20261204T111441Z-096b44/report.html`. The SIE-chosen test failed twice on the
baseline and passed twice on the fix, so a plain red-to-green check would accept it. The evidence chain shows why
Regression Replay does not:

- **Text overlap: all.** The test's source mentions every value from the reported input.
- **Observed failure: different condition.** The assertion that failed concerns a null next to a wrapper, not a
  wrapper holding `null`, and its message mentions none of the reported values.
- **Verdict: UNVERIFIED.**

## 2. SIE picks the right test (recorded, autonomous, SIE-led)

Open `evidence/kestra-208-blind-sie-20261204T111447Z-483061/report.html`. The SIE panel shows the model, the discovered
and ranked counts, the three highest raw scores (not probabilities), the latency, tokens and credits, and whether the
execution supported the selection. The test failed on the baseline for the reported reason and passed on the fix.

## 3. Plan and approval (live, autonomous)

Do not load an SIE key for this step. The plan records SIE as unavailable, and no credits are spent.

```bash
P=profiles/python-humanize/profile.toml
rr plan --repo ../humanize --profile $P --runs-dir runs/demo \
  --claim examples/cases/humanize-479.claim.toml \
  --baseline d16e6352c9785c5ab86de0133222bd22e89b0db2 \
  --candidate 318888db38ac12e5aaf3144546a11b8ebe60555d --strategy bm25
rr approve runs/demo/<run-id> --by "<name>"
rr run runs/demo/<run-id> --repo ../humanize --profile $P --report
```

The claim names no test. The approval screen shows the test, the overlay diff, the image digest, the limits (no
network) and the scope digest that the approval binds to. A live run is a demonstration and is not part of the
evaluation.

## 4. The holdout (recorded, autonomous)

Open `evidence/humanize-479-holdout-bm25-20261204T104059Z-869338/report.html`. The code was frozen and the label
committed before ranking. Before the fix the test failed twice with `OverflowError` from `humanize/time.py`. After the
fix it passed twice, and the imported module hashes equal each revision's Git blobs. A later SIE-led run of the same
test is labelled `post-freeze` and is kept out of the headline numbers.

## 5. When the first test proves nothing (recorded, guided, then autonomous)

Open `evidence/kestra-208-guided-20261204T095727Z-efef6a/report.html`. The operator chose the ordinary 1,100-row test
first, on purpose, to exercise the retry. It passed on both commits (NOT_DEMONSTRATED). The agent then chose one
alternative, a human approved it, and it verified. This is a guided demonstration of the retry path, not an autonomous
first-choice failure.

## 6. Unsafe actions stay blocked (live)

```bash
rr demo-blocked --runs-dir runs/demo
```

Even with an approval bound to the exact push scope, the push to `main`, the force push, the production-code edit and
the Docker-socket request are all denied, and zero workers launch.

## 7. Honest comparisons (recorded)

In `evidence/index.html`, open "Verifier comparison" and "Test selection and SIE usage". On the same recorded runs, a
plain red-to-green check accepts the #231 sibling test where Regression Replay does not. SIE and BM25 chose the same
top test on every query, so these cases do not show an SIE selection advantage. The figures there are generated from
`benchmarks/results/metrics.json`.
