"""Rules v2 (frozen in rules_v2.py): assertion-scoped conditions, recomputed matches, approved-attempt checks and the
offline re-check. Each re-check here passes ``rules="2"``; rules v3 are covered by test_proof_*.py.

Real recordings are re-evaluated from committed evidence (retrospective re-analysis, not new executions). Synthetic
cases are labelled as such. A verifier that rejects everything would fail the positive cases here.
"""
import importlib.util
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from regression_replay.models import Claim, ExpectedFailure, SideRun, digest
from regression_replay.recheck import SourceStore
from regression_replay.recheck import recheck_attempt as _recheck_attempt
from regression_replay.rules_v2 import assess_failure, decide
from regression_replay.verify import ApprovedScope
from tests.conftest import SHOWS_CLAIM, SHOWS_OTHER, failed_outcome, make_claim, side

ROOT = Path(__file__).resolve().parents[2]
STORE = SourceStore(ROOT / "evidence" / "sources")
SPEC = json.loads((ROOT / "benchmarks" / "diagnostics.json").read_text(encoding="utf-8"))
INSIDE_RUN = ROOT / "evidence" / "kestra-231-guided-20261204T093818Z-b4ddbe"
BESIDE_RUN = ROOT / "evidence" / "kestra-231-blind-sie-20261204T111441Z-096b44"
spec = importlib.util.spec_from_file_location("synthetic", ROOT / "benchmarks" / "challenge" / "synthetic.py")
synthetic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(synthetic)


def recheck_attempt(*args, **kwargs):
    """The re-check under the frozen rules v2, which these tests pin."""
    return _recheck_attempt(*args, rules="2", **kwargs)


def claim_file(path: str) -> Claim:
    return Claim.model_validate(tomllib.loads((ROOT / path).read_text(encoding="utf-8")))


# ------------------------------------------------------------------------------------------- the #231 matrix
@pytest.mark.parametrize("cell", sorted(SPEC["kestra-231"]["required"]))
def test_kestra_231_matrix_cell(cell):
    claim_key, recording_key = cell.split("/")
    claim = claim_file(SPEC["kestra-231"]["claims"][claim_key]["path"])
    run = ROOT / "evidence" / SPEC["kestra-231"]["recordings"][recording_key]["run_id"]
    result = recheck_attempt(run, 1, STORE, claim=claim, profiles=ROOT / "profiles")
    assert not result.integrity
    assert result.provenance == ["original JUnit XML"]
    assert result.verdict == SPEC["kestra-231"]["required"][cell], result.decision.reasons


def test_each_cross_pair_names_the_input_the_test_actually_exercised():
    beside = claim_file("examples/cases/kestra-231-sibling.claim.toml")
    r = recheck_attempt(INSIDE_RUN, 1, STORE, claim=beside, profiles=ROOT / "profiles")
    assert '{"_id": 2, "value": {"$date": null}}' in r.decision.reasons[0]
    assert "choose a test whose failing assertion exercises the claimed condition" in r.decision.next_action
    inside = claim_file("examples/cases/kestra-231.claim.toml")
    r = recheck_attempt(BESIDE_RUN, 1, STORE, claim=inside, profiles=ROOT / "profiles")
    assert '"$oid": "64b7f0a1c2d3e4f5a6b7c8d9", "x": null' in r.decision.reasons[0]


def test_frozen_sibling_claim_cannot_verify_anything_and_says_what_is_missing():
    frozen = claim_file("examples/cases/history/kestra-231-sibling.v1.claim.toml")
    for run in (INSIDE_RUN, BESIDE_RUN):
        r = recheck_attempt(run, 1, STORE, claim=frozen, profiles=ROOT / "profiles")
        assert r.verdict == "UNVERIFIED"
        assert r.decision.missing_evidence and "condition" in r.decision.missing_evidence[0]


def test_both_failing_lines_start_the_same_so_the_first_line_alone_cannot_decide():
    lines = set()
    for run in (INSIDE_RUN, BESIDE_RUN):
        record = json.loads((run / "attempt-1" / "attempt.json").read_text(encoding="utf-8"))
        lines.add(record["runs"][0]["outcomes"][0]["failing_line"])
    assert lines == {"var e = assertThrows("}


