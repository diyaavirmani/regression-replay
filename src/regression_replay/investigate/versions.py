"""Version resolution and read-only backport analysis.

Every version becomes an immutable commit SHA before anything runs. Whether a release contains the fix is
read from Git ancestry, never assumed from dates or changelogs. Backport findings combine ancestry, the
documented support policy (when a profile states one), implementation differences in the files the fix
changed, and execution evidence. The maintainer makes the final decision; nothing here changes a branch.
"""
from __future__ import annotations

import re
import subprocess
from datetime import datetime, timezone

from ..gitrepo import GitError, Repo
from .models import BackportFinding, ScenarioOutcome, VersionRef

TAG = re.compile(r"^[A-Za-z0-9._/-]{1,80}$")


def _git(repo: Repo, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", str(repo.path), *args], capture_output=True, text=True, encoding="utf-8")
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


MAX_WINDOW = 12
MAX_BLAME_LINES = 60
MAX_MERGES = 400


def _diag(diagnostics: list | None, kind: str, message: str, **extra) -> None:
    if diagnostics is not None:
        diagnostics.append({"kind": kind, "message": message, **extra})


def _contains(repo: Repo, fix: str | None, sha: str, diagnostics: list | None) -> bool | None:
    if not fix:
        return None
    try:
        return is_ancestor(repo, fix, sha)
    except GitError:
        _diag(diagnostics, "unresolved_ancestry", f"could not tell whether {sha[:12]} contains the fix (missing history?); "
              "contains_fix is unknown", ref=sha)
        return None


def removed_lines(patch: str) -> list[int]:
    """Line numbers, in the file before the change, of the lines a unified diff removes or replaces."""
    out, old = [], 0
    for line in (patch or "").splitlines():
        m = re.match(r"^@@ -(\d+)(?:,\d+)? \+\d+", line)
        if m:
            old = int(m.group(1))
            continue
        if line.startswith("-") and not line.startswith("---"):
            out.append(old)
            old += 1
        elif not line.startswith("+"):
            old += 1
    return out


def introducing_change(repo: Repo, before_fix: str, files: list[dict], diagnostics: list | None = None) -> dict | None:
    """The change the fix most likely repairs: ``git blame`` of the lines the fix removes (in non-test files, as they
    were just before the fix) names the commit that last wrote most of them; the oldest merge that brought that
    commit into the fixed branch is where it arrived (its first parent is the state just before). A suspect for the
    experiments to confirm or refute, never a finding by itself."""
    counts: dict[str, int] = {}
    blamed_files = []
    for f in files:
        path = f.get("filename", "")
        if "test" in path.lower() or not f.get("patch"):
            continue
        lines = removed_lines(f["patch"])[:MAX_BLAME_LINES]
        if not lines:
            continue
        args = ["blame", "--porcelain"] + [a for n in lines for a in ("-L", f"{n},{n}")] + [before_fix, "--", path]
        code, out = _git(repo, *args)
        if code != 0:
            _diag(diagnostics, "blame_failed", f"git blame failed for {path} at {before_fix[:12]}", ref=before_fix)
            continue
        blamed_files.append(path)
        for m in re.finditer(r"^([0-9a-f]{40}) \d+ \d+", out, re.M):
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    if not counts:
        return None
    dated = {sha: commit_date(repo, sha) for sha in counts}
    commit = max(counts, key=lambda c: (counts[c], dated[c]))  # most lines; on a tie, the most recent
    code, merges = _git(repo, "rev-list", "--merges", "--ancestry-path", "--topo-order", "--reverse", f"{commit}..{before_fix}")
    arrived, via = commit, "the commit itself (no merge brought it in)"
    for m in merges.splitlines()[:MAX_MERGES]:
        c1, p1 = _git(repo, "rev-parse", f"{m}^1")
        c2, p2 = _git(repo, "rev-parse", f"{m}^2")
        if c1 or c2:
            continue
        try:
            if not is_ancestor(repo, commit, p1) and is_ancestor(repo, commit, p2):
                arrived, via = m, "the oldest merge that brought it in"
                break
        except GitError:
            continue
    code, parent = _git(repo, "rev-parse", f"{arrived}^1")
    if code != 0 or not parent:
        _diag(diagnostics, "unresolved_ancestry", f"the commit before {arrived[:12]} is not in the local clone", ref=arrived)
        return None
    subject = _git(repo, "show", "-s", "--format=%s", arrived)[1][:160]
    return {"commit": commit, "arrived": arrived, "before": parent, "via": via, "subject": subject,
            "blamed_lines": counts[commit], "of_lines": sum(counts.values()), "files": blamed_files,
            "basis": "derived", "method": "git blame of the lines the fix removes, at the fix's parent"}


def version_window(repo: Repo, pr, release_tags, scenarios, perspective: str = "after_merge", cutoff: str | None = None,
                   diagnostics: list | None = None, tag_index=None) -> list[VersionRef]:
    """The versions an investigation runs, each resolved to an immutable commit SHA, with why it is there:
    versions the reports name as bad or good (``v``-prefixed tags included), operator-supplied tags or SHAs, the
    PR's merge commit and its first parent, up to two commit SHAs the reports cite, the releases around the fix
    (the last release without it, the first with it, and the newest release of that series) and the suspected
    introducing change with the commit before it. Anything that cannot be resolved is reported in ``diagnostics``,
    never skipped silently. Under ``at_merge``, derived releases dated after the cutoff are left out."""
    from .version_text import TAG_FORM, TagIndex, vkey
    all_tags = tag_index if tag_index is not None else TagIndex(_git(repo, "tag", "--list")[1].splitlines())
    if _git(repo, "rev-parse", "--is-shallow-repository")[1] == "true":
        _diag(diagnostics, "shallow_clone", "the local clone is shallow: ancestry and blame may be incomplete, so results "
              "that depend on them are provisional; fetch the full history to make them definitive")
    fix = pre = None
    if not getattr(pr, "merge_sha", None):
        _diag(diagnostics, "unmerged_pr", "the PR has no merge commit: versions with and without the fix cannot be "
              "determined, so the window has no pre-fix/fix pair and results are provisional")
    else:
        try:
            fix = repo.resolve(pr.merge_sha)
        except GitError:
            _diag(diagnostics, "missing_commit", f"the merge commit {pr.merge_sha[:12]} is not in the local clone; fetch "
                  "the repository to include the fix", ref=pr.merge_sha)
    if fix:
        code, parent = _git(repo, "rev-parse", f"{fix}^1")
        try:
            pre = repo.resolve(parent if code == 0 and parent else pr.base_sha)
        except GitError:
            _diag(diagnostics, "missing_commit", "the commit before the fix is not in the local clone", ref=pr.base_sha)
    refs: dict[str, VersionRef] = {}
    order: list[str] = []

    def add(label, ref, sha, kind, role, basis, normalised=None):
        if label in refs:
            if role not in refs[label].role:
                refs[label] = refs[label].model_copy(update={"role": refs[label].role + "; " + role})
            return
        refs[label] = VersionRef(label=label, ref=ref, sha=sha, kind=kind, date=commit_date(repo, sha),
                                 contains_fix=True if sha == fix else _contains(repo, fix, sha, diagnostics),
                                 role=role, basis=basis, normalised=normalised)
        order.append(label)

    def add_tag(tag, role, basis):
        try:
            sha = resolve_ref(repo, tag)
        except GitError as exc:
            _diag(diagnostics, "missing_tag", f"{tag} is not a tag in the local clone ({exc}); it is not in the window",
                  ref=tag, wanted_for=role)
            return
        number = TagIndex.number(tag)
        add(tag, f"refs/tags/{tag}", sha, "release", role, basis, number if number != tag else None)

    if pre:
        add("pre-fix", pre, pre, "pre_fix", "the PR's merge commit's first parent (just before the fix)", "derived")
    if fix:
        add("fix", fix, fix, "fix", "the PR's merge commit", "derived")
    for sc in scenarios:
        for side in ("bad", "good"):
            for v in sc.extraction.get(f"{side}_versions", []):
                if TAG_FORM.match(v):
                    add_tag(v, f"reported {side} ({sc.id})", "reported")
    for t in release_tags:
        if re.match(r"^[0-9a-f]{7,40}$", t) and t not in all_tags:
            try:
                sha = repo.resolve(t)
            except GitError:
                _diag(diagnostics, "missing_commit", f"supplied commit {t} is not in the local clone", ref=t)
                continue
            add(f"commit-{sha[:8]}", sha, sha, "development", "supplied by the operator", "supplied")
        else:
            add_tag(t, "supplied by the operator", "supplied")
    cited: list[str] = []
    for sc in scenarios:
        cited += [x for x in sc.extraction.get("reported_shas", []) if x not in cited]
    for sha in cited[:2]:
        try:
            full = repo.resolve(sha)
        except GitError:
            _diag(diagnostics, "missing_commit", f"a report cites {sha[:12]}, which is not in the local clone", ref=sha)
            continue
        add(f"reported-{full[:8]}", full, full, "reported", "a commit a report cites", "reported")
    limit = cutoff if perspective == "at_merge" else None

    def visible(sha: str) -> bool:
        return limit is None or _utc_le(commit_date(repo, sha), limit)

    regression = any(sc.extraction.get("good_versions") for sc in scenarios)
    if fix and pre and regression:
        intro = introducing_change(repo, pre, list(getattr(pr, "files", []) or []), diagnostics)
        if intro and intro["arrived"] not in (fix, pre) and len(order) + 2 <= MAX_WINDOW:  # the pair, or neither
            why = (f"suspected introducing change ({intro['via']}: {intro['subject']}); git blame of "
                   f"{intro['blamed_lines']} of {intro['of_lines']} lines the fix removes")
            add("introducing-change", intro["arrived"], intro["arrived"], "development", why, "derived")
            add("before-introducing-change", intro["before"], intro["before"], "development",
                "the first parent of the suspected introducing change", "derived")
    if fix:
        releases = sorted((t for t in all_tags if re.match(r"^v?\d+\.\d+(?:\.\d+)?$", t)), key=vkey)
        resolved = {}
        for t in releases:
            try:
                resolved[t] = resolve_ref(repo, t)
            except GitError:
                continue
        with_fix = [t for t in releases if t in resolved and visible(resolved[t]) and _contains(repo, fix, resolved[t], None)]
        if with_fix:
            first = with_fix[0]
            add_tag(first, "the first release containing the fix", "derived")
            series = [t for t in with_fix if vkey(t)[:2] == vkey(first)[:2]]
            if series and series[-1] != first:
                add_tag(series[-1], "the newest release in the series of the first release with the fix", "derived")
        merged = getattr(pr, "merged_at", None) or ""
        without = [t for t in releases if t in resolved and (not with_fix or vkey(t) < vkey(with_fix[0]))
                   and _contains(repo, fix, resolved[t], None) is False and _utc_le(commit_date(repo, resolved[t]), merged)]
        if without:
            add_tag(without[-1], "the last release before the fix", "derived")
    keep = order[:MAX_WINDOW]
    for label in order[MAX_WINDOW:]:
        _diag(diagnostics, "window_limit", f"{label} was left out: the window is capped at {MAX_WINDOW} versions",
              ref=refs[label].sha, wanted_for=refs[label].role)
    return sorted((refs[k] for k in keep), key=lambda v: (v.date, v.label))


def _utc_le(a: str, b: str) -> bool:
    if not a or not b:
        return bool(a) and not b
    def p(x):
        return datetime.fromisoformat(x.replace("Z", "+00:00")).astimezone(timezone.utc)
    return p(a) <= p(b)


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
