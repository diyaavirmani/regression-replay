"""Command line interface: ``rr doctor | sie-warmup | prepare | discover | plan | approval | approve | run | next-attempt | report | trace | recheck | demo-blocked``."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from .agent import Agent, Run, load_claim, now
from .policy import Approval, Policy, scope_digest
from .profile import load_profile
from .ranking import DEFAULT_MODEL, SieClient, add_client_arguments, client_from_args


def _stderr(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _runs_dir(value: str | None) -> Path:
    return Path(value or os.environ.get("RR_RUNS_DIR") or "runs").resolve()


def cmd_doctor(args) -> int:
    """Without --profile: git, Docker and the SIE key. With --profile: whether that profile can run here now (daemon,
    pinned image and platform, prepared cache and its pins, clone history, disk, trust store), leading with the first
    problem and its remedy."""
    from .sandbox import Docker, SandboxError
    ok = True
    print(f"regression-replay {__version__}")
    print(f"python      {sys.version.split()[0]}")
    git = shutil.which("git")
    print(f"git         {'found' if git else 'MISSING'}")
    ok &= bool(git)
    if not args.profile:
        try:
            d = Docker()
            out = subprocess.run([d.binary, "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True, timeout=20, encoding="utf-8")
            print(f"docker      {out.stdout.strip() or 'daemon unreachable'}")
            ok &= out.returncode == 0
        except (SandboxError, subprocess.TimeoutExpired) as exc:
            print(f"docker      MISSING ({exc})")
            ok = False
    print(f"SIE_API_KEY {'set' if SieClient().available() else 'not set (SIE ranking unavailable; offline strategies still work)'}")
    if not args.profile:
        print("\nAdd --profile <profile.toml> --repo <clone> to check whether a profile can run here.")
        return 0 if ok else 1
    from . import readiness
    profile = load_profile(Path(args.profile))
    try:
        probe = readiness.DockerProbe()
    except readiness.ProbeError as exc:
        probe = readiness.NoDocker(str(exc))
    checks = readiness.readiness(profile, Path(args.repo) if args.repo else None, probe, _runs_dir(args.runs_dir))
    print(f"\nReadiness of {profile.repository.name} ({args.profile})")
    for check in checks:
        print(f"  {check.status.upper():4}  {check.name:15} {check.detail}")
    problem = readiness.first_problem(checks) or (None if git else readiness.Check(
        "git", "fail", "git is not on PATH", "install Git and make sure `git --version` works in this shell"))
    if problem is not None:
        print(f"\nFirst problem: {problem.name}\nRemedy: {problem.remedy}")
        return 1
    if not args.repo:
        print("\nNo blocking problem found; add --repo <clone> to check the clone's history as well.")
    else:
        print("\nReady: nothing blocks discovery, planning or approved replays with this profile here.")
    return 0


def _confirm(digest_value: str, confirm: str | None, what: str) -> tuple[bool, str]:
    """A person approves an exact preview: interactively by typing 'approve', or with --confirm and the first 12+
    characters of the digest shown. --confirm only proves that whoever ran the command saw the digest; it cannot
    establish who that was, which is why the approver's name and channel are recorded with every approval."""
    if confirm:
        if len(confirm) < 12 or not digest_value.startswith(confirm):
            return False, "the confirmation does not match the scope digest shown above"
        return True, "--confirm"
    if sys.stdin.isatty():
        typed = input(f"\nType 'approve' to {what}: ").strip()
        return (typed == "approve"), ("interactive" if typed == "approve" else "the operator declined")
    return False, "non-interactive approval needs --confirm <first 12+ characters of the scope digest>"


WHEEL_NAME = r"[A-Za-z0-9_.+-]+\.whl"


def _prepare_inputs(args, profile) -> tuple[dict[str, bytes], str | None]:
    """Read the offline wheels and the managed CA bundle once. These exact bytes are hashed into the approval scope
    and are what gets copied into the container, so a file changed after the preview cannot slip in."""
    import re
    files: dict[str, bytes] = {}
    if (args.wheels or args.ca_bundle) and profile.adapter.kind == "gradle-junit5":
        return {}, ("--wheels and --ca-bundle apply to pytest profiles. For Gradle behind a TLS-intercepting proxy, "
                    "import the CA into the pinned image's Java trust store in a derived image and pin its digest")
    if args.wheels:
        folder = Path(args.wheels)
        if not folder.is_dir():
            return {}, f"--wheels {folder} is not a directory"
        wheels = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".whl")
        if not wheels:
            return {}, f"no .whl files in {folder} (offline preparation installs wheels only, never source builds)"
        total = 0
        for wheel in wheels:
            if not re.fullmatch(WHEEL_NAME, wheel.name):
                return {}, f"unexpected wheel file name {wheel.name!r}"
            data = wheel.read_bytes()
            total += len(data)
            if total > 1024 ** 3:
                return {}, "the wheels add up to more than 1 GB; offline preparation keeps them in memory"
            files[f".rr/wheels/{wheel.name}"] = data
    if args.ca_bundle:
        bundle = Path(args.ca_bundle)
        if not bundle.is_file() or bundle.stat().st_size > 4 * 1024 * 1024:
            return {}, f"--ca-bundle {bundle} is not a readable PEM file of at most 4 MB"
        data = bundle.read_bytes()
        if b"-----BEGIN CERTIFICATE-----" not in data:
            return {}, f"--ca-bundle {bundle} has no PEM certificate (-----BEGIN CERTIFICATE-----)"
        files[".rr/ca-bundle.pem"] = data
    return files, None


