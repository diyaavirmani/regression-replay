"""Re-check a recorded replay attempt from its committed evidence: offline, with no keys, Docker or clones.

What is recomputed, and from what:
  * each side's outcome, by re-parsing the original JUnit XML after checking its SHA-256 against the record
    (falling back to the saved parsed outcome only when no XML was recorded, and saying so);
  * the failing frame, the whole failing statement and the values it used, from the approved test source, which is
    stored content-addressed (``evidence/sources/<sha256>.<ext>``) and must hash to the recorded ``test_file_sha256``;
  * the verdict, with the same ``decide`` the live runner uses (rules v3: the typed proof chain read from the approved
    test source and the re-parsed reports), against the approved attempt (revisions, selector, test file and hash,
    overlay, image and repeat count); ``rules="1"`` or ``"2"`` reproduces a verdict under the frozen earlier rules;
  * the claim fingerprint, recomputed from the stored claim, and the approval: the scope a human approved must hash to
    a recorded approval and agree with the plan field by field.
Stored ``failure_match`` flags and the stored verdict are compared, never reused.

A re-check under any claim other than the approved one is a retrospective re-analysis: it has its own identity
(``analysis_id``, ``kind``) and is never an approved run, whatever its verdict.
"""
from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .assertion import assertion_evidence
from .evidence import EvidenceError, assess_failure, locate_failure, parse_junit_xml, source_line
from .models import Claim, SideRun, digest
from .plan import AttemptPlan, ReplayPlan
from .verify import RULES, ApprovedScope, Decision, decide_under


@dataclass
class SourceStore:
    """Test sources by SHA-256. A file is used only when its content hashes to its name."""

    directory: Path

    def path(self, sha256: str) -> Path | None:
        return next(iter(sorted(self.directory.glob(f"{sha256}.*"))), None) if self.directory.is_dir() else None

    def get(self, sha256: str) -> tuple[str | None, str]:
        path = self.path(sha256)
        if path is None:
            return None, f"no stored test source for sha256 {sha256[:12]}"
        text = path.read_bytes().decode("utf-8")
        if digest(text) != sha256:
            return None, f"{path.name} does not hash to its name"
        return text, ""


@dataclass
class Recheck:
    run_id: str
    attempt: int
    claim_fingerprint: str
    approved_claim: bool
    recorded_verdict: str
    decision: Decision
    provenance: list[str]
    integrity: list[str] = field(default_factory=list)
    runs: list[dict] = field(default_factory=list)
    assertion: dict | None = None
    source: str | None = None
    rules: str = RULES

    @property
    def verdict(self) -> str:
        return self.decision.verdict

    @property
    def kind(self) -> str:
        """An approved-claim re-check of the recorded attempt, or a retrospective re-analysis under another claim."""
        return "re-check of the approved claim" if self.approved_claim else \
            "retrospective re-analysis under an unapproved claim (never an approved run)"

    @property
    def analysis_id(self) -> str:
        """Identity of this analysis: the recorded attempt, the claim it was judged against and the rules."""
        return digest({"run_id": self.run_id, "attempt": self.attempt, "claim": self.claim_fingerprint,
                       "rules": self.rules})[:16]

    def to_dict(self) -> dict:
        return {"run_id": self.run_id, "attempt": self.attempt, "claim_fingerprint": self.claim_fingerprint,
                "approved_claim": self.approved_claim, "recorded_verdict": self.recorded_verdict,
                "verdict": self.verdict, "decision": self.decision.to_dict(), "provenance": self.provenance,
                "integrity": self.integrity, "runs": self.runs, "assertion": self.assertion, "source": self.source,
                "rules": self.rules, "kind": self.kind, "analysis_id": self.analysis_id}


