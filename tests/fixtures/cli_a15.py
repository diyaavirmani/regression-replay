"""A15: two fixture cases prepared for the public CLI path (FIXTURE DATA ONLY, never upstream evidence).

``python -m tests.fixtures.cli_a15 DEST`` writes, under DEST:

- ``mint-exact/repo``: ``drink("mint tea")`` returns "iced tea" at the baseline and "fresh" at the candidate; the
  test asserts ``drink("mint tea") == "fresh"``. With the typed claim ``claims/mint-exact.claim.toml`` the expected
  verdict is VERIFIED.
- ``iced-tea-other/repo``: only ``drink("mint")`` changes; ``drink("iced tea")`` returns "lukewarm" on both sides.
  The test checks ``drink("mint")``. With the typed claim ``claims/iced-tea-other.claim.toml`` (about
  ``drink("iced tea")``) the expected verdict is UNVERIFIED.
- ``profiles/cafe/profile.toml``: a pytest profile for the fixture package ``cafe`` on the digest-pinned CPython image of the
  Humanize profile, with its own cache volume.
- ``commands.sh``: the exact ``rr`` command lines, in order, with the test-harness approver label.

Each repository is packaged minimally (pyproject.toml, hatchling) because the container driver installs the revision
with ``pip install --no-build-isolation`` from the prepared cache. Nothing here touches the network or Docker.
"""
from __future__ import annotations

import shlex
import sys
from pathlib import Path

from tests.fixtures import pyrepo

APPROVER = "test harness (automated fixture, not a person)"
IMAGE = "python@sha256:cb33f7f771ecec2ef1225cf39b159591a040391bd73e4c01f00fdfc4c47611d2"  # profiles/python-humanize
CACHE = "rr-pyenv-fixture-cafe"
REQUIREMENTS = ["pytest==9.2.0", "hatchling==1.33.0"]
REPOSITORY = "regression-replay-fixture/cafe"
REPOSITORY_URL = "https://github.com/diyaavirmani/regression-replay"  # where the fixture builder lives


def cafe(menu: dict) -> str:
    """The production module; the answers live in drink's body, so discovery sees drink change between revisions."""
    branches = "".join(f"    if flavour == {k!r}:\n        return {v!r}\n" for k, v in menu.items())
    return f"def drink(flavour):\n{branches}    return 'water'\n"


