import subprocess
import textwrap
from pathlib import Path

import pytest

from regression_replay.models import Claim, ExpectedFailure, SideRun, TestOutcome


def make_claim(observable="missing_exception", **kw) -> Claim:
    data = dict(repository="acme/widget", source_url="https://github.com/acme/widget/issues/1",
                issue_title="Parser accepts a null wrapper", reported_symptom="A null wrapper is stored silently",
                triggering_input='{"v": {"$date": null}}', expected_behavior="The parser rejects it with the record and field",
                affected_component="Parser", expected_failure=ExpectedFailure(observable=observable),
                observable_assertion="the parser rejects a null wrapper", out_of_scope=["server behaviour"])
    data.update(kw)
    return Claim(**data)


def side(side="baseline", status="passed", match=None, repeat=1, sha="t" * 64, revision=None, problems=None,
         selector="pkg.FooTest.bar") -> SideRun:
    return SideRun(side=side, repeat=repeat, revision=revision or ("b" * 40 if side == "baseline" else "c" * 40),
                   selector=selector, test_file="src/test/java/pkg/FooTest.java", test_file_sha256=sha,
                   overlay_digest=None, started_at="2026-12-04T10:00:00+00:00", finished_at="2026-12-04T10:01:00+00:00",
                   duration_s=60, exit_code=0 if status == "passed" else 1, timed_out=False, container_image="img",
                   outcomes=[TestOutcome(classname="pkg.FooTest", name="bar", status="passed" if status == "passed" else "failed")],
                   status=status, failure_match=match, failure_match_reason="reason" if match is not None else None,
                   problems=problems or [])


@pytest.fixture
def claim():
    return make_claim()


JAVA_BASE_TEST = textwrap.dedent("""\
    package pkg;

    import org.junit.jupiter.api.Test;

    class ParserTest {
        @Test
        void parsesDates() {
            assertThat(Parser.parse("{\\"$date\\": 1}"), is(1));
        }
    }
    """)

JAVA_HEAD_TEST = textwrap.dedent("""\
    package pkg;

    import org.junit.jupiter.api.Test;

    class ParserTest {
        @Test
        void parsesDates() {
            assertThat(Parser.parse("{\\"$date\\": 1}"), is(1));
        }

        // a wrapper holding null must be rejected with the record and field
        @Test
        void rejectsNullDateWrapperWithRecordAndField() {
            var e = assertThrows(IllegalArgumentException.class, () -> Parser.parse("{\\"$date\\": null}"));
            assertThat(e.getMessage(), containsString("record 1, field 'v'"));
        }
    }
    """)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def java_repo(tmp_path):
    """A two-commit Java repository: the fix adds a regression test next to an unchanged one."""
    repo = tmp_path / "widget"
    (repo / "src/main/java/pkg").mkdir(parents=True)
    (repo / "src/test/java/pkg").mkdir(parents=True)
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _git(repo, "config", "user.email", "fixture@example.invalid")
    _git(repo, "config", "user.name", "Fixture")
    (repo / "src/main/java/pkg/Parser.java").write_text("package pkg;\nclass Parser { static int parse(String s) { return 1; } }\n")
    (repo / "src/test/java/pkg/ParserTest.java").write_text(JAVA_BASE_TEST)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "src/main/java/pkg/Parser.java").write_text(
        "package pkg;\nclass Parser { static int parse(String s) { if (s.contains(\"null\")) throw new IllegalArgumentException(); return 1; } }\n")
    (repo / "src/test/java/pkg/ParserTest.java").write_text(JAVA_HEAD_TEST)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "fix")
    head = _git(repo, "rev-parse", "HEAD")
    profile = tmp_path / "profile.toml"
    profile.write_text(textwrap.dedent("""\
        repeats = 1
        [repository]
        name = "acme/widget"
        url = "https://github.com/acme/widget"
        [adapter]
        kind = "gradle-junit5"
        source_roots = ["src/main/java"]
        test_roots = ["src/test/java"]
        production_markers = ["pkg."]
        [runtime]
        image = "eclipse-temurin:21-jdk"
        cache_volume = "rr-gradle-widget"
        """))
    return repo, base, head, profile
