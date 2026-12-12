"""What a person approves is exactly what runs.

An outside review found gaps between the approved scope and what actually executed: a test-file hash mismatch was
recorded but the container still started; CRLF test files always mismatched (the workspace was hashed through
newline translation, the plan from Git's bytes); the selected JUnit class and name were outside the approved scope;
an approval written for one run was accepted by another; profiles could name a movable image tag; dependency
preparation ran the repository's own build with network access without any approval. These tests pin each one down.
Approvals created here are test-harness approvals: they show the gate's logic, not that a person reviewed anything.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from regression_replay import cli, replay
from regression_replay.gitrepo import Repo
from regression_replay.models import digest
from regression_replay.plan import ReplayPlan
from regression_replay.policy import TOOLS, Approval, AuditLog, Policy, scope_digest
from regression_replay.profile import load_profile

ROOT = Path(__file__).resolve().parents[2]
RECORDED = ROOT / "evidence" / "humanize-354-20261204T094750Z-4c84ae"


def _approval(scope: dict, run_id: str) -> Approval:
    return Approval(scope_digest=scope_digest(scope), plan_run_id=run_id, approved_by="test harness (automated)",
                    approved_at="2026-12-12T00:00:00Z", channel="pytest", note="not a human approval")


def _git_repo(path: Path, files: dict[str, bytes]) -> tuple[Repo, str]:
    path.mkdir(parents=True)
    env_free = ["-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    for name, data in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(data)
    subprocess.run(["git", *env_free, "-C", str(path), "add", "-A"], check=True)
    subprocess.run(["git", *env_free, "-C", str(path), "commit", "-q", "-m", "c"], check=True)
    sha = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                         encoding="utf-8", check=True).stdout.strip()
    return Repo(path), sha


# ------------------------------------------------------------------------------------------------- run binding

def test_an_approval_written_for_another_run_does_not_authorize_this_one(tmp_path):
    scope = {"selector": "tests/test_a.py::test_a"}
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "this-run"), [_approval(scope, "another-run")])
    decision = policy.authorize("execute_test", scope)
    assert not decision.allowed
    assert "another-run" in decision.reason
    assert not policy.approved(scope)
    same_run = Policy(AuditLog(tmp_path / "b.jsonl", "this-run"), [_approval(scope, "this-run")])
    assert same_run.authorize("execute_test", scope).allowed
    assert same_run.approved(scope)


# ------------------------------------------------------------------------------------ scope covers class and name

def test_new_plans_bind_the_selected_junit_class_and_name():
    plan = ReplayPlan.model_validate_json((RECORDED / "plan.json").read_text(encoding="utf-8"))
    attempt = plan.attempts[0]
    # recorded plans keep exactly the scope the 8873a48 code computed for them, so recheck is unaffected
    assert plan.scope_version == 1
    assert scope_digest(plan.scope(attempt)) == "3d3774564f5b8fc8d67c131ac4520633115c22f041fddf6b8977662965220ef0"
    current = plan.model_copy(update={"scope_version": 2})
    base = scope_digest(current.scope(attempt))
    assert base != scope_digest(plan.scope(attempt))
    for change in ({"classname": attempt.classname + ".Other"}, {"name": attempt.name + "_other"},
                   {"candidate_id": attempt.candidate_id + "x"}):
        changed = attempt.model_copy(update=change)
        assert scope_digest(current.scope(changed)) != base, change
    assert current.scope(attempt)["plan_run_id"] == plan.run_id


# --------------------------------------------------------------------------------- byte hashing and the block

def _side_objects(repo_sha: str, test_file: str, test_hash: str):
    plan = SimpleNamespace(baseline=repo_sha, candidate=repo_sha, run_id="run-abcdef")
    attempt = SimpleNamespace(overlays=[], test_file=test_file, test_file_sha256=test_hash, selector=f"{test_file}::t",
                              attempt=1, services=[], classname="tests.test_crlf", name="test_t")
    profile = SimpleNamespace(adapter=SimpleNamespace(kind="pytest", package=None, source_roots=[],
                                                      production_markers=[]),
                              runtime=SimpleNamespace(image="python@sha256:" + "0" * 64), service_overlays=[])
    return plan, attempt, profile


def test_a_crlf_test_file_hashes_the_same_in_the_plan_and_the_workspace(tmp_path):
    source = b"def test_t():\r\n    assert 1 == 1\r\n"
    repo, sha = _git_repo(tmp_path / "repo", {"tests/test_crlf.py": source})
    planned = digest(repo.show_bytes(sha, "tests/test_crlf.py"))
    assert planned == digest(source)
    plan, attempt, profile = _side_objects(sha, "tests/test_crlf.py", planned)
    materialised = replay.materialise(repo, profile, plan, attempt, "candidate", tmp_path / "ws" / "work")
    assert materialised == planned


class _NoDocker:
    def __getattr__(self, name):
        raise AssertionError(f"docker.{name} was called although the test source does not match the approved hash")


def test_a_test_source_hash_mismatch_stops_before_any_container_starts(tmp_path):
    repo, sha = _git_repo(tmp_path / "repo", {"tests/test_crlf.py": b"def test_t():\n    assert True\n"})
    plan, attempt, profile = _side_objects(sha, "tests/test_crlf.py", "0" * 64)
    policy = Policy(AuditLog(tmp_path / "audit.jsonl", plan.run_id))
    out = tmp_path / "attempt-1" / "baseline-1"
    with pytest.raises(replay.ReplayBlocked, match="does not match the approved"):
        replay.run_side(repo, profile, plan, attempt, None, "baseline", 1, out, _NoDocker(), policy)
    assert policy.launches == 0
    assert not (out / "workspace").exists()


# ------------------------------------------------------------------------------------------ immutable images

def _profile_copy(tmp_path: Path, old: str, new: str) -> Path:
    source = ROOT / "profiles" / "python-humanize"
    target = tmp_path / "profile"
    shutil.copytree(source, target)
    text = (target / "profile.toml").read_text(encoding="utf-8")
    assert old in text
    (target / "profile.toml").write_text(text.replace(old, new), encoding="utf-8", newline="\n")
    return target / "profile.toml"


def test_profiles_must_pin_images_by_digest(tmp_path):
    pinned = "python@sha256:cb33f7f771ecec2ef1225cf39b159591a040391bd73e4c01f00fdfc4c47611d2"
    assert load_profile(_profile_copy(tmp_path / "ok", pinned, pinned)).runtime.image == pinned
    with pytest.raises(ValueError, match="sha256"):
        load_profile(_profile_copy(tmp_path / "tag", pinned, "python:3.12-slim"))
    with pytest.raises(ValueError, match="sha256"):
        load_profile(_profile_copy(tmp_path / "short", pinned, "python@sha256:cb33f7"))


# ------------------------------------------------------------------------------- networked preparation gate

def test_dependency_preparation_needs_an_approval():
    effect, needs = TOOLS["prepare_dependencies"]
    assert needs is True
    assert "network" in effect


def test_rr_prepare_previews_and_starts_nothing_without_approval(tmp_path, monkeypatch, capsys):
    repo, sha = _git_repo(tmp_path / "repo", {"README.md": b"x\n"})
    monkeypatch.setattr("regression_replay.sandbox.Docker", _NoDocker)
    code = cli.main(["prepare", "--repo", str(repo.path), "--profile", str(ROOT / "profiles/python-humanize/profile.toml"),
                     "--revision", sha, "--runs-dir", str(tmp_path / "runs")])
    out = capsys.readouterr().out
    assert code == 2
    assert "network" in out.lower() and sha in out and "scope digest" in out.lower()
    assert "Nothing was run" in out
    audit = list((tmp_path / "runs").rglob("audit.jsonl"))
    assert audit and any(json.loads(line)["tool"] == "prepare_dependencies" and json.loads(line)["decision"] == "denied"
                         for line in audit[0].read_text(encoding="utf-8").splitlines())


def test_rr_prepare_runs_once_the_exact_preview_is_confirmed(tmp_path, monkeypatch, capsys):
    repo, sha = _git_repo(tmp_path / "repo", {"README.md": b"x\n"})
    calls = []

    class FakeDocker:
        def ensure_volume(self, name):
            calls.append(("volume", name))

        def chown_volume(self, name, image):
            calls.append(("chown", name))

        def run(self, spec, snapshot, out, allow_network=False):
            calls.append(("run", allow_network))
            return SimpleNamespace(exit_code=0, duration_s=0.1)

    monkeypatch.setattr("regression_replay.sandbox.Docker", lambda: FakeDocker())
    args = ["prepare", "--repo", str(repo.path), "--profile", str(ROOT / "profiles/python-humanize/profile.toml"),
            "--revision", sha, "--runs-dir", str(tmp_path / "runs")]
    assert cli.main(args) == 2
    preview = capsys.readouterr().out
    digest_line = next(line for line in preview.splitlines() if "scope digest" in line.lower())
    full = digest_line.split()[-1]
    assert cli.main([*args, "--confirm", full[:12], "--by", "test harness (automated)"]) == 0
    assert ("run", True) in calls
    wrong = cli.main([*args, "--confirm", "0" * 12, "--by", "test harness (automated)"])
    assert wrong == 2 and calls.count(("run", True)) == 1


def test_the_snapshot_holds_the_committed_bytes_whatever_the_users_git_config(tmp_path, monkeypatch):
    """A Windows machine (or any) with core.autocrlf=true must not change the bytes that run: the plan hashes Git's
    blob, so a converted snapshot would be refused (or, worse, run a test that differs from the approved one)."""
    lf, crlf = b"def test_t():\n    assert 1 == 1\n", b"def test_u():\r\n    assert 2 == 2\r\n"
    repo, sha = _git_repo(tmp_path / "repo", {"tests/test_lf.py": lf, "tests/test_crlf.py": crlf})
    config = tmp_path / "user.gitconfig"
    config.write_bytes(b"[core]\n\tautocrlf = true\n\teol = crlf\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    repo.export(sha, tmp_path / "snapshot")
    assert (tmp_path / "snapshot" / "tests" / "test_lf.py").read_bytes() == lf == repo.show_bytes(sha, "tests/test_lf.py")
    assert (tmp_path / "snapshot" / "tests" / "test_crlf.py").read_bytes() == crlf
