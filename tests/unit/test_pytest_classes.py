"""pytest tests inside classes: static discovery, exact selection and JUnit association, checked against real pytest.

An outside review found that `rr discover` returned zero candidates for a valid ``tests/test_x.py::TestClass::test_m``
that pytest itself collected and ran: the scanner only read top-level functions and the selector rejected
class-qualified node IDs. These tests compare our static view with pytest's own collection and JUnit output.
"""
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from regression_replay.adapters.pytest_adapter import validate_selector
from regression_replay.discovery.python import parse_module
from regression_replay.evidence import parse_junit_xml

MODULE = textwrap.dedent('''\
    import pytest

    from widget import parse


    def test_top_level():
        assert parse("1") == 1


    class TestParse:
        def test_value(self):
            assert parse("2") == 2

        @pytest.mark.parametrize("text, expected", [("3", 3), ("4", 4)])
        def test_cases(self, text, expected):
            assert parse(text) == expected

        @pytest.mark.skip(reason="not yet")
        def test_skipped(self):
            assert parse("x") == 0

        def helper(self):
            return 5

        class TestNested:
            def test_inner(self):
                assert parse("6") == 6


    class TestOther:
        def test_value(self):
            assert parse("7") == 7


    class BaseChecks:
        def test_inherited(self):
            assert parse("8") == 8


    class TestDerived(BaseChecks):
        def test_own(self):
            assert parse("9") == 9


    class TestWithInit:
        def __init__(self):
            pass

        def test_never_collected(self):
            assert False


    class NotATestClass:
        def test_ignored(self):
            assert False
    ''')


@pytest.fixture
def project(tmp_path):
    (tmp_path / "widget.py").write_text("def parse(text):\n    return int(text)\n", encoding="utf-8", newline="\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "__init__.py").write_text("", encoding="utf-8", newline="\n")
    (tmp_path / "tests" / "test_widget.py").write_text(MODULE, encoding="utf-8", newline="\n")
    return tmp_path


def _pytest(project: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args], cwd=project,
                          capture_output=True, text=True, env={"PYTHONPATH": str(project), "PATH": ""}, encoding="utf-8")


def _native_ids(project: Path) -> list[str]:
    proc = _pytest(project, "--collect-only", "-q", "tests/test_widget.py")
    return [line.strip() for line in proc.stdout.splitlines() if "::" in line]


def test_static_scan_finds_methods_of_test_classes():
    functions = parse_module(MODULE)
    assert set(functions) == {
        "test_top_level", "TestParse::test_value", "TestParse::test_cases", "TestParse::test_skipped",
        "TestParse::TestNested::test_inner", "TestOther::test_value", "TestDerived::test_own",
        "TestDerived::test_inherited",
    }
    # same-name methods in different classes stay distinct, and the inherited method keeps its own body
    assert "parse(\"2\")" in functions["TestParse::test_value"].source
    assert "parse(\"7\")" in functions["TestOther::test_value"].source
    assert "parse(\"8\")" in functions["TestDerived::test_inherited"].source
    assert functions["TestParse::test_cases"].params == ['("3", 3)', '("4", 4)']


def test_static_scan_agrees_with_native_pytest_collection(project):
    from regression_replay.discovery.python import qualified_tests

    native = _native_ids(project)
    assert "tests/test_widget.py::TestParse::TestNested::test_inner" in native
    statically = qualified_tests("tests/test_widget.py", parse_module(MODULE))
    # every node pytest collects maps to exactly one statically parsed function, and nothing extra is invented
    mapped = {node: statically.get(node.split("[")[0]) for node in native}
    assert all(mapped.values()), [n for n, f in mapped.items() if f is None]
    assert {n.split("[")[0] for n in native} == set(statically)


@pytest.mark.parametrize("node", [
    "tests/test_widget.py::test_top_level",
    "tests/test_widget.py::TestParse::test_value",
    "tests/test_widget.py::TestParse::test_cases[3-3]",
    "tests/test_widget.py::TestParse::TestNested::test_inner",
])
def test_class_qualified_node_ids_are_exact_selectors(node):
    assert validate_selector(node) == node


@pytest.mark.parametrize("node", [
    "tests/test_widget.py::TestParse::",
    "tests/test_widget.py::::test_value",
    "tests/test_widget.py::TestParse::test_value\n",
    "-k tests/test_widget.py::test_top_level",
    "../escape.py::test_x",
    "tests/test_widget.py::TestParse::test value",
])
def test_malformed_node_ids_are_still_refused(node):
    with pytest.raises(ValueError):
        validate_selector(node)


def test_junit_association_for_a_class_method_matches_real_pytest(project, tmp_path):
    from regression_replay.discovery.python import junit_identity

    node = "tests/test_widget.py::TestParse::test_cases[4-4]"
    xml = tmp_path / "junit.xml"
    proc = _pytest(project, f"--junitxml={xml}", "-o", "junit_family=xunit2", node)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    outcomes, _ = parse_junit_xml(xml)
    assert [(o.classname, o.name, o.status) for o in outcomes] == [(*junit_identity(node), "passed")]


def test_discovery_turns_class_methods_into_candidates_with_the_junit_identity(project, tmp_path, monkeypatch):
    """discover_python on a changed test file with class methods: every collected node becomes a candidate whose
    selector is the exact node ID and whose container/name are what pytest writes to JUnit XML."""
    from types import SimpleNamespace

    from regression_replay.discovery import python as discovery

    path = "tests/test_widget.py"
    native = _native_ids(project)

    class FakeRepo:
        def changed_files(self, base, head):
            return [("A", path)]

        def list_files(self, ref, root):
            return [path]

        def show(self, ref, name):
            return MODULE if ref == "head" and name == path else None

        def show_bytes(self, ref, name):
            text = self.show(ref, name)
            return None if text is None else text.encode("utf-8")

    profile = SimpleNamespace(adapter=SimpleNamespace(test_roots=["tests"], package="widget"),
                              repository=SimpleNamespace(name="w"), fingerprint=lambda: "f" * 64,
                              runtime=SimpleNamespace(image="python@sha256:" + "0" * 64, cache_volume="rr-w",
                                                      build_env={}))
    monkeypatch.setattr(discovery, "changed_production_symbols", lambda *a: ([], []))
    monkeypatch.setattr(discovery.pytest_adapter, "limits", lambda profile, prepare=False: SimpleNamespace())
    monkeypatch.setattr(discovery, "collect", lambda *a: native)
    # the module is parametrized, so its IDs come from pytest's collection, which this test-harness gate approves
    pool = discovery.discover_python(FakeRepo(), profile, "base", "head", None, tmp_path, collection=lambda s: True)

    assert sorted(c.selector for c in pool.candidates) == sorted(native)
    by_selector = {c.selector: c for c in pool.candidates}
    case = by_selector["tests/test_widget.py::TestParse::test_cases[4-4]"]
    assert (case.container, case.name, case.parameter) == ("tests.test_widget.TestParse", "test_cases", "4-4")
    inner = by_selector["tests/test_widget.py::TestParse::TestNested::test_inner"]
    assert (inner.container, inner.name) == ("tests.test_widget.TestParse.TestNested", "test_inner")
    top = by_selector["tests/test_widget.py::test_top_level"]
    assert (top.container, top.name) == ("tests.test_widget", "test_top_level")
    assert all(c.change == "added" for c in pool.candidates)
    for candidate in pool.candidates:
        validate_selector(candidate.selector)
