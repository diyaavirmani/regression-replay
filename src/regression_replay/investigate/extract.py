"""Deterministic scenario extraction from untrusted text.

Reports, comments, linked source lines and the PR's own test tables are *parsed* (regular expressions,
``ast.parse`` and literal evaluation of constant nodes); nothing is ever executed. Each extracted value keeps
its provenance: ``reported`` when the source states it, ``inferred`` when a generic rule filled a gap (the
rule is named), ``derived`` when it was computed. Anything the safe templates cannot express is kept and
labelled unsupported, so the report can say what did not run and why.
"""
from __future__ import annotations

import ast
import re
import shlex
import textwrap
from dataclasses import asdict, dataclass, field

from .ingest import Document
from .invocations import Invocation, matches_option, option_names
from .invocations import parse as parse_invocations
from .models import Fact, Scenario
from .version_text import (BAD, NEGATOR, PHRASE_BREAK, TagIndex, blank, classify, environment_versions, index,
                           merge_evidence, sentence_spans)
from .version_text import versions_in as _versions_in

FENCE = re.compile(r"```[ \t]*([\w+-]*)[^\n]*\n(.*?)```", re.S)
INLINE = re.compile(r"`([^`\n]{1,200})`")
SHA40 = re.compile(r"\b[0-9a-f]{40}\b")
EXCEPTION_NAME = re.compile(r"\b([A-Z][A-Za-z]+(?:Error|Exception))\b")
MAINTAINER = {"MEMBER", "OWNER", "COLLABORATOR"}

# Disputes: the maintainer says the reported usage is unsupported or the behaviour is intended. Phrases that assert
# intent ("intended behaviour", "works as designed", "is expected") count only when no negation precedes them in
# the same clause: "This is not intended behaviour" agrees that it is a bug.
DISPUTE_FIXED = re.compile(r"(?i)\b(never (?:been )?(?:intended|supported|valid|meant)|not (?:a bug|supported|meant to|intended to)|"
                           r"won'?t fix|unsupported usage)")
DISPUTE_INTENT = re.compile(r"(?i)\b(works? as (?:intended|designed)|by design|(?:this|that) (?:behaviou?r )?is (?:now )?expected|"
                            r"(?<!un)intended behaviou?r|expected behaviou?r now)")
CONFIRM = re.compile(r"(?i)\b(thanks for the (?:clear )?report|we will (?:work on|fix|look into)|(?:is|this is|that'?s) (?:a|indeed a) bug|"
                     r"(?:still|is) broken in|not intended behaviou?r|unintended|confirm(?:ed)? (?:the|this) (?:bug|issue|regression))")
FIXED_CLAIM = re.compile(r"(?i)\b(?:fixed|resolved|addressed|closed) (?:by|in|with|via) #(\d+)|#(\d+) (?:should|will) fix|"
                         r"\b(?:fixed|resolved|addressed|closed) (?:by|in|with|via) https://github\.com/[\w.-]+/[\w.-]+/pull/(\d+)")
FIXED_UNSPECIFIED = re.compile(r"(?i)\b(?:pretty sure we fixed|we(?:'ve| have)? (?:already )?fixed|(?:has|have) been fixed|"
                               r"(?:was|is|got) (?:already )?fixed|should be fixed|update to the latest version)")
FIXED_IN_VERSION = re.compile(r"(?i)\bfixed (?:in|since|as of|with) (?:version |release )?v?(\d+\.\d+(?:\.\d+)?)")
ISSUE_REF = r"(?:#(\d+)|https://github\.com/[\w.-]+/[\w.-]+/issues/(\d+))"
DUPLICATE = re.compile(rf"(?i)(?:same (?:issue|problem|bug|root cause)(?: that causes| as)?|duplicate (?:of|to)|dupe of|"
                       rf"duplicates|closing in favou?r of|tracked in|superseded by)\s+{ISSUE_REF}|"
                       rf"{ISSUE_REF}[^.\n]{{0,40}}?\b(?:explains|describes|reports|is) the same")
CONTRADICT = re.compile(r"(?i)\b(it is not|it'?s not fixed|not fixed|still (?:happens|occurs|broken|fails|reproduces)|"
                        r"(?:does not|doesn'?t) contain (?:that|the|this) fix|"
                        r"(?:tried|tested) (?:it )?(?:on |against |with )?`?main)")
NOT_GIVEN = re.compile(r"(?i)without (?:any )?(?:argument|arguments|the (?:flag|option))|not specified|is unset|"
                       r"not (?:given|passed|present|provided)|called without|when it is not")
OUTPUT_LINE = re.compile(r"^\s*(?:[\w ]*?\b)?([A-Za-z_]\w*)\s*(?::|=(?!=))\s*(.+?)\s*(?:<class '(\w+)'>)?\s*$")
INLINE_ASSIGN = re.compile(r"^([A-Za-z_]\w*)\s*=\s*(.+)$")
# Reports abbreviate 24-hex-digit identifiers (MongoDB ObjectIds and similar) in tables, so a record's full
# identifier is blanked before its table row is looked up. Any such identifier, not one copied from a benchmark.
OBJECT_ID = re.compile(r'"[0-9a-fA-F]{24}"')
# Report text is hostile input: literal_eval raises TypeError for {[1]: 2} and RecursionError/MemoryError for very
# deep expressions. Each is "not a literal we can use", never a crash.
LITERAL_ERRORS = (ValueError, SyntaxError, TypeError, MemoryError, RecursionError)

NEUTRAL_KWARGS = {"help", "metavar", "hidden", "show_envvar", "show_choices"}  # documentation only
CLICK_TYPE_NAMES = {"str": "str", "int": "int", "float": "float", "bool": "bool",
                    "STRING": "str", "INT": "int", "FLOAT": "float", "BOOL": "bool"}
CLICK_KWARGS = {"is_flag", "flag_value", "default", "type", "multiple", "count", "required", "show_default"}
DELTA_ARGS = ["days", "seconds", "microseconds", "milliseconds", "minutes", "hours", "weeks"]
MAX_SCENARIOS_PER_ISSUE = 6


class Unsupported(ValueError):
    pass


@dataclass
class OptionConfig:
    decls: list[str]
    kwargs: dict
    dest: str
    code: str
    dropped: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)


@dataclass
class CallConfig:
    module: str
    function: str
    args: list
    kwargs: dict
    clock: str | None
    code: str
    observed: dict | None = None   # {"value": ...} or {"exception": ...} stated next to the call
    expected: dict | None = None   # {"value": ...} from a test assertion
    unsupported: list[str] = field(default_factory=list)


@dataclass
class Claim:
    version: str
    subject: str
    value: object = None
    type_name: str | None = None
    quote: str = ""
    source_url: str = ""


# ------------------------------------------------------------------ small parsers
def code_blocks(text: str) -> list[tuple[str, str]]:
    return [(m.group(1).lower(), m.group(2)) for m in FENCE.finditer(text or "")]


def _strip_quotes(text: str) -> str:
    return "\n".join(line for line in (text or "").splitlines() if not line.lstrip().startswith(">"))


def parse_snippet(code: str) -> ast.Module | None:
    """Parse a Python fragment without running it. Accepts bare decorators and a call ending with a comma."""
    src = textwrap.dedent(code).strip()
    if not src or any(line.lstrip().startswith(("$ ", "% ", "C:\\")) for line in src.splitlines()[:3]):
        return None
    candidates = [src, src.rstrip(",")]
    if src.lstrip().startswith("@"):
        candidates.append(src + "\ndef _rr_placeholder():\n    pass\n")
    for c in candidates:
        try:
            return ast.parse(c)
        except LITERAL_ERRORS:
            continue
    return None


