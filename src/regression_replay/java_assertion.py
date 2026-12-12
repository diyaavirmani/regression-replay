"""Java (JUnit 5) test analysis for rules v3: a small tokenizer, not a compiler. Nothing is executed.

It reads the selected test method from the approved source and splits each JUnit assertion into its roles: the
expected exception type, the executable (a lambda), the expected and actual operands and the description (message),
so that a value in a description or an expected operand is never taken for an actual argument. Inside an executable
it lists every call with typed arguments: string literals with escapes (escaped JSON included), text blocks, char,
number, boolean and null literals, ``+`` concatenation, local variables assigned once from such values, loop
variables over a literal ``List.of(...)``/``Set.of(...)``/``Arrays.asList(...)``/array initialiser, and
``@ValueSource``/``@CsvSource`` data providers. A JUnit description that is a plain variable binds that variable to
the text JUnit printed before ``==>``. Anything else (``@MethodSource``, fields, helper results, other calls) stays
unresolved and the proof abstains. Calls through helper methods are not followed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .models import ProofSpec, SideRun
from .python_assertion import Arg, Invocation
from .values import Unresolved, java_value, same, show

_IDENT = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER = re.compile(r"(?:0[xX][0-9a-fA-F_]+[lL]?|\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d+)?[fFdDlL]?|\.\d[\d_]*(?:[eE][+-]?\d+)?[fFdD]?)")
_OPS = ("->", "::", "==", "!=", "<=", ">=", "&&", "||", "++", "--", "+=")
_MISSING = re.compile(r"Expected ([\w.$]+) to be thrown, but nothing was thrown")
_EQUALS = re.compile(r"expected: <(.*)> but was: <(.*)>", re.DOTALL)
_FRAME = re.compile(r"^\s*at\s+([\w$.]+)\.([\w$<>]+)\(([\w$.-]+\.java):(\d+)\)", re.MULTILINE)
ASSERTIONS = {"assertThrows", "assertThrowsExactly", "assertDoesNotThrow", "assertEquals", "assertNotEquals",
              "assertTrue", "assertFalse", "assertNull", "assertNotNull", "assertThat", "assertSame"}
_COLLECTIONS = {"of", "asList", "List", "Set", "Arrays", "Stream"}


@dataclass(frozen=True)
class Tok:
    kind: str  # str | text | char | num | ident | op
    text: str
    line: int
    value: Any = None


def tokens(source: str) -> list[Tok]:
    """Java tokens with decoded literal values; comments are dropped. Raises Unresolved on an unterminated literal."""
    out, i, n, line = [], 0, len(source), 1
    while i < n:
        c = source[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c.isspace():
            i += 1
            continue
        if source.startswith("//", i):
            j = source.find("\n", i)
            i = n if j < 0 else j
            continue
        if source.startswith("/*", i):
            j = source.find("*/", i + 2)
            j = n if j < 0 else j + 2
            line += source.count("\n", i, j)
            i = j
            continue
        if source.startswith('"""', i):
            j = source.find('"""', i + 3)
            while j > 0 and source[j - 1] == "\\" and (j - 1 - len(source[:j - 1].rstrip("\\"))) % 2 == 0:
                j = source.find('"""', j + 1)
            if j < 0:
                raise Unresolved("unterminated text block")
            raw = source[i:j + 3]
            out.append(Tok("text", raw, line, java_value(raw)))
            line += raw.count("\n")
            i = j + 3
            continue
        if c in "\"'":
            j = i + 1
            while j < n and source[j] != c:
                if source[j] == "\n":
                    raise Unresolved(f"unterminated literal at line {line}")
                j += 2 if source[j] == "\\" else 1
            raw = source[i:j + 1]
            out.append(Tok("str" if c == '"' else "char", raw, line, java_value(raw)))
            i = j + 1
            continue
        m = _IDENT.match(source, i)
        if m:
            word = m.group(0)
            kind = "lit" if word in ("null", "true", "false") else "ident"
            out.append(Tok(kind, word, line, java_value(word) if kind == "lit" else None))
            i = m.end()
            continue
        m = _NUMBER.match(source, i)
        if m and (c.isdigit() or c == "."):
            out.append(Tok("num", m.group(0), line, java_value(m.group(0))))
            i = m.end()
            continue
        op = next((o for o in _OPS if source.startswith(o, i)), c)
        out.append(Tok("op", op, line))
        i += len(op)
    return out


