"""Evaluation v3 claims and profiles: every claim loads, and no labelled test name reaches a claim or a profile."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("v3_check_claims", ROOT / "benchmarks" / "v3" / "check_claims.py")
check_claims = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_claims)
V3_PROFILES = ["andialbrecht-sqlparse", "python-markdown", "pyparsing", "marshmallow-code-marshmallow", "pypa-packaging"]


def test_claims_load_and_leak_no_labelled_names():
    assert check_claims.check(None) == []


def test_profiles_carry_no_labelled_names_or_answers():
    labels = json.loads((ROOT / "benchmarks" / "v3" / "labels.json").read_text(encoding="utf-8"))
    names = check_claims.labelled_names(labels)
    for profile in V3_PROFILES:
        text = (ROOT / "profiles" / profile / "profile.toml").read_text(encoding="utf-8")
        for name in names:
            assert not re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text), (profile, name)
        for case in labels["cases"]:
            assert case not in text, (profile, case)
