"""Execute one approved attempt: the identical test on both revisions, in fresh containers."""
from __future__ import annotations

import json
import shutil
import time
import uuid
from pathlib import Path

from .adapters import gradle, pytest_adapter
from .evidence import validate_side
from .gitrepo import GitError, Repo, contained, write_into
from .models import Claim, SideRun, digest
from .plan import AttemptPlan, ReplayPlan
from .policy import Policy
from .profile import Profile
from .sandbox import Docker, Limits, SandboxError
from .verify import ApprovedScope, Decision, decide


class ReplayBlocked(RuntimeError):
    pass


def _adapter(profile: Profile):
    return gradle if profile.adapter.kind == "gradle-junit5" else pytest_adapter


def materialise(repo: Repo, profile: Profile, plan: ReplayPlan, attempt: AttemptPlan, side: str, destination: Path) -> str:
    """Export one revision and apply the approved overlays. Returns the test file hash."""
    revision = plan.baseline if side == "baseline" else plan.candidate
    repo.export(revision, destination)
    for overlay in attempt.overlays:
        if overlay.applies_to == "baseline" and side != "baseline":
            continue
        try:
            if overlay.kind == "test":
                content = repo.show(plan.candidate, overlay.path)
                if content is None or digest(content) != overlay.sha256:
                    raise ReplayBlocked(f"overlay content for {overlay.path} no longer matches the approved digest")
                write_into(destination, overlay.path, content)
            else:
                spec = next((s for s in profile.service_overlays if s.path == overlay.path), None)
                if spec is None:
                    raise ReplayBlocked(f"service overlay {overlay.path} is no longer in the profile")
                data = profile.overlay_file(spec).read_bytes()
                if digest(data) != overlay.sha256:
                    raise ReplayBlocked(f"service overlay {overlay.path} changed after approval")
                write_into(destination, overlay.path, data)
        except GitError as exc:
            raise ReplayBlocked(f"overlay {overlay.path} refused: {exc}") from None
    try:
        test_file = contained(destination, attempt.test_file)
    except GitError as exc:
        raise ReplayBlocked(str(exc)) from None
    if not test_file.is_file():
        raise ReplayBlocked(f"{attempt.test_file} does not exist on {side} even after the approved overlays")
    # bytes, exactly as the plan hashed Git's blob: text reads would translate CRLF and never match
    return digest(test_file.read_bytes())


def _start_services(docker: Docker, profile: Profile, attempt: AttemptPlan, tag: str) -> tuple[str, list[str], dict]:
    if not attempt.services:
        return "none", [], {}
    network = f"rr-net-{tag}"
    docker.create_network(network)
    started, env = [], {}
    try:
        for svc in profile.services:
            if svc.name not in attempt.services:
                continue
            name = f"rr-svc-{svc.name}-{tag}"
            started.append(name)  # recorded before the start so a partial start is still removed
            docker.start_service(svc.image, name, network, svc.command,
                                 Limits(cpus=2, memory_mb=svc.memory_mb, pids=2048), alias=svc.name,
                                 user=svc.user, cap_add=tuple(svc.cap_add))
            deadline = time.monotonic() + 90
            while True:
                try:
                    probe = docker.exec(name, svc.ready_command, timeout=30)
                    ready = probe.returncode == 0 and bool(probe.stdout.strip())
                except SandboxError:
                    ready = False  # a probe that hangs counts as "not ready yet"
                if ready:
                    break
                if time.monotonic() > deadline:
                    raise SandboxError(f"service {svc.name} did not become ready")
                time.sleep(1.5)
            if svc.init_command:
                init = docker.exec(name, svc.init_command, timeout=90)
                if init.returncode != 0:
                    raise SandboxError(f"service {svc.name} initialisation failed")
            env[svc.uri_env] = svc.uri
    except Exception:
        for name in started:
            docker.remove(name)
        docker.remove_network(network)
        raise
    return network, started, env


def expected_package_hashes(repo: Repo, profile: Profile, revision: str) -> dict[str, str]:
    """SHA-256 of every module of the verified package at this revision, read from Git."""
    package = (profile.adapter.package or "").replace(".", "/")
    hashes = {}
    for root in profile.adapter.source_roots:
        prefix = f"{root.rstrip('/')}/{package}/"
        for path in repo.list_files(revision, prefix):
            if path.endswith(".py"):
                hashes[path[len(prefix):]] = digest(repo.show(revision, path) or "")
    return hashes


