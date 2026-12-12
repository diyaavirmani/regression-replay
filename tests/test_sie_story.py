"""benchmarks/v2/sie_story.py: the #3085 story is rebuilt from committed files only, takes its facts from the data,
never calls a raw score a probability, and fails or changes when one of its inputs is corrupted.

Offline: no network, no SIE request, no Docker. The corruption tests work on a copy of the inputs under tmp_path with
the generator's ROOT monkeypatched; committed files are never edited.
"""
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "benchmarks" / "v2" / "sie_story.py"
INV = "evidence/v2/click-3030/after_merge"
RERANK_REC = "evidence/v2/click-3030/sie/3dfd1e620b3c8a9b5a86c65d.json"


def _module():
    spec = importlib.util.spec_from_file_location("sie_story_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


story = _module()


def _json(rel: str):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fresh() -> dict:
    return story.build()


@pytest.fixture
def steps(fresh) -> dict:
    return {s["id"]: s for s in fresh["retrieval"]["steps"]}


# ------------------------------------------------------------------------------------- regeneration


def test_committed_outputs_equal_a_fresh_regeneration(fresh):
    assert (ROOT / story.OUT_JSON).read_text(encoding="utf-8") == story.dump(fresh), "run python benchmarks/v2/sie_story.py"
    assert (ROOT / story.OUT_MD).read_text(encoding="utf-8") == story.render_md(fresh), "run python benchmarks/v2/sie_story.py"
    assert fresh["schema"] == "regression-replay/sie-story/1"
    assert (fresh["issue"], fresh["pr"], fresh["repository"]) == (3085, 3030, "pallets/click")
    for key in ("retrieval", "invocations", "outcome", "tradeoffs", "budget_comparison"):
        assert fresh[key], key


def test_check_mode_passes_on_the_committed_outputs(capsys):
    assert story.main(["--check"]) == 0
    assert "stale" not in capsys.readouterr().out


def test_inputs_are_committed_files_and_not_outputs(fresh):
    inputs = fresh["inputs"]
    assert inputs and story.OUT_JSON not in inputs and story.OUT_MD not in inputs
    assert all(r.split("/")[0] in ("benchmarks", "evidence", "src") for r in inputs)
    try:
        listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--", *inputs], capture_output=True, text=True, check=True, encoding="utf-8")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available here")
    assert set(listed.stdout.split()) == set(inputs), "the story read a file that is not committed"


def test_every_link_in_the_walkthrough_resolves():
    text = (ROOT / story.OUT_MD).read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)]+)\)", text)
    assert len(links) > 20
    for link in links:
        target = (ROOT / "docs" / link.split("#")[0]).resolve()
        assert target.exists(), link
        assert ROOT in target.parents, link
    assert len(text.splitlines()) < 120
    em_dash = chr(0x2014)
    assert em_dash not in text and em_dash not in (ROOT / story.OUT_JSON).read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------- facts from data


