"""The typed proof chain behind a rules v3 verdict.

For a positive verdict four steps must hold at the same invocation of the same parameter instance:

  input         the asserted call is the reported callable, with the reported argument (position or keyword) and
                typed value, resolved from the approved test source and the values the report recorded;
  failure       on the baseline, that call shows the reported symptom at the failing statement (an exception raised
                by that call, an observed wrong value, or a failed exact check on it), not a setup, collection or
                framework error and not another assertion;
  outcome       on the candidate, an actual observation of that call, or an executed assertion on it that logically
                entails the claim's predicate (``== "fresh"`` entails "returns fresh"; ``!= "iced tea"`` does not);
  completeness  approved revisions, test identity, source and environment match, and every repeat agrees.

Each step records the evidence it used, the observed value, the comparison and the reason. Actual arguments,
expected operands, observed outputs, exception details, parameter bindings, assertion messages and comments are kept
apart: a value that appears only in a message, a test or parameter name, an expected operand, an adjacent call or an
unrelated binding never establishes the input. The claim's prose is never copied into what is proved.
"""
from __future__ import annotations

import ast
import json
from dataclasses import asdict, dataclass, field
from typing import Any

from . import java_assertion as java
from .models import ArgumentCondition, Claim, InputCondition, OutcomePredicate, ProofSpec, SideRun, TestOutcome
from .python_assertion import Check, Fact, Invocation, PythonTest, read_failure
from .values import Unresolved, json_contains, literal_value, parse_json_pattern, python_value, same, show

ESTABLISHED, CONTRADICTED, UNDETERMINED = "established", "contradicted", "undetermined"


@dataclass
class Step:
    step: str  # input | failure | outcome | completeness
    status: str  # established | contradicted | undetermined
    evidence: str
    reason: str
    observed: str | None = None
    expected: str | None = None
    comparison: str = ""
    missing: str = ""
    next_action: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Result:
    """What one run shows about the reported invocation."""

    kind: str  # returned | raised | completed (returned, value unknown) | none
    value: Any = None
    exception: str | None = None
    facts: list[Fact] = field(default_factory=list)
    evidence: str = ""

    def describe(self) -> str:
        if self.kind == "returned":
            return f"returned {show(self.value)}"
        if self.kind == "raised":
            return f"raised {self.exception}"
        if self.kind == "completed":
            shown = "; ".join(_fact_text(f) for f in self.facts if f.kind != "returned")
            return "returned" + (f" ({shown})" if shown else " (value not recorded)")
        if self.kind == "missing":
            return f"completed without raising {self.exception} (the expected-exception check saw none)"
        return "nothing observed"


@dataclass
class RunProof:
    label: str
    side: str
    status: str
    input: Step
    result: Step
    statement: int | None = None
    observed: str | None = None

    def key(self) -> tuple:
        return (self.status, self.input.status, self.result.status, self.statement, self.observed)


def _fact_text(f: Fact) -> str:
    return {"equals": f"== {f.value!r}", "not_equals": f"!= {f.value!r}", "in": f"in {f.value!r}",
            "not_in": f"not in {f.value!r}", "is_instance": f"isinstance {f.value}",
            "raises": f"raised {f.value}", "returned": "returned"}.get(f.kind, f.kind)


