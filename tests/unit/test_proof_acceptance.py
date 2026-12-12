"""Acceptance table for claim proof (FIXTURES: isolated two-revision repositories, real pytest, no container).

Each case builds a temporary Git repository with a baseline and a candidate commit, runs the selected test with real
pytest twice per side, validates every JUnit XML report with the live runner's ``validate_side``, decides with the
live ``decide`` against the approved attempt, saves the run folder and recomputes the verdict offline with
``recheck_attempt``. The reported input is also called directly on both revisions; that direct call is the ground
truth each verdict must agree with. These are fixture cases, never upstream evidence.
"""
from __future__ import annotations

import pytest

from regression_replay.models import Claim, Observation
from regression_replay.recheck import SourceStore, recheck_attempt
from regression_replay.verify import ApprovedScope, decide
from tests.fixtures import pyrepo


def cafe(menu: dict | None = None, brews: dict | None = None, total: int = 500) -> str:
    """Production code for one revision: a lookup table, so each input's result is set independently."""
    return (f"MENU = {menu or {}!r}\nBREWS = {brews or {}!r}\n\n\n"
            "def drink(flavour):\n    return MENU.get(flavour, 'water')\n\n\n"
            "def brew(leaf):\n    return BREWS.get(leaf, 'hot water')\n\n\n"
            f"def calculate_total():\n    return {total!r}\n")


def source_of(body: str) -> str:
    return "from cafe import brew, calculate_total, drink  # noqa: F401\n\n\n" + body


def legacy_claim(title: str, symptom: str, trigger: str, expected: str, fragments: list[str],
                 observable: str = "assertion_mismatch") -> Claim:
    """A claim in the schema before typed proof conditions: text fragments quoted from the report."""
    return Claim.model_validate({
        "repository": "fixture/cafe", "source_url": "https://example.invalid/fixture/cafe/issues/1",
        "issue_title": title, "reported_symptom": symptom, "triggering_input": trigger,
        "expected_behavior": expected, "observable_assertion": expected, "out_of_scope": ["other inputs"],
        "expected_failure": {"observable": observable, "conditions": [
            {"kind": "input", "describe": "the reported input", "any_of": fragments}]}})


def typed_claim(title: str, symptom: str, quote: str, expected_text: str, callable_: str, args: list,
                expected: dict, reported: dict | None = None, exact: bool = True,
                observable: str = "assertion_mismatch") -> Claim:
    """A claim with typed proof conditions (rules v3). ``args``: [(position or keyword, literal)]."""
    arguments = [{"position": k, "value": v} if isinstance(k, int) else {"keyword": k, "value": v} for k, v in args]
    return Claim.model_validate({
        "repository": "fixture/cafe", "source_url": "https://example.invalid/fixture/cafe/issues/2",
        "issue_title": title, "reported_symptom": symptom, "triggering_input": quote,
        "expected_behavior": expected_text, "observable_assertion": expected_text, "out_of_scope": ["other inputs"],
        "expected_failure": {"observable": observable},
        "proof": {"input": {"callable": callable_, "arguments": arguments, "exact": exact, "quote": quote},
                  "expected": expected, **({"symptom": reported} if reported else {})}})


def scenario(tmp_path, baseline: str, candidate: str, test_source: str, test_name: str, claim: Claim,
             repeats: int = 2, edit=None):
    """Replay, decide live, save, recompute offline. ``edit(fx, runs)`` may add recorded observations first."""
    fx = pyrepo.build(tmp_path, baseline, candidate, test_source)
    runs, xmls = pyrepo.replay(fx, tmp_path, claim, test_name, repeats)
    if edit is not None:
        runs = edit(fx, runs)
    plan, attempt = pyrepo.plan_for(fx, claim, test_name, run_id=f"fixture-{test_name}", repeats=repeats)
    live = decide(claim, runs, ApprovedScope.from_plan(plan, attempt, test_source=fx.test_source))
    run_dir, sources = pyrepo.save(tmp_path / "saved", fx, plan, attempt, runs, xmls, live.to_dict())
    offline = recheck_attempt(run_dir, 1, SourceStore(sources))
    assert not offline.integrity, offline.integrity
    return fx, runs, live, offline


