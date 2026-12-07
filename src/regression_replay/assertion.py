"""Evidence tied to the failing assertion itself: its whole statement, the values recorded for that invocation and
the inputs the statement builds.

A keyword anywhere in the test file or test method is not evidence: one method can hold several assertions with
different inputs. Everything here is read from the approved test source (identified by its SHA-256) at the line the
report names, plus what the report itself recorded for that invocation. Nothing is executed.
"""
from __future__ import annotations

import ast
import re

from .models import AssertionEvidence, TestOutcome, digest

MAX_STATEMENT_LINES = 60
_JAVA_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "0": "\0", "s": " ",
                 '"': '"', "'": "'", "\\": "\\"}
_IDENT = re.compile(r"[A-Za-z_$][\w$]*")
_ASSERT_CALL = re.compile(r"\b(assert\w*)\s*\(")
_PY_ARG = re.compile(r"(?:^|,\s*)([A-Za-z_]\w*) = (.*?)(?=,\s*[A-Za-z_]\w* = |$)")
_ANSI = re.compile(r"(?:\x1b|#x1B)\[[0-9;]*[A-Za-z]")


def language(path_or_location: str) -> str:
    return "python" if path_or_location.split(":", 1)[0].endswith(".py") else "java"


# ----------------------------------------------------------------------------------------------- tokenising
def _tokens(text: str, lang: str) -> list[tuple[str, str]]:
    """(kind, value) tokens: str (decoded literal), ident, op (single character), skipping comments."""
    out: list[tuple[str, str]] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
            continue
        if lang == "java" and text.startswith("//", i) or lang == "python" and c == "#":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if lang == "java" and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        prefix = ""
        if lang == "python":
            m = re.match(r"([rRbBuUfF]{1,2})(?=['\"])", text[i:])
            if m:
                prefix, i = m.group(1), i + len(m.group(1))
                c = text[i]
        if c in "\"'":
            value, i = _literal(text, i, lang, prefix)
            if value is None:  # unterminated, or a char/f-string literal we do not evaluate
                out.append(("op", "?"))
            else:
                out.append(("str", value))
            continue
        m = _IDENT.match(text, i)
        if m:
            out.append(("ident", m.group(0)))
            i = m.end()
            continue
        out.append(("op", c))
        i += 1
    return out


def _literal(text: str, i: int, lang: str, prefix: str) -> tuple[str | None, int]:
    quote = text[i]
    triple = text.startswith(quote * 3, i)
    end_quote = quote * 3 if triple else quote
    j = i + len(end_quote)
    while j < len(text):
        if text[j] == "\\":
            j += 2
            continue
        if text.startswith(end_quote, j):
            break
        if not triple and text[j] == "\n":
            return None, j
        j += 1
    else:
        return None, len(text)
    raw = text[i:j + len(end_quote)]
    after = j + len(end_quote)
    if lang == "java":
        if quote == "'" or triple:
            return None, after
        body, decoded, k = raw[1:-1], [], 0
        while k < len(body):
            if body[k] == "\\" and k + 1 < len(body):
                decoded.append(_JAVA_ESCAPES.get(body[k + 1], body[k + 1]))
                k += 2
            else:
                decoded.append(body[k])
                k += 1
        return "".join(decoded), after
    if "f" in prefix.lower() or "b" in prefix.lower():
        return None, after
    try:
        value = ast.literal_eval(prefix + raw)
    except (ValueError, SyntaxError):
        return None, after
    return (value if isinstance(value, str) else None), after


# ----------------------------------------------------------------------------------------------- the statement
def statement_at(source: str, line: int, lang: str) -> str | None:
    """The whole statement that starts on ``line`` (1-based): Java up to the ``;`` that closes it, Python up to the
    end of the logical line. None when the line is out of range or the statement does not close nearby."""
    lines = source.splitlines()
    if not 0 < line <= len(lines):
        return None
    text = "\n".join(lines[line - 1:line - 1 + MAX_STATEMENT_LINES])
    depth, i, n = 0, 0, len(text)
    while i < n:
        c = text[i]
        if lang == "java" and text.startswith("//", i) or lang == "python" and c == "#":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if lang == "java" and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c in "\"'":
            _, i = _literal(text, i, lang, "")
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0 and (lang == "java" and c == ";"):
            return _collapse(text[:i + 1])
        elif depth == 0 and lang == "python" and c == "\n" and not text[:i].rstrip().endswith("\\"):
            return _collapse(text[:i])
        i += 1
    return _collapse(text) if lang == "python" and depth == 0 else None


def _collapse(text: str) -> str:
    return re.sub(r"\s*\n\s*", " ", text.strip())


def _call_arguments(statement: str, lang: str) -> list[list[tuple[str, str]]]:
    """Top-level arguments of the first ``assert...(`` call in the statement, as token lists."""
    m = _ASSERT_CALL.search(statement)
    if not m:
        return []
    toks = _tokens(statement[m.end():], lang)
    args, current, depth = [], [], 0
    for kind, value in toks:
        if kind == "op" and value in "([{":
            depth += 1
        elif kind == "op" and value in ")]}":
            if depth == 0:
                args.append(current)
                return [a for a in args if a]
            depth -= 1
        elif kind == "op" and value == "," and depth == 0:
            args.append(current)
            current = []
            continue
        current.append((kind, value))
    return []


