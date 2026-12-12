"""The runner between an approval and a verdict (``replay.py``), driven through a scripted Docker stand-in.

What must hold here: an overlay whose bytes no longer match the approved digest stops the attempt; services that never
become ready, or whose initialisation fails, are removed together with their network; an infrastructure failure becomes
an invalid side (never a pass or a fail) and still cleans up; the imported package must be this revision's own source;
the repeats stop early once the first pair is invalid; and a policy that refuses the scope starts nothing.
No container runs in this file. Approvals created here are test-harness approvals, not a person's.
"""
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from regression_replay import replay
from regression_replay.gitrepo import Repo
from regression_replay.models import Claim, ExpectedFailure, digest
from regression_replay.plan import AttemptPlan, Overlay, ReplayPlan
from regression_replay.policy import Approval, AuditLog, Policy, scope_digest
from regression_replay.profile import OverlaySection, ServiceSection, load_profile
from regression_replay.sandbox import ContainerResult, SandboxError

ROOT = Path(__file__).resolve().parents[2]
IMAGE = "python@sha256:cb33f7f771ecec2ef1225cf39b159591a040391bd73e4c01f00fdfc4c47611d2"
TEST_FILE = "tests/test_t.py"
TEST_SOURCE = b"from humanize import f\n\n\ndef test_t():\n    assert f() == 'an hour ago'\n"
CLAIM = Claim.model_validate({
    "repository": "x/y", "source_url": "https://example.invalid/1", "issue_title": "t", "reported_symptom": "s",
    "triggering_input": "f()", "expected_behavior": "e", "affected_component": "c", "observable_assertion": "o",
    "expected_failure": ExpectedFailure(observable="assertion_mismatch", assertion_terms=["an hour ago"]).model_dump()})


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-C", str(path), *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def repo(tmp_path) -> tuple[Repo, str, str]:
    """Two commits: the baseline returns 1, the candidate 2. The test file exists only on the candidate."""
    path = tmp_path / "repo"
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "src" / "humanize").mkdir(parents=True)
    (path / "src" / "humanize" / "__init__.py").write_bytes(b"def f():\n    return '1 hours ago'\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "baseline")
    baseline = _git(path, "rev-parse", "HEAD")
    (path / "src" / "humanize" / "__init__.py").write_bytes(b"def f():\n    return 'an hour ago'\n")
    (path / "tests").mkdir()
    (path / TEST_FILE).write_bytes(TEST_SOURCE)
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "candidate")
    return Repo(path), baseline, _git(path, "rev-parse", "HEAD")


@pytest.fixture
def profile(tmp_path):
    """The shipped Humanize profile, copied so a service overlay can live next to it."""
    target = tmp_path / "profile"
    target.mkdir()
    (target / "profile.toml").write_bytes((ROOT / "profiles" / "python-humanize" / "profile.toml").read_bytes())
    (target / "conftest_override.py").write_bytes(b"# approved replacement\n")
    return load_profile(target / "profile.toml")


def _attempt(overlays=(), services=()) -> AttemptPlan:
    return AttemptPlan(attempt=1, candidate_id=f"pytest:{TEST_FILE}::test_t", selector=f"{TEST_FILE}::test_t",
                       classname="tests.test_t", name="test_t", test_file=TEST_FILE, test_file_sha256=digest(TEST_SOURCE),
                       overlays=list(overlays), services=list(services), selected_by="test", selection_reason="test")


def _plan(baseline: str, candidate: str, repeats: int = 2):
    return SimpleNamespace(baseline=baseline, candidate=candidate, run_id="run-20261212T000000Z-abcdef", repeats=repeats,
                           claim=CLAIM, claim_problems=lambda: [], scope=lambda attempt: {"selector": attempt.selector})


def _replay_plan(baseline: str, candidate: str, attempt: AttemptPlan, profile, repeats: int = 2) -> ReplayPlan:
    return ReplayPlan(run_id="run-20261212T000000Z-abcdef", created_at="2026-12-12T00:00:00Z", repository="x/y",
                      repository_url="https://example.invalid/x/y", baseline=baseline, candidate=candidate, claim=CLAIM,
                      claim_fingerprint=CLAIM.fingerprint(), profile_fingerprint="0" * 64, pool_fingerprint="0" * 64,
                      candidate_count=1, primary_strategy="test", attempts=[attempt], image=profile.runtime.image,
                      limits={}, repeats=repeats, scope_version=2)