# ----------------------------------------------------------------------------------------------- the claim
def spec_for(claim: Claim, language: str) -> tuple[ProofSpec | None, list[str]]:
    """The typed conditions to prove, and notes. A legacy claim (no ``proof`` table) yields typed conditions only when
    its structured fields state them: a ``triggering_input`` that is one call with literal arguments, and an
    ``exception_raised`` observable with one exception type. Otherwise the proof is missing and the verdict abstains."""
    if claim.proof is not None:
        if claim.proof.input.language != language:
            return None, [f"the claim's typed input is written for {claim.proof.input.language}, but the selected "
                          f"test is {language}"]
        return claim.proof, []
    notes, inp, expected, symptom = [], None, None, None
    text = (claim.triggering_input or "").strip()
    if language == "python" and text:
        try:
            expr = ast.parse(text, mode="eval").body
        except SyntaxError:
            expr = None
        if isinstance(expr, ast.Call) and _dotted(expr.func) and not any(isinstance(a, ast.Starred) for a in expr.args) \
                and all(k.arg for k in expr.keywords):
            try:
                args = [ArgumentCondition(position=i, value=_checked(text, a)) for i, a in enumerate(expr.args)]
                args += [ArgumentCondition(keyword=k.arg, value=_checked(text, k.value)) for k in expr.keywords]
                inp = InputCondition(callable=_dotted(expr.func), arguments=args, exact=True, quote=text)
            except Unresolved:
                inp = None
    ef = claim.expected_failure
    if ef.observable == "exception_raised" and len(ef.exception_types) == 1:
        symptom = OutcomePredicate(kind="raises", type=ef.exception_types[0])
        expected = OutcomePredicate(kind="does_not_raise", type=ef.exception_types[0])
    if inp is None:
        notes.append("the claim states no typed input: add [proof.input] with the callable, the argument position or "
                     "keyword and its typed value, quoted from the report" +
                     ("" if language == "python" else f" (legacy claims are not converted for {language} tests)"))
    if expected is None:
        notes.append(f"the claim states no typed outcome: a legacy {ef.observable} claim names no value or exception "
                     "the candidate must show; add [proof.expected] (equals, raises, does_not_raise or returns_type)")
    if notes:
        return None, notes
    return ProofSpec(input=inp, expected=expected, symptom=symptom), [
        "typed conditions derived from the claim's triggering_input and expected_failure.exception_types"]


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _checked(text: str, node: ast.AST) -> str:
    segment = ast.get_source_segment(text, node) or ast.unparse(node)
    python_value(segment)  # raises Unresolved unless the argument is a typed literal
    return segment


def describe_input(cond: InputCondition) -> str:
    parts = [f"{a.keyword + '=' if a.keyword else ''}{a.value}" + (" (as JSON inside)" if a.match == "json_contains" else "")
             for a in cond.arguments]
    return f"{cond.callable}({', '.join(parts)}{', ...' if not cond.exact else ''})"


# ----------------------------------------------------------------------------------------------- predicates
def holds(pred: OutcomePredicate, result: Result, language: str) -> bool | None:
    """Does the observed result satisfy the predicate? None when the evidence does not decide it."""
    t = (pred.type or "").rsplit(".", 1)[-1]
    if result.kind == "raised":
        if pred.kind == "raises":
            return result.exception == t
        if pred.kind == "does_not_raise":
            return result.exception != t
        return False
    if result.kind == "returned":
        if pred.kind == "equals":
            return same(result.value, literal_value(pred.value or "", language))
        if pred.kind == "returns_type":
            return type(result.value).__name__ == t
        return pred.kind == "does_not_raise"
    if result.kind == "completed":
        if pred.kind == "does_not_raise":
            return True
        if pred.kind == "raises":
            return False
        if pred.kind == "returns_type":
            return True if any(f.kind == "is_instance" and str(f.value).rsplit(".", 1)[-1] == t for f in result.facts) else None
        want = literal_value(pred.value or "", language)
        for f in result.facts:
            if f.kind == "equals":
                return same(f.value, want)
            if f.kind == "not_equals" and same(f.value, want):
                return False
            if f.kind == "in" and isinstance(f.value, (list, tuple, frozenset, set)):
                if all(same(v, want) for v in f.value):
                    return True
                if not any(same(v, want) for v in f.value):
                    return False
            if f.kind == "not_in" and isinstance(f.value, (list, tuple, frozenset, set)) and any(same(v, want) for v in f.value):
                return False
        return None
    if result.kind == "missing":  # a pytest.raises/assertThrows block around the call alone did not see the exception
        if pred.kind == "raises":
            return False if result.exception == t else None
        if pred.kind == "does_not_raise":
            return True if result.exception == t else None
        return None
    return None


def negation(pred: OutcomePredicate) -> str:
    return f"not ({pred.describe()})"