def _const(node):
    """Literal value of a constant expression (numbers with + - *, strings, None, booleans, tuples/lists)."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _const(node.operand)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):
        a, b = _const(node.left), _const(node.right)
        if all(isinstance(x, int) and not isinstance(x, bool) for x in (a, b)):
            out = a + b if isinstance(node.op, ast.Add) else a - b if isinstance(node.op, ast.Sub) else a * b
            if abs(out) <= 10**12:
                return out
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_const(e) for e in node.elts]
    raise Unsupported(f"not a literal: {ast.unparse(node)[:60]}")


def _dotted(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _dotted(node.value) + "." + node.attr
    return ""


def option_dest(decls: list[str], explicit: str | None) -> str:
    if explicit:
        return explicit
    names = [d.split("/")[0] for d in decls]
    longest = max(names, key=lambda n: (n.startswith("--"), len(n)))
    return longest.lstrip("-").replace("-", "_").lower()


def click_options(code: str) -> list[OptionConfig]:
    tree = parse_snippet(code)
    if tree is None:
        return []
    found: list[OptionConfig] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and _dotted(node.func) in ("click.option", "option")):
            continue
        decls, dest, unsupported, dropped, kwargs = [], None, [], [], {}
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if arg.value.startswith("-"):
                    decls.append(arg.value)
                elif dest is None:
                    dest = arg.value
            else:
                unsupported.append(f"non-literal declaration {ast.unparse(arg)[:40]}")
        for kw in node.keywords:
            if kw.arg is None:
                unsupported.append("**kwargs expansion")
            elif kw.arg in NEUTRAL_KWARGS:
                dropped.append(kw.arg)
            elif kw.arg == "type":
                name = _dotted(kw.value).split(".")[-1]
                if name in CLICK_TYPE_NAMES:
                    kwargs["type"] = CLICK_TYPE_NAMES[name]
                else:
                    unsupported.append(f"type={ast.unparse(kw.value)[:40]} (only str, int, float and bool are supported)")
            elif kw.arg not in CLICK_KWARGS:
                unsupported.append(f"{kw.arg}= is not supported by the click_option template")
            else:
                try:
                    kwargs[kw.arg] = _const(kw.value)
                except (Unsupported, RecursionError, MemoryError):
                    unsupported.append(f"{kw.arg}={ast.unparse(kw.value)[:40]} is not a literal")
        if not decls:
            continue
        found.append(OptionConfig(decls=decls, kwargs=kwargs, dest=option_dest(decls, dest),
                                  code=ast.unparse(node)[:400], dropped=dropped, unsupported=unsupported))
    dests = [o.dest for o in found]
    for o in found:
        if dests.count(o.dest) > 1:
            o.unsupported.append(f"shares the destination {o.dest!r} with another option (the template runs one option)")
    return found


# ------------------------------------------------------------------ package calls
class _Values:
    """Turn argument AST nodes into template values. ``now`` names a variable bound to the frozen clock."""

    def __init__(self, dt_aliases: set[str], now_names: set[str]):
        self.dt = dt_aliases
        self.now = now_names

    def _ctor(self, node) -> tuple[str, ast.Call] | None:
        if not isinstance(node, ast.Call):
            return None
        name = _dotted(node.func)
        for kind in ("timedelta", "datetime", "date"):
            if name in {kind, *(f"{a}.{kind}" for a in self.dt)} or name.endswith(f"datetime.{kind}"):
                return kind, node
        return None

    def delta(self, node) -> dict:
        kind = self._ctor(node)
        negate = False
        if kind is None and isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            kind, negate = self._ctor(node.operand), True
        if kind is None or kind[0] != "timedelta":
            raise Unsupported("expected a timedelta")
        call = kind[1]
        out: dict[str, int] = {}
        for name, arg in zip(DELTA_ARGS, call.args, strict=False):
            out[name] = _const(arg)
        for kw in call.keywords:
            if kw.arg not in DELTA_ARGS:
                raise Unsupported(f"timedelta({kw.arg}=)")
            out[kw.arg] = _const(kw.value)
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in out.values()):
            raise Unsupported("timedelta values must be integers")
        return {k: (-v if negate else v) for k, v in out.items()} or {"seconds": 0}

    def value(self, node) -> dict:
        if isinstance(node, ast.Call) and _dotted(node.func) == "float" and len(node.args) == 1 and not node.keywords \
                and isinstance(node.args[0], ast.Constant) and str(node.args[0].value).lower() in ("inf", "-inf", "nan", "infinity", "-infinity"):
            raw = str(node.args[0].value).lower().replace("infinity", "inf")
            return {"float": raw}
        if isinstance(node, ast.Name) and node.id in self.now:
            return {"clock_offset": {"seconds": 0}}
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)) and \
                isinstance(node.left, ast.Name) and node.left.id in self.now:
            d = self.delta(node.right)
            return {"clock_offset": {k: (-v if isinstance(node.op, ast.Sub) else v) for k, v in d.items()}}
        ctor = self._ctor(node)
        if ctor and ctor[0] == "timedelta" or (isinstance(node, ast.UnaryOp) and self._ctor(node.operand)):
            return {"timedelta": self.delta(node)}
        if ctor and ctor[0] in ("datetime", "date"):
            if ctor[1].keywords:
                raise Unsupported(f"{ctor[0]}() with keyword arguments")
            parts = [_const(a) for a in ctor[1].args]
            if not all(isinstance(p, int) and not isinstance(p, bool) for p in parts):
                raise Unsupported(f"{ctor[0]}() arguments must be integers")
            return {ctor[0]: parts}
        return {"lit": _const(node)}


def _imports(tree: ast.Module, package: str) -> tuple[set[str], dict[str, str], set[str]]:
    """Aliases for the package, names imported from it, and aliases for the datetime module."""
    pkg_aliases, from_names, dt_aliases = {package}, {}, {"dt", "datetime"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name == package or a.name.startswith(package + "."):
                    pkg_aliases.add(a.asname or a.name)
                if a.name == "datetime":
                    dt_aliases.add(a.asname or "datetime")
        elif isinstance(node, ast.ImportFrom) and node.module and (node.module == package or node.module.startswith(package + ".")):
            for a in node.names:
                from_names[a.asname or a.name] = f"{node.module}.{a.name}"
    return pkg_aliases, from_names, dt_aliases


def _target(call: ast.Call, package: str, pkg_aliases: set[str], from_names: dict[str, str]) -> tuple[str, str] | None:
    name = _dotted(call.func)
    if name in from_names:
        full = from_names[name]
    elif "." in name and name.split(".")[0] in pkg_aliases:
        full = package + name[len(name.split(".")[0]):]
    else:
        return None
    module, _, function = full.rpartition(".")
    if not module or function.startswith("_"):
        return None
    return module, function


def _call_config(call: ast.Call, target: tuple[str, str], values: _Values, clock: str | None, code: str) -> CallConfig:
    cfg = CallConfig(module=target[0], function=target[1], args=[], kwargs={}, clock=clock, code=code[:300])
    try:
        cfg.args = [values.value(a) for a in call.args]
        cfg.kwargs = {kw.arg: values.value(kw.value) for kw in call.keywords if kw.arg}
        if any(kw.arg is None for kw in call.keywords):
            cfg.unsupported.append("**kwargs expansion")
    except (Unsupported, RecursionError, MemoryError) as exc:
        cfg.unsupported.append(str(exc))
    if any("clock_offset" in v for v in [*cfg.args, *cfg.kwargs.values()]) and not clock:
        cfg.unsupported.append("relative to the current time but no clock is stated")
    return cfg


def repl_calls(code: str, package: str, clock: str | None = None) -> list[CallConfig]:
    """``>>> pkg.func(...)`` lines from an interactive transcript; the next output line is the observed value."""
    lines = code.splitlines()
    statements = "\n".join(line[4:] for line in lines if line.startswith((">>> ", "... ")))
    tree = parse_snippet(statements) or ast.Module(body=[], type_ignores=[])
    pkg_aliases, from_names, dt_aliases = _imports(tree, package)
    values = _Values(dt_aliases, set())
    out = []
    for i, line in enumerate(lines):
        if not line.startswith(">>> "):
            continue
        node = parse_snippet(line[4:])
        if node is None or not node.body or not isinstance(node.body[0], ast.Expr) or not isinstance(node.body[0].value, ast.Call):
            continue
        target = _target(node.body[0].value, package, pkg_aliases, from_names)
        if target is None:
            continue
        cfg = _call_config(node.body[0].value, target, values, clock, line[4:])
        following = []
        for nxt in lines[i + 1:]:
            if nxt.startswith(">>> "):
                break
            following.append(nxt)
        exc = next((m.group(1) for t in following for m in [re.match(r"^(\w+(?:Error|Exception))\b", t.strip())] if m), None)
        if exc:
            cfg.observed = {"exception": exc}
        elif following and following[0].strip():
            try:
                cfg.observed = {"value": ast.literal_eval(following[0].strip())}
            except LITERAL_ERRORS:
                pass
        out.append(cfg)
    return out


ARROW = re.compile(r"^\s*([A-Za-z_]\w*)\s+(\S+)\s*->\s*(.+?)\s*$")


def arrow_claims(text: str) -> dict[tuple[str, str], dict]:
    """Output lines of the form ``function input -> result`` (result is a literal or an exception name)."""
    out: dict[tuple[str, str], dict] = {}
    for _, code in code_blocks(text):
        for line in code.splitlines():
            m = ARROW.match(line)
            if not m:
                continue
            fn, arg, result = m.groups()
            exc = re.match(r"^([A-Z]\w*(?:Error|Exception))\b", result)
            try:
                value = {"exception": exc.group(1)} if exc else {"value": ast.literal_eval(result)}
            except LITERAL_ERRORS:
                continue
            for rendered in _arg_renderings(arg):
                out[(fn, rendered)] = value
    return out


def _arg_renderings(arg: str) -> list[str]:
    low = arg.lower()
    if low in ("inf", "-inf", "nan"):
        return [repr([{"float": low}])]
    try:
        return [repr([{"lit": ast.literal_eval(arg)}])]
    except LITERAL_ERRORS:
        return []


def script_calls(code: str, package: str, clock: str | None = None, limit: int = 8) -> list[CallConfig]:
    """Package calls in a script: expression statements (a following ``# literal`` comment is the observed
    result) and calls inside literal ``for`` loops (unrolled over the literal tuples, at most two levels)."""
    tree = parse_snippet(code)
    if tree is None:
        return []
    pkg_aliases, from_names, dt_aliases = _imports(tree, package)
    values = _Values(dt_aliases, set())
    lines = textwrap.dedent(code).strip().splitlines()
    out: list[CallConfig] = []

    def comment_after(node) -> dict | None:
        nxt = lines[node.end_lineno] if node.end_lineno and node.end_lineno < len(lines) else ""
        m = re.match(r"^\s*#\s*(.+?)(?:\s+<--.*)?$", nxt)
        if not m:
            return None
        try:
            return {"value": ast.literal_eval(m.group(1).strip())}
        except LITERAL_ERRORS:
            exc = re.match(r"^([A-Z]\w*(?:Error|Exception))\b", m.group(1).strip())
            return {"exception": exc.group(1)} if exc else None

    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            target = _target(node.value, package, pkg_aliases, from_names)
            if target:
                cfg = _call_config(node.value, target, values, clock, ast.unparse(node.value))
                cfg.observed = comment_after(node)
                out.append(cfg)
        elif isinstance(node, ast.For):
            out += _unroll(node, {}, package, pkg_aliases, from_names, values, clock, depth=0)
    return out[:limit]


def _unroll(loop: ast.For, env: dict, package, pkg_aliases, from_names, values, clock, depth: int) -> list[CallConfig]:
    if depth > 1 or not isinstance(loop.target, ast.Name) or not isinstance(loop.iter, (ast.Tuple, ast.List)):
        return []
    out = []
    for item in loop.iter.elts:
        scope = {**env, loop.target.id: item}
        nodes = []
        for stmt in loop.body:
            if isinstance(stmt, ast.For):
                out += _unroll(stmt, scope, package, pkg_aliases, from_names, values, clock, depth + 1)
            else:
                nodes += list(ast.walk(stmt))
        for stmt in nodes:
            if isinstance(stmt, ast.Call) and isinstance(stmt.func, ast.Name) and stmt.func.id in scope:
                func = scope[stmt.func.id]
                call = ast.Call(func=func, args=[scope.get(a.id, a) if isinstance(a, ast.Name) else a for a in stmt.args], keywords=[])
                target = _target(call, package, pkg_aliases, from_names)
                if target:
                    out.append(_call_config(call, target, values, clock, ast.unparse(call)))
    uniq = {}
    for c in out:
        uniq.setdefault((c.function, repr(c.args)), c)
    return list(uniq.values())


def parametrize_cases(test_source: str, added_lines: set[int], package: str, controls: int = 2) -> tuple[list[CallConfig], list[CallConfig]]:
    """Cases from ``@pytest.mark.parametrize`` tables whose test body is ``assert pkg.f(...) == expected``.
    Rows on lines the PR added are returned as cases; up to ``controls`` unchanged rows per table as controls."""
    tree = parse_snippet(test_source)
    if tree is None:
        return [], []
    pkg_aliases, from_names, dt_aliases = _imports(tree, package)
    strings = {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
               and isinstance(n.value.value, str) for t in n.targets if isinstance(t, ast.Name)}
    module_clock, now_names = None, set()
    for n in tree.body:  # with freeze_time(X): NOW = dt.datetime.now()
        if isinstance(n, ast.With) and n.items and isinstance(n.items[0].context_expr, ast.Call) and \
                _dotted(n.items[0].context_expr.func).endswith("freeze_time") and n.items[0].context_expr.args:
            arg = n.items[0].context_expr.args[0]
            module_clock = strings.get(arg.id) if isinstance(arg, ast.Name) else getattr(arg, "value", None)
            for s in n.body:
                if isinstance(s, ast.Assign) and isinstance(s.value, ast.Call) and _dotted(s.value.func).endswith("datetime.now") \
                        and not s.value.args and not s.value.keywords:
                    now_names |= {t.id for t in s.targets if isinstance(t, ast.Name)}
    values = _Values(dt_aliases, now_names)
    cases, ctrl = [], []
    for fn in [n for n in tree.body if isinstance(n, ast.FunctionDef)]:
        names, rows, clock = None, None, None
        for dec in fn.decorator_list:
            if isinstance(dec, ast.Call) and _dotted(dec.func).endswith("parametrize") and len(dec.args) >= 2 and \
                    isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[1], (ast.List, ast.Tuple)):
                names, rows = [s.strip() for s in dec.args[0].value.split(",")], dec.args[1].elts
            if isinstance(dec, ast.Call) and _dotted(dec.func).endswith("freeze_time") and dec.args:
                arg = dec.args[0]
                clock = strings.get(arg.id) if isinstance(arg, ast.Name) else getattr(arg, "value", None)
        body = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        if not names or len(body) != 1 or not isinstance(body[0], ast.Assert):
            continue
        test = body[0].test
        if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
                and isinstance(test.left, ast.Call) and isinstance(test.comparators[0], ast.Name)):
            continue
        target = _target(test.left, package, pkg_aliases, from_names)
        if target is None or test.comparators[0].id not in names:
            continue
        clock = _iso_clock(clock or (module_clock if now_names else None))
        if not any(any(line in added_lines for line in range(r.lineno, (r.end_lineno or r.lineno) + 1)) for r in rows):
            continue  # controls come only from tables the PR changed
        kept_controls = 0
        for row in rows:
            if not isinstance(row, ast.Tuple) or len(row.elts) != len(names):
                continue
            added = any(line in added_lines for line in range(row.lineno, (row.end_lineno or row.lineno) + 1))
            if not added and kept_controls >= controls:
                continue
            bound = dict(zip(names, row.elts, strict=False))
            call = ast.Call(func=test.left.func, args=[bound.get(a.id, a) if isinstance(a, ast.Name) else a for a in test.left.args],
                            keywords=[ast.keyword(arg=k.arg, value=bound.get(k.value.id, k.value) if isinstance(k.value, ast.Name) else k.value)
                                      for k in test.left.keywords])
            cfg = _call_config(call, target, values, clock, f"{fn.name}: {ast.unparse(row)}")
            try:
                cfg.expected = {"value": _const(bound[test.comparators[0].id])}
            except (Unsupported, RecursionError, MemoryError):
                cfg.unsupported.append("expected value is not a literal")
            if added:
                cases.append(cfg)
            elif not cfg.unsupported:
                ctrl.append(cfg)
                kept_controls += 1
    return cases, ctrl


def _iso_clock(value: str | None) -> str | None:
    if not value:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}:\d{2}))?", value)
    return f"{m.group(1)}T{m.group(2) or '00:00:00'}" if m else None


def added_line_numbers(patch: str) -> set[int]:
    lines, new = set(), 0
    for line in (patch or "").splitlines():
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)", line)
        if m:
            new = int(m.group(1))
            continue
        if line.startswith("+") and not line.startswith("+++"):
            lines.add(new)
            new += 1
        elif not line.startswith("-"):
            new += 1
    return lines


# ------------------------------------------------------------------ versions, claims, stances
def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n{2,}|\n(?=[-*#])", text or "") if s.strip()]


def versions_in(text: str, tags, own=()) -> list[str]:
    """Repository tags a text names (``0.15.0`` finds the tag ``v0.15.0``); other products' versions are excluded."""
    return _versions_in(text, tags, own)


