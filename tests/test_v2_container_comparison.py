"""The rendered scenario driver compares an observation with the expected value the same way the host does.

``execute.validate_run`` marks an observation invalid when JUnit (the assertion inside the container) and the
host's classification (``outcomes.satisfies``, the lossless typed comparison) disagree. A comparison by type name
and JSON value alone says -0.0 equals 0.0 and True equals 1 under a declared type name, so valid observations were
thrown away. Recorded plans keep the rendering they were approved with, byte for byte.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from regression_replay.investigate import templates
from regression_replay.investigate.execute import validate_run
from regression_replay.investigate.models import ExecutionRun, Expectation, ExperimentSpec
from regression_replay.investigate.outcomes import satisfies

ROOT = Path(__file__).resolve().parents[1]


def header(tmp_path: Path) -> dict:
    """The helper functions of the current rendering, loaded the way pytest loads the rendered file."""
    ns: dict = {}
    exec(compile(templates.render([], "pkg"), "test_rr_scenarios.py", "exec"), ns)  # noqa: S102 - test-only
    ns["OBSERVATIONS"] = tmp_path / "observations"
    return ns


def host_reads(observation: dict) -> dict:
    """What the host reads back from the observation file the driver writes."""
    return json.loads(json.dumps({"experiment_id": "e", "spec_digest": "d", **observation}, sort_keys=True, default=repr))


CASES = [
    (-0.0, {"kind": "equals", "value": 0.0}),
    (0.0, {"kind": "equals", "value": -0.0}),
    (0.0, {"kind": "equals", "value": 0.0}),
    (-0.0, {"kind": "equals", "value": 0, "type_name": "float"}),
    (0.0, {"kind": "equals", "value": 0, "type_name": "float"}),
    (True, {"kind": "equals", "value": 1, "type_name": "bool"}),
    (1, {"kind": "equals", "value": True, "type_name": "int"}),
    (1.0, {"kind": "equals", "value": True, "type_name": "float"}),
    (True, {"kind": "equals", "value": 1}),
    (1, {"kind": "equals", "value": True}),
    (1.0, {"kind": "equals", "value": 1, "type_name": "float"}),
    (1, {"kind": "equals", "value": 1.0}),
    (b"x", {"kind": "equals", "value": "x", "type_name": "bytes"}),
    ("x", {"kind": "equals", "value": "x"}),
    ("x", {"kind": "equals", "value": "x", "type_name": "bytes"}),
    (None, {"kind": "equals", "value": None}),
    ("None", {"kind": "equals", "value": None}),
    (False, {"kind": "equals", "value": "False", "type_name": "str"}),
    ("False", {"kind": "equals", "value": False}),
    (float("nan"), {"kind": "equals", "value": None, "type_name": "float"}),
    ([True], {"kind": "equals", "value": None, "type_name": "list"}),
    ({1: "a"}, {"kind": "equals", "value": None, "type_name": "dict"}),
    (2.5, {"kind": "equals", "value": 2.5}),
    (7, {"kind": "equals", "value": 7}),
    ("", {"kind": "equals", "value": ""}),
]


@pytest.mark.parametrize("value, expectation", CASES)
def test_the_container_comparison_agrees_with_the_host(tmp_path, value, expectation):
    ns = header(tmp_path)
    observation = {"phase": "invoke", **ns["_describe"](value)}
    e = Expectation(**expectation)
    rendered = json.loads(e.model_dump_json())  # what render() writes into the assertion
    assert ns["_satisfies"](observation, rendered) == satisfies(host_reads(observation), e), (value, expectation)


CORPUS = [b"a", "a", "", None, False, True, 0, 1, -1, 10**30, 0.0, -0.0, 1.5, float("inf"), float("-inf"), float("nan"),
          [], (), {}, set(), frozenset(), {1, 2}, [0, True], (0,), {"a": 1}, {1: "a"}, {1: "a", "b": 2}, 1j, Ellipsis,
          "None", "nan", "0x7f00deadbeef", object(), type, ValueError("x"), "x" * 100001, [[1, [2]], {"k": (1,)}]]


@pytest.mark.parametrize("i", range(len(CORPUS)))
def test_the_driver_copies_match_the_host_encoding(tmp_path, i):
    """The driver's _typed_value and _literal_key are copies of decision.typed_value and decision.literal_key."""
    from regression_replay.investigate import decision
    ns = header(tmp_path)
    value = CORPUS[i]
    observation = host_reads({"phase": "invoke", **ns["_describe"](value)})
    assert ns["_typed_value"](observation) == decision.typed_value(observation)
    for literal in (value, None):
        for type_name in (None, "float", "int", "bool", "str", "bytes", "tuple", "NoneType", "dict", "Thing"):
            try:
                json.dumps(literal)
            except (TypeError, ValueError):
                continue
            assert ns["_literal_key"](literal, type_name) == decision.literal_key(literal, type_name), (literal, type_name)


