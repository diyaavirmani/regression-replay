"""Replay plans: everything a human must see before approving, frozen before execution."""
from __future__ import annotations

import difflib
from pathlib import PurePosixPath
from typing import Literal

from pydantic import Field

from .gitrepo import Repo
from .models import SCHEMA_VERSION, Candidate, CandidatePool, Claim, Ranking, Strict, digest
from .profile import Profile


class Overlay(Strict):
    path: str
    kind: Literal["test", "service"]
    applies_to: Literal["baseline", "both"]
    sha256: str
    reason: str
    diff: str = ""


class AttemptPlan(Strict):
    attempt: int
    candidate_id: str
    selector: str
    classname: str
    name: str
    test_file: str
    test_file_sha256: str
    overlays: list[Overlay] = Field(default_factory=list)
    services: list[str] = Field(default_factory=list)
    selected_by: str
    selection_reason: str
    guided: bool = False


class ReplayPlan(Strict):
    schema_version: str = SCHEMA_VERSION
    run_id: str
    created_at: str
    repository: str
    repository_url: str
    baseline: str
    candidate: str
    claim: Claim
    claim_fingerprint: str
    profile_fingerprint: str
    pool_fingerprint: str
    candidate_count: int
    rankings: list[Ranking] = Field(default_factory=list)
    primary_strategy: str
    attempts: list[AttemptPlan] = Field(default_factory=list)
    image: str
    limits: dict
    repeats: int
    max_attempts: int = 2
    permitted_operations: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    # 1: plans recorded before 2026-12-12 (their approvals were computed over the original scope and must still
    # verify). 2: also binds the run, the candidate and the JUnit class and name the evidence check will look for.
    scope_version: int = 1

    def scope(self, attempt: AttemptPlan) -> dict:
        """What an approval covers. Any change here needs a new approval. ``profile_fingerprint`` binds the whole
        reviewed environment (image, dependency pins, build settings, limits, services and their users, overlays)."""
        if self.scope_version >= 2:
            return {**self._scope_v1(attempt), "scope_version": self.scope_version, "plan_run_id": self.run_id,
                    "candidate_id": attempt.candidate_id, "classname": attempt.classname, "name": attempt.name}
        return self._scope_v1(attempt)

    def _scope_v1(self, attempt: AttemptPlan) -> dict:
        return {"repository": self.repository, "baseline": self.baseline, "candidate": self.candidate,
                "profile_fingerprint": self.profile_fingerprint,
                "selector": attempt.selector, "test_file": attempt.test_file,
                "test_file_sha256": attempt.test_file_sha256,
                "overlays": sorted((o.path, o.kind, o.applies_to, o.sha256) for o in attempt.overlays),
                "services": attempt.services, "image": self.image, "limits": self.limits, "repeats": self.repeats,
                # recomputed from the claim itself, so an edited claim cannot reuse an approval by keeping the old
                # stored fingerprint
                "claim": self.claim.fingerprint(), "operations": ["prepare_workspace", "execute_test"]}

    def claim_problems(self) -> list[str]:
        """The stored claim fingerprint must equal the fingerprint recomputed from the stored claim."""
        recomputed = self.claim.fingerprint()
        if recomputed != self.claim_fingerprint:
            return [f"the claim changed after planning (stored fingerprint {self.claim_fingerprint[:12]}, "
                    f"recomputed {recomputed[:12]})"]
        return []


def _python_imports(source: str, test_path: str) -> set[str]:
    """Dotted module names the test file imports (relative imports resolved against its folder), including
    ``from pkg import module`` forms. Unparseable sources import nothing."""
    import ast
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()
    folder = list(PurePosixPath(test_path).parent.parts)
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module.split(".") if node.module else []
            if node.level:
                up = folder[:len(folder) - (node.level - 1)] if node.level - 1 <= len(folder) else []
                base = up + base
            if base:
                names.add(".".join(base))
            names.update(".".join([*base, alias.name]) for alias in node.names if alias.name != "*")
    return names


def _imported(path: str, imports: set[str]) -> bool:
    """True when an import names this file's module, matched on whole dotted components from the right (pytest may
    put the test root or the repository root on sys.path, so ``helpers`` and ``tests.helpers`` both name it)."""
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return any(name.split(".") == parts[len(parts) - len(name.split(".")):] for name in imports if name)


def _java_refs(source: str) -> set[str]:
    import re
    return set(re.findall(r"\b([A-Z][A-Za-z0-9_]*)\b", source))


def build_overlays(repo: Repo, profile: Profile, pool: CandidatePool, candidate: Candidate) -> list[Overlay]:
    """Smallest test-only overlay giving both revisions the identical test source, plus profile service overlays."""
    base, head = pool.baseline, pool.candidate
    overlays: list[Overlay] = []
    test_source = repo.show(head, candidate.path) or ""
    roots = profile.adapter.test_roots
    paths = [candidate.path]
    # other changed test-root files the selected test file refers to (for example a new helper class)
    referenced = _java_refs(test_source) if candidate.framework == "junit5" else set()
    imports = _python_imports(test_source, candidate.path) if candidate.framework == "pytest" else set()
    for status, path in repo.changed_files(base, head):
        if path == candidate.path or status == "D":
            continue
        if not any(path.startswith(r.rstrip("/") + "/") for r in roots):
            continue
        stem = PurePosixPath(path).stem
        if stem in referenced or (candidate.framework == "pytest" and _imported(path, imports)):
            paths.append(path)
    for path in paths:
        new = repo.show(head, path)
        old = repo.show(base, path)
        if new is None or new == old:
            continue
        diff = "".join(difflib.unified_diff((old or "").splitlines(True), new.splitlines(True),
                                            f"baseline/{path}", f"overlay/{path}", n=2))
        overlays.append(Overlay(path=path, kind="test", applies_to="baseline", sha256=digest(new),
                                reason="give the baseline the candidate's test source so the identical test runs on both revisions",
                                diff=diff[:20000]))
    for so in profile.service_overlays:
        stem = PurePosixPath(so.path).stem
        if stem in test_source:
            overlays.append(Overlay(path=so.path, kind="service", applies_to="both",
                                    sha256=profile.overlay_bytes_digest(so), reason=so.reason))
    if any(o.path.endswith(p) for o in overlays if o.kind == "test" for p in ("build.gradle", "pom.xml", "pyproject.toml")):
        raise ValueError("overlays may not change build configuration")
    for o in overlays:
        if o.kind == "test" and not any(o.path.startswith(r.rstrip("/") + "/") for r in roots):
            raise ValueError(f"{o.path} is outside the test roots; only test-only overlays are allowed")
    return overlays


def services_for(profile: Profile, overlays: list[Overlay]) -> list[str]:
    if any(o.kind == "service" for o in overlays):
        return [s.name for s in profile.services]
    return []


def attempt_plan(repo: Repo, profile: Profile, pool: CandidatePool, candidate: Candidate, attempt: int,
                 selected_by: str, reason: str, guided: bool = False) -> AttemptPlan:
    overlays = build_overlays(repo, profile, pool, candidate)
    source = repo.show_bytes(pool.candidate, candidate.path) or b""
    return AttemptPlan(attempt=attempt, candidate_id=candidate.id, selector=candidate.selector,
                       classname=candidate.container if candidate.framework == "junit5" else candidate.container,
                       name=candidate.name if candidate.parameter is None else f"{candidate.name}[{candidate.parameter}]",
                       test_file=candidate.path, test_file_sha256=digest(source), overlays=overlays,
                       services=services_for(profile, overlays), selected_by=selected_by,
                       selection_reason=reason, guided=guided)
