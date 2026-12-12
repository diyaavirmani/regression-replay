"""Readiness checks for ``rr doctor`` and first-error diagnosis for ``rr prepare``.

``readiness`` answers "can this profile run here now", not just "is Docker installed": the daemon, the pinned image
and its platform, the prepared dependency cache and its pins, the clone's history and free disk space. Every failed
check carries one remedy, and ``first_problem`` is what the CLI leads with. Docker is reached through a small probe
so the checks can be tested without a daemon; the probe only inspects and, for the cache contents, runs one
network-less container of the pinned image that lists the cache (no repository code runs).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .profile import Profile


class ProbeError(RuntimeError):
    pass


@dataclass
class Check:
    name: str
    status: str  # ok | warn | fail | skip
    detail: str
    remedy: str = ""


class DockerProbe:
    """Read-only questions to the local Docker daemon."""

    def __init__(self):
        from .sandbox import Docker, SandboxError
        try:
            self.docker = Docker()
        except SandboxError as exc:
            raise ProbeError(str(exc)) from None

    def _out(self, *args: str, timeout: float = 30) -> str:
        from .sandbox import SandboxError
        try:
            proc = self.docker._run(list(args), check=False, timeout=timeout)
        except SandboxError as exc:
            raise ProbeError(str(exc)) from None
        if proc.returncode != 0:
            raise ProbeError(proc.stderr.decode("utf-8", "replace").strip()[-300:] or f"docker {args[0]} failed")
        return proc.stdout.decode("utf-8", "replace").strip()

    def server_version(self) -> str:
        return self._out("version", "--format", "{{.Server.Version}}")

    def host_arch(self) -> str:
        return self._out("version", "--format", "{{.Server.Arch}}")

    def image_arch(self, image: str) -> str | None:
        try:
            return self._out("image", "inspect", "--format", "{{.Architecture}}", image)
        except ProbeError:
            return None

    def volume_exists(self, name: str) -> bool:
        try:
            self._out("volume", "inspect", name)
            return True
        except ProbeError:
            return False

    def cache_listing(self, profile: Profile) -> str:
        """What preparation recorded in the cache: pip's freeze (pytest profiles) or the Gradle cache folders."""
        target = "/gradle" if profile.adapter.kind == "gradle-junit5" else "/cache"
        script = "ls /gradle/caches /gradle/wrapper/dists" if target == "/gradle" else "cat /cache/freeze.txt"
        return self._out("run", "--rm", "--pull", "never", "--network", "none", "--cap-drop", "ALL", "--security-opt",
                         "no-new-privileges", "--user", "1000:1000", "-v", f"{profile.runtime.cache_volume}:{target}:ro",
                         profile.runtime.image, "sh", "-c", script, timeout=120)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise ProbeError(proc.stderr.strip()[-300:] or "git failed")
    return proc.stdout.strip()


