"""Python (pytest) test analysis for rules v3, with ``ast`` and pytest's own failure report. Nothing is executed.

From the approved test source it finds the selected test function, binds the parameter instance the selector names
(``@pytest.mark.parametrize`` cases, explicit ids and ``pytest.param``), module constants, fixtures that return a
literal and local variables assigned once before use, and lists every statement with the invocations it makes. For
each invocation it keeps the actual arguments apart from the other parts of the statement (expected operands, the
assertion message, comments, the parameter id) and records whether the statement is always reached when the test
passes and whether the call is always evaluated when the statement runs.

From a failure report it reads what pytest observed at run time: the test function's argument values, the operands
of the failing comparison (``assert 'warm' == 'fresh'``), ``where`` lines (``where 'iced tea' = drink('mint')``),
``DID NOT RAISE``, and for an exception the frame directly below the test frame, so that an exception is tied to the
call that raised it. Values that pytest truncated, or that are not literals, stay unresolved.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any

from .values import Unresolved, python_value

_SKIP_CALLS = {"skip", "xfail", "exit", "fail", "importorskip"}
_FRAME_SHORT = re.compile(r"^(\S.*?\.py):(\d+): in (\S+)\s*$")
_FRAME_LOCATION = re.compile(r"^(\S.*?\.py):(\d+): ?(.*)$")
_DEF = re.compile(r"^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(")
_SEPARATOR = re.compile(r"^(?:_ )+_?\s*$")
_OBJ_REPR = re.compile(r"<(?:function|built-in function|bound method|method) ([\w.]+?)(?: of .*?)?(?: at 0x[0-9a-f]+)?>")


@dataclass(frozen=True)
class Arg:
    """One actual argument: its source text and, when established, its typed value and where that came from."""

    text: str
    resolved: bool
    value: Any = None
    origin: str = ""


@dataclass
class Invocation:
    callable: str
    qualified: str
    text: str
    line: int
    end_line: int
    args: list[Arg]
    keywords: dict[str, Arg]
    unpacked: bool
    evaluated: bool
    role: str
    node: ast.Call = field(repr=False, compare=False)


@dataclass
class Check:
    """One statement of the test function."""

    node: ast.stmt = field(repr=False)
    kind: str  # "assert", "raises" (a ``with pytest.raises(T):`` block) or "statement"
    line: int
    end_line: int
    reached: bool
    unreached: str
    invocations: list[Invocation]
    raises: str | None = None
    message: str | None = None
    text: str = ""


@dataclass(frozen=True)
class Fact:
    """What a passing statement proves about one invocation."""

    kind: str  # returned | equals | not_equals | in | not_in | is_instance | raises
    value: Any = None
    detail: str = ""


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _tail(name: str | None) -> str | None:
    return name.rsplit(".", 1)[-1] if name else None


def split_name(name: str) -> tuple[str, str | None]:
    m = re.fullmatch(r"(.+?)\[(.*)\]", name or "")
    return (m.group(1), m.group(2)) if m else (name, None)


class PythonTest:
    """The selected test function in the approved test source, bound to its parameter instance."""

    def __init__(self, source: str, test_name: str):
        self.source = source
        self.name, self.param_id = split_name(test_name)
        self.problems: list[str] = []
        self.modules: dict[str, str] = {}
        self.module_env: dict[str, Any] = {}
        self.origins: dict[str, str] = {}
        self.unresolved: dict[str, str] = {}
        self.params: dict[str, Any] = {}
        self.checks: list[Check] = []
        try:
            self.tree = ast.parse(source)
        except SyntaxError as exc:
            self.tree, self.func = None, None
            self.problems.append(f"the test source does not parse: {exc.msg} at line {exc.lineno}")
            return
        self.func = self._find_function()
        if self.func is None:
            self.problems.append(f"no test function {self.name} in the approved test source")
            return
        self._module_context()
        self._bind_parameters()
        self._fixtures()
        self._statements()

    # ------------------------------------------------------------------------------------------- context
    def _find_function(self) -> ast.FunctionDef | None:
        found = [n for n in ast.walk(self.tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and n.name == self.name]
        if len(found) > 1:
            self.problems.append(f"{len(found)} functions are named {self.name}")
            return None
        return found[0] if found else None

    def _module_context(self) -> None:
        assigned: dict[str, int] = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    self.modules[a.asname or a.name.split(".")[0]] = a.name
            elif isinstance(node, ast.ImportFrom) and node.module in ("datetime", "decimal", "math"):
                for a in node.names:
                    if a.name in ("datetime", "date", "time", "timedelta", "Decimal", "inf", "nan"):
                        self.modules.setdefault(a.asname or a.name, "")
            if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    for n in ast.walk(t):
                        if isinstance(n, ast.Name):
                            assigned[n.id] = assigned.get(n.id, 0) + 1
        for node in self.tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if assigned.get(name) != 1:
                    self.unresolved[name] = f"module name {name} is assigned more than once"
                    continue
                try:
                    self.module_env[name] = python_value(node.value, self.module_env, self.modules)
                    self.origins[name] = f"module constant {name} (line {node.lineno})"
                except Unresolved as exc:
                    self.unresolved[name] = f"module name {name}: {exc}"

    def _parametrize(self) -> list[tuple[list[str], list[tuple[list[ast.AST], str | None]], list | None]]:
        out = []
        for dec in self.func.decorator_list:  # top to bottom
            if not (isinstance(dec, ast.Call) and _tail(_dotted(dec.func)) == "parametrize"):
                continue
            if len(dec.args) < 2:
                self.problems.append(f"parametrize at line {dec.lineno} is not in the literal form")
                return []
            names_node, values_node = dec.args[0], dec.args[1]
            if isinstance(names_node, ast.Constant) and isinstance(names_node.value, str):
                names = [n.strip() for n in names_node.value.split(",") if n.strip()]
            elif isinstance(names_node, (ast.List, ast.Tuple)) and all(isinstance(e, ast.Constant) for e in names_node.elts):
                names = [e.value for e in names_node.elts]
            else:
                self.problems.append(f"parametrize names at line {dec.lineno} are not literal")
                return []
            if not isinstance(values_node, (ast.List, ast.Tuple)):
                self.problems.append(f"parametrize cases at line {dec.lineno} are built at run time")
                return []
            cases = []
            for elt in values_node.elts:
                explicit = None
                if isinstance(elt, ast.Call) and _tail(_dotted(elt.func)) == "param":
                    explicit = next((k.value.value for k in elt.keywords if k.arg == "id"
                                     and isinstance(k.value, ast.Constant)), None)
                    parts = list(elt.args)
                elif len(names) == 1:
                    parts = [elt]
                elif isinstance(elt, (ast.Tuple, ast.List)):
                    parts = list(elt.elts)
                else:
                    self.problems.append(f"parametrize case at line {elt.lineno} is not a literal tuple")
                    return []
                if len(parts) != len(names):
                    self.problems.append(f"parametrize case at line {elt.lineno} has {len(parts)} values for {len(names)} names")
                    return []
                cases.append((parts, explicit))
            ids = None
            for kw in dec.keywords:
                if kw.arg == "ids":
                    if isinstance(kw.value, (ast.List, ast.Tuple)) and all(
                            isinstance(e, ast.Constant) and isinstance(e.value, (str, type(None))) for e in kw.value.elts):
                        ids = [e.value for e in kw.value.elts]
                    else:
                        self.problems.append(f"parametrize ids at line {dec.lineno} are computed")
                        return []
            out.append((names, cases, ids))
        return out

    def _case_id(self, names: list[str], parts: list[ast.AST], index: int) -> str:
        """pytest's automatic id: printable ASCII strings, numbers, booleans and None by value, others name+index."""
        pieces = []
        for name, node in zip(names, parts, strict=True):
            try:
                value = python_value(node, self.module_env, self.modules)
            except Unresolved:
                value = _NOT_PRIMITIVE
            if isinstance(value, str) and value.isascii() and value.isprintable():
                pieces.append(value)
            elif isinstance(value, (bool, int, float, complex)) or value is None:
                pieces.append(str(value))
            else:
                pieces.append(f"{name}{index}")
        return "-".join(pieces)

    def _bind_parameters(self) -> None:
        sets = self._parametrize()
        if not sets:
            if self.param_id is not None and not self.problems:
                self.problems.append(f"the selector names parameter instance [{self.param_id}] but the test has no "
                                     "literal parametrize decorator")
            return
        if self.param_id is None:
            self.problems.append("the test is parametrized but the selector names no parameter instance")
            return
        options: list[tuple[str, dict, str]] = [("", {}, "")]
        for names, cases, ids in reversed(sets):  # pytest joins ids from the decorator closest to the function first
            nxt = []
            for prefix, binding, where in options:
                for i, (parts, explicit) in enumerate(cases):
                    case_id = explicit or (ids[i] if ids and i < len(ids) and ids[i] is not None else None) \
                        or self._case_id(names, parts, i)
                    new_binding = dict(binding)
                    for name, node in zip(names, parts, strict=True):
                        new_binding[name] = (node, i)
                    nxt.append(((prefix + "-" if prefix else "") + case_id, new_binding,
                                where + f"{'; ' if where else ''}case {i} at line {parts[0].lineno if parts else '?'}"))
            options = nxt
            if len(options) > 5000:
                self.problems.append("too many parameter combinations to bind the instance")
                return
        ids_seen = [o[0] for o in options]
        matches = [o for o in options if o[0] == self.param_id]
        if len(matches) != 1 or ids_seen.count(self.param_id) != 1:
            self.problems.append(f"parameter instance [{self.param_id}] matches {len(matches)} parametrize cases")
            return
        _, binding, where = matches[0]
        for name, (node, _i) in binding.items():
            try:
                self.params[name] = python_value(node, self.module_env, self.modules)
                self.origins[name] = f"parametrize {where} for [{self.param_id}]"
            except Unresolved as exc:
                self.unresolved[name] = f"parameter {name} ({ast.unparse(node)}): {exc}"

    def _fixtures(self) -> None:
        """A fixture defined in this file whose body only returns a literal has a provable value."""
        for arg in self.func.args.args:
            name = arg.arg
            if name in self.params or name in self.unresolved or name == "self":
                continue
            defs = [n for n in self.tree.body if isinstance(n, ast.FunctionDef) and n.name == name
                    and any(_tail(_dotted(d.func if isinstance(d, ast.Call) else d)) == "fixture" for d in n.decorator_list)]
            body = [s for s in defs[0].body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))] if len(defs) == 1 else []
            if len(body) == 1 and isinstance(body[0], ast.Return) and body[0].value is not None and not defs[0].args.args:
                try:
                    self.params[name] = python_value(body[0].value, self.module_env, self.modules)
                    self.origins[name] = f"fixture {name} returns a literal (line {defs[0].lineno})"
                    continue
                except Unresolved as exc:
                    self.unresolved[name] = f"fixture {name}: {exc}"
                    continue
            self.unresolved.setdefault(name, f"argument {name} comes from a fixture or plugin whose value is not provable")

    # ------------------------------------------------------------------------------------------- statements
    def _statements(self) -> None:
        env = {**self.module_env, **self.params}
        for name in list(env):
            if name in self.unresolved:
                env.pop(name)
        locals_count: dict[str, int] = {}
        for node in ast.walk(self.func):
            if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.For, ast.With, ast.NamedExpr)):
                targets = node.targets if isinstance(node, ast.Assign) else \
                    [node.target] if hasattr(node, "target") else [i.optional_vars for i in node.items if i.optional_vars]
                for t in targets:
                    for n in ast.walk(t):
                        if isinstance(n, ast.Name):
                            locals_count[n.id] = locals_count.get(n.id, 0) + 1
        for name, count in locals_count.items():
            if count > 1:
                env.pop(name, None)
                self.unresolved[name] = f"local variable {name} is assigned {count} times"
        stop = ""
        for stmt in self.func.body:
            self._collect(stmt, env, top=True, stop=stop, container="")
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                name = stmt.targets[0].id
                if locals_count.get(name) == 1:
                    try:
                        env[name] = python_value(stmt.value, env, self.modules)
                        self.origins[name] = f"local variable {name} assigned at line {stmt.lineno}"
                        self.unresolved.pop(name, None)
                    except Unresolved as exc:
                        self.unresolved[name] = f"local variable {name} (line {stmt.lineno}): {exc}"
            if not stop and _may_leave(stmt):
                stop = f"the statement at line {stmt.lineno} can return, raise or skip before later statements run"

    def _collect(self, stmt: ast.stmt, env: dict, top: bool, stop: str, container: str) -> None:
        reached = top and not stop
        why = stop or (f"it is inside {container}; the test can pass without running it" if not top else "")
        if isinstance(stmt, ast.With) and len(stmt.items) == 1 and isinstance(stmt.items[0].context_expr, ast.Call) \
                and _tail(_dotted(stmt.items[0].context_expr.func)) == "raises":
            ctx = stmt.items[0].context_expr
            raised = _dotted(ctx.args[0]) if ctx.args else None
            invs = []
            for i, inner in enumerate(stmt.body):
                for inv in self._invocations(inner, env, in_raises=True):
                    inv.evaluated = inv.evaluated and i == 0 and len(stmt.body) == 1 and _only_call(inner, inv.node)
                    invs.append(inv)
            self.checks.append(Check(stmt, "raises", stmt.lineno, stmt.end_lineno or stmt.lineno, reached, why, invs,
                                     raises=raised, text=_segment(self.source, stmt)))
            return
        if isinstance(stmt, (ast.If, ast.For, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.AsyncFor)):
            kind = type(stmt).__name__.lower().replace("async", "")
            label = f"{'an' if kind[0] in 'aeiou' else 'a'} {kind} block at line {stmt.lineno}"
            for child in ast.iter_child_nodes(stmt):
                if isinstance(child, ast.stmt):
                    self._collect(child, env, top=False, stop=stop, container=label)
                elif isinstance(child, ast.ExceptHandler):
                    for inner in child.body:
                        self._collect(inner, env, top=False, stop=stop, container=label)
            return
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        kind = "assert" if isinstance(stmt, ast.Assert) else "statement"
        message = _segment(self.source, stmt.msg) if isinstance(stmt, ast.Assert) and stmt.msg else None
        target = stmt.test if isinstance(stmt, ast.Assert) else stmt
        self.checks.append(Check(stmt, kind, stmt.lineno, stmt.end_lineno or stmt.lineno, reached, why,
                                 self._invocations(target, env), message=message, text=_segment(self.source, stmt)))

    def _invocations(self, root: ast.AST, env: dict, in_raises: bool = False) -> list[Invocation]:
        out: list[Invocation] = []

        def visit(node: ast.AST, evaluated: bool, role: str) -> None:
            if isinstance(node, (ast.Lambda, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for child in ast.iter_child_nodes(node):
                    visit(child, False, "inside a nested function")
                return
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                for child in ast.iter_child_nodes(node):
                    visit(child, False, "inside a comprehension")
                return
            if isinstance(node, ast.BoolOp):
                for i, v in enumerate(node.values):
                    visit(v, evaluated and i == 0, role if i == 0 else "after and/or (short-circuit)")
                return
            if isinstance(node, ast.IfExp):
                visit(node.test, evaluated, role)
                visit(node.body, False, "in a conditional expression")
                visit(node.orelse, False, "in a conditional expression")
                return
            if isinstance(node, ast.Compare) and len(node.ops) > 1:
                visit(node.left, evaluated, role)
                for i, c in enumerate(node.comparators):
                    visit(c, evaluated and i == 0, role if i == 0 else "in a chained comparison")
                return
            if isinstance(node, ast.Call):
                name = _dotted(node.func)
                if name:
                    out.append(self._invocation(node, name, env, evaluated, role))
                for child in ast.iter_child_nodes(node):
                    visit(child, evaluated, "nested in another call")
                return
            for child in ast.iter_child_nodes(node):
                visit(child, evaluated, role)

        visit(root, True, "in the statement")
        return out

    def _invocation(self, node: ast.Call, name: str, env: dict, evaluated: bool, role: str) -> Invocation:
        def arg(expr: ast.AST) -> Arg:
            text = _segment(self.source, expr)
            try:
                value = python_value(expr, env, self.modules)
            except Unresolved as exc:
                names = sorted({n.id for n in ast.walk(expr) if isinstance(n, ast.Name)} & set(self.unresolved))
                why = "; ".join(self.unresolved[n] for n in names) or str(exc)
                return Arg(text, False, origin=why)
            names = [n.id for n in ast.walk(expr) if isinstance(n, ast.Name) and n.id in self.origins]
            origin = "literal" if not names else "; ".join(sorted({self.origins[n] for n in names}))
            return Arg(text, True, value, origin)

        unpacked = any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords)
        return Invocation(callable=_tail(name), qualified=name, text=_segment(self.source, node), line=node.lineno,
                          end_line=node.end_lineno or node.lineno,
                          args=[arg(a) for a in node.args if not isinstance(a, ast.Starred)],
                          keywords={k.arg: arg(k.value) for k in node.keywords if k.arg}, unpacked=unpacked,
                          evaluated=evaluated, role=role, node=node)

    # ------------------------------------------------------------------------------------------- queries
    def runtime_conflicts(self, header: dict[str, str]) -> list[str]:
        """Parameter values pytest printed for this invocation that differ from the static binding."""
        from .values import same

        conflicts = []
        for name, text in header.items():
            if name not in self.params:
                continue
            try:
                value = _value(text)
            except Unresolved:
                continue
            if not same(value, self.params[name]):
                conflicts.append(f"pytest recorded {name} = {text}, but the parametrize binding gives "
                                 f"{self.params[name]!r}")
        return conflicts

    def check_at(self, line: int) -> Check | None:
        """The innermost statement whose lines include ``line``."""
        hits = [c for c in self.checks if c.line <= line <= c.end_line]
        return min(hits, key=lambda c: c.end_line - c.line) if hits else None

    def entailed(self, check: Check, inv: Invocation) -> tuple[list[Fact], str]:
        """What the statement proves about the invocation when the test passed, and why not more."""
        if not check.reached:
            return [], f"the statement at line {check.line} is not always reached: {check.unreached}"
        if not inv.evaluated:
            return [], f"the call {inv.text} is not always evaluated ({inv.role})"
        if check.kind == "raises":
            return [Fact("raises", check.raises, f"with pytest.raises({check.raises}) around {inv.text} alone")], ""
        facts = [Fact("returned", None, f"{inv.text} was evaluated and returned (the statement completed)")]
        if check.kind != "assert":
            return facts, "a plain statement checks no value"
        test = check.node.test
        if isinstance(test, ast.Call) and _tail(_dotted(test.func)) == "isinstance" and len(test.args) == 2 \
                and test.args[0] is inv.node:
            return facts + [Fact("is_instance", _dotted(test.args[1]), f"isinstance({inv.text}, ...)")], ""
        if not (isinstance(test, ast.Compare) and len(test.ops) == 1):
            return facts, "the assertion is not a single comparison of the call with a value"
        left, op, right = test.left, test.ops[0], test.comparators[0]
        if left is inv.node:
            other = right
        elif right is inv.node and isinstance(op, (ast.Eq, ast.NotEq, ast.Is, ast.IsNot)):
            other = left  # swapped operands: "fresh" == drink(...)
        else:
            return facts, f"the call is not a direct operand of the comparison {ast.unparse(test)}"
        if any(isinstance(n, ast.Call) and n is not inv.node and _dotted(n.func) and _tail(_dotted(n.func)) == inv.callable
               for n in ast.walk(other)):
            return facts, "the call is compared with another call, not with a value"
        try:
            env = {**self.module_env, **self.params}
            value = python_value(other, {k: v for k, v in env.items() if k not in self.unresolved}, self.modules)
        except Unresolved as exc:
            return facts, f"the compared operand {ast.unparse(other)} has no established value ({exc})"
        kind = {ast.Eq: "equals", ast.NotEq: "not_equals", ast.In: "in", ast.NotIn: "not_in",
                ast.Is: "equals", ast.IsNot: "not_equals"}.get(type(op))
        if kind is None or (isinstance(op, (ast.Is, ast.IsNot)) and value is not None):
            return facts, f"the comparison {type(op).__name__} is not supported"
        return facts + [Fact(kind, value, ast.unparse(test))], ""


class _NotPrimitive:
    pass


_NOT_PRIMITIVE = _NotPrimitive()


def _segment(source: str, node: ast.AST) -> str:
    return re.sub(r"\s*\n\s*", " ", ast.get_source_segment(source, node) or ast.unparse(node)).strip()


def _only_call(stmt: ast.stmt, call: ast.Call) -> bool:
    """The statement makes no other call than ``call`` (constructors of literal values aside)."""
    for node in ast.walk(stmt):
        if isinstance(node, ast.Call) and node is not call:
            try:
                python_value(node)
            except Unresolved:
                return False
    return True


def _may_leave(stmt: ast.stmt) -> bool:
    """Can this statement end the test early without failing it (return, skip) or route around what follows?"""
    for node in ast.walk(stmt):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(node, (ast.Return, ast.Break, ast.Continue)):
            return True
        if isinstance(node, ast.Raise) and not isinstance(stmt, ast.Raise):
            return True
        if isinstance(node, ast.Call) and _tail(_dotted(node.func)) in _SKIP_CALLS:
            return True
    return False


# ----------------------------------------------------------------------------------------------- run-time report
@dataclass
class Observed:
    """What pytest's failure report shows about one call of the test statement."""

    callable: str
    args: list[Any] | None
    outcome: str  # "returned" or "raised"
    value: Any = None
    exception: str | None = None
    source: str = ""


@dataclass
class FailureReport:
    line: int | None
    kind: str  # assertion | missing_exception | exception | unknown
    exception: str | None
    header: dict[str, str] = field(default_factory=dict)
    operands: list[str] | None = None
    ops: list[str] | None = None
    where: list[Observed] = field(default_factory=list)
    callee: tuple[str, str] | None = None  # (function name, "path:line") of the frame below the test frame
    caret: str | None = None
    notes: list[str] = field(default_factory=list)


def _e_lines(trace: str) -> list[str]:
    return [ln[1:].strip() for ln in trace.splitlines() if ln.startswith("E ") or ln == "E"]


def _value(text: str) -> Any:
    if "..." in text:
        raise Unresolved("pytest truncated this value")
    return python_value(_OBJ_REPR.sub(lambda m: m.group(1).rsplit(".", 1)[-1], text))


def _where(line: str) -> Observed | None:
    m = re.match(r"^\+\s*(?:where|and)\s+(.*)$", line)
    if not m:
        return None
    text = _OBJ_REPR.sub(lambda mm: mm.group(1).rsplit(".", 1)[-1], m.group(1))
    for pos in [x.start() for x in re.finditer(r" = ", text)]:
        left, right = text[:pos], text[pos + 3:]
        try:
            call = ast.parse(right, mode="eval").body
            value = _value(left)
        except (SyntaxError, Unresolved):
            continue
        if not isinstance(call, ast.Call) or not _dotted(call.func):
            continue
        try:
            args = [python_value(a) for a in call.args] if not call.keywords else None
        except Unresolved:
            args = None
        return Observed(_tail(_dotted(call.func)), args, "returned", value, source="pytest where line: " + line)
    return None


def read_failure(trace: str, message: str, failure_type: str | None, test_file: str, location: str | None) -> FailureReport:
    line = int(location.rsplit(":", 1)[1]) if location and location.rsplit(":", 1)[-1].isdigit() else None
    simple = (failure_type or "").rsplit(".", 1)[-1] or None
    report = FailureReport(line, "unknown", simple)
    head = trace.split("\n\n", 1)[0]
    for ln in head.splitlines():
        if ln[:1].isspace() or ln.startswith(("E ", ">")):
            break
        for name, value in re.findall(r"(?:^|,\s*)([A-Za-z_]\w*) = (.*?)(?=,\s*[A-Za-z_]\w* = |$)", ln.strip()):
            report.header[name] = value.strip()
    elines = _e_lines(trace)
    if "DID NOT RAISE" in message or any("DID NOT RAISE" in x for x in elines[:3]):
        report.kind = "missing_exception"
    elif simple == "AssertionError":
        report.kind = "assertion"
        for x in elines:
            body = x.split("AssertionError: ", 1)[1] if x.startswith("AssertionError: assert ") else x
            if body.startswith("assert "):
                try:
                    expr = ast.parse(body[len("assert "):], mode="eval").body
                except SyntaxError:
                    report.notes.append("the failing comparison in the report does not parse")
                    break
                if isinstance(expr, ast.Compare):
                    report.ops = [type(o).__name__ for o in expr.ops]
                    report.operands = [ast.get_source_segment(body[len("assert "):], n) or ast.unparse(n)
                                       for n in [expr.left, *expr.comparators]]
                break
        report.where = [w for w in (_where(x) for x in elines) if w]
    elif simple:
        report.kind = "exception"
    report.callee, report.caret = _callee(trace, test_file, line)
    return report


def _callee(trace: str, test_file: str, line: int | None) -> tuple[tuple[str, str] | None, str | None]:
    """The function and frame directly below the test statement, and the expression pytest underlined in it."""
    lines = trace.splitlines()
    name = test_file.rsplit("/", 1)[-1]
    idx = next((i for i, ln in enumerate(lines) if (m := _FRAME_LOCATION.match(ln)) and m.group(1).replace("\\", "/")
                .rsplit("/", 1)[-1] == name and line is not None and int(m.group(2)) == line), None)
    if idx is None:
        return None, None
    caret = None
    for j in range(idx - 1, -1, -1):
        if lines[j].startswith(">"):
            if j + 1 < len(lines) and re.fullmatch(r"\s*\^+\s*", lines[j + 1]):
                start = len(lines[j + 1]) - len(lines[j + 1].lstrip())
                caret = lines[j][start:start + len(lines[j + 1].strip())]
            break
    rest = lines[idx + 1:]
    k = 0
    while k < len(rest) and (not rest[k].strip() or _SEPARATOR.match(rest[k])):
        k += 1
    if k >= len(rest):
        return None, caret
    m = _FRAME_SHORT.match(rest[k])
    if m:
        return (m.group(3), f"{m.group(1).replace(chr(92), '/')}:{m.group(2)}"), caret
    func = None
    for ln in rest[k:]:
        if _SEPARATOR.match(ln):
            break
        d = _DEF.match(ln)
        if d and func is None:
            func = d.group(1)
        loc = _FRAME_LOCATION.match(ln)
        if loc and not ln.startswith((" ", ">", "E")):
            return ((func, f"{loc.group(1).replace(chr(92), '/')}:{loc.group(2)}") if func else None), caret
    return None, caret