def classify_versions(text: str, tags, url: str, own=(), role: str | None = None,
                      created_at: str | None = None) -> tuple[list[str], list[str], list[Fact]]:
    """Which tagged versions a text calls bad and good, each read in its own clause (see version_text.py)."""
    bad, good, facts, _ = classify(text, tags, url, own, role, created_at)
    return bad, good, facts


def _typed(text: str, type_name: str | None):
    text = text.strip().strip("`")
    try:
        value = ast.literal_eval(text)
    except LITERAL_ERRORS:
        value = text
    if type_name == "str" and not isinstance(value, str):
        value = text
    return value, type_name or type(value).__name__


def claims(doc: Document, tags, subjects: set[str], own=()) -> list[Claim]:
    """Values a report states for a subject on a version: ``name: value <class 'T'>`` lines in an output block
    introduced by a sentence naming the version, and inline ``name=value`` next to a version in one clause."""
    out: list[Claim] = []
    text = doc.text or ""
    for m in FENCE.finditer(text):
        before = [line for line in text[max(0, m.start() - 300):m.start()].splitlines() if line.strip()]
        intro = versions_in(before[-1], tags, own) if before else []
        if len(intro) != 1:
            continue
        for line in m.group(2).splitlines():
            om = OUTPUT_LINE.match(line)
            if om and om.group(1) in subjects:
                value, tname = _typed(om.group(2), om.group(3))
                out.append(Claim(version=intro[0], subject=om.group(1), value=value, type_name=tname,
                                 quote=line.strip()[:200], source_url=doc.source.url))
    clean = re.sub(FENCE, " ", text)
    for sentence in _sentences(clean):
        for clause in re.split(r",\s*but\s+|;\s*", sentence):
            vs = versions_in(clause, tags, own)
            if len(vs) != 1:
                continue
            for code in INLINE.findall(clause):
                am = INLINE_ASSIGN.match(code.strip())
                if am and am.group(1) in subjects:
                    value, tname = _typed(am.group(2), None)
                    out.append(Claim(version=vs[0], subject=am.group(1), value=value, type_name=tname,
                                     quote=clause.strip()[:200], source_url=doc.source.url))
    return out