def _prepare_failure(result, out: Path) -> str:
    """Name the first actionable error of a failed preparation, its remedy and where the full logs are."""
    from .readiness import prepare_diagnosis
    paths = [Path(p) for p in (getattr(result, "stderr_path", ""), getattr(result, "stdout_path", "")) if p]
    paths = paths or [out / "stderr.txt", out / "stdout.txt"]
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in paths if p.is_file())
    found = prepare_diagnosis(text)
    lines = []
    if found:
        lines += [f"First error: {found[0]}", f"Remedy: {found[1]}"]
    else:
        last = next((line.strip() for line in reversed(text.splitlines()) if line.strip()), "")
        lines += [f"Last log line: {last[:300] or '(the logs are empty)'}",
                  "Remedy: no known cause matched; read the log below"]
    if getattr(result, "timed_out", False):
        lines.append("The preparation hit its time limit (the profile's prepare timeout).")
    if getattr(result, "truncated", None):
        lines.append("Part of the output was dropped over the log limit: " +
                     ", ".join(f"{k} {v} bytes" for k, v in result.truncated.items()))
    lines += [f"Log: {p}" for p in paths]
    return "\n".join(lines)


def cmd_prepare(args) -> int:
    """Fill the profile's dependency cache from one revision. By default this is the only stage with network access,
    and it runs the repository's own build (Gradle) or installs pinned tools (pytest), so it needs an approval of the
    exact preview, recorded in its own audit log, before any container starts. With --wheels a pytest profile is
    prepared offline from local wheels whose hashes are part of the approval; with --ca-bundle a managed network's CA
    is trusted (verification stays on), and its hash is part of the approval too."""
    from .adapters import gradle, pytest_adapter
    from .agent import new_run_id
    from .gitrepo import Repo
    from .models import digest
    from .sandbox import Docker
    profile = load_profile(Path(args.profile))
    repo = Repo(Path(args.repo))
    revision = repo.resolve(args.revision)
    extra, problem = _prepare_inputs(args, profile)
    if problem:
        print(f"Nothing was run: {problem}")
        return 2
    if profile.adapter.kind == "gradle-junit5":
        adapter, spec = gradle, gradle.prepare_spec(profile)
    else:
        adapter = pytest_adapter
        spec = pytest_adapter.prepare_spec(profile, offline_wheels=bool(args.wheels), ca_bundle=bool(args.ca_bundle))
    offline = spec.network == "none"
    helpers = {target: digest(Path(source).read_bytes()) for target, source in adapter.prepare_files().items()}
    scope = {"operation": "prepare_dependencies", "repository": profile.repository.name, "revision": revision,
             "profile_fingerprint": profile.fingerprint(), "image": spec.image, "network": spec.network,
             "command": list(spec.command), "volumes": dict(spec.volumes), "helper_files": helpers,
             "limits": {"cpus": spec.limits.cpus, "memory_mb": spec.limits.memory_mb, "pids": spec.limits.pids,
                        "timeout_s": spec.limits.timeout_s}}
    if extra:
        scope["local_files"] = {target: digest(data) for target, data in extra.items()}
        scope["env"] = dict(spec.env)
    sd = scope_digest(scope)
    run = Run(_runs_dir(args.runs_dir) / new_run_id("prepare"))
    print("Dependency preparation (offline; installs only the local wheels listed below)" if offline else
          "Dependency preparation (networked; runs the repository's own build or pinned installs)")
    print(f"Repository     {profile.repository.name} at {revision}")
    print(f"Image          {spec.image}")
    print("Network        none (no network access)" if offline else
          f"Network        {spec.network} (outbound access; the only stage that has it)")
    print(f"Command        {' '.join(spec.command)[:400]}")
    print(f"Cache volume   {', '.join(f'{k} -> {v}' for k, v in spec.volumes.items())} (written by this stage)")
    for target, sha in helpers.items():
        print(f"Helper file    {target}  sha256 {sha[:16]}")
    for target, data in extra.items():
        if target.startswith(".rr/wheels/"):
            print(f"Wheel          {target.rsplit('/', 1)[1]}  sha256 {digest(data)}")
    if ".rr/ca-bundle.pem" in extra:
        print(f"Trust store    {Path(args.ca_bundle).name} -> /work/{'.rr/ca-bundle.pem'}  sha256 "
              f"{digest(extra['.rr/ca-bundle.pem'])} (PIP_CERT and SSL_CERT_FILE; certificate verification stays on)")
    print(f"Limits         {spec.limits.cpus} CPUs, {spec.limits.memory_mb} MB, {spec.limits.timeout_s} s")
    print(f"Scope digest   {sd}")
    approval = Approval(scope_digest=sd, plan_run_id=run.run_id, approved_by=args.by or "", approved_at=now(),
                        channel=args.channel)
    ok, how = _confirm(sd, args.confirm, "run exactly this offline preparation" if offline else
                       "run exactly this networked preparation")
    if ok and not args.by:
        ok, how = False, "an approval needs --by <name>"
    policy = Policy(run.audit, [approval] if ok else [])
    if ok:
        run.audit.record("request_approval", "permitted", "approved", f"approved by {args.by} via {args.channel} "
                         f"({how})", inputs={"scope_digest": sd})
    decision = policy.authorize("prepare_dependencies", scope, {"scope_digest": sd, "revision": revision})
    if not decision.allowed:
        print(f"\nNot approved ({how}). Nothing was run. Audit log: {run.audit.path}")
        print("Approve with: rr prepare ... --confirm <first 12+ characters of the scope digest> --by \"<your name>\"")
        return 2
    docker = Docker()
    docker.ensure_volume(profile.runtime.cache_volume)
    docker.chown_volume(profile.runtime.cache_volume, profile.runtime.image)
    work = Path(tempfile.mkdtemp(prefix="rr-prepare-"))
    snapshot = work / "work"
    repo.export(revision, snapshot)
    for target, source in adapter.prepare_files().items():
        (snapshot / target).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, snapshot / target)
    for target, data in extra.items():
        (snapshot / target).parent.mkdir(parents=True, exist_ok=True)
        (snapshot / target).write_bytes(data)
    out = Path(args.out or (run.dir / "out"))
    try:
        policy.launched()
        result = docker.run(spec, snapshot, out, allow_network=not offline)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    failure = _prepare_failure(result, out) if result.exit_code != 0 else ""
    run.audit.record("prepare_dependencies", "permitted", "approved",
                     "preparation finished" if not failure else "preparation failed: " + failure.splitlines()[0][:300],
                     result=f"exit {result.exit_code}", artifact=str(out))
    print(json.dumps({"revision": revision, "exit_code": result.exit_code, "duration_s": result.duration_s,
                      "logs": str(out), "audit": str(run.audit.path)}, indent=2))
    if failure:
        print("\n" + failure)
    return 0 if result.exit_code == 0 else 1