def _test_overlay(content: bytes, applies_to="baseline") -> Overlay:
    return Overlay(path=TEST_FILE, kind="test", applies_to=applies_to, sha256=digest(content), reason="test is new")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _junit(outcome: str) -> str:
    trace = ("def test_t():\n&gt;       assert f() == 'an hour ago'\nE       AssertionError: assert '1 hours ago' == "
             "'an hour ago'\n\ntests/test_t.py:5: AssertionError")
    body = "" if outcome == "passed" else f'<failure message="assert \'1 hours ago\' == \'an hour ago\'">{trace}</failure>'
    return (f'<?xml version="1.0"?><testsuites><testsuite name="pytest" tests="1">'
            f'<testcase classname="tests.test_t" name="test_t" time="0.01">{body}</testcase></testsuite></testsuites>')


class FakeDocker:
    """Scripted stand-in: records every call and keeps the set of containers and networks still alive."""

    def __init__(self, ready=True, init_rc=0, run_error=None, outcomes=None, origin=None):
        self.ready, self.init_rc, self.run_error = ready, init_rc, run_error
        self.outcomes = list(outcomes or [])
        self.origin = origin
        self.containers, self.networks, self.runs = set(), set(), []

    def create_network(self, name):
        self.networks.add(name)

    def remove_network(self, name):
        self.networks.discard(name)

    def start_service(self, image, name, network, command, limits, alias=None, user=None, cap_add=()):
        assert network in self.networks
        self.containers.add(name)

    def remove(self, name):
        self.containers.discard(name)

    def exec(self, name, command, timeout=120):
        if command == ["init"]:
            return subprocess.CompletedProcess(command, self.init_rc, stdout="", stderr="")
        return subprocess.CompletedProcess(command, 0 if self.ready else 1, stdout="ready" if self.ready else "", stderr="")

    def run(self, spec, snapshot, out_dir):
        files = sorted(p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file())
        self.runs.append({"spec": spec, "files": files, "test": (snapshot / TEST_FILE).read_bytes()
                          if (snapshot / TEST_FILE).is_file() else None,
                          "services": set(self.containers), "env": dict(spec.env)})
        if self.run_error:
            raise self.run_error
        started = _now()
        export = Path(out_dir) / "export"
        export.mkdir(parents=True, exist_ok=True)
        outcome = self.outcomes.pop(0) if self.outcomes else "passed"
        (export / "junit.xml").write_text(_junit(outcome), encoding="utf-8")
        if self.origin is not None:
            (export / "origin.json").write_text(json.dumps(self.origin(snapshot)), encoding="utf-8")
        return ContainerResult("c", "sha256:img", 0 if outcome == "passed" else 1, False, started, _now(), 0.01,
                               "", "", {replay.pytest_adapter.RESULTS: str(export)}, [])


def _installed(snapshot: Path) -> dict:
    """What the driver reports when the revision's own package was imported."""
    return {"file": "/tmp/rr-site/humanize/__init__.py",
            "files": {"__init__.py": digest((snapshot / "src" / "humanize" / "__init__.py").read_text(encoding="utf-8"))}}


def _policy(tmp_path) -> Policy:
    return Policy(AuditLog(tmp_path / "audit.jsonl", "run-20261212T000000Z-abcdef"))


# ------------------------------------------------------------------------------------------------ overlays

def test_an_approved_test_overlay_brings_the_test_to_the_baseline_only_with_its_exact_bytes(repo, profile, tmp_path):
    r, baseline, candidate = repo
    attempt = _attempt([_test_overlay(TEST_SOURCE)])
    plan = _plan(baseline, candidate)
    assert replay.materialise(r, profile, plan, attempt, "baseline", tmp_path / "b") == digest(TEST_SOURCE)
    assert (tmp_path / "b" / "src" / "humanize" / "__init__.py").read_bytes() == b"def f():\n    return '1 hours ago'\n"
    # without the overlay the baseline has no test file at all
    with pytest.raises(replay.ReplayBlocked, match="does not exist on baseline"):
        replay.materialise(r, profile, plan, _attempt(), "baseline", tmp_path / "b2")


def test_a_test_overlay_whose_content_changed_after_approval_is_refused(repo, profile, tmp_path):
    r, baseline, candidate = repo
    attempt = _attempt([_test_overlay(TEST_SOURCE + b"# approved, then edited\n")])
    with pytest.raises(replay.ReplayBlocked, match="no longer matches the approved digest"):
        replay.materialise(r, profile, _plan(baseline, candidate), attempt, "baseline", tmp_path / "b")