def test_the_sibling_method_also_holds_a_date_example_outside_the_failing_assertion():
    """A method-wide search for $date would wrongly tie the sibling test to the null-inside claim."""
    source = STORE.get("a6a1f73a7481f06b6affc81c6495f85981a63caa7d708b667d328ef92cda9a51")[0]
    method = source.split("void shouldFailWithRecordAndFieldWhenNullSitsNextToExtendedJsonWrapper()", 1)[1].split("@Test", 1)[0]
    assert "$date" in method
    r = recheck_attempt(BESIDE_RUN, 1, STORE, claim=claim_file("examples/cases/kestra-231.claim.toml"), profiles=ROOT / "profiles")
    assert "$date" not in r.assertion["statement"] and r.verdict == "UNVERIFIED"


# ------------------------------------------------------------------------------------------- generality
@pytest.mark.parametrize("cell", sorted(SPEC["synthetic"]["required"]))
def test_unrelated_synthetic_fixture(tmp_path, cell):
    built = synthetic.build(tmp_path)
    claim_key, recording_key = cell.split("/")
    r = recheck_attempt(built["runs"][recording_key], 1, SourceStore(built["sources"]), claim=synthetic.claims()[claim_key])
    assert not r.integrity
    assert r.verdict == SPEC["synthetic"]["required"][cell]


def test_synthetic_trap_a_method_wide_search_would_have_matched():
    method = synthetic.SOURCE.split("void rejectsUnitlessNumbers()", 1)[1]
    assert "-5s" in method  # the nested example; assertion-scoped matching ignores it (cell negative/unitless)


# ------------------------------------------------------------------------------------------- negative cases
def test_wrong_parameter_with_the_same_exception_does_not_match():
    """Same assertThrows, same exception, but the recorded parameter is $oid, not a wrapper the claim names."""
    record = json.loads((INSIDE_RUN / "attempt-1" / "attempt.json").read_text(encoding="utf-8"))
    outcome = SideRun.model_validate(record["runs"][0]).outcomes[0]
    source = STORE.get(record["runs"][0]["test_file_sha256"])[0]
    from regression_replay.assertion import assertion_evidence
    oid = outcome.model_copy(update={"failure_message": outcome.failure_message.replace("$date ==>", "$oid ==>")})
    oid = oid.model_copy(update={"assertion": assertion_evidence(oid, source)})
    assert oid.assertion.bindings == {"wrapper": "$oid"}
    inside = claim_file("examples/cases/kestra-231.claim.toml")
    result = assess_failure(inside.expected_failure, oid)
    assert result.matched is False and '{"$oid": null}' in result.reason


def test_unrelated_assertion_text_does_not_match():
    outcome = failed_outcome('{"rows": 7000}')
    assert assess_failure(make_claim().expected_failure, outcome).matched is False


def test_generic_words_alone_are_insufficient():
    outcome = failed_outcome('{"v": null}', message="warn ==> Expected java.lang.IllegalArgumentException to be "
                                                    "thrown, but nothing was thrown.")
    for words in (["null"], ["warn"], ["null", "warn"]):
        result = assess_failure(ExpectedFailure(observable="missing_exception", assertion_terms=words), outcome)
        assert result.matched is None and "generic" in result.reason


def test_a_named_production_exception_needs_no_extra_condition():
    """exception_raised is specific by itself; the Humanize holdout stays VERIFIED under rules v2."""
    r = recheck_attempt(ROOT / "evidence" / "humanize-479-holdout-bm25-20261204T104059Z-869338", 1, STORE, profiles=ROOT / "profiles")
    assert r.verdict == r.recorded_verdict == "VERIFIED"


