"""pytest adapter: exact node IDs, per-revision package installation, import-origin proof."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..profile import Profile
from ..sandbox import ContainerSpec, Limits

ASSETS = Path(__file__).parent / "assets"
RESULTS = "/work/.rr-out"
VENV = "/cache/venv"
WHEELS = "/work/.rr/wheels"
CA_BUNDLE = "/work/.rr/ca-bundle.pem"
# file.py::test_f, file.py::TestA::test_m or file.py::TestA::TestB::test_m, with an optional [parameter id]
NODE_ID = re.compile(r"[\w./-]+\.py(?:::[A-Za-z_]\w*)+(?:\[[^\]\n\x00]{1,200}\])?")
PACKAGE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")


def validate_selector(selector: str) -> str:
    if not NODE_ID.fullmatch(selector) or ".." in selector.split("::")[0].split("/") or selector.startswith("-"):
        raise ValueError(f"not an exact pytest node ID: {selector!r}")
    return selector


def limits(profile: Profile, prepare: bool = False) -> Limits:
    lim = profile.limits
    return Limits(cpus=lim.cpus, memory_mb=lim.memory_mb, pids=lim.pids,
                  timeout_s=lim.prepare_timeout_s if prepare else lim.timeout_s)


def _package(profile: Profile) -> str:
    package = profile.adapter.package or ""
    if not PACKAGE.fullmatch(package):
        raise ValueError("pytest profiles must name the import package to verify")
    return package


def prepare_spec(profile: Profile, offline_wheels: bool = False, ca_bundle: bool = False) -> ContainerSpec:
    """Create the shared tool venv (pytest, plugins, build backend) in the cache volume.

    By default pip reaches the package index (network allowed). With ``offline_wheels`` it installs only from the
    wheels copied into ``.rr/wheels`` (``--no-index``, binaries only) and the container has no network. With
    ``ca_bundle`` pip and Python's ssl module trust the managed CA bundle copied into ``.rr/ca-bundle.pem``;
    certificate verification itself stays on."""
    reqs = profile.runtime.python_requirements
    if not reqs or not all(re.fullmatch(r"[A-Za-z0-9_.-]+(\[[\w,]+\])?==[\w.]+", r) for r in reqs):
        raise ValueError("python_requirements must be exact pins (name==version)")
    source = f"--no-index --find-links {WHEELS} --only-binary :all: " if offline_wheels else ""
    script = (f"python -m venv {VENV} && {VENV}/bin/pip install --disable-pip-version-check -q {source}" +
              " ".join(reqs) + f" && {VENV}/bin/pip freeze --all > /cache/freeze.txt && cat /cache/freeze.txt")
    env = {"PIP_CERT": CA_BUNDLE, "SSL_CERT_FILE": CA_BUNDLE} if ca_bundle else {}
    return ContainerSpec(image=profile.runtime.image, label="prepare", network="none" if offline_wheels else "bridge",
                         env=env, command=["sh", "-c", script], volumes={profile.runtime.cache_volume: "/cache"},
                         limits=limits(profile, prepare=True))


def prepare_files() -> dict[str, Path]:
    return {}


def driver_files() -> dict[str, Path]:
    return {".rr/driver.py": ASSETS / "pytest_driver.py"}


def test_spec(profile: Profile, attempt, network: str, env: dict[str, str]) -> ContainerSpec:
    selector = validate_selector(attempt.selector)
    return ContainerSpec(image=profile.runtime.image, label="test", network=network,
                         env={**profile.runtime.build_env, **env},
                         command=[f"{VENV}/bin/python", "/work/.rr/driver.py", "run", _package(profile), selector],
                         volumes={profile.runtime.cache_volume: "/cache"}, read_only_volumes=True, copy_out=[RESULTS],
                         limits=limits(profile))


def collect_spec(profile: Profile, files: list[str]) -> ContainerSpec:
    for f in files:
        if not re.fullmatch(r"[\w./-]+\.py", f) or ".." in f.split("/"):
            raise ValueError(f"invalid test file {f!r}")
    return ContainerSpec(image=profile.runtime.image, label="collect", network="none",
                         env=dict(profile.runtime.build_env),
                         command=[f"{VENV}/bin/python", "/work/.rr/driver.py", "collect", _package(profile), *files],
                         volumes={profile.runtime.cache_volume: "/cache"}, read_only_volumes=True, copy_out=[RESULTS],
                         limits=limits(profile))


def xml_reports(export_dir: str | None) -> list[Path]:
    if not export_dir:
        return []
    return sorted(Path(export_dir).rglob("junit.xml"))


def imported_module(result, profile: Profile) -> dict | None:
    export = result.exported.get(RESULTS)
    if not export:
        return None
    found = list(Path(export).rglob("origin.json"))
    if not found:
        return None
    return read_origin(found[0])


def read_origin(path: Path) -> dict:
    """The driver's origin record. Anything but a JSON object with a string ``file`` and a ``files`` map is unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return {"error": "unreadable origin record"}
    if not isinstance(data, dict) or not isinstance(data.get("file", ""), str) or not isinstance(data.get("files", {}), dict):
        return {"error": "unreadable origin record"}
    return data


def origin_problems(imported: dict | None, expected: dict[str, str]) -> list[str]:
    """The imported package must be this revision's own source, file by file."""
    if not isinstance(imported, dict) or not isinstance(imported.get("files"), dict):
        return ["could not establish which package was imported"]
    if not str(imported.get("file") or "").startswith("/tmp/rr-site/"):
        return [f"the package was imported from {imported.get('file')} instead of this revision's installation"]
    mismatched = [name for name, sha in expected.items() if imported["files"].get(name) != sha]
    if mismatched:
        return [f"imported module files differ from the revision source: {', '.join(sorted(mismatched)[:5])}"]
    return []
