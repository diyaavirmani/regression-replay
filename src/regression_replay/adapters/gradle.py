"""Gradle + JUnit 5 adapter. Commands are built from validated selectors only."""
from __future__ import annotations

import re
from pathlib import Path

from ..models import Candidate
from ..profile import Profile
from ..sandbox import ContainerSpec, Limits

SELECTOR = re.compile(r"^[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+$")
ASSETS = Path(__file__).parent / "assets"
RESULTS = "/work/build/test-results/test"


def validate_selector(selector: str) -> str:
    if not SELECTOR.fullmatch(selector) or len(selector) > 300:
        raise ValueError(f"not a qualified JUnit method selector: {selector!r}")
    return selector


def identity(candidate: Candidate) -> tuple[str, str]:
    """(classname, name) as Gradle writes them into JUnit XML."""
    return candidate.container, candidate.name


def limits(profile: Profile, prepare: bool = False) -> Limits:
    lim = profile.limits
    return Limits(cpus=lim.cpus, memory_mb=lim.memory_mb, pids=lim.pids,
                  timeout_s=lim.prepare_timeout_s if prepare else lim.timeout_s, tmpfs_mb=2048)


def prepare_spec(profile: Profile) -> ContainerSpec:
    """Dependency preparation: the only stage with network access. Compiles and resolves every configuration."""
    return ContainerSpec(
        image=profile.runtime.image, label="prepare", network="bridge",
        command=["./gradlew", "--no-daemon", "--console=plain", "-g", "/gradle", "-I", "/work/.rr/resolve.gradle",
                 "testClasses", "rrResolveDependencies"],
        volumes={profile.runtime.cache_volume: "/gradle"}, limits=limits(profile, prepare=True))


def prepare_files() -> dict[str, Path]:
    return {".rr/resolve.gradle": ASSETS / "resolve-dependencies.gradle"}


def test_spec(profile: Profile, attempt, network: str, env: dict[str, str]) -> ContainerSpec:
    selector = validate_selector(attempt.selector)
    return ContainerSpec(
        image=profile.runtime.image, label="test", network=network, env=env,
        command=["./gradlew", "--no-daemon", "--offline", "--console=plain", "--no-build-cache", "-g", "/gradle",
                 "test", "--tests", selector],
        volumes={profile.runtime.cache_volume: "/gradle"}, copy_out=[RESULTS], limits=limits(profile))


def driver_files() -> dict[str, Path]:
    return {}


def xml_reports(export_dir: str | None) -> list[Path]:
    if not export_dir:
        return []
    return sorted(Path(export_dir).rglob("TEST-*.xml"))
