import subprocess
import textwrap
from pathlib import Path

import pytest

from regression_replay.models import AssertionEvidence, Claim, Condition, ExpectedFailure, SideRun, TestOutcome


NULL_DATE = Condition(kind="input", describe="a $date wrapper whose value is null", any_of=['{"$date": null}'])


def make_claim(observable="missing_exception", conditions=(NULL_DATE,), **kw) -> Claim:
    data = dict(repository="acme/widget", source_url="https://github.com/acme/widget/issues/1",
                issue_title="Parser accepts a null wrapper", reported_symptom="A null wrapper is stored silently",
                triggering_input='{"v": {"$date": null}}', expected_behavior="The parser rejects it with the record and field",
                affected_component="Parser",
                expected_failure=ExpectedFailure(observable=observable, conditions=list(conditions)),
                observable_assertion="the parser rejects a null wrapper", out_of_scope=["server behaviour"])
    data.update(kw)
    return Claim(**data)


# What a failing assertThrows looked like: the input it built decides whether it shows the claimed symptom.
SHOWS_CLAIM = '{"v": {"$date": null}}'
SHOWS_OTHER = '{"v": {"$oid": "64b7f0a1c2d3e4f5a6b7c8d9", "x": null}}'


def failed_outcome(exercised: str | None = SHOWS_CLAIM, message="Expected java.lang.IllegalArgumentException to be "
                   "thrown, but nothing was thrown.") -> TestOutcome:
    """A failed expected-exception assertion with the evidence the runner records (None: only the first line)."""
    statement = f'var e = assertThrows(IllegalArgumentException.class, () -> Parser.parse({exercised!r}));'
    evidence = None if exercised is None else AssertionEvidence(
        location="FooTest.java:41", source_sha256="t" * 64, statement=statement, message=message, inputs=[exercised])
    return TestOutcome(classname="pkg.FooTest", name="bar", status="failed", failure_type="org.opentest4j.AssertionFailedError",
                       failure_message="org.opentest4j.AssertionFailedError: " + message, failure_location="FooTest.java:41",
                       failing_line="var e = assertThrows(", assertion=evidence)


def side(side="baseline", status="passed", match=None, repeat=1, sha="t" * 64, revision=None, problems=None,
         selector="pkg.FooTest.bar", outcome: TestOutcome | None = None, overlay=None, image="img") -> SideRun:
    """One recorded side. For a failed side, ``match`` picks the evidence: True = the assertion exercised the claimed
    input, False = a different input; the stored ``failure_match`` flag is set to the same value but never used."""
    if outcome is None:
        if status == "failed":
            outcome = failed_outcome(SHOWS_CLAIM if match is not False else SHOWS_OTHER)
        else:
            outcome = TestOutcome(classname="pkg.FooTest", name="bar", status="passed")
    return SideRun(side=side, repeat=repeat, revision=revision or ("b" * 40 if side == "baseline" else "c" * 40),
                   selector=selector, test_file="src/test/java/pkg/FooTest.java", test_file_sha256=sha,
                   overlay_digest=overlay, started_at="2026-12-04T10:00:00+00:00", finished_at="2026-12-04T10:01:00+00:00",
                   duration_s=60, exit_code=0 if status == "passed" else 1, timed_out=False, container_image=image,
                   outcomes=[outcome], status=status, failure_match=match,
                   failure_match_reason="reason" if match is not None else None, problems=problems or [])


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
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def java_repo(tmp_path):
    """A two-commit Java repository: the fix adds a regression test next to an unchanged one."""
    repo = tmp_path / "widget"
    (repo / "src/main/java/pkg").mkdir(parents=True)
    (repo / "src/test/java/pkg").mkdir(parents=True)
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _git(repo, "config", "user.email", "fixture@example.invalid")
    _git(repo, "config", "user.name", "Fixture")
    (repo / "src/main/java/pkg/Parser.java").write_text("package pkg;\nclass Parser { static int parse(String s) { return 1; } }\n", encoding="utf-8", newline="\n")
    (repo / "src/test/java/pkg/ParserTest.java").write_text(JAVA_BASE_TEST, encoding="utf-8", newline="\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "src/main/java/pkg/Parser.java").write_text(
        "package pkg;\nclass Parser { static int parse(String s) { if (s.contains(\"null\")) throw new IllegalArgumentException(); return 1; } }\n", encoding="utf-8", newline="\n")
    (repo / "src/test/java/pkg/ParserTest.java").write_text(JAVA_HEAD_TEST, encoding="utf-8", newline="\n")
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
        image = "eclipse-temurin@sha256:1111111111111111111111111111111111111111111111111111111111111111"
        cache_volume = "rr-gradle-widget"
        """), encoding="utf-8", newline="\n")
    return repo, base, head, profile
