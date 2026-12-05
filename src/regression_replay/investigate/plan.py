"""The investigation plan a human approves before anything executes."""
from __future__ import annotations

from pydantic import Field, model_validator

from ..models import Strict
from .models import ExperimentSpec, VersionRef

MAX_REPEATS = 30
MAX_TIME_BUDGET_S = 7200


class InvestigationPlan(Strict):
    investigation_id: str
    created_at: str
    repository: str
    repository_url: str
    pr_url: str
    perspective: str
    package: str | None = None
    versions: list[VersionRef]
    experiments: list[ExperimentSpec] = Field(default_factory=list)
    test_file: str = ""
    test_file_sha256: str = ""
    image: str = ""
    profile_fingerprint: str = ""  # the reviewed repository profile: image, pins, build settings, limits, services
    cache_volume: str = ""
    limits: dict = Field(default_factory=dict)
    services: list[str] = Field(default_factory=list)
    repeats: int = 2
    max_repeats: int = 2
    time_budget_s: int = 900
    max_executions: int = 0
    operations: list[str] = Field(default_factory=lambda: ["prepare_workspace", "execute_experiment"])
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _bounds(self):
        if not 1 <= self.repeats <= self.max_repeats <= MAX_REPEATS:
            raise ValueError(f"repeats must satisfy 1 <= repeats <= max_repeats <= {MAX_REPEATS}")
        if not 30 <= self.time_budget_s <= MAX_TIME_BUDGET_S:
            raise ValueError(f"time budget must be between 30 and {MAX_TIME_BUDGET_S} seconds")
        ceiling = len(self.versions) * self.max_repeats
        if self.max_executions <= 0:
            self.max_executions = ceiling
        if self.max_executions > ceiling:
            raise ValueError("max_executions cannot exceed versions x max_repeats")
        labels = [v.label for v in self.versions]
        if len(labels) != len(set(labels)):
            raise ValueError("version labels must be unique")
        return self

    def scope(self) -> dict:
        """Everything the approval covers. Any change needs a new approval."""
        return {"repository": self.repository, "pr": self.pr_url, "profile_fingerprint": self.profile_fingerprint,
                "versions": [(v.label, v.sha) for v in self.versions],
                "experiments": sorted((e.id, e.template, e.fingerprint()) for e in self.experiments),
                "test_file": self.test_file, "test_file_sha256": self.test_file_sha256,
                "image": self.image, "cache_volume": self.cache_volume, "limits": self.limits, "services": self.services,
                "repeats": self.repeats, "max_repeats": self.max_repeats, "time_budget_s": self.time_budget_s,
                "max_executions": self.max_executions, "operations": self.operations, "network": "none"}
