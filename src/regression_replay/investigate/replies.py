"""Evidence-aware draft replies for maintainers. Drafts are written locally and never posted.

A reply may only say that something was reproduced, run or verified when the recorded evidence shows it:

* the reply ``kind`` is chosen from the coverage of the issue (coverage.py) and the deterministic outcomes, never
  from the recommendation text alone;
* "We reproduced" needs a report scenario whose symptom was measured before the fix and whose expected behaviour
  was measured with it; a behaviour change seen only in a control is described as found through a control;
* when nothing ran, the reply says so and names the real limitation. When that limitation is our own engine
  (a template that cannot express the configuration, a project type it cannot run, versions it did not select),
  the reply says that instead of asking the reporter for more information.

Each reply has a short body (reported behaviour, what was tested, the before and after result with versions, the
next action, the uncertainty and evidence links) and the full measurements in a collapsed ``<details>`` block.
"""
from __future__ import annotations

import re
from typing import Callable

from ..text import md_code, md_text
from .coverage import CLOSURE, OUR_LIMITATION

KINDS = {
    "reproduced_and_resolved": "Reproduced and resolved",
    "still_reproducible": "Still reproducible",
    "expected_disputed": "Expected behaviour disputed",
    "insufficient_information": "Insufficient reproduction information",
    "unsupported_configuration": "Unsupported configuration",
    "no_execution": "No execution",
    "partial_execution": "Partial execution",
    "infrastructure_failure": "Infrastructure failure",
    "invalid_evidence": "No valid evidence",
    "behaviour_change_via_control": "Behaviour change found through a control",
    "already_closed_review": "Already closed: review recommended",
    "already_closed": "Already closed in the recorded snapshot",
    "not_reproduced": "Not reproduced",
}
DRAFT_NOTE = "DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay."


# ------------------------------------------------------------------------------------------------ plain language
def project_name(repository: str) -> str:
    name = (repository or "").split("/")[-1]
    return name.capitalize() if name.isalpha() else name


def version_name(v: dict, project: str, pr: int) -> str:
    kind, label = v.get("kind"), v.get("label", "")
    if kind == "pre_fix":
        return f"the commit just before PR #{pr} (`{v.get('sha', '')[:7]}`)"
    if kind == "fix":
        return f"the merge commit of PR #{pr} (`{v.get('sha', '')[:7]}`)"
    if kind == "reported":
        return f"the commit named in the discussion (`{v.get('sha', '')[:7]}`)"
    if kind == "release":
        return f"{project} {label}"
    return f"`{md_text(label)}`"


def value_phrase(observed: str) -> str:
    """``returned 'False' (str)`` -> ``returned the string 'False'``; exceptions and exits stay as recorded."""
    text = observed or "no observation"
    m = re.fullmatch(r"returned (.*) \((\w+)\)", text, flags=re.S)
    if m:
        value, typ = m.groups()
        return f"returned the string {md_code(value)}" if typ == "str" else f"returned {md_code(value)}"
    m = re.fullmatch(r"raised (\w+)(?:: (.*))?", text, flags=re.S)
    if m:
        return f"raised `{m.group(1)}`" + (f" ({md_text(m.group(2), 120)})" if m.group(2) else "")
    m = re.fullmatch(r"exited (\d+) before receiving a value(?:: (.*))?", text, flags=re.S)
    if m:
        message = (m.group(2) or "").strip().rstrip(".")
        return f"exited with status {m.group(1)}" + (f" and the message {md_code(message, 120)}" if message else "")
    return md_text(text, 160)


def _arg(a) -> str:
    if isinstance(a, dict) and len(a) == 1 and "float" in a:
        return f"float('{a['float']}')"
    return repr(a)


