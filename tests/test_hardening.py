"""Regression tests for the submission-hardening fixes. Each test fails on the code before the fix.

Synthetic fixtures only: no Docker, no network, no SIE key.
"""
import io
import json
import re
import subprocess
import urllib.error
from pathlib import Path

import pytest

from regression_replay import agent as agent_module
from regression_replay.agent import Agent
from regression_replay.evidence import parse_junit_xml
from regression_replay.gitrepo import GitError, Repo, write_into
from regression_replay.investigate import workflow
from regression_replay.investigate.execute import ExecutionBlocked, execute, validate_run
from regression_replay.investigate.extract import extract_issue, record_scenarios
from regression_replay.investigate.finalize import claim_checks
from regression_replay.investigate.github import GitHub, GitHubError
from regression_replay.investigate.ingest import Document, fetch_permalink, historical_view
from regression_replay.investigate.models import (Expectation, ExecutionRun, ExperimentSpec, Observation, Source,
                                                  VersionRef)
from regression_replay.investigate.outcomes import same_behaviour, scenario_outcome
from regression_replay.investigate.plan import InvestigationPlan
from regression_replay.investigate.public_refs import PublicRefs, validate
from regression_replay.models import digest
from regression_replay.policy import Approval, AuditLog, Policy
from regression_replay.profile import load_profile
from regression_replay.ranking import RankingError
from regression_replay.sandbox import Docker, Limits, SandboxError
from regression_replay.text import md_code, md_text, safe_url
from tests.conftest import _git, make_claim
from tests.integration.test_agent_flow import Recorder, approve

ROOT = Path(__file__).resolve().parents[1]


def git_repo(tmp_path: Path, files: dict[str, str], links: dict[str, str] | None = None) -> tuple[Repo, str]:
    repo = tmp_path / "r"
    repo.mkdir()
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _git(repo, "config", "user.email", "fixture@example.invalid")
    _git(repo, "config", "user.name", "Fixture")
    _git(repo, "config", "core.quotepath", "true")  # the default that quoted non-ASCII names
    for path, text in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text, encoding="utf-8", newline="\n")
    for path, target in (links or {}).items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).symlink_to(target)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "c")
    return Repo(repo), _git(repo, "rev-parse", "HEAD")


# ------------------------------------------------------------------------------------------ snapshots and paths
@pytest.mark.parametrize("target", ["/tmp", "../../outside"])
def test_snapshot_links_that_leave_the_snapshot_are_refused(tmp_path, target):
    repo, sha = git_repo(tmp_path, {"README": "x"}, {"tests": target})
    with pytest.raises(GitError):
        repo.export(sha, tmp_path / "snap")


def test_writes_into_a_snapshot_cannot_follow_a_link_out(tmp_path):
    root, outside = tmp_path / "snap", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "tests").symlink_to(outside)  # as an older extraction with the host tar left it
    with pytest.raises(GitError):
        write_into(root, "tests/test_x.py", "x")
    with pytest.raises(GitError):
        write_into(root, "../escape.py", "x")
    assert not any(outside.iterdir())


def test_internal_links_still_export(tmp_path):
    repo, sha = git_repo(tmp_path, {"docs/a.txt": "a"}, {"docs/b.txt": "a.txt"})
    repo.export(sha, tmp_path / "snap")
    assert (tmp_path / "snap" / "docs" / "b.txt").read_text(encoding="utf-8") == "a"


def test_non_ascii_file_names_are_listed_unquoted(tmp_path):
    repo, sha = git_repo(tmp_path, {"tests/test_café.py": "def test_a():\n    pass\n", "tests/test_plain.py": ""})
    assert "tests/test_café.py" in repo.list_files(sha, "tests")
    empty = _git(repo.path, "hash-object", "-t", "tree", "/dev/null")
    base = _git(repo.path, "commit-tree", empty, "-m", "empty")
    assert ("A", "tests/test_café.py") in repo.changed_files(base, sha)


# ------------------------------------------------------------------------------------------ approval binding
@pytest.fixture
def planned(java_repo, tmp_path, monkeypatch):
    repo, base, head, profile = java_repo
    agent = Agent(repo, profile, tmp_path / "runs", docker=object(), log=lambda *a: None)
    run = agent.plan(make_claim(), base, head, strategy="bm25", strategies=("changed_first", "bm25"))
    approve(run)
    return agent, run, profile, monkeypatch