def _close(toks: list[Tok], i: int) -> int:
    """Index of the bracket closing the one at ``i``."""
    pairs = {"(": ")", "{": "}", "[": "]"}
    opener, depth = toks[i].text, 0
    for j in range(i, len(toks)):
        if toks[j].kind == "op" and toks[j].text == opener:
            depth += 1
        elif toks[j].kind == "op" and toks[j].text == pairs[opener]:
            depth -= 1
            if depth == 0:
                return j
    raise Unresolved("unbalanced brackets")


def split_args(toks: list[Tok]) -> list[list[Tok]]:
    """Top-level comma-separated groups."""
    groups, cur, depth = [], [], 0
    for t in toks:
        if t.kind == "op" and t.text in "([{":
            depth += 1
        elif t.kind == "op" and t.text in ")]}":
            depth -= 1
        if t.kind == "op" and t.text == "," and depth == 0:
            groups.append(cur)
            cur = []
            continue
        cur.append(t)
    if cur:
        groups.append(cur)
    return groups


def evaluate(toks: list[Tok], env: dict[str, Any]) -> Any:
    """A literal, a bound name, or ``+`` concatenation of those (string concatenation follows Java's rules)."""
    if not toks:
        raise Unresolved("empty expression")
    parts = split_plus(toks)
    values = []
    for part in parts:
        if len(part) == 1 and part[0].kind in ("str", "text", "char", "num", "lit"):
            values.append(part[0].value)
        elif len(part) == 1 and part[0].kind == "ident" and part[0].text in env:
            values.append(env[part[0].text])
        elif len(part) == 2 and part[0].text == "-" and part[1].kind == "num":
            values.append(-part[1].value)
        else:
            raise Unresolved(f"{' '.join(t.text for t in part)[:60]} is not a literal or recorded value")
    if len(values) == 1:
        return values[0]
    if not any(isinstance(v, str) for v in values):
        raise Unresolved("numeric arithmetic is not evaluated")
    text = ""
    for v in values:
        text += "null" if v is None else ("true" if v is True else "false" if v is False else str(v))
    return text


def split_plus(toks: list[Tok]) -> list[list[Tok]]:
    parts, cur, depth = [], [], 0
    for t in toks:
        if t.kind == "op" and t.text in "([{":
            depth += 1
        elif t.kind == "op" and t.text in ")]}":
            depth -= 1
        if t.kind == "op" and t.text == "+" and depth == 0 and cur:
            parts.append(cur)
            cur = []
            continue
        cur.append(t)
    parts.append(cur)
    return parts


@dataclass
class Assertion:
    """One JUnit assertion call with its arguments split by role."""

    name: str
    line: int
    end_line: int
    exception: str | None = None
    executable: list[Tok] = field(default_factory=list)
    expected: list[Tok] | None = None
    actual: list[Tok] | None = None
    description: list[Tok] | None = None
    reached: bool = True
    unreached: str = ""
    loop_var: str | None = None
    loop_values: list[Any] | None = None
    invocations: list[Invocation] = field(default_factory=list)


