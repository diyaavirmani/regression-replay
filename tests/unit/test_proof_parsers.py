"""The parse layer on its own: typed values, the pytest and JUnit analysers, the v2 assertion evidence builder, and the
coverage they give up by abstaining (synthetic source snippets, no execution)."""
from __future__ import annotations

import datetime as dt
import math
import textwrap

import pytest

from regression_replay import assertion as v2
from regression_replay.java_assertion import JavaTest, tokens
from regression_replay.models import TestOutcome
from regression_replay.python_assertion import PythonTest, read_failure
from regression_replay.values import Unresolved, java_text_block, java_value, json_contains, parse_json_pattern, python_value, same


# ------------------------------------------------------------------------------------------ typed values
@pytest.mark.parametrize("a,b", [(0, False), ("", None), (1, 1.0), ("ab", "a b"), ("1000", 1000), ([1], (1,))])
def test_typed_equality_keeps_types_and_whitespace(a, b):
    assert not same(a, b)


def test_typed_equality_accepts_equal_values_and_nan():
    assert same("iced tea", "iced tea") and same(math.nan, math.nan) and same({"a": [1, None]}, {"a": [1, None]})


def test_python_literals_and_deterministic_constructors():
    assert python_value('"a\\tb"') == "a\tb" and python_value("-0.5") == -0.5 and python_value("None") is None
    assert python_value("datetime(9999, 12, 31)") == dt.datetime(9999, 12, 31)
    assert python_value("dt.timedelta(days=-800_000)", modules={"dt": "datetime"}) == dt.timedelta(days=-800000)
    assert math.isinf(python_value('float("inf")')) and python_value("4.0 / 3.0") == 4.0 / 3.0
    for unresolved in ("open('x')", "NOW + 1", "f'{x}'", "math.sqrt(2)", "..."):
        with pytest.raises(Unresolved):
            python_value(unresolved)


def test_java_literals_escapes_and_text_blocks():
    assert java_value('"{\\"$date\\": null}"') == '{"$date": null}'
    assert java_value("'x'") == "x" and java_value("null") is None and java_value("1_000L") == 1000
    assert java_value("2.5d") == 2.5 and java_value('"tab\\there"') == "tab\there"
    block = '"""\n        {"$date": null}\n        line two\\s\n        """'
    assert java_text_block(block) == '{"$date": null}\nline two \n'


def test_json_containment_is_structural_and_typed():
    record = '{"_id": 2, "o": {"$oid": "64b7f0a1c2d3e4f5a6b7c8d9", "x": null}}'
    import json
    data = json.loads(record)
    assert json_contains(data, parse_json_pattern('{"$oid": ..., "x": null}'))
    assert not json_contains(data, parse_json_pattern('{"$oid": ..., "x": "null"}'))
    assert not json_contains(data, parse_json_pattern('{"$date": null}'))


# ------------------------------------------------------------------------------------------ pytest analyser
SOURCE = textwrap.dedent('''\
    import datetime as dt
    import pytest
    from cafe import drink

    LIMIT = 3


    @pytest.fixture
    def wanted():
        return "fresh"


    @pytest.mark.parametrize("flavour, expected", [
        ("mint", "fresh"),
        pytest.param("a b", "x", id="spaced"),
        (dt.datetime(9999, 12, 31), "far"),
        (2.5, "half"),
    ])
    def test_cases(flavour, expected):
        assert (
            drink(flavour)
            == expected
        ), "lemon tea"


    def test_shapes(wanted):
        name = "mint tea"
        again = "x"
        again = "y"
        assert drink(name) == wanted
        assert "fresh" == drink("swapped")
        assert drink("mint") != "iced tea"
        assert drink("mint") in ["fresh", "warm"]
        assert isinstance(drink("t"), str)
        assert drink("a") == drink("b")
        assert ready() or drink("lazy") == "x"
        assert drink(again) == "y"
        assert drink(LIMIT) == "three"
        with pytest.raises(ValueError):
            drink("boom")
        if LIMIT:
            assert drink("branch") == "z"
        return
        assert drink("after") == "never"
    ''')


def _inv(test, call):
    return next((c, i) for c in test.checks for i in c.invocations if i.text == call)


@pytest.mark.parametrize("instance,value", [("mint-fresh", "mint"), ("spaced", "a b"),
                                            ("flavour2-far", dt.datetime(9999, 12, 31)), ("2.5-half", 2.5)])
