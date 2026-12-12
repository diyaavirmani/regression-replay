"""pytest discovery: real collection in the sandbox, enriched with static context from ``ast``.

Pool policy (same idea as the Java adapter, at function level because pytest modules are
large and parametrized): every collected case whose test function the diff added or
modified, or whose body references a production symbol the diff changed.
"""
from __future__ import annotations

import ast
import re
import shutil
from collections.abc import Callable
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


def _is_test_class(node: ast.ClassDef) -> bool:
    """pytest's default rule: a ``Test*`` class without ``__init__`` (pytest skips classes that define one)."""
    return node.name.startswith("Test") and not any(
        isinstance(n, ast.FunctionDef) and n.name == "__init__" for n in node.body)


def _class_tests(cls: ast.ClassDef, classes: dict[str, ast.ClassDef], source: str, prefix: str,
                 seen: frozenset[str]) -> dict[str, PyFunction]:
    found: dict[str, PyFunction] = {}
    # test methods inherited from base classes defined in the same module (a subclass method overrides them)
    for base in cls.bases:
        if isinstance(base, ast.Name) and base.id in classes and base.id not in seen:
            inherited = _class_tests(classes[base.id], classes, source, prefix, seen | {base.id})
            found.update({k: v for k, v in inherited.items() if k.count("::") == prefix.count("::") + 1})
    for node in cls.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
            found[f"{prefix}::{node.name}"] = PyFunction(node, source)
        elif isinstance(node, ast.ClassDef) and _is_test_class(node):
            found.update(_class_tests(node, classes, source, f"{prefix}::{node.name}", seen))
    return found


def parse_module(source: str) -> dict[str, PyFunction]:
    """Test functions keyed by their pytest qualified name inside the module: ``test_f`` for a module-level function,
    ``TestA::test_m`` for a method and ``TestA::TestB::test_m`` for a nested class. Methods inherited from a base class
    defined in the same module are listed under the subclass, as pytest collects them. Bases imported from elsewhere
    cannot be read statically; their tests show up in collection but not here (see ``discover_python``)."""
    tree = ast.parse(source)
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    found: dict[str, PyFunction] = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
            found[node.name] = PyFunction(node, source)
        elif isinstance(node, ast.ClassDef) and _is_test_class(node):
            found.update(_class_tests(node, classes, source, node.name, frozenset({node.name})))
    return found


def qualified_tests(path: str, functions: dict[str, PyFunction]) -> dict[str, PyFunction]:
    """Map each statically parsed test to the node ID pytest gives it (without parameters)."""
    return {f"{path}::{qualname}": fn for qualname, fn in functions.items()}


def junit_identity(node_id: str) -> tuple[str, str]:
    """(classname, name) as pytest writes them into JUnit XML for a node ID collected from the repository root:
    ``tests/test_x.py::TestA::test_m[1]`` -> (``tests.test_x.TestA``, ``test_m[1]``)."""
    path, *parts = node_id.split("::")
    module = PurePosixPath(path).with_suffix("").as_posix().replace("/", ".")
    return ".".join([module, *parts[:-1]]), parts[-1]


# Anything that lets pytest generate, rename or filter test IDs at collection time. When none of it is present, the
# node IDs follow from the source alone and nothing from the repository has to run.
_DYNAMIC_FILE = re.compile(r"parametrize|pytest_generate_tests|\bparams\s*=|__test__")
_DYNAMIC_CONFTEST = re.compile(r"pytest_generate_tests|\bparams\s*=|pytest_collect|pytest_pycollect|"
                               r"pytest_itemcollected|collect_ignore|__test__")
_COLLECTION_RULES = re.compile(r"^\s*python_(files|classes|functions)\s*=", re.M)


def collection_reasons(repo: Repo, profile: Profile, head: str, files: dict[str, str]) -> dict[str, str]:
    """Why each selected file needs pytest's own collection (empty when static node IDs are exact)."""
    shared = None
    for config in ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini"):
        if _COLLECTION_RULES.search(repo.show(head, config) or ""):
            shared = f"{config} changes pytest's naming rules"
            break
    if shared is None:
        conftests = ["conftest.py"] + sorted({p for root in profile.adapter.test_roots for p in repo.list_files(head, root)
                                              if PurePosixPath(p).name == "conftest.py"})
        for conftest in conftests:
            if _DYNAMIC_CONFTEST.search(repo.show(head, conftest) or ""):
                shared = f"{conftest} can generate or filter tests"
                break
    reasons = {}
    for path, source in files.items():
        if shared:
            reasons[path] = shared
        elif _DYNAMIC_FILE.search(source):
            reasons[path] = "parametrized or generated tests"
    return reasons