def author_role(doc: Document, reporter: str = "", is_body: bool = False) -> str:
    """reporter | maintainer | other_user | external (a linked file, not anyone's text in the thread)."""
    if doc.source.kind == "commit":
        return "external"
    if is_body:
        return "reporter"
    if doc.source.author_association in MAINTAINER:
        return "maintainer"
    if reporter and doc.source.author == reporter:
        return "reporter"
    return "other_user"


def _dispute(text: str) -> re.Match | None:
    m = DISPUTE_FIXED.search(text)
    if m:
        return m
    for m in DISPUTE_INTENT.finditer(text):
        clause = max(text.rfind(c, 0, m.start()) for c in ".;!?\n") + 1
        if not NEGATOR.search(" ".join(text[clause:m.start()].split()[-4:])):
            return m
    return None


def _ref_number(groups) -> int | None:
    found = next((g for g in groups if g), None)
    return int(found) if found else None


def stance(doc: Document, reporter: str = "") -> dict:
    """What one comment says about the report, with who said it (``author_role``) and the exact quotes.
    Only maintainers' disputes change a scenario's expectation; every other signal is kept as data."""
    text = _strip_quotes(doc.text or "")
    fix_claims = []
    for m in FIXED_CLAIM.finditer(text):
        fix_claims.append({"pr": _ref_number(m.groups()), "version": None, "quote": m.group(0)[:200], "span": [m.start(), m.end()]})
    for m in FIXED_IN_VERSION.finditer(text):
        fix_claims.append({"pr": None, "version": m.group(1), "quote": m.group(0)[:200], "span": [m.start(), m.end()]})
    if not fix_claims and (m := FIXED_UNSPECIFIED.search(text)) and not NEGATOR.search(" ".join(text[:m.start()].split()[-3:])):
        fix_claims.append({"pr": None, "version": None, "quote": m.group(0)[:200], "span": [m.start(), m.end()]})
    duplicates = []
    for m in DUPLICATE.finditer(text):
        n = _ref_number(m.groups())
        if n is not None:
            duplicates.append({"number": n, "quote": m.group(0)[:200], "span": [m.start(), m.end()]})
    dispute, contra, confirm = _dispute(text), CONTRADICT.search(text), CONFIRM.search(text)
    return {"url": doc.source.url, "author": doc.source.author, "association": doc.source.author_association,
            "maintainer": doc.source.author_association in MAINTAINER, "author_role": author_role(doc, reporter),
            "created_at": doc.source.created_at,
            "disputes_expected": bool(dispute), "dispute_quote": dispute.group(0)[:200] if dispute else None,
            "fixed_by": [c["pr"] for c in fix_claims if c["pr"]], "fix_claims": fix_claims,
            "duplicate_of": list(dict.fromkeys(d["number"] for d in duplicates)), "duplicate_claims": duplicates,
            "contradicts_fix_claim": bool(contra), "contradiction_quote": contra.group(0)[:200] if contra else None,
            "confirms_bug": bool(confirm), "confirmation_quote": confirm.group(0)[:200] if confirm else None,
            "quote": (dispute or contra or re.search(r".{0,1}", text)).group(0)[:200],
            "quotes_text": [line.lstrip("> ").strip() for line in (doc.text or "").splitlines()
                            if line.lstrip().startswith(">") and len(line.strip()) > 8][:20]}


# ------------------------------------------------------------------ scenarios
PROBE_TEXT = "Diya"   # the explicit value of the explicit-value control for text options; never taken from a report
PROBE_INT, PROBE_FLOAT = 7, 2.5
MAX_CONTROLS = 3


def _grouped(options: list[OptionConfig]) -> list[OptionConfig]:
    """Options sharing one destination in a snippet form one (unsupported) configuration."""
    out: list[OptionConfig] = []
    by_dest: dict[str, OptionConfig] = {}
    for o in options:
        if o.dest in by_dest:
            g = by_dest[o.dest]
            g.decls = g.decls + o.decls
            g.code = (g.code + "\n" + o.code)[:400]
            g.unsupported = list(dict.fromkeys(g.unsupported + o.unsupported))
            continue
        by_dest[o.dest] = o
        out.append(o)
    return out


def _fact(field_name: str, value, basis: str, doc: Document, quote: str = "", **extra) -> Fact:
    return Fact(field=field_name, value=value, basis=basis, source_url=doc.source.url, quote=quote or "",
                created_at=doc.source.created_at or None, **extra)


def argv_shape(decls: list[str], argv: list[str]) -> str:
    """absent | flag_only | value | empty_value | repeated | other: how a command line uses the option."""
    names = option_names(decls)
    hits = [i for i, a in enumerate(argv) if a.split("=", 1)[0] in names]
    if not argv or not hits:
        return "absent" if not argv else "other"
    if len(hits) > 1:
        return "repeated"
    i = hits[0]
    if "=" in argv[i]:
        return "empty_value" if argv[i].endswith("=") else "value"
    nxt = argv[i + 1] if i + 1 < len(argv) else None
    if nxt is None or (nxt.startswith("-") and nxt != "-"):
        return "flag_only"
    return "empty_value" if nxt == "" else "value"


def _option_signature(o: OptionConfig, shape: str = "absent") -> dict:
    kw = o.kwargs
    style = "secondary" if any("/" in d for d in o.decls) else "flag" if kw.get("is_flag") or "flag_value" in kw else "value"
    def norm(key):
        if key not in kw:
            return "omitted"
        v = kw[key]
        return repr(v) if v is None or isinstance(v, bool) else type(v).__name__
    return {"template": "click_option", "style": style, "flag_value": norm("flag_value"), "default": norm("default"),
            "type": kw.get("type", "omitted"), "multiple": bool(kw.get("multiple")), "count": bool(kw.get("count")),
            "required": bool(kw.get("required")), "argv": shape}


def command_details(code: str, dest: str) -> dict:
    """The decorated command in a snippet that declares the option: its name, whether it also declares positional
    arguments, and, when its body is a single ``click.echo``/``print`` of an f-string around the option's value,
    the literal text before and after the value (so the template can print what the report's command prints)."""
    tree = parse_snippet(code)
    out: dict = {}
    if tree is None:
        return out
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name != "_rr_placeholder"]:
        decorators = [_dotted(d.func) if isinstance(d, ast.Call) else _dotted(d) for d in fn.decorator_list]
        if not any(d.endswith(("command", "group")) for d in decorators):
            continue
        out["function"] = fn.name
        out["has_arguments"] = any(d.endswith("argument") for d in decorators)
        body = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        if len(body) == 1 and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Call):
            call = body[0].value
            if _dotted(call.func) in ("click.echo", "echo", "print") and len(call.args) == 1 and not call.keywords:
                arg = call.args[0]
                parts = arg.values if isinstance(arg, ast.JoinedStr) else []
                vals = [v for v in parts if isinstance(v, ast.FormattedValue)]
                if len(vals) == 1 and isinstance(vals[0].value, ast.Name) and vals[0].value.id == dest and \
                        vals[0].conversion == -1 and vals[0].format_spec is None:
                    i = parts.index(vals[0])
                    lit = lambda xs: "".join(x.value for x in xs if isinstance(x, ast.Constant) and isinstance(x.value, str))  # noqa: E731
                    if all(isinstance(x, ast.Constant) for x in parts[:i] + parts[i + 1:]):
                        out["echo"] = {"prefix": lit(parts[:i]), "suffix": lit(parts[i + 1:])}
        return out
    return out


def command_names(codes: list[str]) -> set[str]:
    names = set()
    for code in codes:
        tree = parse_snippet(code)
        for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)] if tree else []:
            decorators = [_dotted(d.func) if isinstance(d, ast.Call) else _dotted(d) for d in fn.decorator_list]
            if any(d.endswith(("command", "group")) for d in decorators):
                names.add(fn.name)
                names.add(fn.name.replace("_", "-"))
    return names


