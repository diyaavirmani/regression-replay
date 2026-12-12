"""The public dashboard is built only from committed evidence, links stay inside the project subpath, and every
figure it shows can be traced to the source files."""
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

from regression_replay.investigate.sie import MODELS, SieService
from regression_replay.ranking import DEFAULT_MODEL

ROOT = Path(__file__).resolve().parents[1]


def _build_module():
    spec = importlib.util.spec_from_file_location("site_build", ROOT / "site" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    build = _build_module()
    out = tmp_path_factory.mktemp("site") / "_site"
    build.build(out)
    data = json.loads((out / "assets" / "data.json").read_text(encoding="utf-8"))
    return build, out, data


def test_build_passes_its_own_checks(site):
    build, out, _ = site
    assert build.check(out) == []


def test_artifact_holds_only_public_files(site):
    _, out, _ = site
    top = {p.name for p in out.iterdir()}
    assert top == {"index.html", "assets", "evidence", "docs", "benchmarks", "LICENSE"}
    assert {p.name for p in (out / "docs").iterdir()} == {"img"}
    for p in out.rglob("*"):
        rel = p.relative_to(out)
        assert not {"private", "runs", ".git", ".venv", "__pycache__"} & set(rel.parts), rel
        assert not p.name.endswith(".env") and p.name != ".env", rel
        assert all(not part.startswith(".") or part == ".rr-out" for part in rel.parts), rel


def test_only_committed_files_are_published(site):
    _, out, _ = site
    if not (ROOT / ".git").exists():
        pytest.skip("not a Git checkout")
    tracked = set(subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, text=True,
                                 check=True, encoding="utf-8").stdout.split("\0"))
    generated = {"index.html", "assets/data.js", "assets/data.json"}
    for p in out.rglob("*"):
        rel = p.relative_to(out).as_posix()
        if p.is_file() and rel not in generated and not rel.endswith("/index.html"):
            source = rel if not rel.startswith("assets/") else f"site/{rel}"
            assert source in tracked, rel


def test_pages_use_relative_links_only(site):
    _, out, _ = site
    for name in ("index.html", "assets/app.js", "assets/site.css"):
        text = (out / name).read_text(encoding="utf-8")
        assert 'href="/' not in text and "src=\"/" not in text and "url(/" not in text, name


def test_recorded_runs_are_labelled_as_recordings(site):
    _, out, _ = site
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "Interactive walkthrough of recorded runs" in page
    assert "The fix merged. Which issues can you close?" in page
    assert "Recorded, not live." in page
    assert "Playback of a recorded run" in (out / "assets/app.js").read_text(encoding="utf-8")


def test_models_and_defaults_match_the_code(site):
    _, _, data = site
    assert {m["model"] for m in data["models"]} == set(MODELS.values()) | {DEFAULT_MODEL}
    experimental_default = SieService("off", None).experimental
    for m in data["models"]:
        if m["capability"] in ("structured_extraction", "classification"):
            assert m["experimental"] and m["default_on"] is experimental_default is False
        else:
            assert m["default_on"] is True


def test_click_figures_come_from_the_evidence(site):
    _, _, data = site
    d = ROOT / "evidence/v2/click-3030/after_merge"
    inv = json.loads((d / "investigation.json").read_text(encoding="utf-8"))
    out = json.loads((d / "outcomes.json").read_text(encoding="utf-8"))
    c = data["v2"]["click"]
    assert c["counts"] == {"related": len(inv["related"]), "investigated": len(inv["selected"]),
                           "scenarios": len(inv["scenarios"]), "experiments": len(inv["experiments"]),
                           "runs": out["runs"], "versions": len(inv["versions"]),
                           "recommendations": len(out["recommendations"]), "sie_calls": len(inv["sie"]["calls"])}
    assert c["sie_summary"] == inv["sie"]["summary"]
    assert [(r["issue"], r["action"]) for r in c["recommendations"]] == \
        [(r.get("issue"), r["action"]) for r in out["recommendations"]]
    rerank = next(x for x in c["sie_calls"] if x["stage"] == "discovery.rerank")
    recording = json.loads((ROOT / rerank["recording"]).read_text(encoding="utf-8"))
    assert [s["score"] for s in rerank["output"]["items"]] == [s["score"] for s in recording["response"]["scores"]]
    assert rerank["request_id"] == recording["request_id"]


