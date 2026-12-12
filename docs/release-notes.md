# Release notes

Nothing is published to a package index and no tag is pushed. The version in `pyproject.toml` is 0.2.0, the version of
the original submission. Changes since then are listed in the [changelog](../CHANGELOG.md).

## Build and check a release locally

These steps mirror the `package` job in [`tests.yml`](../.github/workflows/tests.yml). Run them from the repository
root in a macOS or Linux shell. The first step needs internet access to install `build` and its build backend.

```bash
WORK="$(mktemp -d)"
python -m pip install build
python -m build --outdir "$WORK/dist" .
```

Install the wheel in a clean virtual environment outside the source tree, so the installed package is what runs:

```bash
cd "$WORK"
python -m venv clean
clean/bin/python -m pip install dist/*.whl
clean/bin/rr --version
clean/bin/rr demo-blocked --runs-dir "$WORK/runs"
```

`rr --version` prints the package version. `rr demo-blocked` asks the policy for a push, a force push, a production
edit and Docker socket access, and records the denials as JSON; it needs no Docker, no network and no SIE key.
On Windows, use `clean\Scripts\rr.exe` and a temporary folder of your choice.

## Check out the original submission

The hackathon submission is commit `8873a48` (2026-12-07). Check it out by SHA:

```bash
git checkout 8873a48
python benchmarks/recheck.py
```

`git checkout -` returns to the branch you were on.