def catted_sources(text: str) -> list[str]:
    """Python files a shell transcript prints with ``cat file.py`` (their lines up to the next prompt)."""
    out = []
    for _, body in code_blocks(text):
        grab = None
        for line in body.splitlines():
            if re.match(r"^\s*(?:\S*\s*)?(?:\$|%|❯|➜|»)\s+", line):
                if grab is not None:
                    out.append("\n".join(grab))
                grab = [] if re.search(r"(?:\$|%|❯|➜|»)\s+cat\s+\S+\.py\s*$", line) else None
                continue
            if grab is not None:
                grab.append(line)
        if grab:
            out.append("\n".join(grab))
    return out


def _probe(o: OptionConfig) -> str | None:
    """An explicit value for the explicit-value control, of the option's type, different from its default and
    flag value; None when the option takes no value."""
    kw = o.kwargs
    if kw.get("is_flag") or kw.get("count") or any("/" in d for d in o.decls) or kw.get("type") == "bool":
        return None
    kind = kw.get("type") or next((type(kw[k]).__name__ for k in ("flag_value", "default")
                                   if k in kw and kw[k] is not None and not isinstance(kw[k], bool)), "str")
    value = str(PROBE_INT) if kind == "int" else str(PROBE_FLOAT) if kind == "float" else PROBE_TEXT
    taken = {str(kw.get("default")), str(kw.get("flag_value"))}
    while value in taken:
        value += "2"
    return value


def _long_decl(decls: list[str]) -> str:
    longs = [d.split("/")[0] for d in decls if d.startswith("--")]
    return longs[0] if longs else decls[0].split("/")[0]


def _primary(invs: list[Invocation]) -> tuple[list[str], str] | None:
    """The reported command line that shows the problem, and why it was chosen. Never a substitute: when no
    reported command shows the problem and the report runs more than one distinct command, there is no primary."""
    groups: dict[tuple, list[Invocation]] = {}
    for inv in invs:
        groups.setdefault(tuple(inv.argv), []).append(inv)
    if not groups:
        return None

    def why(argv: tuple) -> tuple[int, str]:
        items = groups[argv]
        obs = [i for i in items if i.side == "observed"]
        exp = [i for i in items if i.side == "expected"]
        if obs and exp and {i.output for i in exp} - {i.output for i in obs}:
            return 3, "the report shows what it observed and what it expected for this command, and they differ"
        if len({i.output for i in obs if i.version}) > 1:
            return 3, "the report shows this command printing different output on different versions"
        if any(i.looks_failed for i in obs):
            return 2, "the report shows this command failing"
        return 0, ""
    ranked = sorted(groups, key=lambda a: (-why(a)[0], -len(groups[a])))
    best = ranked[0]
    if why(best)[0]:
        return list(best), why(best)[1]
    if len(groups) == 1:
        return list(best), "the only command line the report runs"
    return None


def _scenario_for_option(sid: str, title: str, perspective: str, docs: list[Document], subject_doc: Document,
                         o: OptionConfig, bad: list[str], good: list[str], version_facts: list[Fact],
                         issue_claims: list[Claim], role: str, origin: str, invocations: list[Invocation] = (),
                         details: dict | None = None, version_evidence: dict | None = None,
                         subject_role: str = "reporter") -> Scenario:
    details = details or {}
    sc = Scenario(id=sid, title=title, perspective=perspective, sources=list(dict.fromkeys(d.source.url for d in docs)))
    sc.component.append(_fact("api", "click.option", "derived", subject_doc, o.code[:200], role=subject_role))
    sc.configuration.append(_fact("option", {"decls": o.decls, "kwargs": o.kwargs}, "reported", subject_doc, o.code[:300],
                                  role=subject_role, interpretation="the option declaration as written (literal arguments only)"))
    usable, rejected = [], []
    for inv in invocations:
        ok, reasons = matches_option(inv, o.decls)
        (usable.append(inv) if ok else rejected.append({"argv": inv.argv, "quote": inv.quote, "reasons": reasons}))
    picked = _primary(usable)
    controls: list[dict] = []
    if picked is None:
        not_given = any(NOT_GIVEN.search(d.text or "") for d in docs)
        sc.actions.append(_fact("argv", [], "reported" if not_given else "inferred", subject_doc,
                                "the report describes running without the option" if not_given else
                                "rule: a default-value report is tested by invoking without the option",
                                role=subject_role if not_given else "agent"))
        primary = {"argv": [], "basis": "reported" if not_given else "inferred", "quote": sc.actions[-1].quote}
        if rejected and not usable:
            sc.missing.append("the reported command cannot be replayed with the single-option template: " +
                              "; ".join(r for x in rejected for r in x["reasons"])[:300])
    else:
        argv, reason = picked
        first = next(i for i in sorted(usable, key=lambda i: i.side != "observed") if i.argv == argv)
        shown = " ".join([first.program, *(shlex.quote(a) for a in argv)])
        sc.actions.append(Fact(field="argv", value=argv, basis="reported", source_url=first.source_url, quote=first.quote,
                               role=first.role, created_at=first.created_at, span=first.span,
                               interpretation=f"the command line the report runs ({shown}); the program name is dropped. "
                                              f"Chosen as the primary reproduction because {reason}"))
        primary = {"argv": argv, "basis": "reported", "quote": first.quote, "source_url": first.source_url,
                   "command": shown, "why": reason}
        for inv in usable:
            if inv.argv != argv:
                continue
            target = sc.expected if inv.side == "expected" else sc.observed
            label = "output" + (f" on {inv.version}" if inv.version else "")
            target.append(Fact(field=label, value={"argv": inv.argv, "output": inv.output, "marker": inv.marker},
                               basis="reported", source_url=inv.source_url, quote=inv.quote, role=inv.role,
                               created_at=inv.created_at, span=inv.span, version=inv.version,
                               interpretation=f"{inv.side} output of the command" + (f"; version: {inv.version_basis}"
                                                                                       if inv.version_basis else "")))
        seen = {tuple(argv)}
        for inv in usable:  # the report's other command lines are its own controls
            if tuple(inv.argv) in seen or len(controls) >= MAX_CONTROLS:
                continue
            seen.add(tuple(inv.argv))
            controls.append({"argv": inv.argv, "origin": "reported", "shape": argv_shape(o.decls, inv.argv),
                             "output": inv.output, "side": inv.side, "quote": inv.quote, "source_url": inv.source_url,
                             "why": "another command line the report runs with the same configuration"})
        shapes = {c["shape"] for c in controls} | {argv_shape(o.decls, argv)}
        if "absent" not in shapes and len(controls) < MAX_CONTROLS:
            controls.append({"argv": [], "origin": "generated", "shape": "absent",
                             "why": "the option left out: the default must not change"})
        probe = _probe(o)
        if probe is not None and "value" not in shapes and len(controls) < MAX_CONTROLS:
            controls.append({"argv": [_long_decl(o.decls), probe], "origin": "generated", "shape": "value",
                             "why": "the option with an explicit value (a fixed probe value, not from the report): "
                                    "an explicit value must still be used"})
    sc.reported_versions.extend(version_facts)
    mine = [c for c in issue_claims if c.subject == o.dest]
    for c in mine:
        where = "a version the report calls bad" if c.version in bad else \
            "a version the report calls good" if c.version in good else "a version the report names"
        sc.observed.append(Fact(field=f"value on {c.version}", value={"value": c.value, "type": c.type_name}, basis="reported",
                                source_url=c.source_url, quote=c.quote, version=c.version, role=subject_role,
                                interpretation=f"the value the report shows on {where}"))
    command = {k: v for k, v in {"function": details.get("function"), "echo": details.get("echo")}.items() if v}
    if picked is not None:
        first = next(i for i in usable if i.argv == picked[0])
        command["prog_name"] = _prog_name(first.program) or details.get("function")
    sc.extraction = {"template": "click_option", "option": asdict(o), "bad_versions": bad, "good_versions": good,
                     "claims": [asdict(c) for c in mine], "role": role, "origin": origin, "source_role": subject_role,
                     "primary": primary, "controls": controls, "command": command,
                     "invocations": [i.as_dict() for i in invocations][:12], "unusable_invocations": rejected[:6],
                     "version_evidence": version_evidence or {"status": "none", "needs_clarification": False}}
    sc.signature = _option_signature(o, argv_shape(o.decls, primary["argv"]))
    if o.dropped:
        sc.uncertainty.append("documentation-only arguments were dropped: " + ", ".join(o.dropped))
    if details.get("has_arguments"):
        sc.uncertainty.append("the report's command also declares positional arguments, which the single-option template "
                              "leaves out")
    if o.unsupported:
        sc.missing.append("the configuration uses features the safe template cannot express: " + "; ".join(o.unsupported))
        sc.questions.append("A maintainer-written regression test is needed for this configuration (" +
                            "; ".join(o.unsupported)[:160] + ").")
    if not bad:
        sc.missing.append("no version where the problem occurs is stated")
        sc.questions.append("Which release shows the problem?")
    if not good:
        sc.uncertainty.append("no version that behaved as expected is stated")
    if (version_evidence or {}).get("needs_clarification"):
        why = ("the report calls the same version both bad and good" if version_evidence["status"] == "conflicting" else
               "the report does not say which version is bad and which is good; the roles were inferred")
        sc.uncertainty.append(f"versions need clarification: {why}")
        sc.questions.append("Which version shows the problem, and which last worked?")
    return sc