# ------------------------------------------------------------------------------------------ 1. a different input
@pytest.mark.parametrize("fn,reported,changed,wrong", [
    ("drink", "iced tea", "mint", "lukewarm"),
    ("brew", "green tea", "jasmine", "tepid"),
])
@pytest.mark.parametrize("schema", ["legacy", "typed"])
def test_unchanged_reported_input_is_not_verified_by_a_test_of_another_input(tmp_path, fn, reported, changed, wrong,
                                                                              schema):
    table = "menu" if fn == "drink" else "brews"
    base = cafe(**{table: {changed: reported, reported: wrong}})
    cand = cafe(**{table: {changed: "fresh " + changed, reported: wrong}})
    source = source_of(f"def test_changed():\n    assert {fn}({changed!r}) != {reported!r}\n")
    args = (f'{fn}("{reported}") returns the wrong drink', f'{fn}("{reported}") returns "{wrong}".', f'{fn}("{reported}")',
            f'{fn}("{reported}") returns "{reported}".')
    claim = legacy_claim(*args, [reported]) if schema == "legacy" else \
        typed_claim(*args, fn, [(0, f'"{reported}"')], {"kind": "equals", "value": f'"{reported}"'})
    fx, runs, live, offline = scenario(tmp_path, base, cand, source, "test_changed", claim)
    # ground truth: the reported input gives the same wrong result on both revisions
    truth = {side: pyrepo.call(fx, tmp_path, side, f"cafe.{fn}({reported!r})") for side in ("baseline", "candidate")}
    assert truth["baseline"] == truth["candidate"] == repr(wrong)
    assert [r.status for r in runs] == ["failed", "passed", "failed", "passed"]
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons
    if schema == "typed":
        assert f"str {changed!r}, not str {reported!r}" in live.reasons[0]
        assert live.proof[0]["step"] == "input" and live.proof[0]["status"] == "contradicted"


# ------------------------------------------------------------------------------------------ 2. whitespace matters
@pytest.mark.parametrize("schema", ["legacy", "typed"])
def test_quoted_value_is_not_matched_to_the_same_letters_with_a_space(tmp_path, schema):
    base = cafe({"a b": "cold water", "ab": "cold water"})
    cand = cafe({"a b": "hot chocolate", "ab": "cold water"})
    source = source_of('def test_spaced():\n    assert drink("a b") != "cold water"\n')
    args = ('drink("ab") is wrong', 'drink("ab") returns "cold water".', 'drink("ab")', 'drink("ab") returns "hot chocolate".')
    claim = legacy_claim(*args, ['"ab"']) if schema == "legacy" else \
        typed_claim(*args, "drink", [(0, '"ab"')], {"kind": "equals", "value": '"hot chocolate"'})
    fx, _, live, offline = scenario(tmp_path, base, cand, source, "test_spaced", claim)
    assert pyrepo.call(fx, tmp_path, "baseline", "cafe.drink('ab')") == \
        pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('ab')") == "'cold water'"
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons
    if schema == "typed":
        assert "str 'a b', not str 'ab'" in live.reasons[0]


# ------------------------------------------------------------------------------------------ 3. message only
@pytest.mark.parametrize("schema", ["legacy", "typed"])
def test_value_only_in_the_assertion_message_is_not_the_input(tmp_path, schema):
    base = cafe({"mint": "iced tea", "lemon tea": "iced tea"})
    cand = cafe({"mint": "fresh mint", "lemon tea": "iced tea"})
    source = source_of('def test_described():\n    assert drink("mint") != "iced tea", "lemon tea"\n')
    args = ('drink("lemon tea") is wrong', 'drink("lemon tea") returns "iced tea".', 'drink("lemon tea")',
            'drink("lemon tea") returns "lemon tea".')
    claim = legacy_claim(*args, ["lemon tea"]) if schema == "legacy" else \
        typed_claim(*args, "drink", [(0, '"lemon tea"')], {"kind": "equals", "value": '"lemon tea"'})
    fx, _, live, offline = scenario(tmp_path, base, cand, source, "test_described", claim)
    assert pyrepo.call(fx, tmp_path, "baseline", "cafe.drink('lemon tea')") == \
        pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('lemon tea')")
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons
    if schema == "typed":
        assert "str 'mint', not str 'lemon tea'" in live.reasons[0]


