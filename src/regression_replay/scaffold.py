"""Draft a repository profile from committed files, and check a profile statically.

``draft`` reads ``pyproject.toml`` and the file tree at one revision with Git. No repository code runs (no setup.py,
no conftest.py, no imports) and nothing is installed or downloaded. It fills only what those files prove: the
package and its layout, the test folders, the build backend, and the pins Regression Replay's own profiles already use
for that backend. Everything else is left as an explicit TODO for the person, and ``check`` reports it.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

from .gitrepo import Repo
from .readiness import Check

# CPython 3.12 (Debian slim), pinned by digest; the image the shipped Python profiles use.
IMAGE = "python@sha256:cb33f7f771ecec2ef1225cf39b159591a040391bd73e4c01f00fdfc4c47611d2"
# Versions the shipped profiles already pin and have prepared and run with; anything else is the person's to pin.
KNOWN_PINS = {"pytest": "pytest==9.2.0", "hatchling": "hatchling==1.33.0", "hatch-vcs": "hatch-vcs==0.5.0",
              "flit-core": "flit_core==3.12.0", "setuptools": "setuptools==80.9.0"}
SCM_VERSIONED = {"setuptools-scm", "hatch-vcs"}
EXACT_PIN = re.compile(r"[A-Za-z0-9_.-]+(\[[\w,]+\])?==[\w.]+")
TEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$")


def canonical(requirement: str) -> str:
    """PEP 503 name of a requirement string ("flit_core >=3.2,<4" -> "flit-core")."""
    name = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement or "")
    return re.sub(r"[-_.]+", "-", name.group(1)).lower() if name else ""


def _commit(repo: Repo, revision: str) -> str:
    """The full SHA a revision names now. Unlike approvals, a draft may start from HEAD or a tag: it records the SHA it
    read, and nothing is approved or run from it."""
    sha = str(repo._git("rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}")).strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError(f"{revision!r} does not name a commit in {repo.path}")
    return sha


def _pyproject(repo: Repo, revision: str) -> dict:
    text = repo.show(revision, "pyproject.toml")
    if text is None:
        return {}
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return {}


def _build_requires(data: dict) -> list[str]:
    build = data.get("build-system")
    if not isinstance(build, dict):  # no [build-system]: pip falls back to setuptools
        return ["setuptools"]
    return [r for r in build.get("requires", []) if isinstance(r, str)]


def _layout(files: list[str], dist: str) -> tuple[list[str], str]:
    """Source roots and the import name, from where the package's __init__.py (or module file) is committed."""
    wanted = re.sub(r"[-.]+", "_", dist).lower()
    src_pkgs = sorted({f.split("/")[1] for f in files if re.fullmatch(r"src/[^/]+/__init__\.py", f)})
    if src_pkgs:
        return ["src"], next((p for p in src_pkgs if p.lower() == wanted), src_pkgs[0])
    flat = sorted({f.split("/")[0] for f in files if re.fullmatch(r"[^/]+/__init__\.py", f)} - {"tests", "test", "docs"})
    if any(p.lower() == wanted for p in flat):
        return ["."], next(p for p in flat if p.lower() == wanted)
    if f"{wanted}.py" in {f.lower() for f in files if "/" not in f}:
        return ["."], next(f[:-3] for f in files if "/" not in f and f.lower() == f"{wanted}.py")
    return ["."], flat[0] if flat else wanted


def _test_roots(files: list[str]) -> list[str]:
    roots = [r for r in ("tests", "test", "testing") if any(f.startswith(r + "/") and TEST_FILE.search(f) for f in files)]
    if roots:
        return roots
    nested = sorted({f.rsplit("/", 1)[0] for f in files if TEST_FILE.search(f) and "/" in f})
    return nested[:1] or ["tests"]


