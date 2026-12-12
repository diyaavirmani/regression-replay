"""Run approved template experiments on several versions, each repeat in a fresh container.

The same rendered test file runs on every version. A run counts only when fresh JUnit XML lists every
approved experiment, each experiment's observation carries the approved spec digest, the JUnit result is
consistent with that observation, and the imported package equals the version's own Git blobs.
Infrastructure, setup and timeout problems are recorded as such and never read as application behaviour.
"""
from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import ValidationError

from ..adapters import pytest_adapter
from ..evidence import EvidenceError, parse_junit_xml
from ..gitrepo import GitError, Repo, contained, write_into
from ..policy import Policy
from ..profile import Profile
from ..replay import expected_package_hashes
from ..sandbox import ContainerSpec, Docker, SandboxError
from .models import ExecutionRun, ExperimentSpec, Observation, VersionRef
from .outcomes import classify
from .plan import InvestigationPlan

DRIVER = Path(__file__).parent / "assets" / "scenario_driver.py"
RESULTS = "/work/.rr-out"
_SKEW = timedelta(seconds=5)


class ExecutionBlocked(RuntimeError):
    pass


def _ts(value: str | None):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def environment_changes(profile: Profile, plan: InvestigationPlan) -> list[str]:
    """Differences between the profile used now and the one the approved plan was made with."""
    import dataclasses
    if profile is None:
        return ["no repository profile was supplied"]
    changes = []
    if not plan.profile_fingerprint:
        changes.append("the plan does not record the profile it was made with (made by an older version); plan again")
    elif profile.fingerprint() != plan.profile_fingerprint:
        changes.append(f"the repository profile changed after planning (fingerprint {plan.profile_fingerprint[:12]} -> "
                       f"{profile.fingerprint()[:12]})")
    if profile.runtime.image != plan.image:
        changes.append(f"runtime image {plan.image} -> {profile.runtime.image}")
    if profile.runtime.cache_volume != plan.cache_volume:
        changes.append(f"dependency cache {plan.cache_volume} -> {profile.runtime.cache_volume}")
    if dataclasses.asdict(pytest_adapter.limits(profile)) != plan.limits:
        changes.append("execution limits changed")
    return changes


def container_spec(profile: Profile, plan: InvestigationPlan) -> ContainerSpec:
    return ContainerSpec(image=profile.runtime.image, label="scenario", network="none",
                         env=dict(profile.runtime.build_env),
                         command=[f"{pytest_adapter.VENV}/bin/python", "/work/.rr/scenario_driver.py",
                                  plan.package, plan.test_file],
                         volumes={profile.runtime.cache_volume: "/cache"}, read_only_volumes=True, copy_out=[RESULTS],
                         limits=pytest_adapter.limits(profile))


def validate_run(run: ExecutionRun, export: Path | None, specs: list[ExperimentSpec], expected_hashes: dict[str, str],
                 started: str, finished: str) -> ExecutionRun:
    """Turn container output into an ExecutionRun with classified observations and listed problems."""
    problems = list(run.problems)
    junit: dict[str, str] = {}
    observations: list[Observation] = []
    if export is None:
        return run.model_copy(update={"problems": problems + ["no result files were produced"]})
    install_log = next(iter(export.rglob("install.log")), None)
    xml = next(iter(export.rglob("junit.xml")), None)
    if xml is None:
        why = "the package could not be installed on this version" if run.exit_code == 70 else "no JUnit XML was produced"
        if install_log is not None and run.exit_code == 70:
            problems.append("setup: " + why)
        else:
            problems.append(why)
        return run.model_copy(update={"problems": problems})
    try:
        outcomes, stamps = parse_junit_xml(xml)
    except (EvidenceError, ValueError, OSError) as exc:
        return run.model_copy(update={"problems": problems + [str(exc)]})
    lo, hi = _ts(started), _ts(finished)
    if lo and hi and stamps and not all(lo - _SKEW <= s <= hi + _SKEW for s in stamps):
        problems.append("JUnit XML timestamp is outside this container's run window (stale result)")
    by_name = {o.name: o for o in outcomes}
    imported = None
    origin_file = next(iter(export.rglob("origin.json")), None)
    if origin_file is not None:
        imported = pytest_adapter.read_origin(origin_file)
        if "error" in imported:
            imported = None
    problems += pytest_adapter.origin_problems(imported, expected_hashes)
    obs_dir = next((p for p in export.rglob("observations") if p.is_dir()), None)
    for spec in specs:
        case = by_name.get(f"test_{spec.id}")
        junit[spec.id] = case.status if case else "missing"
        raw = None
        if obs_dir is not None and (obs_dir / f"{spec.id}.json").exists():
            try:
                raw = json.loads((obs_dir / f"{spec.id}.json").read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, ValueError, RecursionError):
                raw = None
            if not isinstance(raw, dict):
                raw = None
        if case is None or raw is None:
            observations.append(Observation(experiment_id=spec.id, spec_digest=spec.fingerprint(), classification="invalid",
                                            note="the experiment did not run or recorded no observation"))
            continue
        try:
            obs = classify(raw, spec)
        except (ValidationError, TypeError, ValueError):
            observations.append(Observation(experiment_id=spec.id, spec_digest=spec.fingerprint(), classification="invalid",
                                            note="the observation record is malformed"))
            continue
        if raw.get("spec_digest") != spec.fingerprint():
            obs = obs.model_copy(update={"classification": "invalid", "note": "observation does not carry the approved spec digest"})
        elif spec.expected is not None and not spec.expected.relative and obs.classification != "incompatible":
            satisfied = obs.classification == "expected"
            if (case.status == "passed") != satisfied:
                obs = obs.model_copy(update={"classification": "invalid",
                                             "note": f"JUnit says {case.status} but the observation says {obs.classification}"})
        observations.append(obs)
    extra = sorted(set(by_name) - {f"test_{s.id}" for s in specs})
    if extra:
        problems.append("unexpected tests ran: " + ", ".join(extra[:5]))
    if problems:  # a run-level problem invalidates every observation from that container
        observations = [o.model_copy(update={"classification": "invalid", "note": o.note or "run-level problem"})
                        for o in observations]
    return run.model_copy(update={"observations": observations, "junit": junit, "problems": problems,
                                  "imported_from": (imported or {}).get("file")})


