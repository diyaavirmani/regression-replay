"""One decision record, read by every surface, for every recorded investigation.

For each recorded V2 investigation (every folder with an investigation.json and an outcomes.json) the status, the
suggested action, closure and the evidence counts must agree across decision.json, outcomes.json, report.md,
report.html, the drafts and the CLI output, on both paths that write them:

* the run path (``rr investigation-report --repo``: finalize, report, exit status) on a disposable copy of the
  recorded inputs, and again after its outputs are deleted (a resumed run);
* the regeneration path (benchmarks/v2/regenerate.py) that writes the committed ``regenerated/`` folders, and again
  after that folder is deleted and regenerated in a temporary copy of the evidence tree.

The recorded folders under evidence/ are read, never written.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

from regression_replay.investigate import decision as decision_mod
from regression_replay.text import md_text
from tests.fixtures import counterfactuals as cf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks" / "v2"))
import regenerate  # noqa: E402

INVESTIGATIONS = regenerate.investigations()
IDS = [d.relative_to(ROOT / "evidence" / "v2").as_posix() for d in INVESTIGATIONS]
CLOSURE = decision_mod.CLOSURE
CLOSURE_TEXT = re.compile(r"supports closure|close this issue as (fixed|resolved)|already working before PR", re.I)
INPUTS = ("investigation.json", "plan.json", "approvals.json", "test_rr_scenarios.py")
OUTPUTS = ("decision.json", "outcomes.json", "report.md", "report.html")


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def copy_inputs(src: Path, dst: Path) -> Path:
    """The recorded inputs of one investigation (never its recorded outputs) in a disposable folder."""
    dst.mkdir(parents=True)
    for name in INPUTS:
        if (src / name).exists():
            shutil.copy2(src / name, dst / name)
    for p in sorted(src.glob("executions/*/run-*/run.json")):
        target = dst / p.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    return dst


def run_cli(d: Path, tmp: Path, monkeypatch, capsys) -> tuple[int, str]:
    from regression_replay import gitrepo
    from regression_replay.cli import main
    monkeypatch.setattr(gitrepo, "Repo", lambda path: cf.StubRepo())
    capsys.readouterr()
    code = main(["investigation-report", str(d), "--repo", str(tmp)])
    return code, capsys.readouterr().out


def evidence_text(ev: dict) -> str:
    return f"{ev['settled_observations']} of {ev['planned_observations']} planned observations"


def main_actions(recs: list[dict]) -> dict:
    out = {}
    for r in recs:
        if r.get("issue") is not None and r["issue"] not in out:
            out[r["issue"]] = r["action"]
    return out


def check_draft(number: int, i: dict, text: str, where) -> None:
    """A draft says closure only when the record supports it, quotes actual counts when evidence is incomplete,
    and never says how often something ran from the planned number."""
    assert bool(CLOSURE_TEXT.search(text)) == (i["closure"] == "supported"), (where, number, i["status"])
    ev = i["evidence"]
    if ev["planned"] and not ev["complete"] and ev["settled_observations"]:
        assert evidence_text(ev) in text, (where, number)
    for word, n in (("once", 1), ("twice", 2)):
        if f"run {word} in an isolated" in text:
            assert ev["complete"] and all(c["valid"] == n for c in ev["repeats_by_version"].values()), (where, number)


def check_run_surfaces(d: Path, code: int, cli_out: str) -> dict:
    dec = load(d / "decision.json")
    out = load(d / "outcomes.json")
    md = (d / "report.md").read_text(encoding="utf-8")
    page = (d / "report.html").read_text(encoding="utf-8")
    assert dec["schema"] == decision_mod.SCHEMA
    assert out["decision"]["counts"] == dec["counts"] and out["decision"]["scope_status"] == dec["scope_status"]
    assert out["decision"]["incomplete_issues"] == dec["incomplete_issues"]
    assert out["coverage"]["counts"]["closure_supported"] == dec["counts"]["closure_supported"]
    actions = main_actions(out["recommendations"])
    decision_html = page.split("<h2>Decision</h2>", 1)[1].split("<h2>Recommendations</h2>", 1)[0]
    rows = {int(m.group(1)): row for row in decision_html.split("<tr>")[2:] for m in [re.search(r">#(\d+)<", row)] if m}
    drafts = cf.drafts(d)
    assert sorted(drafts) == sorted(i["number"] for i in dec["issues"])
    assert (code == 4) == (dec["scope_status"] == "incomplete") and code in (0, 4)
    assert ("scope incomplete" in cli_out) == (code == 4)
    for i in dec["issues"]:
        n, ev = i["number"], i["evidence"]
        assert actions[n] == i["action"], n
        assert i["status_label"] == decision_mod.STATUS[i["status"]]
        assert (i["closure"] == "supported") == (i["action"] == CLOSURE)
        evid = f"{evidence_text(ev)} valid" if ev["planned"] else "nothing planned"
        assert (f"- #{n}: `{i['status']}` ({md_text(i['status_label'])}). Suggested action: **{md_text(i['action'])}**. "
                f"Evidence: {md_text(evid)}") in md, n
        assert f"- #{n}: **{md_text(i['action'])}**." in md.split("## Recommendations", 1)[1], n
        row = rows[n]
        assert html.escape(i["status_label"], quote=True) in row and f">{i['status']}<" in row, n
        assert html.escape(i["action"], quote=True) in row and evid in row, n
        counts = f"{ev['settled_observations']}/{ev['planned_observations']} observations" if ev["planned"] else "not planned"
        assert f"#{n}: {i['status']} ({counts}) -> {i['action']}" in cli_out, n
        check_draft(n, i, drafts[n], d)
    for n in dec["incomplete_issues"]:
        assert f"#{n}" in cli_out.split("scope incomplete", 1)[1]
    return dec


def snapshot(d: Path) -> dict:
    files = {name: (d / name).read_bytes() for name in OUTPUTS}
    files.update({f"drafts/{p.name}": p.read_bytes() for p in sorted((d / "drafts").glob("*.md"))})
    return files


# ------------------------------------------------------------------------------------------------ run path
@pytest.mark.parametrize("src", INVESTIGATIONS, ids=IDS)
def test_every_surface_of_a_run_reads_one_decision_record_and_survives_a_rerun(src, tmp_path, monkeypatch, capsys):
    d = copy_inputs(src, tmp_path / "inv")
    code, cli_out = run_cli(d, tmp_path, monkeypatch, capsys)
    dec = check_run_surfaces(d, code, cli_out)
    first = snapshot(d)
    # a resumed run: the outputs are gone (or half-written) and are recomputed from the same recorded inputs
    for name in OUTPUTS:
        (d / name).unlink()
    shutil.rmtree(d / "drafts")
    again, cli_again = run_cli(d, tmp_path, monkeypatch, capsys)
    assert snapshot(d) == first and again == code and cli_again == cli_out
    # and the committed regenerated record of the same evidence says the same thing, issue by issue
    regen = load(src / "regenerated" / "decision.json")

    def per_issue(x):
        return [(i["number"], i["status"], i["action"], i["closure"], i["evidence"]["settled_observations"],
                 i["evidence"]["planned_observations"]) for i in x["issues"]]
    assert per_issue(regen) == per_issue(dec)
    assert regen["scope_status"] == dec["scope_status"] and regen["incomplete_issues"] == dec["incomplete_issues"]


# ------------------------------------------------------------------------------------------------ regenerated path
@pytest.mark.parametrize("src", INVESTIGATIONS, ids=IDS)
def test_every_regenerated_surface_reads_one_decision_record(src):
    files = regenerate.regenerate(src)
    assert "decision.json" in files
    dec = json.loads(files["decision.json"])
    assert dec["schema"] == decision_mod.SCHEMA and dec["label"].startswith("REGENERATED")
    recs = json.loads(files["recommendations.json"])["recommendations"]
    cov = json.loads(files["coverage.json"])
    actions = main_actions(recs)
    rows = {int(m.group(1)): line for line in files["summary.md"].splitlines() for m in [re.match(r"\| #(\d+) ", line)] if m}
    assert cov["counts"]["closure_supported"] == dec["counts"]["closure_supported"]
    for i in dec["issues"]:
        n = i["number"]
        ci = next(x for x in cov["issues"] if x["number"] == n)
        assert actions[n] == ci["action"] == i["action"], n
        assert md_text(i["status_label"]) in rows[n] and md_text(i["action"]) in rows[n], n
        check_draft(n, i, files[f"drafts/issue-{n}.md"], src)
        kind = ci["reply"]["kind"]
        assert (kind in ("reproduced_and_resolved", "resolved_before_pr")) == (i["closure"] == "supported"), (n, kind)


def test_regenerated_outputs_survive_deletion_and_regeneration(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    for src in INVESTIGATIONS:
        rel = src.relative_to(ROOT)
        copy_inputs(src, root / rel)
        shutil.copy2(src / "outcomes.json", root / rel / "outcomes.json")
        github = src.parent / "github"
        if github.exists() and not (root / rel.parent / "github").exists():
            shutil.copytree(github, root / rel.parent / "github")
    monkeypatch.setattr(regenerate, "ROOT", root)
    monkeypatch.setattr(regenerate, "EVIDENCE", root / "evidence" / "v2")
    assert regenerate.main(["--check"]) == 1  # nothing regenerated yet: every file is missing
    assert regenerate.main([]) == 0
    assert regenerate.main(["--check"]) == 0
    for src in INVESTIGATIONS:
        out = root / src.relative_to(ROOT) / "regenerated"
        committed = {p.relative_to(src / "regenerated").as_posix(): p.read_bytes()
                     for p in sorted((src / "regenerated").rglob("*")) if p.is_file()}
        written = {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}
        assert written == committed, src


# ------------------------------------------------------------------------------------------------ the legacy path is gone
def test_no_surface_can_decide_without_the_evidence_ledger():
    from regression_replay.investigate import coverage, finalize, replies
    record = load(INVESTIGATIONS[0] / "investigation.json")
    with pytest.raises(TypeError):
        finalize.recommendations(record, [], {}, [], [])  # no evidence: no recommendation
    with pytest.raises(TypeError):
        replies.compose({}, record, [], 0)  # no decision record: no draft
    with pytest.raises(TypeError):
        finalize.draft_replies(record, {"outcomes": [], "recommendations": []}, [], {})
    with pytest.raises(TypeError):
        coverage.summarise(record, {"outcomes": []}, [], [], {})
    assert not hasattr(replies, "_repeats_text")  # the "run twice" sentence from the planned count


def test_runs_without_a_single_valid_observation_are_insufficient_evidence_not_a_result():
    """humanize #479 after_merge-run1: every observation of #524 was rejected, so nothing is decided for it."""
    src = ROOT / "evidence" / "v2" / "humanize-479" / "after_merge-run1"
    files = regenerate.regenerate(src)
    i = next(x for x in json.loads(files["decision.json"])["issues"] if x["number"] == 524)
    assert i["status"] == "insufficient_evidence" and i["closure"] == "withheld"
    assert i["action"] == decision_mod.RUN_PLANNED
    assert i["evidence"]["stages"]["started"] == i["evidence"]["planned_observations"] > 0
    assert i["evidence"]["settled_observations"] == 0
    draft = files["drafts/issue-524.md"]
    assert "twice" not in draft and not CLOSURE_TEXT.search(draft) and "rejected every observation" in draft


# ------------------------------------------------------------------------------------------------ the dashboard data
def test_the_dashboard_data_carries_the_decision_record():
    import importlib.util
    spec = importlib.util.spec_from_file_location("rr_site_build_decision", ROOT / "site" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    for key, slug in build.V2_CASES.items():
        case = build.v2_case(key, slug)
        stored = load(ROOT / "evidence" / "v2" / slug / "after_merge" / "regenerated" / "decision.json")
        got = case["decision"]
        assert got["schema"] == decision_mod.SCHEMA and got["scope_status"] == stored["scope_status"]
        assert got["counts"] == stored["counts"] and got["path"].endswith("regenerated/decision.json")
        for mine, theirs in zip(got["issues"], stored["issues"], strict=True):
            for field in ("number", "status", "status_label", "action", "closure", "review_required", "remaining_checks"):
                assert mine[field] == theirs[field], (slug, field)
            assert mine["evidence"]["settled_observations"] == theirs["evidence"]["settled_observations"]