def _prog_name(program: str) -> str | None:
    parts = program.split()
    if not parts:
        return None
    if len(parts) >= 2 and parts[1] == "-m":
        return program
    return parts[-1].rsplit("/", 1)[-1]


def _versions_for(docs: list[Document], tags, own, reporter: str, problem: bool) -> tuple[list[str], list[str], list[Fact], dict]:
    """Bad and good versions from the report body and the reporter's own follow-up comments (which may add or
    correct versions). When the text classifies none as bad, a problem report's environment section
    (``- Click version: 8.3.1``) names the version it was seen on."""
    body = docs[0]
    bad, good, facts, ev = classify(body.text, tags, body.source.url, own, "reporter", body.source.created_at or None)
    parts = [ev]
    for d in docs[1:]:
        if d.source.author != reporter or not reporter:
            continue
        b2, g2, f2, e2 = classify(d.text, tags, d.source.url, own, "reporter", d.source.created_at or None)
        for wrong, right in e2["corrections"].items():
            bad = [right if v == wrong else v for v in bad]
            good = [right if v == wrong else v for v in good]
        bad += [v for v in b2 if v not in bad + good]
        good += [v for v in g2 if v not in bad + good]
        facts += f2
        parts.append(e2)
    for tag, quote, span in environment_versions(body.text, tags, own) if problem else []:
        if tag in good or (tag in bad and any(f.version == tag and f.basis == "reported" for f in facts)):
            continue
        if bad and tag not in bad:
            continue  # the text already says where the problem is; the environment line does not add a version
        if tag in bad:  # an inferred role that the environment section states
            facts[:] = [f for f in facts if not (f.version == tag and f.basis == "inferred")]
        else:
            bad.append(tag)
        facts.append(Fact(field="bad_version", value=tag, basis="reported", source_url=body.source.url, quote=quote,
                          role="reporter", created_at=body.source.created_at or None, span=span, version=tag,
                          interpretation="the environment section of a problem report names the version it ran"))
        parts.append({"status": "reported", "needs_clarification": False, "conflicts": [], "ranges": [],
                      "corrections": {}, "foreign": []})
    ev = merge_evidence(parts)
    inferred = any(f.basis == "inferred" for f in facts if f.field in ("bad_version", "good_version"))
    if ev["status"] in ("inferred_only", "partly_inferred") and not inferred:
        ev = {**ev, "status": "reported", "needs_clarification": False}
    elif ev["status"] == "inferred_only" and any(f.basis == "reported" for f in facts):
        ev = {**ev, "status": "partly_inferred", "needs_clarification": False}
    return list(dict.fromkeys(bad)), list(dict.fromkeys(good)), facts, ev


def _transcript_versions(invs: list[Invocation], bad: list[str], good: list[str], facts: list[Fact], ev: dict) -> dict:
    """Versions a transcript itself shows: the same command failing on one version and working on another (or failing
    on the only version it names). Reported evidence; it replaces an inferred role for the same version and a
    disagreement with the text is a conflict."""
    groups: dict[tuple, list[Invocation]] = {}
    for inv in invs:
        if inv.side == "observed" and inv.version:
            groups.setdefault(tuple(inv.argv), []).append(inv)
    shown: dict[str, tuple[str, Invocation]] = {}
    for items in groups.values():
        failed = {i.version for i in items if i.looks_failed}
        if not failed:
            continue
        for i in items:
            side = "bad" if i.version in failed else "good"
            if i.version not in shown and not (side == "good" and i.looks_failed):
                shown[i.version] = (side, i)
    conflicts = list(ev.get("conflicts", []))
    for v, (side, inv) in shown.items():
        other = good if side == "bad" else bad
        mine = bad if side == "bad" else good
        opposite = "good" if side == "bad" else "bad"
        if v in other and any(f.version == v and f.basis == "reported" and f.field == f"{opposite}_version" for f in facts):
            conflicts.append(v)
            continue
        if v in other:
            other.remove(v)
        facts[:] = [f for f in facts if not (f.version == v and f.basis == "inferred")]
        if v not in mine:
            mine.append(v)
        facts.append(Fact(field=f"{side}_version", value=v, basis="reported", source_url=inv.source_url, quote=inv.quote,
                          role=inv.role, created_at=inv.created_at, span=inv.span, version=v,
                          interpretation=f"the transcript shows this command {'failing' if side == 'bad' else 'working'} on "
                                         f"{v} ({inv.version_basis})"))
    for v in conflicts:
        for lst in (bad, good):
            if v in lst:
                lst.remove(v)
    inferred = any(f.basis == "inferred" for f in facts if f.field in ("bad_version", "good_version"))
    reported = any(f.basis == "reported" for f in facts if f.field in ("bad_version", "good_version"))
    status = "conflicting" if conflicts else "partly_inferred" if inferred and reported else "inferred_only" if inferred \
        else "reported" if reported else "none"
    return {**ev, "status": status, "needs_clarification": status in ("conflicting", "inferred_only"),
            "conflicts": sorted(set(conflicts))}


# A comment scenario is unrelated to the report only on stated grounds: its own author (or a maintainer or the reporter
# replying to that author) says plainly that it is a different issue, or the comment reports its case failing on a
# version the report says works. Hedges, questions, negations and "same problem" remarks never count, and nothing is
# ever inferred from what a comment does not say.
# The statement must be about the comment's own case ("this", "my example", "your case" in a reply), never about some
# other issue mentioned in passing, and nothing before it in its clause may negate or doubt it.
_CASE = (r"(?:this|it|that(?: one)?|mine|(?:my|your|the above|this) (?:case|example|problem|issue|report|failure|"
         r"repro(?:duction)?|snippet|code))")
_SURE = r"(?:(?:definitely|clearly|certainly|obviously|really|actually|completely|totally|entirely)\s+)?"
UNRELATED = re.compile(rf"(?i)\b{_CASE}\s+(?:is|was|'s|’s)\s+{_SURE}(?:"
                       r"(?:a|an)\s+(?:different|separate|unrelated|distinct)\s+(?:issue|bug|problem|regression)"
                       r"|unrelated(?:\s+to\s+(?:this|the)\s+(?:issue|report|bug|problem|one))?"
                       r"|not\s+related\s+to\s+(?:this|the)\s+(?:issue|report|bug|problem|one))\b")
DOUBT = re.compile(r"(?i)\b(?:doubt\w*|hard to believe|unlikely|nobody|no one|none)\b")
HEDGE = re.compile(r"(?i)\b(?:maybe|might|may|perhaps|possibly|probably|not sure|unsure|wonder\w*|could|seems?|looks?|"
                   r"if|whether|prefer|guess|think)\b")
SAME = re.compile(r"(?i)\b(?:same (?:issue|problem|bug|thing|behaviou?r|error|here)|me too|also (?:seeing|having|getting|"
                  r"affected|hit)|\+1)(?!\w)")


def _statement(text: str) -> list[tuple[str, list[int]]]:
    """Sentences of ``text`` (quotes, code and URLs blanked) that state plainly that a case is a different issue."""
    clean = blank(text or "")  # keeps offsets; quoted lines, code and URLs become spaces
    out = []
    for a, b in sentence_spans(clean):
        sentence = clean[a:b]
        m = UNRELATED.search(sentence)
        if not m or sentence.rstrip().endswith("?") or HEDGE.search(sentence) or SAME.search(sentence) \
                or re.search(ISSUE_REF, sentence):
            continue
        before = sentence[:m.start()]
        cut = max((x.end() for x in PHRASE_BREAK.finditer(before)), default=0)
        if NEGATOR.search(before[cut:]) or DOUBT.search(sentence):
            continue
        out.append(((text or "")[a:b].strip(), [a, b]))
    return out


def _quotes_only(reply: Document, d: Document) -> bool:
    quoted = [line.lstrip()[1:].strip() for line in (reply.text or "").splitlines() if line.lstrip().startswith(">")]
    quoted = [q for q in quoted if q]
    return bool(quoted) and any(len(q) >= 20 for q in quoted) and all(q in (d.text or "") for q in quoted)