def test_only_the_first_line_recorded_is_undetermined_not_a_match():
    beside = claim_file("examples/cases/kestra-231-sibling.claim.toml")
    record = json.loads((BESIDE_RUN / "attempt-1" / "attempt.json").read_text(encoding="utf-8"))
    outcome = SideRun.model_validate(record["runs"][0]).outcomes[0]  # saved outcome: first line only
    result = assess_failure(beside.expected_failure, outcome)
    assert result.matched is None and "first line" in result.missing[0]


def test_inconsistent_repeats_are_unverified():
    claim = make_claim()
    runs = [side("baseline", "failed", True, repeat=1), side("candidate", "passed", repeat=1),
            side("baseline", "failed", False, repeat=2), side("candidate", "passed", repeat=2)]
    d = decide(claim, runs)
    assert d.verdict == "UNVERIFIED" and "inconsistent" in d.reasons[0]


def test_failed_run_without_a_parsed_outcome_is_unverified():
    claim = make_claim()
    truncated = side("baseline", "failed", True).model_copy(update={"outcomes": []})
    assert decide(claim, [truncated, side("candidate", "passed")]).verdict == "UNVERIFIED"


def test_condition_fragments_must_be_quoted_from_the_report():
    with pytest.raises(ValidationError, match="not quoted from the report"):
        make_claim(conditions=[{"kind": "input", "describe": "copied from a test", "any_of": ["shouldFailWithRecord"]}])


def test_fingerprints_of_recorded_claims_are_unchanged():
    for plan_path in sorted((ROOT / "evidence").glob("*/plan.json")):
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        assert Claim.model_validate(plan["claim"]).fingerprint() == plan["claim_fingerprint"], plan_path


# ------------------------------------------------------------------------------------------- approved attempt
SCOPE = ApprovedScope(baseline="b" * 40, candidate="c" * 40, selector="pkg.FooTest.bar",
                      test_file="src/test/java/pkg/FooTest.java", test_file_sha256="t" * 64, overlay_digest=None,
                      image="img", repeats=2)


def pairs(n=2, **kw):
    return [r for i in range(1, n + 1) for r in (side("baseline", "failed", True, repeat=i, **kw), side("candidate", "passed", repeat=i, **kw))]


def test_full_approved_attempt_without_overlay_verifies():
    assert decide(make_claim(), pairs(), SCOPE).verdict == "VERIFIED"


def test_a_one_repeat_profile_is_not_held_to_two():
    scope = ApprovedScope(**{**SCOPE.__dict__, "repeats": 1})
    assert decide(make_claim(), pairs(1), scope).verdict == "VERIFIED"


def test_one_repeat_per_side_from_a_two_repeat_plan_is_rejected():
    d = decide(make_claim(), pairs(1), SCOPE)
    assert d.verdict == "UNVERIFIED" and "missing [2]" in " ".join(d.reasons)


@pytest.mark.parametrize("ids,expected", [([1, 1], "duplicated"), ([1, 3], "unexpected [3]")])
def test_duplicate_or_unexpected_repeat_ids_are_rejected(ids, expected):
    runs = [r for i in ids for r in (side("baseline", "failed", True, repeat=i), side("candidate", "passed", repeat=i))]
    d = decide(make_claim(), runs, SCOPE)
    assert d.verdict == "UNVERIFIED" and expected in " ".join(d.reasons)


def test_mixed_missing_and_present_overlay_digests_are_rejected():
    runs = pairs(overlay="o" * 64)
    runs[3] = runs[3].model_copy(update={"overlay_digest": None})
    d = decide(make_claim(), runs)
    assert d.verdict == "UNVERIFIED" and "missing on some runs" in " ".join(d.reasons)


@pytest.mark.parametrize("change", [{"image": "other"}, {"revision": "d" * 40}, {"sha": "x" * 64}])
def test_runs_outside_the_approved_attempt_are_rejected(change):
    assert decide(make_claim(), pairs(**change), SCOPE).verdict == "UNVERIFIED"


