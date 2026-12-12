"""Two-revision Python fixture repositories, replayed with real pytest (FIXTURE, not an upstream case).

``build`` writes a temporary Git repository with two commits (baseline, candidate) of a small production package and
one test file that is identical on both revisions. ``replay`` exports each revision, runs the selected test with the
real pytest of this interpreter as a subprocess, twice per side, and turns each JUnit XML report into a validated side
record with the same ``evidence.validate_side`` the live runner uses. ``save`` writes a complete run folder (plan,
test-harness approval, events, JUnit XML, attempt record, content-addressed test source) so the offline
``recheck.recheck_attempt`` recomputes the verdict through the same path as committed evidence. ``call`` invokes the
reported input directly on one revision, which is the ground truth the verdicts are checked against.

No container is used: these runs are local subprocesses, labelled as fixtures everywhere they appear.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tarfile
import io
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from regression_replay.evidence import validate_side
from regression_replay.models import Claim, SideRun, digest
from regression_replay.plan import AttemptPlan, ReplayPlan
from regression_replay.policy import scope_digest

PACKAGE = "cafe"
TEST_FILE = "tests/test_cafe.py"
CLASSNAME = "tests.test_cafe"
IMAGE = "fixture-local-python"
APPROVER = "test-harness (automated fixture, not a person)"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout.strip()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


@dataclass
class FixtureRepo:
    path: Path
    baseline: str
    candidate: str
    test_source: str
    exports: dict[str, Path] = field(default_factory=dict)

    def export(self, side: str, dest: Path) -> Path:
        """The revision's files, extracted from ``git archive`` (never a checkout of the working tree)."""
        if side in self.exports:
            return self.exports[side]
        revision = self.baseline if side == "baseline" else self.candidate
        data = subprocess.run(["git", "-C", str(self.path), "-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "--format=tar", revision], check=True,
                              capture_output=True).stdout
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(dest, filter="data")
        self.exports[side] = dest
        return dest


PYPROJECT = ('[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n\n'
             '[project]\nname = "cafe"\nversion = "0.0.0"\nrequires-python = ">=3.10"\n\n'
             '[tool.hatch.build.targets.wheel]\npackages = ["cafe"]\n')


def build(root: Path, baseline_code: str, candidate_code: str, test_source: str, packaged: bool = False) -> FixtureRepo:
    """A repository whose baseline and candidate differ only in ``cafe/__init__.py``; the test file is the same.
    ``packaged`` adds a minimal pyproject.toml (hatchling, static version) so the container runner can install it
    offline with the build backend from the prepared cache."""
    repo = root / "repo"
    repo.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main", str(repo))
    _git(repo, "config", "user.email", "fixture@example.invalid")
    _git(repo, "config", "user.name", "Fixture")
    _git(repo, "config", "commit.gpgsign", "false")
    _write(repo / PACKAGE / "__init__.py", baseline_code)
    _write(repo / TEST_FILE, test_source)
    if packaged:
        _write(repo / "pyproject.toml", PYPROJECT)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "baseline")
    baseline = _git(repo, "rev-parse", "HEAD")
    _write(repo / PACKAGE / "__init__.py", candidate_code)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "candidate")
    return FixtureRepo(repo, baseline, _git(repo, "rev-parse", "HEAD"), test_source)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _env(workdir: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST", "PYTHON"))}
    env.update(TZ="UTC", PYTHONPATH=str(workdir), PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
    return env


def run_side(fx: FixtureRepo, root: Path, claim: Claim, side: str, repeat: int, test_name: str) -> tuple[SideRun, Path]:
    """One side, one repeat: real pytest in a subprocess on the exported revision; returns the validated record."""
    workdir = fx.export(side, root / f"export-{side}")
    out = root / "runs" / f"{side}-{repeat}"
    out.mkdir(parents=True, exist_ok=True)
    xml = out / "junit.xml"
    selector = f"{TEST_FILE}::{test_name}"
    started = _now()
    proc = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-rA", "-q",
                           f"--junitxml={xml}", selector], cwd=workdir, env=_env(workdir), capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    finished = _now()
    (out / "stdout.txt").write_bytes(proc.stdout.encode("utf-8"))
    revision = fx.baseline if side == "baseline" else fx.candidate
    record = SideRun(side=side, repeat=repeat, revision=revision, selector=selector, test_file=TEST_FILE,
                     test_file_sha256=digest(fx.test_source), overlay_digest=None, started_at=started,
                     finished_at=finished, duration_s=0.0, exit_code=proc.returncode, timed_out=False,
                     container_image=IMAGE, artifacts=out.as_posix())
    paths = [xml] if xml.exists() else []
    return validate_side(record, paths, CLASSNAME, test_name, fx.test_source, claim.expected_failure, [PACKAGE]), xml


def replay(fx: FixtureRepo, root: Path, claim: Claim, test_name: str, repeats: int = 2) -> tuple[list[SideRun], dict]:
    """Both sides, ``repeats`` times each, in the runner's order. Returns the runs and their XML paths."""
    runs, xmls = [], {}
    for repeat in range(1, repeats + 1):
        for side in ("baseline", "candidate"):
            run, xml = run_side(fx, root, claim, side, repeat, test_name)
            runs.append(run)
            xmls[(side, repeat)] = xml
    return runs, xmls


def call(fx: FixtureRepo, root: Path, side: str, expression: str) -> str:
    """Ground truth: evaluate ``expression`` (e.g. ``cafe.drink('iced tea')``) directly on one revision.

    Returns ``repr`` of the result, or ``raises <ExceptionType>``."""
    workdir = fx.export(side, root / f"export-{side}")
    code = ("import cafe, sys\n"
            "try:\n    value = " + expression + "\nexcept Exception as exc:\n"
            "    print('raises ' + type(exc).__name__)\nelse:\n    print(repr(value))\n")
    proc = subprocess.run([sys.executable, "-c", code], cwd=workdir, env=_env(workdir), capture_output=True,
                          text=True, encoding="utf-8", timeout=60, check=True)
    return proc.stdout.strip()


def plan_for(fx: FixtureRepo, claim: Claim, test_name: str, run_id: str, repeats: int = 2) -> tuple[ReplayPlan, AttemptPlan]:
    sha = digest(fx.test_source)
    attempt = AttemptPlan(attempt=1, candidate_id=f"pytest:{TEST_FILE}::{test_name}",
                          selector=f"{TEST_FILE}::{test_name}", classname=CLASSNAME, name=test_name,
                          test_file=TEST_FILE, test_file_sha256=sha, selected_by="fixture",
                          selection_reason="fixture: the test under examination")
    plan = ReplayPlan(run_id=run_id, created_at=_now(), repository="fixture/cafe",
                      repository_url="https://example.invalid/fixture/cafe", baseline=fx.baseline,
                      candidate=fx.candidate, claim=claim, claim_fingerprint=claim.fingerprint(),
                      profile_fingerprint="f" * 64, pool_fingerprint="p" * 64, candidate_count=1,
                      primary_strategy="fixture", attempts=[attempt], image=IMAGE, limits={"cpus": 1}, repeats=repeats)
    return plan, attempt


def save(dest: Path, fx: FixtureRepo, plan: ReplayPlan, attempt: AttemptPlan, runs: list[SideRun], xmls: dict,
         decision: dict) -> tuple[Path, Path]:
    """A complete run folder plus a source store, as the runner and export would leave them."""
    run_dir = dest / plan.run_id
    sources = dest / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    (sources / f"{digest(fx.test_source)}.py").write_bytes(fx.test_source.encode("utf-8"))
    run_dir.mkdir(parents=True)
    (run_dir / "plan.json").write_bytes(plan.model_dump_json(indent=2).encode("utf-8"))
    scope = plan.scope(attempt)
    (run_dir / "approvals.json").write_bytes(json.dumps([{"scope_digest": scope_digest(scope), "plan_run_id": plan.run_id,
                                                          "approved_by": APPROVER, "approved_at": _now(),
                                                          "channel": "test-harness"}]).encode("utf-8"))
    (run_dir / "events.jsonl").write_bytes((json.dumps({"timestamp": _now(), "state": "AWAITING_APPROVAL", "scope": scope}) + "\n").encode("utf-8"))
    for (side, repeat), xml in xmls.items():
        target = run_dir / "attempt-1" / f"{side}-{repeat}" / "junit.xml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(xml.read_bytes())
    (run_dir / "attempt-1" / "attempt.json").write_bytes(json.dumps(
        {"attempt": attempt.model_dump(), "decision": decision, "runs": [r.model_dump() for r in runs]},
        indent=2).encode("utf-8"))
    return run_dir, sources
