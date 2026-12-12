"""The decision record: one machine-readable answer per selected issue that every surface reads.

Standard library only (like coverage.py): the dashboard build can load this file by path.

Coverage is calculated before any recommendation. Each approved experiment needs one valid observation on every
approved version in every planned repeat (a *slot*). An observation fills a slot only when it comes from a run on the
approved revision, in the approved environment, carries the approved spec digest, and is not a copy of another run.
The stages stay apart: **planned** (the slot exists), **started** (a run for that version and repeat was accepted),
**completed** (the run recorded an observation for the experiment), **valid** (the observation is usable evidence) and
**consistent** (every valid repeat on that version shows the same behaviour). Duplicates fill a slot once; a copy of
one run can never stand in for a missing repeat.

From those slots and the deterministic scenario outcomes the record keeps separate, per issue:

* ``scenarios[].symptom`` / ``state``: what was observed and the current state of each scenario;
* ``attribution``: whether the change happened across the PR's own parent-to-merge transition;
* ``status``: the issue-wide status (see ``STATUS``) and ``closure`` (``supported`` / ``withheld`` / ``not_applicable``);
* ``action``: the suggested maintainer action. It is a suggestion for review; maintainers own the disposition.

Missing required evidence always withholds closure, but only for the issue it belongs to: an unrelated incomplete
issue never invalidates an issue whose required evidence is independently complete. Nothing here is specific to a
case; the same inputs always give a byte-identical record (``dumps``).

Every surface (finalize, the report, the evidence regeneration script and the dashboard build) passes the raw run.json
objects to ``ledger``, which reads them strictly and the same way everywhere: a run counts only when its record is a
well-formed ExecutionRun (a repeat of ``2.0`` or ``"2"`` is not the integer 2), it ran after the approval of the scope
recomputed from plan.json, it finished after it started, it is stored where it says it ran (its ``run-N`` folder and
its ``evidence_dir``), it is not a copy of another container, and a run-level problem (infrastructure, timeout, a
listed problem) invalidates every observation it recorded, as execute.py does. Without plan.json nothing can be
checked against the approved plan: the planned repeats come from the approved execution budget in investigation.json,
the check is listed in ``checks_skipped`` and closure is withheld.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
from datetime import datetime, timezone

SCHEMA = "rr.decision/1"
CLOSURE = "Evidence supports closure for the reported scenario"
KEEP_OPEN = "Keep open for further investigation"
REVIEW_CLOSURE = "Review the closure decision"
RUN_PLANNED = "Run the planned experiments before deciding"
CLARIFY = "Clarify intended behaviour"
REQUIRED_ROLES = ("scenario", "control")
VALID = ("symptom", "expected", "other")
SETTLED = ("valid", "incompatible")  # a determinate, recorded result for the slot
STATUS = {  # issue-wide status -> label shown on every surface
    "verified_resolution": "Verified resolution for the tested scenario",
    "resolved_before_pr": "Already working before this PR",
    "partial_execution": "Evidence incomplete: partial execution",
    "not_executed": "Not executed",
    "partial_resolution": "Partial resolution: review required",
    "mixed_evidence": "Mixed evidence: review required",
    "intermittent": "Intermittent: review required",
    "insufficient_evidence": "Insufficient evidence",
    "still_reproducible": "Still reproducible",
    "control_not_preserved": "A control changed: review required",
    "needs_clarification": "Expected behaviour disputed",
    "not_reproduced": "Not reproduced",
    "not_executable": "Not executable with the current templates",
    "insufficient_information": "Insufficient reproduction information",
}
ATTRIBUTION = ("fixed_by_pr", "already_working_before_pr", "regressed_by_pr", "still_broken", "changed_by_pr", "no_change",
               "unknown", "not_applicable")
ADDRESS = re.compile(r"\bat 0x[0-9a-fA-F]+|0x[0-9a-fA-F]{6,}")
_MISSING = object()


# ------------------------------------------------------------------------------------------------ typed values
def digest(value) -> str:
    """The same canonical digest as ``regression_replay.models.digest``."""
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(data).hexdigest()


def fingerprint(experiment: dict) -> str:
    """``ExperimentSpec.fingerprint()`` for a stored experiment dict."""
    return digest({k: v for k, v in experiment.items() if k != "rationale"})


def _dump(x) -> str:
    return json.dumps(x, sort_keys=True, separators=(",", ":"))


def canonical(value) -> dict:
    """A lossless, stable, tagged encoding of a literal value. Raises TypeError for anything else."""
    if value is None:
        return {"type": "NoneType"}
    if value is Ellipsis:
        return {"type": "ellipsis"}
    if isinstance(value, bool):
        return {"type": "bool", "value": value}
    if isinstance(value, int):
        return {"type": "int", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": repr(value)}  # exact, and keeps nan, inf and -0.0 apart
    if isinstance(value, complex):
        return {"type": "complex", "value": repr(value)}
    if isinstance(value, str):
        return {"type": "str", "value": value}
    if isinstance(value, bytes):
        return {"type": "bytes", "value": value.hex()}
    if isinstance(value, (list, tuple)):
        return {"type": type(value).__name__, "items": [canonical(v) for v in value]}
    if isinstance(value, (set, frozenset)):
        return {"type": type(value).__name__, "items": sorted((canonical(v) for v in value), key=_dump)}
    if isinstance(value, dict):
        pairs = [[canonical(k), canonical(v)] for k, v in value.items()]
        return {"type": "dict", "items": sorted(pairs, key=lambda p: _dump(p[0]))}
    raise TypeError(f"no canonical form for {type(value).__name__}")


def _canonical_or_none(value):
    try:
        return canonical(value)
    except (TypeError, RecursionError):
        return None


def typed_value(raw: dict) -> dict | None:
    """The returned value of one observation as a tagged encoding, or None when it cannot be compared reliably
    (nothing was returned, or only an unstable display text such as a repr with a memory address was recorded)."""
    t = raw.get("returned_type")
    if raw.get("exception") is not None or not t:
        return None
    returned, js = raw.get("returned"), raw.get("returned_json")
    if t == "float":
        if isinstance(returned, str):
            try:
                return {"type": "float", "value": repr(float(returned))}
            except ValueError:
                pass
        if isinstance(js, (int, float)) and not isinstance(js, bool):
            return {"type": "float", "value": repr(float(js))}
        return None
    if isinstance(returned, str) and len(returned) <= 100_000:
        try:
            value = ast.literal_eval(returned)
        except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
            value = _MISSING
        if value is not _MISSING:
            c = _canonical_or_none(value)
            if c is not None:
                return c if type(value).__name__ == t else {"type": t, "of": c}
    if js is not None:
        c = _canonical_or_none(js)
        if c is not None:
            return {"type": t, "of": c}
    if isinstance(returned, str) and returned and not ADDRESS.search(returned):
        return {"type": t, "repr": returned}
    return None


def literal_key(value, type_name: str | None) -> dict | None:
    """The tagged encoding of a JSON literal from an expectation (``returns <value>`` with an optional type name)."""
    natural = type(value).__name__
    t = type_name or natural
    if isinstance(value, dict) and set(value) == {"float"} and t in ("float", "dict"):
        try:
            return {"type": "float", "value": repr(float(value["float"]))}
        except (TypeError, ValueError):
            return None
    if t == "NoneType":
        return {"type": "NoneType"} if value is None else None
    if t == natural:
        return _canonical_or_none(value)
    if t == "tuple" and isinstance(value, list):
        return _canonical_or_none(tuple(value))
    if t == "float" and isinstance(value, int) and not isinstance(value, bool):
        return {"type": "float", "value": repr(float(value))}
    if value is None:  # "returns a <type>" with no value: nothing to compare with
        return None
    c = _canonical_or_none(value)
    return {"type": t, "of": c} if c is not None else None


def behaviour_key(o: dict) -> dict | None:
    """What one observation showed, comparable across repeats: the exception class, or the typed returned value."""
    if o.get("exception") is not None:
        return {"raised": o["exception"]}
    v = typed_value(o)
    return None if v is None else {"returned": v}


# ------------------------------------------------------------------------------------------------ run records
CLASSIFICATIONS = ("symptom", "expected", "other", "incompatible", "invalid")
# ExecutionRun and Observation (investigate/models.py), read strictly: field -> (kind, required)
RUN_FIELDS = {"version": ("str", True), "sha": ("str", True), "repeat": ("int", True), "started_at": ("str", True),
              "finished_at": ("str", True), "duration_s": ("number", True), "exit_code": ("int?", True),
              "timed_out": ("bool", True), "image": ("str", True), "test_file": ("str", True),
              "test_file_sha256": ("str", True), "observations": ("list", False), "junit": ("str_dict", False),
              "problems": ("str_list", False), "infrastructure": ("bool", False), "evidence_dir": ("str", False),
              "imported_from": ("str?", False)}
OBSERVATION_FIELDS = {"experiment_id": ("str", True), "spec_digest": ("str", True), "returned": ("str?", False),
                      "returned_type": ("str?", False), "returned_json": ("any", False), "exception": ("str?", False),
                      "message": ("str?", False), "warnings": ("str_list", False), "exit_code": ("int?", False),
                      "output": ("str?", False), "classification": ("classification", False), "note": ("str", False)}
KIND_TEXT = {"str": "a string", "str?": "a string or null", "int": "an integer", "int?": "an integer or null",
             "number": "a number", "bool": "true or false", "list": "a list", "str_list": "a list of strings",
             "str_dict": "an object of strings", "classification": "one of " + ", ".join(CLASSIFICATIONS)}
UNREADABLE = "_unreadable"  # read_runs stands this key in for a run.json that is not a JSON object


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _kind_ok(kind: str, v) -> bool:
    if kind == "str":
        return isinstance(v, str)
    if kind == "str?":
        return v is None or isinstance(v, str)
    if kind == "int":
        return _is_int(v)
    if kind == "int?":
        return v is None or _is_int(v)
    if kind == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    if kind == "bool":
        return isinstance(v, bool)
    if kind == "list":
        return isinstance(v, list)
    if kind == "str_list":
        return isinstance(v, list) and all(isinstance(x, str) for x in v)
    if kind == "str_dict":
        return isinstance(v, dict) and all(isinstance(k, str) and isinstance(x, str) for k, x in v.items())
    if kind == "classification":
        return isinstance(v, str) and v in CLASSIFICATIONS
    return True


def _shape(data: dict, fields: dict, where: str) -> list[str]:
    out = [f"{where}{k} is missing" for k, (_, required) in fields.items() if required and k not in data]
    out += [f"{where}{k} is {json.dumps(data[k], default=str)[:40]}, not {KIND_TEXT[kind]}"
            for k, (kind, _) in fields.items() if k in data and not _kind_ok(kind, data[k])]
    out += [f"{where}{k} is not a field of the record" for k in sorted(set(data) - set(fields))[:1]]
    return out


def record_problem(run) -> str | None:
    """Why a run.json object is not a well-formed run record (ExecutionRun and its observations, read strictly: a
    repeat of 2.0, "2" or true is not the integer 2, and no field is coerced). None when it is well formed. The ledger
    applies this to the raw JSON on every surface, so a malformed run is rejected the same way everywhere and every
    run it accepts also validates as an ExecutionRun."""
    if not isinstance(run, dict):
        return "malformed run record: not a JSON object"
    if UNREADABLE in run:
        return f"malformed run record: {run[UNREADABLE]}"
    problems = _shape(run, RUN_FIELDS, "")
    for j, o in enumerate(run.get("observations") if isinstance(run.get("observations"), list) else []):
        if problems:
            break
        problems = [f"observation {j + 1} is not an object"] if not isinstance(o, dict) else \
            _shape(o, OBSERVATION_FIELDS, f"observation {j + 1}: ")
    return "malformed run record: " + "; ".join(problems[:3]) if problems else None


def read_runs(inv_dir) -> tuple[list[dict], list[str]]:
    """Every ``executions/<version>/run-N/run.json`` of an investigation as raw JSON (nothing coerced) and the folder
    each was read from (``<version>/run-N``), for ``ledger(..., folders=...)``. A file that is not a JSON object is
    kept as a stand-in the ledger rejects, never dropped and never a crash."""
    from pathlib import Path
    root = Path(inv_dir) / "executions"
    runs, folders = [], []
    for p in sorted(root.glob("*/run-*/run.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
            data = {UNREADABLE: f"run.json could not be read ({type(exc).__name__})"}
        runs.append(data if isinstance(data, dict) else {UNREADABLE: "run.json is not a JSON object"})
        folders.append(p.parent.relative_to(root).as_posix())
    return runs, folders


def timestamp(value):
    """A recorded ISO 8601 time as an aware datetime (UTC when it names no offset), or None. Times with different
    precision (whole seconds, milliseconds) and offsets compare by the instant they name."""
    if not isinstance(value, str) or not value:
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def run_problem(run: dict) -> str | None:
    """The run-level problem execute.py records for a container (a listed problem, an infrastructure failure or a
    timeout), or None. Any of them invalidates every observation of that run."""
    if run.get("problems"):
        return "; ".join(str(p) for p in run["problems"])[:200]
    if run.get("infrastructure"):
        return "infrastructure problem"
    if run.get("timed_out"):
        return "timeout: the run exceeded its time limit"
    return None


def _observations(run) -> list[dict]:
    obs = run.get("observations") if isinstance(run, dict) else None
    return [o for o in obs if isinstance(o, dict)] if isinstance(obs, list) else []


_FOLDER = re.compile(r"run-(\d+)(?!\d)")


def _folder_repeat(name: str) -> int | None:
    m = _FOLDER.match(name or "")
    return int(m.group(1)) if m else None


def _location(run: dict, folder: str | None) -> str | None:
    """Whether a run is stored where it says it ran: execute.py writes ``executions/<version>/run-<repeat>`` and
    records that path as ``evidence_dir``. A record that names another version or repeat is contradictory."""
    label, rep = run["version"], run["repeat"]
    said = f"{label} repeat {rep}"
    path = (run.get("evidence_dir") or "").replace("\\", "/").rstrip("/")
    if path:
        parts = path.split("/")
        if len(parts) < 3 or parts[-3] != "executions" or parts[-2] != label or _folder_repeat(parts[-1]) != rep:
            return f"contradictory: the run says it is {said}, but its evidence_dir is {path[-80:]}"
    if folder is not None:
        parts = folder.split("/")
        if len(parts) != 2 or parts[0] != label or _folder_repeat(parts[1]) != rep:
            return f"contradictory: the run says it is {said}, but it is stored in the folder executions/{folder}"
    return None


def _timing(run: dict, approval: dict, approved_at) -> str | None:
    """A run must record when it ran, finish after it starts and, once an approval is checked, start after it."""
    start_raw, finish_raw = run.get("started_at"), run.get("finished_at")
    start, finish = timestamp(start_raw), timestamp(finish_raw)
    if (start_raw and start is None) or (finish_raw and finish is None):
        return "malformed run record: started_at or finished_at is not an ISO 8601 time"
    if bool(start_raw) != bool(finish_raw):
        return "contradictory: the run records only one of its start and finish times"
    if start and finish and finish < start:
        return f"contradictory: the run finished before it started ({finish_raw} < {start_raw})"
    if approval["checked"]:
        if start is None:
            return "the run records no start time, so it cannot be shown to follow the approval"
        if approved_at is None:
            return "the matching approval records no valid time, so no run can be shown to follow it"
        if start < approved_at[0]:
            return f"stale: the run started at {start_raw}, before the approval at {approved_at[1]}"
    return None


# ------------------------------------------------------------------------------------------------ the approved plan
PLAN_DEFAULTS = {"test_file": "", "test_file_sha256": "", "image": "", "cache_volume": "", "limits": {}, "services": [],
                 "repeats": 2, "max_repeats": 2, "time_budget_s": 900, "max_executions": 0,
                 "operations": ["prepare_workspace", "execute_experiment"]}  # InvestigationPlan's defaults
MISSING_PLAN = "plan.json is missing, so the runs cannot be checked against the approved plan"
SKIPPED = {
    "plan": MISSING_PLAN + "; closure is withheld until it is restored",
    "revision": "the plan names no approved revisions",
    "digest": "the plan names no approved experiment digests",
    "environment": "the plan names no approved image",
    "test_file": "the plan names no approved test file digest",
    "folder": "the run folders were not supplied",
    "approval": "no approval records were supplied",
}


def plan_scope(plan: dict) -> dict:
    """``InvestigationPlan.scope()`` (plan.py) for a plan as plan.json records it: everything its approval covers.
    A plan written before plans recorded a profile fingerprint has no such key, and neither had the scope that was
    approved for it."""
    p = {**PLAN_DEFAULTS, **plan}
    versions = [[v.get("label"), v.get("sha")] for v in p.get("versions") or [] if isinstance(v, dict)]
    most = p["max_executions"]
    if _is_int(most) and most <= 0 and _is_int(p["max_repeats"]):
        most = len(versions) * p["max_repeats"]  # the plan's validator fills in the ceiling
    scope = {"repository": p.get("repository"), "pr": p.get("pr_url"), "profile_fingerprint": p.get("profile_fingerprint"),
             "versions": versions,
             "experiments": sorted(([e.get("id"), e.get("template"), fingerprint(e)] for e in p.get("experiments") or []
                                    if isinstance(e, dict)), key=lambda x: (str(x[0]), str(x[1]), x[2])),
             "test_file": p["test_file"], "test_file_sha256": p["test_file_sha256"], "image": p["image"],
             "cache_volume": p["cache_volume"], "limits": p["limits"], "services": p["services"], "repeats": p["repeats"],
             "max_repeats": p["max_repeats"], "time_budget_s": p["time_budget_s"], "max_executions": most,
             "operations": p["operations"], "network": "none"}
    if "profile_fingerprint" not in plan:
        del scope["profile_fingerprint"]
    return scope


def plan_scope_digest(plan: dict) -> str:
    """The scope digest an approval of this plan.json carries (``digest(InvestigationPlan.scope())``)."""
    return digest(plan_scope(plan))


def skipped_line(skipped: list[str], planned: bool) -> str:
    """The one line every surface shows when a check could not run on planned evidence, or ''."""
    if not planned or not skipped:
        return ""
    return "Checks skipped: " + "; ".join(f"{name} ({SKIPPED.get(name, 'not described by the plan')})" for name in skipped) + "."


# ------------------------------------------------------------------------------------------------ evidence ledger
def planned_repeats(plan: dict | None, runs: list[dict], record: dict | None = None) -> int:
    """The planned repeat count of the approved scope: plan.json's ``repeats``; without plan.json, the approved
    execution budget in investigation.json over the approved versions; never the highest repeat that was recorded,
    unless neither exists."""
    value = (plan or {}).get("repeats")
    if _is_int(value) and value > 0:
        return value
    approved = (record or {}).get("plan") or {}
    budget, versions = approved.get("executions_max"), len((record or {}).get("versions") or [])
    if _is_int(budget) and budget > 0 and versions:
        return -(-budget // versions)
    return max([1] + [r["repeat"] for r in runs if isinstance(r, dict) and _is_int(r.get("repeat"))])


def _run_order(labels: list[str]):
    def key(item):
        i, r = item
        r = r if isinstance(r, dict) else {}
        label, rep = r.get("version"), r.get("repeat")
        return (labels.index(label) if label in labels else len(labels), str(label), rep if _is_int(rep) else 0,
                str(r.get("started_at") or ""), digest(r), i)
    return key


def ledger(record: dict, plan: dict | None, runs: list[dict], approvals: list[dict] | None = None,
           folders: list[str] | None = None) -> dict:
    """Match every recorded observation to an approved slot (experiment, version, repeat). ``runs`` are the raw
    run.json objects; ``folders`` the ``<version>/run-N`` folder each was read from (``read_runs``). Checks that the
    inputs do not allow (revision, environment, digest, folder, approval, the plan itself) are listed in
    ``checks_skipped`` instead of being assumed to pass."""
    plan = plan or {}
    plan_missing = not plan and bool(record.get("plan") or record.get("experiments"))
    versions = plan.get("versions") or record.get("versions") or []
    labels = [v["label"] for v in versions]
    experiments = plan.get("experiments") or record.get("experiments") or []
    exp_ids = [e["id"] for e in experiments]
    roles = {e["id"]: e.get("role", "scenario") for e in experiments}
    scenario_of = {e["id"]: e.get("scenario_id", e["id"]) for e in experiments}
    approved_sha = {v["label"]: v.get("sha") for v in plan.get("versions") or []}
    approved_fp = {e["id"]: fingerprint(e) for e in plan.get("experiments") or []}
    repeats = planned_repeats(plan, runs, record)
    max_repeats = plan.get("max_repeats") if _is_int(plan.get("max_repeats")) else None
    image, test_sha = plan.get("image") or None, plan.get("test_file_sha256") or None
    checks, skipped = ["record", "version", "repeat", "timing", "duplicate", "evidence_dir", "conflict", "run_problem"], []
    if plan_missing:
        skipped.append("plan")
    for name, on in (("revision", approved_sha), ("digest", approved_fp), ("environment", image), ("test_file", test_sha),
                     ("folder", folders is not None)):
        (checks if on else skipped).append(name)
    scope_digest = (record.get("plan") or {}).get("scope_digest")
    plan_digest = plan_scope_digest(plan) if plan else None
    approved_at = None
    if approvals is None:
        approval = {"checked": False, "approved": None, "scope_digest": scope_digest, "plan_digest": plan_digest,
                    "approved_by": [], "reason": "no approval records were supplied"}
        skipped.append("approval")
    else:
        # the approval must cover the plan as recorded now: its scope digest is recomputed from plan.json (without
        # plan.json only the digest investigation.json recorded is left, and the plan check is skipped)
        wanted = plan_digest if plan else scope_digest
        why = ""
        if plan and scope_digest and plan_digest != scope_digest:
            why = "plan.json does not match the scope digest recorded in investigation.json"
        match = [a for a in approvals if isinstance(a, dict) and wanted and a.get("scope_digest") == wanted] if not why else []
        if not match and not why:
            why = "no recorded approval matches the scope of " + ("plan.json" if plan else "the investigation record")
        times = sorted((t, a.get("approved_at")) for a in match for t in [timestamp(a.get("approved_at"))] if t)
        approved_at = times[0] if times else None
        approval = {"checked": True, "approved": bool(match), "scope_digest": scope_digest, "plan_digest": plan_digest,
                    "approved_by": sorted({str(a.get("approved_by", "")) for a in match}), "reason": why}
        checks.append("approval")

    rejected_runs, duplicate_runs, accepted = [], [], []
    not_counted: dict = {}  # (version, repeat) -> why the run recorded for it does not count
    containers: dict = {}
    for i, r in sorted(enumerate(runs), key=_run_order(labels)):
        reason = record_problem(r)
        r = r if isinstance(r, dict) else {}
        label, rep = r.get("version"), r.get("repeat")
        where = {"version": label, "repeat": rep}
        slot = (label, rep) if isinstance(label, str) and _is_int(rep) else None
        if reason:
            pass
        elif label not in labels:
            reason = "the version is not in the approved plan"
        elif approved_sha and r.get("sha") != approved_sha.get(label):
            reason = (f"wrong revision: ran {str(r.get('sha'))[:12]}, but the approved {label} revision is "
                      f"{str(approved_sha.get(label))[:12]}")
        elif image and r.get("image") != image:
            reason = f"environment differs from the approved one (image {str(r.get('image'))[:40]})"
        elif test_sha and r.get("test_file_sha256") != test_sha:
            reason = "the rendered test file differs from the approved one"
        elif rep < 1 or (max_repeats is not None and rep > max_repeats):
            reason = "the repeat is outside the approved scope"
        elif approval["checked"] and not approval["approved"]:
            reason = "no recorded approval matches the plan scope" + (f" ({approval['reason']})" if approval["reason"] else "")
        else:
            reason = _timing(r, approval, approved_at)
        if reason:
            rejected_runs.append({**where, "reason": reason})
            if slot:
                not_counted.setdefault(slot, reason)
            continue
        # one container is one run: a second record of the same container is a copy, wherever it claims to belong
        container = (label, r.get("sha"), r.get("started_at"), r.get("finished_at")) if r.get("started_at") else None
        if container is not None and container in containers:
            first = containers[container]
            reason = f"a copy of the run recorded as {first[0]} repeat {first[1]}; counted once"
            duplicate_runs.append({**where, "reason": reason})
            not_counted.setdefault(slot, reason)
            continue
        reason = _location(r, folders[i] if folders is not None and i < len(folders) else None)
        if reason:
            rejected_runs.append({**where, "reason": reason})
            not_counted.setdefault(slot, reason)
            continue
        if container is not None:
            containers[container] = (label, rep)
        accepted.append((i, r))

    started = {(r["version"], r["repeat"]) for _, r in accepted}
    problem_of = {}
    for _, r in accepted:
        if run_problem(r):
            problem_of.setdefault((r["version"], r["repeat"]), run_problem(r))
    candidates: dict = {}
    rejected_obs = []
    for i, r in accepted:
        trouble = run_problem(r)
        for j, o in enumerate(r.get("observations") or []):
            eid = o.get("experiment_id")
            where = {"experiment_id": eid, "version": r["version"], "repeat": r["repeat"]}
            if eid not in roles:
                rejected_obs.append({**where, "reason": "the experiment is not in the approved plan"})
                continue
            if trouble:  # execute.py: a run-level problem invalidates every observation from that container
                rejected_obs.append({**where, "reason": f"run-level problem: {trouble}"})
                candidates.setdefault((eid, r["version"], r["repeat"]), []).append((i, j, o, "run_problem"))
                continue
            if approved_fp and o.get("spec_digest") != approved_fp.get(eid):
                rejected_obs.append({**where, "reason": "stale: the observation does not carry the approved spec digest"})
                candidates.setdefault((eid, r["version"], r["repeat"]), []).append((i, j, o, "stale"))
                continue
            candidates.setdefault((eid, r["version"], r["repeat"]), []).append((i, j, o, None))

    extra = sorted({rep for _, rep in started if rep > repeats})
    slots, keep = [], {}
    for eid in exp_ids:
        for label in labels:
            for rep in list(range(1, repeats + 1)) + [x for x in extra if (label, x) in started]:
                cands = candidates.get((eid, label, rep), [])
                usable = [c for c in cands if c[3] is None]
                distinct = {_dump({k: v for k, v in c[2].items() if k != "note"}) for c in usable}
                state, note, chosen = None, "", None
                if (label, rep) not in started:
                    why = not_counted.get((label, rep))
                    state, note = "missing", (f"the run recorded for this version and repeat does not count: {why}" if why
                                              else "no accepted run for this version and repeat")
                elif not cands:
                    state, note = "not_recorded", "the run recorded no observation for this experiment"
                elif not usable and any(c[3] == "run_problem" for c in cands):
                    state, note = "invalid", f"run-level problem: {problem_of.get((label, rep), 'run-level problem')}"
                elif not usable:
                    state, note = "stale", "the observation does not carry the approved spec digest"
                elif len(distinct) > 1:
                    state, note = "conflicting", "different records claim this repeat"
                else:
                    chosen = usable[0]
                    cls = chosen[2].get("classification")
                    if cls in VALID:
                        state = "valid"
                    elif cls == "incompatible":
                        state, note = "incompatible", chosen[2].get("note") or ""
                    else:
                        state = "invalid"
                        note = chosen[2].get("note") or problem_of.get((label, rep)) or "invalid observation"
                    if len(usable) > 1:
                        note = (note + "; " if note else "") + f"{len(usable) - 1} duplicate record(s) counted once"
                if chosen is not None:
                    keep[(chosen[0], chosen[1])] = None
                for c in cands:
                    if chosen is None or (c[0], c[1]) != (chosen[0], chosen[1]):
                        if state in ("conflicting", "stale") or (state == "invalid" and chosen is None):
                            keep[(c[0], c[1])] = f"rejected: {note}"
                slots.append({"experiment_id": eid, "scenario_id": scenario_of[eid], "role": roles[eid], "version": label,
                              "repeat": rep, "required": rep <= repeats, "state": state, "note": note,
                              "key": behaviour_key(chosen[2]) if state == "valid" else None})

    groups: dict = {}
    for s in slots:
        if s["state"] == "valid":
            groups.setdefault((s["experiment_id"], s["version"]), []).append(s["key"])
    consistency = {}
    for k, keys in groups.items():
        if any(x is None for x in keys):
            consistency[k] = "unknown"
        else:
            consistency[k] = "consistent" if len({_dump(x) for x in keys}) == 1 else "inconsistent"

    required = [s for s in slots if s["required"]]
    planned_runs = len(labels) * repeats if exp_ids else 0
    settled = sum(s["state"] in SETTLED for s in required)
    status = ("not_executed" if not accepted else "complete" if exp_ids and settled == len(required) else "partial")
    return {
        "labels": labels, "repeats": repeats, "max_repeats": max_repeats, "experiments": exp_ids, "roles": roles,
        "scenario_of": scenario_of, "checks": checks, "checks_skipped": skipped, "approval": approval,
        "scope_problems": [MISSING_PLAN] if plan_missing else [],
        "slots": slots, "consistency": {f"{e}@{v}": c for (e, v), c in sorted(consistency.items())},
        "keep": keep, "accepted_index": [i for i, _ in accepted], "not_counted": not_counted,
        "execution": {
            "status": status, "planned_runs": planned_runs, "recorded_runs": len(runs),
            "accepted_runs": len(accepted), "started_runs": len({k for k in started if k[1] <= repeats}),
            "runs_without_problems": sum(1 for _, r in accepted if not run_problem(r)),
            "rejected_runs": rejected_runs, "duplicate_runs": duplicate_runs,
            "planned_observations": len(required),
            "recorded_observations": sum(len(_observations(r)) for r in runs),
            "completed_observations": sum(s["state"] not in ("missing", "not_recorded") for s in required),
            "accepted_observations": sum(s["state"] == "valid" for s in required),
            "settled_observations": settled,
            "rejected_observations": rejected_obs,
        },
    }


def accepted_runs(runs: list[dict], led: dict) -> list[dict]:
    """The runs with only the evidence the ledger accepted: rejected runs and duplicate copies removed; stale or
    conflicting observations, and those of a run with a run-level problem, marked invalid with the reason; so outcomes
    are computed from accepted evidence only."""
    out = []
    for i in sorted(led["accepted_index"]):
        r = dict(runs[i])
        obs = []
        for j, o in enumerate(r.get("observations") or []):
            if (i, j) not in led["keep"]:
                continue
            why = led["keep"][(i, j)]
            obs.append(o if why is None else {**o, "classification": "invalid", "note": why})
        r["observations"] = obs
        out.append(r)
    return out


def _version_name(label: str, versions: dict) -> str:
    kind = (versions.get(label) or {}).get("kind")
    return {"pre_fix": f"{label} (the PR's parent)", "fix": f"{label} (the merge commit)"}.get(kind, label)


def issue_evidence(number: int, led: dict, versions: list[dict] | None = None) -> dict:
    """Completeness of the evidence one issue requires: its scenario and control experiments on every approved
    version in every planned repeat."""
    prefix = f"i{number}_"
    vby = {v["label"]: v for v in versions or []}
    exps = [e for e in led["experiments"] if led["scenario_of"][e].startswith(prefix)]
    required = [e for e in exps if led["roles"][e] in REQUIRED_ROLES]
    slots = [s for s in led["slots"] if s["experiment_id"] in required]
    req = [s for s in slots if s["required"]]
    by_repeat: dict = {}
    for s in slots:
        by_repeat.setdefault((s["version"], s["repeat"]), []).append(s)
    repeats_by_version = {}
    for label in led["labels"]:
        done = [rep for (v, rep), ss in by_repeat.items() if v == label and all(x["state"] in SETTLED for x in ss)]
        repeats_by_version[label] = {"planned": led["repeats"], "valid": len(done)}
    missing = [{"experiment_id": s["experiment_id"], "version": s["version"], "repeat": s["repeat"], "state": s["state"],
                "note": s["note"]} for s in req if s["state"] not in SETTLED]
    remaining = []
    order = {label: i for i, label in enumerate(led["labels"])}
    not_counted = led.get("not_counted") or {}
    if req and all(s["state"] == "missing" for s in req):  # nothing ran at all: one line, not one per repeat
        refused = sorted({why for why in not_counted.values()})
        remaining.append(f"no accepted run for any of the {len(led['labels'])} approved versions x {led['repeats']} "
                         "repeats; run the approved experiments"
                         + (f" ({len(not_counted)} recorded run(s) do not count: {refused[0][:160]})" if refused else ""))
    else:
        for (label, rep), ss in sorted(by_repeat.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1])):
            bad = [x for x in ss if x["required"] and x["state"] not in SETTLED]
            if not bad:
                continue
            name = _version_name(label, vby)
            if all(x["state"] == "missing" for x in bad) and (label, rep) in not_counted:
                remaining.append(f"{name} repeat {rep}: the recorded run does not count "
                                 f"({not_counted[(label, rep)][:160]}); run this repeat again")
            elif all(x["state"] == "missing" for x in bad):
                remaining.append(f"{name} repeat {rep}: no accepted run; run the approved experiments for this repeat")
            else:
                states = sorted({x["state"] for x in bad})
                remaining.append(f"{name} repeat {rep}: {', '.join(x['experiment_id'] for x in bad)} "
                                 f"{'/'.join(states).replace('_', ' ')}; run this repeat again")
    inconsistent = sorted(k for k, c in led["consistency"].items() if c == "inconsistent" and k.split("@")[0] in required)
    uncomparable = sorted(k for k, c in led["consistency"].items() if c == "unknown" and k.split("@")[0] in required)
    stages = {"planned": len(req), "started": sum(s["state"] != "missing" for s in req),
              "completed": sum(s["state"] not in ("missing", "not_recorded") for s in req),
              "valid": sum(s["state"] == "valid" for s in req),
              "consistent": sum(s["state"] == "valid" and led["consistency"].get(f"{s['experiment_id']}@{s['version']}")
                                == "consistent" for s in req)}
    # evidence that cannot be checked against the approved scope (no plan.json) is never complete
    scope = list(led.get("scope_problems") or []) if required else []
    return {"planned": bool(required), "required_experiments": len(required), "planned_observations": len(req),
            "stages": stages,
            "settled_observations": sum(s["state"] in SETTLED for s in req),
            "valid_observations": sum(s["state"] == "valid" for s in req),
            "complete": bool(required) and all(s["state"] in SETTLED for s in req) and not scope,
            "scope_problems": scope,
            "missing": missing, "repeats_by_version": repeats_by_version, "remaining_checks": remaining,
            "inconsistent": inconsistent, "uncomparable": uncomparable}


def experiment_complete(led: dict, experiment_id: str, label: str) -> bool:
    return all(s["state"] in SETTLED for s in led["slots"]
               if s["experiment_id"] == experiment_id and s["version"] == label and s["required"])


# ------------------------------------------------------------------------------------------------ attribution
ATTRIBUTABLE = ("RESOLVED_FOR_SCENARIO", "STILL_REPRODUCIBLE", "REPRODUCED", "INTERMITTENT", "INCONCLUSIVE")


def attribution(outcome: dict, versions: list[dict], outcomes: list[dict], led: dict | None) -> dict:
    """Whether the behaviour changed across the PR's own parent-to-merge transition, measured with the same
    experiment, with the scenario's controls preserved. Any other evidence (an older release, a later release) is
    reported next to it, never as the PR's effect."""
    results = {r["version"]: r for r in outcome.get("versions") or []}
    parent = next((v for v in versions if v.get("kind") == "pre_fix"), None)
    merge = next((v for v in versions if v.get("kind") == "fix"), None)
    eid = outcome.get("experiment_id")

    def side(v):
        if v is None:
            return None
        r = results.get(v["label"]) or {}
        return {"version": v["label"], "sha": v.get("sha", ""), "status": r.get("status", "NOT_RUN"),
                "observed": (r.get("observed") or [])[:1], "executions": r.get("executions", 0),
                "complete": bool(led is None or (eid and experiment_complete(led, eid, v["label"])))}

    p, m = side(parent), side(merge)
    older = [v["label"] for v in versions if v.get("contains_fix") is False and v.get("kind") != "pre_fix"
             and (results.get(v["label"]) or {}).get("status") == "REPRODUCED"]
    later = []
    if m is not None:
        for v in versions:
            r = results.get(v["label"]) or {}
            if v.get("contains_fix") and v.get("kind") != "fix" and r.get("status") not in (None, "NOT_RUN") \
                    and (r.get("status") != m["status"] or (r.get("observed") or [])[:1] != m["observed"]):
                later.append({"version": v["label"], "status": r.get("status"), "observed": (r.get("observed") or [])[:1]})
    controls = [{"experiment_id": o["experiment_id"], "outcome": o["outcome"], "changed_by_pr": o.get("changed_by_pr")}
                for o in outcomes if o.get("experiment_id") and o["scenario_id"] == outcome["scenario_id"]
                and o["experiment_id"] != eid and o.get("role") == "control"]
    out = {"merge": "unknown", "parent": p, "merge_commit": m, "older_failures": older, "later_changes": later,
           "controls": controls, "basis": ""}
    usable = ("REPRODUCED", "EXPECTED", "OTHER")
    if outcome.get("outcome") not in ATTRIBUTABLE:
        out.update(merge="not_applicable", basis=f"the scenario is {outcome.get('outcome')}, so there is no defined "
                   "symptom-to-expected transition to attribute")
    elif p is None or m is None:
        out["basis"] = "the investigation did not include both the PR's parent and its merge commit"
    elif p["status"] not in usable or m["status"] not in usable or not (p["complete"] and m["complete"]):
        out["basis"] = (f"the PR's parent ({p['status']}, {'complete' if p['complete'] else 'incomplete'}) and merge commit "
                        f"({m['status']}, {'complete' if m['complete'] else 'incomplete'}) were not both measured "
                        "completely and consistently")
    elif any(c["changed_by_pr"] for c in controls):
        out.update(merge="changed_by_pr", basis="a control of this scenario also changed at the PR, so the change cannot be "
                   "attributed to the reported behaviour alone")
    elif p["status"] == "REPRODUCED" and m["status"] == "EXPECTED":
        out.update(merge="fixed_by_pr", basis="the symptom was measured on the PR's parent and the expected behaviour on its "
                   "merge commit, with the same experiment")
    elif p["status"] == "EXPECTED" and m["status"] == "EXPECTED":
        out.update(merge="already_working_before_pr" if older else "no_change",
                   basis=("the PR's parent already showed the expected behaviour; the symptom was measured only on older "
                          "versions (" + ", ".join(older) + ")") if older else "the parent and the merge commit behaved the same")
    elif p["status"] == "EXPECTED" and m["status"] == "REPRODUCED":
        out.update(merge="regressed_by_pr", basis="the expected behaviour on the PR's parent became the symptom on its merge commit")
    elif p["status"] == "REPRODUCED" and m["status"] == "REPRODUCED":
        out.update(merge="still_broken", basis="the symptom was measured on both the PR's parent and its merge commit")
    elif p["observed"] != m["observed"]:
        out.update(merge="changed_by_pr", basis="the output changed at the PR, but a changed output alone does not show that "
                   "the expected behaviour is satisfied")
    else:
        out.update(merge="no_change", basis="the parent and the merge commit behaved the same")
    return out


