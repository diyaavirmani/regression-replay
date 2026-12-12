"""Report extraction and history: version clauses, tags, disputes, reported command lines, report relations,
diagnostics and the at-merge view. Each test names the review finding it reproduces."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from regression_replay.investigate import workflow
from regression_replay.investigate.experiments import generate
from regression_replay.investigate.extract import classify_versions, extract_issue, stance
from regression_replay.investigate.ingest import Document, ingest_issue
from regression_replay.investigate.models import Scenario, Source

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "click-3152"
CLICK = (ROOT.parent / "workspaces" / "click").resolve()
TAGS = {"8.0.0", "8.1.0", "8.2.1", "8.3.0"}


def doc(text, author="reporter", assoc="NONE", url="https://github.com/o/r/issues/7", kind="issue", created="2026-01-01T00:00:00Z"):
    return Document(Source(url=url, kind=kind, author=author, author_association=assoc, created_at=created), text)


def snapshot_docs(number: int) -> list[Document]:
    """The issue and its comments from the recorded #3152 GitHub snapshot (tests/fixtures/click-3152)."""
    by_url = {json.loads(p.read_text(encoding="utf-8"))["url"]: json.loads(p.read_text(encoding="utf-8"))["data"] for p in (FIXTURE / "github").glob("*.json")}
    issue = by_url[f"https://api.github.com/repos/pallets/click/issues/{number}"]
    comments = by_url[f"https://api.github.com/repos/pallets/click/issues/{number}/comments?page=1&per_page=100"]
    out = [doc(issue["body"], issue["user"]["login"], issue["author_association"], issue["html_url"], "issue", issue["created_at"])]
    out += [doc(c["body"], c["user"]["login"], c["author_association"], c["html_url"], "issue_comment", c["created_at"]) for c in comments]
    return out


# ------------------------------------------------------------------ finding 1: version direction
@pytest.mark.parametrize("text, bad, good", [
    ("It fails on 8.0.0 but works on 8.1.0.", ["8.0.0"], ["8.1.0"]),
    ("It works on 8.0.0 but fails on 8.1.0.", ["8.1.0"], ["8.0.0"]),
    ("Since 8.3.0 this doesn't work anymore, instead `SystemExit` with \"Error: Option '--xyz' requires an argument.\" "
     "is thrown.", ["8.3.0"], []),
    ("Optional Value does not work anymore after upgrading from 8.2.1 to 8.3.0.", ["8.3.0"], ["8.2.1"]),
])
def test_each_version_is_classified_in_its_own_clause(text, bad, good):
    got_bad, got_good, facts = classify_versions(text, TAGS, "u")
    assert (got_bad, got_good) == (bad, good)
    assert {f.basis for f in facts} == {"reported"}


@pytest.mark.parametrize("text, bad, good", [
    # a negation inside a parenthesis does not flip the symptom that follows it
    ("Since upgrading to 8.2.2 from 8.2.1 the value is a string (a string, not a bool), this causes issues.",
     ["8.2.2"], ["8.2.1"]),
    # a product word between "from"/"to" and the version
    ("Upgrading from click 7.1.2 to 8.0.1 breaks the help output.", ["8.0.1"], ["7.1.2"]),
    # a single-target upgrade with a "no longer <verb>" symptom
    ("On upgrading click to version 8.2.2, the server no longer reloads.", ["8.2.2"], []),
    # a build modified by a pull request is not the release
    ("8.2.0 with pull request #12 reverted works fine.", [], []),
    # "passed" describes an argument here, not a test result
    ("Starting in version 8.3.0, a sentinel object is passed to the callback.", [], []),
])
def test_report_phrasings_from_recorded_issues(text, bad, good):
    tags = TAGS | {"7.1.2", "8.0.1", "8.2.0", "8.2.2"}
    assert classify_versions(text, tags, "u", own={"click"})[:2] == (bad, good)


def test_python_versions_are_not_release_versions():
    tags = {"3.12.0", "4.16.0", "4.17.0"}
    assert classify_versions("Tested with Python 3.12.0: it fails.", tags, "u")[:2] == ([], [])
    bad, good, _ = classify_versions("Python 3.12.0\nhumanize 4.17.0 fails on this, 4.16.0 works.", tags, "u", own={"humanize"})
    assert "3.12.0" not in bad + good and bad == ["4.17.0"] and good == ["4.16.0"]


# ------------------------------------------------------------------ finding 2: v-prefixed tags
def test_v_prefixed_tags_match_and_keep_the_real_tag():
    tags = {"v0.14.0", "v0.15.0"}
    assert classify_versions("It fails since v0.15.0, good on v0.14.0.", tags, "u")[:2] == (["v0.15.0"], ["v0.14.0"])
    assert classify_versions("It fails since 0.15.0; it works on 0.14.0.", tags, "u")[:2] == (["v0.15.0"], ["v0.14.0"])


def _git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


