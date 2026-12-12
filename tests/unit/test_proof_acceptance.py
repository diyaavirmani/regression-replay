"""Acceptance table for claim proof (FIXTURES: isolated two-revision repositories, real pytest, no container).

Each case builds a temporary Git repository with a baseline and a candidate commit, runs the selected test with real
pytest twice per side, validates every JUnit XML report with the live runner's ``validate_side``, decides with the
live ``decide`` against the approved attempt, saves the run folder and recomputes the verdict offline with
``recheck_attempt``. The reported input is also called directly on both revisions; that direct call is the ground
truth each verdict must agree with. These are fixture cases, never upstream evidence.
"""
from __future__ import annotations

import pytest

from regression_replay.models import Claim
from regression_replay.recheck import SourceStore, recheck_attempt
from regression_replay.verify import ApprovedScope, decide
from tests.fixtures import pyrepo


def cafe(menu: dict, brews: dict | None = None, total: int = 500) -> str:
    """Production code for one revision: a lookup table, so each input's result is set independently."""
    return (f"MENU = {menu!r}\nBREWS = {brews or {}!r}\n\n\n"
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


def scenario(tmp_path, baseline: str, candidate: str, test_source: str, test_name: str, claim: Claim,
             repeats: int = 2):
    fx = pyrepo.build(tmp_path, baseline, candidate, test_source)
    runs, xmls = pyrepo.replay(fx, tmp_path, claim, test_name, repeats)
    plan, attempt = pyrepo.plan_for(fx, claim, test_name, run_id=f"fixture-{test_name}", repeats=repeats)
    live = decide(claim, runs, ApprovedScope.from_plan(plan, attempt))
    run_dir, sources = pyrepo.save(tmp_path / "saved", fx, plan, attempt, runs, xmls, live.to_dict())
    offline = recheck_attempt(run_dir, 1, SourceStore(sources))
    assert not offline.integrity, offline.integrity
    return fx, runs, live, offline


# ------------------------------------------------------------------------------------------ 1. a different input
@pytest.mark.parametrize("fn,reported,changed,wrong", [
    ("drink", "iced tea", "mint", "lukewarm"),
    ("brew", "green tea", "jasmine", "tepid"),
])
def test_unchanged_reported_input_is_not_verified_by_a_test_of_another_input(tmp_path, fn, reported, changed, wrong):
    table = "menu" if fn == "drink" else "brews"
    base = cafe(**{table: {changed: reported, reported: wrong}})
    cand = cafe(**{table: {changed: "fresh " + changed, reported: wrong}})
    source = source_of(f"def test_changed():\n    assert {fn}({changed!r}) != {reported!r}\n")
    claim = legacy_claim(f'{fn}("{reported}") returns the wrong drink', f'{fn}("{reported}") returns "{wrong}".',
                         f'{fn}("{reported}")', f'{fn}("{reported}") returns "{reported}".', [reported])
    fx, runs, live, offline = scenario(tmp_path, base, cand, source, "test_changed", claim)
    # ground truth: the reported input gives the same wrong result on both revisions
    truth = {side: pyrepo.call(fx, tmp_path, side, f"cafe.{fn}({reported!r})") for side in ("baseline", "candidate")}
    assert truth["baseline"] == truth["candidate"] == repr(wrong)
    assert [r.status for r in runs] == ["failed", "passed", "failed", "passed"]
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons


# ------------------------------------------------------------------------------------------ 2. whitespace matters
def test_quoted_value_is_not_matched_to_the_same_letters_with_a_space(tmp_path):
    base = cafe({"a b": "cold water", "ab": "cold water"})
    cand = cafe({"a b": "hot chocolate", "ab": "cold water"})
    source = source_of('def test_spaced():\n    assert drink("a b") != "cold water"\n')
    claim = legacy_claim('drink("ab") is wrong', 'drink("ab") returns "cold water".', 'drink("ab")',
                         'drink("ab") returns "hot chocolate".', ['"ab"'])
    fx, _, live, offline = scenario(tmp_path, base, cand, source, "test_spaced", claim)
    assert pyrepo.call(fx, tmp_path, "baseline", "cafe.drink('ab')") == \
        pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('ab')") == "'cold water'"
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons


# ------------------------------------------------------------------------------------------ 3. message only
def test_value_only_in_the_assertion_message_is_not_the_input(tmp_path):
    base = cafe({"mint": "iced tea", "lemon tea": "iced tea"})
    cand = cafe({"mint": "fresh mint", "lemon tea": "iced tea"})
    source = source_of('def test_described():\n    assert drink("mint") != "iced tea", "lemon tea"\n')
    claim = legacy_claim('drink("lemon tea") is wrong', 'drink("lemon tea") returns "iced tea".',
                         'drink("lemon tea")', 'drink("lemon tea") returns "lemon tea".', ["lemon tea"])
    fx, _, live, offline = scenario(tmp_path, base, cand, source, "test_described", claim)
    assert pyrepo.call(fx, tmp_path, "baseline", "cafe.drink('lemon tea')") == \
        pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('lemon tea')")
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons


# ------------------------------------------------------------------------------------------ 4. weak assertions
MINT_BASE = cafe({"mint tea": "iced tea"})
MINT_WARM = cafe({"mint tea": "warm"})
MINT_FRESH = cafe({"mint tea": "fresh"})


def mint_claim() -> Claim:
    return legacy_claim('drink("mint tea") returns the wrong drink', 'drink("mint tea") returns "iced tea".',
                        'drink("mint tea")', 'drink("mint tea") returns "fresh".', ["mint tea"])


@pytest.mark.parametrize("check", ['drink("mint tea") != "iced tea"', 'drink("mint tea") in ["fresh", "warm"]'])
def test_a_weaker_passing_assertion_cannot_certify_the_required_value(tmp_path, check):
    source = source_of(f"def test_mint():\n    assert {check}\n")
    fx, runs, live, offline = scenario(tmp_path, MINT_BASE, MINT_WARM, source, "test_mint", mint_claim())
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')") == "'warm'"  # not fresh
    assert [r.status for r in runs] == ["failed", "passed", "failed", "passed"]
    assert live.verdict == offline.verdict == "UNVERIFIED", live.reasons


# ------------------------------------------------------------------------------------------ 5. exact equality, still wrong
def test_exact_equality_reports_the_actual_mismatch_when_the_fix_is_wrong(tmp_path):
    source = source_of('def test_mint_exact():\n    assert drink("mint tea") == "fresh"\n')
    fx, _, live, offline = scenario(tmp_path, MINT_BASE, MINT_WARM, source, "test_mint_exact", mint_claim())
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.drink('mint tea')") == "'warm'"
    assert live.verdict == offline.verdict == "STILL_FAILING", live.reasons
    assert "'warm'" in " ".join(live.reasons) and "'iced tea'" in " ".join(live.reasons)


# ------------------------------------------------------------------------------------------ 7. a different amount
def test_a_changed_total_is_never_verified_as_the_required_total(tmp_path):
    source = source_of("def test_total():\n    assert calculate_total() != 500\n")
    claim = legacy_claim("calculate_total() returns the wrong payment", "calculate_total() returns 500.",
                         "calculate_total()", "calculate_total() returns 1000.", ["calculate_total()"])
    fx, runs, live, offline = scenario(tmp_path, cafe({}, total=500), cafe({}, total=750), source, "test_total", claim)
    assert pyrepo.call(fx, tmp_path, "candidate", "cafe.calculate_total()") == "750"
    # pytest writes no "AssertionError:" prefix for this assertion; the report's last line still names the type
    assert runs[0].outcomes[0].failure_type == "AssertionError"
    assert live.verdict != "VERIFIED" and offline.verdict != "VERIFIED", live.reasons