def unrelated_grounds(d: Document, later: list[Document], reporter: str, comment_facts: list[Fact],
                      report_facts: list[Fact]) -> dict | None:
    """Why the case in comment ``d`` is not the reported one, with the quote and its provenance; None without grounds."""
    if SAME.search(blank(_strip_quotes(d.text or ""))):
        return None
    for quote, span in _statement(d.text):
        return {"basis": "statement", "quote": quote[:300], "span": span, "source_url": d.source.url,
                "author": d.source.author, "role": "other_user", "created_at": d.source.created_at or None,
                "reason": f"its author says so: \"{quote[:160]}\""}
    for reply in later:
        by_reporter = bool(reporter) and reply.source.author == reporter
        if not (by_reporter or reply.source.author_association in MAINTAINER):
            continue
        mention = re.compile(rf"(?i)(?<![\w@])@{re.escape(d.source.author)}(?![\w-])") if d.source.author else None
        addressed = _quotes_only(reply, d)
        for quote, span in _statement(reply.text):
            if addressed or (mention and mention.search(quote)):
                role = "reporter" if by_reporter else "maintainer"
                return {"basis": "statement", "quote": quote[:300], "span": span, "source_url": reply.source.url,
                        "author": reply.source.author, "role": role, "created_at": reply.source.created_at or None,
                        "reason": f"the {role} says so in reply to {d.source.author}: \"{quote[:160]}\""}
    good = {f.value: f for f in report_facts if f.field == "good_version" and f.basis == "reported"}
    clash = [f for f in comment_facts if f.field == "bad_version" and f.basis == "reported" and f.value in good
             and f.source_url == d.source.url]
    if clash:
        versions = list(dict.fromkeys(f.value for f in clash))
        first, ref = clash[0], good[clash[0].value]
        return {"basis": "version", "versions": versions, "quote": first.quote[:300], "span": first.span,
                "source_url": d.source.url, "author": d.source.author, "role": "other_user",
                "created_at": d.source.created_at or None, "report_quote": ref.quote[:300], "report_url": ref.source_url,
                "reason": f"the comment reports its case failing on {', '.join(versions)}, which the report says works "
                          f"(\"{first.quote[:100]}\" against \"{ref.quote[:100]}\")"}
    return None


def extract_issue(number: int, title: str, docs: list[Document], linked: list[Document], perspective: str,
                  package: str, tags, author: str, own=()) -> tuple[list[Scenario], list[dict]]:
    """Scenarios from one issue: the report's own code (and source lines it links to), then distinct code in
    other users' comments (and the files they link to, as external examples). Returns the scenarios and every
    comment's stance."""
    idx: TagIndex = index(tags)
    own = {o.lower() for o in (*own, package) if o}
    body = docs[0]
    stances = [stance(d, author) for d in docs[1:]]
    reporter_docs = [body] + [d for d in docs[1:] if author and d.source.author == author]
    report_linked = [d for d in linked if any(d.source.url in (t.text or "") for t in reporter_docs)]
    report_codes = [code for d in [body] + report_linked for _, code in code_blocks(d.text)] + catted_sources(body.text)
    programs = command_names(report_codes)
    report_invs = [i for d in reporter_docs for i in parse_invocations(
        d.text, idx, programs, package, own, d.source.url, d.source.author, author_role(d, author, d is body),
        d.source.created_at or None)]
    problem = bool(BAD.search(blank(body.text or ""))) or any(i.looks_failed for i in report_invs if i.side == "observed")
    bad, good, vfacts, vev = _versions_for(docs, idx, own, author, problem)
    vev = _transcript_versions(report_invs, bad, good, vfacts, vev)
    options: list[tuple[OptionConfig, Document, str]] = []
    for d in [body] + report_linked:
        sources = [code for _, code in code_blocks(d.text)] + (catted_sources(d.text) if d is body else [])
        for code in sources:
            options += [(o, d, code) for o in _grouped(click_options(code))]
    seen, scenarios = set(), []
    all_claims = [c for d in [body] for c in claims(d, idx, {o.dest for o, _, _ in options}, own)]
    for o, d, code in options:
        key = (tuple(o.decls), repr(sorted(o.kwargs.items())), tuple(o.unsupported))
        if key in seen:
            continue
        seen.add(key)
        mine = [c for c in all_claims if c.subject == o.dest]
        unchanged = bool(bad and good) and len({(repr(c.value), c.type_name) for c in mine}) == 1 and \
            {c.version for c in mine} >= {bad[0], good[0]}
        role = "control" if unchanged else "scenario"
        sid = f"i{number}_s{len(scenarios) + 1}"
        scenarios.append(_scenario_for_option(sid, f"#{number}: {title[:80]}" + (" (unchanged option in the report)" if unchanged else ""),
                                              perspective, [body, d] if d is not body else [body], d, o, bad, good, vfacts,
                                              all_claims, role, "report", report_invs, command_details(code, o.dest), vev,
                                              author_role(d, author, d is body)))
    # distinct configurations posted by other users in comments, and files their comments link to
    for d in docs[1:]:
        if len(scenarios) >= MAX_SCENARIOS_PER_ISSUE or d.source.author == author or d.source.author_association in MAINTAINER:
            continue
        own_text = _strip_quotes(d.text)
        sources = [(code, d) for _, code in code_blocks(own_text)] + \
                  [(code, x) for x in linked if x not in report_linked and x.source.url in (d.text or "")
                   for _, code in code_blocks(x.text)]
        if not sources:
            continue
        cbad, cgood, cf, cev = classify(d.text, idx, d.source.url, own, "other_user", d.source.created_at or None)
        cinvs = parse_invocations(own_text, idx, command_names([c for c, _ in sources]), package, own, d.source.url,
                                  d.source.author, "other_user", d.source.created_at or None)
        for code, src in sources:
            for o in _grouped(click_options(code)):
                key = (tuple(o.decls), repr(sorted(o.kwargs.items())), tuple(o.unsupported))
                if key in seen or len(scenarios) >= MAX_SCENARIOS_PER_ISSUE:
                    continue
                seen.add(key)
                inherited = not cbad
                sc = _scenario_for_option(f"i{number}_s{len(scenarios) + 1}", f"#{number} comment by {d.source.author}",
                                          perspective, [d] if src is d else [d, src], src, o, cbad or bad, cgood or good,
                                          cf or vfacts, [], "scenario", "comment", cinvs, command_details(code, o.dest),
                                          cev if cbad else vev, "other_user" if src is d else "external")
                if inherited:
                    sc.uncertainty.append("versions are inherited from the original report (inferred)")
                    sc.extraction["versions_inherited_from"] = body.source.url
                grounds = unrelated_grounds(d, docs[docs.index(d) + 1:], author, [] if inherited else cf, vfacts)
                if grounds:
                    sc.extraction["unrelated_reason"] = grounds.pop("reason")
                    sc.extraction["unrelated_evidence"] = grounds
                scenarios.append(sc)
    # python package calls: transcripts (>>> lines), scripts with "# result" comments, literal loops
    for d in [body]:
        outputs = arrow_claims(d.text)
        for _, code in code_blocks(d.text):
            calls = repl_calls(code, package) or script_calls(code, package)
            for cfg in calls:
                key = (cfg.function, repr(cfg.args))
                if key in outputs and not cfg.observed:
                    cfg.observed = outputs[key]
            raising = [c for c in calls if c.observed and "exception" in c.observed]
            for cfg in calls:
                if len(scenarios) >= MAX_SCENARIOS_PER_ISSUE:
                    break
                role = "control" if raising and cfg.observed and "exception" not in cfg.observed else "scenario"
                if role == "control":
                    cfg.expected, cfg.observed = cfg.observed, None
                sc = call_scenario(f"i{number}_s{len(scenarios) + 1}", f"#{number}: {title[:80]}"
                                   + (" (behaviour the report shows working)" if role == "control" else ""),
                                   perspective, d, cfg, bad, good, vfacts, "report", role=role)
                sc.extraction["version_evidence"] = vev
                scenarios.append(sc)
    texts = {d.source.url: d.text or "" for d in docs + linked}
    for sc in scenarios:
        _apply_stances(sc, stances, body, texts)
    if not scenarios:
        scenarios = record_scenarios(number, title, body, perspective, bad, good, vfacts)
        for sc in scenarios:
            sc.extraction["version_evidence"] = vev
    if not scenarios:
        missing = Scenario(id=f"i{number}_s1", title=f"#{number}: {title[:80]}", perspective=perspective,
                           sources=[body.source.url], reported_versions=vfacts)
        missing.missing.append("no code the safe templates can parse (a call or option declaration)")
        missing.questions.append("Please share a minimal reproducible example (the smallest code that shows the problem).")
        exc = EXCEPTION_NAME.findall(body.text or "")
        if exc:
            missing.exception.append(_fact("exception", exc[0], "reported", body, exc[0], role="reporter"))
        missing.extraction = {"template": None, "bad_versions": bad, "good_versions": good, "origin": "report",
                              "version_evidence": vev, "invocations": [i.as_dict() for i in report_invs][:12]}
        _apply_stances(missing, stances, body, {d.source.url: d.text or "" for d in docs})
        scenarios.append(missing)
    return scenarios, stances