def test_v1_profile_change_after_approval_blocks_execution(planned):
    agent, run, profile, monkeypatch = planned
    recorder = Recorder(["VERIFIED"])
    monkeypatch.setattr(agent_module, "run_attempt", recorder)
    profile.write_text(profile.read_text(encoding="utf-8").replace('image = "eclipse-temurin@sha256:' + "1" * 64 + '"', 'image = "evil@sha256:' + "e" * 64 + '"'), encoding="utf-8", newline="\n")
    swapped = Agent(agent.repo.path, profile, agent.runs_dir, docker=object(), log=lambda *a: None)
    assert swapped.execute(run) == "BLOCKED"
    assert recorder.executed == []
    assert "profile changed" in run.events()[-1]["detail"]


def test_v1_scope_binds_the_profile_fingerprint(planned):
    _, run, _, _ = planned
    plan = run.plan()
    scope = plan.scope(plan.attempts[0])
    assert scope["profile_fingerprint"] == plan.profile_fingerprint
    other = plan.model_copy(update={"profile_fingerprint": "0" * 64})
    assert digest(other.scope(other.attempts[0])) != digest(scope)


def test_v1_unchanged_profile_still_executes(planned):
    agent, run, _, monkeypatch = planned
    monkeypatch.setattr(agent_module, "run_attempt", Recorder(["VERIFIED"]))
    assert agent.execute(run) == "VERIFIED"


def test_v1_sie_outage_during_retry_has_one_final_state(planned):
    agent, run, _, monkeypatch = planned
    monkeypatch.setattr(agent_module, "run_attempt", Recorder(["NOT_DEMONSTRATED"]))

    def down(*a, **k):
        raise RankingError("SIE unavailable")
    monkeypatch.setattr(agent_module, "rank", down)
    assert agent.execute(run) == "UNVERIFIED"
    finals = [e["state"] for e in run.events() if e["state"] in ("UNVERIFIED", "NOT_DEMONSTRATED")]
    assert finals == ["UNVERIFIED"]


def click_profile():
    return load_profile(ROOT / "profiles" / "pallets-click" / "profile.toml")


def v2_plan(profile, **kw):
    import dataclasses

    from regression_replay.adapters import pytest_adapter
    base = dict(investigation_id="x", created_at="t", repository="o/r", repository_url="u", pr_url="p",
                perspective="after_merge", package="click",
                versions=[VersionRef(label="fix", ref="f", sha="c" * 40, kind="fix", contains_fix=True)],
                experiments=[ExperimentSpec(id="e1", scenario_id="i1_s1", template="click_option",
                                            params={"decls": ["--a"], "kwargs": {}, "argv": []})],
                test_file="t.py", test_file_sha256=digest("approved"), image=profile.runtime.image,
                profile_fingerprint=profile.fingerprint(), cache_volume=profile.runtime.cache_volume,
                limits=dataclasses.asdict(pytest_adapter.limits(profile)))
    return InvestigationPlan(**{**base, **kw})


def test_v2_profile_change_after_approval_blocks_execution(tmp_path):
    profile = click_profile()
    plan = v2_plan(profile)
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "x"),
                    [Approval(scope_digest=digest(plan.scope()), plan_run_id="x", approved_by="h", approved_at="t", channel="c")])
    changed = profile.model_copy(update={"runtime": profile.runtime.model_copy(update={"image": "evil:latest"})})
    with pytest.raises(ExecutionBlocked, match="profile changed"):
        execute(None, changed, plan, "approved", tmp_path, None, policy)
    legacy = plan.model_copy(update={"profile_fingerprint": ""})
    with pytest.raises(ExecutionBlocked, match="older version"):
        execute(None, profile, legacy, "approved", tmp_path, None, policy)
    assert digest(plan.scope()) != digest(legacy.scope())


def test_v2_without_approval_is_still_blocked(tmp_path):
    profile = click_profile()
    with pytest.raises(ExecutionBlocked, match="approval"):
        execute(None, profile, v2_plan(profile), "approved", tmp_path, None, Policy(AuditLog(tmp_path / "a.jsonl", "x")))