def test_parametrize_ids_bind_the_selected_case(instance, value):
    t = PythonTest(SOURCE, f"test_cases[{instance}]")
    assert not t.problems and same(t.params["flavour"], value)
    check, inv = _inv(t, "drink(flavour)")
    assert check.line == 20 and check.end_line == 23 and check.message == '"lemon tea"'  # multiline; message apart
    facts, _ = t.entailed(check, inv)
    assert [f.kind for f in facts] == ["returned", "equals"]


def test_unknown_parameter_instance_abstains():
    assert PythonTest(SOURCE, "test_cases[nope]").problems


def test_shapes_bind_locals_fixtures_constants_and_entail_only_what_they_check():
    t = PythonTest(SOURCE, "test_shapes")
    assert t.params["wanted"] == "fresh" and "fixture wanted" in t.origins["wanted"]

    def facts(call):
        check, inv = _inv(t, call)
        return [(f.kind, f.value) for f in t.entailed(check, inv)[0]]
    assert facts("drink(name)") == [("returned", None), ("equals", "fresh")]
    assert _inv(t, "drink(name)")[1].args[0].value == "mint tea"
    assert facts('drink("swapped")') == [("returned", None), ("equals", "fresh")]
    assert ("not_equals", "iced tea") in facts('drink("mint")')
    assert facts('drink("t")')[-1] == ("is_instance", "str")
    assert facts('drink("a")') == [("returned", None)]  # compared with another call
    assert facts('drink("lazy")') == []  # short-circuit: not always evaluated
    assert not _inv(t, "drink(again)")[1].args[0].resolved  # assigned twice
    assert _inv(t, "drink(LIMIT)")[1].args[0].value == 3
    assert facts('drink("boom")') == [("raises", "ValueError")]
    assert facts('drink("branch")') == []  # inside an if block
    assert facts('drink("after")') == []  # after a return


PYTEST_NE = ("def test_ne():\n>       assert drink(\"mint\") != \"warm\"\nE       AssertionError: assert 'warm' != 'warm'\n"
             "E        +  where 'warm' = drink('mint')\n\ntest_d.py:6: AssertionError")
PYTEST_RAISE = ("def test_raise():\n>       assert boom(3) == 1\n               ^^^^^^^\n\ntest_d.py:28: \n"
                "_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _\n\nx = 3\n\n    def boom(x):\n>       raise ValueError(\"bad\")\n"
                "E       ValueError: bad\n\ncafe/__init__.py:12: ValueError")
PYTEST_TRUNCATED = ("def test_long():\n>       assert drink(\"x\") == \"y\"\nE       AssertionError: assert 'aaaa...aaaa' == 'y'\n"
                    "\ntest_d.py:3: AssertionError")


def test_pytest_report_observations():
    ne = read_failure(PYTEST_NE, "", "AssertionError", "test_d.py", "test_d.py:6")
    assert ne.kind == "assertion" and ne.operands == ["'warm'", "'warm'"] and ne.ops == ["NotEq"]
    assert ne.where[0].callable == "drink" and ne.where[0].args == ["mint"] and ne.where[0].value == "warm"
    raised = read_failure(PYTEST_RAISE, "", "ValueError", "test_d.py", "test_d.py:28")
    assert raised.kind == "exception" and raised.callee == ("boom", "cafe/__init__.py:12") and raised.caret == "boom(3)"
    truncated = read_failure(PYTEST_TRUNCATED, "", "AssertionError", "test_d.py", "test_d.py:3")
    from regression_replay.python_assertion import _value
    with pytest.raises(Unresolved):
        _value(truncated.operands[0])


HELD = textwrap.dedent('''\
    def test_held():
        got = drink("mint tea")
        twice = drink("a")
        twice = drink("b")
        moved = drink("m")
        moved.append(1)
        later = drink("l")
        other = brew("x")
        if other:
            inner = drink("i")
        assert got == "fresh"
        assert twice == "x"
        assert moved == ["x"]
        assert later == ["y"]
        assert later == "y"
        assert inner == "z"
        if other:
            assert got == "fresh"
    ''')


