"""pytest discovery: real collection in the sandbox, enriched with static context from ``ast``.

Pool policy (same idea as the Java adapter, at function level because pytest modules are
large and parametrized): every collected case whose test function the diff added or
modified, or whose body references a production symbol the diff changed.
"""
from __future__ import annotations

import ast
import shutil
from pathlib import Path, PurePosixPath

from ..adapters import pytest_adapter
from ..gitrepo import Repo, write_into
from ..models import Candidate, CandidatePool, digest
from ..profile import Profile
from ..sandbox import Docker
from .pool import _under, changed_production_symbols


class PyFunction:
    def __init__(self, node: ast.FunctionDef, source: str):
        self.name = node.name
        self.source = ast.get_source_segment(source, node) or ""
        decorators = "\n".join(ast.get_source_segment(source, d) or "" for d in node.decorator_list)
        self.full = decorators + "\n" + self.source
        self.params: list[str] = []
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call) and getattr(dec.func, "attr", "") == "parametrize" and len(dec.args) >= 2:
                values = dec.args[1]
                if isinstance(values, (ast.List, ast.Tuple)):
                    self.params = [" ".join((ast.get_source_segment(source, v) or "").split()) for v in values.elts]
        self.asserts = []
        names = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Assert):
                self.asserts.append(" ".join(ast.unparse(sub).split())[:220])
            elif isinstance(sub, ast.With) and "raises" in ast.unparse(sub.items[0].context_expr):
                self.asserts.append(" ".join(ast.unparse(sub.items[0].context_expr).split())[:220])
            if isinstance(sub, ast.Attribute):
                names.add(sub.attr)
            elif isinstance(sub, ast.Name):
                names.add(sub.id)
        self.names = names
        self.fixtures = [a.arg for a in node.args.args]


def parse_module(source: str) -> dict[str, PyFunction]:
    tree = ast.parse(source)
    return {n.name: PyFunction(n, source) for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test")}


def collect(repo: Repo, profile: Profile, head: str, files: list[str], docker: Docker, work: Path) -> list[str]:
    """Collect node IDs inside a disposable, network-less container."""
    snapshot = work / "work"
    if work.exists():
        shutil.rmtree(work)
    try:
        repo.export(head, snapshot)
        for target, source in pytest_adapter.driver_files().items():
            write_into(snapshot, target, Path(source).read_bytes())
        result = docker.run(pytest_adapter.collect_spec(profile, files), snapshot, work / "out")
    finally:
        shutil.rmtree(snapshot, ignore_errors=True)
    export = result.exported.get(pytest_adapter.RESULTS)
    listing = Path(export) / ".rr-out" / "collected.txt" if export else None
    if not listing or not listing.exists():
        candidates = list(Path(export).rglob("collected.txt")) if export else []
        listing = candidates[0] if candidates else None
    if result.exit_code != 0 or listing is None:
        raise RuntimeError(f"pytest collection failed (exit {result.exit_code}); see {work / 'out'}")
    return [line.strip() for line in listing.read_text().splitlines() if "::" in line]


def discover_python(repo: Repo, profile: Profile, base: str, head: str, docker: Docker, work: Path) -> CandidatePool:
    changed = repo.changed_files(base, head)
    changed_tests = [p for s, p in changed if p.endswith(".py") and _under(p, profile.adapter.test_roots) and s != "D"
                     and PurePosixPath(p).name.startswith("test")]
    _, symbols = changed_production_symbols(repo, profile, base, head)
    notes = [f"changed production symbols: {', '.join(symbols) or 'none'}", f"changed test files: {len(changed_tests)}"]
    selected: dict[str, tuple[dict[str, PyFunction], dict[str, PyFunction], list[str]]] = {}
    for root in profile.adapter.test_roots:
        for path in repo.list_files(head, root):
            if not (path.endswith(".py") and PurePosixPath(path).name.startswith("test")):
                continue
            source = repo.show(head, path) or ""
            try:
                functions = parse_module(source)
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                notes.append(f"{path}: not parseable")
                continue
            old_source = repo.show(base, path)
            try:
                old = parse_module(old_source) if old_source else {}
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                # an old version that does not parse (for example Python 2 syntax) counts as "every test changed"
                notes.append(f"{path}: the baseline version is not parseable; treating its tests as new")
                old = {}
            keep = []
            for name, fn in functions.items():
                modified = name not in old or old[name].full != fn.full
                uses = [s for s in symbols if s in fn.names]
                if (path in changed_tests and modified) or uses:
                    keep.append(name)
            if keep:
                selected[path] = (functions, old, keep)
    if not selected:
        return CandidatePool(repository=profile.repository.name, baseline=base, candidate=head, candidates=[],
                             discovery_notes=notes + ["no test references the changed code"])
    node_ids = collect(repo, profile, head, sorted(selected), docker, work)
    notes.append(f"collected {len(node_ids)} node IDs from {len(selected)} file(s) in the sandbox")
    candidates: list[Candidate] = []
    order = 0
    diff_rank = {p: i for i, p in enumerate(changed_tests)}
    for path in sorted(selected, key=lambda p: (diff_rank.get(p, len(diff_rank)), p)):
        functions, old, keep = selected[path]
        source_sha = digest(repo.show(head, path) or "")
        module = PurePosixPath(path).with_suffix("").as_posix().replace("/", ".")
        for name in keep:
            fn = functions[name]
            ids = [n for n in node_ids if n.split("::")[0] == path and n.split("::")[1].split("[")[0] == name]
            old_params = set(old[name].params) if name in old else set()
            if fn.params and len(ids) != len(fn.params):
                notes.append(f"{path}::{name}: {len(ids)} collected cases for {len(fn.params)} parameters; "
                             "parameter mapping withheld")
            for index, node in enumerate(ids):
                param_id = node.split("[", 1)[1][:-1] if "[" in node else None
                param_src = fn.params[index] if fn.params and len(ids) == len(fn.params) else None
                if name not in old:
                    change = "added"
                elif param_src is not None and param_src not in old_params:
                    change = "added"
                elif old[name].full != fn.full and param_src is None:
                    change = "modified"
                else:
                    change = "unchanged"
                diff_order = None
                if change != "unchanged" and path in changed_tests:
                    diff_order, order = order, order + 1
                exists = name in old and (param_src is None or param_src in old_params)
                candidates.append(Candidate(
                    id=f"pytest:{node}", selector=node, framework="pytest", path=path, container=module, name=name,
                    parameter=param_id, change=change,
                    exists_in_baseline=exists, diff_order=diff_order, assertions=fn.asserts[:6],
                    context=" ".join(x for x in [f"case values: {param_src}" if param_src else "",
                                                 ("fixtures: " + ", ".join(fn.fixtures)) if fn.fixtures else ""] if x),
                    symbols=[s for s in symbols if s in fn.names], source_sha256=source_sha))
    return CandidatePool(repository=profile.repository.name, baseline=base, candidate=head,
                         candidates=candidates, discovery_notes=notes)