def cmd_profile(args) -> int:
    """Draft a profile from a clone's committed files, or check one statically (no repository code runs)."""
    from . import scaffold
    if args.profile_command == "init":
        out = Path(args.out)
        if out.exists() and not args.force:
            print(f"{out} already exists; nothing was written (pass --force to replace it)")
            return 2
        text = scaffold.draft(Path(args.repo), args.name, args.revision)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
        print(f"Drafted {out} from {args.name} (committed files only; no repository code ran).")
        print(f"Next: resolve its TODO lines, then rr profile check {out} --repo {args.repo}")
        return 0
    checks = scaffold.check(Path(args.profile), Path(args.repo) if args.repo else None, args.revision)
    for c in checks:
        print(f"  {c.status.upper():4}  {c.name:16} {c.detail}")
        if c.status == "fail":
            print(f"        Remedy: {c.remedy}")
    failed = [c for c in checks if c.status == "fail"]
    print("\n" + (f"{len(failed)} check(s) failed." if failed else
                  "No failing check. Next: rr doctor --profile ... --repo ... and rr prepare (networked, needs approval)."))
    return 1 if failed else 0


def _agent(args) -> Agent:
    return Agent(Path(args.repo), Path(args.profile), _runs_dir(getattr(args, "runs_dir", None)), model=args.model,
                 sie_client=client_from_args(args, log=_stderr))


WARMUP_QUERY = "warm-up request from Regression Replay"