def test_a_held_result_stands_for_its_call_only_when_provable():
    t = PythonTest(HELD, "test_held")
    checks = {}
    for c in t.checks:
        checks.setdefault(c.text, c)  # the top-level check comes first

    def held(text):
        c = checks[text]
        return [(i.text, i.via, [(f.kind, f.value) for f in t.entailed(c, i)[0]], t.entailed(c, i)[1])
                for i in c.invocations if i.via]
    [(call, via, facts, _)] = held('assert got == "fresh"')
    assert call == 'drink("mint tea")' and via == ('local variable got, assigned once at line 2 from drink("mint tea"); '
                                                  "other calls run in between (line 3, 4, 5, 6, 7, 8, 9)")
    assert facts == [("returned", None), ("equals", "fresh")]  # a str cannot be changed by those calls
    [(_, via, facts, why)] = held('assert later == ["y"]')  # brew(...) ran in between: a list could have changed
    assert "other calls run in between (line 8, 9)" in via and facts == [("returned", None)] and "list" in why
    assert held('assert later == "y"')[0][2] == [("returned", None), ("equals", "y")]  # a str could not
    for text, why in [('assert twice == "x"', "assigned 2 times"), ('assert moved == ["x"]', "used at line 6"),
                      ('assert inner == "z"', "inside an if block at line 9"), ]:
        assert not held(text) and why in checks[text].unproven[0][2], checks[text].unproven
    nested = [c for c in t.checks if c.text == 'assert got == "fresh"' and c.line == 18][0]
    assert not [i for i in nested.invocations if i.via] and "read inside an if block" in nested.unproven[0][2]


# ------------------------------------------------------------------------------------------ JUnit analyser
JAVA = textwrap.dedent('''\
    class ParserTest {
        @Test
        void described() {
            assertThrows(IllegalArgumentException.class, () -> load(other), "rejects {\\"$date\\": null}");
        }

        @Test
        void escaped() {
            var e = assertThrows(IllegalArgumentException.class, () -> load("{\\"$date\\": null}"));
        }

        @Test
        void textBlock() {
            assertThrows(IllegalArgumentException.class, () -> load("""
                {"$date": null}
                """));
        }

        @Test
        void local() {
            String json = "{\\"v\\": {\\"$date\\": null}}";
            assertThrows(IllegalArgumentException.class, () -> load(json));
        }

        @Test
        void nested() {
            assertThrows(IllegalArgumentException.class, () -> { load(wrap("{\\"x\\": 1}")); });
        }

        @Test
        void looped() {
            for (var wrapper : List.of("$date", "$oid")) {
                assertThrows(IllegalArgumentException.class, () -> load("{\\"" + wrapper + "\\": null}"), wrapper);
            }
        }

        @ParameterizedTest
        @ValueSource(strings = {"{\\"$date\\": null}", "{\\"$oid\\": null}"})
        void provided(String json) {
            assertThrows(IllegalArgumentException.class, () -> load(json));
        }

        @ParameterizedTest
        @MethodSource("inputs")
        void fromMethod(String json) {
            assertThrows(IllegalArgumentException.class, () -> load(json));
        }

        @Test
        void equalsCheck() {
            assertEquals("fresh", drink("mint tea"), "lemon tea");
        }
    }
    ''')


def _java(name, bindings=None):
    t = JavaTest(JAVA, name)
    assert not t.problems, t.problems
    a = t.assertions[0]
    loop = {a.loop_var: a.loop_values[0]} if a.loop_var and bindings is None else (bindings or {})
    return t, a, t.invocations(a, loop)


def test_java_description_is_kept_apart_from_the_executable():
    _, a, invs = _java("described")
    assert a.exception == "IllegalArgumentException" and a.description[0].value == 'rejects {"$date": null}'
    assert [i.callable for i in invs] == ["load"] and not invs[0].args[0].resolved  # `other` is unknown


@pytest.mark.parametrize("name,value", [("escaped", '{"$date": null}'), ("textBlock", '{"$date": null}\n'),
                                        ("local", '{"v": {"$date": null}}')])
def test_java_argument_forms_resolve(name, value):
    _, _, invs = _java(name)
    assert invs[0].callable == "load" and invs[0].args[0].resolved and invs[0].args[0].value == value


def test_java_nested_calls_are_listed_separately():
    _, _, invs = _java("nested")
    assert [i.callable for i in invs] == ["load", "wrap"] and invs[1].args[0].value == '{"x": 1}'
    assert not invs[0].args[0].resolved  # load receives wrap(...)'s result, which is not evaluated


def test_java_loop_variables_and_message_bindings():
    t, a, invs = _java("looped", {"wrapper": "$oid"})
    assert a.loop_var == "wrapper" and a.loop_values == ["$date", "$oid"] and a.reached
    assert invs[0].args[0].value == '{"$oid": null}'


