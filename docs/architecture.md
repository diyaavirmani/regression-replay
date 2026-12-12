# Architecture

Regression Replay answers one question about a code change: does an existing test fail on the commit before the fix,
for the reason the bug report describes, and pass on the commit with the fix?

```
claim (TOML)  ─┐
profile (TOML) ├─> plan ──> approval ──> replay (baseline, candidate) ──> verdict ──> report
2 commit SHAs ─┘    │          │              │                             │
                    │          │              └─ disposable containers      └─ one alternative after pass/pass
                    │          └─ bound to the scope digest
                    └─ discover → rank (changed_first | bm25 | sie)
```

## Inputs

| Input | What it holds | What it must not hold |
|---|---|---|
| Claim (`examples/cases/*.claim.toml`) | symptom, triggering input, expected behaviour, observable (`missing_exception`, `assertion_mismatch`, `exception_raised`), exception types, assertion terms, out-of-scope statements | test names or file paths |
| Profile (`profiles/*/profile.toml`) | repository, adapter, image digest, dependency pins, limits, services, service overlays | answers: keys like `selector`, `expected`, `verdict` are rejected at load time |
| Revisions | two full 40-character SHAs | branch names, tags or short SHAs (refused, because they can move) |

## Stages

1. **Resolve** (`gitrepo.py`). Both SHAs must name commits in a local clone. Snapshots are made with `git archive`, never from a
   working tree.
2. **Discover** (`discovery/`). Java: a brace-matching scanner over comment- and string-masked source finds `@Test`,
   `@ParameterizedTest` and `@RepeatedTest` methods, setup methods, helpers and constants. Python: `ast` parsing plus a sandboxed
   `pytest --collect-only` that gives exact node IDs, parameter IDs included. The pool contains every test in a changed test file
   and every test file that refers to a changed production symbol.
3. **Rank** (`ranking.py`). Three strategies see the same query (`Claim.query_text()`) and the same candidate text
   (`Candidate.rank_text()`): `changed_first` (diff order), `bm25` (k1 1.5, b 0.75) and `sie` (Superlinked Inference Engine
   reranker). A failed ranking raises `RankingError`. Nothing falls back silently to another strategy.
4. **Plan** (`plan.py`). One attempt holds a selector, the test file hash, overlays and services. A *test overlay* copies the
   candidate's test file onto the baseline so that the identical test runs on both sides. A *service overlay* is a
   profile-level replacement fixture, such as `MongoDbContainer.java`, that reads a runner-provided service URI. Overlays are
   restricted to test roots, and build files are refused.
5. **Approve** (`policy.py`). `prepare_workspace` and `execute_test` need an approval whose `scope_digest` equals
   `sha256(canonical JSON of the attempt scope)`. The scope includes the profile fingerprint, which covers the image,
   dependency pins, build settings, limits, repeats, services (image, command, user, capabilities) and service overlays.
   Any change to the selector, overlays or that environment changes the digest, so the change needs a new approval, and
   `rr run` / `rr investigation-run` stop with BLOCKED when the profile on disk differs from the one the plan was made with. Some tools are denied outright and are never launched: `push_branch`,
   `force_push`, `run_shell`, `modify_production_code`, `mount_host_path`, `use_host_docker_socket` and others.
6. **Replay** (`replay.py`, `sandbox.py`, `adapters/`). Each side and each repeat gets a fresh container (details below). The
   repeats are interleaved (baseline 1, candidate 1, baseline 2, candidate 2), and the run stops early when repeat 1 is invalid.
7. **Verify** (`evidence.py`, `verify.py`). JUnit XML is parsed and validated. The failure is matched against the claim, and
   a fixed decision table returns the verdict. See [verification.md](verification.md).
8. **Retry** (`agent.py`). A pass/pass result is `NOT_DEMONSTRATED`. The agent then reranks the remaining pool with the primary
   strategy, adding "missing condition" terms from the claim, and proposes **one** distinct alternative. That alternative needs
   its own approval. There are at most two attempts.
