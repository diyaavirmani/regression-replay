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
    for name in ("index.html", "assets/app.js", "assets/landing.js", "assets/landing.css", "assets/console.js",
                 "assets/console.css"):
        text = (out / name).read_text(encoding="utf-8")
        assert 'href="/' not in text and "src=\"/" not in text and "url(/" not in text, name


def test_recorded_runs_are_labelled_as_recordings(site):
    _, out, _ = site
    assert "Loading recorded reports" in (out / "index.html").read_text(encoding="utf-8")
    landing = (out / "assets/landing.js").read_text(encoding="utf-8")
    assert "Recorded, not staged." in landing and "Replay of a recorded run" in landing
    console = (out / "assets/console.js").read_text(encoding="utf-8")
    assert "Recorded runs, read-only. Nothing here runs or posts anything." in console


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


# ------------------------------------------------------------------------- decision record, briefs and measurements
def _rows(data: dict) -> dict:
    return {r["id"]: r for r in data["measurements"]["rows"]}


def test_measurements_come_from_the_results_files(site):
    """One versioned source: the archived V1 figures from metrics.json, every re-check column from recheck.json."""
    _, out, data = site
    M, rows = data["measurements"], _rows(data)
    assert len(rows) == len(M["rows"]) and M["schema"] == "regression-replay/measurements/1"
    metrics = json.loads((ROOT / "benchmarks/results/metrics.json").read_text(encoding="utf-8"))
    v1 = rows["v1-recorded"]["values"]
    assert v1["verified"]["count"] == metrics["verified_executions"]["all"]
    assert v1["distinct_fixes"]["count"] == len(metrics["distinct_fixes_verified"])
    for r in M["rows"]:
        assert r["basis"] and set(r["basis"]) <= set(M["basis"]), r["id"]
        assert all((out / s).exists() for s in r["sources"]), r["id"]
    for rid in ("retrospective", "synthetic"):
        if rid in rows:
            assert rows[rid]["counted"] is False and rows[rid]["family"] == "test_verification"
    path = ROOT / "benchmarks/results/recheck.json"
    if not path.exists():
        assert "v2-recheck" not in rows
        return
    rc = json.loads(path.read_text(encoding="utf-8"))
    assert v1["verdicts"] == rc["counts"]["recorded"]
    assert rows["v2-recheck"]["values"]["verdicts"] == rc["counts"]["recomputed"]
    assert rows["v2-recheck"]["rules"] == rc["rules"]["current"]
    if rc["counts"].get("recomputed_v3"):
        v3 = rows["v3-recheck"]
        assert v3["values"]["verdicts"] == rc["counts"]["recomputed_v3"] and v3["rules"] == rc["rules"]["latest"]
        assert v3["values"]["verified"]["count"] == sum(1 for a in rc["attempts"] if (a.get("v3") or {}).get("verdict") == "VERIFIED")
    for rid in ("v1-recorded", "v2-recheck", "v3-recheck"):
        if rid in rows:
            v = rows[rid]["values"]
            assert v["acceptable_verified"]["count"] + v["abstentions_on_acceptable"]["count"] == v["acceptable_verified"]["of"], rid


def test_measurements_follow_recheck_json(tmp_path, monkeypatch):
    """Change the rules v3 verdict of one attempt in memory (no committed file is touched): the v3 row changes."""
    build = _build_module()
    path = ROOT / build.RECHECK
    if not path.exists():
        pytest.skip("recheck.json is not committed")
    before = path.read_bytes()
    real_load = build.load

    def modified(p):
        value = real_load(p)
        if Path(p) == path and (value["counts"] or {}).get("recomputed_v3"):
            a = next(a for a in value["attempts"] if (a.get("v3") or {}).get("verdict") == "VERIFIED")
            a["v3"]["verdict"] = "UNVERIFIED"
            value["counts"]["recomputed_v3"]["VERIFIED"] -= 1
            value["counts"]["recomputed_v3"]["UNVERIFIED"] = value["counts"]["recomputed_v3"].get("UNVERIFIED", 0) + 1
        return value

    plain = tmp_path / "plain"
    build.build(plain)
    monkeypatch.setattr(build, "load", modified)
    changed = tmp_path / "changed"
    build.build(changed)
    a, b = _rows(_rendered(plain)), _rows(_rendered(changed))
    if "v3-recheck" not in a:
        pytest.skip("recheck.json has no rules v3 column")
    assert b["v3-recheck"]["values"]["verified"]["count"] == a["v3-recheck"]["values"]["verified"]["count"] - 1
    assert b["v2-recheck"] == a["v2-recheck"]
    assert path.read_bytes() == before


