"""Reviewed repository profiles (TOML).

A profile describes *how* to build and test a repository: adapter, roots, runtime image,
dependency preparation, limits and services. It never describes *what* a case should
conclude, so answer-like keys are rejected when the profile loads.
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .models import Strict, digest

FORBIDDEN_KEYS = re.compile(r"(?i)(expected|answer|winner|verdict|selector|issue|label|outcome|preferred)")


class RepositorySection(Strict):
    name: str
    url: str

    @field_validator("url")
    @classmethod
    def _public(cls, url: str) -> str:
        if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+(\.git)?", url):
            raise ValueError("only public https://github.com repositories are supported")
        return url


class AdapterSection(Strict):
    kind: Literal["gradle-junit5", "pytest"]
    source_roots: list[str]
    test_roots: list[str]
    production_markers: list[str] = Field(default_factory=list,
                                          description="Java package prefixes or Python package names of production code")
    package: str | None = None  # Python import name whose origin is verified per revision

    @field_validator("source_roots", "test_roots")
    @classmethod
    def _relative(cls, roots: list[str]) -> list[str]:
        for root in roots:
            if root.startswith("/") or ".." in root.split("/"):
                raise ValueError("roots must be relative paths inside the repository")
        return roots


# An approval binds the image reference; only a digest makes that reference immutable (a tag can be re-pointed
# between approval and execution).
IMAGE_BY_DIGEST = re.compile(r"[a-z0-9][a-z0-9._/:-]{0,200}@sha256:[0-9a-f]{64}")


def pinned_image(image: str) -> str:
    if not IMAGE_BY_DIGEST.fullmatch(image):
        raise ValueError(f"image {image[:120]!r} must be pinned by digest as name@sha256:<64 hex digits>; a tag can "
                         "move between approval and execution. Look the digest up once with `docker buildx imagetools "
                         "inspect <image:tag>` and review it like any other pinned dependency")
    return image


class RuntimeSection(Strict):
    image: str
    cache_volume: str
    python_requirements: list[str] = Field(default_factory=list)
    build_env: dict[str, str] = Field(default_factory=dict)

    _image = field_validator("image")(classmethod(lambda cls, v: pinned_image(v)))


class LimitsSection(Strict):
    cpus: float = 4.0
    memory_mb: int = 6144
    pids: int = 4096
    timeout_s: int = 1200
    prepare_timeout_s: int = 2400


class ServiceSection(Strict):
    name: str
    image: str
    command: list[str] = Field(default_factory=list)
    ready_command: list[str]
    init_command: list[str] = Field(default_factory=list)
    uri_env: str
    uri: str
    memory_mb: int = 1024
    # Service containers drop every capability and run read-only. A reviewed profile may name a non-root
    # numeric user and add back file-ownership capabilities from a short allow-list (see sandbox.SERVICE_CAPS).
    user: str | None = None
    cap_add: list[str] = Field(default_factory=list)

    _image = field_validator("image")(classmethod(lambda cls, v: pinned_image(v)))

    @field_validator("user")
    @classmethod
    def _user(cls, user: str | None) -> str | None:
        from .sandbox import SERVICE_USER
        if user is not None and not SERVICE_USER.fullmatch(user):
            raise ValueError("service user must be a numeric, non-root uid[:gid]")
        return user

    @field_validator("cap_add")
    @classmethod
    def _caps(cls, caps: list[str]) -> list[str]:
        from .sandbox import SERVICE_CAPS
        bad = [c for c in caps if c not in SERVICE_CAPS]
        if bad:
            raise ValueError(f"capabilities {bad} are not allowed for service containers")
        return caps


class OverlaySection(Strict):
    """A profile-level test-infrastructure replacement (for example, a service fixture).
    It is shown to the operator with its digest and applied identically to both revisions."""

    path: str
    replacement: str
    reason: str


class Profile(Strict):
    repository: RepositorySection
    adapter: AdapterSection
    runtime: RuntimeSection
    limits: LimitsSection = Field(default_factory=LimitsSection)
    services: list[ServiceSection] = Field(default_factory=list)
    service_overlays: list[OverlaySection] = Field(default_factory=list)
    repeats: int = 2
    source_path: str = ""

    @model_validator(mode="after")
    def _check(self):
        if not 1 <= self.repeats <= 3:
            raise ValueError("repeats must be between 1 and 3")
        return self

    def fingerprint(self) -> str:
        data = self.model_dump(exclude={"source_path"})
        for overlay in self.service_overlays:
            data.setdefault("overlay_digests", []).append(self.overlay_bytes_digest(overlay))
        return digest(data)

    def overlay_file(self, overlay: OverlaySection) -> Path:
        base = Path(self.source_path).parent
        target = (base / overlay.replacement).resolve()
        if base.resolve() not in target.parents:
            raise ValueError("overlay replacement must live next to the profile")
        return target

    def overlay_bytes_digest(self, overlay: OverlaySection) -> str:
        return digest(self.overlay_file(overlay).read_bytes())


def _walk_keys(data, path=""):
    if isinstance(data, dict):
        for key, value in data.items():
            yield f"{path}.{key}" if path else key, key
            yield from _walk_keys(value, f"{path}.{key}" if path else key)
    elif isinstance(data, list):
        for item in data:
            yield from _walk_keys(item, path)


def load_profile(path: Path) -> Profile:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    for full, key in _walk_keys(data):
        if FORBIDDEN_KEYS.search(key):
            raise ValueError(f"profile key {full!r} looks like a case answer; profiles describe environments only")
    profile = Profile.model_validate({**data, "source_path": str(path.resolve())})
    for overlay in profile.service_overlays:
        if not profile.overlay_file(overlay).is_file():
            raise ValueError(f"overlay replacement {overlay.replacement} is missing")
    return profile