def test_retrieval_ranks_and_scores_come_from_the_recorded_investigation(fresh, steps):
    inv = _json(f"{INV}/investigation.json")
    cands = inv["discovery"]["candidates"]
    c = next(x for x in cands if x["number"] == 3085)
    reranked = [x for x in cands if "rerank_rank" in x]
    calls = {x["stage"] + str(x["input_items"]): x for x in inv["sie"]["calls"]}
    assert (steps["bm25"]["rank"], steps["bm25"]["raw_score"], steps["bm25"]["included"]) == (c["bm25_rank"], c["bm25"], False)
    assert (steps["dense_recall"]["rank"], steps["dense_recall"]["raw_score"]) == (c["dense_rank"], c["dense"])
    assert (steps["rerank"]["rank"], steps["rerank"]["raw_score"]) == (c["rerank_rank"], c["rerank"])
    assert steps["bm25"]["pool"] == steps["dense_recall"]["pool"] == f"all {len(cands)} candidates"
    assert steps["rerank"]["pool"] == f"{len(reranked)} shortlisted candidates"
    assert fresh["retrieval"]["pools"] == {"candidates": len(cands), "shortlist": len(reranked),
                                           "related_with_sie": len(inv["related"]), "selected_with_sie": len(inv["selected"])}
    rec = _json(RERANK_REC)
    assert steps["rerank"]["raw_score_unrounded"] == next(s["score"] for s in rec["response"]["scores"] if s["item_id"] == "3085")
    rr = calls[f"discovery.rerank{len(reranked)}"]
    assert (steps["rerank"]["model"], steps["rerank"]["endpoint"]) == (rr["model"], rr["endpoint"])
    assert steps["rerank"]["endpoint"] == "/v1/score/" + rr["model"]
    assert steps["dense_recall"]["endpoint"] == "/v1/encode/" + steps["dense_recall"]["model"]
    recorded = steps["rerank"]["recorded"]
    assert (recorded["latency_ms"], recorded["credits"], recorded["input_tokens"]) == \
           (rec["latency_ms"], rec["credits"], rec["input_tokens"])
    assert recorded["mode"] == rr["mode"]
    ledger = [json.loads(x) for x in (ROOT / "evidence/v2/sie-budget.ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    assert recorded["ledger_at"] == next(x["at"] for x in ledger if x["request_digest"] == rec["request_digest"][:24])
    assert 3085 in inv["selected"] and steps["selection"]["position_in_selection"] == inv["selected"].index(3085) + 1


def test_inclusion_rules_are_quoted_from_the_code(steps, fresh):
    for sid in ("bm25", "dense_recall", "rerank"):
        path, line = steps[sid]["code"].split("#L")
        assert (ROOT / path).read_text(encoding="utf-8").splitlines()[int(line) - 1].strip() in steps[sid]["rule"], sid
    ex = fresh["retrieval"]["explicit_links"]
    path, line = ex["code"].split("#L")
    assert (ROOT / path).read_text(encoding="utf-8").splitlines()[int(line) - 1].strip() == ex["rule"]
    exp = fresh["tradeoffs"]["experimental_stages"]
    path, line = exp["default_code"].split("#L")
    assert "experimental: bool = False" in (ROOT / path).read_text(encoding="utf-8").splitlines()[int(line) - 1]
    assert exp["default_on"] is False


def test_invocations_match_the_plan_and_every_recorded_run(fresh):
    plan = _json(f"{INV}/plan.json")
    outcomes = {o["experiment_id"]: o for o in _json(f"{INV}/outcomes.json")["outcomes"]}
    labels = [v["label"] for v in plan["versions"]]
    assert [i["label"] for i in fresh["invocations"]] == ["Original check", "Control"]
    for inv in fresh["invocations"]:
        spec = next(e for e in plan["experiments"] if e["id"] == inv["experiment_id"])
        assert inv["argv"] == spec["params"]["argv"]
        assert f"invoke(cli, {spec['params']['argv']!r}," in inv["invoke"]
        assert [r["version"] for r in inv["results"]] == labels
        assert inv["outcome"] == outcomes[inv["experiment_id"]]["outcome"]
        observed = {v["version"]: v["observed"] for v in outcomes[inv["experiment_id"]]["versions"]}
        for row in inv["results"]:
            runs = sorted((ROOT / row["evidence"]).glob("run-*/run.json"))
            codes = {next(o for o in json.loads(p.read_text(encoding="utf-8"))["observations"] if o["experiment_id"] == inv["experiment_id"])
                     ["exit_code"] for p in runs}
            assert row["runs"] == len(runs) and {row["exit_code"]} == codes
            assert row["output"] == " | ".join(observed[row["version"]])
    original, control = fresh["invocations"]
    assert original["argv"] == [] and control["argv"] == ["--name"]


def test_outcome_and_tradeoffs_are_read_from_data(fresh):
    o, t = fresh["outcome"], fresh["tradeoffs"]
    regen = [r for r in _json(f"{INV}/regenerated/recommendations.json")["recommendations"] if r["issue"] == 3085]
    assert o["action"] == regen[0]["action"] and o["secondary_actions"] == [r["action"] for r in regen[1:]]
    assert (ROOT / o["draft_path"]).is_file() and o["draft_question"] in (ROOT / o["draft_path"]).read_text(encoding="utf-8")
    snap = _json(o["source"])["data"]
    assert (o["state_at_recording"], o["closed_at"]) == (snap["state"], snap["closed_at"])
    cmp = _json("benchmarks/v2/sie_comparison.json")["cases"]
    click = cmp["click-3030"]
    rel = t["click_related"]
    assert (rel["with_sie"], rel["without_sie"]) == (len(click["with_sie"]["related"]), len(click["without_sie"]["related"]))
    assert (rel["shared"], rel["sie_only"], rel["bm25_only"]) == \
           (click["related_in_both"], click["related_only_with_sie"], click["related_only_without_sie"])
    assert t["click_labelled_targets"]["selected_with_sie"] == click["targets_selected_with_sie"]
    assert t["click_labelled_targets"]["selected_without_sie"] == click["targets_selected_without_sie"]
    hz = cmp["humanize-479"]
    assert t["humanize_targets"]["missed_with_sie"] == sorted(set(hz["targets"]) - set(hz["targets_selected_with_sie"]))
    km = _json("benchmarks/v2/results.json")["cases"]["kestra-231"]["with_sie/after_merge"]["test_matching"]
    assert (t["kestra_test_matching"]["sie_correct"], t["kestra_test_matching"]["bm25_correct"]) == \
           (km["sie_correct"], km["bm25_correct"])
    v1 = _json("benchmarks/results/metrics.json")["top1_agreement"]
    assert (t["v1_top1_agreement"]["same_top1"], t["v1_top1_agreement"]["queries"]) == (v1["same_top1"], v1["queries"])
    assert t["without_sie_executed"]["executed"] is False


def test_budget_comparison_counts_only_labelled_targets_and_never_invents_scores(fresh):
    b = fresh["budget_comparison"]
    labels = _json("benchmarks/v2/labels.json")["cases"]
    assert b["supported"] is True and b["budget"] in b["budgets"]
    for name, case in b["cases"].items():
        targets = labels[name]["target_issues"]
        cands = _json(case["source"])["discovery"]["candidates"]
        assert case["targets"] == sorted(targets) and case["candidates"] == len(cands)
        scored = {"bm25": len(cands), "sie_dense": len(cands), "sie_rerank": sum("rerank_rank" in c for c in cands),
                  "bm25_on_shortlist": sum("rerank_rank" in c for c in cands)}
        for arm, row in case["arms"].items():
            assert row["scored"] == scored[arm], (name, arm)
            for k, cell in row["by_budget"].items():
                parts = cell["hits"] + cell["misses_ranked_below_budget"] + cell["misses_not_scored"]
                assert sorted(parts) == sorted(targets), (name, arm, k)  # every target counted exactly once
                assert not set(cell["unlabelled_within_budget"]) & set(targets)
                assert len(cell["hits"]) + len(cell["labelled_distractors_within_budget"]) + \
                       len(cell["unlabelled_within_budget"]) == min(int(k), row["scored"])
                assert 3085 not in cell["hits"]
    assert fresh["issue_is_labelled_target"] is False


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


def test_raw_scores_are_never_called_probabilities(fresh):
    assert not [k for k in _keys(fresh) if re.search(r"prob|confiden|calibrat|likelihood", k, re.I)]
    for text in ((ROOT / story.OUT_JSON).read_text(encoding="utf-8"), (ROOT / story.OUT_MD).read_text(encoding="utf-8")):
        for m in re.finditer(r"probabilit|likelihood|confidence|calibrated", text, re.I):
            assert re.search(r"\bnot\b", text[max(0, m.start() - 30):m.start()]), text[max(0, m.start() - 60):m.end()]
    for step in fresh["retrieval"]["steps"]:
        if step["raw_score"] is not None:
            assert step["score_kind"] in ("BM25 score", "cosine similarity", "raw reranker score")
    assert "not probabilities" in fresh["retrieval"]["note"]


# ------------------------------------------------------------------------------------- corrupted inputs


@pytest.fixture
def copy_root(tmp_path, monkeypatch, fresh) -> Path:
    for rel in fresh["inputs"]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, tmp_path / rel)
    monkeypatch.setattr(story, "ROOT", tmp_path)
    return tmp_path


def test_an_unchanged_copy_of_the_inputs_reproduces_the_story(copy_root, fresh):
    assert story.build() == fresh


def _edit_json(root: Path, rel: str, change) -> None:
    data = json.loads((root / rel).read_text(encoding="utf-8"))
    change(data)
    (root / rel).write_text(json.dumps(data), encoding="utf-8", newline="\n")


def _candidate(data, number):
    return next(c for c in data["discovery"]["candidates"] if c["number"] == number)


def _observation(data, eid):
    return next(o for o in data["observations"] if o["experiment_id"] == eid)


CORRUPTIONS = {
    "investigation rank disagrees with the recording": ("error", lambda r: _edit_json(
        r, f"{INV}/investigation.json", lambda d: _candidate(d, 3085).update(rerank_rank=1))),
    "investigation lost its discovery block": ("error", lambda r: _edit_json(
        r, f"{INV}/investigation.json", lambda d: d.pop("discovery"))),
    "recorded rerank score changed": ("error", lambda r: _edit_json(
        r, RERANK_REC, lambda d: next(s for s in d["response"]["scores"] if s["item_id"] == "3085").update(score=0.1))),
    "without-SIE arm now relates #3085": ("error", lambda r: _edit_json(
        r, "benchmarks/v2/sie_comparison.json", lambda d: d["cases"]["click-3030"]["without_sie"]["related"].append(
            {"number": 3085, "title": "x", "basis": "other", "rerank": None, "rerank_rank": None, "bm25_rank": 21}))),
    "BM25 rule widened in the code": ("error", lambda r: (r / story.DISCOVERY).write_text(
        (r / story.DISCOVERY).read_text(encoding="utf-8").replace('c.get("bm25_rank", 99) <= 3 and', 'c.get("bm25_rank", 99) <= 25 and'), encoding="utf-8", newline="\n")),
    "labelled targets changed": ("error", lambda r: _edit_json(
        r, "benchmarks/v2/labels.json", lambda d: d["cases"]["click-3030"]["target_issues"].remove(3054))),
    "ledger row missing": ("error", lambda r: (r / "evidence/v2/sie-budget.ledger.jsonl").write_text("".join(
        line for line in (r / "evidence/v2/sie-budget.ledger.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
        if "3dfd1e620b3c8a9b5a86c65d" not in line), encoding="utf-8", newline="\n")),
    "executed test file edited": ("error", lambda r: (r / f"{INV}/test_rr_scenarios.py").write_text(
        (r / f"{INV}/test_rr_scenarios.py").read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8", newline="\n")),
    "Kestra matching count changed": ("change", lambda r: _edit_json(
        r, "benchmarks/v2/results.json",
        lambda d: d["cases"]["kestra-231"]["with_sie/after_merge"]["test_matching"].update(sie_correct=1))),
    "control exit code changed on one run": ("change", lambda r: _edit_json(
        r, f"{INV}/executions/fix/run-1/run.json", lambda d: _observation(d, "i3085_s1_given").update(exit_code=0))),
}


@pytest.mark.parametrize("name", sorted(CORRUPTIONS))
def test_a_corrupted_input_fails_or_changes_the_story(copy_root, fresh, name):
    expect, corrupt = CORRUPTIONS[name]
    corrupt(copy_root)
    if expect == "error":
        with pytest.raises(story.StoryError):
            story.build()
        return
    try:
        rebuilt = story.build()
    except story.StoryError:
        return
    assert rebuilt != fresh
