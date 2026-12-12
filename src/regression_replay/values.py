"""Typed literal values: parsing them from Python or Java source and comparing them without losing their type.

A value is compared by type and content, never as text: ``"ab"`` is not ``"a b"``, ``0`` is not ``False``, ``""`` is
not ``None`` and ``"1000"`` is not ``1000``. Only literal syntax and a few constructors whose result is fully determined
by their literal arguments (``datetime(9999, 12, 31)``, ``float("inf")``, ``Decimal("1.5")``) are evaluated. Nothing
else is executed: a name without a recorded value, a call to anything else or a truncated repr raises
:class:`Unresolved`, and the proof then abstains.
"""
from __future__ import annotations

import ast
import datetime as _dt
import decimal
import fractions
import json
import math
import re
from typing import Any

MAX_INT_DIGITS = 4000


class Unresolved(ValueError):
    """The expression's value cannot be established from its text alone."""


_DATETIME = {"datetime": _dt.datetime, "date": _dt.date, "time": _dt.time, "timedelta": _dt.timedelta,
             "timezone": _dt.timezone}
_CONSTRUCTORS = {"float": float, "int": int, "Decimal": decimal.Decimal, "Fraction": fractions.Fraction,
                 "complex": complex, **_DATETIME}
_MATH = {"inf": math.inf, "nan": math.nan, "pi": math.pi, "e": math.e}
_BINOPS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
           ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b}


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _constructor(name: str, modules: dict[str, str]):
    """``datetime``, ``datetime.datetime``, ``dt.datetime`` (``import datetime as dt``), ``float``, ``Decimal``."""
    parts = name.split(".")
    if len(parts) == 1:
        return _CONSTRUCTORS.get(parts[0])
    if len(parts) == 2 and modules.get(parts[0], parts[0]) == "datetime" and parts[1] in _DATETIME:
        return _DATETIME[parts[1]]
    if len(parts) == 2 and modules.get(parts[0], parts[0]) == "decimal" and parts[1] == "Decimal":
        return decimal.Decimal
    return None


def python_value(expr: str | ast.AST, env: dict[str, Any] | None = None, modules: dict[str, str] | None = None) -> Any:
    """The value of a Python literal expression. ``env`` maps names to already established values; ``modules``
    maps import aliases to module names (``{"dt": "datetime"}``). Raises :class:`Unresolved` otherwise."""
    env = env or {}
    modules = modules or {}
    if isinstance(expr, str):
        try:
            expr = ast.parse(expr.strip(), mode="eval").body
        except SyntaxError as exc:
            raise Unresolved(f"not a Python expression: {exc.msg}") from None
    return _eval(expr, env, modules)