def test_java_data_providers():
    t = JavaTest(JAVA, "provided(String)[2]")
    assert t.env["json"] == '{"$oid": null}'
    assert t.invocations(t.assertions[0], {})[0].args[0].value == '{"$oid": null}'
    m = JavaTest(JAVA, "fromMethod(String)[1]")
    assert not m.invocations(m.assertions[0], {})[0].args[0].resolved and "MethodSource" in m.unresolved["json"]


def test_java_assert_equals_roles():
    _, a, invs = _java("equalsCheck")
    assert a.expected[0].value == "fresh" and a.description[0].value == "lemon tea"
    assert [(i.callable, i.args[0].value) for i in invs] == [("drink", "mint tea")]


def test_java_tokenizer_handles_comments_and_rejects_unterminated_literals():
    assert [t.text for t in tokens('a(/* "x" */ "y") // z')] == ["a", "(", '"y"', ")"]
    with pytest.raises(Unresolved):
        tokens('load("open)\n')


# ------------------------------------------------------------------------------------------ coverage given up
PY_FORMS = ["drink(name)", 'drink("swapped")', 'drink("mint")', 'drink("t")', 'drink("a")', 'drink("lazy")',
            "drink(again)", "drink(LIMIT)", 'drink("boom")', 'drink("branch")', 'drink("after")']
JAVA_FORMS = ["described", "escaped", "textBlock", "local", "nested", "looped", "provided(String)[1]",
              "fromMethod(String)[1]", "equalsCheck"]


def test_coverage_given_up_by_abstaining_is_measured():
    """How many parser fixture forms resolve to a typed argument and an entailment, and how many abstain."""
    t = PythonTest(SOURCE, "test_shapes")
    py = {call: bool(_inv(t, call)[1].args[0].resolved
                     and any(f.kind != "returned" for f in t.entailed(*_inv(t, call))[0])) for call in PY_FORMS}
    java = {}
    for name in JAVA_FORMS:
        jt = JavaTest(JAVA, name)
        a = jt.assertions[0]
        invs = jt.invocations(a, {a.loop_var: a.loop_values[0]} if a.loop_var else {})
        java[name] = bool(invs and invs[0].args and invs[0].args[0].resolved and a.reached)
    assert sum(py.values()) == 6 and len(py) == 11, py
    assert [c for c, ok in py.items() if not ok] == ['drink("a")', 'drink("lazy")', "drink(again)", 'drink("branch")',
                                                     'drink("after")']  # other call, short-circuit, reassigned, if, return
    assert sum(java.values()) == 6 and len(java) == 9, java
    assert [n for n, ok in java.items() if not ok] == ["described", "nested", "fromMethod(String)[1]"]  # unknown name,
    # a helper's result passed on, and @MethodSource (not read)
    assert py["drink(name)"] and java["textBlock"] and java["looped"]  # strict positives: refusing all fails here


# ------------------------------------------------------------------------------------------ v2 evidence builder
def test_v2_assertion_evidence_reads_the_whole_statement_and_recorded_values():
    """assertion.py is frozen with rules v2; these pin its behaviour, including the limits rules v3 replace."""
    java = 'class T {\n  void t() {\n    var e = assertThrows(X.class,\n      () -> load("{\\"" + w + "\\": null}"),\n      w);\n  }\n}\n'
    assert v2.statement_at(java, 3, "java").endswith("w);")
    outcome = TestOutcome(classname="T", name="t", status="failed", failure_type="org.opentest4j.AssertionFailedError",
                          failure_message="$date ==> Expected X to be thrown, but nothing was thrown.",
                          failure_location="T.java:3")
    ev = v2.assertion_evidence(outcome, java)
    assert ev.bindings == {"w": "$date"} and ev.inputs == ['{"$date": null}'] and not ev.unresolved
    local = 'class T {\n  void t() {\n    String json = "{}";\n    assertThrows(X.class, () -> load(json));\n  }\n}\n'
    assert v2.assertion_evidence(outcome.model_copy(update={"failure_location": "T.java:4"}), local).inputs == []
    assert v2._literal('"""\n  x\n  """', 0, "java", "")[0] is None  # v2 never read text blocks
    py = TestOutcome(classname="t", name="test_x[a b]", status="failed", trace_excerpt="flavour = 'a b'\n\n>  assert x")
    assert v2.recorded_bindings(py, None, "python") == {"flavour": "'a b'"} and v2.parameter_of(py) == "a b"