# ----------------------------------------------------------------------------------------------- input matching
def match_input(inv: Invocation, cond: InputCondition, language: str) -> tuple[bool | None, str]:
    """Do this invocation's actual arguments match the reported ones (typed, exact)? None: cannot be resolved."""
    if inv.callable != cond.name:
        return False, f"{inv.text} calls {inv.callable}, not {cond.name}"
    unknown = []
    for a in cond.arguments:
        if a.keyword is not None:
            got = inv.keywords.get(a.keyword)
            where = f"keyword {a.keyword}"
        else:
            got = inv.args[a.position] if a.position < len(inv.args) and not inv.unpacked else None
            where = f"argument {a.position}"
            if got is None and inv.keywords and not inv.unpacked:
                unknown.append(f"{where} is passed by keyword or not at all; the signature is not read")
                continue
        if got is None:
            if inv.unpacked:
                unknown.append(f"{inv.text} unpacks its arguments")
                continue
            return False, f"{inv.text} has no {where}"
        if not got.resolved:
            unknown.append(f"{where} of {inv.text} ({got.text}) is unresolved: {got.origin}")
            continue
        want = literal_value(a.value, language)
        if a.match == "json_contains":
            try:
                container = json.loads(got.value) if isinstance(got.value, str) else None
            except json.JSONDecodeError:
                container = None
            if container is None:
                return False, f"{where} of {inv.text} is not a JSON text: {show(got.value)}"
            if not json_contains(container, parse_json_pattern(want)):
                return False, f"{where} of {inv.text} is {show(got.value)}, which does not contain {want}"
            continue
        if not same(got.value, want):
            return False, f"{where} of {inv.text} is {show(got.value)}, not {show(want)}"
    if unknown:
        return None, "; ".join(unknown)
    if cond.exact:
        named = {a.keyword for a in cond.arguments if a.keyword}
        positions = {a.position for a in cond.arguments if a.position is not None}
        if inv.unpacked or set(inv.keywords) != named or set(range(len(inv.args))) != positions:
            return False, f"{inv.text} passes other arguments than {describe_input(cond)}"
    origins = sorted({x.origin for x in [*inv.args, *inv.keywords.values()] if x.origin and x.origin != "literal"})
    typed = ", ".join([f"argument {i} = {show(a.value)}" for i, a in enumerate(inv.args) if a.resolved] +
                      [f"{k} = {show(a.value)}" for k, a in inv.keywords.items() if a.resolved])
    return True, (f"{inv.text} at line {inv.line}" + (f" with {typed}" if typed else " with no arguments") +
                  (f" (values from {'; '.join(origins)})" if origins else ""))


# ----------------------------------------------------------------------------------------------- Python runs
def _reads(inv: Invocation) -> str:
    return f"checks {inv.via}: " if inv.via else "calls "


def _matching(t: PythonTest, check: Check, cond: InputCondition) -> tuple[list[Invocation], list[str], list[str]]:
    matched, mismatched, unknown = [], [], []
    for inv in check.invocations:
        if inv.callable != cond.name:
            continue
        ok, why = match_input(inv, cond, "python")
        (matched if ok else mismatched if ok is False else unknown).append(inv if ok else why)
    return matched, mismatched, unknown