def test_decision_rows_and_tones_cover_the_record(site):
    """Each investigation's decision measurement repeats decision.json; every status has exactly one tone."""
    build, _, data = site
    assert set(build.STATUS_TONE) == set(build.DECISION.STATUS)
    assert set(build.STATUS_TONE.values()) <= {"ok", "warn", "bad", "muted", "info"}
    rows = _rows(data)
    for key, case in data["v2"].items():
        dec = case["decision"]
        assert dec["tones"] == build.STATUS_TONE and set(dec["status_labels"]) == set(build.STATUS_TONE), key
        v = rows[f"decision-{key}"]["values"]
        k = dec["counts"]
        assert (v["selected"], v["closure_supported"], v["closure_withheld"], v["review_required"]) == \
            (k["selected"], k["closure_supported"], k["closure_withheld"], k["review_required"]), key
        assert v["scope_status"] == dec["scope_status"], key
        for i in dec["issues"]:
            ev = i["evidence"]
            assert ev["settled_observations"] <= ev["planned_observations"], (key, i["number"])


def test_issue_briefs_come_from_the_saved_snapshots(site):
    """#3084's inputs keep their origin (report body versus a file linked from a comment); #3085's duplicate chain
    and its primary check and control are read from the saved GitHub comments and the plan."""
    _, out, data = site
    click = data["v2"]["click"]
    b84, b85 = click["briefs"]["3084"], click["briefs"]["3085"]
    kinds = {s["kind"]: s for s in b84["sources"]}
    assert set(kinds) == {"report", "linked_file"}
    assert kinds["report"]["scenarios"] == ["i3084_s1"]
    linked = kinds["linked_file"]
    assert "mkdocs/__main__.py" in linked["label"] and "pawamoy" in linked["label"]
    assert linked["via_url"].startswith("https://github.com/pallets/click/issues/3084#issuecomment-")
    assert "i3084_s1" not in linked["scenarios"] and linked["scenarios"]
    dup = b85["duplicate"]
    comments = json.loads((out / dup["source"]).read_text(encoding="utf-8"))["data"]
    said = next(c for c in comments if f"duplicate of #{dup['of']}" in c["body"])
    assert (dup["of"], dup["by"], dup["at"]) == (3084, said["user"]["login"], said["created_at"])
    assert dup["target"]["state"] == "closed" and dup["target"]["closed_at"]
    assert b84["duplicates"] == [3085]
    roles = {c["experiment_id"]: c["role"] for c in b85["checks"]}
    assert b85["timeline"] == {"primary": "i3085_s1", "control": "i3085_s1_given"}
    assert roles == {"i3085_s1": "scenario", "i3085_s1_given": "control"}
    assert "hello --name" in b85["transcripts"]
    # zero-planned issues carry no checks and no timeline, so the page shows no repeats or results for them
    for i in click["decision"]["issues"]:
        if not i["evidence"]["planned"]:
            assert not click["briefs"][str(i["number"])]["checks"] and click["briefs"][str(i["number"])]["timeline"] is None


def test_pages_carry_a_content_security_policy(site):
    """No inline script or style attribute anywhere; the folder listings pin their one stylesheet by hash."""
    _, out, data = site
    index = (out / "index.html").read_text(encoding="utf-8")
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', index).group(1)
    assert "script-src 'self'" in policy and "style-src 'self'" in policy and "unsafe" not in policy
    assert "object-src 'none'" in policy and "base-uri 'none'" in policy
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", index), "inline script"
    assert " style=" not in index
    for name in ("app.js", "shared.js", "landing.js", "console.js"):
        js = (ROOT / "site" / "assets" / name).read_text(encoding="utf-8")
        assert 'style="' not in js, name
    folder = data["v1"]["humanize"]["attempts"][0]["runs"][0]["dir"]
    page = (out / folder / "index.html").read_text(encoding="utf-8")
    css = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
    import base64
    import hashlib
    pinned = "'sha256-" + base64.b64encode(hashlib.sha256(css.encode()).digest()).decode() + "'"
    assert f"default-src 'none'; style-src {pinned};" in page and "<script" not in page


