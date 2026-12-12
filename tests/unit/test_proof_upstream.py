"""Rules v3 on saved upstream evidence (offline re-analysis, no new execution) and one labelled fixture.

UPSTREAM: Humanize #479 holdout and post-freeze runs, Kestra #216/#231 recordings, all re-parsed from committed XML.
FIXTURE: the naturaltime cross-input matrix at the end runs real pytest on a temporary repository.
"""
from __future__ import annotations

import importlib.util
import json
import tomllib
from pathlib import Path

import pytest

from regression_replay.models import Claim
from regression_replay.recheck import SourceStore, recheck_attempt
from tests.fixtures import pyrepo
from tests.unit.test_proof_acceptance import scenario, typed_claim

ROOT = Path(__file__).resolve().parents[2]
STORE = SourceStore(ROOT / "evidence" / "sources")
PROFILES = ROOT / "profiles"
HOLDOUT = ROOT / "evidence" / "humanize-479-holdout-bm25-20261204T104059Z-869338"
POSTFREEZE = ROOT / "evidence" / "humanize-479-postfreeze-sie-20261204T111453Z-2b17f1"
SPEC = json.loads((ROOT / "benchmarks" / "diagnostics.json").read_text(encoding="utf-8"))


def claim_file(path: str) -> Claim:
    return Claim.model_validate(tomllib.loads((ROOT / path).read_text(encoding="utf-8")))


# ------------------------------------------------------------------------------------------ Humanize #479 / #524
@pytest.mark.parametrize("run", [HOLDOUT, POSTFREEZE])
def test_humanize_479_still_verifies_under_v3_with_its_saved_evidence(run):
    r = recheck_attempt(run, 1, STORE, profiles=PROFILES)
    assert not r.integrity and r.approved_claim and r.rules == "3"
    assert r.verdict == r.recorded_verdict == "VERIFIED", r.decision.reasons
    steps = {(s["step"], i): s for i, s in enumerate(r.decision.proof)}
    inp, failure, outcome = steps[("input", 0)], steps[("failure", 1)], steps[("outcome", 3)]
    assert "datetime datetime.datetime(9999, 12, 31, 0, 0)" in inp["reason"] and "parametrize case 29" in inp["reason"]
    assert "in naturaltime" in failure["evidence"] and failure["observed"] == "raised OverflowError"
    assert outcome["status"] == "established" and "does not raise OverflowError holds" in outcome["reason"]
    claim = claim_file("examples/cases/humanize-479.claim.toml")
    assert claim.observable_assertion not in " ".join(r.decision.proves)


def test_the_infinity_claim_never_verifies_the_saved_date_run_and_stays_unapproved():
    infinity = claim_file("examples/cases/humanize-524.claim.toml")
    for run in (HOLDOUT, POSTFREEZE):
        r = recheck_attempt(run, 1, STORE, claim=infinity, profiles=PROFILES)
        assert r.verdict == "UNVERIFIED" and not r.approved_claim
        assert r.kind.startswith("retrospective") and r.to_dict()["kind"] == r.kind
        assert "datetime datetime.datetime(9999, 12, 31, 0, 0), not float inf" in r.decision.reasons[0]
        approved = recheck_attempt(run, 1, STORE, profiles=PROFILES)
        assert approved.analysis_id != r.analysis_id  # a re-analysis has its own identity


ISSUE_524 = Path("/tmp/rr-1212/data/humanize-524-issue.json")  # read-only snapshot of the upstream issue


def test_the_infinity_claim_is_typed_and_grounded():
    infinity = claim_file("examples/cases/humanize-524.claim.toml")
    assert infinity.proof.input.callable == "naturaltime" and infinity.proof.input.exact
    assert infinity.proof.input.arguments[0].value == 'float("inf")'
    assert (infinity.proof.expected.kind, infinity.proof.expected.value) == ("equals", "'inf'")  # as naturaldelta
    assert (infinity.proof.symptom.kind, infinity.proof.symptom.type) == ("raises", "OverflowError")
    with pytest.raises(ValueError, match="not quoted verbatim"):
        Claim.model_validate(infinity.model_dump() | {"proof": infinity.proof.model_dump() | {
            "input": infinity.proof.input.model_dump() | {"quote": 'for v in (float( "inf"), float("nan")):'}}})


