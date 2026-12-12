"""GLiNER output as typed proposals that the deterministic code validates before anything may use them.

Every SIE extraction or classification result becomes zero or more ``Proposal`` objects of one of ``KINDS``. A
proposal is accepted only when all of these hold:

- schema: a known kind, a value of the right type and size;
- source: the document it cites is one of the investigation's recorded documents;
- quote: a non-empty quote that appears verbatim in that document, and the value appears in the quote (a number for
  a duplicate or fix claim appears as ``#N``);
- author: fix claims and statements of intent come from a maintainer (MEMBER, OWNER or COLLABORATOR);
- time: the document was written no later than the perspective's cutoff;
- known refs: a version is a known tag, a duplicate or fix claim names a known issue or PR;
- allowed experiment: an invocation is a single call of an allowed function with literal arguments only.

Only ``version`` (``PLAN_FIELDS``) can change a plan, and a changed plan has a new scope digest, so it needs a new
approval. No kind can carry a verdict, an outcome, an approval or a closure: SIE never awards a verification and never
authorises execution. The stage stays experimental while its measurement (docs/sie-reranker.md) shows no accepted
proposal that changes a plan the deterministic rules made.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field, replace
from typing import Callable, Iterable

from ..models import digest
from .version_text import TagIndex

KINDS = ("version", "invocation", "expected", "observed", "duplicate", "fix_claim", "contradiction", "intent")
PLAN_FIELDS = ("version",)
MAINTAINER_ONLY = ("fix_claim", "intent")
MAINTAINER_ASSOCIATIONS = ("MEMBER", "OWNER", "COLLABORATOR")
MAX_TEXT = 300
MAX_VERSION = 40
EXTRACT_MODEL = "fastino/gliner2-large-v1"
DECIDE_MODEL = "fastino/GLiNER2.5-Decide"
PROPOSAL_SCHEMA = {
    "version": "a version string that is a known tag of the package",
    "invocation": "one call of an allowed function with literal arguments, quoted from the report",
    "expected": "what the reporter expected, quoted",
    "observed": "what actually happened, quoted",
    "duplicate": "an issue number the text says this report duplicates, quoted as #N",
    "fix_claim": "an issue or PR number a maintainer says fixed it, quoted as #N",
    "contradiction": "a statement that contradicts the report (cannot reproduce, works for me), quoted",
    "intent": "a maintainer statement of intended behaviour, quoted",
}
FIELD_KINDS = {"versions": "version", "trigger": "invocation", "observed": "observed", "expected": "expected"}
STANCE_KINDS = {"fixed": "fix_claim", "disputes": "intent"}
FIX_QUOTE = re.compile(r"(?i)\b(?:fixed|resolved|closed|addressed)\s+(?:by|in|with|via)\s+(?:PR\s*)?#(\d+)")
INTENT_QUOTE = re.compile(r"(?i)[^.\n]{0,80}\b(?:intended|by design|not a bug|expected behaviou?r|works as designed|"
                          r"won'?t fix)\b[^.\n]{0,120}")


@dataclass(frozen=True)
class SourceDoc:
    url: str
    author: str
    association: str
    created_at: str
    text: str


@dataclass
class Context:
    docs: dict[str, SourceDoc]
    cutoff: str | None
    tags: set[str]
    known_issues: set[int]
    allowed_callables: set[str]
    package: str | None = None


@dataclass
class Proposal:
    kind: str
    value: object
    issue: int
    source_url: str
    quote: str
    stage: str
    model: str
    call_id: str
    score: float | None = None          # the model's own score; recorded, never used to accept
    status: str = "proposed"            # proposed | accepted | rejected
    reasons: list[str] = field(default_factory=list)
    author: str | None = None
    created_at: str | None = None
    role: str | None = None             # reporter | maintainer | other

    def to_dict(self) -> dict:
        return {"kind": self.kind, "value": self.value, "issue": self.issue, "source_url": self.source_url,
                "quote_digest": "sha256:" + digest(self.quote)[:16], "stage": self.stage, "model": self.model,
                "call_id": self.call_id, "score": self.score, "status": self.status, "reasons": list(self.reasons),
                "author_role": self.role, "created_at": self.created_at}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _quoted(needle: str, hay: str) -> bool:
    n = _norm(needle)
    return bool(n) and n in _norm(hay)


def _issue_ref(n, text: str) -> bool:
    return re.search(rf"#{int(n)}\b", text or "") is not None


def _role(p: Proposal, doc: SourceDoc, ctx: Context) -> str:
    if doc.association in MAINTAINER_ASSOCIATIONS:
        return "maintainer"
    body = next((d for u, d in ctx.docs.items() if re.search(rf"/issues/{p.issue}$", u)), None)
    return "reporter" if body is not None and body.author == doc.author else "other"


def _known_version(value: str, ctx: Context) -> bool:
    value = value.strip()
    if ctx.package and value.lower().startswith(ctx.package.lower() + " "):
        value = value[len(ctx.package) + 1:].strip()          # "click 7.1.2" names the package's own version
    if value in ctx.tags:
        return True
    tags = TagIndex(ctx.tags)
    number = TagIndex.number(value) or value.lstrip("vV")
    return number is not None and tags.tag(number) is not None


def _dotted(node) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _allowed_call(value: str, allowed: set[str]) -> str | None:
    """None when ``value`` is one call of an allowed function with literal arguments; else why not."""
    try:
        tree = ast.parse(value.strip(), mode="eval")
    except SyntaxError:
        return "the invocation is not a single Python expression, so it is not an allowed experiment"
    call = tree.body
    if not isinstance(call, ast.Call):
        return "the invocation is not a function call, so it is not an allowed experiment"
    name = _dotted(call.func)
    if name is None or name not in allowed:
        return f"{name or 'the called expression'} is not an allowed experiment (allowed: {', '.join(sorted(allowed)) or 'none'})"
    for arg in [*call.args, *(k.value for k in call.keywords)]:
        try:
            ast.literal_eval(arg)
        except (ValueError, SyntaxError, TypeError):
            return "the invocation's arguments are not all literals, so it is not an allowed experiment"
    if any(k.arg is None for k in call.keywords):
        return "the invocation unpacks keyword arguments, so it is not an allowed experiment"
    return None


def _schema(p: Proposal) -> list[str]:
    if p.kind not in KINDS:
        return [f"schema: '{p.kind}' is not a proposal kind (allowed: {', '.join(KINDS)})"]
    if p.kind in ("duplicate", "fix_claim"):
        if isinstance(p.value, bool) or not isinstance(p.value, int) or p.value <= 0:
            return [f"schema: a {p.kind} names an issue or PR number"]
        return []
    if not isinstance(p.value, str) or not p.value.strip():
        return [f"schema: a {p.kind} is a non-empty string"]
    limit = MAX_VERSION if p.kind == "version" else MAX_TEXT
    if len(p.value) > limit:
        return [f"schema: a {p.kind} is at most {limit} characters (got {len(p.value)})"]
    return []


def validate(p: Proposal, ctx: Context) -> Proposal:
    """A copy of ``p`` with status, reasons, author, time and role filled in. Never raises on bad input."""
    reasons = _schema(p)
    doc = ctx.docs.get(p.source_url)
    author = created = role = None
    if doc is None:
        reasons.append(f"source {p.source_url} is not one of the recorded documents")
    else:
        author, created, role = doc.author, doc.created_at, _role(p, doc, ctx)
        if not _norm(p.quote):
            reasons.append("no source quote: a model score alone is not evidence")
        elif not _quoted(p.quote, doc.text):
            reasons.append("the quote is not quoted verbatim in the source")
        elif p.kind in ("duplicate", "fix_claim"):
            if not isinstance(p.value, bool) and isinstance(p.value, int) and not _issue_ref(p.value, p.quote):
                reasons.append(f"#{p.value} is not quoted in the source quote")
        elif isinstance(p.value, str) and not _quoted(p.value, p.quote):
            reasons.append("the value is not quoted in the source quote")
        if ctx.cutoff and created and created > ctx.cutoff:
            reasons.append(f"written {created}, after the cutoff {ctx.cutoff}")
        if p.kind in MAINTAINER_ONLY and role != "maintainer":
            reasons.append(f"a {p.kind} counts only from a maintainer; this author is the {role}")
    if not reasons or all(not r.startswith("schema") for r in reasons):
        if p.kind == "version" and isinstance(p.value, str) and not _known_version(p.value, ctx):
            reasons.append(f"'{p.value}' is not a known version of {ctx.package or 'the package'}")
        if p.kind in ("duplicate", "fix_claim") and isinstance(p.value, int) and p.value not in ctx.known_issues:
            reasons.append(f"#{p.value} is not a known issue or PR")
        if p.kind == "invocation" and isinstance(p.value, str):
            why = _allowed_call(p.value, ctx.allowed_callables)
            if why:
                reasons.append(why)
    return replace(p, status="rejected" if reasons else "accepted", reasons=reasons, author=author, created_at=created,
                   role=role)


# ----------------------------------------------------------------------------------------------- from recorded shapes
def from_fields(issue: int, call_id: str, fields: dict, doc: SourceDoc) -> list[Proposal]:
    """Recorded ``extraction.fields`` output (``FIELD_SCHEMA``) as proposals. GLiNER2 extracts spans, so the value is
    its own quote; the quote check still has to find it in the document."""
    out = []
    for name, kind in FIELD_KINDS.items():
        raw = (fields or {}).get(name)
        values = raw if isinstance(raw, list) else [raw]
        for v in values:
            if isinstance(v, str) and v.strip():
                out.append(Proposal(kind=kind, value=v.strip(), issue=issue, source_url=doc.url, quote=v.strip(),
                                    stage="extraction.fields", model=EXTRACT_MODEL, call_id=call_id))
    return out


def fix_quote(text: str) -> tuple[str | None, list[int]]:
    m = FIX_QUOTE.search(text or "")
    return (m.group(0), [int(m.group(1))]) if m else (None, [])


def intent_quote(text: str) -> str | None:
    m = INTENT_QUOTE.search(text or "")
    return m.group(0).strip() if m else None


def from_stance(issue: int, call_id: str, label: str, p: float | None, doc: SourceDoc, rule_quote: str | None = None,
                rule_refs: Iterable[int] | None = None) -> list[Proposal]:
    """A recorded ``classification.stance`` label as a proposal. The label's probability is kept as ``score`` but is
    never evidence: without a quote found by the deterministic rules the proposal is rejected."""
    kind = STANCE_KINDS.get(label)
    if kind is None:
        return []
    refs = list(rule_refs or [])
    value = (refs[0] if refs else None) if kind == "fix_claim" else (rule_quote or None)
    return [Proposal(kind=kind, value=value, issue=issue, source_url=doc.url, quote=rule_quote or "",
                     stage="classification.stance", model=DECIDE_MODEL, call_id=call_id,
                     score=None if p is None else round(float(p), 3))]


# ----------------------------------------------------------------------------------------------- effect on a plan
def plan_with(plan, proposals: list[Proposal], resolve: Callable[[str], str | None]):
    """The plan with every accepted, resolvable, not yet present ``version`` proposal added as a reported version.
    Returns (new plan, change). A changed scope digest means the old approval no longer covers the plan."""
    from .models import VersionRef
    have = {v.label for v in plan.versions} | {v.ref for v in plan.versions}
    shas = {v.sha for v in plan.versions}
    added, present, unresolved, ignored, versions = [], [], [], 0, list(plan.versions)
    for p in proposals:
        if p.status != "accepted" or p.kind not in PLAN_FIELDS:
            ignored += 1
            continue
        sha = resolve(p.value)
        if p.value in have or (sha and sha in shas):
            present.append(p.value)
            continue
        if not sha:
            unresolved.append(p.value)
            continue
        versions.append(VersionRef(label=p.value, ref=p.value, sha=sha, kind="reported",
                                   role=f"reported (validated SIE proposal {p.call_id})", basis="reported"))
        have.add(p.value)
        shas.add(sha)
        added.append(p.value)
    data = plan.model_dump()
    data["versions"] = [v.model_dump() for v in versions]
    if added and plan.max_executions == len(plan.versions) * plan.max_repeats:
        data["max_executions"] = 0          # recomputed: the cap grows with the window, as for any new plan
    if added:
        data["notes"] = [*plan.notes, f"version(s) {', '.join(added)} added from validated SIE proposals; "
                                      "the scope changed, so the plan needs a new approval"]
    new = type(plan).model_validate(data)
    before, after = digest(plan.scope()), digest(new.scope())
    return new, {"added_versions": added, "already_present": present, "unresolved": unresolved, "ignored": ignored,
                 "scope_digest_before": before, "scope_digest_after": after, "needs_new_approval": before != after}