@pytest.mark.parametrize("observation, expectation", [
    ({"exception": "ValueError"}, {"kind": "raises", "exception": "ValueError"}),
    ({"exception": "ValueError"}, {"kind": "raises", "exception": "TypeError"}),
    ({"exception": None, "returned": "1", "returned_type": "int", "returned_json": 1}, {"kind": "no_exception"}),
    ({"exception": "ValueError"}, {"kind": "no_exception"}),
    ({"exception": "ValueError"}, {"kind": "equals", "value": None}),
])
def test_exception_predicates_agree(tmp_path, observation, expectation):
    ns = header(tmp_path)
    e = Expectation(**expectation)
    assert ns["_satisfies"](observation, json.loads(e.model_dump_json())) == satisfies(host_reads(observation), e)


def test_a_negative_zero_observation_is_not_marked_invalid(tmp_path):
    """End to end: render, run the test function, write JUnit as pytest would, validate on the host."""
    spec = ExperimentSpec(id="e1", scenario_id="i1_s1", template="python_call",
                          params={"module": "math", "function": "copysign", "args": [{"lit": 0.0}, {"lit": -1.0}],
                                  "kwargs": {}, "clock": None},
                          expected=Expectation(kind="equals", value=0.0))
    ns: dict = {}
    exec(compile(templates.render([spec], "math"), "test_rr_scenarios.py", "exec"), ns)  # noqa: S102 - test-only
    export = tmp_path / "export"
    ns["OBSERVATIONS"] = export / "observations"
    try:
        ns["test_e1"]()
        failure = ""
    except AssertionError:
        failure = '<failure message="assertion"/>'
    (export / "junit.xml").write_text(f'<testsuite><testcase classname="t" name="test_e1" time="0.1">{failure}'
                                      '</testcase></testsuite>', encoding="utf-8", newline="\n")
    (export / "origin.json").write_text(json.dumps({"file": "/tmp/rr-site/math.py", "files": {}}), encoding="utf-8",
                                        newline="\n")
    run = ExecutionRun(version="v", sha="a" * 40, repeat=1, started_at="", finished_at="", duration_s=1, exit_code=0,
                       timed_out=False, image="i", test_file="t", test_file_sha256="x")
    checked = validate_run(run, export, [spec], {}, "", "")
    assert checked.problems == []
    assert checked.observations[0].classification == "other", checked.observations[0].note


# ------------------------------------------------------------------------------------------------ renderings
OLDER_SPEC_MODEL = {"humanize-479/after_merge-run1"}


def recorded_plans():
    for plan_path in sorted((ROOT / "evidence" / "v2").glob("*/*/plan.json")):
        if (plan_path.parent / "test_rr_scenarios.py").exists():
            yield pytest.param(plan_path, id=str(plan_path.parent.relative_to(ROOT / "evidence" / "v2")))


@pytest.mark.parametrize("plan_path", list(recorded_plans()))
def test_recorded_test_files_regenerate_byte_identically(plan_path):
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    recorded = (plan_path.parent / "test_rr_scenarios.py").read_bytes()
    assert hashlib.sha256(recorded).hexdigest() == plan["test_file_sha256"]
    specs = [ExperimentSpec.model_validate(e) for e in plan["experiments"]]
    if not all(s.fingerprint() in recorded.decode("utf-8") for s in specs):
        # Only this recording predates the current ExperimentSpec model (7 of its 13 spec digests differ, already at
        # 8873a48); any other recording whose digests drift is a failure, not a skip.
        assert plan_path.parent.relative_to(ROOT / "evidence" / "v2").as_posix() in OLDER_SPEC_MODEL, plan_path
        pytest.skip("the recorded file carries spec digests from an older ExperimentSpec model (not a rendering change)")
    source = templates.render_recorded(specs, plan.get("package"), plan["test_file_sha256"])
    assert source.encode("utf-8") == recorded


def test_new_renderings_are_marked_and_old_ones_read_as_the_first():
    spec = ExperimentSpec(id="e1", scenario_id="i1_s1", template="python_call",
                          params={"module": "pkg", "function": "f", "args": [], "kwargs": {}, "clock": None},
                          expected=Expectation(kind="equals", value=1))
    current = templates.render([spec], "pkg")
    assert templates.rendering_of(current) == templates.RENDERING > 1
    first = templates.render([spec], "pkg", rendering=1)
    assert templates.rendering_of(first) == 1 and first != current


def test_the_first_rendering_refuses_parameters_it_cannot_express():
    spec = ExperimentSpec(id="e1", scenario_id="i1_s1", template="click_option",
                          params={"decls": ["--name"], "kwargs": {}, "argv": ["--name"], "prog_name": "hello"})
    with pytest.raises(templates.TemplateError):
        templates.render([spec], "click", rendering=1)
    assert "prog_name='hello'" in templates.render([spec], "click")
