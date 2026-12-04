Workflow: Maintainers manually check whether a passing regression test would have caught the original bug.
Input: A bug report or review comment, a repository and two commit IDs.
Action: Regression Replay discovers relevant existing tests, ranks them and runs the selected test on both revisions in isolated containers. SIE ranking is integrated and awaiting a live key.
Proof: The report presents independently verified execution evidence and identifies which behavioral claims remain unproven.

# Regression Replay

**Track 2 · Agentic Engineering | Work in progress, 4 December 2026**

A green check on a bug-fix pull request does not tell a reviewer whether the regression test would have caught the original bug. Regression Replay answers that question with execution evidence: it finds an existing test, runs the *identical* test on the commit before and after the fix in disposable containers, and only reports **VERIFIED** when the baseline fails for the reported reason and the candidate passes.

## Status (honest)

| Piece | State |
| --- | --- |
| Isolated runner (Docker, no network, no host mounts, no Docker socket) | implemented, used on real history |
| Gradle/JUnit 5 adapter, JUnit XML evidence, deterministic verdicts | implemented, used on real history |
| Kestra plugin-mongodb #231 guided replay | **VERIFIED** on real history (2 fresh runs per revision) |
| Human approval bound to a scope digest, audit trail, blocked shared-branch push | implemented and tested |
| pytest adapter with per-revision installation and import-origin proof | implemented, collection verified on Humanize |
| Changed-first, BM25 and SIE rankers over one frozen pool | implemented; live SIE calls pending a configured `SIE_API_KEY` |
| Remaining real cases, evaluation harness, polished report | in progress |

## Quick start

Requirements: Python 3.11+, Git and Docker.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q          # offline product tests, no Docker or network needed
rr doctor
```

A replay has four steps. Planning never runs repository code (except sandboxed pytest collection).

```bash
rr prepare --repo ../plugin-mongodb --profile profiles/kestra-plugin-mongodb/profile.toml --revision <candidate-sha>
rr plan    --repo ../plugin-mongodb --profile profiles/kestra-plugin-mongodb/profile.toml \
           --claim examples/cases/kestra-231.claim.toml --baseline <sha> --candidate <sha> --strategy bm25
rr approve runs/<run-id> --by "Your Name"      # shows revisions, overlay diff, digest, limits
rr run     runs/<run-id> --repo ../plugin-mongodb --profile profiles/kestra-plugin-mongodb/profile.toml --report
```

## License and permission

Released under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example.