def readiness(profile: Profile, repo: Path | None, probe, runs_dir: Path) -> list[Check]:
    checks: list[Check] = []
    prepare = f"rr prepare --repo <clone> --profile {profile.source_path or '<profile>'} --revision <full sha>"
    try:
        version = probe.server_version()
        checks.append(Check("docker daemon", "ok", f"server {version}"))
        daemon = True
    except ProbeError as exc:
        checks.append(Check("docker daemon", "fail", str(exc)[:200],
                            "Start Docker (Docker Desktop on macOS) and check `docker version` answers; set RR_DOCKER "
                            "if the CLI is not on PATH"))
        daemon = False
    image = profile.runtime.image
    if daemon:
        arch = probe.image_arch(image)
        if arch is None:
            checks.append(Check("image", "fail", f"{image} is not present locally",
                                f"docker pull {image}  (the profile pins it by digest; review a new digest before "
                                "changing the profile)"))
        else:
            checks.append(Check("image", "ok", f"{image[:60]}... present ({arch})"))
            host = probe.host_arch()
            checks.append(Check("platform", "ok" if arch == host else "warn",
                                f"image {arch}, Docker {host}" + ("" if arch == host else
                                                                   ": runs under emulation, slower and timing-sensitive"),
                                "" if arch == host else "use an image digest built for this platform if one is pinned"))
        volume = profile.runtime.cache_volume
        if not probe.volume_exists(volume):
            checks.append(Check("cache volume", "fail", f"{volume} does not exist",
                                f"{prepare}  (networked; it previews the exact build and needs your approval)"))
        else:
            checks.append(Check("cache volume", "ok", volume))
            if arch is not None:
                try:
                    listing = probe.cache_listing(profile)
                except ProbeError as exc:
                    listing, why = None, str(exc)[:160]
                if listing is None:
                    checks.append(Check("cache contents", "fail", f"the cache could not be read: {why}",
                                        f"{prepare}  (re-run preparation; it previews and needs approval)"))
                elif profile.adapter.kind == "gradle-junit5":
                    ok = "modules-2" in listing or "caches" in listing
                    checks.append(Check("cache contents", "ok" if ok else "fail",
                                        "Gradle caches present" if ok else "no Gradle dependency cache found",
                                        "" if ok else prepare))
                else:
                    have = {line.strip().lower() for line in listing.splitlines() if "==" in line}
                    missing = [r for r in profile.runtime.python_requirements if r.lower() not in have]
                    checks.append(Check("cache contents", "fail" if missing else "ok",
                                        f"missing pins: {', '.join(missing)}" if missing else
                                        f"{len(profile.runtime.python_requirements)} pinned tools installed",
                                        f"{prepare}  (the cache was prepared for other pins)" if missing else ""))
    else:
        for name in ("image", "cache volume", "cache contents"):
            checks.append(Check(name, "skip", "needs the Docker daemon"))
    if repo is not None:
        if not (repo / ".git").exists() and not repo.joinpath("HEAD").exists():
            checks.append(Check("clone history", "fail", f"{repo} is not a Git clone",
                                f"git clone {profile.repository.url} {repo}"))
        else:
            try:
                shallow = _git(repo, "rev-parse", "--is-shallow-repository") == "true"
                origin = ""
                try:
                    origin = _git(repo, "remote", "get-url", "origin")
                except ProbeError:
                    pass
                checks.append(Check("clone history", "fail" if shallow else "ok",
                                    "shallow clone: ancestry, versions and backports cannot be read" if shallow else
                                    "full history", f"git fetch --unshallow --tags  (inside {repo})" if shallow else ""))
                wanted = profile.repository.url.removesuffix(".git").lower()
                if origin and origin.removesuffix(".git").lower() != wanted:
                    checks.append(Check("clone origin", "warn", f"origin is {origin[:120]}, the profile names {wanted}",
                                        "point --repo at a clone of the profiled repository"))
            except ProbeError as exc:
                checks.append(Check("clone history", "fail", str(exc)[:200], "check the --repo path"))
    target = runs_dir if runs_dir.exists() else Path.cwd()
    free_gb = shutil.disk_usage(target).free / 1024 ** 3
    checks.append(Check("disk space", "ok" if free_gb >= 5 else ("warn" if free_gb >= 2 else "fail"),
                        f"{free_gb:.1f} GB free for runs", "" if free_gb >= 5 else "free space; each replay exports "
                        "logs and reports, and Docker images and caches need several GB"))
    trust = [name for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "PIP_CERT") if os.environ.get(name)]
    checks.append(Check("trust store", "ok", "managed CA variables set in this shell: " + ", ".join(trust) +
                        "; pass the bundle to rr prepare --ca-bundle so the container uses it" if trust else
                        "system defaults (if a proxy intercepts TLS, use rr prepare --ca-bundle <pem>)"))
    return checks


def first_problem(checks: list[Check]) -> Check | None:
    return next((c for c in checks if c.status == "fail"), None)


# (pattern, remedy) in priority order: the first matching line of the log is reported
_DIAGNOSES = [
    (re.compile(r"CERTIFICATE_VERIFY_FAILED|certificate verify failed|PKIX path building failed|"
                r"unable to find valid certification path", re.I),
     "TLS to the package index is being intercepted (a managed proxy or antivirus). Pass that network's CA bundle "
     "with rr prepare --ca-bundle <pem>; certificate verification stays on"),
    (re.compile(r"No space left on device", re.I),
     "the disk (or Docker's disk image) is full: free space or raise Docker's disk limit, then prepare again"),
    (re.compile(r"No matching distribution found for|Could not find a version that satisfies", re.I),
     "a pinned version is not available for this image's Python or platform: correct the pin in the profile, or "
     "provide that wheel with rr prepare --wheels <dir>"),
    (re.compile(r"Temporary failure in name resolution|Name or service not known|Could not resolve host|"
                r"Network is unreachable|Failed to establish a new connection|Connection timed out|"
                r"ProxyError|407 Proxy Authentication", re.I),
     "the preparation container has no working network or proxy: check Docker's network and proxy settings, or "
     "prepare offline from verified local wheels with rr prepare --wheels <dir>"),
    (re.compile(r"Could not resolve all (files|dependencies) for configuration|Could not GET|Could not HEAD", re.I),
     "Gradle could not reach a dependency repository: check the network, proxy and repository credentials outside "
     "Regression Replay, then prepare again"),
    (re.compile(r"Permission denied", re.I),
     "the cache volume is not writable by the runner user: remove the volume (docker volume rm <cache volume>) and "
     "prepare again"),
]


def prepare_diagnosis(log: str) -> tuple[str, str] | None:
    """The first line of a preparation log that matches a known cause, with its remedy."""
    for line in log.splitlines():
        for pattern, remedy in _DIAGNOSES:
            if pattern.search(line):
                return line.strip()[:300], remedy
    return None


class NoDocker:
    """Stands in for the probe when no Docker CLI can be found, so the daemon check reports why."""

    def __init__(self, reason: str):
        self.reason = reason

    def server_version(self) -> str:
        raise ProbeError(self.reason)