def test_a_baseline_only_overlay_is_not_applied_to_the_candidate(repo, profile, tmp_path):
    r, baseline, candidate = repo
    stale = _test_overlay(b"would fail if applied\n")  # a wrong digest that must not even be looked at
    assert replay.materialise(r, profile, _plan(baseline, candidate), _attempt([stale]), "candidate",
                              tmp_path / "c") == digest(TEST_SOURCE)


def test_service_overlays_must_still_be_in_the_profile_with_the_approved_bytes(repo, profile, tmp_path):
    r, baseline, candidate = repo
    plan = _plan(baseline, candidate)
    approved = b"# approved replacement\n"
    overlay = Overlay(path="tests/conftest.py", kind="service", applies_to="both", sha256=digest(approved), reason="svc")
    with pytest.raises(replay.ReplayBlocked, match="no longer in the profile"):
        replay.materialise(r, profile, plan, _attempt([overlay]), "candidate", tmp_path / "c1")
    listed = profile.model_copy(update={"service_overlays": [
        OverlaySection(path="tests/conftest.py", replacement="conftest_override.py", reason="svc")]})
    replay.materialise(r, listed, plan, _attempt([overlay]), "candidate", tmp_path / "c2")
    assert (tmp_path / "c2" / "tests" / "conftest.py").read_bytes() == approved
    (Path(profile.source_path).parent / "conftest_override.py").write_bytes(b"# edited after approval\n")
    with pytest.raises(replay.ReplayBlocked, match="changed after approval"):
        replay.materialise(r, listed, plan, _attempt([overlay]), "candidate", tmp_path / "c3")


def test_an_overlay_path_that_escapes_the_snapshot_is_refused(repo, profile, tmp_path):
    r, baseline, candidate = repo
    escape = Overlay(path="../outside.py", kind="test", applies_to="both", sha256=digest(TEST_SOURCE), reason="x")
    with pytest.raises(replay.ReplayBlocked):
        replay.materialise(r, profile, _plan(baseline, candidate), _attempt([escape]), "candidate", tmp_path / "c")
    assert not (tmp_path / "outside.py").exists()


# ------------------------------------------------------------------------------------------------ services

def _with_service(profile):
    svc = ServiceSection(name="db", image=IMAGE, ready_command=["ready"], init_command=["init"], uri_env="DB_URI",
                         uri="db://db:1")
    return profile.model_copy(update={"services": [svc]})


def _fast_clock(monkeypatch):
    ticks = iter(range(0, 10_000, 30))
    monkeypatch.setattr(replay, "time", SimpleNamespace(monotonic=lambda: next(ticks), sleep=lambda s: None,
                                                        strftime=time.strftime, gmtime=time.gmtime))


def test_a_service_that_never_becomes_ready_is_removed_with_its_network(profile, monkeypatch):
    _fast_clock(monkeypatch)
    docker = FakeDocker(ready=False)
    with pytest.raises(SandboxError, match="did not become ready"):
        replay._start_services(docker, _with_service(profile), _attempt(services=["db"]), "t1")
    assert docker.containers == set() and docker.networks == set()


def test_a_service_whose_initialisation_fails_is_removed_with_its_network(profile):
    docker = FakeDocker(init_rc=3)
    with pytest.raises(SandboxError, match="initialisation failed"):
        replay._start_services(docker, _with_service(profile), _attempt(services=["db"]), "t2")
    assert docker.containers == set() and docker.networks == set()


def test_only_the_approved_services_start_and_their_uri_reaches_the_test(profile):
    docker = FakeDocker()
    network, started, env = replay._start_services(docker, _with_service(profile), _attempt(services=["db"]), "t3")
    assert (network, started, env) == ("rr-net-t3", ["rr-svc-db-t3"], {"DB_URI": "db://db:1"})
    assert replay._start_services(FakeDocker(), _with_service(profile), _attempt(), "t4") == ("none", [], {})


# ------------------------------------------------------------------------------------------------ one side