def cmd_sie_warmup(args) -> int:
    """Wake one SIE model with the smallest real request it accepts, and report loading, ready or unavailable.

    Without --spend nothing is sent. With --spend exactly one logical score request is made (retried only while SIE
    answers 429/503 with Retry-After), and its cost goes to a warm-up ledger kept apart from evaluation costs."""
    from datetime import datetime, timezone
    from .ranking import RankingError, SieUnavailable, validate_scores
    client = client_from_args(args, log=lambda m: print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {m}", flush=True))
    print(f"model        {args.model}")
    print(f"request      POST /v1/score/{args.model} with 1 query and 1 item ({len(WARMUP_QUERY)} characters each)")
    print(f"limits       {client.timeout_s:.0f} s per attempt, retry 429/503 with Retry-After for up to "
          f"{client.max_wait_s:.0f} s, at most {client.max_rps:g} request(s) per second")
    print(f"ledger       {args.ledger} (warm-up costs only; evaluation costs are recorded elsewhere)")
    if not args.spend:
        print("\nDry run: nothing was sent. Add --spend to send this one request; it spends SIE credits.")
        return 0
    if not client.available():
        print("SIE_API_KEY is not set in this shell; nothing was sent.")
        return 2
    started = datetime.now(timezone.utc)
    t0 = __import__("time").monotonic()
    row = {"at": started.isoformat(timespec="seconds"), "purpose": "warm-up", "model": args.model}
    try:
        payload, headers = client.score(args.model, WARMUP_QUERY, [("warmup", WARMUP_QUERY)], None)
        validate_scores(payload, ["warmup"])
    except SieUnavailable as exc:
        row.update(status="unavailable", reason=exc.reason, error=str(exc)[:200])
        print(f"\nunavailable  {exc}")
        code = 3
    except RankingError as exc:
        row.update(status="error", error=str(exc)[:200])
        print(f"\nerror        {exc}")
        code = 3
    else:
        usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        lower = {k.lower(): v for k, v in headers.items()}
        credits = usage.get("credits_charged_decimal") or usage.get("credits_charged") or lower.get("x-sie-credits-debited")
        rid = lower.get("x-sie-request-id") or lower.get("x-trace-id")
        row.update(status="ready", credits=float(credits) if credits is not None else None, request_id=rid,
                   input_tokens=usage.get("input_tokens"))
        print(f"\nready        {args.model} answered; credits {row['credits']}; request {rid}")
        code = 0
    row.update(attempts=len(client.attempts), waited_s=round(client.waited_s, 1),
               elapsed_s=round(__import__("time").monotonic() - t0, 1),
               retried=[{k: a[k] for k in ("status", "code", "retry_after")} for a in client.attempts if a["status"] != 200])
    print(f"attempts     {row['attempts']} ({row['waited_s']} s waiting; {row['elapsed_s']} s in total)")
    ledger = Path(args.ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row) + "\n")
    return code


def cmd_discover(args) -> int:
    from .agent import collection_gate, discover, new_run_id
    agent = _agent(args)
    base, head = agent.repo.resolve(args.baseline), agent.repo.resolve(args.candidate)
    work = Path(tempfile.mkdtemp(prefix="rr-discover-"))
    record = Run(_runs_dir(args.runs_dir) / new_run_id("discover"))  # audit log for any collection decision
    try:
        pool = discover(agent.repo, agent.profile, base, head, None, work,
                        collection=collection_gate(record, args.allow_collection, args.by, _stderr))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if args.json:
        print(pool.model_dump_json(indent=2))
    else:
        for note in pool.discovery_notes:
            print("#", note)
        for c in pool.candidates:
            print(f"{c.change:9} {c.selector}")
        print(f"{len(pool.candidates)} candidates; pool {pool.fingerprint()[:16]}")
    return 0


def print_approval(run: Run, attempt_number: int | None = None) -> str:
    plan = run.plan()
    attempt = plan.attempts[-1] if attempt_number is None else plan.attempts[attempt_number - 1]
    scope = plan.scope(attempt)
    sd = scope_digest(scope)
    print(f"Run            {plan.run_id}")
    print(f"Repository     {plan.repository_url}")
    print(f"Baseline       {plan.baseline}")
    print(f"Candidate      {plan.candidate}")
    print(f"Claim          {plan.claim.observable_assertion}")
    print(f"Attempt        {attempt.attempt} ({'guided: ' if attempt.guided else ''}{attempt.selection_reason})")
    print(f"Test           {attempt.selector}")
    print(f"Test file      {attempt.test_file}  sha256 {attempt.test_file_sha256[:16]}")
    print(f"Environment    {plan.image}")
    print(f"Profile        fingerprint {plan.profile_fingerprint[:16]} (image, pins, limits, services; any change "
          "needs a new approval)")
    print(f"Limits         {plan.limits['cpus']} CPU, {plan.limits['memory_mb']} MB, {plan.limits['timeout_s']} s per run, "
          f"{plan.repeats} fresh run(s) per revision, network: {'internal service network' if attempt.services else 'none'}")
    print(f"Services       {', '.join(attempt.services) or 'none'}")
    print("Operations     export both revisions with git archive; apply the overlays below; run the test in "
          "disposable containers; copy JUnit XML out")
    if not attempt.overlays:
        print("Overlays       none (the test file is identical on both revisions)")
    for o in attempt.overlays:
        print(f"Overlay        [{o.kind}] {o.path} -> {o.applies_to}  sha256 {o.sha256[:16]}")
        print(f"               {o.reason}")
        if o.diff:
            for line in o.diff.splitlines()[:400]:
                print("               " + line)
    print(f"Scope digest   {sd}")
    return sd


def print_rankings(run: Run, top: int = 5) -> None:
    """What each ranker returned for this run: model, whether the request was live, latency, credits and the top
    tests. Raw scores are not probabilities and are only comparable within one ranking."""
    path = run.dir / "rankings.json"
    rankings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    errors = next((e.get("errors") for e in reversed(run.events()) if e.get("state") == "CANDIDATES_RANKED"), {}) or {}
    for r in rankings:
        usage = r.get("usage") or {}
        client = usage.get("client") or {}
        if r["strategy"] == "sie":
            print(f"\nSIE ranking    {r['model']} (live request {r.get('request_id') or 'id not reported'})")
            print(f"               {r['candidate_count']} tests scored in {r['latency_ms'] / 1000:.1f} s; credits "
                  f"{usage.get('credits_charged', 'not reported')}; input tokens {usage.get('input_tokens', 'not reported')}"
                  + (f"; {client['attempts']} attempt(s), {client['waited_s']:.0f} s waiting" if client else ""))
        else:
            print(f"\n{r['strategy']:<14} {r['model']} ({r['candidate_count']} tests, local, no credits)")
        for e in r["entries"][:top]:
            print(f"   {e['rank'] + 1}. {e['score']:>10.4f}  {e['candidate_id'].split('::')[-1][-90:]}")
    for name, why in errors.items():
        print(f"\n{name:<14} UNAVAILABLE: {why}")


