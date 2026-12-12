"""The rules v2 decision table (frozen in rules_v2.py; rules v3 are covered by test_proof_*.py). Rankers and models are
not inputs to ``decide``."""
import inspect

from regression_replay import verify
from regression_replay.rules_v2 import decide
from tests.conftest import make_claim, side


def test_verified_when_baseline_fails_for_claimed_reason_and_candidate_passes(claim):
    d = decide(claim, [side("baseline", "failed", True), side("candidate", "passed")])
    assert d.verdict == "VERIFIED"
    assert d.proves and "server behaviour" in d.does_not_prove


def test_not_demonstrated_when_both_pass(claim):
    d = decide(claim, [side("baseline", "passed"), side("candidate", "passed")])
    assert d.verdict == "NOT_DEMONSTRATED"
    assert not d.proves


def test_still_failing_when_both_show_the_symptom(claim):
    assert decide(claim, [side("baseline", "failed", True), side("candidate", "failed", True)]).verdict == "STILL_FAILING"


def test_possible_regression_when_only_candidate_shows_the_symptom(claim):
    assert decide(claim, [side("baseline", "passed"), side("candidate", "failed", True)]).verdict == "POSSIBLE_REGRESSION"


def test_baseline_failure_for_another_reason_is_unverified(claim):
    d = decide(claim, [side("baseline", "failed", False), side("candidate", "passed")])
    assert d.verdict == "UNVERIFIED"
    assert "not for the claimed reason" in d.reasons[0]


def test_candidate_failing_for_another_reason_after_a_pass_is_unverified(claim):
    assert decide(claim, [side("baseline", "passed"), side("candidate", "failed", False)]).verdict == "UNVERIFIED"


def test_invalid_side_makes_everything_unverified(claim):
    bad = side("baseline", "invalid", problems=["missing JUnit XML: the runner produced no machine-readable result"])
    d = decide(claim, [bad, side("candidate", "passed")])
    assert d.verdict == "UNVERIFIED"
    assert "missing JUnit XML" in d.reasons[0]


def test_hash_mismatch_is_unverified(claim):
    d = decide(claim, [side("baseline", "failed", True, sha="a" * 64), side("candidate", "passed", sha="b" * 64)])
    assert d.verdict == "UNVERIFIED"
    assert "hash mismatch" in d.reasons[0]


def test_different_selectors_are_unverified(claim):
    d = decide(claim, [side("baseline", "failed", True), side("candidate", "passed", selector="pkg.FooTest.other")])
    assert d.verdict == "UNVERIFIED"


def test_inconsistent_repeats_are_unverified(claim):
    runs = [side("baseline", "failed", True, repeat=1), side("candidate", "passed", repeat=1),
            side("baseline", "passed", repeat=2), side("candidate", "passed", repeat=2)]
    d = decide(claim, runs)
    assert d.verdict == "UNVERIFIED"
    assert "inconsistent" in d.reasons[0]


def test_one_side_missing_is_unverified(claim):
    assert decide(claim, [side("baseline", "failed", True)]).verdict == "UNVERIFIED"


def test_clarification_withholds_a_verdict():
    claim = make_claim(clarification_required="Which input triggers the error?")
    d = decide(claim, [side("baseline", "failed", True), side("candidate", "passed")])
    assert d.verdict == "UNVERIFIED"


def test_decide_takes_no_ranking_or_model_input():
    assert list(inspect.signature(decide).parameters) == ["claim", "runs", "scope"]
    assert list(inspect.signature(verify.decide).parameters) == ["claim", "runs", "scope"]