def test_a_side_runs_the_approved_snapshot_and_records_the_imported_package(repo, profile, tmp_path):
    r, baseline, candidate = repo
    docker = FakeDocker(outcomes=["failed"], origin=_installed)
    policy = _policy(tmp_path)
    attempt = _attempt([_test_overlay(TEST_SOURCE)])
    out = tmp_path / "attempt-1" / "baseline-1"
    side = replay.run_side(r, profile, _plan(baseline, candidate), attempt, CLAIM, "baseline", 1, out, docker, policy)
    assert side.status == "failed" and side.problems == [] and side.failure_match is True
    assert side.revision == baseline and side.overlay_digest == digest(TEST_SOURCE)
    assert docker.runs[0]["test"] == TEST_SOURCE and ".rr/driver.py" in docker.runs[0]["files"]
    assert docker.runs[0]["spec"].network == "none" and policy.launches == 1
    assert json.loads((out / "side.json").read_text(encoding="utf-8"))["status"] == "failed"
    assert not (out / "workspace").exists()


@pytest.mark.parametrize("origin, problem", [
    (lambda snap: {"file": "/usr/lib/python3/site-packages/humanize/__init__.py", "files": {}}, "instead of this revision"),
    (lambda snap: {"file": "/tmp/rr-site/humanize/__init__.py", "files": {"__init__.py": "0" * 64}}, "differ from the revision"),
    (None, "could not establish which package"),
])
def test_a_side_that_imported_another_copy_of_the_package_is_invalid(repo, profile, tmp_path, origin, problem):
    r, baseline, candidate = repo
    side = replay.run_side(r, profile, _plan(baseline, candidate), _attempt(), CLAIM, "candidate", 1,
                           tmp_path / "out", FakeDocker(origin=origin), _policy(tmp_path))
    assert side.status == "invalid"
    assert any(problem in p for p in side.problems), side.problems


def test_an_infrastructure_failure_is_an_invalid_side_and_still_cleans_up(repo, profile, tmp_path):
    r, baseline, candidate = repo
    docker = FakeDocker(run_error=SandboxError("daemon went away"))
    out = tmp_path / "out"
    side = replay.run_side(r, _with_service(profile), _plan(baseline, candidate), _attempt(services=["db"]), CLAIM,
                           "candidate", 1, out, docker, _policy(tmp_path))
    assert side.status == "invalid" and side.exit_code is None
    assert side.problems == ["infrastructure: daemon went away"]
    assert docker.runs[0]["services"] == {next(iter(docker.runs[0]["services"]))}  # the service was up during the run
    assert docker.runs[0]["env"]["DB_URI"] == "db://db:1"
    assert docker.containers == set() and docker.networks == set()
    assert not (out / "workspace").exists()


# ------------------------------------------------------------------------------------------------ one attempt

def test_the_repeats_stop_after_an_invalid_first_pair(repo, profile, tmp_path):
    r, baseline, candidate = repo
    docker = FakeDocker(run_error=SandboxError("no space left"))
    attempt = _attempt([_test_overlay(TEST_SOURCE)])
    plan = _replay_plan(baseline, candidate, attempt, profile, repeats=3)
    approval = Approval(scope_digest=scope_digest(plan.scope(attempt)), plan_run_id=plan.run_id,
                        approved_by="test harness (automated)", approved_at="2026-12-12T00:00:00Z", channel="pytest",
                        note="not a human approval")
    policy = Policy(AuditLog(tmp_path / "audit.jsonl", plan.run_id), [approval])
    runs, decision = replay.run_attempt(r, profile, plan, attempt, tmp_path / "run", docker, policy, log=lambda *a: None)
    assert [(x.side, x.repeat, x.status) for x in runs] == [("baseline", 1, "invalid"), ("candidate", 1, "invalid")]
    assert decision.verdict == "UNVERIFIED"
    saved = json.loads((tmp_path / "run" / "attempt-1" / "attempt.json").read_text(encoding="utf-8"))
    assert saved["decision"]["verdict"] == "UNVERIFIED" and len(saved["runs"]) == 2
    assert (tmp_path / "run" / "sources" / f"{digest(TEST_SOURCE)}.py").read_bytes() == TEST_SOURCE


def test_an_unapproved_scope_starts_nothing(repo, profile, tmp_path):
    r, baseline, candidate = repo
    docker = FakeDocker()
    attempt = _attempt()
    with pytest.raises(replay.ReplayBlocked, match="prepare_workspace: human approval is required"):
        replay.run_attempt(r, profile, _replay_plan(baseline, candidate, attempt, profile), attempt, tmp_path / "run",
                           docker, _policy(tmp_path), log=lambda *a: None)
    assert docker.runs == [] and not (tmp_path / "run").exists()
