"""Disposable container execution.

Every repository build, collection and test run happens in a fresh container:

* The revision snapshot is copied in with ``docker cp`` from a tar stream. No host
  directory is bind-mounted, so test code cannot reach the host file system.
* Only named volumes created by Regression Replay may be attached (dependency caches).
  The Docker socket, host paths and credentials are never passed in.
* All Linux capabilities are dropped, privilege escalation is disabled, and CPU,
  memory, PID and wall-clock limits apply. Execution runs without network access, or
  on an internal network that only contains the declared service containers.
* Requested result paths are copied out after the process exits and the container is
  removed, even on failure or timeout.
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tarfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

RUNNER_UID = 1000
RUNNER_GID = 1000
VOLUME_NAME = re.compile(r"^rr-[a-z0-9][a-z0-9._-]{0,80}$")
NETWORK_NAME = re.compile(r"^rr-net-[a-z0-9][a-z0-9-]{0,60}$")
ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")
CONTAINER_PATH = re.compile(r"^/[A-Za-z0-9._/-]{1,200}$")
SENSITIVE_ENV = re.compile(r"(?i)(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH)")
SERVICE_USER = re.compile(r"^[1-9][0-9]{0,8}(:[1-9][0-9]{0,8})?$")  # numeric and never root
SERVICE_CAPS = frozenset({"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETUID", "SETGID"})
_DOCKER_FALLBACK = "/Applications/Docker.app/Contents/Resources/bin/docker"


class SandboxError(RuntimeError):
    """The sandbox could not be prepared. This is an infrastructure failure, never a test result."""


def docker_binary() -> str:
    explicit = os.environ.get("RR_DOCKER")
    if explicit:
        return explicit
    found = shutil.which("docker")
    if found:
        return found
    if Path(_DOCKER_FALLBACK).exists():
        return _DOCKER_FALLBACK
    raise SandboxError("Docker CLI not found. Set RR_DOCKER to the docker binary.")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class Limits:
    cpus: float = 4.0
    memory_mb: int = 6144
    pids: int = 4096
    timeout_s: int = 900
    tmpfs_mb: int = 1024
    log_mb: int = 64        # per stream (stdout, stderr); the rest is counted and dropped
    export_mb: int = 256    # per exported path; a larger export is refused, never read into memory

    def validate(self) -> None:
        if not (0.5 <= self.cpus <= 16):
            raise ValueError("cpus out of range")
        if not (256 <= self.memory_mb <= 16384):
            raise ValueError("memory out of range")
        if not (64 <= self.pids <= 32768):
            raise ValueError("pids out of range")
        if not (10 <= self.timeout_s <= 7200):
            raise ValueError("timeout out of range")
        if not (1 <= self.log_mb <= 1024):
            raise ValueError("log limit out of range")
        if not (1 <= self.export_mb <= 4096):
            raise ValueError("export limit out of range")


@dataclass
class ContainerSpec:
    image: str
    command: list[str]
    limits: Limits = field(default_factory=Limits)
    network: str = "none"
    env: dict[str, str] = field(default_factory=dict)
    volumes: dict[str, str] = field(default_factory=dict)  # named volume -> container path
    workdir: str = "/work"
    copy_out: list[str] = field(default_factory=list)
    label: str = "run"
    # Test and collection stages only read the prepared dependencies: the cache is mounted read-only so code under
    # test cannot change the tools later runs (either side, other attempts) use. Preparation fills it, so it writes.
    read_only_volumes: bool = False

    def validate(self, allow_network: bool = False) -> None:
        self.limits.validate()
        if not self.command or not all(isinstance(c, str) and c for c in self.command):
            raise ValueError("command must be a non-empty argument list")
        if self.network not in ("none",) and not NETWORK_NAME.fullmatch(self.network):
            if not (allow_network and self.network == "bridge"):
                raise ValueError(f"network {self.network!r} is not permitted for this stage")
        for name, value in self.env.items():
            if not ENV_NAME.fullmatch(name):
                raise ValueError(f"invalid environment variable name {name!r}")
            if SENSITIVE_ENV.search(name):
                raise ValueError(f"credential-like environment variable {name!r} is never passed to tests")
            if "\n" in value or "\0" in value:
                raise ValueError("invalid environment value")
        for volume, target in self.volumes.items():
            if not VOLUME_NAME.fullmatch(volume):
                raise ValueError(f"only Regression Replay named volumes may be attached, not {volume!r}")
            if not CONTAINER_PATH.fullmatch(target) or "docker.sock" in target:
                raise ValueError(f"invalid volume target {target!r}")
        for path in [self.workdir, *self.copy_out]:
            if not CONTAINER_PATH.fullmatch(path) or ".." in path.split("/"):
                raise ValueError(f"invalid container path {path!r}")


@dataclass
class ContainerResult:
    container: str
    image_id: str
    exit_code: int | None
    timed_out: bool
    started_at: str
    finished_at: str
    duration_s: float
    stdout_path: str
    stderr_path: str
    exported: dict[str, str]
    missing_exports: list[str]
    truncated: dict[str, int] = field(default_factory=dict)  # stream -> bytes dropped over the log limit

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def _tar_directory(source: Path, arcname: str) -> bytes:
    """Tar a snapshot so that every entry belongs to the unprivileged runner user."""

    def owner(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid, info.gid = RUNNER_UID, RUNNER_GID
        info.uname = info.gname = ""
        return info

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        tar.add(str(source), arcname=arcname, filter=owner)
    return buffer.getvalue()


class _Pump:
    """Copy a container's output stream to a file up to ``cap`` bytes, then keep reading (so the container never
    blocks on a full pipe) and count what was dropped. The file ends with a marker when output was cut."""

    def __init__(self, source, sink, cap: int):
        self.source, self.sink, self.cap = source, sink, cap
        self.written = self.dropped = 0
        self.thread = threading.Thread(target=self._copy, daemon=True)
        self.thread.start()

    def _copy(self) -> None:
        while chunk := self.source.read(65536):
            room = max(self.cap - self.written, 0)
            if room:
                self.sink.write(chunk[:room])
                self.written += min(room, len(chunk))
            self.dropped += max(len(chunk) - room, 0)

    def finish(self) -> None:
        self.thread.join(timeout=60)
        if self.dropped:
            self.sink.write(f"\n[rr: output truncated after {self.cap // (1024 * 1024)} MB; "
                            f"{self.dropped} more bytes were dropped]\n".encode())


def _safe_extract(data: bytes, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tar:
        tar.extractall(destination, filter="data")


class Docker:
    """Thin wrapper over the docker CLI. Every call takes an argument list, never shell text."""

    def __init__(self, binary: str | None = None):
        self.binary = binary or docker_binary()

    def _run(self, args: list[str], *, input: bytes | None = None, timeout: float = 120,
             check: bool = True) -> subprocess.CompletedProcess:
        try:
            proc = subprocess.run([self.binary, *args], input=input, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise SandboxError(f"docker {args[0]} did not finish within {timeout:.0f} s") from None
        except OSError as exc:
            raise SandboxError(f"docker {args[0]} could not be started: {exc}") from None
        if check and proc.returncode != 0:
            message = proc.stderr.decode(errors="replace").strip()[-600:]
            raise SandboxError(f"docker {args[0]} failed: {message}")
        return proc

    def _export(self, name: str, path: str, cap: int) -> tuple[bytes, str | None]:
        """Read ``docker cp name:path -`` up to ``cap`` bytes. A larger tar is refused and the copy is stopped."""
        try:
            proc = subprocess.Popen([self.binary, "cp", f"{name}:{path}", "-"], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise SandboxError(f"docker cp could not be started: {exc}") from None
        chunks, size = [], 0
        try:
            while chunk := proc.stdout.read(1024 * 1024):
                size += len(chunk)
                if size > cap:
                    proc.kill()
                    return b"", f"larger than the {cap // (1024 * 1024)} MB export limit"
                chunks.append(chunk)
            proc.wait(timeout=300)
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=30)
        return (b"".join(chunks), None) if proc.returncode == 0 else (b"", "missing")

    def image_id(self, image: str) -> str:
        out = self._run(["image", "inspect", "--format", "{{.Id}}", image], check=False)
        if out.returncode != 0:
            raise SandboxError(f"image {image} is not available locally; prepare it first")
        return out.stdout.decode().strip()

    def ensure_volume(self, name: str) -> None:
        if not VOLUME_NAME.fullmatch(name):
            raise ValueError("invalid volume name")
        if self._run(["volume", "inspect", name], check=False).returncode == 0:
            return
        self._run(["volume", "create", "--label", "regression-replay=cache", name])

    def chown_volume(self, name: str, image: str, path: str = "/cache") -> None:
        """Give a fresh cache volume to the runner user (runs as root only for this chown)."""
        self._run(["run", "--rm", "--network", "none", "--user", "0:0", "--cap-drop", "ALL",
                   "--cap-add", "CHOWN", "-v", f"{name}:{path}", image,
                   "chown", f"{RUNNER_UID}:{RUNNER_GID}", path], timeout=120)

    def create_network(self, name: str) -> None:
        if not NETWORK_NAME.fullmatch(name):
            raise ValueError("invalid network name")
        self._run(["network", "create", "--internal", "--label", "regression-replay=run", name])

    def remove_network(self, name: str) -> None:
        try:
            self._run(["network", "rm", name], check=False, timeout=60)
        except SandboxError:
            pass  # labelled regression-replay=run; `docker network prune --filter label=regression-replay` cleans up

    def remove(self, container: str) -> None:
        """Force-remove a container and its anonymous volumes. Never raises: cleanup must not hide the real error."""
        try:
            self._run(["rm", "-f", "-v", container], check=False, timeout=60)
        except SandboxError:
            pass

    def run(self, spec: ContainerSpec, snapshot: Path | None, out_dir: Path,
            allow_network: bool = False) -> ContainerResult:
        spec.validate(allow_network=allow_network)
        out_dir.mkdir(parents=True, exist_ok=True)
        name = f"rr-{spec.label}-{uuid.uuid4().hex[:10]}"
        image_id = self.image_id(spec.image)
        limits = spec.limits
        args = ["create", "--name", name, "--label", "regression-replay=run",
                "--network", spec.network,
                "--cpus", str(limits.cpus), "--memory", f"{limits.memory_mb}m",
                "--memory-swap", f"{limits.memory_mb}m", "--pids-limit", str(limits.pids),
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--user", f"{RUNNER_UID}:{RUNNER_GID}",
                "--tmpfs", f"/tmp:rw,exec,size={limits.tmpfs_mb}m",
                "-e", "HOME=/tmp/home", "-w", spec.workdir]
        for key, value in sorted(spec.env.items()):
            args += ["-e", f"{key}={value}"]
        for volume, target in sorted(spec.volumes.items()):
            args += ["-v", f"{volume}:{target}" + (":ro" if spec.read_only_volumes else "")]
        args += [image_id, *spec.command]
        stdout_path = out_dir / "stdout.txt"
        stderr_path = out_dir / "stderr.txt"
        try:
            self._run(args)  # a create that times out may still have created the container: removed below
            if snapshot is not None:
                parent = Path(spec.workdir).parent.as_posix()
                data = _tar_directory(snapshot, Path(spec.workdir).name)
                self._run(["cp", "-", f"{name}:{parent}"], input=data, timeout=600)
            started_at, start = _now(), time.monotonic()
            timed_out = False
            with open(stdout_path, "wb") as out, open(stderr_path, "wb") as err:
                proc = subprocess.Popen([self.binary, "start", "-a", name], stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
                pumps = {stream: _Pump(source, sink, limits.log_mb * 1024 * 1024)
                         for stream, source, sink in (("stdout", proc.stdout, out), ("stderr", proc.stderr, err))}
                try:
                    proc.wait(timeout=limits.timeout_s)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    try:
                        self._run(["kill", name], check=False, timeout=60)
                    except SandboxError:
                        pass  # the forced removal below stops it either way
                    try:
                        proc.wait(timeout=60)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=30)
                for pump in pumps.values():
                    pump.finish()
            truncated = {stream: pump.dropped for stream, pump in pumps.items() if pump.dropped}
            duration = time.monotonic() - start
            finished_at = _now()
            exit_code = None
            if not timed_out:
                state = self._run(["inspect", "--format", "{{.State.ExitCode}}", name], check=False)
                try:
                    exit_code = int(state.stdout.decode().strip())
                except ValueError:
                    exit_code = -1
            exported, missing = {}, []
            for path in spec.copy_out:
                data, problem = self._export(name, path, limits.export_mb * 1024 * 1024)
                if problem:
                    missing.append(f"{path} ({problem})" if problem != "missing" else path)
                    continue
                target = out_dir / "export" / path.strip("/").replace("/", "__")
                try:
                    _safe_extract(data, target)
                except (tarfile.TarError, OSError) as exc:
                    raise SandboxError(f"refused to extract {path} from the container: {exc}") from None
                exported[path] = str(target)
            return ContainerResult(name, image_id, exit_code, timed_out, started_at, finished_at,
                                   round(duration, 3), str(stdout_path), str(stderr_path), exported, missing,
                                   truncated)
        finally:
            self.remove(name)

    def start_service(self, image: str, name: str, network: str, command: list[str],
                      limits: Limits, alias: str, user: str | None = None, cap_add: tuple[str, ...] = ()) -> str:
        """Start a declared service container on an internal run network.

        Services get the test container's restrictions: all capabilities dropped (a reviewed profile may add back
        a few file-ownership capabilities), no privilege escalation, memory without swap, CPU and PID limits, a
        read-only image file system with a private /tmp, and an optional non-root user. The network is internal, so
        a service can reach the test container and nothing else. Anonymous data volumes are removed with it."""
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", alias):
            raise ValueError("invalid service alias")
        if not NETWORK_NAME.fullmatch(network):
            raise ValueError("services only run on an internal Regression Replay network")
        if user is not None and not SERVICE_USER.fullmatch(user):
            raise ValueError(f"invalid service user {user!r}")
        bad = [c for c in cap_add if c not in SERVICE_CAPS]
        if bad:
            raise ValueError(f"capabilities {bad} are not allowed for service containers")
        limits.validate()
        args = ["run", "-d", "--name", name, "--label", "regression-replay=service",
                "--network", network, "--network-alias", alias,
                "--cpus", str(limits.cpus), "--memory", f"{limits.memory_mb}m",
                "--memory-swap", f"{limits.memory_mb}m", "--pids-limit", str(limits.pids),
                "--cap-drop", "ALL", *[x for c in cap_add for x in ("--cap-add", c)],
                "--security-opt", "no-new-privileges", "--read-only",
                "--tmpfs", f"/tmp:rw,size={limits.tmpfs_mb}m"]
        if user is not None:
            args += ["--user", user]
        args += [self.image_id(image), *command]
        try:
            self._run(args)
        except SandboxError:
            self.remove(name)  # a timed-out `run -d` may have created it
            raise
        return name

    def exec(self, container: str, command: list[str], timeout: float = 120) -> subprocess.CompletedProcess:
        return self._run(["exec", container, *command], timeout=timeout, check=False)
