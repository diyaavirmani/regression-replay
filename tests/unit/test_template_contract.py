"""The contract every rendered experiment template must meet (see docs/reproduce.md, "Add a template").

Templates are a closed set: ``ExperimentSpec.template`` lists them, ``templates.validate`` checks each one's typed
fields, and ``templates.render`` turns approved specs into one test-only file. Adding a template means adding it to
``CASES`` below with a valid example and the inputs it must refuse; the first test fails until that is done. Every
rendered template must then:

- refuse unknown fields and anything outside its typed fields (no free text reaches the rendered code as code);
- keep hostile literal text as data: the rendered test has the same syntax tree as a benign one, constants aside;
- render deterministically, compile, define exactly ``test_<id>``, and record the approved spec's fingerprint;
- never change what an existing rendering produces. Recorded plans are re-rendered byte for byte to check their
  approved test file hash, so a changed output needs a new rendering number with the old one kept.
"""
from __future__ import annotations

import ast
from typing import get_args

import pytest
from pydantic import ValidationError

from regression_replay.investigate import templates
from regression_replay.investigate.models import Expectation, ExperimentSpec
from regression_replay.models import digest

RENDERED = set(get_args(ExperimentSpec.model_fields["template"].annotation)) - {"existing_test"}
HOSTILE = "'); __import__('os').system('id') #"

CASES = {
    "click_option": {
        "package": "click",
        "valid": {"decls": ["--name"], "kwargs": {"default": "x"}, "argv": ["--name", "value"]},
        "hostile_literal": {"decls": ["--name"], "kwargs": {"default": "x"}, "argv": ["--name", HOSTILE]},
        "refused": [
            {"decls": ["--name"], "argv": [], "code": "import os"},                        # unknown field
            {"decls": ["--x); import os; ("], "argv": []},                                  # declaration is not a name
            {"decls": ["--name"], "kwargs": {"callback": "os.system"}, "argv": []},         # keyword outside the list
            {"decls": ["--name"], "kwargs": {"type": "os.system"}, "argv": []},             # type outside the list
            {"decls": ["--name"], "kwargs": {"default": {"__class__": 1}}, "argv": []},     # not a JSON literal
            {"decls": ["--name"], "argv": ["line\nbreak"]},                                 # control character
            {"decls": ["--name"], "argv": [], "prog_name": "x; rm -rf /"},                  # not a program name
            {"decls": ["--name"], "argv": [], "echo": {"prefix": "a", "suffix": "b", "x": "c"}},
        ],
    },
    "python_call": {
        "package": "pkg",
        "valid": {"module": "pkg", "function": "f", "args": [{"lit": "x"}], "kwargs": {}, "clock": None},
        "hostile_literal": {"module": "pkg", "function": "f", "args": [{"lit": HOSTILE}], "kwargs": {}, "clock": None},
        "refused": [
            {"module": "os", "function": "system", "args": [{"lit": "id"}]},             # outside the package
            {"module": "pkg", "function": "__import__"},                                   # not a public function
            {"module": "pkg._private", "function": "f"},                                   # private module
            {"module": "pkg", "function": "f", "args": [{"code": "1+1"}]},                 # untyped value
            {"module": "pkg", "function": "f", "kwargs": {"a b": {"lit": 1}}},             # keyword not an identifier
            {"module": "pkg", "function": "f", "args": [{"float": "1e999"}]},              # float outside the allowed set
            {"module": "pkg", "function": "f", "clock": "now"},                            # clock not a timestamp
            {"module": "pkg", "function": "f", "eval": "1"},                               # unknown field
        ],
    },
}

# sha256 of the rendered file for the valid example of each template, per rendering. If one of these changes, an
# existing rendering changed: restore it and add the new output as a new rendering (templates.RENDERINGS) instead.
GOLDEN = {
    ("click_option", 1): "789f1c4e547871e9102db30cc27401438e2ce829b2b286e53af7ff2a0996d964",
    ("click_option", 2): "9c9cded0603341bbb88af80743f6b7c4f5b61ce60e4711f8ee2c6c418c18c7b9",
    ("python_call", 1): "64d096bd89c9196b2f7aa4315b6f6ceef6cadac5f9653b877f9851a9fbb41471",
    ("python_call", 2): "458260fefa811d40917b5913331f03a4c66b34cd4ff3884c99c759be68957d8d",
}


def _spec(name: str, params: dict, sid: str = "e1") -> ExperimentSpec:
    return ExperimentSpec(id=sid, scenario_id="i1_s1", template=name, params=params,
                          expected=Expectation(kind="equals", value="x"))


def _shape(source: str, test: str) -> str:
    """The test function's syntax tree with every constant blanked: what the code does, not the data it uses."""
    fn = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == test)
    for node in ast.walk(fn):
        if isinstance(node, ast.Constant):
            node.value = None
    return ast.dump(fn)


def test_every_rendered_template_has_contract_cases():
    assert set(CASES) == RENDERED, "add the new template to CASES (and to docs/reproduce.md) before rendering it"


@pytest.mark.parametrize("name", sorted(CASES))
def test_a_template_renders_one_compilable_deterministic_test_bound_to_the_approved_spec(name):
    case = CASES[name]
    spec = _spec(name, case["valid"])
    source = templates.render([spec], case["package"])
    assert source == templates.render([spec], case["package"])
    compile(source, "test_rr_scenarios.py", "exec")
    tests = [n.name for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    assert tests == ["test_e1"]
    assert spec.fingerprint() in source
    assert templates.rendering_of(source) == templates.RENDERING


@pytest.mark.parametrize("name, params", [(n, p) for n in sorted(CASES) for p in CASES[n]["refused"]])
def test_a_template_refuses_anything_outside_its_typed_fields(name, params):
    with pytest.raises(templates.TemplateError):
        templates.validate(_spec(name, params), CASES[name]["package"])


@pytest.mark.parametrize("name", sorted(CASES))
def test_hostile_text_in_a_literal_stays_data(name):
    case = CASES[name]
    benign = templates.render([_spec(name, case["valid"])], case["package"])
    hostile = templates.render([_spec(name, case["hostile_literal"])], case["package"])
    assert _shape(hostile, "test_e1") == _shape(benign, "test_e1")
    assert HOSTILE in {n.value for n in ast.walk(ast.parse(hostile)) if isinstance(n, ast.Constant)}
    imports = lambda src: sorted(ast.dump(n) for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.Import, ast.ImportFrom)))  # noqa: E731
    assert imports(hostile) == imports(benign)


def test_unknown_template_names_are_refused():
    with pytest.raises(ValidationError):
        ExperimentSpec(id="e1", scenario_id="i1_s1", template="shell", params={"cmd": "id"})
    forged = ExperimentSpec.model_construct(id="e1", scenario_id="i1_s1", template="shell", params={}, symptom=None,
                                            expected=None)
    with pytest.raises(templates.TemplateError, match="not a rendered template"):
        templates.validate(forged, "pkg")
    with pytest.raises(templates.TemplateError, match="unknown rendering"):
        templates.render([], "pkg", rendering=max(templates.RENDERINGS) + 1)


@pytest.mark.parametrize("name, rendering", sorted(GOLDEN))
def test_existing_renderings_never_change(name, rendering):
    case = CASES[name]
    source = templates.render([_spec(name, case["valid"])], case["package"], rendering=rendering)
    assert digest(source) == GOLDEN[(name, rendering)], (
        f"rendering {rendering} of {name} changed; recorded plans would no longer reproduce their approved test file. "
        "Keep the old output and add a new rendering number instead.")
