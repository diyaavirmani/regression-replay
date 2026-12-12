"""Typed records shared by every stage. Persisted records are plain JSON produced from these models."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Verdict = Literal["VERIFIED", "NOT_DEMONSTRATED", "STILL_FAILING", "POSSIBLE_REGRESSION", "UNVERIFIED", "BLOCKED"]
Observable = Literal["missing_exception", "assertion_mismatch", "exception_raised"]
SCHEMA_VERSION = "1"
# Versions that are recorded separately and never inferred from one another:
#   WORKFLOW_VERSION  the plan -> approve -> execute -> decide workflow and its approval scope;
#   EVIDENCE_SCHEMA   the side records a run writes ("1": no direct observations; "2": ``SideRun.observations``);
#   verify.RULES      the verifier rules that turned evidence into a verdict ("1", "2" frozen; "3" current).
WORKFLOW_VERSION = "1"
EVIDENCE_SCHEMA = "2"
# Observables that any failing assertion of the right kind would show. On their own they cannot tell one reported
# input from another input in the same test, so a claim that uses them must also name a specific condition.
GENERIC_OBSERVABLES = frozenset({"missing_exception", "assertion_mismatch"})
WILDCARD = re.compile(r"\s*(?:\.\.\.|…)\s*")


def squash(text: str) -> str:
    """Whitespace-insensitive form used for every condition comparison."""
    return re.sub(r"\s+", "", text or "")


def fragment_pieces(fragment: str) -> list[str]:
    """A condition fragment with ``...`` wildcards, split into the literal pieces that must appear in order."""
    return [squash(p) for p in WILDCARD.split(fragment) if squash(p)]


def is_specific(fragment: str) -> bool:
    """A single plain word (``null``, ``warn``, ``fractional``) is too generic to tell one input from another."""
    pieces = fragment_pieces(fragment)
    joined = "".join(pieces)
    if len(joined) < 3:
        return False
    return not (len(pieces) == 1 and re.fullmatch(r"[A-Za-z]+", fragment.strip()))


def digest(value) -> str:
    """Stable SHA-256 over canonical JSON (or raw bytes / text)."""
    if isinstance(value, bytes):
        data = value
    elif isinstance(value, str):
        data = value.encode()
    else:
        data = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(data).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Condition(Strict):
    """One human-reviewable condition the failing assertion itself must show, quoted from the report.

    ``input``       the minimum input that distinguishes this report from related ones, e.g. ``{"$date": null}``.
    ``observable``  text the failing check must concern, e.g. the warning text ``store: true``.
    At least one fragment of ``any_of`` must appear in the evidence tied to the failing assertion: its own statement,
    its message, the parameter values recorded for that invocation, or the inputs it builds. ``...`` is a wildcard.
    """

    kind: Literal["input", "observable"]
    describe: str
    any_of: list[str] = Field(min_length=1)

    @field_validator("any_of")
    @classmethod
    def _fragments(cls, values: list[str]) -> list[str]:
        cleaned = [v.strip() for v in values if v and v.strip()]
        if not cleaned or any(len(v) > 200 for v in cleaned):
            raise ValueError("a condition needs one or more short fragments")
        return cleaned


class ExpectedFailure(Strict):
    """The failure the reported bug should cause on the baseline, frozen before any execution.

    ``missing_exception``  the old code accepts input that should be rejected; the test's
                           expected-exception assertion fails because nothing was raised.
    ``assertion_mismatch`` the old code returns a wrong observable value; an assertion in the
                           test body fails.
    ``exception_raised``   the old code raises one of ``exception_types`` from production code.

    ``assertion_terms`` is the earlier, flat form of an observable condition (claim files written before
    ``conditions`` existed). Both are matched only against evidence tied to the failing assertion.
    """

    observable: Observable
    exception_types: list[str] = Field(default_factory=list)
    assertion_terms: list[str] = Field(default_factory=list)
    conditions: list[Condition] = Field(default_factory=list)

    @field_validator("exception_types", "assertion_terms")
    @classmethod
    def _clean(cls, values: list[str]) -> list[str]:
        cleaned = [v.strip() for v in values if v and v.strip()]
        if any(len(v) > 80 for v in cleaned):
            raise ValueError("terms must be short")
        return cleaned

    def all_conditions(self) -> list[Condition]:
        """Structured conditions plus the legacy terms, presented the same way to the matcher and to reviewers."""
        legacy = [Condition(kind="observable", describe="the failing assertion names one of the claimed terms",
                            any_of=list(self.assertion_terms))] if self.assertion_terms else []
        return legacy + list(self.conditions)


class ArgumentCondition(Strict):
    """One argument of the reported invocation: where it is (``position`` from 0, or ``keyword``) and its typed value,
    written as a literal in the test's language (``'"iced tea"'``, ``'None'``, ``'0'``, ``'datetime(9999, 12, 31)'``,
    ``'float("inf")'``; Java: ``'"{\\"$date\\": null}"'``).

    ``match = "equals"``         the argument equals the value, type included;
    ``match = "json_contains"``  the argument is a JSON text, and the value, a JSON pattern (``...`` = any one value),
                                 occurs inside it as a whole value or as members of one object."""

    position: int | None = Field(default=None, ge=0)
    keyword: str | None = None
    value: str
    match: Literal["equals", "json_contains"] = "equals"

    @model_validator(mode="after")
    def _one_place(self) -> ArgumentCondition:
        if (self.position is None) == (self.keyword is None):
            raise ValueError("an argument condition names exactly one of position or keyword")
        return self


class InputCondition(Strict):
    """The reported trigger: the callable and the arguments it must receive at the asserted invocation.

    ``callable`` is the called function or method name (``drink``, ``naturaltime``); a qualified call such as
    ``cafe.drink`` matches on its last part. ``exact`` means the invocation has no other arguments than those listed
    (``callable = "calculate_total"``, ``exact = true`` and no arguments is the call ``calculate_total()``).
    ``quote`` is the exact text of the report that states this input; it must occur in the report verbatim, whitespace
    and quotes included, and every argument value must occur in it; the callable must be named in the report."""

    callable: str = Field(pattern=r"^[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*$")
    arguments: list[ArgumentCondition] = Field(default_factory=list)
    exact: bool = False
    quote: str
    language: Literal["python", "java"] = "python"

    @property
    def name(self) -> str:
        return self.callable.rsplit(".", 1)[-1]


class OutcomePredicate(Strict):
    """A typed statement about the reported invocation itself (``scope = "call"``: its return value or exception).

    ``equals``          returns a value equal to ``value`` (a literal in the claim's language), type included;
    ``raises``          raises an exception of type ``type`` (simple or qualified name);
    ``does_not_raise``  completes without raising ``type``;
    ``returns_type``    returns an instance of ``type``."""

    kind: Literal["equals", "raises", "does_not_raise", "returns_type"]
    value: str | None = None
    type: str | None = Field(default=None, pattern=r"^[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*$")
    scope: Literal["call"] = "call"

    @model_validator(mode="after")
    def _operand(self) -> OutcomePredicate:
        if self.kind == "equals" and (self.value is None or self.type is not None):
            raise ValueError("an equals predicate takes a value and no type")
        if self.kind != "equals" and (self.type is None or self.value is not None):
            raise ValueError(f"a {self.kind} predicate takes a type and no value")
        return self

    def describe(self) -> str:
        return {"equals": f"returns {self.value}", "raises": f"raises {self.type}",
                "does_not_raise": f"does not raise {self.type}", "returns_type": f"returns a {self.type}"}[self.kind]


class ProofSpec(Strict):
    """What a positive verdict must establish, in typed form (rules v3).

    ``input``     the reported invocation the failing and the passing check must both exercise;
    ``expected``  what the candidate must show for that invocation;
    ``symptom``   what the baseline shows for it, as reported (optional: by default, ``expected`` does not hold)."""

    input: InputCondition
    expected: OutcomePredicate
    symptom: OutcomePredicate | None = None


class Claim(Strict):
    """A structured, human-confirmed statement of what the fix should change."""

    repository: str
    source_url: str
    issue_title: str
    reported_symptom: str
    triggering_input: str | None = None
    expected_behavior: str
    affected_component: str | None = None
    expected_failure: ExpectedFailure
    observable_assertion: str
    uncertainty: list[str] = Field(default_factory=list)
    clarification_required: str | None = None
    out_of_scope: list[str] = Field(default_factory=list)
    proof: ProofSpec | None = None

    def report_text(self) -> str:
        return "\n".join(x for x in (self.issue_title, self.reported_symptom, self.triggering_input or "",
                                     self.expected_behavior, self.observable_assertion) if x)

    @model_validator(mode="after")
    def _conditions_come_from_the_report(self) -> Claim:
        """Every condition fragment must be quoted from the report text, so it cannot be copied from a test."""
        report = squash(self.report_text())
        for cond in self.expected_failure.conditions:
            for fragment in cond.any_of:
                missing = [p for p in fragment_pieces(fragment) if p not in report]
                if missing:
                    raise ValueError(f"condition fragment {fragment!r} is not quoted from the report text")
        if self.proof is not None:
            self._proof_is_quoted(self.proof)
        return self

    def _proof_is_quoted(self, proof: ProofSpec) -> None:
        """Typed conditions are grounded in the report verbatim (no whitespace squashing): the quote occurs in the
        report, each argument value occurs in the quote, and the callable and each predicate operand in the report."""
        from .values import Unresolved, literal_value, parse_json_pattern

        report = self.report_text()
        quote = proof.input.quote
        if not quote.strip() or quote not in report:
            raise ValueError(f"input quote {quote!r} is not quoted verbatim from the report text")
        if not re.search(rf"(?<![\w$]){re.escape(proof.input.name)}(?![\w$])", report):
            raise ValueError(f"the callable {proof.input.callable!r} is not named in the report text")
        lang = proof.input.language

        def grounded(literal: str, text: str, what: str, json_pattern: bool = False) -> None:
            try:
                value = literal_value(literal, lang)
                if json_pattern:
                    parse_json_pattern(value if isinstance(value, str) else "")
            except Unresolved as exc:
                raise ValueError(f"{what} {literal!r} is not a typed literal: {exc}") from None
            if literal in text or (isinstance(value, str) and value and value in text):
                return
            raise ValueError(f"{what} {literal!r} is not quoted verbatim from the report text")

        for arg in proof.input.arguments:
            grounded(arg.value, quote, "argument value", arg.match == "json_contains")
        for pred in (proof.expected, proof.symptom):
            if pred is None:
                continue
            if pred.kind == "equals":
                grounded(pred.value or "", report, "expected value")
            elif not re.search(rf"(?<![\w$]){re.escape(pred.type.rsplit('.', 1)[-1])}(?![\w$])", report):
                raise ValueError(f"type {pred.type!r} is not named in the report text")

    def query_text(self) -> str:
        """The text sent to rankers. It contains only the public report, never test names or answers."""
        parts = [self.issue_title, self.reported_symptom, self.expected_behavior]
        if self.triggering_input:
            parts.append("Input: " + self.triggering_input)
        if self.affected_component:
            parts.append("Component: " + self.affected_component)
        return "\n".join(p.strip() for p in parts if p and p.strip())

    def fingerprint(self) -> str:
        """Digest of the claim as approved. A claim without structured conditions hashes exactly as it did before
        the ``conditions`` field existed, so fingerprints recorded in older plans still compare equal."""
        data = self.model_dump()
        if not data["expected_failure"]["conditions"]:
            del data["expected_failure"]["conditions"]
        if data["proof"] is None:  # claims without typed proof conditions keep their recorded fingerprints
            del data["proof"]
        return digest(data)


class Candidate(Strict):
    id: str
    selector: str
    framework: Literal["junit5", "pytest"]
    path: str
    container: str
    name: str
    parameter: str | None = None
    change: Literal["added", "modified", "unchanged"] = "unchanged"
    exists_in_baseline: bool = True
    diff_order: int | None = None
    assertions: list[str] = Field(default_factory=list)
    context: str = ""
    symbols: list[str] = Field(default_factory=list)
    source_sha256: str = ""

    def rank_text(self, limit: int = 1400) -> str:
        """Public description of the candidate used by every ranker (identical across strategies)."""
        from .text import split_identifier

        lines = [f"Test {self.container}.{self.name}" + (f" [{self.parameter}]" if self.parameter else ""),
                 "Name words: " + " ".join(split_identifier(self.name))]
        if self.parameter:
            lines.append("Parameter: " + self.parameter)
        if self.symbols:
            lines.append("Uses: " + ", ".join(self.symbols[:12]))
        if self.context:
            lines.append("Setup: " + self.context)
        if self.assertions:
            lines.append("Checks: " + " | ".join(self.assertions[:6]))
        text = "\n".join(lines)
        return text[:limit]


class CandidatePool(Strict):
    repository: str
    baseline: str
    candidate: str
    candidates: list[Candidate]
    discovery_notes: list[str] = Field(default_factory=list)

    def fingerprint(self) -> str:
        return digest([c.model_dump() for c in self.candidates])


class RankedEntry(Strict):
    candidate_id: str
    score: float
    rank: int


class Ranking(Strict):
    strategy: Literal["changed_first", "bm25", "sie", "hybrid"]
    model: str
    query_fingerprint: str
    pool_fingerprint: str
    candidate_count: int
    entries: list[RankedEntry]
    latency_ms: float
    usage: dict = Field(default_factory=dict)
    request_id: str | None = None
    excluded: list[str] = Field(default_factory=list)

    def top(self) -> str:
        return self.entries[0].candidate_id


class AssertionEvidence(Strict):
    """What the failing assertion itself exercised, read from the approved test source at the failing line.

    ``statement``  the whole statement that failed, not just its first line.
    ``bindings``   values recorded for that invocation: the assertion's message argument (JUnit ``msg ==> ...``)
                   or the test function's arguments (pytest prints them first in the report).
    ``inputs``     the string expressions in the statement, evaluated with those bindings.
    ``unresolved`` names used in those expressions whose value the report did not record.
    """

    location: str
    source_sha256: str
    statement: str
    message: str = ""
    bindings: dict[str, str] = Field(default_factory=dict)
    parameter: str | None = None
    inputs: list[str] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)


class TestOutcome(Strict):
    __test__ = False  # not a pytest test class

    classname: str
    name: str
    status: Literal["passed", "failed", "error", "skipped"]
    duration_s: float = 0.0
    failure_type: str | None = None
    failure_message: str | None = None
    failure_location: str | None = None
    failing_line: str | None = None
    production_frames: list[str] = Field(default_factory=list)
    trace_excerpt: str | None = None
    assertion: AssertionEvidence | None = None


class Observation(Strict):
    """A direct observation of one invocation on one revision, recorded by the runner (evidence schema 2).

    Values are Python reprs (or Java literals) of the actual arguments and result, so they keep their types.
    ``source`` says how it was obtained, e.g. "direct probe in the run's container"."""

    callable: str
    arguments: list[str] = Field(default_factory=list)
    keywords: dict[str, str] = Field(default_factory=dict)
    outcome: Literal["returned", "raised"]
    value: str | None = None
    exception: str | None = None
    language: Literal["python", "java"] = "python"
    source: str


class SideRun(Strict):
    """One execution of the selected test on one revision, from one fresh container."""

    side: Literal["baseline", "candidate"]
    repeat: int
    revision: str
    selector: str
    test_file: str
    test_file_sha256: str
    overlay_digest: str | None
    started_at: str
    finished_at: str
    duration_s: float
    exit_code: int | None
    timed_out: bool
    container_image: str
    xml_files: list[dict] = Field(default_factory=list)
    outcomes: list[TestOutcome] = Field(default_factory=list)
    imported_module: dict | None = None
    problems: list[str] = Field(default_factory=list)
    status: Literal["passed", "failed", "invalid"] = "invalid"
    failure_match: bool | None = None
    failure_match_reason: str | None = None
    artifacts: str = ""
    observations: list[Observation] = Field(default_factory=list)