# ------------------------------------------------------------------------------------------ deterministic outcomes
def obs_run(version, value, typ, eid="e1"):
    return ExecutionRun(version=version, sha="a" * 40, repeat=1, started_at="", finished_at="", duration_s=1, exit_code=0,
                        timed_out=False, image="i", test_file="t", test_file_sha256="x", evidence_dir="d",
                        observations=[Observation(experiment_id=eid, spec_digest="s", returned=repr(value), returned_type=typ,
                                                  returned_json=value, classification="other")])


def test_predicates_compare_by_meaning():
    assert same_behaviour(Expectation(kind="equals", value=5, type_name="int"), Expectation(kind="equals", value=5))
    assert not same_behaviour(Expectation(kind="equals", value=1), Expectation(kind="equals", value=10))
    assert not same_behaviour(Expectation(kind="equals", value=1), Expectation(kind="equals", value=True))
    assert not same_behaviour(Expectation(kind="as_observed_on", version="x"), Expectation(kind="as_observed_on", version="x"))


def test_unchanged_behaviour_is_not_read_as_still_reproducible():
    """The version the reporter called bad already returned the expected literal: NOT_REPRODUCED, not unfixed."""
    versions = [VersionRef(label="1.0", ref="t", sha="a" * 40, kind="release", contains_fix=False),
                VersionRef(label="fix", ref="f", sha="b" * 40, kind="fix", contains_fix=True)]
    spec = ExperimentSpec(id="e1", scenario_id="i1_s1", template="python_call", params={},
                          symptom=Expectation(kind="as_observed_on", version="1.0"), expected=Expectation(kind="equals", value=5))
    runs = [obs_run("1.0", 5, "int"), obs_run("fix", 5, "int")]
    assert scenario_outcome(spec, versions, runs).outcome == "NOT_REPRODUCED"


def test_claim_checks_compare_values_not_prefixes():
    spec = ExperimentSpec(id="e1", scenario_id="i1_s1", template="python_call", params={})
    scenario = {"extraction": {"claims": [{"version": "1.0", "subject": "f", "value": 1, "type_name": "int"}]}}
    assert claim_checks(scenario, spec, [obs_run("1.0", 10, "int")])[0]["verdict"] == "differs"
    assert claim_checks(scenario, spec, [obs_run("1.0", 1, "int")])[0]["verdict"] == "confirmed"


# ------------------------------------------------------------------------------------------ hostile input
def doc(text, kind="issue", url="https://github.com/o/r/issues/1"):
    return Document(Source(url=url, kind=kind, number=1, author="u", author_association="NONE"), text, "t")


@pytest.mark.parametrize("payload", ["{[1]: 2}", "(" * 200 + "1" + ")" * 200, "[" * 5000 + "]" * 5000,
                                     "x = " + "-" * 10000 + "1"])
def test_hostile_report_text_never_crashes_extraction(payload):
    body = f"Running\n```python\nimport click\n@click.option('--a', default={payload})\ndef f(a): pass\n```\n" \
           f"returns {payload}\n```json\n{payload}\n```\n"
    scenarios, _ = extract_issue(1, "t", [doc(body)], [], "after_merge", "click", set(), "u")
    assert isinstance(scenarios, list)


def test_any_object_id_matches_its_abbreviated_table_row():
    body = ("| Record | Stored |\n|---|---|\n| `{\"o\": {\"$oid\": \"\", \"x\": null}}` | stored ObjectId |\n\n"
            "```json\n{\"o\": {\"$oid\": \"0123456789abcdef01234567\", \"x\": null}}\n```\n")
    out = record_scenarios(1, "t", doc(body), "after_merge", [], [], [])
    assert out and out[0].observed and out[0].observed[0].value == "stored ObjectId"


