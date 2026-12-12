"""Container integration check (opt-in): the public CLI path on the A15 cafe fixtures, in real Docker containers.

Runs only with ``RR_CONTAINER_TESTS=1`` and a Docker daemon that answers. It executes FIXTURE code only (the two
generated cafe repositories in ``tests/fixtures/cli_a15.py``), never an upstream repository. Every approval here is a
labelled test-harness approval: it exercises the gate, it is not a person's approval of anything.

- ``mint-exact``: the test checks the reported input; expected VERIFIED.
- ``iced-tea-other``: the test turns red to green on another input; expected UNVERIFIED.

The dependency cache is filled by ``rr prepare`` (networked: PyPI) into a scratch volume that is removed afterwards.
``RR_CONTAINER_CACHE_VOLUME=<name>`` reuses an already prepared volume instead and skips the networked step.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from tests.fixtures import cli_a15

pytestmark = pytest.mark.skipif(os.environ.get("RR_CONTAINER_TESTS") != "1",
                                reason="container checks are opt-in: set RR_CONTAINER_TESTS=1")

APPROVER = "test harness (automated container check, not a person)"
CHANNEL = "container-check"


def _docker() -> str:
    found = os.environ.get("RR_DOCKER") or shutil.which("docker")
    if not found:
        pytest.skip("no docker CLI (set RR_DOCKER)")
    if subprocess.run([found, "info"], capture_output=True).returncode != 0:
        pytest.skip("the Docker daemon does not answer")
    return found


def _rr(*args: str, ok: bool = True) -> str:
    proc = subprocess.run([sys.executable, "-m", "regression_replay.cli", *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=1800, env={**os.environ, "PYTHONUTF8": "1"})
    out = proc.stdout + proc.stderr
    if ok:
        assert proc.returncode == 0, f"rr {' '.join(args[:1])} exited {proc.returncode}:\n{out[-4000:]}"
    return out


def _digest(out: str) -> str:
    return re.search(r"^Scope digest\s+([0-9a-f]{64})$", out, re.M).group(1)


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    docker = _docker()
    dest = tmp_path_factory.mktemp("a15")
    cases = cli_a15.write(dest)
    profile = dest / "profiles" / "cafe" / "profile.toml"
    reuse = os.environ.get("RR_CONTAINER_CACHE_VOLUME")
    volume = reuse or f"rr-pyenv-check-{uuid.uuid4().hex[:8]}"
    text = profile.read_text(encoding="utf-8")
    profile.write_bytes(text.replace(cli_a15.CACHE, volume).encode("utf-8"))
    if not reuse:
        first = cases["mint-exact"]
        args = ["prepare", "--repo", str(first["repo"]), "--profile", str(profile), "--revision", first["candidate"],
                "--runs-dir", str(dest / "runs")]
        preview = _rr(*args, ok=False)
        _rr(*args, "--confirm", _digest(preview)[:16], "--by", APPROVER, "--channel", CHANNEL)
    yield dest, cases, profile, docker
    if not reuse:
        subprocess.run([docker, "volume", "rm", "-f", volume], capture_output=True)


@pytest.mark.parametrize("name, expected", [("mint-exact", "VERIFIED"), ("iced-tea-other", "UNVERIFIED")])
def test_the_cli_path_gives_the_expected_verdict_in_containers(fixtures, name, expected):
    dest, cases, profile, docker = fixtures
    case = cases[name]
    repo = case["repo"]
    before = subprocess.run([docker, "ps", "-aq"], capture_output=True, text=True).stdout.split()
    plan = _rr("plan", "--repo", str(repo), "--profile", str(profile), "--runs-dir", str(dest / "runs"),
               "--claim", str(dest / "claims" / f"{name}.claim.toml"), "--baseline", case["baseline"],
               "--candidate", case["candidate"], "--strategy", "bm25", "--start-with", case["selector"],
               "--case", f"fixture-a15-{name}")
    run = re.search(r"^run: (.+)$", plan, re.M).group(1).strip()
    assert "state: AWAITING_APPROVAL" in plan
    # without an approval nothing starts
    refused = _rr("run", run, "--repo", str(repo), "--profile", str(profile))
    assert "state: AWAITING_APPROVAL" in refused and not (Path(run) / "attempt-1" / "attempt.json").exists()
    _rr("approve", run, "--by", APPROVER, "--channel", CHANNEL, "--confirm", _digest(plan)[:16])
    out = _rr("run", run, "--repo", str(repo), "--profile", str(profile), "--report")
    assert f"state: {expected}" in out, out[-3000:]
    attempt = json.loads((Path(run) / "attempt-1" / "attempt.json").read_text(encoding="utf-8"))
    assert attempt["decision"]["verdict"] == expected
    assert [r["side"] for r in attempt["runs"]] == ["baseline", "candidate", "baseline", "candidate"]
    assert all(r["container_image"] == cli_a15.IMAGE for r in attempt["runs"])
    recheck = _rr("recheck", run, "--attempt", "1", "--sources", str(Path(run) / "sources"),
                  "--profiles", str(dest / "profiles"))
    assert f"recomputed {expected}" in recheck, recheck
    approvals = json.loads((Path(run) / "approvals.json").read_text(encoding="utf-8"))
    assert {a["approved_by"] for a in approvals} == {APPROVER}
    after = subprocess.run([docker, "ps", "-aq"], capture_output=True, text=True).stdout.split()
    assert set(after) <= set(before), "a container was left behind"