# ----------------------------------------------------------------------------------------------- recorded values
def assertion_message(outcome: TestOutcome) -> str:
    """The failure text the framework attributes to this assertion, without the exception class prefix."""
    message = _ANSI.sub("", outcome.failure_message or "")
    if outcome.failure_type and message.startswith(outcome.failure_type + ":"):
        message = message[len(outcome.failure_type) + 1:]
    return message.strip()


def recorded_bindings(outcome: TestOutcome, statement: str | None, lang: str) -> dict[str, str]:
    """Values the report recorded for this invocation.

    JUnit prints an assertion's own message argument before ``==>``; when that argument is a plain variable, its
    value at the failure is known. pytest prints the test function's arguments at the top of the failure report.
    """
    bindings: dict[str, str] = {}
    if lang == "python":
        header = (outcome.trace_excerpt or "").split("\n\n", 1)[0]
        for line in header.splitlines():
            if line[:1].isspace() or line.startswith(("E ", ">")):
                break
            for name, value in _PY_ARG.findall(line.strip()):
                bindings[name] = value.strip()  # pytest's repr, e.g. '3' or datetime.datetime(9999, 12, 31, 0, 0)
        return bindings
    message = assertion_message(outcome)
    if " ==> " in message and statement:
        prefix = message.split(" ==> ", 1)[0]
        args = _call_arguments(statement, lang)
        if len(args) >= 2 and len(args[-1]) == 1 and args[-1][0][0] == "ident":
            bindings[args[-1][0][1]] = prefix
    return bindings


def parameter_of(outcome: TestOutcome) -> str | None:
    """The invocation's parameter id, e.g. ``2.9999999-3`` in ``test_fractional[2.9999999-3]``."""
    m = re.search(r"\[(.+)\]$", outcome.name or "")
    return m.group(1) if m else None


def evaluated_inputs(statement: str, bindings: dict[str, str], lang: str) -> tuple[list[str], list[str]]:
    """Evaluate every string expression in the statement (literals joined by ``+``) with the recorded values.

    Returns the evaluated strings and the names whose value was not recorded (shown as ``<name>``)."""
    toks = _tokens(statement, lang)

    def operand(j: int) -> bool:
        kind, value = toks[j]
        nxt = toks[j + 1][1] if j + 1 < len(toks) else ""
        return kind == "str" or (kind == "ident" and nxt not in ("(", ".", "[") and value not in ("new", "return"))

    inputs, unresolved = [], []
    i = 0
    while i < len(toks):
        if not operand(i):
            i += 1
            continue
        chain, j, open_end = [toks[i]], i + 1, False
        open_start = i > 0 and toks[i - 1] == ("op", "+")  # the left operand was a call or other expression
        while j + 1 < len(toks) and toks[j] == ("op", "+"):
            if not operand(j + 1):
                open_end = True  # joined with a call or other expression whose value is not recorded
                break
            chain.append(toks[j + 1])
            j += 2
        if any(k == "str" for k, _ in chain):
            parts = ["<expression>"] if open_start else []
            if open_start:
                unresolved.append("<expression>")
            for kind, value in chain:
                if kind == "str":
                    parts.append(value)
                elif value in bindings:
                    parts.append(bindings[value])
                else:
                    parts.append(f"<{value}>")
                    unresolved.append(value)
            if open_end:
                parts.append("<expression>")
                unresolved.append("<expression>")
            inputs.append("".join(parts))
        i = j
    return inputs, sorted(set(unresolved))


def instantiate(statement: str, bindings: dict[str, str]) -> str:
    """The statement with each recorded variable replaced by its value, e.g. ``fractional(2.9999999)``."""
    out = statement
    for name, value in bindings.items():
        out = re.sub(rf"(?<![\w$.]){re.escape(name)}(?![\w$])", lambda _m, v=value: v, out)
    return out


def assertion_evidence(outcome: TestOutcome, test_source: str) -> AssertionEvidence | None:
    """Assertion-scoped evidence for a failed outcome, or None when the failing statement cannot be located."""
    location = outcome.failure_location
    if not location or ":" not in location:
        return None
    try:
        line = int(location.rsplit(":", 1)[1])
    except ValueError:
        return None
    lang = language(location)
    statement = statement_at(test_source, line, lang)
    if statement is None:
        return None
    bindings = recorded_bindings(outcome, statement, lang)
    inputs, unresolved = evaluated_inputs(statement, bindings, lang)
    return AssertionEvidence(location=location, source_sha256=digest(test_source), statement=statement[:4000],
                             message=assertion_message(outcome)[:2000], bindings=bindings,
                             parameter=parameter_of(outcome), inputs=[x[:2000] for x in inputs[:20]],
                             unresolved=unresolved)