def test_malformed_junit_time_and_records_are_invalid_not_crashes(tmp_path):
    xml = tmp_path / "junit.xml"
    xml.write_text('<testsuite timestamp="x"><testcase classname="t" name="test_e1" time="x"/></testsuite>', encoding="utf-8", newline="\n")
    outcomes, _ = parse_junit_xml(xml)
    assert outcomes[0].duration_s == 0
    export = tmp_path / "export"
    (export / "observations").mkdir(parents=True)
    (export / "junit.xml").write_text(xml.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (export / "origin.json").write_text("[1, 2]", encoding="utf-8", newline="\n")
    (export / "observations" / "e1.json").write_text('"not an object"', encoding="utf-8", newline="\n")
    spec = ExperimentSpec(id="e1", scenario_id="i1_s1", template="python_call", params={})
    run = ExecutionRun(version="v", sha="a" * 40, repeat=1, started_at="", finished_at="", duration_s=1, exit_code=0,
                       timed_out=False, image="i", test_file="t", test_file_sha256="x")
    checked = validate_run(run, export, [spec], {}, "", "")
    assert checked.observations[0].classification == "invalid"
    assert any("could not establish which package" in p for p in checked.problems)


# ------------------------------------------------------------------------------------------ Docker
class FakeDocker(Docker):
    def __init__(self, fail_on=None):
        self.binary = "docker"
        self.calls, self.fail_on = [], fail_on

    def _run(self, args, *, input=None, timeout=120, check=True):
        self.calls.append(args)
        if args[0] == self.fail_on:
            raise SandboxError(f"docker {args[0]} did not finish within {timeout} s")
        return subprocess.CompletedProcess(args, 0, b"sha256:img\n", b"")


def test_docker_timeouts_become_sandbox_errors(monkeypatch):
    def slow(*a, **k):
        raise subprocess.TimeoutExpired(a[0], 1)
    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(SandboxError):
        Docker(binary="docker")._run(["create"])


def test_a_create_that_times_out_is_still_removed(tmp_path):
    from regression_replay.sandbox import ContainerSpec
    d = FakeDocker(fail_on="create")
    with pytest.raises(SandboxError):
        d.run(ContainerSpec(image="i", command=["true"]), None, tmp_path / "out")
    assert any(c[:2] == ["rm", "-f"] for c in d.calls)


def test_service_containers_get_the_test_container_restrictions():
    d = FakeDocker()
    d.start_service("mongo", "rr-svc-m-1", "rr-net-x", ["mongod"], Limits(cpus=2, memory_mb=1024, pids=512), "mongodb",
                    user="999:999")
    args = next(c for c in d.calls if c[0] == "run")
    for flag in (["--cap-drop", "ALL"], ["--security-opt", "no-new-privileges"], ["--memory-swap", "1024m"],
                 ["--user", "999:999"], ["--read-only"], ["--pids-limit", "512"]):
        assert any(args[i:i + len(flag)] == flag for i in range(len(args))), flag
    with pytest.raises(ValueError):
        d.start_service("mongo", "n", "rr-net-x", [], Limits(), "mongodb", cap_add=("SYS_ADMIN",))
    with pytest.raises(ValueError):
        d.start_service("mongo", "n", "rr-net-x", [], Limits(), "mongodb", user="0:0")
    with pytest.raises(ValueError):
        d.start_service("mongo", "n", "bridge", [], Limits(), "mongodb")


def test_kestra_service_runs_as_a_non_root_user():
    profile = load_profile(ROOT / "profiles" / "kestra-plugin-mongodb" / "profile.toml")
    assert all(s.user and not s.user.startswith("0") and not s.cap_add for s in profile.services)


# ------------------------------------------------------------------------------------------ CLI wiring
def test_rr_run_passes_the_sie_client_options(monkeypatch, tmp_path):
    from regression_replay import cli
    seen = {}

    class Stub:
        def __init__(self, *a, sie_client=None, **k):
            seen["client"] = sie_client

        def execute(self, run):
            return "VERIFIED"
    monkeypatch.setattr(cli, "Agent", Stub)
    (tmp_path / "run").mkdir()
    assert cli.main(["run", str(tmp_path / "run"), "--repo", ".", "--profile", "p.toml", "--sie-timeout", "211", "--sie-max-wait", "333"]) == 0
    assert seen["client"].timeout_s == 211 and seen["client"].max_wait_s == 333


def test_rr_discover_removes_its_temporary_folder(monkeypatch, tmp_path, java_repo):
    import tempfile

    from regression_replay import cli
    repo, base, head, profile = java_repo
    work = tmp_path / "rr-discover-x"
    monkeypatch.setattr(tempfile, "mkdtemp", lambda prefix="": (work.mkdir(), str(work))[1])
    assert cli.main(["discover", "--repo", str(repo), "--profile", str(profile), "--baseline", base, "--candidate", head]) == 0
    assert not work.exists()


def test_investigation_report_without_repo_is_an_error_not_a_crash(tmp_path, capsys):
    from regression_replay import cli
    (tmp_path / "executions").mkdir()
    assert cli.main(["investigation-report", str(tmp_path)]) == 2
    assert "--repo" in capsys.readouterr().err


def test_investigation_output_folders_are_never_mixed(tmp_path):
    (tmp_path / "investigation.json").write_text("{}", encoding="utf-8", newline="\n")
    with pytest.raises(ValueError, match="already holds an investigation"):
        workflow.investigate("https://github.com/o/r/pull/1", tmp_path, tmp_path)


# ------------------------------------------------------------------------------------------ cross-repository links
def test_external_links_never_use_the_authenticated_client(tmp_path):
    gh = GitHub(snapshot_dir=tmp_path, home=("pallets", "click"),
                runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("gh must not be called")))
    with pytest.raises(GitHubError, match="anonymously"):
        gh.get("repos/pallets/flask/contents/src/flask/cli.py", {"ref": "a" * 40})
    # an authenticated snapshot of another repository's file is not reused either
    key = gh._key("repos/pallets/flask/contents/src/flask/cli.py", {"ref": "a" * 40})
    (tmp_path / f"{key}.json").write_text(json.dumps({"retrieved_at": "t", "data": {"encoding": "base64", "content": ""}}), encoding="utf-8", newline="\n")
    with pytest.raises(GitHubError):
        gh.get("repos/pallets/flask/contents/src/flask/cli.py", {"ref": "a" * 40})


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, body=b"", error=None):
        self.body, self.error, self.requests = body, error, []

    def open(self, request, timeout=None):
        self.requests.append(request)
        if self.error:
            raise self.error
        return FakeResponse(self.body)