def test_existing_outcomes_still_work_with_the_scope():
    claim = make_claim()
    both_fail = [r for i in (1, 2) for r in (side("baseline", "failed", True, repeat=i), side("candidate", "failed", True, repeat=i))]
    assert decide(claim, both_fail, SCOPE).verdict == "STILL_FAILING"
    regress = [r for i in (1, 2) for r in (side("baseline", "passed", repeat=i), side("candidate", "failed", True, repeat=i))]
    assert decide(claim, regress, SCOPE).verdict == "POSSIBLE_REGRESSION"
    both_pass = [r for i in (1, 2) for r in (side("baseline", "passed", repeat=i), side("candidate", "passed", repeat=i))]
    assert decide(claim, both_pass, SCOPE).verdict == "NOT_DEMONSTRATED"
    assert SHOWS_CLAIM != SHOWS_OTHER


# ------------------------------------------------------------------------------------------- saved evidence
def copy_run(src: Path, tmp_path: Path) -> Path:
    dest = tmp_path / src.name
    shutil.copytree(src, dest)
    return dest


def test_swapped_claim_with_its_old_fingerprint_left_in_place_is_rejected(tmp_path):
    run = copy_run(INSIDE_RUN, tmp_path)
    plan = json.loads((run / "plan.json").read_text(encoding="utf-8"))
    sibling = claim_file("examples/cases/history/kestra-231-sibling.v1.claim.toml")
    plan["claim"] = sibling.model_dump(exclude={"expected_failure": {"conditions"}})  # claim_fingerprint left unchanged
    (run / "plan.json").write_text(json.dumps(plan), encoding="utf-8", newline="\n")
    r = recheck_attempt(run, 1, STORE, profiles=ROOT / "profiles")
    assert r.verdict == "UNVERIFIED" and any("claim changed after planning" in p for p in r.integrity)


def test_changed_plan_is_rejected(tmp_path):
    run = copy_run(INSIDE_RUN, tmp_path)
    plan = json.loads((run / "plan.json").read_text(encoding="utf-8"))
    plan["repeats"] = 3
    (run / "plan.json").write_text(json.dumps(plan), encoding="utf-8", newline="\n")
    r = recheck_attempt(run, 1, STORE, profiles=ROOT / "profiles")
    assert r.verdict == "UNVERIFIED" and any("repeats" in p for p in r.integrity)


def test_truncated_or_altered_xml_is_rejected(tmp_path):
    run = copy_run(INSIDE_RUN, tmp_path)
    xml = next((run / "attempt-1" / "baseline-1").rglob("*.xml"))
    xml.write_text(xml.read_text(encoding="utf-8")[:400], encoding="utf-8", newline="\n")
    r = recheck_attempt(run, 1, STORE, profiles=ROOT / "profiles")
    assert r.verdict == "UNVERIFIED" and any("recorded SHA-256" in p for p in r.integrity)
    xml.unlink()
    r = recheck_attempt(run, 1, STORE, profiles=ROOT / "profiles")
    assert any("is missing" in p for p in r.integrity)


def test_dropping_a_repeat_from_saved_evidence_is_caught(tmp_path):
    run = copy_run(INSIDE_RUN, tmp_path)
    path = run / "attempt-1" / "attempt.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["runs"] = [r for r in record["runs"] if r["repeat"] == 1]
    path.write_text(json.dumps(record), encoding="utf-8", newline="\n")
    r = recheck_attempt(run, 1, STORE, profiles=ROOT / "profiles")
    assert r.verdict == "UNVERIFIED" and "missing [2]" in " ".join(r.decision.reasons)


def test_altered_test_source_is_not_used(tmp_path):
    store = tmp_path / "sources"
    shutil.copytree(ROOT / "evidence" / "sources", store)
    path = next(store.glob("a6a1f73a*"))
    path.write_text(path.read_text(encoding="utf-8").replace("$oid", "$date"), encoding="utf-8", newline="\n")
    r = recheck_attempt(INSIDE_RUN, 1, SourceStore(store), profiles=ROOT / "profiles")
    assert r.verdict == "UNVERIFIED" and any("does not hash to its name" in p for p in r.integrity)