def run_once(repo: Repo, profile: Profile, plan: InvestigationPlan, test_source: str, version: VersionRef, repeat: int,
             out: Path, docker: Docker, policy: Policy) -> ExecutionRun:
    from ..models import digest
    workdir = out / "workspace" / "work"
    base = dict(version=version.label, sha=version.sha, repeat=repeat, image=profile.runtime.image,
                test_file=plan.test_file, test_file_sha256=digest(test_source), evidence_dir=str(out))
    if (out / "workspace").exists():  # never reuse a snapshot left behind by an earlier failure
        shutil.rmtree(out / "workspace")
    try:
        repo.export(version.sha, workdir)
        target = contained(workdir, plan.test_file)
        if target.exists() or target.is_symlink():
            raise ExecutionBlocked(f"{plan.test_file} already exists in {version.label}; refusing to overwrite repository files")
        write_into(workdir, plan.test_file, test_source)
        write_into(workdir, ".rr/scenario_driver.py", DRIVER.read_bytes())
        policy.launched()
        result = docker.run(container_spec(profile, plan), workdir, out)
    except (SandboxError, OSError, ValueError, ExecutionBlocked, GitError) as exc:
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        return ExecutionRun(**base, started_at=now, finished_at=now, duration_s=0, exit_code=None, timed_out=False,
                            problems=[f"infrastructure: {exc}"], infrastructure=True)
    finally:
        shutil.rmtree(out / "workspace", ignore_errors=True)
    run = ExecutionRun(**base, started_at=result.started_at, finished_at=result.finished_at, duration_s=result.duration_s,
                       exit_code=result.exit_code, timed_out=result.timed_out,
                       problems=["timeout: the run exceeded its time limit"] if result.timed_out else [])
    export = Path(result.exported[RESULTS]) if RESULTS in result.exported else None
    run = validate_run(run, export, plan.experiments, expected_package_hashes(repo, profile, version.sha),
                       result.started_at, result.finished_at)
    (out / "run.json").write_text(run.model_dump_json(indent=2), encoding="utf-8", newline="\n")
    return run


def _disagrees(runs: list[ExecutionRun]) -> bool:
    by_exp: dict[str, set[str]] = {}
    for r in runs:
        for o in r.observations:
            if o.classification != "invalid":
                by_exp.setdefault(o.experiment_id, set()).add(o.classification)
    return any(len(v) > 1 for v in by_exp.values())


def execute(repo: Repo, profile: Profile, plan: InvestigationPlan, test_source: str, inv_dir: Path, docker: Docker,
            policy: Policy, log=print, clock=time.monotonic) -> list[ExecutionRun]:
    """Run every version ``plan.repeats`` times; where repeats disagree, add runs up to ``plan.max_repeats``
    while the time budget and the execution budget allow. Every run is recorded."""
    from ..models import digest
    if digest(test_source) != plan.test_file_sha256:
        raise ExecutionBlocked("the rendered test file differs from the approved one")
    changes = environment_changes(profile, plan)
    if changes:
        reason = "; ".join(changes) + ". Execution uses only the approved environment: plan and approve again."
        policy.audit.record("execute_experiment", "denied", "scope changed", reason,
                            inputs={"plan_profile_fingerprint": plan.profile_fingerprint,
                                    "profile_fingerprint": profile.fingerprint() if profile is not None else None})
        raise ExecutionBlocked(reason)
    decision = policy.authorize("execute_experiment", plan.scope(), {"versions": [v.label for v in plan.versions],
                                                                     "experiments": [e.id for e in plan.experiments]})
    if not decision.allowed:
        raise ExecutionBlocked(f"execute_experiment: {decision.reason}")
    start, runs, launched = clock(), [], 0
    for version in plan.versions:
        mine: list[ExecutionRun] = []
        repeat = 0
        while True:
            repeat += 1
            if launched >= plan.max_executions:
                log(f"  execution budget reached ({plan.max_executions}); stopping")
                break
            if clock() - start > plan.time_budget_s:
                log(f"  time budget reached ({plan.time_budget_s}s); stopping")
                break
            out = inv_dir / "executions" / version.label / f"run-{repeat}"
            log(f"  {version.label} ({version.sha[:10]}) run {repeat}")
            run = run_once(repo, profile, plan, test_source, version, repeat, out, docker, policy)
            launched += 1
            policy.audit.record("execute_experiment", "permitted", "approved", f"{version.label} run {repeat}",
                                result=("; ".join(run.problems)[:200] or "ok"),
                                inputs={"version": version.label, "sha": version.sha, "test_file_sha256": run.test_file_sha256},
                                artifact=str(out.relative_to(inv_dir)))
            mine.append(run)
            if repeat == 1 and run.infrastructure:
                break  # more runs cannot rescue a broken environment
            if repeat >= plan.repeats and (not _disagrees(mine) or repeat >= plan.max_repeats):
                break
        runs.extend(mine)
    return runs
