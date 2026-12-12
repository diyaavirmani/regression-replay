"""evidence/index.html is current, self-contained, has working relative links and takes every number from metrics."""
import copy
import importlib.util
import json
import re
import shutil
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "evidence" / "index.html"
spec = importlib.util.spec_from_file_location("evidence_index", ROOT / "benchmarks" / "evidence_index.py")
evidence_index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evidence_index)


def hrefs(text: str) -> list[str]:
    return re.findall(r"href='([^']*)'", text) + re.findall(r'href="([^"]*)"', text)


def assert_links_resolve(index: Path) -> int:
    text = index.read_text(encoding="utf-8")
    ids = set(re.findall(r"id='([^']+)'", text))
    count = 0
    for link in hrefs(text):
        parsed = urlparse(link)
        assert not parsed.scheme and not parsed.netloc, f"external link {link}"
        if link.startswith("#"):
            assert link[1:] in ids, f"missing anchor {link}"
            continue
        assert not link.startswith("/"), f"absolute link {link}"
        target = (index.parent / unquote(parsed.path)).resolve()
        assert target.exists(), f"broken link {link}"
        count += 1
    return count


def test_committed_index_is_current():
    assert INDEX.read_text(encoding="utf-8") == evidence_index.build(ROOT), "run `python benchmarks/evaluate.py index`"


def test_every_index_link_resolves_from_the_checkout_and_after_relocation(tmp_path):
    assert assert_links_resolve(INDEX) > 40
    elsewhere = tmp_path / "a copy" / "regression-replay"
    for part in ("evidence", "docs", "benchmarks/results"):
        shutil.copytree(ROOT / part, elsewhere / part)
    assert assert_links_resolve(elsewhere / "evidence" / "index.html") > 40


def test_index_has_no_external_resources_and_supports_both_themes():
    text = INDEX.read_text(encoding="utf-8")
    assert not re.search(r"<(script|img|link|iframe)[^>]+(src|href)=", text, re.I)
    assert "@import" not in text and "url(" not in text and "http" not in text.split("<main>")[0]
    assert '@media (prefers-color-scheme:dark){:root:not([data-theme="light"])' in text
    assert ':root[data-theme="dark"]' in text and "try{localStorage" in text
    assert "name='viewport'" in text


def test_index_lists_every_run_and_labels_the_special_ones():
    text = INDEX.read_text(encoding="utf-8")
    registry = json.loads((ROOT / "benchmarks" / "runs.json").read_text(encoding="utf-8"))["runs"]
    for entry in registry:
        assert f"{entry['run_id']}/report.html" in text
    assert "blocked-push-" in text and "Execution workers launched" in text
    assert "not counted in the headline" in text            # the post-freeze #479 replay
    assert "not an autonomous selection failure" in text     # the guided #208 retry
    assert text.count("Selected by the Superlinked Inference Engine") == 2  # #231 and #208 featured cards
    assert evidence_index.SCORE_NOTE in text


def test_numbers_come_from_metrics_not_from_the_template():
    data = evidence_index.load_inputs(ROOT)
    m = data["metrics"]
    text = evidence_index.render(data)
    assert f"{m['sie_costs']['documented_total_credits']:,}" in text
    assert f"{len(m['distinct_fixes_verified'])} of {len(m['distinct_fixes_executed'])}" in text
    fake = copy.deepcopy(data)
    fake["metrics"]["sie_costs"]["documented_total_credits"] = 98765
    fake["metrics"]["verified_executions"]["excluding_post_freeze"] = 4321
    fake["metrics"]["top1_agreement"]["same_top1"] = 77
    fake["comparison"]["attempt_level"]["red_to_green"]["false_verifications_on_controls"] = {"count": 55, "of": 66}
    changed = evidence_index.render(fake)
    for value in ("98,765", "4321", "on 77 of", "55 of 66"):
        assert value in changed and value not in text
