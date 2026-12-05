"""Version resolution and read-only backport analysis.

Every version becomes an immutable commit SHA before anything runs. Whether a release contains the fix is
read from Git ancestry, never assumed from dates or changelogs. Backport findings combine ancestry, the
documented support policy (when a profile states one), implementation differences in the files the fix
changed, and execution evidence. The maintainer makes the final decision; nothing here changes a branch.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from ..gitrepo import GitError, Repo
from .models import BackportFinding, ScenarioOutcome, VersionRef

TAG = re.compile(r"^[A-Za-z0-9._/-]{1,80}$")


def _git(repo: Repo, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", str(repo.path), *args], capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip()


def resolve_ref(repo: Repo, ref: str) -> str:
    """A full SHA, or a tag name dereferenced to its commit. Branch names are refused (they move)."""
    if re.match(r"^[0-9a-f]{40}$", ref):
        return repo.resolve(ref)
    if not TAG.match(ref) or ref.startswith("-"):
        raise GitError(f"invalid ref {ref!r}")
    code, out = _git(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{ref}^{{commit}}")
    if code != 0 or not out:
        raise GitError(f"{ref} is not a tag in the local clone (branches are not accepted because they move)")
    return out


def is_ancestor(repo: Repo, ancestor: str, descendant: str) -> bool:
    code, _ = _git(repo, "merge-base", "--is-ancestor", ancestor, descendant)
    if code not in (0, 1):
        raise GitError("ancestry check failed")
    return code == 0


def commit_date(repo: Repo, sha: str) -> str:
    return _git(repo, "show", "-s", "--format=%cI", sha)[1]


def resolve_versions(repo: Repo, fix_sha: str, pre_fix_sha: str, release_tags: list[str],
                     extra: list[tuple[str, str]] = ()) -> list[VersionRef]:
    """Releases (tags), the pre-fix revision and the fix revision, ordered by commit date."""
    found: dict[str, VersionRef] = {}
    for tag in release_tags:
        sha = resolve_ref(repo, tag)
        found[tag] = VersionRef(label=tag, ref=f"refs/tags/{tag}", sha=sha, kind="release", date=commit_date(repo, sha),
                                contains_fix=is_ancestor(repo, fix_sha, sha))
    pre = repo.resolve(pre_fix_sha)
    found["pre-fix"] = VersionRef(label="pre-fix", ref=pre, sha=pre, kind="pre_fix", date=commit_date(repo, pre),
                                  contains_fix=is_ancestor(repo, fix_sha, pre))
    fix = repo.resolve(fix_sha)
    found["fix"] = VersionRef(label="fix", ref=fix, sha=fix, kind="fix", date=commit_date(repo, fix), contains_fix=True)
    for label, ref in extra:
        sha = resolve_ref(repo, ref)
        found[label] = VersionRef(label=label, ref=ref, sha=sha, kind="development", date=commit_date(repo, sha),
                                  contains_fix=is_ancestor(repo, fix_sha, sha))
    return sorted(found.values(), key=lambda v: (v.date, v.label))


def implementation_difference(repo: Repo, fix_parent: str, release_sha: str, changed_files: list[str]) -> tuple[str, list[str]]:
    """Compare the files the fix changed, as they were just before the fix, with the release's copies.
    Identical files suggest the fix could apply directly; different or missing files suggest adaptation."""
    same, differ, missing = [], [], []
    for path in changed_files:
        before = repo.show(fix_parent, path)
        there = repo.show(release_sha, path)
        if there is None:
            missing.append(path)
        elif before == there:
            same.append(path)
        else:
            differ.append(path)
    if missing:
        return "files changed by the fix are missing in this release", missing
    if differ:
        return "files changed by the fix differ from the release's copies; a direct backport may not apply", differ
    return "files changed by the fix are identical to the release's copies before the fix", same


def backport_findings(repo: Repo, versions: list[VersionRef], fix_sha: str, fix_parent: str, production_files: list[str],
                      outcomes: list[ScenarioOutcome], supported: dict[str, str] | None = None) -> list[BackportFinding]:
    """One finding per tested release. Supported-release information comes only from a documented policy."""
    supported = supported or {}
    findings = []
    newer_fixed = [v.label for v in versions if v.kind == "release" and v.contains_fix]
    for v in [v for v in versions if v.kind == "release"]:
        statuses = [r.status for o in outcomes for r in o.versions if r.version == v.label]
        reproduced = statuses.count("REPRODUCED") + statuses.count("INTERMITTENT")
        expected = statuses.count("EXPECTED")
        assessed = reproduced + expected
        symptom = (f"{reproduced} scenario(s) reproduced, {expected} showed the expected behaviour"
                   if assessed else "no scenario produced usable evidence on this release")
        impl, files = implementation_difference(repo, fix_parent, v.sha, production_files)
        support = supported.get(v.label, "unknown")
        reasons = [impl + (": " + ", ".join(files[:4]) if files else "")]
        if v.contains_fix:
            rec = "Verified in the tested release" if expected and not reproduced else "Human review required"
            reasons.append("the fix commit is an ancestor of this release")
        elif not assessed:
            rec = "Insufficient execution evidence"
        elif not reproduced:
            rec = "Not affected in the tested scenarios"
            reasons.append("no tested scenario reproduced here; untested scenarios may still be affected")
        elif support == "no":
            rec = "Fix available in a newer tested release" if newer_fixed else "Human review required"
            reasons.append("the documented policy says this release line is no longer supported")
        elif support == "unknown":
            rec = "Release support status unknown"
            if newer_fixed:
                reasons.append("the fix is available in " + ", ".join(newer_fixed))
        elif files and ("differ" in impl or "missing" in impl):
            rec = "Separate implementation may be necessary"
        else:
            rec = "Backport investigation recommended"
        findings.append(BackportFinding(version=v.label, sha=v.sha, contains_fix=v.contains_fix, supported=support,
                                        symptom=symptom, implementation=impl, recommendation=rec, reasons=reasons))
    return findings