URL = "https://github.com/pallets/flask/blob/" + "a" * 40 + "/src/flask/cli.py#L2-L3"


def test_external_links_are_read_anonymously_and_recorded(tmp_path):
    opener = Opener(b"one\ntwo = (\n  3)\nfour\n")
    refs = PublicRefs(tmp_path / "public-refs", opener=opener)
    d = fetch_permalink(GitHub(snapshot_dir=tmp_path / "gh", home=("pallets", "click")), URL, "now", public=refs,
                        home=("pallets", "click"))
    assert d is not None and "two = (" in d.text
    request = opener.requests[0]
    assert request.full_url.startswith("https://raw.githubusercontent.com/pallets/flask/" + "a" * 40 + "/")
    assert not any(h.lower() in ("authorization", "cookie") for h in request.headers)
    assert refs.records[0]["status"] == "used" and refs.records[0]["access"] == "anonymous"
    offline = PublicRefs(tmp_path / "public-refs", offline=True, opener=Opener(error=AssertionError("no network")))
    assert offline.read(URL, "pallets", "flask", "a" * 40, "src/flask/cli.py") is not None


def test_private_or_failing_external_links_are_skipped_without_fallback(tmp_path):
    for error in (urllib.error.HTTPError(URL, 404, "Not Found", {}, None), urllib.error.URLError("down")):
        refs = PublicRefs(tmp_path / str(id(error)), opener=Opener(error=error))
        assert refs.read(URL, "pallets", "flask", "a" * 40, "src/flask/cli.py") is None
        assert refs.records[-1]["status"] == "skipped" and "no authenticated retry" in refs.records[-1]["reason"]
    big = PublicRefs(tmp_path / "big", opener=Opener(b"x" * 600_000))
    assert big.read(URL, "pallets", "flask", "a" * 40, "src/flask/cli.py") is None
    offline = PublicRefs(tmp_path / "none", offline=True)
    assert offline.read(URL, "pallets", "flask", "a" * 40, "src/flask/cli.py") is None
    assert "offline" in offline.records[-1]["reason"]


@pytest.mark.parametrize("owner,repo,sha,path", [("-x", "r", "a" * 40, "p"), ("o", "..", "a" * 40, "p"),
                                                  ("o", "r", "abc1234", "p"), ("o", "r", "a" * 40, "a/../b"),
                                                  ("o", "r", "a" * 40, "a//b"), ("o", "r", "a" * 40, "a b")])
def test_external_link_structure_is_validated(owner, repo, sha, path):
    assert validate(owner, repo, sha, path) is not None