# ------------------------------------------------------------------------------------------------ assessment
def _origin(scen: dict, sid: str) -> str | None:
    return ((scen.get(sid) or {}).get("extraction") or {}).get("origin")


def _unrelated(scen: dict, sid: str) -> str:
    """A recorded reason that a comment scenario is unrelated to the report (``extraction.unrelated_reason``)."""
    return str(((scen.get(sid) or {}).get("extraction") or {}).get("unrelated_reason") or "")


def _source(scen: dict, sid: str) -> str:
    s = scen.get(sid) or {}
    return (s.get("sources") or [""])[0]


def _versions_text(o: dict, status: str) -> str:
    return ", ".join(v["version"] for v in o.get("versions") or [] if v.get("status") == status) or "none"


def _first_reason(o: dict) -> str:
    return (o.get("reasons") or [""])[0]


def assess_issue(number: int, record: dict, outcomes: list[dict], evidence: dict,
                 roles: dict[str, str] | None = None) -> dict:
    """The issue-wide status, the suggested action and its reasons. ``outcomes`` are ScenarioOutcome dicts and
    ``evidence`` is ``issue_evidence(...)`` for this issue: there is no assessment without the evidence ledger.
    ``roles`` maps experiment ids to roles when the record does not list its experiments."""
    roles = roles if roles is not None else {e["id"]: e.get("role", "scenario") for e in record.get("experiments", [])}
    scen = {s["id"]: s for s in record.get("scenarios", [])}
    related = {r["number"]: r for r in record.get("related", [])}
    prefix = f"i{number}_"
    mine = [o for o in outcomes if o["scenario_id"].startswith(prefix)
            and (o.get("experiment_id") is None or roles.get(o["experiment_id"]) == "scenario")]
    report_side = [o for o in mine if _origin(scen, o["scenario_id"]) == "report"] or mine
    others = [o for o in mine if o not in report_side]
    material = [o for o in others if o.get("experiment_id") and not _unrelated(scen, o["scenario_id"])]
    kinds = {o["outcome"] for o in report_side}
    controls = [o for o in outcomes if o["scenario_id"].startswith(prefix) and o.get("experiment_id")
                and roles.get(o["experiment_id"]) == "control"]
    unpreserved = [o for o in controls if o["outcome"] != "PRESERVED"]
    state = related.get(number, {}).get("state", "")
    review: list[str] = []

    # the deterministic rule over the report's own scenarios
    if not report_side:
        status, action, reasons = "insufficient_information", "Request additional reproduction information", \
            ["no scenario could be extracted from the report"]
    elif "STILL_REPRODUCIBLE" in kinds:
        status, action = "still_reproducible", KEEP_OPEN
        reasons = [f"{o['scenario_id']}: the reported symptom was measured on versions with the fix "
                   f"({_versions_text(o, 'REPRODUCED')})" for o in report_side if o["outcome"] == "STILL_REPRODUCIBLE"]
    elif "NEEDS_CLARIFICATION" in kinds:
        status, action = "needs_clarification", CLARIFY
        reasons = [r for o in report_side if o["outcome"] == "NEEDS_CLARIFICATION" for r in (o.get("reasons") or [])[:2]]
    elif kinds and kinds <= {"RESOLVED_FOR_SCENARIO", "PRESERVED"} and "RESOLVED_FOR_SCENARIO" in kinds and unpreserved:
        status, action = "control_not_preserved", KEEP_OPEN
        reasons = [f"{o['experiment_id']}: control {o['outcome']} ({_first_reason(o)})" for o in unpreserved]
    elif kinds and kinds <= {"RESOLVED_FOR_SCENARIO", "PRESERVED"} and "RESOLVED_FOR_SCENARIO" in kinds:
        status, action = "verified_resolution", CLOSURE
        reasons = [f"{o['scenario_id']}: reproduced on {_versions_text(o, 'REPRODUCED')}; expected behaviour on "
                   f"{_versions_text(o, 'EXPECTED')}" for o in report_side]
    elif kinds == {"NOT_EXECUTED"} and any(o.get("experiment_id") for o in report_side):
        status, action = "not_executed", RUN_PLANNED
        reasons = [f"{o['scenario_id']}: planned but not executed in this investigation" for o in report_side if o.get("experiment_id")]
    elif kinds == {"NOT_EXECUTED"}:
        cats = " ".join(r.lower() for o in report_side for r in o.get("reasons") or [])
        ours = "cannot express" in cats or "no safe template for this project" in cats
        status = "not_executable" if ours else "insufficient_information"
        action = "Add a regression test for an uncovered scenario" if ours else "Request additional reproduction information"
        reasons = [r for o in report_side for r in (o.get("reasons") or [])[:1]]
    else:
        action = KEEP_OPEN
        status = ("intermittent" if "INTERMITTENT" in kinds else "partial_resolution" if "RESOLVED_FOR_SCENARIO" in kinds
                  else "not_reproduced" if kinds == {"NOT_REPRODUCED"} else "insufficient_evidence")
        reasons = [f"{o['scenario_id']}: {o['outcome']}" + (f" ({_first_reason(o)})" if o.get("reasons") else "")
                   for o in report_side]

    # material scenarios from the discussion: a contradiction is never outweighed by the report's own scenario
    contradictions = [{"scenario_id": o["scenario_id"], "experiment_id": o["experiment_id"],
                       "origin": _origin(scen, o["scenario_id"]) or "unknown", "source_url": _source(scen, o["scenario_id"]),
                       "state": o["outcome"], "detail": _first_reason(o)}
                      for o in material if o["outcome"] in ("STILL_REPRODUCIBLE", "INTERMITTENT")]
    unresolved = [o for o in material if o["outcome"] not in ("RESOLVED_FOR_SCENARIO", "STILL_REPRODUCIBLE", "INTERMITTENT")]
    if contradictions and status != "still_reproducible":
        status, action = "mixed_evidence", KEEP_OPEN
        reasons = [f"Mixed evidence: {c['scenario_id']} ({c['origin']}, {c['source_url']}) is {c['state']}"
                   + (f": {c['detail']}" if c["detail"] else "") for c in contradictions] + reasons
        review.append("scenarios from the same discussion disagree about whether the fix resolves the problem")
    elif status == "verified_resolution" and unresolved:
        status, action = "partial_resolution", KEEP_OPEN
        reasons = [f"Partial resolution: {o['scenario_id']} ({_origin(scen, o['scenario_id'])}, {_source(scen, o['scenario_id'])}) "
                   f"is {o['outcome']}" + (f": {_first_reason(o)}" if o.get("reasons") else "") for o in unresolved] + reasons
        review.append("only part of the discussion's scenarios are resolved")

    # coverage before the recommendation: incomplete required evidence never leaves closure standing
    withheld = False
    if evidence["planned"]:
        if evidence["inconsistent"] and status in ("verified_resolution", "partial_resolution"):
            status, action = "intermittent", KEEP_OPEN
            reasons = [f"repeats disagree on {', '.join(evidence['inconsistent'][:4])}"] + reasons
        if evidence["uncomparable"]:
            review.append("some values have no stable representation and were not compared: "
                          + ", ".join(evidence["uncomparable"][:4]))
        if not evidence["complete"]:
            counted = (f"required evidence incomplete: {evidence['settled_observations']} of "
                       f"{evidence['planned_observations']} planned observations have a valid result")
            scope = evidence.get("scope_problems") or []
            gap = "; ".join(scope + ([counted] if evidence["settled_observations"] < evidence["planned_observations"]
                                     or not scope else []))
            review.append(gap)
            # keep findings that do not rest on the incomplete runs: a symptom measured with the fix, a contradiction,
            # a report the templates cannot run, or a disputed expectation; withhold everything else
            if status in ("still_reproducible", "mixed_evidence", "not_executable", "insufficient_information") or (
                    status == "needs_clarification" and any(
                    ((scen.get(o["scenario_id"]) or {}).get("extraction") or {}).get("disputed") for o in report_side)):
                reasons = reasons + [gap]
            elif evidence["settled_observations"] == 0 and evidence["stages"]["completed"]:
                # the runs happened, but not one observation they recorded is usable evidence
                status, action, withheld = "insufficient_evidence", RUN_PLANNED, True
                reasons = [gap, "the runs recorded observations for this report, but none of them is valid evidence"] \
                    + evidence["remaining_checks"][:3]
            elif evidence["settled_observations"] == 0:
                # already "planned but not executed": keep those reasons and add the count
                reasons = reasons + [gap] if status == "not_executed" else [gap] + evidence["remaining_checks"][:3]
                status, action, withheld = "not_executed", RUN_PLANNED, True
            else:
                status, action, withheld = "partial_execution", RUN_PLANNED, True
                found = [f"{o['scenario_id']}: {o['outcome']} so far, from incomplete evidence (not a decision)"
                         for o in report_side + material if o.get("experiment_id")]
                reasons = [gap] + evidence["remaining_checks"][:3] + found

    if state == "closed" and action == KEEP_OPEN:
        # a closed issue cannot be kept open: the finding is a reason to review the closure, not to reopen it
        action = REVIEW_CLOSURE
    if state == "closed" and action != CLOSURE:
        measured_any = any(v.get("status") != "NOT_RUN" for o in mine for v in o.get("versions") or [])
        # withheld for incomplete evidence: nothing was decided, so nothing suggests revisiting the closure
        reasons.append("the issue is already closed; this finding suggests revisiting that decision or its explanation"
                       if measured_any and not withheld else
                       "the issue is already closed; nothing executed here confirms or contradicts that decision")
    if any(o.get("changed_by_pr") for o in controls):
        reasons.append("a control from this report changed behaviour at the PR (see the separate recommendation)")
    reasons = list(dict.fromkeys(reasons))
    return {"status": status, "action": action, "reasons": reasons, "review": review, "contradictions": contradictions,
            "report_scenarios": [o["scenario_id"] for o in report_side], "material_scenarios": [o["scenario_id"] for o in material],
            "unrelated_scenarios": [{"scenario_id": o["scenario_id"], "reason": _unrelated(scen, o["scenario_id"])}
                                    for o in others if _unrelated(scen, o["scenario_id"])]}


