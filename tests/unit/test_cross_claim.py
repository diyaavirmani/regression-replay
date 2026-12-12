"""Kestra MongoDB #216 / PR #231 has two symptoms: a null inside a wrapper and a null beside one.

Each recorded test supports only its own claim. These tests re-evaluate the two recorded attempts under each
claim (a retrospective diagnostic on saved observations, not four new executions) with the frozen rules v2 that fixed
it; rules v3 are checked on the same recordings in test_proof_upstream.py.
"""
import json
import tomllib
from pathlib import Path

import pytest

from regression_replay.models import Claim, SideRun
from regression_replay.rules_v2 import decide, match_failure

ROOT = Path(__file__).resolve().parents[2]
CLAIMS = {"inside": "kestra-231", "beside": "kestra-231-sibling"}
RECORDINGS = {"inside": "kestra-231-guided-20261204T093818Z-b4ddbe",
              "beside": "kestra-231-blind-sie-20261204T111441Z-096b44"}


def _claim(symptom: str) -> Claim:
    return Claim.model_validate(tomllib.loads((ROOT / "examples/cases" / f"{CLAIMS[symptom]}.claim.toml").read_text(encoding="utf-8")))


def _saved_runs(exercised: str) -> list[SideRun]:
    path = ROOT / "evidence" / RECORDINGS[exercised] / "attempt-1" / "attempt.json"
    return [SideRun.model_validate(x) for x in json.loads(path.read_text(encoding="utf-8"))["runs"]]


def _diagnostic(symptom: str, exercised: str) -> str:
    """The reviewer's diagnostic, verbatim: recompute each failed run's match under the claim, then decide."""
    claim = _claim(symptom)
    runs = _saved_runs(exercised)
    for r in runs:
        if r.status == "failed":
            r.failure_match, r.failure_match_reason = match_failure(claim.expected_failure, r.outcomes[0])
    return decide(claim, runs).verdict


def test_null_beside_claim_is_not_verified_by_the_null_inside_test():
    """The reverse mismatch: the sibling claim must not be verified by the test that exercised a null inside."""
    assert _diagnostic("beside", "inside") == "UNVERIFIED"


def test_null_inside_claim_is_not_verified_by_the_null_beside_test():
    assert _diagnostic("inside", "beside") == "UNVERIFIED"


def test_null_inside_claim_is_verified_by_its_own_test():
    assert _diagnostic("inside", "inside") == "VERIFIED"


@pytest.mark.parametrize("flag", [True, False])
def test_decide_ignores_stale_failure_match_flags(flag):
    """A stored flag answers the claim it was computed for. decide must recompute it, whatever it says."""
    claim = _claim("beside")
    runs = _saved_runs("inside")
    for r in runs:
        if r.status == "failed":
            r.failure_match, r.failure_match_reason = flag, "stale flag from another claim"
    assert decide(claim, runs).verdict == "UNVERIFIED"
