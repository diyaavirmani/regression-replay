"""What one V2 investigation actually covered, per selected issue and in total.

Standard library only: the dashboard build loads this file by path, without installing the package.
Inputs are the recorded files as plain dicts: ``investigation.json``, the recommendations (from ``outcomes.json``
or regenerated), every ``run.json``, the plan and the evidence ledger built from them (``decision.ledger``, with the
recorded approvals). Nothing here is specific to a case.

The stages are kept apart on purpose, because each one is a weaker claim than the next:

* **discovered**: related reports that discovery found (explicit links, timeline links, similarity search).
* **selected**: reports chosen for investigation. Selection is not execution.
* **planned**: a selected report with at least one typed experiment generated from it.
* **observed**: at least one recorded observation for one of its experiments. Execution is not success.
* **valid evidence**: at least one observation that is neither ``invalid`` nor ``incompatible``.
* **coverage** ``complete``: every scenario taken from the report has an experiment, and every planned experiment
  has a valid observation on every planned version in every repeat. ``partial``: something ran but at least one
  scenario, experiment, version or repeat has no valid evidence. ``none``: nothing ran for this report.
  Missing evidence is reported as missing, never as a failure of the fix. Repeats are counted as distinct accepted
  repeats from the evidence ledger (decision.py), so a duplicate or copied run never stands in for a missing repeat.
* **execution status** (``not_executed`` / ``partial`` / ``complete``) is the ledger's own: coverage never computes a
  second one, so it always agrees with ``decision.json`` ``execution.status``.
* **outcome group** (a partition of the selected reports, from the deterministic recommendation):
  ``closure_supported`` (for the tested scenario only), ``clarification`` (expected behaviour disputed) and
  ``further_investigation`` (everything else, including reports with nothing executed).
"""
from __future__ import annotations

try:
    from . import decision as _decision
except ImportError:  # loaded by path (site/build.py): load the sibling module the same way
    import importlib.util as _util
    from pathlib import Path as _Path
    _spec = _util.spec_from_file_location("rr_decision", _Path(__file__).with_name("decision.py"))
    _decision = _util.module_from_spec(_spec)
    _spec.loader.exec_module(_decision)

CLOSURE = "Evidence supports closure for the reported scenario"
CLARIFY = "Clarify intended behaviour"
BEHAVIOUR_CHANGE = "Review a behaviour change introduced by the PR"
UNCOVERED = "Add a regression test for an uncovered scenario"

VALID = ("symptom", "expected", "other")

REASONS = (  # substring of a not-executed reason -> category
    ("cannot express", "unsupported_configuration"),
    ("no safe template for this project", "unsupported_project"),
    ("no version where the problem occurs", "versions_not_covered"),
    ("no code the safe templates can parse", "no_parseable_code"),
)
OUR_LIMITATION = {"unsupported_configuration", "unsupported_project", "versions_not_covered"}


def reason_category(reason: str) -> str:
    text = (reason or "").lower()
    return next((cat for key, cat in REASONS if key in text), "other")


def discovery_tags(related: dict) -> list[str]:
    """How a related report was found: ``explicit`` (the PR or its commit names it), ``linked`` (a timeline
    cross-reference from a linked issue), ``sie`` (SIE similarity), ``similarity`` (another ranker), ``mention``."""
    tags = []
    rel = " ".join(related.get("relationships") or [])
    if related.get("explicit"):
        tags.append("explicit")
    if "links to related issue" in rel:
        tags.append("linked")
    if "semantically similar" in rel:
        tags.append("sie" if "SIE" in rel else "similarity")
    if not tags and "mention" in rel:
        tags.append("mention")
    return tags or ["other"]


DISCOVERY_LABEL = {"explicit": "Explicitly linked", "linked": "Linked from a related issue", "sie": "Found through SIE",
                   "similarity": "Found by similarity search", "mention": "Mentioned", "other": "Other"}


