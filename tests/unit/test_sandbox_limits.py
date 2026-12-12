"""Bounded output and immutable dependency inputs for test containers (outside review, sandbox section).

Output used to be streamed to files without a limit until the timeout, and exports were read into memory whole; the
dependency cache was mounted read-write into every test container, so test code on one side could change the tools
used by later runs. A fake docker CLI stands in for the daemon; it records every call.
"""
from __future__ import annotations

import json
import os
import shlex
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from regression_replay.adapters import pytest_adapter
from regression_replay.sandbox import ContainerSpec, Docker, Limits

FAKE = r'''
import io, json, os, sys, tarfile
args = sys.argv[1:]
log = os.environ["FAKE_DOCKER_LOG"]
with open(log, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\n")
if args[:2] == ["image", "inspect"]:
    print("sha256:" + "a" * 64)
elif args[0] == "start":
    out = sys.stdout.buffer
    chunk = b"x" * 65536
    for _ in range(int(os.environ.get("FAKE_OUT_BYTES", "0")) // len(chunk)):
        out.write(chunk)
    out.flush()
elif args[0] == "inspect":
    print("0")
elif args[0] == "cp" and args[-1] == "-":
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        data = b"y" * int(os.environ.get("FAKE_EXPORT_BYTES", "10"))
        info = tarfile.TarInfo("results/junit.xml")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    sys.stdout.buffer.write(buf.getvalue())
'''


@pytest.fixture
def fake_docker(tmp_path, monkeypatch):
    # A shebang line cannot hold a path with spaces, so a POSIX shell starts this interpreter on the fake's code.
    code = tmp_path / "fake_docker.py"
    code.write_text(FAKE, encoding="utf-8", newline="\n")
    script = tmp_path / "fake-docker"
    script.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(code))} "$@"\n',
                      encoding="utf-8", newline="\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "docker-calls.jsonl"
    monkeypatch.setenv("FAKE_DOCKER_LOG", str(log))

    def calls():
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return Docker(binary=str(script)), calls


PROFILE = SimpleNamespace(runtime=SimpleNamespace(image="python@sha256:" + "0" * 64, cache_volume="rr-widget",
                                                  build_env={}, python_requirements=["pytest==8.0.0"]),
                          adapter=SimpleNamespace(package="widget"),
                          limits=SimpleNamespace(cpus=2, memory_mb=1024, pids=512, timeout_s=60, prepare_timeout_s=60))


@pytest.mark.skipif(os.name == "nt", reason="the fake docker CLI is a POSIX script")
def test_test_and_collect_stages_mount_the_dependency_cache_read_only(fake_docker, tmp_path):
    docker, calls = fake_docker
    attempt = SimpleNamespace(selector="tests/test_w.py::test_a")
    for spec in (pytest_adapter.test_spec(PROFILE, attempt, "none", {}),
                 pytest_adapter.collect_spec(PROFILE, ["tests/test_w.py"])):
        assert spec.read_only_volumes
        docker.run(spec, None, tmp_path / spec.label)
    creates = [c for c in calls() if c[0] == "create"]
    assert len(creates) == 2
    for args in creates:
        mounts = [args[i + 1] for i, a in enumerate(args) if a == "-v"]
        assert mounts == ["rr-widget:/cache:ro"]
    assert not pytest_adapter.prepare_spec(PROFILE).read_only_volumes  # preparation is what fills the cache


@pytest.mark.skipif(os.name == "nt", reason="the fake docker CLI is a POSIX script")
def test_container_output_is_capped_and_the_cut_is_recorded(fake_docker, tmp_path, monkeypatch):
    docker, _ = fake_docker
    monkeypatch.setenv("FAKE_OUT_BYTES", str(3 * 1024 * 1024))
    spec = ContainerSpec(image="img", command=["true"], limits=Limits(timeout_s=60, log_mb=1))
    result = docker.run(spec, None, tmp_path / "out")
    size = Path(result.stdout_path).stat().st_size
    assert 1024 * 1024 <= size < 1024 * 1024 + 4096
    assert result.truncated["stdout"] == 2 * 1024 * 1024
    assert "output truncated" in Path(result.stdout_path).read_bytes()[-200:].decode()


@pytest.mark.skipif(os.name == "nt", reason="the fake docker CLI is a POSIX script")
def test_an_oversized_export_is_refused_not_read_into_memory(fake_docker, tmp_path, monkeypatch):
    docker, _ = fake_docker
    monkeypatch.setenv("FAKE_EXPORT_BYTES", str(3 * 1024 * 1024))
    spec = ContainerSpec(image="img", command=["true"], copy_out=["/work/.rr-out"],
                         limits=Limits(timeout_s=60, export_mb=1))
    result = docker.run(spec, None, tmp_path / "out")
    assert result.exported == {}
    assert result.missing_exports == ["/work/.rr-out (larger than the 1 MB export limit)"]
    assert not (tmp_path / "out" / "export").exists()


def test_limits_reject_unbounded_output_settings():
    for bad in ({"log_mb": 0}, {"log_mb": 5000}, {"export_mb": 0}, {"export_mb": 100000}):
        with pytest.raises(ValueError):
            Limits(**bad).validate()
