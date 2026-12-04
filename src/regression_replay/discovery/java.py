"""Static discovery of JUnit 5 test methods from Java source (no compilation, no execution).

The scanner understands top-level test classes with ``@Test``, ``@ParameterizedTest`` and
``@RepeatedTest`` methods. Nested classes and disabled tests are reported, not guessed.
Selectors found here are validated again by the runner: a selector that executes no test,
or more than one, makes the run unverified.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

TEST_ANNOTATIONS = ("Test", "ParameterizedTest", "RepeatedTest")
SETUP_ANNOTATIONS = ("BeforeAll", "BeforeEach")
_IDENT = r"[A-Za-z_$][A-Za-z0-9_$]*"
_METHOD = re.compile(r"(?:(?:public|protected|private|static|final|synchronized|abstract|default)\s+)*"
                     r"(?:<[^>]+>\s*)?[\w$<>\[\],.? ]+?\s+(" + _IDENT + r")\s*\(([^)]*)\)\s*(?:throws\s+[\w$.,\s]+)?\{")
_ANNOTATION = re.compile(r"@(" + _IDENT + r")(?:\s*\((?:[^()]|\([^()]*\))*\))?")
_ASSERT = re.compile(r"\b(assert\w*|verify|fail|expect\w*)\s*\(")


def _mask(source: str) -> str:
    """Blank out comments, strings and char literals (keeping offsets) so braces can be matched."""
    out = list(source)
    i, n = 0, len(source)
    while i < n:
        c = source[i]
        if source.startswith("//", i):
            j = source.find("\n", i)
            j = n if j < 0 else j
            out[i:j] = " " * (j - i)
            i = j
        elif source.startswith("/*", i):
            j = source.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out[i:j] = [ch if ch == "\n" else " " for ch in source[i:j]]
            i = j
        elif source.startswith('"""', i):
            j = source.find('"""', i + 3)
            j = n if j < 0 else j + 3
            out[i:j] = [ch if ch == "\n" else " " for ch in source[i:j]]
            i = j
        elif c in "\"'":
            j = i + 1
            while j < n and source[j] != c and source[j] != "\n":
                j += 2 if source[j] == "\\" else 1
            j = min(j + 1, n)
            out[i:j] = " " * (j - i)
            i = j
        else:
            i += 1
    return "".join(out)


def _match_brace(masked: str, open_index: int) -> int:
    depth = 0
    for i in range(open_index, len(masked)):
        if masked[i] == "{":
            depth += 1
        elif masked[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    raise ValueError("unbalanced braces")


@dataclass
class JavaMethod:
    name: str
    annotations: list[str]
    parameters: str
    body: str
    start_line: int
    nested_class: str | None = None


@dataclass
class JavaTestClass:
    package: str
    name: str
    methods: list[JavaMethod] = field(default_factory=list)
    setup: list[JavaMethod] = field(default_factory=list)
    helpers: list[JavaMethod] = field(default_factory=list)
    constants: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def qualified(self) -> str:
        return f"{self.package}.{self.name}" if self.package else self.name

    def tests(self) -> list[JavaMethod]:
        return [m for m in self.methods if m.nested_class is None and "Disabled" not in m.annotations]


def parse_test_class(source: str, class_name: str) -> JavaTestClass:
    masked = _mask(source)
    package = re.search(r"^\s*package\s+([\w.$]+)\s*;", masked, re.MULTILINE)
    decl = re.search(r"\b(?:class|record)\s+" + re.escape(class_name) + r"\b[^{]*\{", masked)
    if not decl:
        raise ValueError(f"class {class_name} not found")
    result = JavaTestClass(package[1] if package else "", class_name)
    class_open = decl.end() - 1
    class_close = _match_brace(masked, class_open)
    nested_ranges: list[tuple[int, int, str]] = []
    for nested in re.finditer(r"\bclass\s+(" + _IDENT + r")\b[^{;]*\{", masked[class_open + 1:class_close]):
        start = class_open + 1 + nested.end() - 1
        nested_ranges.append((start, _match_brace(masked, start), nested[1]))
    i = class_open + 1
    pending_start = None
    while i < class_close:
        m = _METHOD.match(masked, i)
        if m and m[1] not in ("if", "for", "while", "switch", "catch", "return", "new"):
            open_index = m.end() - 1
            close = _match_brace(masked, open_index)
            head_start = pending_start if pending_start is not None else m.start()
            header = source[head_start:m.start()]
            annotations = _ANNOTATION.findall(_mask(header))
            nested = next((n for s, e, n in nested_ranges if s < m.start() < e), None)
            method = JavaMethod(m[1], annotations, m[2].strip(), source[open_index + 1:close],
                                source.count("\n", 0, m.start()) + 1, nested)
            if any(a in TEST_ANNOTATIONS for a in annotations):
                result.methods.append(method)
            elif any(a in SETUP_ANNOTATIONS for a in annotations):
                result.setup.append(method)
            elif nested is None:
                result.helpers.append(method)
            i = close + 1
            pending_start = None
            continue
        a = _ANNOTATION.match(masked, i)
        if a:
            pending_start = i if pending_start is None else pending_start
            i = a.end()
            continue
        if masked[i] == ";" or masked[i] == "}":
            pending_start = None
        if masked[i] == "{" and not m:
            # field initialiser blocks or nested class bodies: skip them whole
            end = _match_brace(masked, i)
            nested_here = next((n for s, e, n in nested_ranges if s == i), None)
            if nested_here and re.search(r"@(?:Test|ParameterizedTest|RepeatedTest)\b", masked[i:end]):
                result.notes.append(f"tests in nested class {nested_here} skipped (nested selectors are not supported yet)")
            i = end + 1
            pending_start = None
            continue
        i += 1
    for const in re.finditer(r"static\s+final\s+[\w<>\[\]]+\s+([A-Z][A-Z0-9_]+)\s*=\s*([^;]{1,200});",
                             source[class_open:class_close]):
        result.constants[const[1]] = " ".join(const[2].split())
    for m in result.methods:
        if "Disabled" in m.annotations:
            result.notes.append(f"{m.name} is @Disabled and excluded")
    return result


def compact(code: str, limit: int = 400) -> str:
    code = re.sub(r"//[^\n]*", " ", code)
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.DOTALL)
    return " ".join(code.split())[:limit]


def assertions(body: str, limit: int = 8) -> list[str]:
    """Compact statements that check behaviour: assertion calls and their arguments."""
    masked = _mask(body)
    found = []
    for m in _ASSERT.finditer(masked):
        start = m.start()
        depth, end = 0, None
        for j in range(m.end() - 1, len(masked)):
            if masked[j] == "(":
                depth += 1
            elif masked[j] == ")":
                depth -= 1
                if depth == 0:
                    end = j + 1
                    break
        if end:
            found.append(compact(body[start:end], 220))
    seen, unique = set(), []
    for item in found:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique[:limit]


def comments_near(source: str, line: int, before: int = 4) -> str:
    lines = source.splitlines()
    picked = []
    for text in lines[max(0, line - 1 - before):line - 1]:
        stripped = text.strip()
        if stripped.startswith("//") or stripped.startswith("*") or stripped.startswith("/*"):
            picked.append(stripped.lstrip("/* ").strip())
    return " ".join(picked)