@pytest.fixture
def tagged_repo(tmp_path):
    repo = tmp_path / "proj"
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _git(repo, "config", "user.email", "fixture@example.invalid")
    _git(repo, "config", "user.name", "Fixture")
    shas = []
    for i, tag in enumerate(["v0.14.0", "v0.15.0", None]):
        (repo / "a.py").write_text(f"x = {i}\n", encoding="utf-8", newline="\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", f"c{i}")
        shas.append(_git(repo, "rev-parse", "HEAD"))
        if tag:
            _git(repo, "tag", tag)
    return repo, shas


class _PR:
    def __init__(self, merge_sha, base_sha, merged_at="2026-01-02T00:00:00Z"):
        self.merge_sha, self.base_sha, self.merged_at, self.files, self.number = merge_sha, base_sha, merged_at, [], 1


def test_v_prefixed_reported_versions_reach_the_version_window(tagged_repo):
    from regression_replay.gitrepo import Repo
    repo, shas = tagged_repo
    sc = Scenario(id="i7_s1", title="t", perspective="after_merge", sources=["u"],
                  extraction={"template": "click_option", "bad_versions": ["v0.15.0"], "good_versions": ["v0.14.0"]})
    versions = workflow._versions(Repo(repo), _PR(shas[2], shas[1]), [], [sc])
    by_label = {v.label: v for v in versions}
    assert by_label["v0.15.0"].sha == shas[1] and by_label["v0.14.0"].sha == shas[0]


# ------------------------------------------------------------------ finding 3: dispute negation
def test_dispute_respects_negation():
    assert not stance(doc("This is not intended behaviour.", assoc="MEMBER"))["disputes_expected"]
    assert not stance(doc("That isn't the intended behavior, we'll fix it.", assoc="MEMBER"))["disputes_expected"]
    assert stance(doc("This is intended behaviour.", assoc="MEMBER"))["disputes_expected"]
    assert stance(doc("This is not a bug; it works as designed.", assoc="MEMBER"))["disputes_expected"]


def test_inferred_only_versions_need_clarification():
    body = doc("A regression between 8.0.0 and 8.1.0:\n```python\n@click.option('--a', flag_value='x', default=False)\n"
               "def f(a): pass\n```")
    scs, _ = extract_issue(7, "t", [body], [], "after_merge", "click", TAGS, "reporter")
    ev = scs[0].extraction["version_evidence"]
    assert ev["status"] == "inferred_only" and ev["needs_clarification"]


# ------------------------------------------------------------------ finding 4: the reported command line
def test_reported_command_line_is_the_primary_experiment():
    docs = snapshot_docs(3085)
    scs, _ = extract_issue(3085, "Optional Value does not work anymore", docs, [], "after_merge", "click",
                           {"8.2.1", "8.3.0"}, docs[0].source.author)
    sc = scs[0]
    argv = next(f for f in sc.actions if f.field == "argv")
    assert argv.value == ["--name"] and argv.basis == "reported" and "hello --name" in argv.quote
    assert sc.extraction["option"]["kwargs"] == {"is_flag": False, "flag_value": "Flag", "default": "Default"}
    gen = generate([sc], {"8.2.1", "8.3.0"}, "click")
    primary = next(s for s in gen.specs if s.role == "scenario")
    controls = [s for s in gen.specs if s.role == "control"]
    assert primary.params["argv"] == ["--name"]
    assert sorted(len(c.params["argv"]) for c in controls) == [0, 2]
    assert all(c.derived_from == primary.id and c.params["argv"][:1] in ([], ["--name"]) for c in controls)


# ------------------------------------------------------------------ finding 5: stance signals reach the output
def test_reporter_duplicate_statement_is_kept_with_its_author_role():
    docs = snapshot_docs(3085)
    scs, stances = extract_issue(3085, "t", docs, [], "after_merge", "click", {"8.2.1", "8.3.0"}, docs[0].source.author)
    assert scs[0].extraction["duplicate_of"] == [3084]
    claim = scs[0].extraction["duplicate_claims"][0]
    assert claim["number"] == 3084 and claim["author_role"] == "reporter" and "duplicate of #3084" in claim["quote"]


# ------------------------------------------------------------------ finding 6: errors are diagnosed, not swallowed
def test_unmerged_prs_and_unknown_commits_do_not_crash(tagged_repo):
    from regression_replay.gitrepo import Repo
    repo, shas = tagged_repo
    sc = Scenario(id="i7_s1", title="t", perspective="after_merge", sources=["u"],
                  extraction={"template": "click_option", "reported_shas": ["deadbeef" * 5]})
    versions = workflow._versions(Repo(repo), _PR(None, shas[1], merged_at=None), ["v0.15.0"], [sc])
    assert "fix" not in {v.label for v in versions} and "v0.15.0" in {v.label for v in versions}