# ------------------------------------------------------------------------------------------ 4-6. mint tea must be fresh
MINT_BASE = cafe({"mint tea": "iced tea"})
MINT_WARM = cafe({"mint tea": "warm"})
MINT_FRESH = cafe({"mint tea": "fresh"})
MINT = ('drink("mint tea") returns the wrong drink', 'drink("mint tea") returns "iced tea".', 'drink("mint tea")',
        'drink("mint tea") returns "fresh".')


def mint_claim(schema: str = "typed") -> Claim:
    if schema == "legacy":
        return legacy_claim(*MINT, ["mint tea"])
    return typed_claim(*MINT, "drink", [(0, '"mint tea"')], {"kind": "equals", "value": '"fresh"'},
                       reported={"kind": "equals", "value": '"iced tea"'})


@pytest.mark.parametrize("schema", ["legacy", "typed"])
@pytest.mark.parametrize("check", ['drink("mint tea") != "iced tea"', 'drink("mint tea") in ["fresh", "warm"]'])
def test_a_weaker_passing_assertion_cannot_certify_the_required_value(tmp_path, check, schema):
    source = source_of(f"def test_mint():\n    assert {check}\n")
    fx, runs, live, offline = scenario(tmp_path, MINT_BASE, MINT_WARM, source, "test_mint", mint_claim(schema))
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')") == "'warm'"  # not fresh
    assert [r.status for r in runs] == ["failed", "passed", "failed", "passed"]
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons
    if schema == "typed":
        outcome = live.proof[3]
        assert outcome["step"] == "outcome" and outcome["status"] == "undetermined"
        assert "does not entail returns \"fresh\"" in outcome["reason"] and live.missing_evidence


@pytest.mark.parametrize("check", ['drink("mint tea") != "iced tea"', 'drink("mint tea") in ["fresh", "warm"]'])
def test_a_direct_observation_of_the_wrong_value_reports_the_failure(tmp_path, check):
    """The weak test passes, but the runner also recorded a direct call of the reported input on the candidate."""
    source = source_of(f"def test_mint():\n    assert {check}\n")

    def observe(fx, runs):
        seen = pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')")
        obs = Observation(callable="drink", arguments=["'mint tea'"], outcome="returned", value=seen,
                          source="direct probe: fixture subprocess call of cafe.drink('mint tea') on the candidate")
        return [r.model_copy(update={"observations": [obs]}) if r.side == "candidate" else r for r in runs]

    _, _, live, offline = scenario(tmp_path, MINT_BASE, MINT_WARM, source, "test_mint", mint_claim(), edit=observe)
    assert live.verdict == offline.verdict == "STILL_FAILING", live.reasons
    assert "returned str 'warm'" in " ".join(live.reasons) and "direct probe" in live.proof[3]["evidence"]


@pytest.mark.parametrize("schema", ["legacy", "typed"])
def test_exact_equality_reports_the_actual_mismatch_when_the_fix_is_wrong(tmp_path, schema):
    source = source_of('def test_mint_exact():\n    assert drink("mint tea") == "fresh"\n')
    fx, _, live, offline = scenario(tmp_path, MINT_BASE, MINT_WARM, source, "test_mint_exact", mint_claim(schema))
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')") == "'warm'"
    if schema == "legacy":  # no typed outcome: abstains and says what to add
        assert live.verdict == offline.verdict == "UNVERIFIED" and "[proof.expected]" in live.reasons[0]
        return
    assert live.verdict == offline.verdict == "STILL_FAILING", live.reasons
    assert "'warm'" in " ".join(live.reasons) and "'iced tea'" in " ".join(live.reasons)