def _markers(profiles: Path | None, repository: str) -> list[str] | None:
    if profiles is None or not profiles.is_dir():
        return None
    for path in sorted(profiles.glob("*/profile.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        if data.get("repository", {}).get("name") == repository:
            return list(data.get("adapter", {}).get("production_markers", []))
    return None


def _xml(side_dir: Path, name: str) -> Path | None:
    hits = sorted(p for p in side_dir.rglob(name) if p.is_file())
    return hits[0] if len(hits) == 1 else None


def reparse(run: SideRun, side_dir: Path, attempt: AttemptPlan, source: str | None,
            markers: list[str] | None) -> tuple[SideRun, list[str], str]:
    """The run with its outcome rebuilt from the original XML and the approved source. Returns integrity problems
    and where the outcome came from."""
    label = f"{run.side} run {run.repeat}"
    problems: list[str] = []
    paths = []
    for f in run.xml_files:
        path = _xml(side_dir, f["name"])
        if path is None:
            problems.append(f"{label}: {f['name']} is missing from {side_dir.name}")
        elif digest(path.read_bytes()) != f["sha256"]:
            problems.append(f"{label}: {f['name']} does not match its recorded SHA-256")
        else:
            paths.append(path)
    saved = run.outcomes[0] if run.outcomes else None
    if run.xml_files and len(paths) == len(run.xml_files):
        outcomes = []
        for path in paths:
            try:
                outcomes += parse_junit_xml(path)[0]
            except (EvidenceError, OSError) as exc:
                problems.append(f"{label}: {exc}")
        selected = [o for o in outcomes if o.classname == attempt.classname and o.name == attempt.name]
        if len(selected) != 1:
            problems.append(f"{label}: the XML does not hold exactly one result for {attempt.name}")
            return run, problems, "original JUnit XML (unusable)"
        outcome, provenance = selected[0], "original JUnit XML"
    elif saved is not None and not run.xml_files:
        outcome, provenance = saved.model_copy(update={"assertion": None}), "saved parsed outcome (no XML recorded)"
    else:
        return run, problems or [f"{label}: no outcome recorded"], "none"
    if outcome.status in ("failed", "error"):
        located = locate_failure(outcome, run.test_file, markers or [])
        if markers is None and saved is not None:  # profile unavailable: keep the recorded production frames
            located = located.model_copy(update={"production_frames": saved.production_frames})
        outcome = located.model_copy(update={
            "failing_line": source_line(source, located.failure_location) if source else (saved.failing_line if saved else None),
            "assertion": assertion_evidence(located, source) if source else None})
    if saved is not None:
        for key in ("status", "failure_type", "failure_location", "failing_line"):
            if getattr(saved, key) != getattr(outcome, key):
                problems.append(f"{label}: re-parsed {key} {getattr(outcome, key)!r} differs from the saved "
                                f"{getattr(saved, key)!r}")
    expected_status = {"passed": "passed", "failed": "failed", "error": "failed"}.get(outcome.status)
    if run.status != "invalid" and expected_status != run.status:
        problems.append(f"{label}: recorded status {run.status} does not follow from the XML ({outcome.status})")
    return run.model_copy(update={"outcomes": [outcome]}), problems, provenance


def approval_problems(run_dir: Path, plan: ReplayPlan, attempt: AttemptPlan) -> list[str]:
    """The scope a human approved for this attempt must hash to a recorded approval and agree with the plan."""
    approvals_path = run_dir / "approvals.json"
    approvals = {a["scope_digest"] for a in json.loads(approvals_path.read_text(encoding="utf-8"))} \
        if approvals_path.exists() else set()
    if not approvals:
        return ["no approval is recorded"]
    events = [json.loads(x) for x in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    scopes = [e["scope"] for e in events if e.get("state") == "AWAITING_APPROVAL" and isinstance(e.get("scope"), dict)]
    approved = [s for s in scopes if digest(s) in approvals and s.get("selector") == attempt.selector]
    if not approved:
        return [f"no recorded approval covers attempt {attempt.attempt} ({attempt.selector})"]
    scope = approved[-1]
    expected = {"repository": plan.repository, "baseline": plan.baseline, "candidate": plan.candidate,
                "selector": attempt.selector, "test_file": attempt.test_file,
                "test_file_sha256": attempt.test_file_sha256,
                "overlays": [list(x) for x in sorted((o.path, o.kind, o.applies_to, o.sha256) for o in attempt.overlays)],
                "services": attempt.services, "image": plan.image, "limits": plan.limits, "repeats": plan.repeats,
                "claim": plan.claim.fingerprint(), "profile_fingerprint": plan.profile_fingerprint}
    problems = []
    for key, value in expected.items():
        if key not in scope:
            continue  # older approvals predate some fields (profile_fingerprint); what they did cover must agree
        if json.loads(json.dumps(scope[key])) != json.loads(json.dumps(value)):
            problems.append(f"the approved scope's {key} does not match the plan")
    return problems


def recheck_attempt(run_dir: Path, attempt_no: int, sources: SourceStore, *, claim: Claim | None = None,
                    profiles: Path | None = None, rules: str = RULES) -> Recheck:
    """Re-check one recorded attempt. With ``claim`` it re-analyses the same observations under another hypothesis;
    the recorded approval covers only the approved claim, which the result states. ``rules`` picks the verifier rules
    (the current ones by default; "1" and "2" are frozen)."""
    plan = ReplayPlan.model_validate_json((run_dir / "plan.json").read_text(encoding="utf-8"))
    record = json.loads((run_dir / f"attempt-{attempt_no}" / "attempt.json").read_text(encoding="utf-8"))
    integrity = plan.claim_problems()
    attempt = next((a for a in plan.attempts if a.attempt == attempt_no), None)
    if attempt is None:
        attempt = AttemptPlan.model_validate(record["attempt"])
        integrity.append(f"attempt {attempt_no} is not in the plan")
    elif attempt.model_dump() != AttemptPlan.model_validate(record["attempt"]).model_dump():
        integrity.append(f"attempt {attempt_no} in attempt.json differs from the approved plan")
    integrity += approval_problems(run_dir, plan, attempt)
    source, why = sources.get(attempt.test_file_sha256)
    if source is None:
        integrity.append(why)
    markers = _markers(profiles, plan.repository)
    runs, provenance = [], set()
    for raw in record["runs"]:
        run = SideRun.model_validate(raw)
        rebuilt, problems, prov = reparse(run, run_dir / f"attempt-{attempt_no}" / f"{run.side}-{run.repeat}",
                                          attempt, source, markers)
        integrity += problems
        provenance.add(prov)
        runs.append(rebuilt)
    used = claim or plan.claim
    if integrity:
        decision = Decision("UNVERIFIED", ["the committed evidence failed its integrity checks: " + "; ".join(integrity)],
                            does_not_prove=[used.observable_assertion], next_action="restore the original evidence")
    else:
        decision = decide_under(rules, used, runs, ApprovedScope.from_plan(plan, attempt, test_source=source))
    rows = []
    for r in runs:
        result = assess_failure(used.expected_failure, r.outcomes[0]) if r.status == "failed" and r.outcomes else None
        rows.append({"side": r.side, "repeat": r.repeat, "status": r.status, "stored_failure_match": r.failure_match,
                     "recomputed_match": None if result is None else result.matched,
                     "reason": None if result is None else result.reason})
    failing = next((r.outcomes[0] for r in runs if r.side == "baseline" and r.status == "failed" and r.outcomes), None)
    path = sources.path(attempt.test_file_sha256)
    return Recheck(run_id=run_dir.name, attempt=attempt_no, claim_fingerprint=used.fingerprint(),
                   approved_claim=claim is None or claim.fingerprint() == plan.claim.fingerprint(),
                   recorded_verdict=record["decision"]["verdict"], decision=decision, provenance=sorted(provenance),
                   integrity=integrity, runs=rows,
                   assertion=failing.assertion.model_dump() if failing and failing.assertion else None,
                   source=path.name if path else None, rules=rules)