class JavaTest:
    """The selected test method: its assertions, invocations and bindings."""

    def __init__(self, source: str, test_name: str):
        self.problems: list[str] = []
        self.env: dict[str, Any] = {}
        self.unresolved: dict[str, str] = {}
        self.assertions: list[Assertion] = []
        m = re.fullmatch(r"([\w$]+)(?:\((.*?)\))?(?:\[(\d+)\])?", test_name or "")
        if not m:
            self.problems.append(f"cannot read the test name {test_name!r}")
            return
        self.name, self.index = m.group(1), int(m.group(3)) if m.group(3) else None
        try:
            self.toks = tokens(source)
        except Unresolved as exc:
            self.problems.append(f"the test source does not tokenize: {exc}")
            return
        starts = [i for i, t in enumerate(self.toks) if t.kind == "ident" and t.text == self.name
                  and i + 1 < len(self.toks) and self.toks[i + 1].text == "(" and i > 0 and self.toks[i - 1].text == "void"]
        if len(starts) != 1:
            self.problems.append(f"{len(starts)} methods named {self.name} in the approved test source")
            return
        start = starts[0]
        params_end = _close(self.toks, start + 1)
        params = split_args(self.toks[start + 2:params_end])
        body_open = next(i for i in range(params_end, len(self.toks)) if self.toks[i].text == "{")
        self.body = (body_open, _close(self.toks, body_open))
        self._data_provider(start, params)
        self._walk(body_open + 1, self.body[1], top=True, loop=None)

    def _data_provider(self, start: int, params: list[list[Tok]]) -> None:
        names = [p[-1].text for p in params if p and p[-1].kind == "ident"]
        ann_start, depth = start - 1, 0
        while ann_start > 0:  # back to the end of the previous member, over annotation arguments such as {"a", "b"}
            x = self.toks[ann_start].text
            depth += (x == ")") - (x == "(")
            if depth == 0 and x in (";", "}", "{"):
                break
            ann_start -= 1
        anns = self.toks[ann_start:start]
        for k, t in enumerate(anns):
            if t.text != "@" or k + 1 >= len(anns):
                continue
            ann = anns[k + 1].text
            if ann in ("MethodSource", "ArgumentsSource", "EnumSource", "FieldSource"):
                for name in names:
                    self.unresolved[name] = f"parameter {name} comes from @{ann}, which is not read"
            if ann in ("ValueSource", "CsvSource") and names:
                if self.index is None:
                    self.problems.append("a parameterized test needs the invocation index in its name, e.g. [1]")
                    return
                close = _close(anns, k + 2) if k + 2 < len(anns) and anns[k + 2].text == "(" else None
                inner = anns[k + 3:close] if close else []
                brace = next((j for j, x in enumerate(inner) if x.text == "{"), None)
                values = [g for g in split_args(inner[brace + 1:_close(inner, brace)])] if brace is not None else \
                    [g for g in split_args(inner) if g and g[0].kind in ("str", "text", "num", "lit")]
                if not 0 < self.index <= len(values):
                    self.problems.append(f"invocation [{self.index}] is outside the {len(values)} provided values")
                    return
                try:
                    raw = evaluate(values[self.index - 1], {})
                except Unresolved as exc:
                    self.unresolved[names[0]] = f"provided value: {exc}"
                    return
                if ann == "ValueSource":
                    self.env[names[0]] = raw
                else:
                    for name, cell in zip(names, str(raw).split(","), strict=False):
                        self.env[name] = cell.strip()  # CSV cells are strings; conversions are not modelled

    def _walk(self, i: int, end: int, top: bool, loop: tuple[str, list[Any] | None] | None, stop: str = "") -> None:
        counts: dict[str, int] = {}
        for k in range(i, end):
            t = self.toks[k]
            if t.kind == "ident" and k + 1 < end and self.toks[k + 1].text in ("=", "+=") and \
                    (k == 0 or self.toks[k - 1].text != "."):
                counts[t.text] = counts.get(t.text, 0) + 1
        while i < end:
            t = self.toks[i]
            if t.kind == "ident" and t.text == "for" and self.toks[i + 1].text == "(":
                header_end = _close(self.toks, i + 1)
                header = self.toks[i + 2:header_end]
                colon = next((j for j, x in enumerate(header) if x.text == ":"), None)
                var, values = None, None
                if colon is not None:
                    var = header[colon - 1].text
                    values = self._literal_collection(header[colon + 1:])
                body_start = header_end + 1
                body_end = _close(self.toks, body_start) if self.toks[body_start].text == "{" else \
                    next(j for j in range(body_start, end) if self.toks[j].text == ";")
                exits = any(x.text in ("break", "continue", "return") for x in self.toks[body_start:body_end])
                ok = values is not None and len(values) > 0 and not exits and top and not stop
                self._walk(body_start + 1 if self.toks[body_start].text == "{" else body_start, body_end, top=ok,
                           loop=(var, values), stop=stop or ("" if ok else
                                                             f"it is inside the loop at line {t.line}, whose "
                                                             "iterations are not all provably run"))
                i = body_end + 1
                continue
            if t.kind == "ident" and t.text in ("if", "while", "try", "switch", "do"):
                j = i + 1
                if self.toks[j].text == "(":
                    j = _close(self.toks, j) + 1
                if j < end and self.toks[j].text == "{":
                    k = _close(self.toks, j)
                    self._walk(j + 1, k, top=False, loop=loop, stop=stop or f"it is inside {t.text} at line {t.line}")
                    i = k + 1
                    continue
            j = i
            depth = 0
            while j < end and not (self.toks[j].text == ";" and depth == 0):
                if self.toks[j].text in "({[":
                    depth += 1
                elif self.toks[j].text in ")}]":
                    depth -= 1
                j += 1
            self._statement(self.toks[i:j], top, loop, stop, counts)
            if not stop and any(x.text == "return" for x in self.toks[i:j]):
                stop = f"the return at line {t.line} can end the test first"
            i = j + 1

    def _literal_collection(self, toks: list[Tok]) -> list[Any] | None:
        if not toks:
            return None
        brace = next((j for j, x in enumerate(toks) if x.text in ("(", "{")), None)
        if brace is None or not all(x.kind == "ident" or x.text in (".", "[", "]") for x in toks[:brace]):
            return None
        if not {x.text for x in toks[:brace] if x.kind == "ident"} <= _COLLECTIONS | {"String", "new", "int", "Integer"}:
            return None
        inner = toks[brace + 1:_close(toks, brace)]
        try:
            return [evaluate(g, self.env) for g in split_args(inner)]
        except Unresolved:
            return None

    def _statement(self, toks: list[Tok], top: bool, loop, stop: str, counts: dict[str, int]) -> None:
        if not toks:
            return
        # local variable: [type] name = expression
        if len(toks) >= 3 and toks[0].kind == "ident" and any(x.text == "=" for x in toks[:4]):
            eq = next(k for k, x in enumerate(toks) if x.text == "=")
            name = toks[eq - 1].text
            if counts.get(name, 0) == 1 and top and not stop and not any(
                    x.text == "assertThrows" for x in toks[eq + 1:eq + 2]):
                try:
                    self.env[name] = evaluate(toks[eq + 1:], self.env)
                except Unresolved as exc:
                    self.unresolved[name] = f"local variable {name}: {exc}"
            elif counts.get(name, 0) > 1:
                self.unresolved[name] = f"local variable {name} is assigned more than once"
        for k, t in enumerate(toks):
            if t.kind == "ident" and t.text in ASSERTIONS and k + 1 < len(toks) and toks[k + 1].text == "(" and \
                    (k == 0 or toks[k - 1].text in (".", "=", "(", ",", "return") or toks[k - 1].kind == "ident"):
                close = _close(toks, k + 1)
                self.assertions.append(self._assertion(t.text, split_args(toks[k + 2:close]), toks[k].line,
                                                       toks[close].line, top and not stop, stop, loop))
                break

    def _assertion(self, name: str, args: list[list[Tok]], line: int, end_line: int, reached: bool, stop: str,
                   loop) -> Assertion:
        a = Assertion(name, line, end_line, reached=reached, unreached=stop,
                      loop_var=loop[0] if loop else None, loop_values=loop[1] if loop else None)
        if name in ("assertThrows", "assertThrowsExactly") and len(args) >= 2:
            a.exception = "".join(x.text for x in args[0]).removesuffix(".class")
            a.executable, a.description = args[1], args[2] if len(args) > 2 else None
        elif name == "assertDoesNotThrow" and args:
            a.executable, a.description = args[0], args[1] if len(args) > 1 else None
        elif name in ("assertEquals", "assertNotEquals", "assertSame") and len(args) >= 2:
            a.expected, a.actual, a.description = args[0], args[1], args[2] if len(args) > 2 else None
        elif name == "assertThat" and len(args) >= 2:
            a.description = args[0] if len(args) == 3 else None
            a.actual = args[-2]
            a.expected = args[-1]
        elif args:
            a.actual, a.description = args[0], args[1] if len(args) > 1 else None
        return a

    def invocations(self, a: Assertion, bindings: dict[str, Any]) -> list[Invocation]:
        """Calls made by the executable or the actual operand, with typed arguments under ``bindings``."""
        env = {**self.env, **bindings}
        source = a.executable or a.actual or []
        if source and len(source) > 2 and source[0].text == "(" and source[1].text == ")" and source[2].text == "->":
            source = source[3:]
            if source and source[0].text == "{":
                source = source[1:-1]
        out = []
        for k, t in enumerate(source):
            if t.kind != "ident" or k + 1 >= len(source) or source[k + 1].text != "(" or \
                    (k > 0 and source[k - 1].text == "new"):
                continue
            close = _close(source, k + 1)
            args = []
            for g in split_args(source[k + 2:close]):
                text = join(g)
                try:
                    args.append(Arg(text, True, evaluate(g, env), _origin(g, self, bindings)))
                except Unresolved as exc:
                    names = [x.text for x in g if x.kind == "ident" and x.text in self.unresolved]
                    args.append(Arg(text, False, origin="; ".join(self.unresolved[n] for n in names) or str(exc)))
            qualified = t.text
            j = k
            while j >= 2 and source[j - 1].text == "." and source[j - 2].kind == "ident":
                qualified = source[j - 2].text + "." + qualified
                j -= 2
            out.append(Invocation(t.text, qualified, join(source[j:close + 1]), t.line,
                                  source[close].line, args, {}, False, True, "inside the asserted executable",
                                  node=None))
        return out