@pytest.mark.parametrize("check", ['drink("mint tea") == "fresh"', '"fresh" == drink("mint tea")'])
def test_exact_equality_verifies_the_corrected_candidate(tmp_path, check):
    source = source_of(f"def test_mint_exact():\n    assert {check}\n")
    fx, runs, live, offline = scenario(tmp_path, MINT_BASE, MINT_FRESH, source, "test_mint_exact", mint_claim())
    assert pyrepo.call(fx, tmp_path, "baseline", "cafe.drink('mint tea')") == "'iced tea'"
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')") == "'fresh'"
    assert live.verdict == offline.verdict == "VERIFIED", live.reasons
    assert offline.approved_claim and [s["status"] for s in live.proof] == ["established"] * 5
    assert "returned str 'iced tea'" in live.proves[0] and "MINT" not in live.proves[0]
    assert MINT[3] not in live.proves[0]  # the claim's prose is never copied into what is proved


def test_the_legacy_claim_abstains_where_the_typed_claim_verifies(tmp_path):
    source = source_of('def test_mint_exact():\n    assert drink("mint tea") == "fresh"\n')
    _, _, live, _ = scenario(tmp_path, MINT_BASE, MINT_FRESH, source, "test_mint_exact", mint_claim("legacy"))
    assert live.verdict == "UNVERIFIED" and live.missing_evidence


# ------------------------------------------------------------------------------------------ 7. a different amount
@pytest.mark.parametrize("schema", ["legacy", "typed"])
def test_a_changed_total_is_never_verified_as_the_required_total(tmp_path, schema):
    source = source_of("def test_total():\n    assert calculate_total() != 500\n")
    args = ("calculate_total() returns the wrong payment", "calculate_total() returns 500.", "calculate_total()",
            "calculate_total() returns 1000.")
    claim = legacy_claim(*args, ["calculate_total()"]) if schema == "legacy" else \
        typed_claim(*args, "calculate_total", [], {"kind": "equals", "value": "1000"}, reported={"kind": "equals", "value": "500"})
    fx, runs, live, offline = scenario(tmp_path, cafe({}, total=500), cafe({}, total=750), source, "test_total", claim)
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.calculate_total()") == "750"
    # pytest writes no "AssertionError:" prefix for this assertion; the report's last line still names the type
    assert runs[0].outcomes[0].failure_type == "AssertionError"
    assert live.verdict != "VERIFIED" and offline.verdict != "VERIFIED", live.reasons
    if schema == "typed":
        assert live.verdict == "UNVERIFIED" and live.proof[1]["observed"] == "returned int 500"


# ------------------------------------------------------------------------------------------ further traps
def test_a_call_compared_with_another_call_proves_no_value(tmp_path):
    base, cand = cafe({"mint tea": "iced tea", "mint": "fresh"}), cafe({"mint tea": "fresh", "mint": "fresh"})
    source = source_of('def test_pair():\n    assert drink("mint tea") == drink("mint")\n')
    _, _, live, offline = scenario(tmp_path, base, cand, source, "test_pair", mint_claim())
    assert live.verdict == offline.verdict == "UNVERIFIED"
    assert "compared with another call" in live.proof[3]["reason"]


def test_an_exception_of_the_same_type_from_another_call_is_not_the_symptom(tmp_path):
    code = ("def drink(flavour):\n    if flavour == 'matcha':\n        raise ValueError('no matcha')\n    return 'water'\n\n\n"
            "def price(item):\n    raise ValueError('no price')\n\n\n"
            "def brew(leaf):\n    return leaf\n\n\ndef calculate_total():\n    return 0\n")
    fixed = code.replace("raise ValueError('no matcha')", "return 'green'").replace("raise ValueError('no price')",
                                                                                     "return 'green'")
    source = source_of('from cafe import price\n\n\ndef test_matcha():\n    assert price("matcha") == drink("matcha")\n')
    claim = typed_claim('drink("matcha") raises ValueError', 'drink("matcha") raises ValueError.', 'drink("matcha")',
                        'drink("matcha") returns a drink instead of raising ValueError.', "drink", [(0, '"matcha"')],
                        {"kind": "does_not_raise", "type": "ValueError"}, reported={"kind": "raises", "type": "ValueError"},
                        observable="exception_raised")
    fx, _, live, offline = scenario(tmp_path, code, fixed, source, "test_matcha", claim)
    assert pyrepo.call(fx, tmp_path, "baseline", "cafe.price('matcha')") == "raises ValueError"
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons
    assert "raised by price" in live.reasons[0]


