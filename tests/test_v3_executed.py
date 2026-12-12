"""The executed v3 results are reproducible from the committed run exports, with the frozen scorer."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "benchmarks" / "v3" / "results"
SPEC = importlib.util.spec_from_file_location("v3_score_exec", ROOT / "benchmarks" / "v3" / "score.py")
score = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(score)


def test_every_executed_run_is_committed_and_listed_in_the_evidence_manifest():
    registry = json.loads((RESULTS / "executed-2026-12-12.registry.json").read_text(encoding="utf-8"))
    listed = {line.split("  ", 1)[1] for line in
              (ROOT / "benchmarks" / "evidence.sha256").read_text(encoding="utf-8").splitlines()}
    dirs = [entry["run_dir"] for entry in registry["runs"] if entry["run_dir"]]
    assert len(registry["runs"]) == 30 and len(dirs) == 29
    for run_dir in dirs:
        assert run_dir.startswith("evidence/v3/")
        for name in ("plan.json", "report.json", "events.jsonl", "audit.jsonl", "attempt-1/attempt.json"):
            assert f"{run_dir}/{name}" in listed, f"{run_dir}/{name}"


def test_scores_regenerate_byte_for_byte(tmp_path, monkeypatch):
    # The frozen scorer writes in text mode, so on Windows its file has CRLF line ends. JSON escapes any CR inside a
    # string, so turning CRLF back into LF recovers exactly the bytes it computed; everything else must match.
    monkeypatch.chdir(ROOT)
    out = tmp_path / "scores.json"
    score.main(["--runs", str(RESULTS / "executed-2026-12-12.registry.json"), "--out", str(out)])
    assert out.read_bytes().replace(b"\r\n", b"\n") == (RESULTS / "executed-2026-12-12.scores.json").read_bytes()


def test_the_documented_headline_numbers_are_the_scored_ones():
    scores = json.loads((RESULTS / "executed-2026-12-12.scores.json").read_text(encoding="utf-8"))
    agg = scores["groups"]["executed-bm25#1"]["aggregate"]["all"]

    def frac(metric):
        return f"{metric['numerator']}/{metric['denominator']}"

    doc = (ROOT / "docs" / "evaluation-v3.md").read_text(encoding="utf-8")
    plain = agg["red_to_green_baseline"]["plain_first"]
    row = f"| Strict false verifications (controls) | **{frac(agg['false_verification_strict'])}** | " \
          f"{frac(plain['false_verification_strict'])} |"
    assert row in doc
    row = f"| Valid positives accepted | **{frac(agg['valid_positives_accepted'])}** | " \
          f"{frac(plain['valid_positives_accepted'])} |"
    assert row in doc
    assert f"| Correct final verdict, strict | {frac(agg['correct_final_verdict_strict'])}" in doc


def test_second_attempts_are_committed_scored_and_documented(tmp_path, monkeypatch):
    """The five approved second attempts (2026-12-13) live in their own export, never overwrite the 12 December
    files, regenerate byte for byte, and the documented recovery figures are the scored ones."""
    monkeypatch.chdir(ROOT)
    registry = json.loads((RESULTS / "executed-2026-12-13.registry.json").read_text(encoding="utf-8"))
    listed = {line.split("  ", 1)[1] for line in
              (ROOT / "benchmarks" / "evidence.sha256").read_text(encoding="utf-8").splitlines()}
    second = [e["run_dir"] for e in registry["runs"] if e["run_dir"] and e["run_dir"].startswith("evidence/v3-attempt2/")]
    assert len(second) == 5
    for run_dir in second:
        for name in ("report.json", "events.jsonl", "attempt-1/attempt.json", "attempt-2/attempt.json"):
            assert f"{run_dir}/{name}" in listed, f"{run_dir}/{name}"
        assert f"evidence/v3/{run_dir.rsplit('/', 1)[1]}/report.json" in listed
    out = tmp_path / "scores.json"
    score.main(["--runs", str(RESULTS / "executed-2026-12-13.registry.json"), "--out", str(out)])
    assert out.read_bytes().replace(b"\r\n", b"\n") == (RESULTS / "executed-2026-12-13.scores.json").read_bytes()
    agg = json.loads(out.read_text(encoding="utf-8"))["groups"]["executed-bm25#1"]["aggregate"]["all"]
    frac = lambda m: f"{m['numerator']}/{m['denominator']}"  # noqa: E731
    doc = (ROOT / "docs" / "evaluation-v3.md").read_text(encoding="utf-8")
    assert f"**Recovery success: {frac(agg['recovery_success'])}**" in doc
    plain_any = agg["red_to_green_baseline"]["plain_any"]["false_verification_strict"]
    assert f"**Plain red-to-green over any attempt: {frac(plain_any)} strict false verifications**" in doc
    assert f"**rr stays at {frac(agg['false_verification_strict'])}**" in doc