def _test_dependencies(repo: Repo, revision: str, data: dict, files: list[str]) -> list[str]:
    deps: list[str] = []
    groups = [((data.get("project") or {}).get("optional-dependencies") or {}), (data.get("dependency-groups") or {})]
    for table in groups:
        for key, values in table.items():
            if re.fullmatch(r"(?i)tests?|testing|dev", key) and isinstance(values, list):
                deps += [v for v in values if isinstance(v, str)]
    for f in files:
        if re.fullmatch(r"(?i)(requirements[^/]*/)?(requirements[-_])?tests?[^/]*\.(txt|in)|tests?/requirements[^/]*\.txt", f):
            for line in (repo.show(revision, f) or "").splitlines():
                line = line.split("#", 1)[0].strip()
                if line and not line.startswith("-"):
                    deps.append(line)
    seen, out = set(), []
    for dep in deps:
        name = canonical(dep)
        if name and name != "pytest" and name not in seen:
            seen.add(name)
            out.append(dep)
    return out


def draft(repo_path: Path, name: str, revision: str = "HEAD") -> str:
    """The text of a draft profile.toml for ``name`` ("owner/repo") from the clone at ``revision``."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", name):
        raise ValueError("--name must be owner/repository as on GitHub")
    repo = Repo(repo_path)
    rev = _commit(repo, revision)
    files = repo.list_files(rev, ".")
    data = _pyproject(repo, rev)
    project = data.get("project") if isinstance(data.get("project"), dict) else {}
    dist = project.get("name") or name.split("/")[1]
    source_roots, package = _layout(files, dist)
    test_roots = _test_roots(files)
    requires = _build_requires(data)
    pins, todo = [KNOWN_PINS["pytest"]], []
    for req in requires:
        key = canonical(req)
        if key in KNOWN_PINS and KNOWN_PINS[key] not in pins:
            pins.append(KNOWN_PINS[key])
        elif key not in KNOWN_PINS and key != "wheel":
            todo.append(f"pin the build requirement {req!r} (name==version) in python_requirements")
    test_deps = _test_dependencies(repo, rev, data, files)
    build_env = ({"SETUPTOOLS_SCM_PRETEND_VERSION": "0.0.0+regression.replay"}
                 if {canonical(r) for r in requires} & SCM_VERSIONED else {})
    slug = re.sub(r"[^a-z0-9-]+", "-", name.split("/")[1].lower()).strip("-")
    s = json.dumps
    lines = [
        f"# Repository profile: how to build and test {name} in isolation.",
        f"# Drafted by `rr profile init` from {rev}",
        "# using pyproject.toml and the file tree only; no repository code ran. Review every line, resolve the TODO",
        "# lines, then run `rr profile check` and `rr doctor --profile`. It contains no case answers: no selectors,",
        "# expected outcomes or issue mappings.",
        "",
        "repeats = 2",
        "",
        "[repository]",
        f"name = {s(name)}",
        f"url = {s('https://github.com/' + name)}",
        "",
        "[adapter]",
        'kind = "pytest"',
        f"source_roots = {s(source_roots)}",
        f"test_roots = {s(test_roots)}",
        f"production_markers = {s([package])}",
        f"package = {s(package)}",
        "",
        "[runtime]",
        "# CPython 3.12 (Debian slim), pinned by digest" + (f"; the project declares requires-python "
                                                           f"{project['requires-python']!r}" if project.get("requires-python") else "") + ".",
        f"image = {s(IMAGE)}",
        f"cache_volume = {s('rr-pyenv-' + slug)}",
    ]
    for item in todo:
        lines.append(f"# TODO {item}")
    if test_deps:
        lines.append("# TODO the project declares these test dependencies; add the ones its tests import, each pinned")
        lines.append("# to one version that fits your revision range: " + ", ".join(test_deps))
    lines.append(f"python_requirements = {s(pins)}")
    if build_env:
        lines.append("build_env = { " + ", ".join(f"{k} = {s(v)}" for k, v in build_env.items()) + " }")
    lines += ["", "[limits]", "cpus = 2.0", "memory_mb = 2048", "pids = 1024", "timeout_s = 600",
              "prepare_timeout_s = 900", ""]
    return "\n".join(lines)


def check(path: Path, repo_path: Path | None = None, revision: str = "HEAD") -> list[Check]:
    """Static checks of a profile file, and of its fit to a clone at ``revision`` when one is given."""
    from .profile import load_profile
    checks: list[Check] = []
    try:
        profile = load_profile(path)
    except (ValueError, OSError, tomllib.TOMLDecodeError) as exc:
        message = " ".join(str(exc).split())[:600]
        return [Check("profile loads", "fail", message,
                      "fix the field the message names; images must be pinned by digest (name@sha256:<64 hex>)")]
    checks.append(Check("profile loads", "ok", f"{profile.repository.name}, adapter {profile.adapter.kind}"))
    text = path.read_text(encoding="utf-8")
    todos: list[str] = []
    continuing = False
    for line in text.splitlines():  # a TODO comment and the comment lines that continue it
        stripped = line.strip()
        if stripped.startswith("# TODO"):
            todos.append(stripped[2:].strip())
            continuing = True
        elif continuing and stripped.startswith("#"):
            todos[-1] += " " + stripped.lstrip("# ").strip()
        else:
            continuing = False
    checks.append(Check("open TODO lines", "warn" if todos else "ok", "; ".join(todos)[:400] or "none",
                        "resolve each TODO line, then remove it" if todos else ""))
    if profile.adapter.kind == "pytest":
        loose = [r for r in profile.runtime.python_requirements if not EXACT_PIN.fullmatch(r)]
        checks.append(Check("exact pins", "fail" if loose or not profile.runtime.python_requirements else "ok",
                            ("python_requirements must be exact pins (name==version): " + ", ".join(loose)) if loose
                            else ("no python_requirements" if not profile.runtime.python_requirements else
                                  f"{len(profile.runtime.python_requirements)} exact pins"),
                            "pin each requirement to one version, for example pytest==9.2.0"
                            if loose or not profile.runtime.python_requirements else ""))
    if repo_path is None:
        return checks
    repo = Repo(repo_path)
    rev = _commit(repo, revision)
    files = repo.list_files(rev, ".")

    def exists(root: str) -> bool:
        return root in (".", "") or any(f.startswith(root.rstrip("/") + "/") for f in files)

    missing = [r for r in profile.adapter.source_roots if not exists(r)]
    checks.append(Check("source roots", "fail" if missing else "ok",
                        f"{', '.join(missing)} not found at {rev[:12]}" if missing else ", ".join(profile.adapter.source_roots),
                        "set adapter.source_roots to the folder that holds the package (src or .)" if missing else ""))
    bad_tests = [r for r in profile.adapter.test_roots if not any(f.startswith(r.rstrip("/") + "/") and TEST_FILE.search(f)
                                                                 for f in files)]
    checks.append(Check("test roots", "fail" if bad_tests else "ok",
                        f"no test_*.py files under {', '.join(bad_tests)} at {rev[:12]}" if bad_tests
                        else ", ".join(profile.adapter.test_roots),
                        "set adapter.test_roots to the folders that hold the tests" if bad_tests else ""))
    if profile.adapter.kind == "pytest" and profile.adapter.package:
        pkg = profile.adapter.package.replace(".", "/")
        found = any(f == f"{root.strip('./') + '/' if root.strip('./') else ''}{pkg}{suffix}"
                    for root in profile.adapter.source_roots for f in files for suffix in ("/__init__.py", ".py"))
        checks.append(Check("package", "ok" if found else "fail",
                            f"{profile.adapter.package} under {', '.join(profile.adapter.source_roots)}" if found else
                            f"{profile.adapter.package} is not under {', '.join(profile.adapter.source_roots)} at {rev[:12]}",
                            "" if found else "set adapter.package to the import name and source_roots to its folder"))
        have = {canonical(r) for r in profile.runtime.python_requirements}
        needed = [r for r in _build_requires(_pyproject(repo, rev)) if canonical(r) not in have | {"wheel"}]
        checks.append(Check("build backend", "fail" if needed else "ok",
                            ("pyproject.toml [build-system] requires " + ", ".join(needed) +
                             ", which python_requirements does not pin") if needed else "every build requirement is pinned",
                            "add each one to runtime.python_requirements as name==version (installs offline per revision "
                            "with --no-build-isolation)" if needed else ""))
    return checks