def test_missing_tags_and_unmerged_prs_are_diagnosed(tagged_repo):
    from regression_replay.gitrepo import Repo
    repo, shas = tagged_repo
    diagnostics: list[dict] = []
    versions = workflow._versions(Repo(repo), _PR(shas[2], shas[1]), ["9.9.9"], [], diagnostics=diagnostics)
    assert "9.9.9" not in {v.label for v in versions}
    assert any(d["kind"] == "missing_tag" and d["ref"] == "9.9.9" for d in diagnostics)
    unmerged = workflow._versions(Repo(repo), _PR(None, shas[1], merged_at=None), [], [], diagnostics=diagnostics)
    assert "fix" not in {v.label for v in unmerged}
    assert any(d["kind"] == "unmerged_pr" for d in diagnostics)


# ------------------------------------------------------------------ finding 6: visibility before truncation
class _FakeGH:
    def __init__(self, comments):
        self.comments = comments

    def issue(self, *a):
        return {"html_url": "https://github.com/o/r/issues/1", "body": "b", "title": "t", "created_at": "2026-01-01T00:00:00Z",
                "user": {"login": "r"}, "author_association": "NONE"}

    def issue_comments(self, *a, **k):
        return self.comments

    def timeline(self, *a):
        return []


def test_visibility_is_applied_before_the_comment_limit():
    late = [{"html_url": f"https://github.com/o/r/issues/1#c{i}", "body": "later", "created_at": "2026-03-01T00:00:00Z",
             "user": {"login": "x"}, "author_association": "NONE"} for i in range(60)]
    early = {"html_url": "https://github.com/o/r/issues/1#early", "body": "visible", "created_at": "2026-01-02T00:00:00Z",
             "user": {"login": "y"}, "author_association": "NONE"}
    _, docs, _ = ingest_issue(_FakeGH(late + [early]), "o", "r", 1, "2026-02-01T00:00:00Z", "now")
    assert [d.text for d in docs[1:]] == ["visible"]


# ------------------------------------------------------------------ the #3152 investigation, offline
@pytest.mark.skipif(not (CLICK / ".git").exists(), reason="needs the local Click clone in ../workspaces/click")
def test_click_3152_plan_is_faithful(tmp_path):
    from regression_replay.profile import load_profile
    snaps = tmp_path / "data"
    shutil.copytree(FIXTURE, snaps)
    rec = workflow.investigate("https://github.com/pallets/click/pull/3152", CLICK, tmp_path / "out", offline=True,
                               snapshots=snaps / "github", profile=load_profile(ROOT / "profiles/pallets-click/profile.toml"),
                               log=lambda *a: None)
    plan = json.loads((tmp_path / "out" / "plan.json").read_text(encoding="utf-8"))
    shas = {v["sha"] for v in plan["versions"]}
    for full in ("fd183b2ced1cb5857784fe7fb22f4982f671f098", "d1ba34cb322e7ff8bcdf21590a03cf8e7ccd73e5",
                 "2170eecdfd69bbda55e160ae9212848e1ec33525", "00fadb8904387158ce6e9aa1573be770446895c1",
                 "1d038f270701498433cb432f54db89f95f07a845", "7f7bbe4569ea68e8dabee232eade069ef3310aea",
                 "ebcd548d50662bc8fa4f8b9ec7fe13cb8310bfaa", "052c006033729bbb422cbdad0c4fee988ecb5aa5",
                 "c06d2d0a6aee6bcc50bd8257be2a4a592f4e75d0"):
        assert full in shas, full
    argvs = {(e["role"], tuple(e["params"]["argv"])) for e in plan["experiments"]}
    assert ("scenario", ("--name",)) in argvs and ("control", ()) in argvs
    assert any(role == "control" and argv[:1] == ("--name",) and len(argv) == 2 for role, argv in argvs)
    chains = {c["report"]: c for c in rec["duplicate_chains"]}
    assert chains[3085]["canonical"] == 3084 and chains[3085]["path"] == [3085, 3084]
    assert isinstance(rec["diagnostics"], list)


# ------------------------------------------------------------------ recorded data keeps loading
def test_recorded_investigations_and_plans_still_load():
    from regression_replay.investigate.models import ExperimentSpec, VersionRef
    from regression_replay.investigate.plan import InvestigationPlan
    found = sorted((ROOT / "evidence" / "v2").glob("*/*/investigation.json"))
    assert found
    for path in found:
        rec = json.loads(path.read_text(encoding="utf-8"))
        for s in rec["scenarios"] + rec.get("other_scenarios", []):
            Scenario.model_validate(s)
        for v in rec["versions"]:
            VersionRef.model_validate(v)
        specs = [ExperimentSpec.model_validate(e) for e in rec["experiments"]]
        plan = path.parent / "plan.json"
        if plan.exists():
            loaded = InvestigationPlan.model_validate_json(plan.read_text(encoding="utf-8"))
            # the approval scope of a recorded plan is unchanged by the new optional fields
            assert {e.fingerprint() for e in loaded.experiments} == {e.fingerprint() for e in specs}
            assert all(set(v) == {"label", "sha"} or isinstance(v, tuple) for v in loaded.scope()["versions"])