def invocation(exp: dict | None) -> str:
    """What the experiment does, in plain words."""
    if not exp:
        return "the reported configuration"
    p = exp.get("params") or {}
    if exp.get("template") == "click_option":
        decls = p.get("decls") or []
        opt = next((d.split("/")[0] for d in decls if d.startswith("--")), decls[0] if decls else "the option")
        argv = p.get("argv") or []
        if not argv:
            return f"omitting `{opt}`"
        kwargs = p.get("kwargs") or {}
        if len(argv) == 1 and argv[0] in {d.split("/")[0] for d in decls}:
            # an option declared with is_flag=False and a flag_value accepts a value but was given none
            if kwargs.get("is_flag") is False and "flag_value" in kwargs and not any("/" in d for d in decls):
                return f"passing `{argv[0]}` without a value"
            return f"passing `{argv[0]}`"
        return "running with the arguments " + md_code(" ".join(map(str, argv)))
    if exp.get("template") == "python_call":
        call = f"{p.get('module', '')}.{p.get('function', '')}({', '.join(_arg(a) for a in p.get('args') or [])})"
        return f"calling {md_code(call)}"
    if exp.get("template") == "existing_test":
        return f"running the existing test {md_code(p.get('test') or p.get('node_id') or exp.get('id'))}"
    return f"running experiment `{exp.get('id')}`"


def declaration(scenario: dict | None) -> str | None:
    code = ((scenario or {}).get("extraction") or {}).get("option", {}).get("code") if scenario else None
    return md_code(code, 200) if code else None


def unsupported_features(reason: str) -> list[str]:
    """``... cannot express: type=click.Choice(MyOpt) (only str...); prompt= is not supported ...`` -> short names."""
    if ":" not in reason:
        return []
    out = []
    for part in reason.split(":", 1)[1].split(";"):
        part = part.strip()
        if part.startswith("shares the destination"):
            out.append("two options that share one destination")
            continue
        head = re.split(r" \(| is not| is ", part, maxsplit=1)[0].strip()
        if head:
            out.append(md_code(head, 60))
    return list(dict.fromkeys(out))


def _join(items: list[str]) -> str:
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _groups(o: dict) -> list[tuple[str, list[dict]]]:
    """Consecutive tested versions with the same observation, in the investigation's version order."""
    out: list[tuple[str, list[dict]]] = []
    for v in o.get("versions", []):
        if v.get("status") == "NOT_RUN":
            continue
        seen = (v.get("observed") or [v.get("status")])[0]
        if out and out[-1][0] == seen:
            out[-1][1].append(v)
        else:
            out.append((seen, [v]))
    return out


# ------------------------------------------------------------------------------------------------ classification
def classify(issue: dict, outcomes: list[dict], runs_total: int) -> tuple[str, list[str]]:
    """The reply kind and its modifiers for one issue, from its coverage and the deterministic outcomes."""
    modifiers = []
    report_ids = set(issue["scenarios"]["from_report"]) or {e["scenario_id"] for e in issue["experiments"]} \
        or set(issue["scenarios"]["not_executed"])
    mine = {o.get("experiment_id") or o["scenario_id"]: o for o in outcomes if o["scenario_id"].startswith(f"i{issue['number']}_")}
    roles = {e["id"]: e["role"] for e in issue["experiments"]}
    report_outcomes = [o for k, o in mine.items() if roles.get(k) == "scenario" and o["scenario_id"] in report_ids]
    kinds = {o["outcome"] for o in report_outcomes}
    categories = {g["category"] for g in issue["gaps"]}
    if issue["coverage"] == "none":
        if issue["planned"] and runs_total == 0:
            kind = "no_execution"
        elif issue["planned"]:
            kind = "infrastructure_failure"
        elif categories & OUR_LIMITATION - {"versions_not_covered"}:
            kind = "unsupported_configuration"
        elif categories == {"no_parseable_code"}:
            kind = "insufficient_information"
        else:
            kind = "no_execution"
    elif not issue["valid_evidence"]:
        kind = "infrastructure_failure" if issue["infrastructure_runs"] else "invalid_evidence"
    elif issue["action"] == CLOSURE:
        kind = "reproduced_and_resolved"
    elif "STILL_REPRODUCIBLE" in kinds:
        kind = "still_reproducible"
    elif "NEEDS_CLARIFICATION" in kinds or issue["group"] == "clarification":
        kind = "expected_disputed"
    elif issue["controls_changed"]:
        kind = "behaviour_change_via_control"
    elif not report_outcomes:
        kind = "partial_execution"
    elif "NOT_REPRODUCED" in kinds:
        kind = "not_reproduced"
    else:
        kind = "partial_execution"
    if issue["coverage"] == "partial" and kind != "partial_execution":
        modifiers.append("partial_execution")
    if issue["controls_changed"] and kind != "behaviour_change_via_control":
        modifiers.append("behaviour_change_via_control")
    if issue["recorded_state"]["state"] == "closed" and kind != "reproduced_and_resolved":
        # with evidence that does not support closure the decision deserves a review; without evidence it is only noted
        modifiers.append("already_closed_review" if issue["valid_evidence"] else "already_closed")
    return kind, modifiers


