"""Discovery, profiles, overlays and sandbox argument validation."""
import textwrap

import pytest

from regression_replay.discovery.java import assertions, parse_test_class
from regression_replay.discovery.pool import discover_java
from regression_replay.discovery.python import parse_module
from regression_replay.gitrepo import GitError, Repo
from regression_replay.plan import build_overlays
from regression_replay.profile import load_profile
from regression_replay.sandbox import ContainerSpec

JAVA = textwrap.dedent("""\
    package demo;

    import org.junit.jupiter.api.*;

    @KestraTest
    class ExampleTest {
        private static final String COLLECTION = "typed";

        @BeforeAll
        void seed() { insert(COLLECTION, "{ \\"a\\": 1 }"); }

        @Test
        void keepsNumber() throws Exception {
            String s = "a } brace in a string";
            assertThat(parse(s), is(1));
        }

        @Test
        @Disabled("flaky")
        void disabledOne() {}

        @ParameterizedTest
        @ValueSource(strings = {"x", "y"})
        void handlesValues(String value) { assertNotNull(value); }

        private void helper() { if (true) { } }

        @Nested
        class Inner {
            @Test
            void innerTest() {}
        }
    }
    """)


def test_java_parser_handles_strings_disabled_parameterized_and_nested():
    parsed = parse_test_class(JAVA, "ExampleTest")
    assert [m.name for m in parsed.tests()] == ["keepsNumber", "handlesValues"]
    assert parsed.setup[0].name == "seed"
    assert parsed.constants["COLLECTION"] == '"typed"'
    assert any("Inner" in n for n in parsed.notes) and any("disabledOne" in n for n in parsed.notes)
    assert assertions(parsed.tests()[0].body) == ["assertThat(parse(s), is(1))"]


def test_java_parser_requires_the_class():
    with pytest.raises(ValueError):
        parse_test_class(JAVA, "Missing")


def test_python_parametrize_cases_are_mapped():
    source = textwrap.dedent("""\
        import pytest
        @pytest.mark.parametrize("value, expected", [(1, "1"), (2.9999999, "3")])
        def test_fractional(value, expected):
            assert fractional(value) == expected
        def helper():
            pass
        """)
    functions = parse_module(source)
    assert list(functions) == ["test_fractional"]
    assert functions["test_fractional"].params == ['(1, "1")', '(2.9999999, "3")']
    assert "fractional" in functions["test_fractional"].names


def test_revisions_must_be_full_shas(java_repo):
    repo, base, head, _ = java_repo
    r = Repo(repo)
    assert r.resolve(base) == base
    with pytest.raises(GitError):
        r.resolve("main")
    with pytest.raises(GitError):
        r.resolve(base[:12])


def test_java_pool_marks_added_tests_and_diff_order(java_repo):
    repo, base, head, profile_path = java_repo
    pool = discover_java(Repo(repo), load_profile(profile_path), base, head)
    by_name = {c.name: c for c in pool.candidates}
    assert by_name["rejectsNullDateWrapperWithRecordAndField"].change == "added"
    assert by_name["rejectsNullDateWrapperWithRecordAndField"].diff_order == 0
    assert by_name["parsesDates"].change == "unchanged" and by_name["parsesDates"].exists_in_baseline
    assert "record and field" in by_name["rejectsNullDateWrapperWithRecordAndField"].context


def test_overlay_is_test_only_and_digest_bound(java_repo):
    repo, base, head, profile_path = java_repo
    profile = load_profile(profile_path)
    pool = discover_java(Repo(repo), profile, base, head)
    target = next(c for c in pool.candidates if c.change == "added")
    overlays = build_overlays(Repo(repo), profile, pool, target)
    assert [(o.path, o.kind, o.applies_to) for o in overlays] == [("src/test/java/pkg/ParserTest.java", "test", "baseline")]
    assert "+    void rejectsNullDateWrapperWithRecordAndField()" in overlays[0].diff


def test_profile_rejects_answer_keys(tmp_path, java_repo):
    _, _, _, profile_path = java_repo
    bad = tmp_path / "bad.toml"
    bad.write_text(profile_path.read_text(encoding="utf-8") + '\n[hints]\nexpected_selector = "pkg.T.a"\n', encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="case answer"):
        load_profile(bad)


def test_profile_rejects_paths_outside_repository(tmp_path, java_repo):
    _, _, _, profile_path = java_repo
    bad = tmp_path / "bad2.toml"
    bad.write_text(profile_path.read_text(encoding="utf-8").replace('test_roots = ["src/test/java"]', 'test_roots = ["../secrets"]'), encoding="utf-8", newline="\n")
    with pytest.raises(ValueError):
        load_profile(bad)


@pytest.mark.parametrize("change, message", [
    (dict(volumes={"/var/run/docker.sock": "/var/run/docker.sock"}), "named volumes"),
    (dict(volumes={"rr-cache": "/var/run/docker.sock"}), "invalid volume target"),
    (dict(volumes={"/Users/me": "/home"}), "named volumes"),
    (dict(env={"GITHUB_TOKEN": "x"}), "credential-like"),
    (dict(env={"SIE_API_KEY": "x"}), "credential-like"),
    (dict(network="host"), "not permitted"),
    (dict(network="bridge"), "not permitted"),
    (dict(command=[]), "non-empty"),
    (dict(copy_out=["/work/../etc"]), "invalid container path"),
])
def test_sandbox_rejects_unsafe_specs(change, message):
    spec = ContainerSpec(**{"image": "img", "command": ["true"], **change})
    with pytest.raises(ValueError, match=message):
        spec.validate()


def test_networked_preparation_must_be_explicit():
    ContainerSpec(image="img", command=["true"], network="bridge").validate(allow_network=True)