def _observed_in_failure(t: PythonTest, check: Check, inv: Invocation, outcome: TestOutcome, run_label: str,
                         production: list[str]) -> tuple[Result, str]:
    """The trigger call's result as pytest's failure report shows it at the failing statement."""
    report = read_failure(outcome.trace_excerpt or "", outcome.failure_message or "", outcome.failure_type,
                          (outcome.failure_location or "").rsplit(":", 1)[0], outcome.failure_location)
    ref = f"{run_label}: {outcome.failure_location} ({check.kind} statement), pytest failure report"
    if report.kind == "exception":
        if inv.via:  # the held call ran at an earlier statement; this exception came from the check itself
            return Result("none", evidence=ref), (f"{report.exception} was raised at {outcome.failure_location}, after "
                                                  f"{inv.via}; it is not the call's outcome")
        same_calls = [i for i in check.invocations if i.callable == inv.callable and not i.via]
        if report.callee is None:
            return Result("none", evidence=ref), (f"{report.exception} was raised in the test statement itself, not "
                                                  f"by a call below it")
        func, frame = report.callee
        if func != inv.callable:
            return Result("none", evidence=ref), f"{report.exception} was raised by {func} ({frame}), not by {inv.text}"
        if not any(frame == p or frame.endswith("/" + p) or p.endswith(frame) for p in production):
            return Result("none", evidence=ref), f"the frame below the test, {frame}, is not production code"
        if len(same_calls) > 1 and report.caret != inv.text:
            return Result("none", evidence=ref), (f"the statement calls {inv.callable} {len(same_calls)} times and "
                                                  "the report does not show which call raised")
        return Result("raised", exception=report.exception, evidence=f"{ref}; raised from {frame} in {func}"), ""
    if report.kind == "missing_exception":
        if check.kind == "raises" and inv.evaluated:
            return Result("missing", exception=(check.raises or "").rsplit(".", 1)[-1], evidence=ref), ""
        return Result("none", evidence=ref), "DID NOT RAISE was reported for a block that does not hold this call alone"
    if report.kind != "assertion":
        return Result("none", evidence=ref), f"the failure type {outcome.failure_type or 'unknown'} is not an assertion " \
                                             "or an exception tied to the call"
    if check.kind != "assert":
        return Result("none", evidence=ref), f"an AssertionError was raised at line {check.line}, which is not an assert"
    if not inv.evaluated:
        return Result("none", evidence=ref), f"the call {inv.text} is not always evaluated ({inv.role})"
    test = check.node.test
    if report.operands and isinstance(test, ast.Compare) and report.ops == [type(o).__name__ for o in test.ops] \
            and len(report.operands) == 1 + len(test.comparators):
        static = [test.left, *test.comparators]
        if any(op is inv.node for op in static):
            text = report.operands[[i for i, op in enumerate(static) if op is inv.node][0]]
            try:
                from .python_assertion import _value, immutable
                value = _value(text)
            except Unresolved as exc:
                return Result("none", evidence=ref), f"pytest's value for {inv.text} is unusable: {exc}"
            if inv.immutable_only and not immutable(value):
                return Result("none", evidence=ref), (f"{inv.via}; pytest showed {text}, a {type(value).__name__} "
                                                      "those calls could have changed")
            held = f" (held in {inv.via})" if inv.via else ""
            return Result("returned", value=value, evidence=f"{ref}; pytest showed the operand as {text}{held}"), ""
    for w in report.where:
        if w.callable == inv.callable and w.args is not None and len(w.args) == len(inv.args) and not inv.keywords \
                and all(a.resolved and same(a.value, v) for a, v in zip(inv.args, w.args, strict=True)):
            return Result("returned", value=w.value, evidence=f"{ref}; {w.source}"), ""
    facts, _ = t.entailed(check, inv)
    failing = [Fact({"equals": "not_equals", "not_equals": "equals", "in": "not_in", "not_in": "in"}[f.kind], f.value,
                    f"the failed check {f.detail}") for f in facts if f.kind in ("equals", "not_equals", "in", "not_in")]
    return Result("completed", facts=failing, evidence=ref), ""