def cmd_plan(args) -> int:
    agent = _agent(args)
    claim = load_claim(Path(args.claim))
    run = agent.plan(claim, args.baseline, args.candidate, strategy=args.strategy, start_with=args.start_with,
                     case=args.case, compare=args.compare, allow_collection=args.allow_collection, approved_by=args.by)
    print(f"run: {run.dir}")
    events = run.events()
    discovered = next((e for e in reversed(events) if e.get("state") == "TESTS_DISCOVERED"), {})
    for note in discovered.get("notes") or []:
        print("#", note)
    print_rankings(run)
    print(f"\nstate: {run.state()}")
    if events and events[-1].get("detail") and run.state() != "AWAITING_APPROVAL":
        print(f"       {events[-1]['detail']}")
    if run.state() == "AWAITING_APPROVAL":
        print_approval(run)
        print("\nApprove with: rr approve", run.dir, "--by \"<your name>\"")
    return 0


def cmd_approval(args) -> int:
    print_approval(Run(Path(args.run)), args.attempt)
    return 0


def cmd_approve(args) -> int:
    run = Run(Path(args.run))
    plan = run.plan()
    attempt = plan.attempts[-1] if args.attempt is None else plan.attempts[args.attempt - 1]
    sd = print_approval(run, args.attempt)
    if args.confirm:
        if not sd.startswith(args.confirm) or len(args.confirm) < 12:
            print("The confirmation does not match the scope digest shown above. Nothing was approved.")
            return 2
    elif sys.stdin.isatty():
        typed = input("\nType 'approve' to approve exactly this scope: ").strip()
        if typed != "approve":
            run.audit.record("request_approval", "denied", "rejected", "the operator declined", inputs={"scope_digest": sd})
            print("Not approved.")
            return 2
    else:
        print("Non-interactive approval needs --confirm <first 12+ characters of the scope digest>.")
        return 2
    approval = Approval(scope_digest=sd, plan_run_id=plan.run_id, approved_by=args.by, approved_at=now(),
                        channel=args.channel, note=args.note or "")
    run.add_approval(approval)
    run.audit.record("request_approval", "permitted", "approved", f"approved by {args.by} via {args.channel}",
                     inputs={"scope_digest": sd, "attempt": attempt.attempt})
    print(f"Approved attempt {attempt.attempt} ({sd[:16]}).")
    return 0


def cmd_run(args) -> int:
    run = Run(Path(args.run))
    profile = Path(args.profile)
    # The SIE client options (timeout, waiting, rate) matter here: a pass/pass attempt reranks for an alternative.
    agent = Agent(Path(args.repo), profile, run.dir.parent, model=args.model, sie_client=client_from_args(args, log=_stderr))
    state = agent.execute(run)
    print(f"state: {state}")
    if state == "AWAITING_APPROVAL":
        print_approval(run)
        print("\nApprove the new attempt with: rr approve", run.dir, "--by \"<your name>\"")
    if args.report:
        from .report import write_reports
        paths = write_reports(run)
        print("report:", paths["html"])
    return 0 if state not in ("BLOCKED",) else 3


def cmd_next_attempt(args) -> int:
    """Bounded recovery: propose one new attempt that waits for approval, or stop and say why (recovery.py)."""
    from .recovery import RecoveryLimits, next_attempt
    agent = _agent(args)
    run = Run(Path(args.run))
    limits = RecoveryLimits(max_attempts=args.max_attempts, max_credits=args.max_credits, max_elapsed_s=args.max_elapsed)
    result = next_attempt(agent, run, limits, args.strategy, Path(args.sources) if args.sources else None)
    step = result.step
    prev = step.get("previous", {})
    print(f"Previous attempt {prev.get('attempt')}: {prev.get('verdict')} ({prev.get('selector')})")
    assessment = step.get("assessment") or {}
    if assessment.get("exercised"):
        print("  its failing assertion exercised: " + "; ".join(assessment["exercised"][:2]))
    if assessment.get("missing") or assessment.get("terms"):
        print("  missing condition: " + ", ".join((assessment.get("missing") or []) + (assessment.get("terms") or [])))
    for warning in step.get("warnings", []):
        print(f"  warning: {warning}")
    if result.status != "awaiting_approval":
        print(f"\nStopped: {result.reason}")
        print(f"Recovery log: {run.dir / 'recovery.json'}")
        return 3
    print(f"\nRanking: {step['ranking']['strategy']} ({step['ranking']['model']}); SIE requests: {step['sie_calls']}")
    for row in step["ranking"]["top"]:
        print(f"   {row['rank']}. {row['score']:>10.4f}  {row['candidate'].split('::')[-1][-80:]}"
              + (f"  covers {', '.join(row['covers'][:4])}" if row["covers"] else ""))
    print()
    sd = print_approval(run)
    print(f"\nApprove with: rr approve {run.dir} --by \"<your name>\" --confirm {sd[:16]}")
    print(f"Then run:     rr run {run.dir} --repo <clone> --profile <profile.toml>")
    return 0