def test_data_json_is_compact_and_equals_the_page_data(site):
    _, out, data = site
    text = (out / "assets" / "data.json").read_text(encoding="utf-8")
    assert "\n " not in text and text.endswith("\n")
    assert _rendered(out) == data


def test_retired_workspace_is_not_published(site):
    """The landing page and the console replace the earlier workspace; none of its files or markup ship."""
    _, out, _ = site
    for name in ("review.js", "review.css", "site.css", "decision.css", "fonts/PlusJakartaSans-latin.woff2"):
        assert not (out / "assets" / name).exists(), name
    page = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="workspace"' not in page and 'id="detail-view"' not in page
    assert 'id="landing"' in page and 'id="console-view"' in page


def test_shared_links_reject_script_urls():
    """Both views build links through shared.js: only fragments, https: URLs and relative paths pass."""
    shared = (ROOT / "site" / "assets" / "shared.js").read_text(encoding="utf-8")
    assert "const safeHref" in shared and "esc(safeHref(href))" in shared
    assert '!/^[a-z][a-z0-9+.-]*:/i.test(h)' in shared and 'return "#";' in shared
    for name in ("landing.js", "console.js"):
        page = (ROOT / "site" / "assets" / name).read_text(encoding="utf-8")
        assert "const href = (u) => esc(RR.safeHref(u));" in page, name


def test_readme_recheck_table_agrees_with_the_measurements(site):
    """The README's re-check table (written by benchmarks/recheck.py) shows the same figures as the dashboard's one
    measurement source. It has no rules v3 column yet; the dashboard shows v3 from recheck.json."""
    _, _, data = site
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    if "| Measure | As recorded (rules v1) |" not in readme or "v2-recheck" not in _rows(data):
        pytest.skip("no re-check table in the README")
    block = readme[readme.index("| Measure | As recorded (rules v1) |"):readme.index("<!-- recheck-results:end -->")]
    table = {}
    for line in block.splitlines():
        cells = [c.strip().strip("*").strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4:
            table[cells[0]] = cells[1:]
    rows = _rows(data)
    v1, v2, rg = (rows[k]["values"] for k in ("v1-recorded", "v2-recheck", "red-to-green"))
    pair = lambda v: f"{v['count']} of {v['of']}"  # noqa: E731
    verdicts = lambda v: " / ".join(str(v["verdicts"].get(k, 0)) for k in ("VERIFIED", "UNVERIFIED", "NOT_DEMONSTRATED"))  # noqa: E731
    assert table["False verifications on control attempts"] == [pair(v1["false_on_control_attempts"]), pair(v2["false_on_control_attempts"]), pair(rg["false_on_control_attempts"])]
    assert table["Distinct control tests accepted"] == [pair(v1["false_on_distinct_controls"]), pair(v2["false_on_distinct_controls"]), pair(rg["false_on_distinct_controls"])]
    assert table["Distinct real fixes verified under the approved claim"][:2] == [pair(v1["distinct_fixes"]), pair(v2["distinct_fixes"])]
    assert table["Attempts VERIFIED / UNVERIFIED / NOT_DEMONSTRATED"][:2] == [verdicts(v1), verdicts(v2)]


def test_retrieval_rows_come_from_the_committed_ablation_and_recordings():
    """The retrieval and recovery rows quote the committed results; the charged credits are summed from the
    recordings and never typed in."""
    build = _build_module()
    rows = {r["id"]: r for r in build._retrieval_measurements()}
    ab = json.loads((ROOT / "benchmarks/results/retrieval_ablation.json").read_text(encoding="utf-8"))
    for name, arm in ab["v1"]["arms"].items():
        hits = arm["top1_hits"]
        assert f"{name} {hits['numerator']}/{hits['denominator']}" in rows["retrieval-v1"]["values"]["figures"]
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "benchmarks/results/sie-ablation").glob("*.json")
            if not p.name.startswith("budget-")]
    charged = sum(float(r["credits"]) for r in recs)
    assert f"{len(recs)} requests" in rows["retrieval-sie-cost"]["values"]["figures"]
    assert f"{charged:.1f} credits charged" in rows["retrieval-sie-cost"]["values"]["figures"]
    assert all(not r["counted"] for r in rows.values())
    assert "same next test as BM25" in rows["recovery-sie"]["values"]["figures"]
    assert all((ROOT / s).is_file() for r in rows.values() for s in r["sources"])


