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

    @model_validator(mode="after")
    def _conditions_come_from_the_report(self) -> Claim:
        """Every condition fragment must be quoted from the report text, so it cannot be copied from a test."""
        report = squash("\n".join(x for x in (self.issue_title, self.reported_symptom, self.triggering_input or "",
                                              self.expected_behavior, self.observable_assertion) if x))
        for cond in self.expected_failure.conditions:
            for fragment in cond.any_of:
                missing = [p for p in fragment_pieces(fragment) if p not in report]
                if missing:
                    raise ValueError(f"condition fragment {fragment!r} is not quoted from the report text")
        return self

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
    strategy: Literal["changed_first", "bm25", "sie"]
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
