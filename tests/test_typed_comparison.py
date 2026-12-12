"""Typed comparison of recorded values: distinct values never collapse into one missing JSON value.

The rendered test records ``returned`` (repr), ``returned_type`` and ``returned_json`` (None whenever ``json.dumps``
fails). Comparing only the type name and ``returned_json`` made every bytes value, set or unsupported object equal to
every other value of its type, and made NaN unequal to itself.
"""
from __future__ import annotations

import math

import pytest

from regression_replay.investigate.models import Expectation, ExperimentSpec, Observation
from regression_replay.investigate import outcomes as O
from regression_replay.investigate.outcomes import classify, measured, same_behaviour, satisfies


def typed_value(r):
    return O.typed_value(r)


def raw(value=None, *, returned=None, returned_type=None, returned_json=None, exception=None):
    """What the rendered test records for one returned value."""
    if returned is None:
        import json
        try:
            json.dumps(value)
            returned_json = value
        except (TypeError, ValueError):
            returned_json = None
        returned, returned_type = repr(value), type(value).__name__
    return {"returned": returned, "returned_type": returned_type, "returned_json": returned_json, "exception": exception}


def obs(r: dict) -> Observation:
    return Observation(experiment_id="e", spec_digest="d", classification="other", **r)


def same(a: dict, b: dict) -> bool:
    ma, mb = measured(obs(a)), measured(obs(b))
    return ma is not None and mb is not None and same_behaviour(ma, mb)


DISTINCT = [b"a", b"b", "a", "b", "", None, False, True, 0, 1, 0.0, -0.0, [], (), {}, set(), {1}, frozenset(), [0], (0,),
            {"a": 1}, {"a": 2}, float("inf"), float("-inf"), float("nan"), "None", "null", "False", "0", "nan"]


@pytest.mark.parametrize("i", range(len(DISTINCT)))
def test_distinct_values_never_compare_equal(i):
    a = DISTINCT[i]
    for j, b in enumerate(DISTINCT):
        if i == j:
            continue
        assert not same(raw(a), raw(b)), (a, b)


@pytest.mark.parametrize("value", [b"a", None, False, 0, [], (), {}, set(), {1, 2}, float("nan"), float("inf"), "x", (1, "a")])
def test_a_value_compares_equal_to_itself(value):
    assert same(raw(value), raw(value)), value
    assert typed_value(raw(value)) is not None


def test_nan_is_recognised_as_the_same_behaviour():
    a, b = raw(float("nan")), raw(float("nan"))
    assert math.isnan(a["returned_json"])
    assert same(a, b)
    assert not same(a, raw(float("inf")))


def test_unsupported_objects_abstain_instead_of_matching():
    a = raw(returned="<Thing object at 0x10a2b3c4d>", returned_type="Thing")
    b = raw(returned="<Thing object at 0x10a2b9999>", returned_type="Thing")
    assert typed_value(a) is None and measured(obs(a)) is None
    assert not same(a, b) and not same(a, a)
    assert not satisfies(a, Expectation(kind="equals", value=None, type_name="Thing"))


def test_missing_value_is_not_python_none():
    missing = {"returned": None, "returned_type": None, "returned_json": None, "exception": None}
    assert typed_value(missing) is None
    assert not satisfies(missing, Expectation(kind="equals", value=None))
    assert satisfies(raw(None), Expectation(kind="equals", value=None))
    assert satisfies(raw(None), Expectation(kind="equals", value=None, type_name="NoneType"))


def test_literal_expectations_keep_their_types():
    assert satisfies(raw("False"), Expectation(kind="equals", value="False"))
    assert not satisfies(raw(False), Expectation(kind="equals", value="False"))
    assert not satisfies(raw(0), Expectation(kind="equals", value=False))
    assert not satisfies(raw(b"x"), Expectation(kind="equals", value=None, type_name="bytes"))
    assert satisfies(raw((1, 2)), Expectation(kind="equals", value=[1, 2], type_name="tuple"))
    assert not satisfies(raw([1, 2]), Expectation(kind="equals", value=[1, 2], type_name="tuple"))


def test_classification_of_bytes_uses_the_value_not_only_the_type():
    spec = ExperimentSpec(id="e", scenario_id="e", template="python_call", params={},
                          symptom=Expectation(kind="equals", value=None, type_name="bytes"),
                          expected=Expectation(kind="raises", exception="ValueError"))
    assert classify(raw(b"anything"), spec).classification == "other"


def test_stable_reprs_without_addresses_compare_by_repr():
    a = raw(returned="datetime.date(2020, 1, 2)", returned_type="date")
    b = raw(returned="datetime.date(2020, 1, 3)", returned_type="date")
    assert typed_value(a) is not None and same(a, a) and not same(a, b)