def python_run(spec: ProofSpec, run: SideRun, source: str, test_name: str) -> RunProof:
    label = f"{run.side} run {run.repeat}"
    cond = spec.input
    outcome = run.outcomes[0] if run.outcomes else None
    t = PythonTest(source, test_name)
    nothing = Step("input", UNDETERMINED, label, "", missing="", next_action="")
    if outcome is None:
        nothing.reason = "the run has no parsed outcome"
        return RunProof(label, run.side, run.status, nothing, Step("failure", UNDETERMINED, label, "no outcome"))
    if t.problems:
        step = Step("input", UNDETERMINED, f"{label}: approved test source", "; ".join(t.problems),
                    missing="a statically bound test function and parameter instance",
                    next_action="select a test whose parameters are literal, or record the values it used")
        return RunProof(label, run.side, run.status, step, Step("failure", UNDETERMINED, label, "input unresolved"))
    wanted = describe_input(cond)
    candidates = [(c, i) for c in t.checks for i in c.invocations if i.callable == cond.name]
    if run.status == "failed":
        header = read_failure(outcome.trace_excerpt or "", "", None, "", None).header
        conflicts = t.runtime_conflicts(header)
        if conflicts:
            step = Step("input", UNDETERMINED, f"{label}: pytest's report of the test arguments", "; ".join(conflicts),
                        missing="a parameter binding that agrees with the recorded values")
            return RunProof(label, run.side, run.status, step, Step("failure", UNDETERMINED, label, "input unresolved"))
        line = int(outcome.failure_location.rsplit(":", 1)[1]) if outcome.failure_location and \
            outcome.failure_location.rsplit(":", 1)[1].isdigit() else None
        check = t.check_at(line) if line else None
        step_name = "failure" if run.side == "baseline" else "outcome"
        if check is None:
            reason = (f"the failure at {outcome.failure_location} is not inside a statement of {t.name} (a setup, "
                      "fixture, collection or framework failure)" if line else "no failing frame in the test file")
            return RunProof(label, run.side, run.status,
                            Step("input", UNDETERMINED, label, "the failing statement was not found"),
                            Step(step_name, CONTRADICTED, f"{label}: {outcome.failure_location}", reason))
        matched, mismatched, unknown = _matching(t, check, cond)
        untraced = [why for _, call, why in check.unproven if call == cond.name]
        ref = f"{label}: {outcome.failure_location}, statement `{check.text[:160]}`"
        if not matched:
            later = [c.line for c, i in candidates if c.line > check.line and match_input(i, cond, "python")[0]]
            if mismatched and not unknown:
                inp = Step("input", CONTRADICTED, ref, "the failing statement exercised another input: " +
                           "; ".join(mismatched) + (f"; the statement that calls {wanted} (line {later[0]}) was "
                                                    "never reached" if later else ""),
                           observed="; ".join(mismatched), expected=wanted,
                           comparison="typed equality of the actual arguments")
            elif unknown:
                inp = Step("input", UNDETERMINED, ref, "; ".join(unknown), expected=wanted,
                           missing="the value of the unresolved argument at the failing call",
                           next_action="record the argument values (a parametrize case, a literal or a message)")
            elif untraced:
                inp = Step("input", UNDETERMINED, ref, "the failing statement reads a local that is not provably the "
                           f"result of {cond.name}: " + "; ".join(untraced), expected=wanted,
                           missing=f"a check that provably holds the result of {wanted}",
                           next_action="select a test that checks the call directly, or through a local assigned once "
                                       "at the top level just before the check")
            else:
                inp = Step("input", CONTRADICTED, ref, f"the failing statement does not call {cond.name}" +
                           (f"; the statement that does (line {later[0]}) was never reached" if later else ""),
                           expected=wanted, comparison="callable name at the failing statement")
            return RunProof(label, run.side, run.status, inp,
                            Step(step_name, CONTRADICTED if inp.status == CONTRADICTED else UNDETERMINED, ref,
                                 "the failure is not tied to the reported invocation"), check.line)
        inv = matched[0]
        inp = Step("input", ESTABLISHED, ref, "the failing statement " + _reads(inv) + match_input(inv, cond, "python")[1],
                   observed=inv.text, expected=wanted, comparison="typed equality of the actual arguments")
        result, why = _observed_in_failure(t, check, inv, outcome, label, outcome.production_frames)
        pred = spec.symptom if run.side == "baseline" and spec.symptom else spec.expected
        verdict = holds(pred, result, "python") if not why else None
        if run.side == "baseline" and spec.symptom is None and verdict is not None:
            verdict = not verdict
        target = (pred.describe() if (run.side == "baseline" and spec.symptom) else
                  negation(spec.expected) if run.side == "baseline" else spec.expected.describe())
        if why:
            status, reason = (CONTRADICTED if "not by" in why or "not production" in why or "not an assert" in why
                              or "itself" in why else UNDETERMINED), why
        elif run.side == "candidate" and verdict is not None:
            # a failing candidate shows the symptom when the expected outcome does not hold for the call
            status = CONTRADICTED if verdict is False else UNDETERMINED
            reason = (f"the candidate still fails at the reported call: it {result.describe()}, so "
                      f"{spec.expected.describe()} does not hold" if verdict is False else
                      "the candidate failed although the call met the expected outcome; the failure is elsewhere")
        elif verdict is None:
            status, reason = UNDETERMINED, (f"the baseline call {result.describe()}; that does not decide whether "
                                            f"{target}")
        else:
            status = ESTABLISHED if verdict else CONTRADICTED
            reason = f"the call {result.describe()}, so {target} {'holds' if verdict else 'does not hold'}"
        step = Step(step_name, status, result.evidence or ref, reason, observed=result.describe(), expected=target,
                    comparison="typed predicate on the call's result",
                    missing="" if status != UNDETERMINED else "an observation of the call's result at the baseline",
                    next_action="" if status != UNDETERMINED else
                    "use a test whose failing assertion compares the call with an exact value, or record the value")
        return RunProof(label, run.side, run.status, inp, step, check.line, result.describe())
    # a passing run: what the statements that call the reported input prove
    matches = [(c, i) for c, i in candidates if match_input(i, cond, "python")[0]]
    if not matches:
        others = [match_input(i, cond, "python")[1] for _, i in candidates]
        inp = Step("input", CONTRADICTED if candidates and all(match_input(i, cond, "python")[0] is False
                                                                for _, i in candidates) else UNDETERMINED,
                   f"{label}: approved test source", ("no statement calls " + wanted + (": " + "; ".join(others)
                                                                                       if others else "")),
                   expected=wanted)
        return RunProof(label, run.side, run.status, inp, Step("outcome", UNDETERMINED, label, "input not exercised"))
    best: tuple[Check, Invocation, list[Fact], str] | None = None
    rank: tuple = ()
    for check, inv in matches:  # a check that decides the expected outcome first, then the one that proves most
        facts, why = t.entailed(check, inv)
        decisive = bool(facts) and holds(spec.expected, Result("completed", facts=facts), "python") is not None
        if best is None or (decisive, len(facts)) > rank:
            best, rank = (check, inv, facts, why), (decisive, len(facts))
    check, inv, facts, why = best
    ref = f"{label}: passed; statement at line {check.line} `{check.text[:160]}`"
    inp = Step("input", ESTABLISHED, ref, "the statement " + _reads(inv) + match_input(inv, cond, "python")[1],
               observed=inv.text, expected=wanted, comparison="typed equality of the actual arguments")
    result = Result("completed", facts=facts, evidence=ref) if facts else Result("none", evidence=ref)
    for obs in run.observations:
        if obs.callable.rsplit(".", 1)[-1] == cond.name and obs.language == "python" and not obs.keywords:
            try:
                args = [python_value(a) for a in obs.arguments]
            except Unresolved:
                continue
            if len(args) == len(inv.args) and all(a.resolved and same(a.value, v) for a, v in zip(inv.args, args, strict=True)):
                try:
                    result = Result("returned", value=python_value(obs.value or ""), evidence=f"{label}: {obs.source}") \
                        if obs.outcome == "returned" else Result("raised", exception=(obs.exception or "").rsplit(".", 1)[-1],
                                                                 evidence=f"{label}: {obs.source}")
                except Unresolved:
                    continue
                break
    verdict = holds(spec.expected, result, "python") if result.kind != "none" else None
    if verdict is None:
        status = UNDETERMINED
        reason = (f"the passing statement proves only {result.describe() if facts else 'nothing about the call'}"
                  f"{' (' + why + ')' if why else ''}; that does not entail {spec.expected.describe()}")
    else:
        status = ESTABLISHED if verdict else CONTRADICTED
        reason = f"the call {result.describe()}, so {spec.expected.describe()} {'holds' if verdict else 'does not hold'}"
    step = Step("outcome", status, result.evidence, reason, observed=result.describe(),
                expected=spec.expected.describe(), comparison="entailment by the executed statement or observation",
                missing="" if status != UNDETERMINED else f"an executed check or observation that entails "
                                                         f"{spec.expected.describe()}",
                next_action="" if status != UNDETERMINED else
                "select a test that asserts the exact claimed outcome of this call, or record a direct observation")
    return RunProof(label, run.side, run.status, inp, step, check.line, result.describe())


def run_proof(spec: ProofSpec, run: SideRun, source: str, test_name: str, language: str) -> RunProof:
    if language == "python":
        return python_run(spec, run, source, test_name)
    return java.java_run(spec, run, source, test_name)