def refine_with_attribution(assessment: dict, issue_attribution: dict) -> dict:
    """A verified resolution whose report scenario already worked on the PR's parent is resolved, but not by this PR."""
    if assessment["status"] == "verified_resolution" and issue_attribution.get("merge") == "already_working_before_pr":
        return {**assessment, "status": "resolved_before_pr",
                "reasons": [f"already working before this PR: {issue_attribution['basis']}"] + assessment["reasons"]}
    return assessment


def issue_attribution(number: int, record: dict, outcomes: list[dict], led: dict | None, report_ids: list[str]) -> dict:
    """The attribution of the issue's report scenarios; ``mixed`` when they disagree."""
    roles = {e["id"]: e.get("role", "scenario") for e in record.get("experiments", [])}
    with_role = [{**o, "role": roles.get(o.get("experiment_id"))} for o in outcomes]
    rows = [attribution(o, record.get("versions", []), with_role, led) for o in with_role
            if o["scenario_id"] in report_ids and o.get("experiment_id") and o["role"] == "scenario"]
    if not rows:
        return {"merge": "not_applicable", "basis": "no executed scenario from the report", "parent": None,
                "merge_commit": None, "older_failures": [], "later_changes": [], "controls": []}
    if len({r["merge"] for r in rows}) == 1:
        return rows[0]
    return {**rows[0], "merge": "mixed", "basis": "the report's scenarios differ: " + ", ".join(r["merge"] for r in rows)}