def _eval(node: ast.AST, env: dict, modules: dict) -> Any:
    if isinstance(node, ast.Constant):
        if node.value is Ellipsis:
            raise Unresolved("an ellipsis is not a value")
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _eval(node.operand, env, modules)
        if isinstance(value, bool) or not isinstance(value, (int, float, complex, decimal.Decimal, fractions.Fraction)):
            raise Unresolved("a sign applied to a non-number")
        return -value if isinstance(node.op, ast.USub) else +value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left, right = _eval(node.left, env, modules), _eval(node.right, env, modules)
        numeric = (int, float, decimal.Decimal, fractions.Fraction, _dt.timedelta, _dt.datetime, _dt.date)
        if isinstance(left, bool) or isinstance(right, bool):
            raise Unresolved("arithmetic on booleans")
        if isinstance(left, str) and isinstance(right, str) and isinstance(node.op, ast.Add):
            return left + right
        if not (isinstance(left, numeric) and isinstance(right, numeric)):
            raise Unresolved("arithmetic on values that are not numbers or dates")
        try:
            return _BINOPS[type(node.op)](left, right)
        except (ArithmeticError, TypeError, ValueError) as exc:
            raise Unresolved(f"arithmetic failed: {exc}") from None
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        items = [_eval(x, env, modules) for x in node.elts]
        return tuple(items) if isinstance(node, ast.Tuple) else items if isinstance(node, ast.List) else frozenset(items)
    if isinstance(node, ast.Dict):
        if any(k is None for k in node.keys):
            raise Unresolved("a dict with ** unpacking")
        return {_eval(k, env, modules): _eval(v, env, modules) for k, v in zip(node.keys, node.values, strict=True)}
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        raise Unresolved(f"the value of {node.id} is not established")
    if isinstance(node, ast.Attribute):
        name = _dotted(node)
        if name and name.count(".") == 1 and modules.get(name.split(".")[0], name.split(".")[0]) == "math" \
                and node.attr in _MATH:
            return _MATH[node.attr]
        raise Unresolved(f"attribute {name or '?'} is not a literal")
    if isinstance(node, ast.Call):
        name = _dotted(node.func)
        ctor = _constructor(name, modules) if name else None
        if ctor is None:
            raise Unresolved(f"a call to {name or 'an expression'} is not evaluated")
        args = [_eval(a, env, modules) for a in node.args if not isinstance(a, ast.Starred)]
        if len(args) != len(node.args):
            raise Unresolved("a call with * unpacking")
        kwargs = {}
        for kw in node.keywords:
            if kw.arg is None:
                raise Unresolved("a call with ** unpacking")
            kwargs[kw.arg] = _eval(kw.value, env, modules)
        if ctor in (int, float, complex) and (kwargs or len(args) > 1 or (args and not isinstance(args[0], (str, int, float)))):
            raise Unresolved(f"{name}() with unusual arguments")
        if ctor is int and args and isinstance(args[0], str) and len(args[0]) > MAX_INT_DIGITS:
            raise Unresolved("integer text too long")
        try:
            return ctor(*args, **kwargs)
        except (ArithmeticError, TypeError, ValueError, decimal.InvalidOperation) as exc:
            raise Unresolved(f"{name}() rejected its arguments: {exc}") from None
    raise Unresolved(f"{type(node).__name__} is not a literal")


# ----------------------------------------------------------------------------------------------- typed comparison
def same(a: Any, b: Any) -> bool:
    """Equal in type and content. NaN equals NaN; ``1 == 1.0 == True`` are three different values."""
    if type(a) is not type(b):
        return False
    if isinstance(a, float) and math.isnan(a):
        return math.isnan(b)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    try:
        return bool(a == b)
    except Exception:  # noqa: BLE001 - a value whose comparison fails is not equal
        return False


def show(value: Any) -> str:
    """A value with its type, for proof records: ``str 'iced tea'``, ``NoneType None``, ``int 0``."""
    return f"{type(value).__name__} {value!r}"


def json_contains(container: Any, needle: Any) -> bool:
    """``needle`` (a JSON object, array or scalar) occurs as a whole value somewhere inside ``container``, or as a
    subset of the members of one object (``{"$oid": ..., "x": null}`` inside one object). Types are compared exactly."""
    if isinstance(needle, dict) and isinstance(container, dict) and needle and \
            all(k in container and _json_same(container[k], v) for k, v in needle.items()):
        return True
    if _json_same(container, needle):
        return True
    children = container.values() if isinstance(container, dict) else container if isinstance(container, list) else []
    return any(json_contains(c, needle) for c in children)


def _json_same(a: Any, b: Any) -> bool:
    if isinstance(b, _Any):
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_json_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_json_same(x, y) for x, y in zip(a, b, strict=True))
    return type(a) is type(b) and a == b


class _Any:
    """``...`` inside a JSON pattern: any one value."""

    def __repr__(self) -> str:
        return "..."