@pytest.mark.skipif(not ISSUE_524.is_file(), reason="the issue snapshot is kept outside the repository")
def test_the_infinity_claim_quotes_the_issue_snapshot_verbatim():
    issue = json.loads(ISSUE_524.read_text(encoding="utf-8"))
    infinity = claim_file("examples/cases/humanize-524.claim.toml")
    text = issue["title"] + "\n" + issue["body"].replace("\r\n", "\n")
    assert infinity.issue_title == issue["title"] and infinity.source_url == issue["html_url"]
    for quoted in (infinity.proof.input.quote, infinity.reported_symptom, infinity.triggering_input,
                   "naturaldelta inf -> 'inf'"):
        assert quoted in text, quoted


def test_the_humanize_diagnostic_matches_its_requirements():
    spec = SPEC["humanize-479"]
    assert spec["required_v3"] == {"date/date": "VERIFIED", "infinity/date": "UNVERIFIED"}


# ------------------------------------------------------------------------------------------ Kestra #216 / #231
KESTRA = SPEC["kestra-231"]


@pytest.mark.parametrize("cell", sorted(KESTRA["required_v3"]))
def test_kestra_matrix_under_v3_abstains_precisely_and_never_crosses(cell):
    claim_key, recording_key = cell.split("/")
    claim = claim_file(KESTRA["claims"][claim_key]["path"])
    run = ROOT / "evidence" / KESTRA["recordings"][recording_key]["run_id"]
    r = recheck_attempt(run, 1, STORE, claim=claim, profiles=PROFILES)
    assert not r.integrity and r.verdict == KESTRA["required_v3"][cell] == "UNVERIFIED"
    assert "no typed proof conditions" in r.decision.reasons[0] and r.decision.missing_evidence
    assert "java" in " ".join(r.decision.missing_evidence)


def test_kestra_history_keeps_its_three_distinct_claims_and_identities():
    """The guided original claim, the changed-first approved attempt and the later sibling claim stay distinct."""
    guided = ROOT / "evidence" / "kestra-231-guided-20261204T093818Z-b4ddbe"
    changed_first = ROOT / "evidence" / "kestra-231-blind-changed_first-20261204T101742Z-21b075"
    sibling = claim_file("examples/cases/kestra-231-sibling.claim.toml")
    original = recheck_attempt(guided, 1, STORE, profiles=PROFILES, rules="1")
    approved = recheck_attempt(changed_first, 1, STORE, profiles=PROFILES, rules="2")
    later = recheck_attempt(guided, 1, STORE, claim=sibling, profiles=PROFILES, rules="2")
    assert original.approved_claim and approved.approved_claim and not later.approved_claim
    assert len({original.claim_fingerprint, approved.claim_fingerprint, later.claim_fingerprint}) == 3
    assert (original.verdict, approved.verdict, later.verdict) == ("VERIFIED", "VERIFIED", "UNVERIFIED")
    # under rules v3 none of them is VERIFIED: the Java claims state no typed conditions
    for run, claim in ((guided, None), (changed_first, None), (guided, sibling)):
        r3 = recheck_attempt(run, 1, STORE, claim=claim, profiles=PROFILES)
        assert r3.verdict == "UNVERIFIED" and r3.approved_claim == (claim is None)