# ------------------------------------------------------------------------------------------- the landing page
def test_landing_quotes_match_the_saved_comments(site):
    _, _, data = site
    quotes = data["landing"]["quotes"]
    assert [(q["kind"], q["author"]) for q in quotes] == [("comment", "davidism"), ("reopened", "kdeldycke")]
    for q in quotes:
        snapshot = json.loads((ROOT / q["snapshot"]).read_text(encoding="utf-8"))
        assert any(q["text"] in (c.get("body") or "") for c in snapshot["data"])


def test_landing_quotes_refuse_a_changed_or_missing_quote(site):
    build, _, _ = site
    with pytest.raises(SystemExit, match="does not appear verbatim"):
        build.maintainer_quotes(build.QUOTE_SOURCE.replace("didn't change anything", "changed nothing"))
    with pytest.raises(SystemExit, match="quote from Click is missing"):
        build.maintainer_quotes(build.QUOTE_SOURCE.split("Issue #2012", 1)[0])


def test_landing_film_is_a_slice_of_the_committed_run(site):
    build, _, data = site
    film = data["landing"]["film"]
    report = json.loads((ROOT / build.FILM_RUN / "report.json").read_text(encoding="utf-8"))
    assert film["final_verdict"] == report["final_verdict"]
    assert len(film["attempts"]) == len(report["attempts"])
    tracked = subprocess.run(["git", "ls-files", build.FILM_RUN], cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout.split()
    assert film["lines"] and {line["source"] for line in film["lines"]} <= set(tracked)
    assert all(re.fullmatch(r"(\d\d:\d\d:\d\d)?", line["t"]) for line in film["lines"])


def test_landing_v3_figures_come_from_the_scores_file(site):
    build, _, data = site
    v3 = data["landing"]["v3"]
    scores = json.loads((ROOT / build.V3_SCORES).read_text(encoding="utf-8"))
    everything = scores["groups"][build.V3_GROUP]["aggregate"]["all"]
    assert v3["cases"] == scores["groups"][build.V3_GROUP]["cases_scored"]
    assert v3["false_verification"]["rr"]["count"] == everything["false_verification_strict"]["numerator"]
    assert v3["valid_positives"]["rr"]["of"] == everything["valid_positives_accepted"]["denominator"]
    assert build.v3_scores(set()) is None  # an uncommitted scores file is never shown


def test_landing_quickstart_commands_are_documented(site):
    _, _, data = site
    docs = (ROOT / "README.md").read_text(encoding="utf-8") + (ROOT / "docs" / "reproduce.md").read_text(encoding="utf-8")
    steps = data["landing"]["quickstart"]
    assert [s["step"] for s in steps][:2] == ["Clone", "Install"]
    assert all(part in docs for s in steps for part in s["command"].split(" && "))


def test_landing_extraction_marks_quote_the_saved_issue(site):
    _, _, data = site
    example = data["landing"]["extraction"]
    snapshot = json.loads((ROOT / example["snapshot"]).read_text(encoding="utf-8"))
    body = snapshot["data"]["body"].replace("\r\n", "\n").split("\n")
    assert example["lines"] and all(line["text"] in body and line["marks"] for line in example["lines"])


def test_console_decisions_come_from_the_click_rerun(site):
    """The console lists the 2026-12-12 Click rerun (the run the README shows); every changed status is named."""
    build, _, data = site
    rerun = data["landing"]["click_rerun"]
    record = json.loads((ROOT / build.CLICK_RERUN / "decision.json").read_text(encoding="utf-8"))
    assert [(i["number"], i["status"]) for i in rerun["issues"]] == [(i["number"], i["status"]) for i in record["issues"]]
    assert rerun["counts"]["closure_supported"] == record["counts"]["closure_supported"]
    archived = {i["number"]: i["status"] for i in data["v2"]["click"]["decision"]["issues"]}
    differs = [i["number"] for i in record["issues"] if archived.get(i["number"]) not in (None, i["status"])]
    assert [c["number"] for c in rerun["changed"]] == differs and differs
    assert (ROOT / rerun["report"]).is_file()