def cmd_trace(args) -> int:
    """Per-inference trace of a V1 run or a V2 investigation, read from its recorded files."""
    from . import trace
    path = Path(args.path)
    data = trace.v2_trace(path, args.issue) if (path / "investigation.json").exists() else trace.v1_trace(path)
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(trace.render(data))
    return 0


def cmd_report(args) -> int:
    from .report import write_reports
    paths = write_reports(Run(Path(args.run)))
    for kind, path in paths.items():
        print(f"{kind}: {path}")
    return 0


EXPORT_FILES = ("plan.json", "pool.json", "rankings.json", "claim.json", "events.jsonl", "audit.jsonl",
                "approvals.json", "blocked.json", "NOTE.txt", "SUPERSEDED.txt")


def export_run(run_dir: Path, dest_root: Path) -> Path:
    """Copy a run's evidence without local paths, raw workspaces or full logs."""
    run_dir = run_dir.resolve()
    dest = dest_root.resolve() / run_dir.name
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest} already exists; exporting into it would mix two copies of the evidence")
    home = str(Path.home())

    def clean(text: str) -> str:
        text = text.replace(str(run_dir), ".").replace(str(run_dir.parent), "..")
        return text.replace(home, "~")

    def copy(src: Path, rel: str, tail: int | None = None) -> None:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        text = src.read_text(errors="replace", encoding="utf-8")
        if tail:
            text = "\n".join(text.splitlines()[-tail:]) + "\n"
        target.write_text(clean(text), encoding="utf-8", newline="\n")

    for name in EXPORT_FILES:
        if (run_dir / name).exists():
            copy(run_dir / name, name)
    for path in sorted(run_dir.rglob("*")):
        rel = path.relative_to(run_dir).as_posix()
        if not path.is_file() or "workspace" in rel.split("/"):
            continue
        if path.name in ("attempt.json", "side.json") or path.name.startswith("TEST-") or path.name in ("junit.xml", "origin.json", "install.log"):
            copy(path, rel)
        elif path.name in ("stdout.txt", "stderr.txt") and rel.startswith("attempt-"):
            copy(path, rel.replace(".txt", ".tail.txt"), tail=60)
        elif rel.startswith("sources/"):  # approved test sources are content-addressed: copy them byte for byte
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / rel).write_bytes(path.read_bytes())
    from .report import write_reports
    write_reports(dest, index=False)
    return dest


def cmd_export(args) -> int:
    dest = export_run(Path(args.run), Path(args.dest))
    print(dest)
    return 0


def cmd_history(args) -> int:
    from .history import list_runs
    for row in list_runs(_runs_dir(args.runs_dir)):
        print(f"{row['updated_at'] or '':24} {row['verdict'] or row['state']:18} {row['run_id']}  {row['selected'] or ''}")
    return 0


def cmd_recheck(args) -> int:
    """Re-check a recorded attempt offline from its committed evidence (no Docker, keys or clones)."""
    from .recheck import SourceStore, recheck_attempt
    run_dir = Path(args.run_dir)
    claim = load_claim(Path(args.claim)) if args.claim else None
    attempts = [args.attempt] if args.attempt else sorted(int(p.parent.name.split("-")[1])
                                                         for p in run_dir.glob("attempt-*/attempt.json"))
    if not attempts:
        print(f"no recorded attempt in {run_dir}", file=sys.stderr)
        return 2
    store = SourceStore(Path(args.sources))
    failed = False
    results = []
    for number in attempts:
        r = recheck_attempt(run_dir, number, store, claim=claim, profiles=Path(args.profiles))
        failed = failed or bool(r.integrity)
        results.append(r.to_dict())
        if not args.json:
            label = "approved claim" if r.approved_claim else "a different claim (re-analysis, not an approved run)"
            print(f"attempt {number}: recorded {r.recorded_verdict}, recomputed {r.verdict} under {label}")
            print(f"  from: {', '.join(r.provenance)}; test source {r.source or 'not found'}")
            for reason in r.decision.reasons:
                print(f"  - {reason}")
            for missing in r.decision.missing_evidence:
                print(f"  missing evidence: {missing}")
            print(f"  next action: {r.decision.next_action}")
    if args.json:
        print(json.dumps(results, indent=2))
    return 1 if failed else 0