def test_an_exception_raised_by_the_reported_call_verifies_its_absence_later(tmp_path):
    """The Humanize #479 shape on a fixture: the call raises at the baseline and returns at the candidate."""
    code = ("def drink(flavour):\n    if flavour == 'matcha':\n        raise OverflowError('too green')\n"
            "    return 'water'\n\n\ndef brew(leaf):\n    return leaf\n\n\ndef calculate_total():\n    return 0\n")
    fixed = code.replace("raise OverflowError('too green')", "return 'green'")
    source = source_of('@pytest.mark.parametrize("flavour, expected", [("water", "water"), ("matcha", "green")])\n'
                       'def test_matcha(flavour, expected):\n    assert drink(flavour) == expected\n').replace(
        "from cafe", "import pytest\nfrom cafe")
    claim = typed_claim('drink("matcha") raises OverflowError', 'drink("matcha") raises OverflowError.',
                        'drink("matcha")', 'drink("matcha") returns a drink instead of raising OverflowError.', "drink",
                        [(0, '"matcha"')], {"kind": "does_not_raise", "type": "OverflowError"},
                        reported={"kind": "raises", "type": "OverflowError"}, observable="exception_raised")
    fx, _, live, offline = scenario(tmp_path, code, fixed, source, "test_matcha[matcha-green]", claim)
    assert pyrepo.call(fx, tmp_path, "baseline", "cafe.drink('matcha')") == "raises OverflowError"
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('matcha')") == "'green'"
    assert live.verdict == offline.verdict == "VERIFIED", live.reasons
    assert "raised OverflowError" in live.proves[0] and "parametrize case 1" in live.proof[0]["reason"]


def test_an_assertion_that_was_never_reached_is_not_the_failure(tmp_path):
    base, cand = cafe({"mint": "iced tea", "mint tea": "iced tea"}), cafe({"mint": "fresh mint", "mint tea": "fresh"})
    source = source_of('def test_order():\n    assert drink("mint") == "fresh mint"\n'
                       '    assert drink("mint tea") == "fresh"\n')
    _, _, live, offline = scenario(tmp_path, base, cand, source, "test_order", mint_claim())
    assert live.verdict == offline.verdict == "UNVERIFIED"
    assert "never reached" in live.reasons[0]


def test_a_pass_after_skipping_the_relevant_branch_proves_nothing(tmp_path):
    base, cand = cafe({"mint": "iced tea", "mint tea": "iced tea"}), cafe({"mint": "fresh mint", "mint tea": "iced tea"})
    source = source_of('def test_branch():\n    if drink("mint") == "fresh mint":\n        return\n'
                       '    assert drink("mint tea") == "fresh"\n')
    fx, runs, live, offline = scenario(tmp_path, base, cand, source, "test_branch", mint_claim())
    assert [r.status for r in runs] == ["failed", "passed", "failed", "passed"]
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')") == "'iced tea'"  # still broken
    assert live.verdict == offline.verdict == "UNVERIFIED"
    assert "can return, raise or skip" in live.proof[3]["reason"]


def test_pass_pass_control_is_not_demonstrated(tmp_path):
    source = source_of('def test_control():\n    assert drink("mint tea") != "coffee"\n')
    _, _, live, offline = scenario(tmp_path, MINT_BASE, MINT_FRESH, source, "test_control", mint_claim())
    assert live.verdict == offline.verdict == "NOT_DEMONSTRATED"


