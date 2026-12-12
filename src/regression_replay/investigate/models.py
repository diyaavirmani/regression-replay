"""Records of a V2 investigation: "Can we close this issue?"

V2 sits on top of the V1 replay engine and never changes V1 verdicts. Every fact keeps its provenance
(source URL, quote, and whether it was reported, inferred or derived), every version is an immutable
commit SHA, and every outcome is computed deterministically from recorded executions.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, field_validator

from ..models import Strict, digest

Basis = Literal["reported", "inferred", "derived"]
Perspective = Literal["at_merge", "after_merge"]

# Investigation outcome layer (V2). Separate from the V1 verdicts in ``models.Verdict``.
Outcome = Literal[
    "RESOLVED_FOR_SCENARIO",  # reproduced before the fix, expected behaviour observed with it
    "STILL_REPRODUCIBLE",     # the reported symptom persists with the fix
    "REPRODUCED",             # the symptom was observed, but no fixed revision was compared
    "NOT_REPRODUCED",         # the symptom was not observed in the recorded attempts
    "PRESERVED",              # a control: the behaviour that should stay the same did stay the same
    "INTERMITTENT",           # repeated runs disagree
    "INCOMPATIBLE",           # the experiment cannot run meaningfully on this version
    "INCONCLUSIVE",           # evidence incomplete or unreliable
    "NEEDS_CLARIFICATION",    # expected behaviour is undefined or disputed
    "NOT_EXECUTED",           # no supported test or template; nothing ran
    "BLOCKED",                # refused by policy
]
VersionStatus = Literal["REPRODUCED", "EXPECTED", "OTHER", "INTERMITTENT", "INCOMPATIBLE", "INCONCLUSIVE", "NOT_RUN"]


class Source(Strict):
    url: str
    kind: Literal["pr", "pr_comment", "review_comment", "issue", "issue_comment", "commit", "release", "test"]
    number: int | None = None
    author: str = ""
    author_association: str = ""
    created_at: str = ""
    retrieved_at: str = ""


AuthorRole = Literal["reporter", "maintainer", "other_user", "external", "agent", "git"]


class Fact(Strict):
    """One extracted condition with its provenance. ``reported`` = stated in the source,
    ``inferred`` = an assumption the extractor made, ``derived`` = computed (for example from Git).

    The optional fields (added later; older records load without them) say who wrote the source (``role``: the
    reporter, a maintainer, another user, an external example such as a linked file in another repository, the
    agent's own inference, or Git), when (``created_at``), where in the source text the quote starts and ends
    (``span``, character offsets), how the extractor read it (``interpretation``), which version it is about
    (``version``, the repository tag or label) and what is uncertain about it (``uncertainty``)."""

    field: str
    value: Any
    basis: Basis
    source_url: str
    quote: str = ""
    role: AuthorRole | None = None
    created_at: str | None = None
    span: list[int] | None = None
    interpretation: str | None = None
    version: str | None = None
    uncertainty: str | None = None

    @field_validator("quote")
    @classmethod
    def _short(cls, q: str) -> str:
        return q[:400]


class Expectation(Strict):
    """A typed predicate over one observation. Never free text."""

    kind: Literal["equals", "raises", "no_exception", "as_observed_on"]
    value: Any = None            # for equals: a JSON literal compared with the observed value
    exception: str | None = None  # for raises: an exception class name
    type_name: str | None = None  # for equals: the observed type name when it is not the literal's own (e.g. NoneType)
    version: str | None = None    # for as_observed_on: the version label whose measured behaviour defines this side
    resolved_from: str | None = None  # set when a relative predicate was resolved from a measurement

    def describe(self) -> str:
        suffix = f" (as measured on {self.resolved_from})" if self.resolved_from else ""
        if self.kind == "equals":
            return f"returns {self.value!r}" + (f" ({self.type_name})" if self.type_name else "") + suffix
        if self.kind == "raises":
            return f"raises {self.exception}" + suffix
        if self.kind == "as_observed_on":
            return f"behaves as measured on {self.version}"
        return "completes without an exception" + suffix

    @property
    def relative(self) -> bool:
        return self.kind == "as_observed_on"


class ExperimentSpec(Strict):
    """A reviewable experiment: an existing test, or a typed template rendered into a test-only file."""

    id: str
    scenario_id: str
    template: Literal["click_option", "python_call", "existing_test"]
    params: dict
    symptom: Expectation | None = None
    expected: Expectation | None = None
    role: Literal["scenario", "control", "contrast"] = "scenario"
    varies: str | None = None          # for contrast experiments: the one field changed
    derived_from: str | None = None    # the experiment this one is a controlled variation of
    rationale: str = ""

    @field_validator("id", "scenario_id")
    @classmethod
    def _ident(cls, v: str) -> str:
        import re
        if not re.match(r"^[a-z0-9][a-z0-9_]{0,60}$", v):
            raise ValueError(f"invalid identifier {v!r}")
        return v

    def fingerprint(self) -> str:
        return digest(self.model_dump(exclude={"rationale"}))


class Scenario(Strict):
    id: str
    title: str
    perspective: Perspective
    sources: list[str]
    component: list[Fact] = Field(default_factory=list)
    reported_versions: list[Fact] = Field(default_factory=list)
    runtime: list[Fact] = Field(default_factory=list)
    trigger: list[Fact] = Field(default_factory=list)
    preconditions: list[Fact] = Field(default_factory=list)
    configuration: list[Fact] = Field(default_factory=list)
    actions: list[Fact] = Field(default_factory=list)
    observed: list[Fact] = Field(default_factory=list)
    expected: list[Fact] = Field(default_factory=list)
    observable_failure: list[Fact] = Field(default_factory=list)
    exception: list[Fact] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list)
    uncertainty: list[str] = Field(default_factory=list)
    extraction: dict = Field(default_factory=dict)
    signature: dict = Field(default_factory=dict)  # normalised conditions used to compare scenarios

    def facts(self) -> list[Fact]:
        out = []
        for name in ("component", "reported_versions", "runtime", "trigger", "preconditions", "configuration",
                     "actions", "observed", "expected", "observable_failure", "exception"):
            out.extend(getattr(self, name))
        return out


class RelatedIssue(Strict):
    number: int
    title: str
    url: str
    state: str
    created_at: str
    closed_at: str | None = None
    author: str = ""
    reported_symptom: str = ""
    relationships: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    explicit: bool = False
    after_merge: bool = False
    reproduction_info: Literal["sufficient", "partial", "insufficient"] = "insufficient"
    ranks: dict[str, int] = Field(default_factory=dict)      # strategy -> 1-based rank
    scores: dict[str, float] = Field(default_factory=dict)   # strategy -> raw score
    historical: dict = Field(default_factory=dict)            # at_merge: reconstructed state/title and their basis


class VersionRef(Strict):
    label: str
    ref: str
    sha: str
    kind: Literal["release", "pre_fix", "fix", "reported", "development", "base"]
    date: str = ""
    contains_fix: bool | None = None
    # Added later (older records load without them): why this version is in the window ("reported bad",
    # "supplied", "first release containing the fix", "suspected introducing change", ...), whether that came from
    # the reports, from Git or from the operator, and the version as written in reports when it differs from the tag.
    role: str = ""
    basis: Literal["reported", "derived", "supplied", ""] = ""
    normalised: str | None = None

    @field_validator("sha")
    @classmethod
    def _sha(cls, v: str) -> str:
        import re
        if not re.match(r"^[0-9a-f]{40}$", v):
            raise ValueError("versions must resolve to a full commit SHA")
        return v


class Observation(Strict):
    experiment_id: str
    spec_digest: str
    returned: str | None = None
    returned_type: str | None = None
    returned_json: Any = None
    exception: str | None = None
    message: str | None = None
    warnings: list[str] = Field(default_factory=list)
    exit_code: int | None = None
    output: str | None = None
    classification: Literal["symptom", "expected", "other", "incompatible", "invalid"] = "invalid"
    note: str = ""


class ExecutionRun(Strict):
    """One fresh container on one version, running every approved experiment for that version once."""

    version: str
    sha: str
    repeat: int
    started_at: str
    finished_at: str
    duration_s: float
    exit_code: int | None
    timed_out: bool
    image: str
    test_file: str
    test_file_sha256: str
    observations: list[Observation] = Field(default_factory=list)
    junit: dict[str, str] = Field(default_factory=dict)   # experiment id -> passed/failed/error/skipped/missing
    problems: list[str] = Field(default_factory=list)
    infrastructure: bool = False
    evidence_dir: str = ""
    imported_from: str | None = None


class VersionResult(Strict):
    experiment_id: str
    version: str
    sha: str
    executions: int
    symptom: int = 0
    expected: int = 0
    other: int = 0
    incompatible: int = 0
    invalid: int = 0
    status: VersionStatus = "NOT_RUN"
    observed: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class ScenarioOutcome(Strict):
    scenario_id: str
    experiment_id: str | None
    outcome: Outcome
    reasons: list[str]
    versions: list[VersionResult] = Field(default_factory=list)
    earliest_expected_tested: str | None = None
    resolved_symptom: str | None = None
    resolved_expected: str | None = None
    claim_checks: list[dict] = Field(default_factory=list)  # reporter's literal claims compared with measurements
    changed_by_pr: str | None = None  # set when the PR's parent (pre-fix) and merge commit (fix) behaved differently
    v1_verdicts: list[dict] = Field(default_factory=list)  # V1 verdicts reused, never changed
    limits: list[str] = Field(default_factory=list)


class Contrast(Strict):
    """The smallest reported difference between two scenarios, and what the controlled pair showed."""

    left: str
    right: str
    field: str
    left_value: Any
    right_value: Any
    experiments: list[str] = Field(default_factory=list)
    finding: str = ""
    behaviour_changed: bool | None = None


class BackportFinding(Strict):
    version: str
    sha: str
    contains_fix: bool | None
    supported: str  # "yes" | "no" | "unknown"
    symptom: str     # summary of execution evidence on this version
    implementation: str
    recommendation: Literal["Verified in the tested release", "Fix available in a newer tested release",
                            "Backport investigation recommended", "Separate implementation may be necessary",
                            "Release support status unknown", "Insufficient execution evidence", "Human review required",
                            "Not affected in the tested scenarios"]
    reasons: list[str] = Field(default_factory=list)


class Recommendation(Strict):
    issue: int | None
    scenario_ids: list[str]
    action: Literal["Evidence supports closure for the reported scenario", "Keep open for further investigation",
                    "Request additional reproduction information", "Clarify intended behaviour",
                    "Review whether a release backport is required", "Add a regression test for an uncovered scenario",
                    "Consider linking related issues", "Review a behaviour change introduced by the PR",
                    "Run the planned experiments before deciding", "Review the closure decision",
                    "No action from this investigation"]
    reasons: list[str]
    draft_response: str = ""
