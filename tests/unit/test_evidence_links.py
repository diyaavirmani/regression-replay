"""Every evidence link in every exported report resolves, points at the right record, and survives relocation."""
import hashlib
import json
import re
import shutil
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest

from regression_replay.report import write_reports

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "evidence"
BUNDLES = sorted(p for p in EVIDENCE.iterdir() if p.is_dir() and (p / "plan.json").exists())


def local_links(report: Path) -> list[str]:
    text = report.read_text(encoding="utf-8")
    found = re.findall(r'href="([^"]+)"', text) if report.suffix == ".html" else re.findall(r"\]\(([^)]+)\)", text)
    return [unquote(link) for link in found if not urlparse(link).scheme and not link.startswith("#")]


def assert_links_resolve(bundle: Path) -> int:
    count = 0
    for name in ("report.html", "report.md"):
        for link in local_links(bundle / name):
            assert not link.startswith("/") and ".." not in Path(link).parts, f"{bundle.name}/{name}: {link} leaves the bundle"
            assert (bundle / link).is_file(), f"{bundle.name}/{name}: broken link {link}"
            count += 1
    return count


def assert_links_match_records(bundle: Path) -> int:
    report = json.loads((bundle / "report.json").read_text(encoding="utf-8"))
    html_side_links = {link for link in local_links(bundle / "report.html") if link.endswith("side.json")}
    seen = set()
    for attempt in report["attempts"]:
        number, selector = attempt["attempt"]["attempt"], attempt["attempt"]["selector"]
        for run in attempt["runs"]:
            ev = run["evidence"]
            assert ev["status"] == "ok", f"{bundle.name}: {ev}"
            assert ev["side_json"].startswith(f"attempt-{number}/{run['side']}-{run['repeat']}/")
            stored = json.loads((bundle / ev["side_json"]).read_text(encoding="utf-8"))
            assert (stored["side"], stored["repeat"], stored["revision"], stored["selector"]) == \
                   (run["side"], run["repeat"], run["revision"], selector)
            assert stored["revision"] == report["plan"]["baseline" if run["side"] == "baseline" else "candidate"]
            for link, xml in zip(ev["junit"], stored["xml_files"], strict=False):
                assert hashlib.sha256((bundle / link).read_bytes()).hexdigest() == xml["sha256"]
            assert len(ev["junit"]) == len(stored["xml_files"]) >= 1
            seen.add(ev["side_json"])
    assert html_side_links == seen, f"{bundle.name}: HTML links differ from the recorded side records"
    return len(seen)


def test_every_committed_report_link_resolves_and_matches_its_record():
    side_links = sum(assert_links_match_records(b) for b in BUNDLES)
    total = sum(assert_links_resolve(b) for b in BUNDLES)
    assert side_links == 44  # 11 attempts x 2 sides x 2 repeats, all exported
    assert total == 2 * 3 * 44  # side.json, JUnit XML and stdout, in both HTML and Markdown


def test_reports_regenerate_identically_from_committed_evidence(tmp_path):
    for bundle in BUNDLES + [EVIDENCE / "blocked-push-20261204T104424Z-1e1696"]:
        copy = tmp_path / bundle.name
        shutil.copytree(bundle, copy)
        write_reports(copy, index=False)
        for name in ("report.html", "report.md", "report.json"):
            assert (copy / name).read_text(encoding="utf-8") == (bundle / name).read_text(encoding="utf-8"), \
                f"{bundle.name}/{name} is stale: run `python benchmarks/evaluate.py reports`"


@pytest.mark.parametrize("bundle", [b for b in BUNDLES if b.name.startswith(("kestra-208-guided", "humanize-479-holdout"))],
                         ids=lambda b: b.name.split("-2026")[0])
def test_bundle_relocated_to_an_unrelated_directory(tmp_path, bundle):
    elsewhere = tmp_path / "some" / "other place" / bundle.name
    shutil.copytree(bundle, elsewhere)
    assert assert_links_resolve(elsewhere) > 0           # committed report, as copied
    write_reports(elsewhere, index=False)               # and a report rendered in the new place
    assert assert_links_resolve(elsewhere) > 0
    assert_links_match_records(elsewhere)
    assert str(tmp_path) not in (elsewhere / "report.html").read_text(encoding="utf-8")


def test_local_run_layout_links_full_logs(tmp_path):
    bundle = next(b for b in BUNDLES if b.name.startswith("humanize-479-holdout"))
    run = tmp_path / bundle.name
    shutil.copytree(bundle, run)
    for tail in run.rglob("std*.tail.txt"):
        tail.rename(tail.with_name(tail.name.replace(".tail", "")))
    write_reports(run, index=False)
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    assert all(r["evidence"]["stdout"].endswith("/stdout.txt") for a in report["attempts"] for r in a["runs"])
    assert_links_resolve(run)


def test_a_side_record_that_disagrees_is_not_linked(tmp_path):
    bundle = next(b for b in BUNDLES if b.name.startswith("humanize-479-holdout"))
    run = tmp_path / bundle.name
    shutil.copytree(bundle, run)
    side = run / "attempt-1" / "candidate-1" / "side.json"
    record = json.loads(side.read_text(encoding="utf-8"))
    record["revision"] = "0" * 40
    side.write_text(json.dumps(record), encoding="utf-8", newline="\n")
    write_reports(run, index=False)
    rows = json.loads((run / "report.json").read_text(encoding="utf-8"))["attempts"][0]["runs"]
    bad = next(r for r in rows if r["side"] == "candidate" and r["repeat"] == 1)
    assert bad["evidence"]["status"] == "mismatch"
    assert "candidate-1/side.json" not in (run / "report.html").read_text(encoding="utf-8")
