"""Evaluation answers must never reach the agent."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "regression_replay"


def test_product_code_never_reads_benchmarks_or_labels():
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "labels.json" not in text, path
        assert "benchmarks" not in text, path


def test_profiles_and_claims_contain_no_labelled_selectors():
    labels = json.loads((ROOT / "benchmarks" / "labels.json").read_text(encoding="utf-8"))
    answers = {s for v in labels.values() if isinstance(v, dict) and isinstance(v.get("acceptable"), list)
               for s in v["acceptable"] + v.get("controls", [])}
    names = {a.rsplit(".", 1)[-1].split("::")[-1] for a in answers}
    inputs = list((ROOT / "profiles").rglob("*.toml")) + list((ROOT / "examples" / "cases").glob("*.toml"))
    assert inputs
    for path in inputs:
        text = path.read_text(encoding="utf-8")
        for name in names:
            assert name not in text, f"{name} leaks into {path.name}"
