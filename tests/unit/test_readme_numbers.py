"""Every number in the README comes from the committed results files."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evaluate", ROOT / "benchmarks" / "evaluate.py")
evaluate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluate)
README = (ROOT / "README.md").read_text()
RESULTS = ROOT / "benchmarks" / "results"


def test_organizer_format():
    lines = README.splitlines()
    assert [line.split(":", 1)[0] for line in lines[:4]] == ["Workflow", "Input", "Action", "Proof"]
    assert README.count("Superlinked has permission to republish this project as an example.") == 1


def test_results_block_matches_results_files():
    metrics = json.loads((RESULTS / "metrics.json").read_text())
    rows = json.loads((RESULTS / "evaluation.json").read_text())
    assert evaluate.results_markdown(metrics, rows) in README


def test_results_files_match_exported_evidence():
    registry = json.loads((ROOT / "benchmarks" / "runs.json").read_text())["runs"]
    rows = [row for entry in registry for row in evaluate.evidence_rows(entry)]
    stored = json.loads((RESULTS / "evaluation.json").read_text())
    assert [(r["run_id"], r["attempt_number"], r["verdict"]) for r in rows] == \
           [(r["run_id"], r["attempt_number"], r["verdict"]) for r in stored]


def test_proof_line_matches_metrics():
    metrics = json.loads((RESULTS / "metrics.json").read_text())
    proof = README.splitlines()[3]
    controls = metrics["false_verification_on_controls"]
    assert f"{metrics['verified_proofs']} VERIFIED replays" in proof
    assert f"of {len(metrics['distinct_prs_with_verified_evidence'])} real fixes" in proof
    assert f"{controls['count']} false verifications on {controls['of']} control tests" in proof


def test_every_exported_verdict_is_recomputed_from_its_side_results():
    from regression_replay.report import summarise
    checked = 0
    for run in sorted((ROOT / "evidence").iterdir()):
        if (run / "plan.json").exists():
            for attempt in summarise(run)["attempts"]:
                assert attempt["consistent"], f"{run.name} attempt {attempt['attempt']['attempt']}"
                checked += 1
    assert checked >= 8


def test_sie_doc_ranges_match_ranking_results():
    run = json.loads((RESULTS / "ranking.json").read_text())["runs"][-1]
    sie = [r for r in run["rows"] if r["strategy"] == "sie" and r["status"] == "measured"]
    assert sie, "the latest ranking run has no measured SIE rows"
    doc = (ROOT / "docs" / "sie-integration.md").read_text()

    def span(values, fmt):
        return f"{fmt(min(values))} to {fmt(max(values))}"
    assert span([r["candidate_pool_size"] for r in sie], str) in doc
    assert span([r["latency_ms"] / 1000 for r in sie], lambda v: f"{v:.1f}") + " s" in doc
    assert span([float(r["usage"]["server_timing"]["X-Inference-Time"]) for r in sie], lambda v: f"{v:.0f}") + " ms" in doc
    assert span([r["usage"]["input_tokens"] for r in sie], lambda v: f"{v:,}") in doc
    assert span([r["usage"]["credits_charged"] for r in sie], str) in doc