# ------------------------------------------------------------------------------------------------ composition
def compose(issue: dict, record: dict, outcomes: list[dict], runs_total: int,
            link: Callable[[str], str] | None = None) -> dict:
    """The draft for one selected issue: ``{"kind", "modifiers", "labels", "text"}``."""
    link = link or (lambda path: path)
    project = project_name(record.get("repository", ""))
    pr = (record.get("pr") or {}).get("number")
    versions = record.get("versions", [])
    vby = {v["label"]: v for v in versions}
    exps = {e["id"]: e for e in record.get("experiments", [])}
    scen = {s["id"]: s for s in record.get("scenarios", [])}
    n = issue["number"]
    mine = {o.get("experiment_id") or o["scenario_id"]: o for o in outcomes if o["scenario_id"].startswith(f"i{n}_")}
    roles = {e["id"]: e["role"] for e in issue["experiments"]}
    kind, modifiers = classify(issue, outcomes, runs_total)

    def vname(label: str) -> str:
        return version_name(vby.get(label, {"label": label}), project, pr)

    def span(vs: list[dict]) -> str:
        names = [vname(v["version"]) for v in vs]
        if len(names) <= 3:
            return _join(names)
        return f"every tested version from {names[0]} to {names[-1]} ({len(names)} versions)"

    report_ids = set(issue["scenarios"]["from_report"])
    scenario_outcomes = [(k, o) for k, o in mine.items() if roles.get(k) == "scenario"]
    report_first = sorted(scenario_outcomes, key=lambda kv: (kv[1]["scenario_id"] not in report_ids, kv[0]))
    gaps_unsupported = [g for g in issue["gaps"] if g["category"] in ("unsupported_configuration", "unsupported_project")]
    gaps_versions = [g for g in issue["gaps"] if g["category"] == "versions_not_covered"]
    features = list(dict.fromkeys(f for g in gaps_unsupported for f in unsupported_features(g["reason"])))
    para: list[str] = []
    next_step = ""
    uncertainty = []

    def pick(*wanted: str):
        return next(((k, o) for k, o in report_first if o["outcome"] in wanted), None)

    if kind == "reproduced_and_resolved":
        k, o = pick("RESOLVED_FOR_SCENARIO") or report_first[0]
        exp = exps.get(k)
        bad = set(((scen.get(o["scenario_id"]) or {}).get("extraction") or {}).get("bad_versions") or [])
        reproduced = [v for v in o["versions"] if v.get("status") == "REPRODUCED"]
        before = next((v for v in reproduced if v["version"] in bad), None) or \
            next((v for v in reproduced if vby.get(v["version"], {}).get("kind") == "pre_fix"), None) or reproduced[0]
        fixed = [v for v in o["versions"] if v.get("status") == "EXPECTED" and vby.get(v["version"], {}).get("contains_fix")]
        fix_v = next((v for v in fixed if vby[v["version"]].get("kind") == "fix"), fixed[0] if fixed else None)
        later = [vname(v["version"]) for v in fixed if v is not fix_v and vby[v["version"]].get("kind") == "release"]
        para.append(f"We reproduced the reported behaviour on {vname(before['version'])}, where {invocation(exp)} "
                    f"{value_phrase((before.get('observed') or [''])[0])}.")
        if fix_v:
            para.append(f"After PR #{pr}, the same configuration {value_phrase((fix_v.get('observed') or [''])[0])}"
                        + (f", and so did {_join(later)}." if later else "."))
        para.append("The evidence supports closure for this specific scenario.")
        next_step = ("No change to the issue is needed: it was already closed when the snapshot was recorded."
                     if issue["recorded_state"]["state"] == "closed" else
                     f"Suggested next step: close this issue as fixed by #{pr}, if the maintainers agree.")
        next_step += f" If you still see this, could you share your {project} version and the exact command?"
        uncertainty.append("This covers only the configuration above.")
    elif kind == "still_reproducible":
        k, o = pick("STILL_REPRODUCIBLE")
        with_fix = [v for v in o["versions"] if v.get("status") == "REPRODUCED" and vby.get(v["version"], {}).get("contains_fix")]
        para.append(f"We ran the configuration from this report ({invocation(exps.get(k))}). It still "
                    f"{value_phrase((with_fix[0].get('observed') or [''])[0]) if with_fix else 'showed the reported behaviour'} "
                    f"on {span(with_fix)}, which contain PR #{pr}, so the evidence suggests that change does not resolve it.")
        next_step = ("Suggested next step: review whether the closure should stand, because the reported behaviour was "
                     "still measured on versions that contain the fix."
                     if issue["recorded_state"]["state"] == "closed" else
                     "Suggested next step: keep this open and investigate further.")
    elif kind == "expected_disputed":
        k, o = pick("NEEDS_CLARIFICATION") or report_first[0]
        groups = _groups(o)
        desc = "; ".join(f"it {value_phrase(seen)} on {span(vs)}" for seen, vs in groups)
        para.append(f"We ran the configuration from this report ({invocation(exps.get(k))}) on "
                    f"{sum(len(vs) for _, vs in groups)} versions: {desc}.")
        disputed = ((scen.get(o["scenario_id"]) or {}).get("extraction") or {}).get("disputed")
        para.append(("The discussion disagrees about which of these is the intended behaviour"
                     if disputed else "The report does not settle which of these is the intended behaviour")
                    + ", so the measurements alone cannot support closing or reopening this issue.")
        next_step = "Could a maintainer confirm the intended behaviour for this configuration?"
    elif kind == "behaviour_change_via_control":
        if report_first:
            k, o = report_first[0]
            groups = _groups(o)
            if len(groups) == 1:
                para.append(f"Our experiment for this report ({invocation(exps.get(k))}) {value_phrase(groups[0][0])} on all "
                            f"{len(groups[0][1])} tested versions, so it did not reproduce the report: our extracted scenario "
                            "probably does not capture the invocation the report describes.")
            else:
                para.append(f"Our experiment for this report ({invocation(exps.get(k))}) did not match the reported behaviour.")
        for c in issue["controls_changed"][:2]:
            co = mine.get(c["experiment_id"], {})
            pre = next((v for v in co.get("versions", []) if vby.get(v["version"], {}).get("kind") == "pre_fix"), None)
            fix = next((v for v in co.get("versions", []) if vby.get(v["version"], {}).get("kind") == "fix"), None)
            if pre and fix:
                para.append(f"A related control, {invocation(exps.get(c['experiment_id']))}, did change at PR #{pr}: before "
                            f"the merge it {value_phrase((pre.get('observed') or [''])[0])}; after it, it "
                            f"{value_phrase((fix.get('observed') or [''])[0])}.")
        para.append("This change was found through a control, not by reproducing the report directly.")
        next_step = "Could a maintainer confirm whether that change is intended?"
    elif kind == "not_reproduced":
        k, o = pick("NOT_REPRODUCED")
        groups = _groups(o)
        para.append(f"We ran the configuration from this report ({invocation(exps.get(k))}) and it "
                    + "; ".join(f"{value_phrase(seen)} on {span(vs)}" for seen, vs in groups)
                    + ", so we did not reproduce the reported difference. Our extracted scenario may not capture the full setup.")
        next_step = "A minimal example of the failing invocation would let us test the exact case."
    elif kind == "partial_execution":
        tested = [(k, o) for k, o in report_first]
        if features:
            para.append("We could not run the configuration in the report: the current experiment template does not "
                        f"support {_join(features[:3])}.")
        for k, o in tested[:2]:
            groups = _groups(o)
            where = "from the comments" if o["scenario_id"] not in report_ids else "from this report"
            para.append(f"We ran a related configuration {where} ({invocation(exps.get(k))}); it "
                        + "; ".join(f"{value_phrase(seen)} on {span(vs)}" for seen, vs in groups) + ".")
        para.append(f"This does not show whether PR #{pr} resolves the configuration in the report.")
        next_step = "A maintainer-written regression test for the reported configuration would verify the fix."
    elif kind == "unsupported_configuration":
        if any(g["category"] == "unsupported_project" for g in gaps_unsupported):
            para.append("We could not run this report: our experiment templates run Python code, and this project's "
                        "behaviour needs its own test environment, which the investigation does not support. Nothing was executed.")
            next_step = ("A maintainer-written regression test would verify the fix; the existing tests that match this "
                         "report are listed in the investigation record.")
        else:
            para.append("We could not safely reproduce this configuration because the current experiment template does not "
                        f"support the reported option combination ({_join(features[:4])}). Nothing was executed for this report.")
        if gaps_versions:
            para.append(f"For {len(gaps_versions)} other configuration{'s' if len(gaps_versions) != 1 else ''}, the report does "
                        "not name an affected version and none of the versions we selected was known to show the problem, "
                        "so they were not run either.")
        next_step = next_step or "A minimal reproduction or a maintainer-written regression test would help verify the fix."
    elif kind == "insufficient_information":
        para.append("We could not turn this report into a runnable experiment: our parser found no option declaration or "
                    "function call it can execute safely, so nothing was run.")
        next_step = ("If a minimal example that shows the problem can be added, it can be tested on the affected versions; "
                     "a maintainer-written regression test would also cover it.")
    elif kind == "infrastructure_failure":
        problem = issue.get("infrastructure_problems") or []
        para.append(f"We attempted the {issue['counts']['planned_experiments']} planned experiments for this report, but the "
                    "runs produced no valid result because of a problem in our execution environment"
                    + (f" ({md_text(problem[0], 160)})" if problem else "") + ".")
        para.append("This says nothing about the fix either way.")
        next_step = "The experiments should be re-run once the environment problem is fixed."
    elif kind == "invalid_evidence":
        rejected = issue.get("rejected_observations") or []
        para.append(f"We ran the {issue['counts']['planned_experiments']} planned experiments for this report, but our "
                    "validation rejected every observation"
                    + (f" ({md_text(rejected[0], 160)})" if rejected else "") + ", so there is no usable result.")
        para.append("This says nothing about the fix either way.")
        next_step = "The experiments should be re-run with a fresh approval."
    else:  # no_execution
        planned = issue["counts"]["planned_experiments"]
        if planned:
            first = next((exps.get(e["id"]) for e in issue["experiments"] if e["role"] == "scenario"), None)
            para.append(f"We planned {planned} experiment{'s' if planned != 1 else ''} for this report"
                        + (f" ({invocation(first)})" if first else "") + ", but they were not run in this investigation, "
                        "so there is no result yet.")
            next_step = f"Running the approved experiments would show whether PR #{pr} changes this behaviour."
        elif gaps_versions:
            para.append("We did not run this report: it does not name an affected version, and none of the versions we "
                        "selected was known to show the problem.")
            next_step = "Naming the version where the problem appears would let us include it."
        else:
            para.append("Nothing was executed for this report.")
            next_step = "A maintainer-written regression test would help verify the fix."

    if "partial_execution" in modifiers:
        skipped = [g for g in issue["gaps"] if g.get("category") != "execution_incomplete"]
        incomplete = [g for g in issue["gaps"] if g.get("category") == "execution_incomplete"]
        if skipped:
            from_comments = sum(1 for g in skipped if g.get("origin") == "comment")
            where = " from the comments" if from_comments == len(skipped) else ""
            why = f": the current experiment template does not support {_join(features[:3])}" if features else ""
            uncertainty.append(f"We did not run {len(skipped)} other configuration{'s' if len(skipped) != 1 else ''}{where}{why}.")
        if incomplete:
            uncertainty.append(f"{len(incomplete)} experiment{'s' if len(incomplete) != 1 else ''} did not produce valid "
                               "results on every planned version.")
    if "behaviour_change_via_control" in modifiers:
        uncertainty.append(f"A control from this report changed behaviour at PR #{pr}; a maintainer should check it is intended.")
    if "already_closed_review" in modifiers or "already_closed" in modifiers:
        state = issue["recorded_state"]
        when = f" ({state['closed_at'][:10]})" if state.get("closed_at") else ""
        uncertainty.append(f"The issue was already closed in the recorded snapshot{when}; "
                           + ("the evidence above suggests reviewing that decision or its explanation."
                              if issue["valid_evidence"] else "nothing here confirms or contradicts that decision."))
    if issue["valid_evidence"]:
        uncertainty.append(f"Each version is an exact commit, run {_repeats_text(issue, versions)} in an isolated, offline container.")

    evidence = [f"[investigation record]({link('investigation.json')})"]
    if issue["observed"]:
        evidence.insert(0, f"[container runs]({link('executions/')})")
        evidence.append(f"[experiment definitions]({link('test_rr_scenarios.py')})")
    body = [" ".join(para)]
    if next_step:
        body.append(next_step)
    if uncertainty:
        body.append("**Limits:** " + " ".join(uncertainty))
    body.append("**Evidence:** " + ", ".join(evidence))
    body.append(_details(issue, mine, exps, scen, vname))
    labels = [KINDS[kind]] + [KINDS[m] for m in modifiers]
    return {"kind": kind, "modifiers": modifiers, "labels": labels, "text": "\n\n".join(body).strip() + "\n"}


