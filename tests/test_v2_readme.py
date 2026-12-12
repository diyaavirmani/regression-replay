"""The README's SIE model table must match the implementation, and fixed README content must stay."""
import re
from pathlib import Path

from regression_replay.investigate.sie import MODELS
from regression_replay.ranking import DEFAULT_MODEL

README = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")


def sie_table_models() -> set[str]:
    section = README.split("## Superlinked SIE Integration", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| `")]
    return {re.match(r"\| `([^`]+)`", row).group(1) for row in rows}


def test_model_table_matches_the_implementation():
    assert sie_table_models() == set(MODELS.values()) | {DEFAULT_MODEL}


def test_section_is_near_the_top_and_names_the_reranker():
    assert README.index("## Superlinked SIE Integration") < README.index("## How it works")
    assert "Qwen/Qwen3-Reranker-4B" in README


def test_fixed_content_is_preserved():
    intro = README.split("## Use case", 1)[0]
    assert re.match(r"<h1\b[^>]*>Regression Replay</h1>", intro)
    assert "Regression Replay is an AI agent" in intro and "maintainers" in intro
    assert "Superlinked" in intro and "Superlinked SIE reranker" in README
    assert "0 false verifications" in README.split("## Results", 1)[1]
    assert "Released under the [MIT License](LICENSE)." in README
    assert "Superlinked has permission to republish this project as an example." in README
    assert "PLACEHOLDER" not in README


def test_sections_follow_the_intro_and_navigation():
    sections = re.findall(r"^## (.+)$", README, re.M)
    order = ["Use case", "Superlinked SIE Integration", "Results", "How it works", "Quick start",
             "Where the evidence lives", "Architecture", "Upstream projects", "License and permission"]
    assert [section for section in sections if section in order] == order
    anchors = {section.lower().replace(" ", "-") for section in sections}
    targets = re.findall(r'href="#([^"]+)"', README)
    assert targets and set(targets) <= anchors


def test_intro_example_links_to_the_recorded_command():
    intro = README.split("## Use case", 1)[0]
    assert 'src="docs/img/click-3085-comparison.svg"' in intro
    assert 'href="evidence/rerun/click-3030-20261212/drafts/issue-3085.md"' in intro
    assert "hello --name" in intro


def test_relative_links_resolve():
    root = Path(__file__).resolve().parents[1]
    prose = re.sub(r"```.*?```", "", README, flags=re.S)
    links = re.findall(r"\]\(([^)\s]+)\)", prose)
    links += re.findall(r'(?:href|src|srcset)="([^"]+)"', prose)
    for target in links:
        if not target.startswith(("http:", "https:", "#", "mailto:")):
            assert (root / target.split("#", 1)[0]).exists(), target
