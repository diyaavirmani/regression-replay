"""V2 extraction: untrusted text is parsed, never executed; provenance and unsupported features are explicit."""
from pathlib import Path

from regression_replay.investigate.extract import (
    added_line_numbers, arrow_claims, classify_versions, claims, click_options, extract_issue, parametrize_cases,
    record_scenarios, repl_calls, script_calls, stance,
)
from regression_replay.investigate.ingest import Document, explicit_references, permalinks
from regression_replay.investigate.models import Source

TAGS = {"1.0.0", "1.1.0", "1.2.0", "2.0.0"}


def doc(text, author="reporter", assoc="NONE", url="https://github.com/o/r/issues/7", kind="issue"):
    return Document(Source(url=url, kind=kind, author=author, author_association=assoc, created_at="2026-01-01T00:00:00Z"), text)


def test_malicious_snippets_are_only_parsed(tmp_path):
    marker = tmp_path / "pwned"
    # as_posix: a Windows path inside the snippet's string literal would read as escapes ("\\U...") and not parse
    code = f"import os\nos.system('touch {marker.as_posix()}')\n__import__('os').system('touch {marker.as_posix()}')\n" \
           "@click.option('--x', default=__import__('os').getcwd())\ndef f(x): pass\n"
    opts = click_options(code)
    script_calls(code, "os")
    repl_calls(">>> __import__('os').system('touch x')\n0", "os")
    assert not marker.exists()
    assert opts and any("not a literal" in u for u in opts[0].unsupported)


def test_click_option_literals_neutral_and_unsupported():
    opts = click_options("@click.option('--all', 'allmd', flag_value='like', default=False, help=HELP, callback=cb)\n")
    o = opts[0]
    assert o.decls == ["--all"] and o.dest == "allmd" and o.kwargs == {"flag_value": "like", "default": False}
    assert o.dropped == ["help"] and any("callback" in u for u in o.unsupported)
    shared = click_options("@click.option('--upper', 't', flag_value='u')\n@click.option('--lower', 't', flag_value='l')\ndef f(t): pass")
    assert all(any("shares the destination" in u for u in s.unsupported) for s in shared)
    bare = click_options("    click.option(\n        '--a/--b',\n        is_flag=True,\n        default=None,\n    ),")
    assert bare[0].kwargs == {"is_flag": True, "default": None}


def test_version_roles_reported_and_inferred():
    bad, good, facts = classify_versions("I have noticed since upgrading to 1.2.0 from 1.1.0 that it fails.", TAGS, "u")
    assert bad == ["1.2.0"] and good == ["1.1.0"] and {f.basis for f in facts} == {"reported"}
    bad, good, facts = classify_versions("With 1.1.0, this produced x, but in 1.2.0 it produces y; a regression.", TAGS, "u")
    # "a regression" is the clause next to 1.2.0 (reported); 1.1.0 is the other version of a regression report (inferred)
    assert bad == ["1.2.0"] and good == ["1.1.0"] and {f.value: f.basis for f in facts} == {"1.2.0": "reported", "1.1.0": "inferred"}
    assert classify_versions("Python 3.13.2 and werkzeug==3.1.3", TAGS, "u")[:2] == ([], [])


def test_claims_from_output_blocks_and_inline_values():
    d = doc("Output with 1.2.0:\n\n```\nflag: False <class 'str'>\nflag == \"False\": True\n```\n\n"
            "With 1.1.0, this produced `flag=None`, but in 1.2.0 it produces `flag='x'`.")
    found = {(c.version, repr(c.value), c.type_name) for c in claims(d, TAGS, {"flag"})}
    assert ("1.2.0", "'False'", "str") in found and ("1.1.0", "None", "NoneType") in found and ("1.2.0", "'x'", "str") in found
    assert not any(c.quote.startswith('flag ==') for c in claims(d, TAGS, {"flag"}))


def test_maintainer_dispute_applies_to_quoted_scenario_only():
    body = doc("Since upgrading to 1.2.0 from 1.1.0:\n```python\n@click.option('--a', flag_value='x', default=False)\ndef f(a): pass\n```")
    other = doc("Another case:\n```python\n@click.option('--b/--no-b', default=None)\ndef g(b): pass\n```", author="someone", url="u2")
    reply = doc("> @click.option('--b/--no-b', default=None)\n\nThis behavior is now expected.", author="m", assoc="MEMBER", url="u3")
    scs, _ = extract_issue(7, "t", [body, other, reply], [], "after_merge", "click", TAGS, "reporter")
    by_origin = {s.extraction["origin"]: s for s in scs}
    assert not by_origin["report"].extraction.get("disputed")
    assert by_origin["comment"].extraction.get("disputed")
    assert stance(doc("`default=False` was never intended to be valid there.", assoc="MEMBER"))["disputes_expected"]
    assert stance(doc("Fixed by #30"))["fixed_by"] == [30]


