"""A comment scenario is recorded as unrelated to the report only on real, quoted grounds.

The decision module lets a comment scenario stop blocking closure only when ``extraction.unrelated_reason`` is set.
Extraction sets it, with the quote and its provenance in ``extraction.unrelated_evidence``, when the comment's own
author (or a maintainer or the reporter replying to that author) states plainly that the case is a different issue,
or when the comment reports its case failing on a version the report itself says works. A hedge, a question, a
negation, a "same problem" remark or plain silence never sets it.
"""
from __future__ import annotations

import pytest

from regression_replay.investigate.extract import extract_issue
from regression_replay.investigate.ingest import Document
from regression_replay.investigate.models import Source

ISSUE = "https://github.com/o/r/issues/10"
TAGS = {"8.2.1", "8.3.0"}
REPORT = '''With click 8.3.0, `hello --name` fails. It works on 8.2.1.

```python
import click

@click.command()
@click.option("--name", is_flag=False, flag_value="Flag", default="Default")
def hello(name):
    click.echo(f"Hello, {name}!")
```
'''
CODE = '''
```python
import click

@click.command()
@click.option("--verbose", "-v", count=True, default=0)
def cli(verbose):
    click.echo(verbose)
```
'''


def doc(text, n, author, association="NONE", kind="issue_comment"):
    url = ISSUE if kind == "issue" else f"{ISSUE}#issuecomment-{n}"
    return Document(Source(url=url, kind=kind, number=10, author=author, author_association=association,
                           created_at=f"2026-01-0{n}T00:00:00Z"), text)


def comment_scenarios(*comments):
    docs = [doc(REPORT, 1, "alice", kind="issue")] + list(comments)
    scenarios, _ = extract_issue(10, "--name without a value", docs, [], "after_merge", "click", TAGS, "alice")
    found = [s for s in scenarios if s.extraction.get("origin") == "comment"]
    assert found, [s.id for s in scenarios]
    return found


def test_a_comment_that_says_its_case_is_a_different_issue_records_why():
    sc, = comment_scenarios(doc("This is a different issue from the one reported here, so I will open a new one:" + CODE,
                                2, "bob"))
    reason, ev = sc.extraction.get("unrelated_reason"), sc.extraction.get("unrelated_evidence")
    assert reason and "different issue" in reason
    assert ev["basis"] == "statement" and ev["role"] == "other_user" and ev["author"] == "bob"
    assert ev["source_url"] == f"{ISSUE}#issuecomment-2" and "different issue" in ev["quote"]
    assert ev["created_at"] == "2026-01-02T00:00:00Z"


@pytest.mark.parametrize("text", [
    "Maybe related, but let me know if you'd prefer I create a separate issue:",
    "This is not a different issue, I see it with another option:",
    "Is this a different issue?",
    "Same problem here with another option, probably not a separate issue:",
    "I'm not sure whether this is unrelated:",
    "Here is my example:",
    "This has nothing to do with the flag handling:",
    "On an unrelated note, here is my example:",
    "The failure is unrelated to the Python version:",
    "",
])
def test_hedges_questions_negations_and_silence_record_nothing(text):
    sc, = comment_scenarios(doc(text + CODE, 2, "bob"))
    assert not sc.extraction.get("unrelated_reason")
    assert "unrelated_evidence" not in sc.extraction


def test_not_related_to_this_issue_is_a_statement():
    sc, = comment_scenarios(doc("It is not related to this issue, but here is what I see:" + CODE, 2, "bob"))
    assert sc.extraction["unrelated_evidence"]["basis"] == "statement"


def test_a_maintainer_reply_to_the_commenter_counts():
    sc, = comment_scenarios(doc("Here is my example:" + CODE, 2, "bob"),
                            doc("@bob your example is a separate issue, please open a new one.", 3, "carol", "MEMBER"))
    ev = sc.extraction["unrelated_evidence"]
    assert ev["basis"] == "statement" and ev["role"] == "maintainer" and ev["author"] == "carol"
    assert ev["source_url"] == f"{ISSUE}#issuecomment-3" and "separate issue" in sc.extraction["unrelated_reason"]


def test_a_reply_that_does_not_name_the_commenter_counts_for_nothing():
    sc, = comment_scenarios(doc("Here is my example:" + CODE, 2, "bob"),
                            doc("This looks like a separate issue to me.", 3, "dave"),
                            doc("@erin that one is a separate issue.", 4, "carol", "MEMBER"))
    assert not sc.extraction.get("unrelated_reason")


def test_a_comment_failing_on_a_version_the_report_says_works_records_both_quotes():
    sc, = comment_scenarios(doc("With click 8.2.1 this option already fails:" + CODE, 2, "bob"))
    ev = sc.extraction["unrelated_evidence"]
    assert ev["basis"] == "version" and ev["versions"] == ["8.2.1"]
    assert "8.2.1" in ev["quote"] and ev["source_url"] == f"{ISSUE}#issuecomment-2"
    assert ev["report_quote"] and "8.2.1" in ev["report_quote"] and ev["report_url"] == ISSUE
    assert "8.2.1" in sc.extraction["unrelated_reason"]


def test_a_comment_failing_on_the_reported_version_is_not_unrelated():
    sc, = comment_scenarios(doc("With click 8.3.0 this option fails as well:" + CODE, 2, "bob"))
    assert not sc.extraction.get("unrelated_reason")


def test_a_same_problem_remark_overrides_a_version_difference():
    sc, = comment_scenarios(doc("Same problem here. With click 8.2.1 this option fails:" + CODE, 2, "bob"))
    assert not sc.extraction.get("unrelated_reason")


@pytest.mark.parametrize("text", [
    "There is no way this is a different issue, here is mine:",
    "Nobody said this was a separate bug; my example:",
    "Hard to believe this is a different issue. Mine:",
    "I doubt this is a separate issue. Mine:",
    "The failure also shows up in another code path:",
    "As mentioned in another issue, this breaks:",
    "A different issue was closed last week, but this still fails:",
])
def test_doubt_far_negation_and_mentions_of_other_issues_record_nothing(text):
    """Marking a comment unrelated lets it stop blocking closure, so only a plain statement about the comment's own
    case counts: negation anywhere before it, doubt, and sentences about some other issue never do."""
    sc, = comment_scenarios(doc(text + CODE, 2, "bob"))
    assert not sc.extraction.get("unrelated_reason"), sc.extraction.get("unrelated_evidence")


@pytest.mark.parametrize("text", [
    "This is definitely a different issue. Mine:",
    "My case is unrelated to this issue:",
    "This is a separate bug, so I opened nothing yet:",
])
def test_plain_statements_about_the_comment_s_own_case_still_count(text):
    sc, = comment_scenarios(doc(text + CODE, 2, "bob"))
    assert sc.extraction["unrelated_evidence"]["basis"] == "statement"