# ------------------------------------------------------------------------------------------------ the record
def build(record: dict, led: dict, outcomes: list[dict], recommendations: list[dict], synthetic: dict | None = None) -> dict:
    """The decision record. ``recommendations`` are the ones written next to it; their main action per issue must
    equal the record's, or this raises (two surfaces may never disagree)."""
    roles = {e["id"]: e.get("role", "scenario") for e in record.get("experiments", [])}
    scen = {s["id"]: s for s in record.get("scenarios", [])}
    related = {r["number"]: r for r in record.get("related", [])}
    versions = record.get("versions", [])
    with_role = [{**o, "role": roles.get(o.get("experiment_id"))} for o in outcomes]
    issues = []
    for number in record.get("selected", []):
        prefix = f"i{number}_"
        ev = issue_evidence(number, led, versions)
        a = assess_issue(number, record, outcomes, ev)
        attr = issue_attribution(number, record, outcomes, led, a["report_scenarios"])
        a = refine_with_attribution(a, attr)
        main = next((r for r in recommendations if r.get("issue") == number), None)
        if main is not None and main.get("action") != a["action"]:
            raise ValueError(f"#{number}: the recommendation ({main.get('action')}) and the decision record ({a['action']}) disagree")
        rows = []
        for o in with_role:
            if not o["scenario_id"].startswith(prefix) or o["role"] == "contrast":
                continue
            sid, eid = o["scenario_id"], o.get("experiment_id")
            done = bool(eid) and all(experiment_complete(led, eid, label) for label in led["labels"])
            any_valid = bool(eid) and any(s["state"] in SETTLED for s in led["slots"] if s["experiment_id"] == eid)
            rows.append({"scenario_id": sid, "experiment_id": eid, "role": o["role"] or "scenario",
                         "origin": _origin(scen, sid) or "unknown", "source_url": _source(scen, sid),
                         "material": sid in a["report_scenarios"] or sid in a["material_scenarios"] or o["role"] == "control",
                         "unrelated_reason": _unrelated(scen, sid) or None,
                         "evidence": "none" if not eid else "complete" if done else "partial" if any_valid else "none",
                         "state": o["outcome"], "symptom": o.get("resolved_symptom"), "expected": o.get("resolved_expected"),
                         "attribution": (attribution(o, versions, with_role, led)["merge"]
                                         if eid and o["role"] == "scenario" else "not_applicable")})
        uncovered = [{"scenario_id": o["scenario_id"], "origin": _origin(scen, o["scenario_id"]) or "unknown",
                      "source_url": _source(scen, o["scenario_id"]), "reason": _first_reason(o),
                      "category": _category(_first_reason(o))}
                     for o in outcomes if o["scenario_id"].startswith(prefix) and not o.get("experiment_id")]
        closure = "supported" if a["action"] == CLOSURE else "withheld" if ev["planned"] else "not_applicable"
        follow_ups = [r.get("action") for r in recommendations if r.get("issue") == number and r is not main]
        review = list(a["review"])
        if attr.get("merge") in ("unknown", "mixed") and closure == "supported":
            review.append("the fix cannot be attributed to the PR: " + attr["basis"])
        refused = {(m["version"], m["repeat"]): m["note"] for m in ev["missing"] if m["state"] == "missing"
                   and m["note"].startswith("the run recorded for this version and repeat does not count")}
        review += [f"{v} repeat {rep}: {note}"[:240] for (v, rep), note in sorted(refused.items())][:3]
        rel = related.get(number, {})
        extraction = [(scen.get(sid) or {}).get("extraction") or {} for sid in a["report_scenarios"]]
        dispute = {"disputed": any(x.get("disputed") for x in extraction),
                   "fix_claims": [c for x in extraction for c in x.get("fix_claims") or []][:4],
                   "contradictions": [c for x in extraction for c in x.get("contradictions") or []][:4],
                   "note": ("the discussion disputes the intended behaviour: a design question for maintainers, not a "
                            "reproduced defect") if any(x.get("disputed") for x in extraction) else ""}
        issues.append({
            "number": number, "title": rel.get("title", ""), "url": rel.get("url"), "recorded_state": rel.get("state") or "unknown",
            "status": a["status"], "status_label": STATUS[a["status"]], "action": a["action"], "reasons": a["reasons"],
            "closure": closure, "review_required": closure != "supported" or bool(a["contradictions"]) or bool(review)
            or any(x == "Review a behaviour change introduced by the PR" for x in follow_ups),
            "review_reasons": list(dict.fromkeys(review)), "follow_up_actions": follow_ups,
            "evidence": ev, "remaining_checks": ev["remaining_checks"], "contradictions": a["contradictions"],
            "unrelated_scenarios": a["unrelated_scenarios"], "uncovered_scenarios": uncovered,
            "scenarios": rows, "attribution": attr, "dispute": dispute,
        })
    counts = {k: sum(1 for i in issues if i["status"] == k) for k in STATUS}
    counts.update({
        "selected": len(issues), "closure_supported": sum(i["closure"] == "supported" for i in issues),
        "closure_withheld": sum(i["closure"] == "withheld" for i in issues),
        "review_required": sum(i["review_required"] for i in issues),
        "incomplete_evidence": sum(i["evidence"]["planned"] and not i["evidence"]["complete"] for i in issues),
        "with_contradictions": sum(bool(i["contradictions"]) for i in issues),
    })
    counts["attribution"] = {k: sum(i["attribution"].get("merge") == k for i in issues) for k in ATTRIBUTION + ("mixed",)}
    ex = led["execution"]
    incomplete = [i["number"] for i in issues if i["evidence"]["planned"] and not i["evidence"]["complete"]]
    scope = ("complete" if ex["status"] == "complete" and not incomplete and not led["scope_problems"]
             else "incomplete" if led["experiments"] else "not_planned")
    return {
        "schema": SCHEMA, "synthetic": synthetic,
        "investigation": {"repository": record.get("repository"), "pr": (record.get("pr") or {}).get("number"),
                          "perspective": record.get("perspective"), "scope_digest": led["approval"]["scope_digest"]},
        "scope_status": scope, "incomplete_issues": incomplete,
        "approval": led["approval"],
        "plan": {"versions": led["labels"], "repeats": led["repeats"], "max_repeats": led["max_repeats"],
                 "experiments": len(led["experiments"]), "planned_runs": ex["planned_runs"],
                 "planned_observations": ex["planned_observations"]},
        "checks": led["checks"], "checks_skipped": led["checks_skipped"], "scope_problems": led["scope_problems"],
        "execution": {k: v for k, v in ex.items()},
        "consistency": {k: v for k, v in led["consistency"].items() if v != "consistent"},
        "counts": counts, "issues": issues,
        "note": "Suggestions for review: maintainers own every disposition. Nothing is posted or changed.",
    }


def _category(reason: str) -> str:
    text = (reason or "").lower()
    for key, cat in (("cannot express", "unsupported_configuration"), ("no safe template for this project", "unsupported_project"),
                     ("no version where the problem occurs", "versions_not_covered"),
                     ("no code the safe templates can parse", "no_parseable_code")):
        if key in text:
            return cat
    return "other"


def dumps(dec: dict) -> str:
    return json.dumps(dec, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def synthetic_marker(inv_dir) -> dict | None:
    """The ``COUNTERFACTUAL.json`` label of a synthetic copy, or None for recorded evidence."""
    from pathlib import Path
    p = Path(inv_dir) / "COUNTERFACTUAL.json"
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"label": "unreadable marker", "description": "COUNTERFACTUAL.json could not be read", "synthetic": True}
    return {"label": str(data.get("label", "")), "description": str(data.get("description", "")),
            "derived_from": str(data.get("derived_from", "")), "synthetic": True}