def collection_scope(repo: Repo, profile: Profile, head: str, files: list[str]) -> dict:
    """Everything a person approves before pytest imports repository code to list test IDs."""
    spec = pytest_adapter.collect_spec(profile, files)
    return {"operation": "collect_tests", "repository": profile.repository.name, "revision": head,
            "files": [[f, digest(repo.show_bytes(head, f) or b"")] for f in files], "image": spec.image,
            "network": spec.network, "command": list(spec.command), "profile_fingerprint": profile.fingerprint()}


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
    return [line.strip() for line in listing.read_text(encoding="utf-8").splitlines() if "::" in line]


def discover_python(repo: Repo, profile: Profile, base: str, head: str, docker: Docker | None, work: Path,
                    collection: Callable[[dict], bool] | None = None) -> CandidatePool:
    """Candidates from changed or affected tests. Node IDs are read statically when that is exact; files whose IDs
    depend on collection-time code are collected with pytest only if ``collection(scope)`` approves the previewed
    scope (the default approves nothing), otherwise their tests are withheld with the preview in the notes."""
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
    reasons = collection_reasons(repo, profile, head, {p: repo.show(head, p) or "" for p in selected})
    dynamic = sorted(reasons)
    static = sorted(p for p in selected if p not in reasons)
    node_ids = [f"{p}::{name}" for p in static for name in selected[p][2]]
    if static:
        notes.append(f"static node IDs for {len(static)} file(s): read from source; no repository code ran")
    withheld: set[str] = set()
    if dynamic:
        scope = collection_scope(repo, profile, head, dynamic)
        if collection is not None and collection(scope):
            collected = collect(repo, profile, head, dynamic, docker, work)
            node_ids += collected
            notes.append(f"collected {len(collected)} node IDs from {len(dynamic)} file(s) with pytest --collect-only "
                         "in a network-less sandbox (approved)")
            known = {node for path in dynamic for node in qualified_tests(path, selected[path][0])}
            unmapped = [n for n in collected if n.split("[", 1)[0] not in known]
            if unmapped:
                notes.append(f"{len(unmapped)} collected node ID(s) have no statically readable source (for example a "
                             f"test inherited from an imported base class) and are not candidates: "
                             f"{', '.join(unmapped[:3])}")
        else:
            withheld = set(dynamic)
            why = "; ".join(sorted({f"{r} ({p})" for p, r in reasons.items()}))[:400]
            notes.append(f"dynamic collection not approved: {len(dynamic)} file(s) need pytest --collect-only, which "
                         f"imports conftest.py and the test modules ({why}). Their tests are not candidates. Preview: "
                         f"image {scope['image']}, network none, revision {head}, files {', '.join(dynamic[:5])}; "
                         f"scope digest {digest(scope)}. Approve with --allow-collection <first 12+ characters of the "
                         "digest> --by <name>")
    candidates: list[Candidate] = []
    order = 0
    diff_rank = {p: i for i, p in enumerate(changed_tests)}
    for path in sorted(selected, key=lambda p: (diff_rank.get(p, len(diff_rank)), p)):
        if path in withheld:
            continue
        functions, old, keep = selected[path]
        source_sha = digest(repo.show(head, path) or "")
        for name in keep:
            fn = functions[name]
            ids = [n for n in node_ids if n.split("[", 1)[0] == f"{path}::{name}"]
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
                container, case = junit_identity(node)
                candidates.append(Candidate(
                    id=f"pytest:{node}", selector=node, framework="pytest", path=path, container=container,
                    name=case.split("[", 1)[0],
                    parameter=param_id, change=change,
                    exists_in_baseline=exists, diff_order=diff_order, assertions=fn.asserts[:6],
                    context=" ".join(x for x in [f"case values: {param_src}" if param_src else "",
                                                 ("fixtures: " + ", ".join(fn.fixtures)) if fn.fixtures else ""] if x),
                    symbols=[s for s in symbols if s in fn.names], source_sha256=source_sha))
    return CandidatePool(repository=profile.repository.name, baseline=base, candidate=head,
                         candidates=candidates, discovery_notes=notes)
