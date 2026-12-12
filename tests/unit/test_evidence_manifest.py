"""The byte manifest of the recorded evidence (benchmarks/evidence.sha256).

An independent review found that the offline proof bound only the JUnit XML, the test sources and the fields it
recomputes from: a forged verdict in report.json, or a changed byte in events.jsonl, approvals.json or side.json,
passed every check while the dashboard showed it. The manifest binds every recorded file to the bytes of the
original submission, and nothing is relaxed: a listed line is never rewritten, new evidence only adds lines.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL_SUBMISSION = "8873a48"
spec = importlib.util.spec_from_file_location("evidence_manifest", ROOT / "benchmarks" / "evidence_manifest.py")
em = importlib.util.module_from_spec(spec)
spec.loader.exec_module(em)
spec = importlib.util.spec_from_file_location("recheck_script", ROOT / "benchmarks" / "recheck.py")
recheck_script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recheck_script)


def test_the_committed_evidence_matches_the_manifest_and_nothing_is_unlisted():
    assert em.check(ROOT) == []
    listed = em.read(ROOT)
    assert sorted(listed) == em.recorded_files(ROOT)
    assert len(listed) >= 1453 and "benchmarks/runs.json" in listed
    assert not any("/regenerated/" in rel for rel in listed)


def test_every_original_line_holds_the_bytes_of_the_original_submission():
    """The files match the manifest (above), and Git's blob ids of the same files equal the original submission's
    tree, so every original line lists the bytes submitted on 2026-12-09."""
    git = shutil.which("git")
    probe = subprocess.run([git, "cat-file", "-e", f"{ORIGINAL_SUBMISSION}^{{commit}}"], cwd=ROOT,
                           capture_output=True) if git else None
    if probe is None or probe.returncode != 0:
        pytest.skip("the original submission commit is not in this clone (shallow checkout or no Git)")
    tree = subprocess.run([git, "ls-tree", "-r", ORIGINAL_SUBMISSION, "--", "evidence", "benchmarks/runs.json"],
                          cwd=ROOT, capture_output=True, text=True, check=True).stdout
    original = {line.split("\t", 1)[1]: line.split()[2] for line in tree.splitlines()
                if "/regenerated/" not in line}
    assert em.check(ROOT) == [] and set(original) <= set(em.read(ROOT))
    rels = sorted(original)
    ids = subprocess.run([git, "hash-object", "--no-filters", "--stdin-paths"], cwd=ROOT, capture_output=True,
                         text=True, check=True, input="".join(f"{r}\n" for r in rels)).stdout.split()
    assert [r for r, oid in zip(rels, ids, strict=True) if oid != original[r]] == []


@pytest.fixture
def mini(tmp_path):
    """A small repository layout with one recorded run, a regenerated folder and the registry."""
    run = tmp_path / "evidence" / "run-a"
    (run / "attempt-1").mkdir(parents=True)
    (run / "report.json").write_bytes(b'{"final_verdict": "UNVERIFIED"}\n')
    (run / "attempt-1" / "attempt.json").write_bytes(b'{\n "verdict": "UNVERIFIED"\n}\n')
    (run / "events.jsonl").write_bytes(b'{"event": "approved"}\n')
    regen = tmp_path / "evidence" / "v2" / "case" / "regenerated"
    regen.mkdir(parents=True)
    (regen / "decision.json").write_bytes(b"{}\n")
    (tmp_path / "benchmarks").mkdir()
    (tmp_path / "benchmarks" / "runs.json").write_bytes(b'{"runs": []}\n')
    em.add(["evidence", "benchmarks/runs.json"], root=tmp_path)
    return tmp_path


def test_a_fresh_manifest_lists_the_records_but_not_regenerated_files(mini):
    listed = em.read(mini)
    assert sorted(listed) == ["benchmarks/runs.json", "evidence/run-a/attempt-1/attempt.json",
                              "evidence/run-a/events.jsonl", "evidence/run-a/report.json"]
    assert em.check(mini) == []
    (mini / "evidence" / "v2" / "case" / "regenerated" / "decision.json").write_bytes(b'{"changed": 1}\n')
    (mini / "evidence" / ".DS_Store").write_bytes(b"\0")
    assert em.check(mini) == []


@pytest.mark.parametrize("rel, old, new", [
    ("evidence/run-a/report.json", b"UNVERIFIED", b"VERIFIED"),  # a forged verdict
    ("evidence/run-a/events.jsonl", b"approved", b"Approved"),  # one byte
    ("evidence/run-a/attempt-1/attempt.json", b"\n", b"\r\n"),  # a CRLF conversion
    ("benchmarks/runs.json", b"[]", b"[ ]"),  # whitespace only
])
def test_any_changed_byte_in_a_record_fails(mini, rel, old, new):
    path = mini / rel
    path.write_bytes(path.read_bytes().replace(old, new))
    assert em.check(mini) == [f"{rel} does not match its SHA-256 in benchmarks/evidence.sha256"]


def test_a_missing_or_unlisted_record_fails(mini):
    (mini / "evidence" / "run-a" / "events.jsonl").unlink()
    (mini / "evidence" / "run-a" / "approvals.json").write_bytes(b"{}\n")
    problems = em.check(mini)
    assert "evidence/run-a/events.jsonl is listed in benchmarks/evidence.sha256 but missing" in problems
    assert any(p.startswith("evidence/run-a/approvals.json is recorded evidence but not listed") for p in problems)


@pytest.mark.parametrize("damage, message", [
    (lambda b: b.replace(b"\n", b"\r\n"), "carriage return"),
    (lambda b: b + b"not a line\n", "is not '<sha256>  <path>'"),
    (lambda b: b + b.splitlines(keepends=True)[0], "twice"),
    (lambda b: None, "is missing"),
])
def test_a_damaged_manifest_is_reported_never_skipped(mini, damage, message):
    path = mini / "benchmarks" / "evidence.sha256"
    new = damage(path.read_bytes())
    if new is None:
        path.unlink()
    else:
        path.write_bytes(new)
    problems = em.check(mini)
    assert len(problems) == 1 and message in problems[0]


def test_adding_new_evidence_never_rewrites_a_listed_line(mini):
    before = (mini / "benchmarks" / "evidence.sha256").read_bytes()
    new_run = mini / "evidence" / "run-b"
    new_run.mkdir()
    (new_run / "report.json").write_bytes(b"{}\n")
    assert em.add(["evidence/run-b"], root=mini) == ["evidence/run-b/report.json"]
    after = (mini / "benchmarks" / "evidence.sha256").read_bytes()
    assert after.startswith(before) and em.check(mini) == []
    (mini / "evidence" / "run-a" / "report.json").write_bytes(b'{"final_verdict": "VERIFIED"}\n')
    with pytest.raises(SystemExit, match="listed files changed"):
        em.add(["evidence"], root=mini)
    assert (mini / "benchmarks" / "evidence.sha256").read_bytes() == after


def test_report_json_must_show_the_verdicts_the_attempt_records_hold(tmp_path):
    run = ROOT / "evidence" / "kestra-208-guided-20261204T095727Z-efef6a"
    rep = json.loads((run / "report.json").read_text(encoding="utf-8"))
    assert recheck_script.report_agrees(run, "kestra-208", ["NOT_DEMONSTRATED", "VERIFIED"]) == []
    copy = tmp_path / "run"
    copy.mkdir()
    rep["final_verdict"] = "UNVERIFIED"
    (copy / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    assert recheck_script.report_agrees(copy, "kestra-208", ["NOT_DEMONSTRATED", "VERIFIED"]) == [
        "kestra-208: report.json final_verdict UNVERIFIED is not the last recorded attempt verdict VERIFIED"]
    rep["final_verdict"], rep["attempts"][0]["decision"]["verdict"] = "VERIFIED", "VERIFIED"
    (copy / "report.json").write_text(json.dumps(rep), encoding="utf-8")
    assert recheck_script.report_agrees(copy, "kestra-208", ["NOT_DEMONSTRATED", "VERIFIED"]) == [
        "kestra-208: report.json shows attempt verdicts ['VERIFIED', 'VERIFIED'], the attempt records hold "
        "['NOT_DEMONSTRATED', 'VERIFIED']"]


def test_the_committed_results_are_compared_byte_for_byte(tmp_path):
    path = tmp_path / "recheck.json"
    path.write_bytes(b'{\n  "a": 1\n}\n')
    assert recheck_script.results_match(path, '{\n  "a": 1\n}\n')
    path.write_bytes(b'{\r  "a": 1\n}\n')  # one LF replaced by CR, invisible to a text-mode read
    assert not recheck_script.results_match(path, '{\n  "a": 1\n}\n')
    assert not recheck_script.results_match(tmp_path / "absent.json", "{}\n")