def recorded_state(related: dict, perspective: str, retrieved_at: str | None) -> dict:
    """The status this investigation recorded, with where it came from. Never presented as the live status."""
    hist = related.get("historical") or {}
    if perspective == "at_merge" and hist:
        return {"state": hist.get("state", "unknown"), "closed_at": hist.get("closed_at"),
                "basis": hist.get("state_basis") or "reconstructed from timeline events up to the merge",
                "as_of": "merge", "retrieved_at": retrieved_at}
    return {"state": related.get("state") or "unknown", "closed_at": related.get("closed_at"),
            "basis": "GitHub API snapshot recorded by this investigation", "as_of": "snapshot",
            "retrieved_at": retrieved_at}


def issue_coverage(number: int, record: dict, outcomes: list[dict], recommendations: list[dict], runs: list[dict],
                   repeats: int, retrieved_at: str | None, ledger: dict) -> dict:
    prefix = f"i{number}_"
    related = next((r for r in record.get("related", []) if r.get("number") == number), {})
    scenarios = [s for s in record.get("scenarios", []) if s["id"].startswith(prefix)]
    experiments = [e for e in record.get("experiments", []) if e["scenario_id"].startswith(prefix)]
    not_executed = {k: v for k, v in (record.get("not_executed") or {}).items() if k.startswith(prefix)}
    versions = [v["label"] for v in record.get("versions", [])]
    origin = {s["id"]: (s.get("extraction") or {}).get("origin") for s in scenarios}

    slots: dict = {}
    for s in ledger["slots"]:
        slots.setdefault((s["experiment_id"], s["version"]), []).append(s)
    exp_rows = []
    for e in experiments:
        per_version = {}
        for label in versions:
            obs = [o for r in runs if r.get("version") == label for o in _decision._observations(r)
                   if o.get("experiment_id") == e["id"]]
            mine = slots.get((e["id"], label), [])
            # one count per accepted repeat: duplicates, copies and rejected runs never add a repeat
            per_version[label] = {"observations": len(obs),
                                  "valid": sum(s["state"] == "valid" for s in mine),
                                  "incompatible": sum(s["state"] == "incompatible" for s in mine),
                                  "invalid": sum(s["state"] in ("invalid", "stale", "conflicting") for s in mine),
                                  "settled": sum(s["state"] in _decision.SETTLED for s in mine if s["required"]),
                                  "required": sum(1 for s in mine if s["required"])}
        total = sum(v["observations"] for v in per_version.values())
        valid = sum(v["valid"] for v in per_version.values())
        complete = bool(versions) and all(v["required"] and v["settled"] >= v["required"] for v in per_version.values())
        exp_rows.append({"id": e["id"], "scenario_id": e["scenario_id"], "role": e.get("role", "scenario"),
                         "template": e.get("template"), "observations": total, "valid": valid,
                         "incompatible": sum(v["incompatible"] for v in per_version.values()),
                         "invalid": sum(v["invalid"] for v in per_version.values()),
                         "versions_with_valid": sum(v["valid"] > 0 for v in per_version.values()),
                         "complete": complete})

    tested_scenarios = sorted({e["scenario_id"] for e in exp_rows if e["valid"]})
    observed = any(e["observations"] for e in exp_rows)
    valid = any(e["valid"] for e in exp_rows)
    gaps = []
    for sid, why in not_executed.items():
        gaps.append({"scenario_id": sid, "origin": origin.get(sid), "reason": why, "category": reason_category(why)})
    for e in exp_rows:
        if not e["complete"]:
            missing = max(0, len(versions) * repeats - e["valid"])
            gaps.append({"scenario_id": e["scenario_id"], "experiment_id": e["id"], "origin": origin.get(e["scenario_id"]),
                         "reason": f"{missing} of {len(versions) * repeats} planned observations have no valid evidence",
                         "category": "execution_incomplete"})
    if not observed:
        coverage = "none"
    elif gaps:
        coverage = "partial"
    else:
        coverage = "complete"
    infra_runs = [r for r in runs if r.get("infrastructure") is True]
    exp_ids = {e["id"] for e in exp_rows}
    rejected = sorted({str(o.get("note") or "invalid observation") for r in runs for o in _decision._observations(r)
                       if o.get("experiment_id") in exp_ids and o.get("classification") == "invalid"})

    mine = [o for o in outcomes if o.get("scenario_id", "").startswith(prefix)]
    by_exp = {o["experiment_id"]: o for o in mine if o.get("experiment_id")}
    roles = {e["id"]: e["role"] for e in exp_rows}
    controls_changed = [{"experiment_id": x, "finding": o.get("changed_by_pr")} for x, o in by_exp.items()
                        if roles.get(x) == "control" and o.get("changed_by_pr")]
    recs = [r for r in recommendations if r.get("issue") == number]
    # recommendations() writes the issue's main recommendation first, then any follow-up ones for the same issue
    main = recs[0] if recs else None
    action = main.get("action") if main else None
    group = "closure_supported" if action == CLOSURE else "clarification" if action == CLARIFY else "further_investigation"
    state = recorded_state(related, record.get("perspective", ""), retrieved_at)
    tags = discovery_tags(related)
    secondary = [r.get("action") for r in recs if r is not main]
    flags = {
        "closure_supported": group == "closure_supported",
        "clarification": group == "clarification",
        "further_investigation": group == "further_investigation",
        "behaviour_changed": bool(controls_changed),
        "missing_execution": coverage == "none",
        "partial_coverage": coverage == "partial",
        "found_through_sie": "sie" in tags,
        "explicitly_linked": "explicit" in tags,
        "already_closed": state["state"] == "closed",
        "review_recommended": group != "closure_supported" or bool(secondary),
    }
    return {
        "number": number, "title": related.get("title") or (scenarios[0]["title"] if scenarios else ""),
        "url": related.get("url"), "recorded_state": state,
        "discovered_by": tags, "discovery_label": DISCOVERY_LABEL[tags[0]],
        "relationships": related.get("relationships", []), "ranks": related.get("ranks", {}),
        "scores": related.get("scores", {}), "after_merge": bool(related.get("after_merge")),
        "reproduction_info": related.get("reproduction_info"),
        "scenarios": {"total": len(scenarios) or len(not_executed), "tested": tested_scenarios,
                      "not_executed": sorted(not_executed),
                      "from_report": sorted(s for s, o in origin.items() if o == "report"),
                      "from_comments": sorted(s for s, o in origin.items() if o == "comment")},
        "experiments": exp_rows,
        "counts": {"planned_experiments": len(exp_rows), "observed_experiments": sum(e["observations"] > 0 for e in exp_rows),
                   "valid_experiments": sum(e["valid"] > 0 for e in exp_rows),
                   "complete_experiments": sum(e["complete"] for e in exp_rows),
                   "observations": sum(e["observations"] for e in exp_rows), "valid_observations": sum(e["valid"] for e in exp_rows),
                   "planned_observations": len(exp_rows) * len(versions) * repeats},
        "planned": bool(exp_rows), "observed": observed, "valid_evidence": valid, "coverage": coverage, "gaps": gaps,
        "infrastructure_runs": len(infra_runs),
        "infrastructure_problems": sorted({str(p) for r in infra_runs for p in r.get("problems") or []})[:3],
        "rejected_observations": rejected[:3], "outcomes": {o["scenario_id"] if not o.get("experiment_id") else o["experiment_id"]:
                                                              o.get("outcome") for o in mine},
        "controls_changed": controls_changed, "action": action, "secondary_actions": secondary,
        "reasons": (main or {}).get("reasons", []), "group": group, "flags": flags,
    }


