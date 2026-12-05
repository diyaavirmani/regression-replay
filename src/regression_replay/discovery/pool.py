"""Build the candidate pool from the real diff between two revisions.

Pool policy (identical for every case and every ranking strategy):
1. every test in a test file the diff added or modified, and
2. every test in a test file that references a production symbol the diff changed.
Tests are taken from the candidate revision, because a regression test usually lands with
the fix. Whether each test exists unchanged on the baseline is recorded, so the plan can
show which ones need a test-only overlay.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath

from ..gitrepo import Repo
from ..models import Candidate, CandidatePool, digest
from ..profile import Profile
from . import java as jv


def _under(path: str, roots: list[str]) -> bool:
    return any(path == r or path.startswith(r.rstrip("/") + "/") for r in roots)


def changed_production_symbols(repo: Repo, profile: Profile, base: str, head: str) -> tuple[list[str], list[str]]:
    """Changed production files and the symbols (class or module/function names) they define."""
    files, symbols = [], []
    for _status, path in repo.changed_files(base, head):
        if not _under(path, profile.adapter.source_roots):
            continue
        files.append(path)
        stem = PurePosixPath(path).stem
        if path.endswith(".java"):
            symbols.append(stem)
        elif path.endswith(".py"):
            if stem != "__init__":
                symbols.append(stem)
            diff = repo.diff(base, head, [path])
            symbols.extend(re.findall(r"^@@[^@]*@@\s*(?:async\s+)?def\s+(\w+)", diff, re.MULTILINE))
            symbols.extend(re.findall(r"^[+-]\s*(?:async\s+)?def\s+(\w+)", diff, re.MULTILINE))
    seen, unique = set(), []
    for s in symbols:
        if s not in seen and not s.startswith("_"):
            seen.add(s)
            unique.append(s)
    return files, unique


def discover_java(repo: Repo, profile: Profile, base: str, head: str) -> CandidatePool:
    changed = repo.changed_files(base, head)
    changed_tests = [p for s, p in changed if p.endswith(".java") and _under(p, profile.adapter.test_roots) and s != "D"]
    _, symbols = changed_production_symbols(repo, profile, base, head)
    notes = [f"changed production symbols: {', '.join(symbols) or 'none'}",
             f"changed test files: {len(changed_tests)}"]
    files = []
    for root in profile.adapter.test_roots:
        for path in repo.list_files(head, root):
            if not path.endswith(".java"):
                continue
            source = repo.show(head, path) or ""
            uses = [s for s in symbols if re.search(r"\b" + re.escape(s) + r"\b", source)]
            if path in changed_tests or uses:
                files.append((path, source, uses))
    candidates: list[Candidate] = []
    order = 0
    diff_rank = {p: i for i, p in enumerate(changed_tests)}
    files.sort(key=lambda f: (diff_rank.get(f[0], len(diff_rank)), f[0]))
    for path, source, uses in files:
        name = PurePosixPath(path).stem
        try:
            parsed = jv.parse_test_class(source, name)
        except ValueError as exc:
            notes.append(f"{path}: {exc}")
            continue
        notes.extend(f"{path}: {n}" for n in parsed.notes)
        if not parsed.tests():
            continue
        base_source = repo.show(base, path)
        base_methods = {}
        if base_source:
            try:
                base_methods = {m.name: m.body for m in jv.parse_test_class(base_source, name).tests()}
            except ValueError:
                base_methods = {}
        setup = " ".join(jv.compact(s.body, 300) for s in parsed.setup)
        header = jv.comments_near(source, parsed.setup[0].start_line, 6) if parsed.setup else ""
        for method in parsed.tests():
            if method.name not in base_methods:
                change = "added"
            elif " ".join(base_methods[method.name].split()) != " ".join(method.body.split()):
                change = "modified"
            else:
                change = "unchanged"
            diff_order = None
            if change != "unchanged" and path in changed_tests:
                diff_order = order
                order += 1
            constants = [f"{k}={v}" for k, v in parsed.constants.items() if re.search(r"\b" + k + r"\b", method.body)]
            context_bits = [jv.comments_near(source, method.start_line), header, " ".join(constants), setup]
            context = " ".join(b for b in context_bits if b).strip()
            body_symbols = [s for s in symbols if re.search(r"\b" + re.escape(s) + r"\b", method.body)] or uses
            selector = f"{parsed.qualified}.{method.name}"
            candidates.append(Candidate(
                id=f"junit:{selector}", selector=selector, framework="junit5", path=path,
                container=parsed.qualified, name=method.name, change=change,
                exists_in_baseline=method.name in base_methods, diff_order=diff_order,
                assertions=jv.assertions(method.body), context=context[:700], symbols=body_symbols,
                source_sha256=digest(source)))
    ids = [c.id for c in candidates]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate candidate IDs (overloaded test methods are not supported)")
    return CandidatePool(repository=profile.repository.name, baseline=base, candidate=head,
                         candidates=candidates, discovery_notes=notes)