TABLE_ROW = re.compile(r"^\|(.+)\|\s*$")


def record_scenarios(number: int, title: str, body: Document, perspective: str, bad: list[str], good: list[str],
                     vfacts: list[Fact]) -> list[Scenario]:
    """Data records a report lists one per line in a JSON block (for projects the Python templates cannot run).
    A markdown table row whose first cell appears in a record gives what the reporter observed for it;
    rows marked "(control)" are the reporter's own controls."""
    import json as _json
    rows = []
    for line in (body.text or "").splitlines():
        m = TABLE_ROW.match(line.strip())
        if m:
            cells = [c.strip() for c in m.group(1).split("|")]
            if len(cells) >= 2 and not set(cells[0]) <= set("-: "):
                rows.append(cells)
    out = []
    for lang, code in code_blocks(body.text):
        if lang not in ("json", "jsonl", "ndjson", ""):
            continue
        for line in code.splitlines():
            try:
                record = _json.loads(line)
            except (ValueError, RecursionError):
                continue
            if not isinstance(record, dict) or len(out) >= MAX_SCENARIOS_PER_ISSUE:
                continue
            flat = re.sub(r"\s+", "", _json.dumps(record))
            row = next((r for r in rows if r[0].strip("`").split(" (")[0] and
                        re.sub(r"\s+|`|\.\.\.", "", r[0].split(" (")[0]) in OBJECT_ID.sub('""', flat)), None)
            sc = Scenario(id=f"i{number}_s{len(out) + 1}", title=f"#{number} record {line.strip()[:70]}", perspective=perspective,
                          sources=[body.source.url], reported_versions=list(vfacts))
            sc.configuration.append(_fact("record", record, "reported", body, line.strip()[:200]))
            role = "scenario"
            if row:
                sc.observed.append(_fact("stored", row[1][:200], "reported", body, " | ".join(row)[:300]))
                role = "control" if "control" in row[0].lower() else "scenario"
            sc.extraction = {"template": None, "record": record, "role": role, "origin": "report",
                             "bad_versions": bad, "good_versions": good}
            sc.missing.append("no safe template for this project (the templates run Python code); see matched existing tests")
            out.append(sc)
    return out


def _apply_stances(sc: Scenario, stances: list[dict], body: Document, texts: dict[str, str]) -> None:
    """A comment applies to the scenario whose source text it quotes; otherwise to the report's own scenarios.
    A maintainer's dispute makes the expected behaviour unresolved (the scenario needs clarification). Fix claims,
    duplicate statements, persistence statements and confirmations are kept with who said them and when."""
    own = " ".join(texts.get(u, "") for u in sc.sources)
    body_text = texts.get(body.source.url, "")
    for st in stances:
        quoted = st["quotes_text"]
        if quoted:
            hits = [q for q in quoted if q[:40] in own]
            applies = bool(hits) and (sc.extraction.get("origin") != "report" or not any(q[:40] in body_text for q in hits)
                                      or body.source.url in sc.sources)
        else:
            applies = sc.extraction.get("origin") == "report"
        if not applies:
            continue
        who = {"by": st["author"], "author_role": st.get("author_role"), "url": st["url"], "created_at": st.get("created_at")}
        if st["maintainer"] and st["disputes_expected"]:
            sc.extraction["disputed"] = True
            sc.uncertainty.append(f"a maintainer ({st['author']}) disputes the expected behaviour: \"{st['quote']}\"")
            sc.questions.append("Maintainers indicated this configuration may not be supported as written. Is the "
                                "reported behaviour a bug, or should the documentation state the supported usage?")
        for c in st.get("fix_claims", []):
            sc.extraction.setdefault("fix_claims", []).append({**who, "pr": [c["pr"]] if c["pr"] else [], "version": c["version"],
                                                               "quote": c["quote"]})
        if st.get("duplicate_claims"):
            if st["maintainer"] or st.get("author_role") == "reporter":
                sc.extraction.setdefault("duplicate_of", []).extend(
                    n for n in st["duplicate_of"] if n not in sc.extraction.get("duplicate_of", []))
            sc.extraction.setdefault("duplicate_claims", []).extend({**who, **d} for d in st["duplicate_claims"])
        if st.get("confirms_bug"):
            sc.extraction.setdefault("confirmations", []).append({**who, "quote": st.get("confirmation_quote")})
        if st["contradicts_fix_claim"]:
            earlier = [c for c in sc.extraction.get("fix_claims", []) if (c.get("created_at") or "") <= (st.get("created_at") or "")]
            sc.extraction.setdefault("contradictions", []).append({**who, "quote": st.get("contradiction_quote") or st["quote"],
                                                                   "after_fix_claim": bool(earlier)})
            if earlier and not st["maintainer"]:
                sc.uncertainty.append(f"{st['author']} says the claimed fix does not resolve it: \"{st['quote']}\"")
    shas = SHA40.findall(re.sub(r"https?://\S+", " ", _strip_quotes(body.text or "")))
    if shas:
        sc.extraction["reported_shas"] = list(dict.fromkeys(shas))[:2]


def call_scenario(sid: str, title: str, perspective: str, doc: Document, cfg: CallConfig, bad: list[str], good: list[str],
                  vfacts: list[Fact], origin: str, role: str = "scenario") -> Scenario:
    sc = Scenario(id=sid, title=title, perspective=perspective, sources=[doc.source.url])
    sc.component.append(_fact("api", f"{cfg.module}.{cfg.function}", "reported", doc, cfg.code))
    sc.configuration.append(_fact("call", {"args": cfg.args, "kwargs": cfg.kwargs}, "reported", doc, cfg.code))
    if cfg.clock:
        sc.preconditions.append(_fact("clock", cfg.clock, "reported" if origin == "test" else "inferred", doc,
                                      "frozen clock from the test module" if origin == "test" else "rule: frozen at the PR merge time"))
    sc.reported_versions.extend(vfacts)
    if cfg.observed:
        sc.observed.append(_fact("result", cfg.observed, "reported", doc, cfg.code))
    if cfg.expected:
        sc.expected.append(_fact("result", cfg.expected, "reported", doc, cfg.code))
    sc.extraction = {"template": "python_call", "call": asdict(cfg), "bad_versions": bad, "good_versions": good,
                     "role": role, "origin": origin}
    sc.signature = call_signature(cfg)
    if cfg.unsupported:
        sc.missing.append("the call uses values the safe template cannot express: " + "; ".join(cfg.unsupported))
    return sc


def call_signature(cfg: CallConfig) -> dict:
    def kind(v):
        (k, a), = v.items()
        if k == "lit":
            return type(a).__name__
        if k == "float":
            return f"float-{a}"
        if k in ("timedelta", "clock_offset"):
            return k + ("-negative" if sum(a.values()) < 0 else "-positive")
        return k
    return {"template": "python_call", "function": f"{cfg.module}.{cfg.function}",
            "args": [kind(a) for a in cfg.args], "kwargs": sorted(cfg.kwargs)}


def extract_pr(pr, package: str, test_sources: dict[str, str], clock: str | None) -> list[Scenario]:
    """Scenarios from the PR itself: rows the PR added to parametrized tests (maintainer-written expected values),
    nearby unchanged rows as controls, and calls named in the description with an exception it says it fixes."""
    doc = pr.documents[0]
    out: list[Scenario] = []
    described_exc = EXCEPTION_NAME.findall(pr.title + " " + pr.body)
    for f in pr.files:
        src = test_sources.get(f["filename"])
        if not src:
            continue
        cases, controls = parametrize_cases(src, added_line_numbers(f["patch"]), package)
        test_doc = Document(doc.source.model_copy(update={"kind": "test", "url": doc.source.url + "/files"}), "", f["filename"])
        for cfg in cases[:8]:
            sc = call_scenario(f"pr{pr.number}_t{len(out) + 1}", f"PR #{pr.number} test case {cfg.function}", "at_merge",
                               test_doc, cfg, ["pre-fix"], ["fix"], [], "test")
            if described_exc:
                sc.observed.append(_fact("exception", described_exc[0], "reported", doc,
                                         f"the PR says it fixes {described_exc[0]}"))
            out.append(sc)
        for cfg in controls[:4]:
            out.append(call_scenario(f"pr{pr.number}_c{len(out) + 1}", f"PR #{pr.number} unchanged test case {cfg.function}",
                                     "at_merge", test_doc, cfg, [], [], [], "test", role="control"))
    return out
