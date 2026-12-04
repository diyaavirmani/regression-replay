"""Typed records shared by every stage. Persisted records are plain JSON produced from these models."""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Verdict = Literal["VERIFIED", "NOT_DEMONSTRATED", "STILL_FAILING", "POSSIBLE_REGRESSION", "UNVERIFIED", "BLOCKED"]
Observable = Literal["missing_exception", "assertion_mismatch", "exception_raised"]
SCHEMA_VERSION = "1"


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


class ExpectedFailure(Strict):
    """The failure the reported bug should cause on the baseline, frozen before any execution.

    ``missing_exception``  the old code accepts input that should be rejected; the test's
                           expected-exception assertion fails because nothing was raised.
    ``assertion_mismatch`` the old code returns a wrong observable value; an assertion in the
                           test body fails.
    ``exception_raised``   the old code raises one of ``exception_types`` from production code.
    """

    observable: Observable
    exception_types: list[str] = Field(default_factory=list)
    assertion_terms: list[str] = Field(default_factory=list)

    @field_validator("exception_types", "assertion_terms")
    @classmethod
    def _clean(cls, values: list[str]) -> list[str]:
        cleaned = [v.strip() for v in values if v and v.strip()]
        if any(len(v) > 80 for v in cleaned):
            raise ValueError("terms must be short")
        return cleaned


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

    def query_text(self) -> str:
        """The text sent to rankers. It contains only the public report, never test names or answers."""
        parts = [self.issue_title, self.reported_symptom, self.expected_behavior]
        if self.triggering_input:
            parts.append("Input: " + self.triggering_input)
        if self.affected_component:
            parts.append("Component: " + self.affected_component)
        return "\n".join(p.strip() for p in parts if p and p.strip())

    def fingerprint(self) -> str:
        return digest(self.model_dump())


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