def run_side(repo: Repo, profile: Profile, plan: ReplayPlan, attempt: AttemptPlan, claim: Claim, side: str,
             repeat: int, out: Path, docker: Docker, policy: Policy) -> SideRun:
    adapter = _adapter(profile)
    workdir = out / "workspace"
    if workdir.exists():  # left behind by an earlier refused attempt; never reuse a snapshot
        shutil.rmtree(workdir)
    try:
        test_hash = materialise(repo, profile, plan, attempt, side, workdir / "work")
        for target, source in adapter.driver_files().items():
            write_into(workdir / "work", target, Path(source).read_bytes())
    except GitError as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        raise ReplayBlocked(f"the {side} snapshot could not be prepared safely: {exc}") from None
    except BaseException:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    revision = plan.baseline if side == "baseline" else plan.candidate
    test_overlay = next((o.sha256 for o in attempt.overlays if o.kind == "test" and o.path == attempt.test_file), None)
    record = dict(side=side, repeat=repeat, revision=revision, selector=attempt.selector, test_file=attempt.test_file,
                  test_file_sha256=test_hash, overlay_digest=test_overlay, container_image=profile.runtime.image,
                  artifacts=str(out))
    problems = []
    if test_hash != attempt.test_file_sha256:
        shutil.rmtree(workdir, ignore_errors=True)
        raise ReplayBlocked(f"the {side} test source {attempt.test_file} (sha256 {test_hash[:12]}) does not match the "
                            f"approved plan ({attempt.test_file_sha256[:12]}); nothing was started")
    tag = f"{plan.run_id[-6:].lower()}-a{attempt.attempt}-{side[0]}{repeat}-{uuid.uuid4().hex[:4]}"
    network, services, env = "none", [], {}
    try:
        network, services, env = _start_services(docker, profile, attempt, tag)
        spec = adapter.test_spec(profile, attempt, network, env)
        policy.launched()
        result = docker.run(spec, workdir / "work", out)
    except (SandboxError, ReplayBlocked, ValueError, OSError) as exc:
        now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
        return SideRun(**record, started_at=now, finished_at=now, duration_s=0, exit_code=None, timed_out=False,
                       problems=problems + [f"infrastructure: {exc}"], status="invalid")
    finally:
        for name in services:
            docker.remove(name)
        if network != "none":
            docker.remove_network(network)
        shutil.rmtree(workdir, ignore_errors=True)
    run = SideRun(**record, started_at=result.started_at, finished_at=result.finished_at, duration_s=result.duration_s,
                  exit_code=result.exit_code, timed_out=result.timed_out, problems=problems)
    xml = adapter.xml_reports(result.exported.get(adapter.RESULTS))
    if adapter is pytest_adapter:
        imported = pytest_adapter.imported_module(result, profile)
        expected = expected_package_hashes(repo, profile, revision)
        run = run.model_copy(update={"imported_module": imported,
                                     "problems": run.problems + pytest_adapter.origin_problems(imported, expected)})
    test_source = (repo.show(plan.candidate, attempt.test_file) or "")
    run = validate_side(run, xml, attempt.classname, attempt.name, test_source, claim.expected_failure,
                        profile.adapter.production_markers)
    (out / "side.json").write_text(run.model_dump_json(indent=2), encoding="utf-8", newline="\n")
    return run


def run_attempt(repo: Repo, profile: Profile, plan: ReplayPlan, attempt: AttemptPlan, run_dir: Path,
                docker: Docker, policy: Policy, log=print) -> tuple[list[SideRun], Decision]:
    if plan.claim_problems():
        raise ReplayBlocked("; ".join(plan.claim_problems()) + ": plan and approve again")
    scope = plan.scope(attempt)
    for tool in ("prepare_workspace", "execute_test"):
        decision = policy.authorize(tool, scope, {"selector": attempt.selector, "attempt": attempt.attempt})
        if not decision.allowed:
            raise ReplayBlocked(f"{tool}: {decision.reason}")
    runs: list[SideRun] = []
    attempt_dir = run_dir / f"attempt-{attempt.attempt}"
    for repeat in range(1, plan.repeats + 1):
        for side in ("baseline", "candidate"):
            out = attempt_dir / f"{side}-{repeat}"
            log(f"  running {side} (repeat {repeat}) {attempt.selector}")
            run = run_side(repo, profile, plan, attempt, plan.claim, side, repeat, out, docker, policy)
            policy.audit.record("execute_test", "permitted", "approved", f"{side} repeat {repeat}",
                                result=run.status + (f" ({'; '.join(run.problems)[:200]})" if run.problems else ""),
                                inputs={"selector": attempt.selector, "revision": run.revision,
                                        "test_file_sha256": run.test_file_sha256},
                                artifact=str(out.relative_to(run_dir)))
            log(f"    -> {run.status} exit={run.exit_code} {run.duration_s}s match={run.failure_match} {run.problems[:2]}")
            runs.append(run)
        # stop repeating early when the first pair is already invalid: more runs cannot rescue it
        if repeat == 1 and any(r.status == "invalid" for r in runs):
            break
    raw = repo.show_bytes(plan.candidate, attempt.test_file)
    if raw is not None:  # rules v3 read the approved test; keep the blob as committed so reports can re-decide
        (run_dir / "sources").mkdir(parents=True, exist_ok=True)
        (run_dir / "sources" / f"{digest(raw)}{Path(attempt.test_file).suffix}").write_bytes(raw)
    source = raw.decode("utf-8", errors="replace") if raw is not None else None  # used only if it hashes to the plan
    decision = decide(plan.claim, runs, ApprovedScope.from_plan(plan, attempt, test_source=source))
    policy.audit.record("compare_evidence", "permitted", "not required", "deterministic verdict",
                        result=decision.verdict, artifact=str(attempt_dir.relative_to(run_dir)))
    (attempt_dir / "attempt.json").write_text(json.dumps({"attempt": attempt.model_dump(), "decision": decision.to_dict(),
                                                          "runs": [r.model_dump() for r in runs]}, indent=2), encoding="utf-8", newline="\n")
    return runs, decision