def join(toks: list[Tok]) -> str:
    """Source-like text of a token run: a space only between two words, and after a comma."""
    out = ""
    for k, t in enumerate(toks):
        prev = toks[k - 1] if k else None
        if prev is not None and (prev.text == "," or (prev.kind != "op" and t.kind != "op")
                                 or t.text in ("->", "+") or prev.text in ("->", "+")):
            out += " "
        out += t.text
    return out


def _origin(group: list[Tok], test: JavaTest, bindings: dict[str, Any]) -> str:
    names = [x.text for x in group if x.kind == "ident"]
    if not names:
        return "literal"
    return "; ".join(f"{n} recorded by JUnit" if n in bindings else f"{n} bound in the test" for n in names)


# ----------------------------------------------------------------------------------------------- proof
def java_run(spec: ProofSpec, run: SideRun, source: str, test_name: str):
    from .proof import CONTRADICTED, ESTABLISHED, UNDETERMINED, Result, RunProof, Step, describe_input, holds, match_input

    label = f"{run.side} run {run.repeat}"
    cond = spec.input
    wanted = describe_input(cond)
    outcome = run.outcomes[0] if run.outcomes else None
    t = JavaTest(source, test_name)
    if outcome is None or t.problems:
        why = "; ".join(t.problems) or "the run has no parsed outcome"
        return RunProof(label, run.side, run.status, Step("input", UNDETERMINED, label, why),
                        Step("failure" if run.side == "baseline" else "outcome", UNDETERMINED, label, why))
    message = (outcome.failure_message or "").split(": ", 1)[-1] if outcome.failure_message else ""
    line = int(outcome.failure_location.rsplit(":", 1)[1]) if outcome.failure_location else None
    step_name = "failure" if run.side == "baseline" else "outcome"
    if run.status == "failed":
        hits = [a for a in t.assertions if line is not None and a.line <= line <= a.end_line]
        if not hits:
            return RunProof(label, run.side, run.status, Step("input", UNDETERMINED, label, "no assertion at the failure"),
                            Step(step_name, CONTRADICTED, f"{label}: {outcome.failure_location}",
                                 f"the failure at {outcome.failure_location} is not a JUnit assertion of {t.name}"))
        a = hits[0]
        bindings = {}
        if a.description and len(a.description) == 1 and a.description[0].kind == "ident" and " ==> " in message:
            bindings[a.description[0].text] = message.split(" ==> ", 1)[0]
            if a.loop_values is not None and a.loop_var == a.description[0].text and \
                    not any(same(v, bindings[a.loop_var]) for v in a.loop_values):
                bindings = {}
        elif a.loop_var:
            return RunProof(label, run.side, run.status,
                            Step("input", UNDETERMINED, label, f"the failing assertion runs in a loop over {a.loop_var} "
                                 "and JUnit did not record which value failed",
                                 missing=f"the value of {a.loop_var} when the assertion failed",
                                 next_action="use a test whose assertion message names the loop value"),
                            Step(step_name, UNDETERMINED, label, "input unresolved"))
        invs = t.invocations(a, bindings)
        ref = f"{label}: {outcome.failure_location} ({a.name})"
        inp, inv = _input_step(invs, cond, wanted, ref, match_input, ESTABLISHED, CONTRADICTED, UNDETERMINED)
        if inv is None:
            return RunProof(label, run.side, run.status, inp,
                            Step(step_name, inp.status, ref, "the failure is not tied to the reported invocation"), a.line)
        missing = _MISSING.search(message)
        if a.exception and missing and len(invs) == 1:
            result = Result("missing", exception=a.exception.rsplit(".", 1)[-1], evidence=ref)
        elif _EQUALS.search(message) and a.actual is not None and len(invs) == 1:
            exp, got = _EQUALS.search(message).groups()
            result = Result("none", evidence=ref)
            if got != "null":
                result = Result("returned", value=got, evidence=f"{ref}; JUnit printed but was: <{got}>")
        else:
            result = _exception(outcome, inv, ref)
        pred = spec.symptom if run.side == "baseline" and spec.symptom else spec.expected
        verdict = holds(pred, result, "java")
        if run.side == "baseline" and spec.symptom is None and verdict is not None:
            verdict = not verdict
        if verdict is None:
            status, reason = UNDETERMINED, f"the call {result.describe()}; that does not decide the claimed outcome"
        elif run.side == "candidate":
            status = CONTRADICTED if verdict is False else UNDETERMINED
            reason = f"the candidate still fails at the reported call: it {result.describe()}"
        else:
            status = ESTABLISHED if verdict else CONTRADICTED
            reason = f"the call {result.describe()}, so the reported symptom {'holds' if verdict else 'does not hold'}"
        return RunProof(label, run.side, run.status, inp, Step(step_name, status, result.evidence or ref, reason,
                                                               observed=result.describe()), a.line, result.describe())
    best = None
    for a in t.assertions:
        values = a.loop_values if a.loop_var else [None]
        for v in values or []:
            invs = t.invocations(a, {a.loop_var: v} if a.loop_var else {})
            for inv in invs:
                if match_input(inv, cond, "java")[0]:
                    best = best or (a, inv, len(invs))
    if best is None:
        return RunProof(label, run.side, run.status,
                        Step("input", UNDETERMINED, f"{label}: approved test source",
                             f"no assertion's executable calls {wanted} with resolved arguments; calls through helper "
                             "methods are not followed in Java"),
                        Step("outcome", UNDETERMINED, label, "input not exercised"))
    a, inv, count = best
    ref = f"{label}: passed; {a.name} at line {a.line}"
    inp = Step("input", ESTABLISHED, ref, "the assertion calls " + match_input(inv, cond, "java")[1], observed=inv.text,
               expected=wanted)
    if not a.reached:
        result = Result("none", evidence=ref)
        why = a.unreached
    elif a.exception and count == 1:
        result, why = Result("raised", exception=a.exception.rsplit(".", 1)[-1], evidence=ref), ""
    elif a.name == "assertDoesNotThrow" and count == 1:
        result, why = Result("completed", evidence=ref), ""
    else:
        result, why = Result("none", evidence=ref), f"{a.name} with {count} calls does not entail the predicate"
    verdict = holds(spec.expected, result, "java") if result.kind != "none" else None
    status = UNDETERMINED if verdict is None else ESTABLISHED if verdict else CONTRADICTED
    reason = (f"{why or 'the passing assertion'}; that does not entail {spec.expected.describe()}" if verdict is None
              else f"the call {result.describe()}, so {spec.expected.describe()} {'holds' if verdict else 'does not hold'}")
    return RunProof(label, run.side, run.status, inp, Step("outcome", status, ref, reason, observed=result.describe(),
                                                           expected=spec.expected.describe()), a.line, result.describe())