def test_missing_or_duplicated_repeats_block_an_otherwise_complete_proof(tmp_path):
    source = source_of('def test_mint_exact():\n    assert drink("mint tea") == "fresh"\n')
    claim = mint_claim()
    fx = pyrepo.build(tmp_path, MINT_BASE, MINT_FRESH, source)
    runs, _ = pyrepo.replay(fx, tmp_path, claim, "test_mint_exact", 2)
    plan, attempt = pyrepo.plan_for(fx, claim, "test_mint_exact", run_id="fixture-repeats")
    scope = ApprovedScope.from_plan(plan, attempt, test_source=fx.test_source)
    assert decide(claim, runs, scope).verdict == "VERIFIED"
    missing = decide(claim, runs[:2], scope)
    assert missing.verdict == "UNVERIFIED" and "missing [2]" in " ".join(missing.reasons)
    duplicated = decide(claim, runs[:2] + runs[:2], scope)
    assert duplicated.verdict == "UNVERIFIED" and "duplicated" in " ".join(duplicated.reasons)
    no_source = decide(claim, runs, ApprovedScope.from_plan(plan, attempt))
    assert no_source.verdict == "UNVERIFIED" and "test source" in no_source.reasons[0]
    assert decide(claim, runs).verdict == "UNVERIFIED"  # no approved attempt, no positive verdict


def test_a_parametrized_multiline_check_with_a_local_and_a_fixture_verifies(tmp_path):
    source = source_of(
        "import pytest\n\nSUFFIX = ' tea'\n\n\n@pytest.fixture\ndef wanted():\n    return 'fresh'\n\n\n"
        "@pytest.mark.parametrize('leaf', ['green', 'mint'])\n"
        "def test_leaves(leaf, wanted):\n    name = 'mint tea'\n    assert (\n        drink(name)\n"
        "        == wanted\n    )\n")
    fx, _, live, offline = scenario(tmp_path, MINT_BASE, MINT_FRESH, source, "test_leaves[mint]", mint_claim())
    assert live.verdict == offline.verdict == "VERIFIED", live.reasons
    assert "local variable name" in live.proof[0]["reason"]


# ------------------------------------------------------------------------------------------ the saved report
def test_the_report_rechecks_a_v3_record_only_with_the_kept_source_and_shows_its_proof_chain(tmp_path):
    import shutil

    from regression_replay import report

    source = source_of('def test_mint_exact():\n    assert drink("mint tea") == "fresh"\n')
    claim = mint_claim()
    fx = pyrepo.build(tmp_path, MINT_BASE, MINT_FRESH, source)
    runs, xmls = pyrepo.replay(fx, tmp_path, claim, "test_mint_exact", 2)
    plan, attempt = pyrepo.plan_for(fx, claim, "test_mint_exact", run_id="fixture-report", repeats=2)
    live = decide(claim, runs, ApprovedScope.from_plan(plan, attempt, test_source=fx.test_source))
    run_dir, sources = pyrepo.save(tmp_path / "saved", fx, plan, attempt, runs, xmls, live.to_dict())
    assert live.verdict == "VERIFIED"
    assert not report.summarise(run_dir)["attempts"][0]["consistent"]  # no kept source: v3 cannot re-decide it
    shutil.copytree(sources, run_dir / "sources")  # what the runner now keeps next to each run
    s = report.summarise(run_dir)
    assert s["attempts"][0]["consistent"] and s["final_verdict"] == "VERIFIED"
    md, html = report.render_markdown(s), report.render_html(s)
    assert "**Proof chain (rules 3)**" in md and "- input: established." in md and "Proof chain (rules 3)</h3>" in html


# ------------------------------------------------------------------------------------------ a result held in a local
def _reasons(decision) -> str:
    return " ".join(decision.reasons + [s["reason"] for s in decision.proof])


@pytest.mark.parametrize("body", [
    'def test_held():\n    got = drink("mint tea")\n    assert got == "fresh"\n',
    'def test_held():\n    got = drink("mint tea")\n    other = brew("green tea")\n    assert got is not None\n'
    '    assert other\n    assert got == "fresh"\n',  # an unrelated call in between cannot change an immutable str
])
def test_a_result_held_in_a_local_and_checked_exactly_verifies(tmp_path, body):
    fx, _, live, offline = scenario(tmp_path, MINT_BASE, MINT_FRESH, source_of(body), "test_held", mint_claim())
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')") == "'fresh'"
    assert live.verdict == offline.verdict == "VERIFIED", _reasons(live)
    assert "local variable got" in live.proof[0]["reason"] and live.proof[1]["observed"] == "returned str 'iced tea'"


