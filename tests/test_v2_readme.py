"""The README's SIE model table must match the implementation, and fixed README content must stay."""
import re
from pathlib import Path

from regression_replay.investigate.sie import MODELS
from regression_replay.ranking import DEFAULT_MODEL

README = (Path(__file__).resolve().parents[1] / "README.md").read_text()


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
    first = README.splitlines()[:4]
    assert [line.split(":", 1)[0] for line in first] == ["Workflow", "Input", "Action", "Proof"]
    assert "Superlinked SIE reranker" in first[2] and "0 false verifications" in first[3]
    assert "Released under the [MIT License](LICENSE)." in README
    assert "Superlinked has permission to republish this project as an example." in README
    assert "PLACEHOLDER" not in README