def parse_json_pattern(text: str) -> Any:
    """JSON where ``...`` stands for exactly one value of any type (``{"$oid": ..., "x": null}``)."""
    marker = '"\\u0000any\\u0000"'  # JSON escapes: raw control characters are not valid inside a JSON string
    try:
        data = json.loads(re.sub(r"(?<=[:\[,\s])\.\.\.(?=\s*[,}\]])", lambda _: marker, text))
    except json.JSONDecodeError as exc:
        raise Unresolved(f"not JSON: {exc.msg}") from None

    def restore(x):
        if x == "\u0000any\u0000":
            return _Any()
        if isinstance(x, dict):
            return {k: restore(v) for k, v in x.items()}
        if isinstance(x, list):
            return [restore(v) for v in x]
        return x
    return restore(data)


# ----------------------------------------------------------------------------------------------- Java literals
_JAVA_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "s": " ", '"': '"', "'": "'", "\\": "\\"}


def java_unescape(body: str) -> str:
    """Process Java escape sequences, including octal escapes and ``\\<newline>`` line continuation."""
    out, k = [], 0
    while k < len(body):
        c = body[k]
        if c != "\\" or k + 1 >= len(body):
            out.append(c)
            k += 1
            continue
        nxt = body[k + 1]
        if nxt == "\n":
            k += 2
            continue
        if nxt in "01234567":
            m = re.match(r"[0-3][0-7]{0,2}|[0-7]{1,2}", body[k + 1:])
            out.append(chr(int(m.group(0), 8)))
            k += 1 + len(m.group(0))
            continue
        if nxt == "u":
            m = re.match(r"u+([0-9a-fA-F]{4})", body[k + 1:])
            if not m:
                raise Unresolved("malformed unicode escape")
            out.append(chr(int(m.group(1), 16)))
            k += 1 + len(m.group(0))
            continue
        if nxt not in _JAVA_ESCAPES:
            raise Unresolved(f"unknown escape \\{nxt}")
        out.append(_JAVA_ESCAPES[nxt])
        k += 2
    return "".join(out)


def java_text_block(raw: str) -> str:
    """The value of a Java text block (``\"\"\"`` ... ``\"\"\"``): incidental indentation and trailing spaces removed,
    then escapes processed (JLS 3.10.6)."""
    if not raw.startswith('"""') or not raw.endswith('"""') or len(raw) < 6:
        raise Unresolved("not a text block")
    inner = raw[3:-3]
    first_newline = inner.find("\n")
    if first_newline < 0 or inner[:first_newline].strip():
        raise Unresolved("a text block must start with a line break")
    content = inner[first_newline + 1:].replace("\r\n", "\n")
    lines = content.split("\n")
    closing_own_line = lines[-1].strip() == ""
    significant = [ln for ln in lines[:-1] if ln.strip()] + [lines[-1]]
    indent = min((len(ln) - len(ln.lstrip(" \t")) for ln in significant), default=0)
    stripped = [ln[indent:].rstrip(" \t") for ln in lines]
    if closing_own_line:
        stripped[-1] = ""
    return java_unescape("\n".join(stripped))


def java_value(literal: str) -> Any:
    """A Java literal: string, text block, char, ``null``, boolean, integer or floating-point number."""
    text = literal.strip()
    if text.startswith('"""'):
        return java_text_block(text)
    if len(text) >= 2 and text[0] == text[-1] == '"':
        return java_unescape(text[1:-1])
    if len(text) >= 3 and text[0] == text[-1] == "'":
        value = java_unescape(text[1:-1])
        if len(value) != 1:
            raise Unresolved("a char literal holds one character")
        return value
    if text == "null":
        return None
    if text in ("true", "false"):
        return text == "true"
    number = text.replace("_", "")
    if re.fullmatch(r"-?(?:0[xX][0-9a-fA-F]+|\d+)[lL]?", number):
        return int(number.rstrip("lL"), 0) if not re.fullmatch(r"-?0\d+[lL]?", number) else int(number.rstrip("lL"), 8)
    if re.fullmatch(r"-?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?[fFdD]?", number):
        return float(number.rstrip("fFdD"))
    raise Unresolved(f"{text[:40]} is not a Java literal")


def literal_value(text: str, language: str) -> Any:
    return python_value(text) if language == "python" else java_value(text)