def test_every_recorded_attempt_passes_its_integrity_checks():
    for plan in sorted((ROOT / "evidence").glob("*/plan.json")):
        for attempt in sorted(plan.parent.glob("attempt-*/attempt.json")):
            r = recheck_attempt(plan.parent, int(attempt.parent.name.split("-")[1]), STORE, profiles=ROOT / "profiles")
            assert not r.integrity, (plan.parent.name, r.integrity)
            assert r.provenance == ["original JUnit XML"]


def test_stored_sources_hash_to_their_names():
    for path in (ROOT / "evidence" / "sources").glob("*.*"):
        if path.suffix in (".java", ".py"):
            assert digest(path.read_text(encoding="utf-8")) == path.stem


# ------------------------------------------------------------------------------------------- the one command
def _copy_tree(tmp_path: Path) -> Path:
    """The files benchmarks/recheck.py reads, copied so a corruption never touches the repository."""
    dest = tmp_path / "repo"
    for d in ("benchmarks", "examples", "profiles", "evidence/sources"):
        shutil.copytree(ROOT / d, dest / d, ignore=shutil.ignore_patterns("__pycache__", "pools"))
    for entry in json.loads((ROOT / "benchmarks" / "runs.json").read_text(encoding="utf-8"))["runs"]:
        shutil.copytree(ROOT / "evidence" / entry["run_id"], dest / "evidence" / entry["run_id"])
    return dest


def _run(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(root / "benchmarks" / "recheck.py")], capture_output=True, text=True, timeout=300, encoding="utf-8")


def test_offline_check_passes_on_committed_evidence_and_fails_on_each_corruption(tmp_path):
    root = _copy_tree(tmp_path)
    clean = _run(root)
    assert clean.returncode == 0, clean.stderr
    assert "Null beside  Null inside      VERIFIED     UNVERIFIED   UNVERIFIED" in clean.stdout
    assert "plain red-to-green 2/4" in clean.stdout and "plain red-to-green 1/3" in clean.stdout

    run = root / "evidence" / "kestra-208-blind-sie-20261204T111447Z-483061"
    xml = next((run / "attempt-1" / "candidate-2").rglob("*.xml"))
    original = xml.read_bytes()
    xml.write_bytes(original.replace(b"time=", b"time =", 1))
    broken = _run(root)
    assert broken.returncode == 1 and "recorded SHA-256" in broken.stderr
    xml.write_bytes(original)

    attempt = run / "attempt-1" / "attempt.json"
    saved = attempt.read_text(encoding="utf-8")
    record = json.loads(saved)
    record["decision"]["verdict"] = "NOT_DEMONSTRATED"
    attempt.write_text(json.dumps(record), encoding="utf-8", newline="\n")
    broken = _run(root)
    assert broken.returncode == 1 and "not reproduced by the rules it was recorded under" in broken.stderr
    attempt.write_text(saved, encoding="utf-8", newline="\n")

    sibling = root / "examples" / "cases" / "kestra-231-sibling.claim.toml"
    sibling.write_text((root / "examples" / "cases" / "history" / "kestra-231-sibling.v1.claim.toml").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    broken = _run(root)
    assert broken.returncode == 1 and "#231 diagnostic beside/beside: UNVERIFIED, required VERIFIED" in broken.stderr


def test_committed_recheck_artifact_is_current():
    spec_ = importlib.util.spec_from_file_location("recheck_cmd", ROOT / "benchmarks" / "recheck.py")
    mod = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(mod)
    data, failures = mod.compute()
    assert not failures
    assert json.loads((ROOT / "benchmarks" / "results" / "recheck.json").read_text(encoding="utf-8")) == json.loads(json.dumps(data))
    # the historical record is untouched: metrics.json still reports the recorded verdicts
    metrics = json.loads((ROOT / "benchmarks" / "results" / "metrics.json").read_text(encoding="utf-8"))
    assert data["counts"]["recorded"] == {"NOT_DEMONSTRATED": 2, "UNVERIFIED": 2, "VERIFIED": 7}
    assert metrics["false_verification_on_controls"]["count"] == data["controls"]["attempt_level"]["regression_replay_recorded"]
