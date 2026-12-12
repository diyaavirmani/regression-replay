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
"""
from __future__ import annotations

import ast
import hashlib
import json
import re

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


# ------------------------------------------------------------------------------------------------ evidence ledger
def planned_repeats(plan: dict | None, runs: list[dict]) -> int:
    value = (plan or {}).get("repeats")
    if isinstance(value, int) and value > 0:
        return value
    return max((r.get("repeat", 1) for r in runs if isinstance(r.get("repeat"), int)), default=1) or 1


def _run_order(labels: list[str]):
    def key(item):
        i, r = item
        label = r.get("version")
        return (labels.index(label) if label in labels else len(labels), str(label), r.get("repeat") or 0,
                str(r.get("started_at") or ""), digest(r), i)
    return key


def ledger(record: dict, plan: dict | None, runs: list[dict], approvals: list[dict] | None = None) -> dict:
    """Match every recorded observation to an approved slot (experiment, version, repeat). Checks that the plan does
    not describe (revision, environment, digest) are listed in ``checks_skipped`` instead of being assumed to pass."""
    plan = plan or {}
    versions = plan.get("versions") or record.get("versions") or []
    labels = [v["label"] for v in versions]
    experiments = plan.get("experiments") or record.get("experiments") or []
    exp_ids = [e["id"] for e in experiments]
    roles = {e["id"]: e.get("role", "scenario") for e in experiments}
    scenario_of = {e["id"]: e.get("scenario_id", e["id"]) for e in experiments}
    approved_sha = {v["label"]: v.get("sha") for v in plan.get("versions") or []}
    approved_fp = {e["id"]: fingerprint(e) for e in plan.get("experiments") or []}
    repeats = planned_repeats(plan, runs)
    max_repeats = plan.get("max_repeats") if isinstance(plan.get("max_repeats"), int) else None
    image, test_sha = plan.get("image") or None, plan.get("test_file_sha256") or None
    checks, skipped = ["version", "repeat", "duplicate", "conflict"], []
    for name, on in (("revision", approved_sha), ("digest", approved_fp), ("environment", image), ("test_file", test_sha)):
        (checks if on else skipped).append(name)
    scope_digest = (record.get("plan") or {}).get("scope_digest")
    if approvals is None:
        approval = {"checked": False, "approved": None, "scope_digest": scope_digest, "approved_by": []}
        skipped.append("approval")
    else:
        match = [a for a in approvals if scope_digest and a.get("scope_digest") == scope_digest]
        approval = {"checked": True, "approved": bool(match), "scope_digest": scope_digest,
                    "approved_by": sorted({a.get("approved_by", "") for a in match})}
        checks.append("approval")

    rejected_runs, duplicate_runs, accepted = [], [], []
    containers: dict = {}
    for i, r in sorted(enumerate(runs), key=_run_order(labels)):
        label, rep = r.get("version"), r.get("repeat")
        where = {"version": label, "repeat": rep}
        reason = None
        if label not in labels:
            reason = "the version is not in the approved plan"
        elif approved_sha and r.get("sha") != approved_sha.get(label):
            reason = (f"wrong revision: ran {str(r.get('sha'))[:12]}, but the approved {label} revision is "
                      f"{str(approved_sha.get(label))[:12]}")
        elif image and r.get("image") != image:
            reason = f"environment differs from the approved one (image {str(r.get('image'))[:40]})"
        elif test_sha and r.get("test_file_sha256") != test_sha:
            reason = "the rendered test file differs from the approved one"
        elif not isinstance(rep, int) or rep < 1 or (max_repeats is not None and rep > max_repeats):
            reason = "the repeat is outside the approved scope"
        elif approval["checked"] and not approval["approved"]:
            reason = "no recorded approval matches the plan scope"
        if reason:
            rejected_runs.append({**where, "reason": reason})
            continue
        container = (label, r.get("sha"), r.get("started_at"), r.get("finished_at")) if r.get("started_at") else None
        if container is not None and container in containers:
            first = containers[container]
            duplicate_runs.append({**where, "reason": f"a copy of the run recorded as {first[0]} repeat {first[1]}; "
                                   "counted once"})
            continue
        if container is not None:
            containers[container] = (label, rep)
        accepted.append((i, r))

    started = {(r["version"], r["repeat"]) for _, r in accepted}
    run_problem = {}
    for _, r in accepted:
        if r.get("infrastructure") or r.get("problems"):
            run_problem.setdefault((r["version"], r["repeat"]), "; ".join(r.get("problems") or ["infrastructure problem"])[:200])
    candidates: dict = {}
    rejected_obs = []
    for i, r in accepted:
        for j, o in enumerate(r.get("observations") or []):
            eid = o.get("experiment_id")
            where = {"experiment_id": eid, "version": r["version"], "repeat": r["repeat"]}
            if eid not in roles:
                rejected_obs.append({**where, "reason": "the experiment is not in the approved plan"})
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
                    state, note = "missing", "no accepted run for this version and repeat"
                elif not cands:
                    state, note = "not_recorded", "the run recorded no observation for this experiment"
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
                        note = chosen[2].get("note") or run_problem.get((label, rep)) or "invalid observation"
                    if len(usable) > 1:
                        note = (note + "; " if note else "") + f"{len(usable) - 1} duplicate record(s) counted once"
                if chosen is not None:
                    keep[(chosen[0], chosen[1])] = None
                for c in cands:
                    if chosen is None or (c[0], c[1]) != (chosen[0], chosen[1]):
                        if state in ("conflicting", "stale"):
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
        "slots": slots, "consistency": {f"{e}@{v}": c for (e, v), c in sorted(consistency.items())},
        "keep": keep, "accepted_index": [i for i, _ in accepted],
        "execution": {
            "status": status, "planned_runs": planned_runs, "recorded_runs": len(runs),
            "accepted_runs": len(accepted), "started_runs": len({k for k in started if k[1] <= repeats}),
            "runs_without_problems": sum(1 for _, r in accepted if not r.get("infrastructure") and not r.get("problems")),
            "rejected_runs": rejected_runs, "duplicate_runs": duplicate_runs,
            "planned_observations": len(required),
            "recorded_observations": sum(len(r.get("observations") or []) for r in runs),
            "completed_observations": sum(s["state"] not in ("missing", "not_recorded") for s in required),
            "accepted_observations": sum(s["state"] == "valid" for s in required),
            "settled_observations": settled,
            "rejected_observations": rejected_obs,
        },
    }


def accepted_runs(runs: list[dict], led: dict) -> list[dict]:
    """The runs with only the evidence the ledger accepted: rejected runs and duplicate copies removed, stale or
    conflicting observations marked invalid with the reason, so outcomes are computed from accepted evidence only."""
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
    if req and all(s["state"] == "missing" for s in req):  # nothing ran at all: one line, not one per repeat
        remaining.append(f"no accepted run for any of the {len(led['labels'])} approved versions x {led['repeats']} "
                         "repeats; run the approved experiments")
    else:
        for (label, rep), ss in sorted(by_repeat.items(), key=lambda kv: (order.get(kv[0][0], 99), kv[0][1])):
            bad = [x for x in ss if x["required"] and x["state"] not in SETTLED]
            if not bad:
                continue
            name = _version_name(label, vby)
            if all(x["state"] == "missing" for x in bad):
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
    return {"planned": bool(required), "required_experiments": len(required), "planned_observations": len(req),
            "stages": stages,
            "settled_observations": sum(s["state"] in SETTLED for s in req),
            "valid_observations": sum(s["state"] == "valid" for s in req),
            "complete": bool(required) and all(s["state"] in SETTLED for s in req),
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


def assess_issue(number: int, record: dict, outcomes: list[dict], evidence: dict | None = None,
                 roles: dict[str, str] | None = None) -> dict:
    """The issue-wide status, the suggested action and its reasons. ``outcomes`` are ScenarioOutcome dicts.
    ``evidence`` is ``issue_evidence(...)``; None means the caller vouches that the evidence behind ``outcomes``
    is complete (used only to regenerate historical outputs from recorded outcomes). ``roles`` maps experiment ids
    to roles when the record does not list its experiments."""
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
    if evidence is not None and evidence["planned"]:
        if evidence["inconsistent"] and status in ("verified_resolution", "partial_resolution"):
            status, action = "intermittent", KEEP_OPEN
            reasons = [f"repeats disagree on {', '.join(evidence['inconsistent'][:4])}"] + reasons
        if evidence["uncomparable"]:
            review.append("some values have no stable representation and were not compared: "
                          + ", ".join(evidence["uncomparable"][:4]))
        if not evidence["complete"]:
            gap = (f"required evidence incomplete: {evidence['settled_observations']} of {evidence['planned_observations']} "
                   "planned observations have a valid result")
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
    scope = "complete" if ex["status"] == "complete" and not incomplete else "incomplete" if led["experiments"] else "not_planned"
    return {
        "schema": SCHEMA, "synthetic": synthetic,
        "investigation": {"repository": record.get("repository"), "pr": (record.get("pr") or {}).get("number"),
                          "perspective": record.get("perspective"), "scope_digest": led["approval"]["scope_digest"]},
        "scope_status": scope, "incomplete_issues": incomplete,
        "approval": led["approval"],
        "plan": {"versions": led["labels"], "repeats": led["repeats"], "max_repeats": led["max_repeats"],
                 "experiments": len(led["experiments"]), "planned_runs": ex["planned_runs"],
                 "planned_observations": ex["planned_observations"]},
        "checks": led["checks"], "checks_skipped": led["checks_skipped"],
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