def test_missing_information_gives_questions():
    scs, _ = extract_issue(9, "it broke", [doc("It broke after upgrading. Please fix.")], [], "after_merge", "pkg", TAGS, "reporter")
    assert scs[0].extraction["template"] is None and scs[0].questions


def test_records_and_tables_for_non_python_projects():
    body = doc('Load this:\n```json\n{"_id": 1, "d": {"$date": null}}\n{"_id": 3, "d": 5}\n```\n\n| Record | Stored |\n| --- | --- |\n'
               '| `{"$date": null}` | a plain object |\n')
    scs = record_scenarios(5, "t", body, "after_merge", [], [], [])
    assert len(scs) == 2 and scs[0].observed and scs[0].extraction["template"] is None and not scs[1].observed


def test_script_calls_loops_comments_and_arrows():
    code = ('import humanize\nfor f in (humanize.naturaltime, humanize.naturaldelta):\n    for v in (float("inf"), 3):\n'
            '        print(f(v))\nhumanize.precisedelta(datetime.timedelta(seconds=-90))\n# \'1 minute and 30 seconds\'\n')
    calls = script_calls(code, "humanize")
    names = {(c.function, repr(c.args)) for c in calls}
    assert ("naturaltime", repr([{"float": "inf"}])) in names and ("naturaldelta", repr([{"lit": 3}])) in names
    pd = next(c for c in calls if c.function == "precisedelta")
    assert pd.args == [{"timedelta": {"seconds": -90}}] and pd.observed == {"value": "1 minute and 30 seconds"}
    arrows = arrow_claims("```\nnaturaltime inf -> OverflowError cannot convert\nnaturaltime nan -> 'nan'\n```")
    assert arrows[("naturaltime", repr([{"float": "inf"}]))] == {"exception": "OverflowError"}


def test_parametrize_rows_added_by_the_pr_with_frozen_clock():
    src = ('import datetime as dt\nimport humanize\nimport pytest\nfrom freezegun import freeze_time\nFROZEN = "2010-02-02"\n'
           'with freeze_time(FROZEN):\n    NOW = dt.datetime.now()\n\n@freeze_time(FROZEN)\n@pytest.mark.parametrize(\n    "v, expected",\n    [\n'
           '        (NOW, "now"),\n        (NOW - dt.timedelta(seconds=1), "a second ago"),\n        (dt.datetime(9999, 12, 31), "far"),\n    ],\n)\n'
           'def test_nt(v, expected):\n    assert humanize.naturaltime(v) == expected\n')
    cases, controls = parametrize_cases(src, {15}, "humanize")
    assert [c.args for c in cases] == [[{"datetime": [9999, 12, 31]}]] and cases[0].expected == {"value": "far"}
    assert cases[0].clock == "2010-02-02T00:00:00" and controls[0].args == [{"clock_offset": {"seconds": 0}}]
    assert added_line_numbers("@@ -1,2 +1,3 @@\n a\n+b\n c") == {2}


def test_references_and_permalinks():
    refs = explicit_references("Fixes #12. See #13 and https://github.com/o/r/issues/14, not https://github.com/x/y/issues/15", "o", "r")
    assert refs == {12: "closing keyword", 13: "mention", 14: "mention"}
    links = permalinks("[x](https://github.com/o/r/blob/0123456789abcdef0123456789abcdef01234567/a.py#L3-L5) "
                       "https://github.com/o/r/blob/main/a.py#L1")
    assert len(links) == 1  # branch links are ignored because they move


def test_production_code_has_no_case_specific_issue_numbers():
    import re
    src = Path(__file__).resolve().parents[1] / "src" / "regression_replay" / "investigate"
    numbers = r"\b(3030|3024|3025|3050|3054|3085|479|524|534|231|216)\b"
    for path in src.glob("*.py"):
        assert not re.search(numbers, path.read_text(encoding="utf-8")), f"{path.name} mentions a demo case number"
    assert "labels.json" not in "".join(p.read_text(encoding="utf-8") for p in src.glob("*.py"))