def _input_step(invs, cond, wanted, ref, match_input, established, contradicted, undetermined):
    from .proof import Step

    named = [i for i in invs if i.callable == cond.name]
    results = [(i, *match_input(i, cond, "java")) for i in named]
    ok = [i for i, m, _ in results if m]
    if ok:
        return Step("input", established, ref, "the asserted executable calls " + match_input(ok[0], cond, "java")[1],
                    observed=ok[0].text, expected=wanted), ok[0]
    if not named:
        shown = "; ".join(f"{i.text[:160]}" for i in invs) or "no call"
        resolved = [show(a.value) for i in invs for a in i.args if a.resolved]
        return Step("input", undetermined, ref,
                    f"the asserted executable calls {shown}, not {cond.name}; calls through helper methods are not "
                    f"followed in Java, so it cannot show that {wanted} was invoked" +
                    (f" (its resolved arguments: {'; '.join(resolved)[:300]})" if resolved else ""),
                    expected=wanted, missing=f"a direct call of {cond.name} in the asserted executable",
                    next_action=f"use a test that asserts on {cond.name} directly"), None
    unknown = [why for _, m, why in results if m is None]
    if unknown:
        return Step("input", undetermined, ref, "; ".join(unknown), expected=wanted), None
    return Step("input", contradicted, ref, "the asserted call exercised another input: " +
                "; ".join(why for _, _, why in results), expected=wanted), None


def _exception(outcome, inv: Invocation, ref: str):
    from .proof import Result

    frames = _FRAME.findall(outcome.trace_excerpt or "")
    test_file = (outcome.failure_location or "").rsplit(":", 1)[0]
    idx = next((k for k, f in enumerate(frames) if f[2] == test_file), None)
    if idx is None or idx == 0:
        return Result("none", evidence=ref)
    cls, method, file, line = frames[idx - 1]
    if method != inv.callable or not any(p.startswith(f"{cls}.{method}(") for p in outcome.production_frames):
        return Result("none", evidence=f"{ref}; the frame below the test is {cls}.{method}, not {inv.callable}")
    return Result("raised", exception=(outcome.failure_type or "").rsplit(".", 1)[-1],
                  evidence=f"{ref}; raised from {cls}.{method}({file}:{line})")
