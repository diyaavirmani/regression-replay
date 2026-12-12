"""Dynamic test collection runs repository code (conftest.py, module imports), so it is previewed and needs an
approval; static discovery is used whenever the node IDs can be read from source alone.

Approvals created here are test-harness approvals: they show the gate's logic, not that a person reviewed anything.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from regression_replay import cli
from regression_replay.discovery import python as discovery
from regression_replay.policy import TOOLS

ROOT = Path(__file__).resolve().parents[2]
PLAIN = "from widget import parse\n\n\ndef test_one():\n    assert parse('1') == 1\n\n\nclass TestTwo:\n" \
        "    def test_two(self):\n        assert parse('2') == 2\n"
PARAM = "import pytest\n\nfrom widget import parse\n\n\n@pytest.mark.parametrize('v', ['3', '4'])\n" \
        "def test_many(v):\n    assert parse(v) == int(v)\n"


class FakeRepo:
    def __init__(self, files: dict[str, str]):
        self.files = files

    def changed_files(self, base, head):
        return [("A", p) for p in self.files if p.startswith("tests/test_")]

    def list_files(self, ref, root):
        return [p for p in self.files if p.startswith(root.rstrip("/") + "/")]

    def show(self, ref, name):
        return self.files.get(name) if ref == "head" else None

    def show_bytes(self, ref, name):
        text = self.show(ref, name)
        return None if text is None else text.encode("utf-8")


PROFILE = SimpleNamespace(adapter=SimpleNamespace(test_roots=["tests"], package="widget", source_roots=["."]),
                          repository=SimpleNamespace(name="acme/widget"),
                          runtime=SimpleNamespace(image="python@sha256:" + "0" * 64, cache_volume="rr-widget",
                                                  build_env={}),
                          fingerprint=lambda: "f" * 64)


def _no_collect(*args):
    raise AssertionError("pytest --collect-only ran without an approved collection scope")


@pytest.fixture(autouse=True)
def _no_symbols(monkeypatch):
    monkeypatch.setattr(discovery, "changed_production_symbols", lambda *a: ([], []))
    monkeypatch.setattr(discovery.pytest_adapter, "limits", lambda profile, prepare=False: SimpleNamespace())


def test_collection_is_listed_as_running_repository_code_and_needs_approval():
    effect, needs = TOOLS["collect_tests"]
    assert needs is True and "runs repository code" in effect
    assert "no repository code runs" in TOOLS["discover_tests"][0]


def test_plain_tests_get_static_node_ids_without_running_anything(monkeypatch, tmp_path):
    monkeypatch.setattr(discovery, "collect", _no_collect)
    repo = FakeRepo({"tests/test_plain.py": PLAIN})
    pool = discovery.discover_python(repo, PROFILE, "base", "head", None, tmp_path)
    assert sorted(c.selector for c in pool.candidates) == ["tests/test_plain.py::TestTwo::test_two",
                                                           "tests/test_plain.py::test_one"]
    assert any("static" in n and "no repository code ran" in n for n in pool.discovery_notes)


def test_parametrized_tests_wait_for_an_approved_collection_preview(monkeypatch, tmp_path):
    monkeypatch.setattr(discovery, "collect", _no_collect)
    repo = FakeRepo({"tests/test_plain.py": PLAIN, "tests/test_param.py": PARAM})
    seen = []
    pool = discovery.discover_python(repo, PROFILE, "base", "head", None, tmp_path,
                                     collection=lambda scope: seen.append(scope) or False)
    assert {c.path for c in pool.candidates} == {"tests/test_plain.py"}
    assert len(seen) == 1
    scope = seen[0]
    assert scope["operation"] == "collect_tests" and scope["network"] == "none" and scope["revision"] == "head"
    assert [f[0] for f in scope["files"]] == ["tests/test_param.py"]
    note = next(n for n in pool.discovery_notes if "collect" in n and "not approved" in n)
    assert "scope digest" in note and "tests/test_param.py" in note


def test_an_approved_collection_runs_once_for_exactly_the_previewed_files(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(discovery, "collect", lambda repo, profile, head, files, docker, work: calls.append(files) or
                        ["tests/test_param.py::test_many[3]", "tests/test_param.py::test_many[4]"])
    repo = FakeRepo({"tests/test_plain.py": PLAIN, "tests/test_param.py": PARAM})
    pool = discovery.discover_python(repo, PROFILE, "base", "head", None, tmp_path, collection=lambda scope: True)
    assert calls == [["tests/test_param.py"]]
    assert sorted(c.selector for c in pool.candidates if c.path == "tests/test_param.py") == [
        "tests/test_param.py::test_many[3]", "tests/test_param.py::test_many[4]"]


def test_a_conftest_that_can_change_collection_forces_the_gate(monkeypatch, tmp_path):
    monkeypatch.setattr(discovery, "collect", _no_collect)
    repo = FakeRepo({"tests/test_plain.py": PLAIN,
                     "tests/conftest.py": "def pytest_generate_tests(metafunc):\n    pass\n"})
    pool = discovery.discover_python(repo, PROFILE, "base", "head", None, tmp_path, collection=lambda scope: False)
    assert pool.candidates == []
    assert any("conftest.py" in n for n in pool.discovery_notes)


def _git_repo(path: Path) -> str:
    path.mkdir(parents=True)
    (path / "tests").mkdir()
    (path / "tests" / "test_param.py").write_text(PARAM, encoding="utf-8", newline="\n")
    cfg = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", *cfg, "-C", str(path), "commit", "-q", "--allow-empty", "-m", "base"], check=True)
    subprocess.run(["git", *cfg, "-C", str(path), "add", "-A"], check=True)
    subprocess.run(["git", *cfg, "-C", str(path), "commit", "-q", "-m", "head"], check=True)
    out = subprocess.run(["git", "-C", str(path), "rev-list", "--max-count=2", "HEAD"], capture_output=True,
                         text=True, encoding="utf-8", check=True).stdout.split()
    return out[0], out[1]


def test_rr_discover_previews_collection_and_runs_it_only_with_the_digest(monkeypatch, tmp_path, capsys):
    head, base = _git_repo(tmp_path / "repo")
    calls = []
    monkeypatch.setattr(discovery, "collect", lambda repo, profile, h, files, docker, work: calls.append(files) or
                        ["tests/test_param.py::test_many[3]", "tests/test_param.py::test_many[4]"])
    monkeypatch.setattr("regression_replay.agent.Docker", lambda: SimpleNamespace())
    args = ["discover", "--repo", str(tmp_path / "repo"), "--profile",
            str(ROOT / "profiles/python-humanize/profile.toml"), "--runs-dir", str(tmp_path / "runs"),
            "--baseline", base, "--candidate", head]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert calls == [] and "0 candidates" in out
    sd = next(line for line in out.splitlines() if "scope digest" in line).split("scope digest")[1].split()[0]
    sd = sd.strip(";,.")
    assert len(sd) == 64
    assert cli.main([*args, "--allow-collection", sd[:12], "--by", "test harness (automated)"]) == 0
    assert calls == [["tests/test_param.py"]]
    assert "2 candidates" in capsys.readouterr().out
    audits = [json.loads(line) for f in (tmp_path / "runs").rglob("audit.jsonl")
              for line in f.read_text(encoding="utf-8").splitlines()]
    assert any(e["tool"] == "collect_tests" and e["decision"] == "permitted" for e in audits)
    assert any(e["tool"] == "collect_tests" and e["decision"] == "denied" for e in audits)


def test_rr_plan_says_which_files_were_withheld_and_how_to_approve_them(tmp_path, monkeypatch, capsys):
    """A plan that ends with no candidate because collection was withheld must say so on the terminal, not only in
    events.jsonl: otherwise the operator sees a bare UNVERIFIED with no reason and no next step."""
    from regression_replay.agent import Run
    run = Run(tmp_path / "run")
    note = ("dynamic collection not approved: 1 file(s) need pytest --collect-only (tests/test_time.py). Preview: ...; "
            "scope digest " + "a" * 64 + ". Approve with --allow-collection " + "a" * 12 + " --by <name>")
    run.transition("TESTS_DISCOVERED", "0 candidate tests", candidate_count=0, notes=["changed test files: 1", note])
    run.transition("UNVERIFIED", "no candidate test exists for the changed code")
    monkeypatch.setattr(cli, "_agent", lambda args: SimpleNamespace(plan=lambda *a, **k: run))
    claim = ROOT / "examples" / "cases" / "humanize-479.claim.toml"
    assert cli.main(["plan", "--repo", str(tmp_path), "--profile", "unused", "--claim", str(claim),
                     "--baseline", "a", "--candidate", "b"]) == 0
    out = capsys.readouterr().out
    assert "dynamic collection not approved" in out and "--allow-collection" in out
    assert "no candidate test exists for the changed code" in out