def test_contrast_results_match_the_engine(site):
    """The per-version contrast rows the build rebuilds from run.json equal what the engine computes from the same
    runs, and for Click they agree with the recorded contrast finding."""
    from regression_replay.investigate.models import ExecutionRun, ExperimentSpec, VersionRef
    from regression_replay.investigate.outcomes import version_results
    _, _, data = site
    for key, c in data["v2"].items():
        d = ROOT / "evidence" / "v2" / c["slug"] / c["perspective"]
        inv = json.loads((d / "investigation.json").read_text(encoding="utf-8"))
        paths = sorted((d / "executions").glob("*/run-*/run.json"))
        runs = [ExecutionRun.model_validate(json.loads(p.read_text(encoding="utf-8"))) for p in paths]
        versions = [VersionRef.model_validate(v) for v in inv["versions"]]
        specs = [ExperimentSpec.model_validate(e) for e in inv["experiments"] if e["role"] == "contrast"]
        assert [r["experiment_id"] for r in c["contrast_runs"]] == [s.id for s in specs], key
        for spec, got in zip(specs, c["contrast_runs"], strict=True):
            want = version_results(spec, versions, runs)
            assert [(v["version"], v["sha"], v["status"], v["observed"], v["executions"]) for v in got["versions"]] == \
                [(w.version, w.sha, w.status, w.observed, w.executions) for w in want], spec.id
            for v in got["versions"]:
                assert v["evidence"] == sorted(f"{p.parent.relative_to(ROOT).as_posix()}/" for p in paths
                                               if json.loads(p.read_text(encoding="utf-8"))["version"] == v["version"])
        assert c["experiments_per_run"] == sorted({len({o.experiment_id for o in r.observations}) for r in runs}), key
    click = data["v2"]["click"]
    for k in click["contrasts"]:
        left = next(o for o in click["outcomes"] if o["experiment_id"] == k["experiments"][0])
        variant = next(r for r in click["contrast_runs"] if r["experiment_id"] == k["experiments"][1])
        changed = [v["version"] for v, w in zip(left["versions"], variant["versions"], strict=True) if v["observed"] != w["observed"]]
        assert changed == re.findall(r"(?:on |; )([\w.-]+): ", k["finding"]), k["experiments"]
    assert click["experiments_per_run"] == [click["counts"]["experiments"]]


def test_v1_cases_come_from_the_evidence(site):
    _, _, data = site
    for key, run_id in (("kestra", "kestra-231-blind-sie-20261204T111441Z-096b44"),
                        ("humanize", "humanize-479-holdout-bm25-20261204T104059Z-869338")):
        rep = json.loads((ROOT / "evidence" / run_id / "report.json").read_text(encoding="utf-8"))
        r = data["v1"][key]
        assert r["verdict"] == rep["final_verdict"] and r["pool_size"] == rep["pool_size"]
        att, src = r["attempts"][0], rep["attempts"][0]
        assert att["test"] == src["attempt"]["name"] and att["selected_by"] == src["attempt"]["selected_by"]
        assert [x["status"] for x in att["runs"]] == [x["status"] for x in src["runs"]]
        assert att["reasons"] == src["decision"]["reasons"]
    assert data["v1"]["kestra"]["verdict"] == "UNVERIFIED" and data["v1"]["humanize"]["verdict"] == "VERIFIED"
    post = data["v1_related"]["humanize"][0]
    assert "postfreeze" in post["run_id"]


def test_results_come_from_the_results_files(site):
    _, _, data = site
    metrics = json.loads((ROOT / "benchmarks/results/metrics.json").read_text(encoding="utf-8"))
    v2 = json.loads((ROOT / "benchmarks/v2/results.json").read_text(encoding="utf-8"))
    r = data["results"]
    assert r["v1"]["top1_agreement"] == metrics["top1_agreement"]
    assert r["v1"]["verifier"]["attempt_level"] == metrics["verifier_comparison"]["attempt_level"]
    assert r["v1"]["sie_costs"] == metrics["sie_costs"]
    assert r["v2"]["spend"] == v2["sie_spend"]
    h = r["v2"]["cases"]["humanize-479"]
    assert h["missed_with_sie"] == v2["cases"]["humanize-479"]["with_sie/after_merge"]["discovery"]["missed_targets"]
    ablation = [c["experimental_stages_ablation"] for c in v2["cases"].values()]
    assert r["v2"]["ablation_total"]["calls_removed"] == sum(a["calls_with"] - a["calls_without"] for a in ablation)


def test_blocked_actions_come_from_the_evidence(site):
    _, _, data = site
    blocked = json.loads((ROOT / "evidence/blocked-push-20261204T104424Z-1e1696/blocked.json").read_text(encoding="utf-8"))
    assert data["safety"]["requests"] == blocked["requests"]
    assert data["safety"]["execution_launches"] == blocked["execution_launches"] == 0


def test_evidence_folders_get_listing_pages(site):
    _, out, data = site
    folder = data["v1"]["humanize"]["attempts"][0]["runs"][0]["dir"]
    page = (out / folder / "index.html").read_text(encoding="utf-8")
    assert "Recorded evidence, published as committed." in page and "side.json" in page


