"""`rr doctor` says whether a profile can actually run here, and `rr prepare` names its first actionable error.

The old doctor reported only that a Docker CLI existed; a missing pinned image, an unprepared or stale dependency
cache, a shallow clone or a TLS-intercepting network all surfaced later as opaque run failures. A fake probe stands
in for Docker in these tests.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from regression_replay import cli, readiness
from regression_replay.profile import load_profile

ROOT = Path(__file__).resolve().parents[2]
HUMANIZE = ROOT / "profiles" / "python-humanize" / "profile.toml"


class Probe:
    """Everything is ready unless a test says otherwise."""

    def __init__(self, **broken):
        self.broken = broken

    def server_version(self):
        if "daemon" in self.broken:
            raise readiness.ProbeError("Cannot connect to the Docker daemon")
        return "29.8.1"

    def host_arch(self):
        return "amd64"

    def image_arch(self, image):
        return None if "image" in self.broken else self.broken.get("arch", "amd64")

    def volume_exists(self, name):
        return "volume" not in self.broken

    def cache_listing(self, profile):
        if "stale" in self.broken:
            return "pytest==7.0.0\n"
        return "\n".join(profile.runtime.python_requirements) + "\n"


def _repo(path: Path, shallow: bool = False) -> Path:
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    cfg = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for i in range(2):  # real revisions have files; the snapshot exporter refuses an empty archive
        (path / "README.md").write_text(f"revision {i}\n", encoding="utf-8", newline="\n")
        subprocess.run(["git", "-C", str(path), "add", "README.md"], check=True)
        subprocess.run(["git", *cfg, "-C", str(path), "commit", "-q", "-m", f"c{i}"], check=True)
    if shallow:
        clone = path.parent / (path.name + "-shallow")
        subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{path}", str(clone)], check=True)
        return clone
    return path


def _statuses(checks):
    return {c.name: c.status for c in checks}


def test_a_ready_profile_reports_no_problem(tmp_path):
    checks = readiness.readiness(load_profile(HUMANIZE), _repo(tmp_path / "r"), Probe(), tmp_path)
    assert readiness.first_problem(checks) is None
    assert {"docker daemon", "image", "cache volume", "cache contents", "clone history"} <= set(_statuses(checks))


@pytest.mark.parametrize("broken,name,remedy", [
    ({"daemon": 1}, "docker daemon", "Start Docker"),
    ({"image": 1}, "image", "docker pull python@sha256:"),
    ({"volume": 1}, "cache volume", "rr prepare"),
    ({"stale": 1}, "cache contents", "rr prepare"),
])
def test_the_first_problem_names_its_remedy(tmp_path, broken, name, remedy):
    checks = readiness.readiness(load_profile(HUMANIZE), _repo(tmp_path / "r"), Probe(**broken), tmp_path)
    problem = readiness.first_problem(checks)
    assert problem is not None and problem.name == name, [(c.name, c.status, c.detail) for c in checks]
    assert remedy in problem.remedy


def test_a_shallow_clone_is_not_ready_for_history_questions(tmp_path):
    checks = readiness.readiness(load_profile(HUMANIZE), _repo(tmp_path / "r", shallow=True), Probe(), tmp_path)
    problem = readiness.first_problem(checks)
    assert problem.name == "clone history" and "git fetch --unshallow" in problem.remedy


def test_an_emulated_image_platform_is_a_warning(tmp_path):
    checks = readiness.readiness(load_profile(HUMANIZE), _repo(tmp_path / "r"), Probe(arch="arm64"), tmp_path)
    assert _statuses(checks)["platform"] == "warn"
    assert readiness.first_problem(checks) is None


def test_rr_doctor_prints_the_first_problem_and_exits_nonzero(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(readiness, "DockerProbe", lambda: Probe(volume=1))
    code = cli.main(["doctor", "--profile", str(HUMANIZE), "--repo", str(_repo(tmp_path / "r")),
                     "--runs-dir", str(tmp_path / "runs")])
    out = capsys.readouterr().out
    assert code == 1
    assert "First problem: cache volume" in out and "rr prepare" in out


@pytest.mark.parametrize("log,needle", [
    ("ERROR: Could not install packages due to an OSError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify "
     "failed: self-signed certificate in certificate chain", "--ca-bundle"),
    ("WARNING: Retrying ... Failed to establish a new connection: [Errno -3] Temporary failure in name resolution",
     "network"),
    ("ERROR: No matching distribution found for pytest==99.0.0", "pin"),
    ("OSError: [Errno 28] No space left on device", "disk"),
    ("> Could not resolve all files for configuration ':compileClasspath'.", "repository"),
])
def test_prepare_logs_are_reduced_to_the_first_actionable_error(log, needle):
    found = readiness.prepare_diagnosis("noise\n" + log + "\nmore noise\n")
    assert found is not None
    line, remedy = found
    assert line in log and needle in remedy


def _git_commit(tmp_path) -> tuple[Path, str]:
    path = _repo(tmp_path / "r")
    sha = subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                         encoding="utf-8", check=True).stdout.strip()
    return path, sha


class FakeDocker:
    def __init__(self, exit_code=0, stderr=""):
        self.exit_code, self.stderr, self.specs = exit_code, stderr, []

    def ensure_volume(self, name):
        pass

    def chown_volume(self, name, image):
        pass

    def run(self, spec, snapshot, out, allow_network=False):
        self.specs.append((spec, sorted(p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*") if p.is_file())))
        out.mkdir(parents=True, exist_ok=True)
        (out / "stderr.txt").write_text(self.stderr, encoding="utf-8", newline="\n")
        (out / "stdout.txt").write_text("", encoding="utf-8", newline="\n")
        return SimpleNamespace(exit_code=self.exit_code, duration_s=0.1, stdout_path=str(out / "stdout.txt"),
                               stderr_path=str(out / "stderr.txt"), truncated={})


def _prepare(tmp_path, monkeypatch, capsys, docker, *extra):
    path, sha = _git_commit(tmp_path)
    monkeypatch.setattr("regression_replay.sandbox.Docker", lambda: docker)
    args = ["prepare", "--repo", str(path), "--profile", str(HUMANIZE), "--revision", sha,
            "--runs-dir", str(tmp_path / "runs"), *extra]
    assert cli.main(args) == 2
    preview = capsys.readouterr().out
    sd = next(line for line in preview.splitlines() if line.startswith("Scope digest")).split()[-1]
    code = cli.main([*args, "--confirm", sd[:12], "--by", "test harness (automated)"])
    return code, preview, capsys.readouterr().out


def test_a_failed_preparation_prints_its_first_actionable_error_and_log(tmp_path, monkeypatch, capsys):
    docker = FakeDocker(exit_code=1, stderr="Collecting pytest\nERROR: No matching distribution found for "
                                            "pytest==99.0.0\n")
    code, _, out = _prepare(tmp_path, monkeypatch, capsys, docker)
    assert code == 1
    assert "First error: ERROR: No matching distribution found for pytest==99.0.0" in out
    assert "Remedy:" in out and "stderr.txt" in out


def test_offline_preparation_from_verified_local_wheels_has_no_network(tmp_path, monkeypatch, capsys):
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    (wheels / "pytest-8.0.0-py3-none-any.whl").write_bytes(b"not really a wheel")
    docker = FakeDocker()
    code, preview, _ = _prepare(tmp_path, monkeypatch, capsys, docker, "--wheels", str(wheels))
    assert code == 0
    spec, files = docker.specs[0]
    assert spec.network == "none"
    assert "--no-index" in " ".join(spec.command) and "--find-links" in " ".join(spec.command)
    assert ".rr/wheels/pytest-8.0.0-py3-none-any.whl" in files
    assert "pytest-8.0.0-py3-none-any.whl" in preview and "sha256" in preview


def test_a_managed_trust_store_is_used_and_bound_to_the_approval(tmp_path, monkeypatch, capsys):
    ca = tmp_path / "corp-ca.pem"
    ca.write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8", newline="\n")
    docker = FakeDocker()
    code, preview, _ = _prepare(tmp_path, monkeypatch, capsys, docker, "--ca-bundle", str(ca))
    assert code == 0
    spec, files = docker.specs[0]
    assert ".rr/ca-bundle.pem" in files
    assert spec.env.get("PIP_CERT") == "/work/.rr/ca-bundle.pem" == spec.env.get("SSL_CERT_FILE")
    assert "Trust store" in preview and "sha256" in preview
    assert "trusted-host" not in " ".join(spec.command)  # certificate verification stays on
    audit = [json.loads(line) for f in (tmp_path / "runs").rglob("audit.jsonl")
             for line in f.read_text(encoding="utf-8").splitlines()]
    assert any(e["tool"] == "prepare_dependencies" and e["decision"] == "permitted" for e in audit)