def _repeats_text(issue: dict, versions: list[dict]) -> str:
    planned = issue["counts"]["planned_observations"]
    per = planned // max(1, issue["counts"]["planned_experiments"] * max(1, len(versions)))
    return "once" if per == 1 else "twice" if per == 2 else f"{per} times"


def _details(issue: dict, mine: dict, exps: dict, scen: dict, vname) -> str:
    rows = ["<details><summary>Full measurements</summary>", ""]
    for e in issue["experiments"]:
        o = mine.get(e["id"])
        decl = declaration(scen.get(e["scenario_id"]))
        rows.append(f"**`{e['id']}`** ({e['role']}): {invocation(exps.get(e['id']))}" + (f" with {decl}" if decl else "")
                    + (f". Outcome: `{o['outcome']}`" if o else ". Outcome: not recorded"))
        if o and o.get("versions"):
            rows.append("")
            rows.append("| Version | Result |")
            rows.append("| --- | --- |")
            for v in o["versions"]:
                seen = (v.get("observed") or [v.get("status", "")])[0] if v.get("status") != "NOT_RUN" else "not run"
                rows.append(f"| {vname(v['version'])} | {md_text(seen, 160)} |")
        rows.append("")
    for g in issue["gaps"]:
        if g.get("category") != "execution_incomplete":
            rows.append(f"- `{g['scenario_id']}` not executed: {md_text(g['reason'], 240)}")
    rows += ["", "</details>"]
    return "\n".join(rows)