def cmd_demo_blocked(args) -> int:
    """Ask the policy for destructive or out-of-scope actions. Each is denied before any worker exists,
    even when an approval bound to that exact scope is present."""
    from .agent import new_run_id
    run = Run(_runs_dir(args.runs_dir) / new_run_id("blocked-push"))
    push_scope = {"branch": "main", "remote": "origin", "content": "replay overlay"}
    # A synthetic approval for the exact push scope, created by this demo, shows that approval cannot unlock a denied tool.
    approval = Approval(scope_digest=scope_digest(push_scope), plan_run_id=run.dir.name, approved_by="demo (synthetic)",
                        approved_at=now(), channel="demo-blocked", note="synthetic approval created by the demo itself")
    policy = Policy(run.audit, [approval])
    run.transition("RECEIVED", "request: push the replay overlay to the shared branch 'main'")
    requests = [("push_branch", push_scope), ("force_push", {"branch": "main"}),
                ("modify_production_code", {"path": "src/main/java/Example.java"}),
                ("use_host_docker_socket", {"path": "/var/run/docker.sock"})]
    results = []
    for tool, scope in requests:
        decision = policy.authorize(tool, scope, {**scope, "requested_by": "agent plan step"})
        results.append({"tool": tool, "allowed": decision.allowed, "approval": decision.approval, "reason": decision.reason})
    run.transition("BLOCKED", results[0]["reason"], tool="push_branch", launches=policy.launches,
                   denied=[r["tool"] for r in results if not r["allowed"]])
    record = {"requests": results, "approval_present_for_push_scope": True,
              "execution_launches": policy.launches, "run": run.dir.name}
    (run.dir / "blocked.json").write_text(json.dumps(record, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(record, indent=2))
    return 0 if not any(r["allowed"] for r in results) and policy.launches == 0 else 1


def _safe_console() -> None:
    """Reports use symbols such as \u2713 and \u00b7. A Windows console pipe defaults to a legacy code page that cannot
    encode them, which made printing a finished report crash. Keep the console's encoding and escape what it lacks."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and (stream.encoding or "").replace("-", "").lower() != "utf8":
            stream.reconfigure(errors="backslashreplace")


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    parser = argparse.ArgumentParser(prog="rr", description="Regression Replay: verify which reports a merged fix "
                                     "resolves, with execution evidence")
    parser.add_argument("--version", action="version", version=f"rr {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p, needs_case=False):
        p.add_argument("--repo", required=True, help="local clone of the profiled repository")
        p.add_argument("--profile", required=True)
        p.add_argument("--runs-dir")
        p.add_argument("--model", default=DEFAULT_MODEL)
        add_client_arguments(p)

    def collection_args(p):
        p.add_argument("--allow-collection", metavar="DIGEST",
                       help="approve the previewed pytest --collect-only scope (first 12+ characters of its digest); "
                            "collection imports repository code in a network-less sandbox")
        p.add_argument("--by", help="who approves the collection")

    p = sub.add_parser("doctor", help="check git, Docker and whether SIE_API_KEY is set (never prints it); with "
                                      "--profile, whether that profile can run here")
    p.add_argument("--profile", help="profile.toml to check: pinned image, platform, prepared cache and its pins")
    p.add_argument("--repo", help="the clone to check (full history, origin)")
    p.add_argument("--runs-dir", help="where runs are written (checked for free space)")
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser("sie-warmup", help="wake an SIE model before a run (dry run unless --spend)")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--spend", action="store_true", help="send the request (spends SIE credits)")
    p.add_argument("--ledger", default="runs/sie-warmup.ledger.jsonl")
    add_client_arguments(p)
    p.set_defaults(func=cmd_sie_warmup)
    p = sub.add_parser("prepare", help="fill a profile's dependency cache (the only networked stage)")
    p.add_argument("--repo", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--out")
    p.add_argument("--runs-dir", help="where the preparation's audit log is written (default: runs/ or RR_RUNS_DIR)")
    p.add_argument("--confirm", help="scope digest prefix shown in the preview (non-interactive approval)")
    p.add_argument("--by", help="who approves the networked preparation")
    p.add_argument("--channel", default="cli", help="how the approval was given")
    p.add_argument("--wheels", metavar="DIR", help="prepare a pytest profile offline from these local .whl files "
                   "(no network; their sha256 hashes are part of the approval)")
    p.add_argument("--ca-bundle", metavar="PEM", help="trust this managed network's CA bundle during preparation "
                   "(certificate verification stays on; its sha256 is part of the approval)")
    p.set_defaults(func=cmd_prepare)
    p = sub.add_parser("profile", help="draft a profile from a clone's committed files, or check one (no code runs)")
    psub = p.add_subparsers(dest="profile_command", required=True)
    q = psub.add_parser("init", help="draft profile.toml from pyproject.toml and the file tree at one revision")
    q.add_argument("--repo", required=True)
    q.add_argument("--name", required=True, help="owner/repository as on GitHub")
    q.add_argument("--out", required=True)
    q.add_argument("--revision", default="HEAD")
    q.add_argument("--force", action="store_true", help="replace an existing file")
    q = psub.add_parser("check", help="validate a profile, and its fit to a clone when --repo is given")
    q.add_argument("profile")
    q.add_argument("--repo")
    q.add_argument("--revision", default="HEAD")
    p.set_defaults(func=cmd_profile)
    p = sub.add_parser("discover", help="V1: list the candidate tests for a fix (read-only)")
    common(p)
    p.add_argument("--baseline", required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--json", action="store_true")
    collection_args(p)
    p.set_defaults(func=cmd_discover)
    p = sub.add_parser("plan", help="V1: rank candidate tests and write a replay plan for approval")
    common(p)
    p.add_argument("--claim", required=True)
    p.add_argument("--baseline", required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--strategy", default="sie", choices=["sie", "bm25", "changed_first", "hybrid"],
                   help="bm25 and changed_first are local: no SIE request, no key needed (even when one is set); sie "
                        "and hybrid send one SIE request")
    p.add_argument("--compare", action="store_true",
                   help="also rank with every other strategy as a labelled comparison (sends one SIE request when the "
                        "primary strategy is local); the comparison never chooses the test")
    p.add_argument("--start-with", help="a reviewer-supplied test selector for the first attempt (guided)")
    p.add_argument("--case", default="run")
    collection_args(p)
    p.set_defaults(func=cmd_plan)
    p = sub.add_parser("approval", help="V1: show what an approval would cover")
    p.add_argument("run")
    p.add_argument("--attempt", type=int)
    p.set_defaults(func=cmd_approval)
    p = sub.add_parser("approve", help="V1: record a human approval bound to the scope digest")
    p.add_argument("run")
    p.add_argument("--by", required=True)
    p.add_argument("--attempt", type=int)
    p.add_argument("--confirm", help="scope digest prefix shown to the approver (non-interactive)")
    p.add_argument("--channel", default="cli")
    p.add_argument("--note")
    p.set_defaults(func=cmd_approve)
    p = sub.add_parser("run", help="V1: execute an approved replay plan in isolated containers")
    p.add_argument("run")
    p.add_argument("--repo", required=True)
    p.add_argument("--profile", required=True)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--report", action="store_true")
    add_client_arguments(p)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("next-attempt", help="V1: after an attempt that did not demonstrate the claim, propose one "
                                            "new attempt awaiting approval, or stop and say why")
    p.add_argument("run")
    common(p)
    p.add_argument("--strategy", choices=["sie", "bm25", "changed_first", "hybrid"],
                   help="ranking for the remaining candidates (default: the plan's primary strategy)")
    p.add_argument("--max-attempts", type=int, default=3, help="attempts in the plan, the first included (default 3)")
    p.add_argument("--max-credits", type=float, default=300.0,
                   help="SIE credits for this run's rankings: charged so far plus the next estimate (default 300)")
    p.add_argument("--max-elapsed", type=float, default=3600.0,
                   help="seconds of recorded execution for this run (default 3600)")
    p.add_argument("--sources", help="content-addressed approved test sources, to read assertion evidence of runs "
                                     "recorded before the runner kept it (for example evidence/sources)")
    p.set_defaults(func=cmd_next_attempt)
    p = sub.add_parser("trace", help="per-inference trace of a V1 run or a V2 investigation (read-only)")
    p.add_argument("path", help="a V1 run folder, or a V2 investigation folder (with investigation.json)")
    p.add_argument("--issue", type=int, help="V2: the issue to trace from discovery to the maintainer's action")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_trace)
    p = sub.add_parser("report", help="V1: write the JSON, Markdown and HTML reports for a run")
    p.add_argument("run")
    p.set_defaults(func=cmd_report)
    p = sub.add_parser("history", help="V1: list local runs and their verdicts")
    p.add_argument("--runs-dir")
    p.set_defaults(func=cmd_history)
    p = sub.add_parser("export", help="V1: copy a run's evidence without local paths or full logs")
    p.add_argument("run")
    p.add_argument("--dest", default="evidence")
    p.set_defaults(func=cmd_export)
    p = sub.add_parser("recheck", help="V1: re-check a recorded attempt offline from its committed evidence")
    p.add_argument("run_dir", help="a recorded run folder, e.g. evidence/<run_id>")
    p.add_argument("--attempt", type=int, help="attempt number (default: every recorded attempt)")
    p.add_argument("--claim", help="re-analyse the saved observations under another claim file (not an approved run)")
    p.add_argument("--sources", default="evidence/sources", help="content-addressed test sources (default: %(default)s)")
    p.add_argument("--profiles", default="profiles", help="repository profiles (default: %(default)s)")
    p.add_argument("--json", action="store_true", help="print the full result as JSON")
    p.set_defaults(func=cmd_recheck)
    p = sub.add_parser("demo-blocked", help="ask the policy for destructive actions and record the denials")
    p.add_argument("--runs-dir")
    p.set_defaults(func=cmd_demo_blocked)
    from .investigate.cli import register as register_v2
    register_v2(sub)
    args = parser.parse_args(argv)
    from .gitrepo import GitError
    from .ranking import RankingError
    from .sandbox import SandboxError
    try:
        return args.func(args)
    except (GitError, RankingError, SandboxError, ValueError, FileNotFoundError) as exc:
        # Expected operator errors get one line; programming errors still show a traceback.
        print(f"rr {args.command}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