def test_a_result_held_in_a_local_reports_the_wrong_fix(tmp_path):
    source = source_of('def test_held():\n    got = drink("mint tea")\n    assert got == "fresh"\n')
    fx, _, live, offline = scenario(tmp_path, MINT_BASE, MINT_WARM, source, "test_held", mint_claim())
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')") == "'warm'"
    assert live.verdict == offline.verdict == "STILL_FAILING", _reasons(live)
    assert "'warm'" in " ".join(live.reasons)


def test_a_result_held_in_a_local_with_parametrize_and_a_fixture_verifies(tmp_path):
    source = source_of(
        "import pytest\n\n\n@pytest.fixture\ndef wanted():\n    return 'fresh'\n\n\n"
        "@pytest.mark.parametrize('leaf', ['green', 'mint tea'])\n"
        "def test_held(leaf, wanted):\n    got = drink(leaf)\n    assert got == wanted\n")
    base, cand = cafe({"mint tea": "iced tea", "green": "fresh"}), cafe({"mint tea": "fresh", "green": "fresh"})
    _, _, live, offline = scenario(tmp_path, base, cand, source, "test_held[mint tea]", mint_claim())
    assert live.verdict == offline.verdict == "VERIFIED", _reasons(live)
    assert "parametrize" in live.proof[0]["reason"]


@pytest.mark.parametrize("case,base,cand,body,claim_value,call,truth,reason", [
    ("reassigned", {"mint tea": "iced tea"}, {"mint tea": " fresh "},
     'def test_held():\n    got = drink("mint tea")\n    got = got.strip()\n    assert got == "fresh"\n',
     '"fresh"', "cafe.drink('mint tea')", "' fresh '", "assigned 2 times"),
    ("mutated", {"mint tea": ["iced tea"]}, {"mint tea": []},
     'def test_held():\n    got = drink("mint tea")\n    got.append("fresh")\n    assert got == ["fresh"]\n',
     '["fresh"]', "cafe.drink('mint tea')", "[]", "used at line 6"),
    ("inside an if", {"mint tea": "iced tea"}, {"mint tea": "fresh"},
     'def test_held():\n    if len("x"):\n        got = drink("mint tea")\n    assert got == "fresh"\n',
     '"fresh"', "cafe.drink('mint tea')", "'fresh'", "inside an if block"),
    ("another call", {"mint tea": "iced tea"}, {"mint tea": "iced tea"},
     'def test_held():\n    got = brew("mint tea")\n    assert got == "fresh"\n',
     '"fresh"', "cafe.drink('mint tea')", "'iced tea'", "does not call drink"),
    ("other arguments", {"mint tea": "iced tea", "mint": "iced tea"}, {"mint tea": "iced tea", "mint": "fresh"},
     'def test_held():\n    got = drink("mint")\n    assert got == "fresh"\n',
     '"fresh"', "cafe.drink('mint tea')", "'iced tea'", "str 'mint', not str 'mint tea'"),
])
def test_a_local_that_is_not_provably_the_reported_result_never_verifies(tmp_path, case, base, cand, body, claim_value,
                                                                         call, truth, reason):
    brews = {"mint tea": "iced tea"} if case != "another call" else None
    base_code = cafe(base, brews=brews if brews else {"mint tea": "iced tea"})
    cand_code = cafe(cand, brews=brews if brews else {"mint tea": "fresh"})
    claim = typed_claim("drink(\"mint tea\") returns the wrong drink", 'drink("mint tea") returns the wrong drink.',
                        'drink("mint tea")', f'drink("mint tea") returns {claim_value}.', "drink", [(0, '"mint tea"')],
                        {"kind": "equals", "value": claim_value})
    fx, runs, live, offline = scenario(tmp_path, base_code, cand_code, source_of(body), "test_held", claim)
    assert pyrepo.call(fx, tmp_path, "candidate", call) == truth  # ground truth for the reported call
    assert [r.status for r in runs] == ["failed", "passed", "failed", "passed"]
    assert live.verdict == offline.verdict == "UNVERIFIED", _reasons(live)
    assert reason in _reasons(live)
