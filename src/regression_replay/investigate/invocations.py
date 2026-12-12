"""Command lines a report runs, with what they printed, parsed from shell transcripts and inline prose.

A report shows ``$ hello --name`` followed by ``Error: Option '--name' requires an argument.``, or says
"`python example.py --number` outputs `Hello, number is: 0!`". Each such invocation keeps its arguments exactly
(absent options, a flag with no value, explicit and empty values, quoted strings with spaces, repeated flags,
``--opt=value``), the output shown after it, whether the report presents it as observed or expected behaviour,
the version the surrounding text attributes it to (an intro line such as "Click 8.3.0:" or a ``pip install pkg==X``
earlier in the same transcript), and the exact quote. Nothing is executed; the program name is dropped and only
the arguments are kept, so they can be replayed through a template against a command declared from literals.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import asdict, dataclass, field

from .version_text import TagIndex, index, versions_in

FENCE = re.compile(r"```[ \t]*([\w+-]*)[^\n]*\n(.*?)```", re.S)
PROMPT = re.compile(r"^\s*(?:[\w@~:./\\-]*\s*)?(?:\$|%|❯|➜|»|PS [^>\n]{0,80}>)\s+(?P<cmd>\S.*?)\s*$")
INLINE_RUN = re.compile(r"`(?P<cmd>[^`\n]{1,200})`\s*(?:outputs?|prints?|gives?|returns?|shows?|results? in|produces?|"
                        r"displays?|->|→|=>)\s*:?\s*`(?P<out>[^`\n]{0,300})`(?P<mark>[^\n`]{0,6})")
HEADING = re.compile(r"^\s*(?:#{1,6}\s+(?P<h>.+?)|\*\*(?P<b>[^*\n]{2,80})\*\*\s*:?)\s*$")
EXPECT = re.compile(r"(?i)\b(expect\w*|should (?:work|be|print|output|show|give|return)|desired|correct (?:output|behaviou?r)|"
                    r"would like|ought to)\b")
ACTUAL = re.compile(r"(?i)\b(actual(?:ly)?|instead|but got|currently|observed)\b")
INTERPRETERS = re.compile(r"^(?:python(?:\d(?:\.\d+)?)?|py|pypy3?)$")
RUNNERS = {"uv": "run", "poetry": "run", "pipenv": "run", "hatch": "run", "pdm": "run"}
SHELL_LANGS = {"", "shell", "sh", "bash", "zsh", "console", "shell-session", "shellsession", "text", "txt", "cmd",
               "powershell", "ps", "ps1", "terminal", "output", "plain", "plaintext", "none"}
ERROR_OUTPUT = re.compile(r"(?i)^\s*(?:error|usage|traceback|[A-Z]\w*(?:Error|Exception)\b)|requires an argument|"
                          r"no such option|invalid value|got unexpected extra")
FAIL_MARK = re.compile(r"❌|✗|✘|:x:|\(fails?\)|\(wrong\)")
OK_MARK = re.compile(r"✅|✓|✔|:white_check_mark:|:heavy_check_mark:")
PIP_INSTALL = re.compile(r"(?i)\bpip3?\s+install\s+(?:-\S+\s+)*['\"]?(?P<pkg>[A-Za-z][\w.\-]*)\s*==\s*(?P<ver>[\w.]+)")
INSTALLED = r"(?i)\bSuccessfully installed\b.*?(?<![\w.-]){pkg}-(?P<ver>\d[\w.]*?)(?=\s|$)"
MAX_INVOCATIONS = 16


@dataclass
class Invocation:
    argv: list[str]
    program: str
    side: str = "observed"              # "observed" | "expected"
    output: str | None = None
    version: str | None = None          # repository tag the surrounding text attributes it to
    version_basis: str | None = None    # how the version was attributed
    env: dict = field(default_factory=dict)
    marker: str | None = None           # "fail" | "ok" when the report marks the line
    quote: str = ""
    span: list[int] = field(default_factory=list)
    source_url: str = ""
    author: str = ""
    role: str | None = None
    created_at: str | None = None
    form: str = "transcript"            # "transcript" | "inline"

    @property
    def looks_failed(self) -> bool:
        return self.marker == "fail" or bool(self.output and ERROR_OUTPUT.search(self.output))

    def as_dict(self) -> dict:
        return asdict(self)


def split_command(cmd: str, programs: set[str]) -> tuple[str, list[str], dict] | None:
    """(program as written, argv, env) when ``cmd`` runs a Python script, a module, or one of ``programs``
    (command names declared in the report's code); None for anything else (cat, pip, git, ...)."""
    try:
        tokens = shlex.split(cmd, posix=True)
    except ValueError:
        return None
    env = {}
    while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]):
        k, _, v = tokens.pop(0).partition("=")
        env[k] = v
    if tokens and tokens[0] in RUNNERS and len(tokens) > 1 and tokens[1] == RUNNERS[tokens[0]]:
        tokens = tokens[2:]
    if not tokens:
        return None
    head = tokens[0]
    if INTERPRETERS.match(head):
        if len(tokens) > 2 and tokens[1] == "-m":
            return " ".join(tokens[:3]), tokens[3:], env
        if len(tokens) > 1 and tokens[1].endswith(".py"):
            return " ".join(tokens[:2]), tokens[2:], env
        return None
    name = head.rsplit("/", 1)[-1]
    if head.endswith(".py") or name in programs or (head.startswith("./") and name):
        return head, tokens[1:], env
    return None