def summarise(record: dict, outcomes: dict, recommendations: list[dict] | None, runs: list[dict], plan: dict | None = None,
              retrieved: dict | None = None, *, ledger: dict) -> dict:
    """Per-issue coverage and the investigation totals. ``outcomes`` is the outcomes.json dict; ``recommendations``
    defaults to its own list. ``retrieved`` maps an issue number to when its snapshot was retrieved. ``ledger`` is
    the evidence ledger from decision.py over the same ``plan``, ``runs`` and the recorded approvals; it is required,
    so every surface counts repeats from the same accepted evidence."""
    recs = recommendations if recommendations is not None else outcomes.get("recommendations", [])
    led = ledger
    repeats = led["repeats"]  # the approved repeat count, never the highest one recorded
    runs = [r if isinstance(r, dict) else {} for r in runs]
    versions = len(record.get("versions", []))
    issues = [issue_coverage(n, record, outcomes.get("outcomes", []), recs, runs, repeats, (retrieved or {}).get(n), led)
              for n in record.get("selected", [])]
    expected_runs = versions * repeats if record.get("experiments") else 0
    accepted = {i for i in led["accepted_index"]}
    valid_runs = [r for i, r in enumerate(runs) if i in accepted and r["repeat"] <= repeats and not _decision.run_problem(r)]
    status = led["execution"]["status"]  # the ledger's status, so coverage and decision.json never disagree

    def count(pred) -> int:
        return sum(1 for i in issues if pred(i))

    counts = {
        "discovered": len(record.get("related", [])),
        "selected": len(issues),
        "with_planned_experiments": count(lambda i: i["planned"]),
        "with_observations": count(lambda i: i["observed"]),
        "with_valid_evidence": count(lambda i: i["valid_evidence"]),
        "complete_coverage": count(lambda i: i["coverage"] == "complete"),
        "partial_coverage": count(lambda i: i["coverage"] == "partial"),
        "not_executed": count(lambda i: i["coverage"] == "none"),
        "without_executable_scenarios": count(lambda i: not i["planned"]),
        "planned_not_run": count(lambda i: i["planned"] and not i["observed"]),
        "closure_supported": count(lambda i: i["group"] == "closure_supported"),
        "clarification": count(lambda i: i["group"] == "clarification"),
        "further_investigation": count(lambda i: i["group"] == "further_investigation"),
        "review_recommended": count(lambda i: i["flags"]["review_recommended"]),
        "behaviour_changed": count(lambda i: i["flags"]["behaviour_changed"]),
        "found_through_sie": count(lambda i: i["flags"]["found_through_sie"]),
        "explicitly_linked": count(lambda i: i["flags"]["explicitly_linked"]),
        "recorded_closed": count(lambda i: i["recorded_state"]["state"] == "closed"),
        "experiments": len(record.get("experiments", [])),
        "experiments_observed": len({str(o.get("experiment_id")) for r in runs for o in _decision._observations(r)}),
        "scenarios": len(record.get("scenarios", [])),
        "scenarios_not_executed": len(record.get("not_executed") or {}),
        "versions": versions, "repeats": repeats, "container_runs": len(runs),
        "expected_container_runs": expected_runs, "valid_container_runs": len(valid_runs),
        "infrastructure_runs": sum(1 for r in runs if r.get("infrastructure") is True),
    }
    return {"perspective": record.get("perspective"), "repository": record.get("repository"),
            "pr": (record.get("pr") or {}).get("number"), "execution_status": status, "counts": counts, "issues": issues,
            "checks": consistency(counts)}


def consistency(c: dict) -> list[str]:
    """Problems with the totals; an empty list means the partitions add up. Used by tests and the site check."""
    problems = []
    if c["complete_coverage"] + c["partial_coverage"] + c["not_executed"] != c["selected"]:
        problems.append("coverage groups do not add up to the selected reports")
    if c["closure_supported"] + c["clarification"] + c["further_investigation"] != c["selected"]:
        problems.append("outcome groups do not add up to the selected reports")
    if not c["with_valid_evidence"] <= c["with_observations"] <= c["with_planned_experiments"] <= c["selected"] <= c["discovered"]:
        problems.append("stage counts are not nested (valid <= observed <= planned <= selected <= discovered)")
    if c["closure_supported"] > c["with_valid_evidence"]:
        problems.append("closure is supported for a report without valid evidence")
    if c["container_runs"] == 0 and c["with_observations"]:
        problems.append("observations without container runs")
    return problems