9. **Report** (`report.py`). The outputs are `report.json`, `report.md` and a self-contained `report.html`. The verdict is
   recomputed from the stored side results and must match the stored one. `rr export` copies a sanitised evidence bundle, and
   `rr history` lists runs from a local SQLite index.

## Isolation

Git worktrees are not a sandbox, so repository code runs only inside disposable containers:

- The snapshot is copied in with `docker cp` as a tar stream owned by uid 1000. There are no bind mounts of host paths.
- `--cap-drop ALL`, `--security-opt no-new-privileges`, CPU, memory and PID limits, a tmpfs `/tmp`, a host-side timeout and
  then `docker kill`.
- Tests run with `--network none`. MongoDB tests run on an `--internal` Docker network that contains only the service
  container, so it has no route out.
- Dependency preparation is the only networked stage. It fills a named cache volume (`rr-gradle-…`, `rr-pyenv-…`), and test
  runs use that cache without a network (`gradle --offline --no-build-cache`). Each Python revision is installed with
  `pip install --no-deps` into a per-run directory.
- The Docker socket is never mounted. Testcontainers-based fixtures are swapped for a disclosed service overlay rather than
  given Docker access. Docker-in-Docker was rejected because a privileged inner daemon can reach the VM that holds the
  host's files.
- Environment variable names that look like credentials are refused by `ContainerSpec.validate`. The audit log scrubs
  secret-like values.
- Test and collection stages of pytest profiles mount the dependency cache read-only, so code under test cannot change
  what the next run installs. The Gradle test stage still mounts its cache read-write (Gradle writes lock files there).
- Each output stream is capped (64 MB by default) and ends with a marker saying how many bytes were dropped; an exported
  report larger than its cap (256 MB) is listed as missing with the reason instead of being copied.

## Approvals

Every stage that runs repository code or reaches the network first shows its exact scope and a SHA-256 scope digest,
and runs only after a person approves that digest. The approval, its approver name and channel, and every permitted
or denied tool call go to the run's `audit.jsonl`.

| Stage | What runs | Network | How it is approved |
| --- | --- | --- | --- |
| Static discovery (`rr discover`, `rr plan`) | Test sources are read from Git and parsed; no repository code runs | none | Not needed |
| Dynamic collection | `pytest --collect-only` imports `conftest.py` and the test modules, for parametrized or generated tests | none | `--allow-collection <digest> --by <name>` |
| Dependency preparation (`rr prepare`) | Pinned tools are installed (pytest profiles) or the repository's own Gradle build runs | outbound, or none with `--wheels` | Typed `approve`, or `--confirm <digest> --by <name>` |
| Test replay (`rr run`) | The approved test at both revisions | none | `rr approve RUN --by <name>` |
| Investigation experiments (`rr investigation-run`) | The approved experiments on each version | none | `rr investigation-approve RUN --by <name>` |

A replay scope binds the image digest, both commit SHAs, the test path and the SHA-256 of its bytes as committed
(CRLF included), class, name and selector, parameters, helper overlays, the profile fingerprint, experiment versions,
limits, repeats and the allowed operations. An approval counts only for the run it was given for. If the test file at
run time does not hash to the approved value, the run stops before any service or container starts.

### What an automated test approval can and cannot establish

The test suite and the fixture cases record approvals labelled `test harness (automated ...)`. Such an approval shows
that the gate works: nothing runs without a recorded approval whose digest matches the scope, a changed scope is
refused, and the decision is in the audit log. It cannot show that a person reviewed the scope, judged the test
suitable or agreed that the claim matches the report. `--confirm <digest prefix>` proves only that whoever ran the
command had the digest in front of them; the tool cannot tell who that was, which is why the approver's name and
channel are recorded with every approval. Results produced under automated approvals are labelled that way and are
never counted as human-approved.

## State and audit

Each run directory holds `claim.json`, `pool.json`, `rankings.json`, `plan.json`, `approvals.json`, the append-only
`events.jsonl` (state machine transitions) and `audit.jsonl` (every tool authorisation, permitted or denied), plus per-attempt
`attempt.json` and per-side `side.json`, stdout, stderr and the JUnit XML. The run directory is the source of truth. The SQLite
history is only an index of it.
