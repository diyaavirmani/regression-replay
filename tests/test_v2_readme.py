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
    title, introduction, links, overview, _ = README.split("\n\n", 4)
    assert title == "# Regression Replay"
    assert introduction.startswith("Regression Replay ") and "maintainers" in introduction
    assert "(docs/img/dashboard-tour.mp4)" in links and "(#quick-start)" in links
    assert "Superlinked" in overview and "Superlinked SIE reranker" in README
    assert "0 false verifications" in README.split("## Results", 1)[1]
    assert "Released under the [MIT License](LICENSE)." in README
    assert "Superlinked has permission to republish this project as an example." in README
    assert "PLACEHOLDER" not in README


def test_sections_follow_the_judging_order():
    order = ["## Links", "## Which bugs did Click #3030 fix?", "## Quick start", "## Superlinked SIE Integration",
             "## How it works", "## Results", "## Safety and approval", "## Limitations", "## Architecture",
             "## Upstream projects", "## License and permission"]
    positions = [README.index("\n" + heading) for heading in order]
    assert positions == sorted(positions)
    assert "\n## Results\n" in README  # docs/evaluation.md links README.md#results


def test_links_table_keeps_the_video_and_the_dashboard_apart():
    rows = README.splitlines()
    demo = next(line for line in rows if line.startswith("| **Demo video** |"))
    assert "(docs/img/dashboard-tour.mp4)" in demo
    assert "(docs/img/click-review.gif)" in README.split("## Links", 1)[0]
    assert ("| **Deployed dashboard** | [Open Regression Replay](https://diyaavirmani.github.io/regression-replay/) |"
            in rows)


def test_relative_links_resolve():
    root = Path(__file__).resolve().parents[1]
    prose = re.sub(r"```.*?```", "", README, flags=re.S)
    for target in re.findall(r"\]\(([^)\s]+)\)", prose):
        if not target.startswith(("http:", "https:", "#", "mailto:")):
            assert (root / target.split("#", 1)[0]).exists(), target