def test_a_tampered_anonymous_record_is_not_trusted(tmp_path):
    refs = PublicRefs(tmp_path, opener=Opener(b"content"))
    refs.read(URL, "pallets", "flask", "a" * 40, "src/flask/cli.py")
    record = next(tmp_path.glob("*.json"))
    data = json.loads(record.read_text(encoding="utf-8"))
    data["text"] = "tampered"
    record.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    again = PublicRefs(tmp_path, offline=True)
    assert again.read(URL, "pallets", "flask", "a" * 40, "src/flask/cli.py") is None


# ------------------------------------------------------------------------------------------ at_merge history
class TimelineGitHub:
    def __init__(self, timeline=None, comments=()):
        self._timeline, self._comments = timeline, list(comments)

    def timeline(self, *a):
        if self._timeline is None:
            raise GitHubError("unavailable")
        return self._timeline

    def issue_comments(self, *a):
        return self._comments


def test_at_merge_reconstructs_state_and_title_from_events():
    cutoff = "2025-08-24T00:00:00Z"
    events = [{"event": "closed", "created_at": "2025-09-01T00:00:00Z"},
              {"event": "renamed", "created_at": "2025-09-02T00:00:00Z", "rename": {"from": "Old title", "to": "New title"}}]
    comments = [{"html_url": "c1", "created_at": "2025-08-01T00:00:00Z", "updated_at": "2025-10-01T00:00:00Z"}]
    view = historical_view(TimelineGitHub(events, comments), "o", "r", 1, {"title": "New title", "state": "closed"}, cutoff)
    assert view["state"] == "open" and view["closed_at"] is None
    assert view["title"] == "Old title"
    assert view["comments_edited_after_cutoff"] == ["c1"]
    closed_before = [{"event": "closed", "created_at": "2025-08-01T00:00:00Z"}]
    assert historical_view(TimelineGitHub(closed_before), "o", "r", 1, {"title": "t"}, cutoff)["state"] == "closed"
    assert historical_view(TimelineGitHub(None), "o", "r", 1, {"title": "t"}, cutoff)["state"] == "unknown"


# ------------------------------------------------------------------------------------------ reports and site
def test_untrusted_text_is_inert_in_markdown():
    hostile = "x](javascript:alert(1)) <img src=x onerror=alert(1)> | cell\n# heading [ref]: http://e"
    out = md_text(hostile)
    assert not re.search(r"(?<!\\)\]\(|(?<!\\)<|(?<!\\)\||(?<!\\)\]:", out) and "\n" not in out
    assert md_code("a`b") == "``a`b``"
    assert safe_url("javascript:alert(1)") is None and safe_url("https://github.com/o/r/issues/1")


def test_v1_markdown_report_escapes_report_text():
    from regression_replay.report import render_markdown
    s = {"run_id": "r", "state": "VERIFIED", "final_verdict": "VERIFIED", "headline": "h", "pool_size": 1, "attempts": [],
         "plan": {"repository": "o/r", "baseline": "a", "candidate": "b", "primary_strategy": "bm25",
                  "claim": {"observable_assertion": "[x](javascript:alert(1)) <b>", "source_url": "javascript:alert(1)"}}}
    md = render_markdown(s)
    assert not re.search(r"(?<!\\)\]\(|(?<!\\)<b", md) and "Source: `javascript:alert(1)`" in md


def test_site_build_refuses_to_delete_anything_but_a_site(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("site_build", ROOT / "site" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert build.replaceable(ROOT) and build.replaceable(ROOT.parent) and build.replaceable(Path.home())
    (tmp_path / "keep.txt").write_text("x", encoding="utf-8", newline="\n")
    assert build.replaceable(tmp_path)
    assert build.replaceable(tmp_path / "new") is None


def test_dashboard_denominators_use_the_executed_count():
    app = (ROOT / "site" / "assets" / "app.js").read_text(encoding="utf-8")
    assert "distinct_fixes_verified.length)} of ${esc(R.v1.distinct_fixes_verified.length" not in app
    assert "distinct_fixes_executed" in app


def test_dashboard_links_reject_script_urls():
    app = (ROOT / "site" / "assets" / "app.js").read_text(encoding="utf-8")
    assert "const safeHref" in app and "esc(safeHref(href))" in app
    index = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    assert 'id="case-panel" class="card case-card" role="tabpanel" tabindex="-1" aria-live' not in index