def _context(text: str, start: int) -> tuple[str, str]:
    """The nearest heading above ``start`` and the last non-empty line before it."""
    lines = text[:start].splitlines()
    intro = next((ln.strip() for ln in reversed(lines) if ln.strip()), "")
    above = text[:text.rfind("\n", 0, start) + 1].splitlines()  # the current line is never its own heading
    heading = next((ln.strip() for ln in reversed(above) if HEADING.match(ln)), "")
    return heading, intro


def _side(heading: str, intro: str) -> str:
    """Expected when the line before the block (or failing that, the section heading) says so."""
    if EXPECT.search(intro):
        return "expected"
    if ACTUAL.search(intro):
        return "observed"
    return "expected" if EXPECT.search(heading) else "observed"


def parse(text: str, tags, programs: set[str], package: str | None, own=(), source_url: str = "", author: str = "",
          role: str | None = None, created_at: str | None = None) -> list[Invocation]:
    """Invocations in a document's text: prompt lines in fenced blocks (their output is the lines up to the next
    prompt), and inline "`cmd` outputs `text`" sentences."""
    text = text or ""
    idx: TagIndex = index(tags)
    out: list[Invocation] = []
    for m in FENCE.finditer(text):
        lang, body = m.group(1).lower(), m.group(2)
        if lang not in SHELL_LANGS:
            continue
        heading, intro = _context(text, m.start())
        side = _side(heading, intro)
        intro_versions = versions_in(intro, idx, own)
        version = intro_versions[0] if len(intro_versions) == 1 else None
        basis = f"the line before the block names it: {intro[:120]!r}" if version else None
        lines = body.splitlines()
        offset = m.start(2)
        pos = 0
        current: Invocation | None = None
        for line in lines:
            line_start = offset + pos
            pos += len(line) + 1
            pm = PROMPT.match(line)
            if pm:
                cmd = pm.group("cmd")
                pip = PIP_INSTALL.search(cmd)
                if pip and package and pip.group("pkg").lower().replace("_", "-") == package.lower().replace("_", "-"):
                    tag = idx.tag(pip.group("ver"))
                    version, basis = (tag, f"installed by {cmd.strip()!r} in the same transcript") if tag else (None, None)
                current = None
                split = split_command(cmd, programs)
                if split is None:
                    continue
                program, argv, env = split
                current = Invocation(argv=argv, program=program, side=side, output="", version=version, version_basis=basis,
                                     env=env, quote=line.strip()[:300], span=[line_start, line_start + len(line)],
                                     source_url=source_url, author=author, role=role, created_at=created_at)
                out.append(current)
                continue
            if package:
                inst = re.search(INSTALLED.format(pkg=re.escape(package)), line)
                if inst and idx.tag(inst.group("ver")):
                    version, basis = idx.tag(inst.group("ver")), f"the transcript installed it: {line.strip()[:120]!r}"
                    current = None
                    continue
            if current is not None and line.strip():
                current.output = ((current.output + "\n") if current.output else "") + line.rstrip()
                current.span[1] = line_start + len(line)
    for m in INLINE_RUN.finditer(text):
        split = split_command(m.group("cmd"), programs)
        if split is None:
            continue
        program, argv, env = split
        heading, intro = _context(text, m.start())
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        line = text[line_start:line_end if line_end >= 0 else len(text)]
        vs = versions_in(line, idx, own)
        mark = "fail" if FAIL_MARK.search(m.group("mark") or "") else "ok" if OK_MARK.search(m.group("mark") or "") else None
        out.append(Invocation(argv=argv, program=program, side=_side(heading, ""),
                              output=m.group("out"), version=vs[0] if len(vs) == 1 else None,
                              version_basis="named in the same line" if len(vs) == 1 else None, env=env, marker=mark,
                              quote=line.strip()[:300], span=[m.start(), m.end()], source_url=source_url, author=author,
                              role=role, created_at=created_at, form="inline"))
    for inv in out:
        if inv.output == "":
            inv.output = None
    return out[:MAX_INVOCATIONS]


def option_names(decls: list[str]) -> set[str]:
    return {part for d in decls for part in d.split("/") if part.startswith("-")}


def matches_option(inv: Invocation, decls: list[str]) -> tuple[bool, list[str]]:
    """Whether an invocation exercises only this option (or nothing). Returns (usable, unsupported reasons)."""
    names = option_names(decls)
    reasons = []
    used = set()
    for a in inv.argv:
        if a.startswith("-") and a != "-":
            name = a.split("=", 1)[0]
            if name in names:
                used.add(name)
            elif not re.match(r"^-\d", a):
                reasons.append(f"passes {name}, which the report's single-option configuration does not declare")
    if inv.env:
        reasons.append("sets environment variables (" + ", ".join(sorted(inv.env)) + "), which the template does not apply")
    return (not reasons), reasons