def _rendered(out: Path) -> dict:
    """The data the page actually loads: assets/data.js, not the JSON copy."""
    text = (out / "assets" / "data.js").read_text(encoding="utf-8")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def test_rendered_numbers_follow_the_data_files(tmp_path, monkeypatch):
    """Change loaded results values in memory (no committed file is touched) and the built page data changes with them.

    The control comparison behind the metrics toggle comes from verifier_comparison.json; top-1 agreement from
    metrics.json."""
    build = _build_module()
    metrics_path = ROOT / "benchmarks/results/metrics.json"
    verifier_path = ROOT / "benchmarks/results/verifier_comparison.json"
    before_bytes = metrics_path.read_bytes(), verifier_path.read_bytes()
    plain = tmp_path / "plain"
    build.build(plain)
    real_load = build.load

    def modified(path):
        value = real_load(path)
        if Path(path) == verifier_path:
            for unit in ("attempt_level", "distinct_level"):
                value[unit]["regression_replay"]["false_verifications_on_controls"]["count"] += 40
        if Path(path) == metrics_path:
            value["top1_agreement"] = {"modified": "in a test"}
        return value

    monkeypatch.setattr(build, "load", modified)
    changed = tmp_path / "changed"
    build.build(changed)
    a, b = _rendered(plain), _rendered(changed)
    for unit in ("attempt_level", "distinct_level"):
        old = a["results"]["v1"]["verifier"][unit]["regression_replay"]["false_verifications_on_controls"]["count"]
        new = b["results"]["v1"]["verifier"][unit]["regression_replay"]["false_verifications_on_controls"]["count"]
        assert new == old + 40, unit
    assert b["results"]["v1"]["top1_agreement"] == {"modified": "in a test"} != a["results"]["v1"]["top1_agreement"]
    assert build.check(changed) == []
    assert (metrics_path.read_bytes(), verifier_path.read_bytes()) == before_bytes


def test_focus_report_comes_from_the_recorded_runs(site):
    """The original check and its control on the first screen are rebuilt from the containers' run.json files."""
    _, _, data = site
    focus = data["v2"]["click"]["focus"]
    assert focus["number"] == 3085
    assert [i["label"] for i in focus["invocations"]] == ["Original check", "Control"]
    base = ROOT / "evidence/v2/click-3030/after_merge"
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((base / "executions").glob("*/run-*/run.json"))]
    for inv in focus["invocations"]:
        for res in inv["results"]:
            obs = [o for r in runs if r["version"] == res["version"] for o in r["observations"]
                   if o["experiment_id"] == inv["experiment_id"]]
            assert res["runs"] == len(obs) > 0, (inv["label"], res["version"])
            assert res["exit_codes"] == sorted({o.get("exit_code") for o in obs}, key=str)
    original, control = focus["invocations"]
    assert original["same_on_every_version"] and not control["same_on_every_version"]
    assert control["before"]["exit_codes"] == [0] and control["after"]["exit_codes"] == [2]


def test_test_replays_come_from_the_recorded_runs(site):
    """Each test replay shows the recorded verdict, the ranking that chose the test and the run's role."""
    _, _, data = site
    items = {x["key"]: x for x in data["replays"]["items"]}
    assert list(items) == ["kestra-231", "kestra-208", "humanize-479"]
    for x in items.values():
        for run in x["runs"]:
            rep = json.loads((ROOT / "evidence" / run["run_id"] / "report.json").read_text(encoding="utf-8"))
            assert run["verdict"] == rep["final_verdict"], run["run_id"]
    sie = items["kestra-208"]["runs"][0]["attempts"][-1]
    plan = json.loads((ROOT / "evidence" / items["kestra-208"]["runs"][0]["run_id"] / "plan.json").read_text(encoding="utf-8"))
    assert sie["selection"]["strategy"] == "sie" and sie["selection"]["candidates"] == plan["candidate_count"]
    assert sie["rows"] == 7000 and sie["checked"]
    assert [r["role"] for r in items["kestra-208"]["runs"]] == ["blind", "guided"]
    assert [r["role"] for r in items["humanize-479"]["runs"]] == ["holdout", "post_freeze"]
    assert items["humanize-479"]["runs"][0]["attempts"][0]["selection"]["strategy"] == "bm25"


def test_optional_inputs_are_left_out_when_not_committed(site):
    """sie_story.json and recheck.json are shown only when committed; the build passes either way."""
    build, out, data = site
    for key, path in (("sie_story", build.SIE_STORY), ("recheck", build.RECHECK)):
        if not (ROOT / path).exists():
            assert data[key] is None, key
        assert (out / path).exists() == (data[key] is not None), key
        if data[key] is not None:
            assert data[key]["path"] == path