def test_recorded_verdicts_v1_v2_v3_table():
    data = json.loads((ROOT / "benchmarks" / "results" / "recheck.json").read_text(encoding="utf-8"))
    assert data["counts"]["recorded"] == {"NOT_DEMONSTRATED": 2, "UNVERIFIED": 2, "VERIFIED": 7}
    assert data["counts"]["recomputed"] == {"NOT_DEMONSTRATED": 2, "UNVERIFIED": 6, "VERIFIED": 3}
    assert data["counts"]["recomputed_v3"] == {"NOT_DEMONSTRATED": 2, "UNVERIFIED": 7, "VERIFIED": 2}
    v3_verified = sorted(r["run_id"] for r in data["attempts"] if r["v3"]["verdict"] == "VERIFIED")
    assert all(x.startswith("humanize-479") for x in v3_verified)
    assert all(r["v3"]["verdict"] != "VERIFIED" for r in data["attempts"] if r["control"])


# ------------------------------------------------------------------------------------------ Java, typed (synthetic)
def test_typed_java_claims_verify_their_own_synthetic_recording_only(tmp_path):
    spec = importlib.util.spec_from_file_location("synthetic", ROOT / "benchmarks" / "challenge" / "synthetic.py")
    synthetic = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(synthetic)
    built = synthetic.build(tmp_path)
    store = SourceStore(built["sources"])
    for cell, required in SPEC["synthetic"]["required_v3"].items():
        claim_key, recording_key = cell.split("/")
        r = recheck_attempt(built["runs"][recording_key], 1, store, claim=synthetic.typed_claims()[claim_key])
        assert not r.integrity and r.verdict == required, (cell, r.decision.reasons)
        if required == "UNVERIFIED":
            assert "exercised another input" in r.decision.reasons[0]


# ------------------------------------------------------------------------------------------ FIXTURE: cross-input matrix
NATURAL = ("import datetime\n\n\ndef naturaltime(value):\n"
           "    if isinstance(value, float):\n        return str(int(value))\n"
           "    if value.year > 9000:\n        {date}\n    return 'now'\n\n\n"
           "def drink(flavour):\n    return flavour\n\n\ndef brew(leaf):\n    return leaf\n\n\n"
           "def calculate_total():\n    return 0\n")
TESTS = {"date": "def test_date():\n    assert naturaltime(datetime(9999, 12, 31)) == 'far future'\n",
         "infinity": "def test_infinity():\n    assert naturaltime(float('inf')) == 'forever'\n"}
CLAIMS = {
    "date": ('naturaltime(datetime(9999, 12, 31)) raises OverflowError', 'naturaltime(datetime(9999, 12, 31)) raises OverflowError.',
             'naturaltime(datetime(9999, 12, 31))', 'It returns text instead of raising OverflowError.', "naturaltime",
             [(0, "datetime(9999, 12, 31)")]),
    "infinity": ('naturaltime(float("inf")) raises OverflowError', 'naturaltime(float("inf")) raises OverflowError.',
                 'naturaltime(float("inf"))', 'It returns text instead of raising OverflowError.', "naturaltime",
                 [(0, 'float("inf")')]),
}
REQUIRED = {"date/date": "VERIFIED", "date/infinity": "UNVERIFIED", "infinity/date": "UNVERIFIED",
            "infinity/infinity": "STILL_FAILING"}


@pytest.mark.parametrize("cell", sorted(REQUIRED))
def test_fixture_date_and_infinity_claims_never_cross(tmp_path, cell):
    claim_key, test_key = cell.split("/")
    base = NATURAL.format(date="raise OverflowError('date value out of range')")
    cand = NATURAL.format(date="return 'far future'")
    source = ("from datetime import datetime\n\nfrom cafe import naturaltime\n\n\n" + TESTS[test_key])
    claim = typed_claim(*CLAIMS[claim_key], {"kind": "does_not_raise", "type": "OverflowError"},
                        reported={"kind": "raises", "type": "OverflowError"}, observable="exception_raised")
    fx, _, live, offline = scenario(tmp_path, base, cand, source, f"test_{test_key}", claim)
    truth = {s: pyrepo.call(fx, tmp_path, s, "cafe.naturaltime(float('inf'))") for s in ("baseline", "candidate")}
    assert truth == {"baseline": "raises OverflowError", "candidate": "raises OverflowError"}
    assert live.verdict == offline.verdict == REQUIRED[cell], live.reasons
