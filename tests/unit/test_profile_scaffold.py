"""`rr profile init` drafts a profile from a clone's committed files, and `rr profile check` validates one statically.

Onboarding a new repository used to mean copying another profile by hand. The scaffold reads pyproject.toml and the
tree at one revision with Git (no repository code runs, nothing is installed), fills what it can prove, and leaves
explicit TODO markers that `rr profile check` reports, each with a remedy.
"""
from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path

import pytest

from regression_replay import cli
from regression_replay.profile import load_profile

PIN_IMAGE = "python@sha256:cb33f7f771ecec2ef1225cf39b159591a040391bd73e4c01f00fdfc4c47611d2"


def _repo(path: Path, files: dict[str, str]) -> Path:
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text, encoding="utf-8", newline="\n")
    subprocess.run(["git", "-C", str(path), "add", "-A"], check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(path), "commit", "-q",
                    "-m", "c"], check=True)
    return path


HATCH_SRC = {
    "pyproject.toml": '[build-system]\nrequires = ["hatchling", "hatch-vcs"]\nbuild-backend = "hatchling.build"\n\n'
                      '[project]\nname = "Acme-Widget"\nrequires-python = ">=3.10"\ndynamic = ["version"]\n\n'
                      '[project.optional-dependencies]\ntests = ["pytest", "freezegun>=1.0"]\n',
    "src/acme_widget/__init__.py": "def parse(x):\n    return int(x)\n",
    "tests/test_parse.py": "from acme_widget import parse\n\n\ndef test_parse():\n    assert parse('1') == 1\n",
}
FLIT_FLAT = {
    "pyproject.toml": '[build-system]\nrequires = ["flit_core >=3.2,<4"]\nbuild-backend = "flit_core.buildapi"\n\n'
                      '[project]\nname = "tinylib"\nversion = "1.0"\n',
    "tinylib.py": "def f():\n    return 1\n",
    "test/test_tiny.py": "import tinylib\n\n\ndef test_f():\n    assert tinylib.f() == 1\n",
}


def _init(tmp_path, files, name="acme/widget", *extra):
    repo = _repo(tmp_path / "repo", files)
    out = tmp_path / "profiles" / "widget" / "profile.toml"
    code = cli.main(["profile", "init", "--repo", str(repo), "--name", name, "--out", str(out), *extra])
    return code, repo, out


def test_init_drafts_a_loadable_profile_for_a_src_layout_hatch_project(tmp_path, capsys):
    code, repo, out = _init(tmp_path, HATCH_SRC)
    assert code == 0, capsys.readouterr()
    profile = load_profile(out)
    assert profile.repository.url == "https://github.com/acme/widget"
    assert profile.adapter.kind == "pytest" and profile.adapter.package == "acme_widget"
    assert profile.adapter.source_roots == ["src"] and profile.adapter.test_roots == ["tests"]
    assert profile.runtime.image == PIN_IMAGE and profile.runtime.cache_volume == "rr-pyenv-widget"
    reqs = profile.runtime.python_requirements
    assert "hatchling==1.33.0" in reqs and "hatch-vcs==0.5.0" in reqs and "pytest==9.2.0" in reqs
    assert "SETUPTOOLS_SCM_PRETEND_VERSION" in profile.runtime.build_env
    text = out.read_text(encoding="utf-8")
    assert "freezegun" in text and "TODO" in text  # declared test dependency: listed for the person to pin


def test_init_handles_a_flat_flit_project_with_a_test_folder(tmp_path):
    code, _, out = _init(tmp_path, FLIT_FLAT, "acme/tinylib")
    assert code == 0
    profile = load_profile(out)
    assert profile.adapter.source_roots == ["."] and profile.adapter.test_roots == ["test"]
    assert profile.adapter.package == "tinylib" and "flit_core==3.12.0" in profile.runtime.python_requirements


def test_init_reads_files_without_running_repository_code(tmp_path):
    marker = tmp_path / "setup-ran"
    files = {**FLIT_FLAT, "setup.py": f"open({str(marker)!r}, 'w').write('ran')\n",
             "conftest.py": f"open({str(marker)!r}, 'w').write('ran')\n"}
    code, _, _ = _init(tmp_path, files, "acme/tinylib")
    assert code == 0 and not marker.exists()


def test_init_does_not_overwrite_an_existing_profile(tmp_path, capsys):
    code, repo, out = _init(tmp_path, FLIT_FLAT, "acme/tinylib")
    assert code == 0
    before = out.read_bytes()
    assert cli.main(["profile", "init", "--repo", str(repo), "--name", "acme/tinylib", "--out", str(out)]) == 2
    assert out.read_bytes() == before and "already exists" in capsys.readouterr().out


def test_check_passes_a_complete_profile_and_reports_none_failing(tmp_path, capsys):
    _, repo, out = _init(tmp_path, FLIT_FLAT, "acme/tinylib")
    capsys.readouterr()
    assert cli.main(["profile", "check", str(out), "--repo", str(repo)]) == 0
    assert "FAIL" not in capsys.readouterr().out


@pytest.mark.parametrize("edit,needle", [
    (lambda d: d["runtime"].update(python_requirements=["pytest>=8", "flit_core==3.12.0"]), "exact pins"),
    (lambda d: d["adapter"].update(test_roots=["spec"]), "spec"),
    (lambda d: d["adapter"].update(source_roots=["lib"]), "lib"),
    (lambda d: d["runtime"].update(python_requirements=["pytest==9.2.0"]), "flit_core"),
    (lambda d: d["runtime"].update(image="python:3.12-slim"), "digest"),
])
def test_check_names_each_problem_with_a_remedy(tmp_path, capsys, edit, needle):
    _, repo, out = _init(tmp_path, FLIT_FLAT, "acme/tinylib")
    data = tomllib.loads(out.read_text(encoding="utf-8"))
    edit(data)
    broken = tmp_path / "broken.toml"
    broken.write_text(_dump(data), encoding="utf-8", newline="\n")
    capsys.readouterr()
    assert cli.main(["profile", "check", str(broken), "--repo", str(repo)]) == 1
    out_text = capsys.readouterr().out
    assert "FAIL" in out_text and needle in out_text and "Remedy" in out_text


def _dump(data: dict) -> str:
    """Just enough TOML for these profiles (flat tables of strings, numbers, string lists and inline string maps)."""
    def value(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return repr(v)
        if isinstance(v, list):
            return "[" + ", ".join(value(x) for x in v) + "]"
        if isinstance(v, dict):
            return "{ " + ", ".join(f"{k} = {value(x)}" for k, x in v.items()) + " }"
        return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'
    top = [f"{k} = {value(v)}" for k, v in data.items() if not isinstance(v, dict)]
    tables = [f"\n[{k}]\n" + "\n".join(f"{kk} = {value(vv)}" for kk, vv in v.items())
              for k, v in data.items() if isinstance(v, dict)]
    return "\n".join(top) + "\n" + "\n".join(tables) + "\n"
