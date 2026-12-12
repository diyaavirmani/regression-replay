"""Every number in the README comes from the committed results files."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("evaluate", ROOT / "benchmarks" / "evaluate.py")
evaluate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluate)
README = (ROOT / "README.md").read_text(encoding="utf-8")
RESULTS = ROOT / "benchmarks" / "results"


def test_organizer_format():
    intro = README.split("## Use case", 1)[0]
    overview = [line for line in intro.splitlines() if line.startswith("|")]
    assert overview[0] == "| Step | What happens |"
    labels = ["Workflow", "Input", "Action", "Proof"]
    for label, row in zip(labels, overview[2:], strict=True):
        assert row.startswith(f"| **{label}** | ") and row.split("|")[2].strip()
    assert README.count("Superlinked has permission to republish this project as an example.") == 1


def test_results_block_matches_results_files():
    metrics = json.loads((RESULTS / "metrics.json").read_text(encoding="utf-8"))
    rows = json.loads((RESULTS / "evaluation.json").read_text(encoding="utf-8"))
    assert evaluate.results_markdown(metrics, rows) in README


def test_results_files_match_exported_evidence():
    registry = json.loads((ROOT / "benchmarks" / "runs.json").read_text(encoding="utf-8"))["runs"]
    rows = [row for entry in registry for row in evaluate.evidence_rows(entry)]
    stored = json.loads((RESULTS / "evaluation.json").read_text(encoding="utf-8"))
    assert [(r["run_id"], r["attempt_number"], r["verdict"]) for r in rows] == \
           [(r["run_id"], r["attempt_number"], r["verdict"]) for r in stored]


def test_control_comparison_matches_metrics():
    """The control comparison remains tied to the recordings even when folded in the README."""
    m = json.loads((RESULTS / "metrics.json").read_text(encoding="utf-8"))
    r = json.loads((RESULTS / "recheck.json").read_text(encoding="utf-8"))
    proof = next(line for line in README.splitlines() if "control attempts covering" in line)
    ctl = r["controls"]
    assert ctl["attempt_level"]["of"] == m["control_attempts"] and ctl["distinct_level"]["of"] == m["distinct_control_tests"]
    assert f"On {m['control_attempts']} control attempts covering {m['distinct_control_tests']} distinct tests" in proof
    assert ctl["attempt_level"]["regression_replay_recorded"] == ctl["attempt_level"]["regression_replay_recomputed"] == 0
    assert "Regression Replay gave 0 false verifications" in proof
    assert f"a plain red-to-green check gave {ctl['attempt_level']['red_to_green']}" in proof
    assert f"re-checks all {r['counts']['attempts']} recorded replays" in proof


def test_click_summary_matches_the_rerun():
    run = json.loads((ROOT / "evidence/rerun/click-3030-20261212/decision.json").read_text(encoding="utf-8"))
    counts, plan = run["counts"], run["plan"]
    summary = README.split("## Use case", 1)[1].split("## Superlinked SIE Integration", 1)[0]
    assert f"**{counts['selected']} reports**" in summary
    assert f"**{plan['experiments']} experiments across {len(plan['versions'])} revisions**" in summary
    assert run["execution"]["accepted_runs"] == plan["planned_runs"]
    assert f"keeping **{counts['closure_supported']}** closed" in summary
    assert f"**{counts['attribution']['regressed_by_pr']}** reports showed" in summary
    other = counts["not_executable"] + counts["needs_clarification"] + counts["insufficient_information"]
    assert f"remaining **{other}**" in summary
    assert f"**{counts['closure_supported']} of {counts['selected']}**" in README.split("## Use case", 1)[0]


def test_current_results_include_false_verifications_and_valid_cases():
    scores = ROOT / "benchmarks/v3/results/executed-2026-12-12.scores.json"
    group = json.loads(scores.read_text(encoding="utf-8"))["groups"]["executed-bm25#1"]
    metrics = group["aggregate"]["all"]
    results = README.split("## Results", 1)[1].split("<details>", 1)[0]
    assert f"{group['cases_scored']} previously unseen reports" in results
    baseline = metrics["red_to_green_baseline"]["plain_first"]
    for label, scores in (("Regression Replay (rules v3)", metrics), ("Simple fail-then-pass check", baseline)):
        row = next(line for line in results.splitlines() if line.startswith(f"| {label} |"))
        cells = [value.strip().strip("*") for value in row.strip("|").split("|")]
        for value, metric in zip(cells[1:], ["false_verification_strict", "valid_positives_accepted"], strict=True):
            assert value == f"{scores[metric]['numerator']} of {scores[metric]['denominator']}"


def test_recheck_blocks_and_prose_match_the_recheck_artifact():
    spec_ = importlib.util.spec_from_file_location("recheck_cmd", ROOT / "benchmarks" / "recheck.py")
    recheck = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(recheck)
    r = json.loads((RESULTS / "recheck.json").read_text(encoding="utf-8"))
    assert recheck.readme_matrix(r) in README and recheck.readme_results(r) in README
    counts = r["counts"]
    assert (f"verified {counts['recorded']['VERIFIED']} attempts, v2 verified {counts['recomputed']['VERIFIED']}, "
            f"and the current rules (v3) verified {counts['recomputed_v3']['VERIFIED']}") in README
    assert {a["query_id"] for a in r["attempts"] if a["v3"]["verdict"] == "VERIFIED"} == {"humanize-479/far-future"}
    fx = r["distinct_fixes"]
    words = {2: "2", 4: "4"}
    assert f"{words[len(fx['verified_recomputed'])]} of the {words[fx['of']]} real fixes stay verified" in README
    assert len(r["changed"]) == 4 and "four recorded verdicts" in README


def test_every_exported_verdict_is_recomputed_from_its_side_results():
    from regression_replay.report import summarise
    checked = 0
    for run in sorted((ROOT / "evidence").iterdir()):
        if (run / "plan.json").exists():
            for attempt in summarise(run)["attempts"]:
                assert attempt["consistent"], f"{run.name} attempt {attempt['attempt']['attempt']}"
                checked += 1
    assert checked >= 8


def test_sie_doc_costs_match_metrics():
    costs = json.loads((RESULTS / "metrics.json").read_text(encoding="utf-8"))["sie_costs"]
    doc = (ROOT / "docs" / "sie-integration.md").read_text(encoding="utf-8")
    b, r = costs["benchmark_rankings"], costs["replay_plan_rankings"]
    assert f"| {b['calls']} | {b['credits']:,} | {b['input_tokens']:,} |" in doc
    labels = {"kestra-231": "#231", "kestra-208": "#208", "humanize-479": "#479 post-freeze"}
    split = ", ".join(f"{labels['-'.join(run.split('-')[:2])]}: {c:,}" for run, c in r["by_run"].items())
    assert f"| {r['calls']} | {r['credits']:,} ({split}) | {r['input_tokens']:,} |" in doc
    assert f"| {b['calls'] + r['calls']} | {costs['documented_total_credits']:,} | {b['input_tokens'] + r['input_tokens']:,} |" in doc
    readme_line = next(line for line in README.splitlines() if line.startswith("- SIE credits recorded"))
    assert f"{costs['documented_total_credits']} in total" in readme_line


def test_sie_doc_ranges_match_ranking_results():
    run = json.loads((RESULTS / "ranking.json").read_text(encoding="utf-8"))["runs"][-1]
    sie = [r for r in run["rows"] if r["strategy"] == "sie" and r["status"] == "measured"]
    assert sie, "the latest ranking run has no measured SIE rows"
    doc = (ROOT / "docs" / "sie-integration.md").read_text(encoding="utf-8")

    def span(values, fmt):
        return f"{fmt(min(values))} to {fmt(max(values))}"
    assert span([r["candidate_pool_size"] for r in sie], str) in doc
    assert span([r["latency_ms"] / 1000 for r in sie], lambda v: f"{v:.1f}") + " s" in doc
    assert span([float(r["usage"]["server_timing"]["X-Inference-Time"]) for r in sie], lambda v: f"{v:.0f}") + " ms" in doc
    assert span([r["usage"]["input_tokens"] for r in sie], lambda v: f"{v:,}") in doc
    assert span([r["usage"]["credits_charged"] for r in sie], str) in doc