def _toml(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def claim_toml(issue: str, title: str, symptom: str, quote: str, expected_text: str, argument: str,
               expected: str, reported: str) -> str:
    """A typed claim in the claim-file format; every value is quoted from the fixture's own report fields."""
    return "\n".join([
        "# FIXTURE claim (A15): a synthetic report about the fixture package cafe, not an upstream issue.",
        f"repository = {_toml(REPOSITORY)}",
        f"source_url = {_toml('https://example.invalid/fixture/cafe/issues/' + issue)}",
        f"issue_title = {_toml(title)}",
        f"reported_symptom = {_toml(symptom)}",
        f"triggering_input = {_toml(quote)}",
        f"expected_behavior = {_toml(expected_text)}",
        f"observable_assertion = {_toml(expected_text)}",
        'out_of_scope = ["other inputs"]',
        "",
        "[expected_failure]",
        'observable = "assertion_mismatch"',
        "",
        "[proof.input]",
        'callable = "drink"',
        "exact = true",
        f"quote = {_toml(quote)}",
        "",
        "[[proof.input.arguments]]",
        "position = 0",
        f"value = {_toml(argument)}",
        "",
        "[proof.expected]",
        'kind = "equals"',
        f"value = {_toml(expected)}",
        "",
        "[proof.symptom]",
        'kind = "equals"',
        f"value = {_toml(reported)}",
        "",
    ])


CASES = {
    "mint-exact": {
        "baseline": cafe({"mint tea": "iced tea"}), "candidate": cafe({"mint tea": "fresh"}),
        "test": 'from cafe import drink\n\n\ndef test_mint_exact():\n    assert drink("mint tea") == "fresh"\n',
        "selector": "tests/test_cafe.py::test_mint_exact", "expected_verdict": "VERIFIED",
        "claim": claim_toml("1", 'drink("mint tea") returns the wrong drink', 'drink("mint tea") returns "iced tea".',
                            'drink("mint tea")', 'drink("mint tea") returns "fresh".', '"mint tea"', '"fresh"',
                            '"iced tea"'),
    },
    "iced-tea-other": {
        "baseline": cafe({"mint": "iced tea", "iced tea": "lukewarm"}),
        "candidate": cafe({"mint": "fresh mint", "iced tea": "lukewarm"}),
        "test": 'from cafe import drink\n\n\ndef test_changed():\n    assert drink("mint") != "iced tea"\n',
        "selector": "tests/test_cafe.py::test_changed", "expected_verdict": "UNVERIFIED",
        "claim": claim_toml("2", 'drink("iced tea") returns the wrong drink', 'drink("iced tea") returns "lukewarm".',
                            'drink("iced tea")', 'drink("iced tea") returns "iced tea".', '"iced tea"', '"iced tea"',
                            '"lukewarm"'),
    },
}

PROFILE = "\n".join([
    "# FIXTURE profile (A15): how to build and test the fixture package cafe in isolation. No case answers.",
    "repeats = 2",
    "",
    "[repository]",
    f"name = {_toml(REPOSITORY)}",
    f"url = {_toml(REPOSITORY_URL)}",
    "",
    "[adapter]",
    'kind = "pytest"',
    'source_roots = ["cafe"]',
    'test_roots = ["tests"]',
    'production_markers = ["cafe"]',
    'package = "cafe"',
    "",
    "[runtime]",
    f"image = {_toml(IMAGE)}",
    f"cache_volume = {_toml(CACHE)}",
    "python_requirements = [" + ", ".join(_toml(r) for r in REQUIREMENTS) + "]",
    "",
    "[limits]",
    "cpus = 2.0",
    "memory_mb = 2048",
    "pids = 1024",
    "timeout_s = 600",
    "prepare_timeout_s = 900",
    "",
])


def write(dest: Path) -> dict:
    dest = dest.resolve()
    (dest / "claims").mkdir(parents=True, exist_ok=True)
    (dest / "profiles" / "cafe").mkdir(parents=True, exist_ok=True)
    (dest / "profiles" / "cafe" / "profile.toml").write_bytes(PROFILE.encode("utf-8"))
    out = {}
    for key, case in CASES.items():
        fx = pyrepo.build(dest / key, case["baseline"], case["candidate"], case["test"], packaged=True)
        claim = dest / "claims" / f"{key}.claim.toml"
        claim.write_bytes(case["claim"].encode("utf-8"))
        out[key] = {"repo": fx.path, "baseline": fx.baseline, "candidate": fx.candidate, "claim": claim,
                    "selector": case["selector"], "expected_verdict": case["expected_verdict"], "fixture": fx}
    return out


def commands(dest: Path, cases: dict, rr: str = "rr") -> str:
    """The public CLI path per case: plan (guided), approve (test harness), run, report, recheck."""
    q = shlex.quote
    profile, runs = dest.resolve() / "profiles" / "cafe" / "profile.toml", dest.resolve() / "runs"
    lines = ["# FIXTURE runs (A15). Needs the prepared cache volume " + CACHE + " (see the networked step below).",
             "set -eu", f"RR={q(rr)}", f"P={q(profile.as_posix())}", f"RUNS={q(runs.as_posix())}", "",
             "# Networked, once, needs the user's approval: fills " + CACHE + " with " + " ".join(REQUIREMENTS),
             f'# "$RR" prepare --repo {q(cases["mint-exact"]["repo"].as_posix())} --profile "$P" '
             f'--revision {cases["mint-exact"]["candidate"]} --by "<person approving network>"', ""]
    for key, c in cases.items():
        lines += [f"# {key}: expected {c['expected_verdict']}",
                  f'"$RR" plan --repo {q(c["repo"].as_posix())} --profile "$P" --runs-dir "$RUNS" '
                  f'--claim {q(c["claim"].as_posix())} --baseline {c["baseline"]} --candidate {c["candidate"]} '
                  f'--strategy bm25 --start-with {q(c["selector"])} --case fixture-a15-{key}',
                  '# then, with RUN set to the run directory rr plan printed and DIGEST to the scope digest prefix',
                  '# that "$RR" approval "$RUN" shows:',
                  f'# "$RR" approve "$RUN" --by {q(APPROVER)} --channel test-harness --confirm "$DIGEST"',
                  f'# "$RR" run "$RUN" --repo {q(c["repo"].as_posix())} --profile "$P" --report',
                  '# "$RR" report "$RUN"',
                  f'# "$RR" recheck "$RUN" --attempt 1 --sources "$RUN/sources" --profiles {q((dest.resolve() / "profiles").as_posix())}',
                  ""]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m tests.fixtures.cli_a15 DEST", file=sys.stderr)
        return 2
    dest = Path(argv[0])
    cases = write(dest)
    text = commands(dest, cases)
    (dest / "commands.sh").write_bytes((text + "\n").encode("utf-8"))
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
