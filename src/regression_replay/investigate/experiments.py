"""Turn extracted scenarios into reviewable experiment specs: scenario, control and contrast experiments.

Rules are generic and type-driven; nothing here knows about a particular repository or issue.
* A scenario experiment reproduces the reported configuration. When the report names a bad and a good
  version, both sides are *relative* predicates ("as measured on <version>"), resolved after execution.
* A control experiment checks behaviour that should not change (an option the report shows unchanged,
  the option actually passed, or an unchanged row of the PR's own test table).
* A contrast experiment varies exactly one normalised condition between two similar scenarios, so the
  report can say whether that condition is what changes the behaviour.
Anything a template cannot express becomes a NOT_EXECUTED entry with the reason.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import Expectation, ExperimentSpec, Scenario
from .templates import TemplateError, validate

CONTRAST_FIELDS = ("flag_value", "default", "type", "multiple", "count", "required")
MAX_CONTRASTS = 4


@dataclass
class Generated:
    specs: list[ExperimentSpec] = field(default_factory=list)
    not_executed: dict[str, str] = field(default_factory=dict)   # scenario id -> reason
    same_configuration: list[tuple[str, str]] = field(default_factory=list)
    contrast_pairs: list[dict] = field(default_factory=list)


def _eid(text: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", text.lower())[:60].strip("_") or "exp"


def _rel(version: str | None) -> Expectation | None:
    return Expectation(kind="as_observed_on", version=version) if version else None


def _first(candidates: list[str], labels: set[str]) -> str | None:
    return next((v for v in candidates if v in labels), None)


def _literal_expectation(result: dict | None) -> Expectation | None:
    if not result:
        return None
    if "exception" in result:
        return Expectation(kind="raises", exception=result["exception"])
    return Expectation(kind="equals", value=result["value"])


def _flag_argv(decls: list[str]) -> list[str] | None:
    longs = [d.split("/")[0] for d in decls if d.startswith("--")]
    return [longs[0]] if longs else None


def generate(scenarios: list[Scenario], labels: set[str], package: str | None) -> Generated:
    out = Generated()

    def add(spec: ExperimentSpec, sid: str) -> bool:
        try:
            validate(spec, package)
        except TemplateError as exc:
            out.not_executed.setdefault(sid, f"the template rejected the experiment: {exc}")
            return False
        out.specs.append(spec)
        return True

    for sc in scenarios:
        ex = sc.extraction
        template = ex.get("template")
        if template is None:
            out.not_executed[sc.id] = "; ".join(sc.missing) or "no executable configuration was extracted"
            continue
        if sc.missing and any("cannot express" in m for m in sc.missing):
            out.not_executed[sc.id] = next(m for m in sc.missing if "cannot express" in m)
            continue
        bad, good = _first(ex.get("bad_versions", []), labels), _first(ex.get("good_versions", []), labels)
        disputed = bool(ex.get("disputed"))
        if template == "click_option":
            opt = ex["option"]
            primary = ex.get("primary") or {}
            reported = primary.get("basis") == "reported" and bool(primary.get("command"))
            params = {"decls": opt["decls"], "kwargs": opt["kwargs"], "argv": list(primary.get("argv") or [])}
            command = ex.get("command") or {}
            if reported:  # replay the reported command as the report's program would run it
                params.update({k: command[k] for k in ("prog_name", "echo") if command.get(k)})
            shown = primary.get("command") or "invoked without the option"
            if ex.get("role") == "control":
                add(ExperimentSpec(id=_eid(sc.id), scenario_id=sc.id, template="click_option", params=params,
                                   expected=_rel(good or bad), role="control",
                                   rationale="the report shows this option unchanged between versions"), sc.id)
                continue
            if not bad:
                out.not_executed[sc.id] = "no version where the problem occurs is among the investigated versions"
                continue
            why = (f"primary reproduction: the reported command `{shown}` ({primary.get('why')})" if reported else
                   "reported configuration, invoked without the option")
            ok = add(ExperimentSpec(id=_eid(sc.id), scenario_id=sc.id, template="click_option", params=params,
                                    symptom=_rel(bad), expected=None if disputed else _rel(good),
                                    rationale=("expected behaviour disputed by a maintainer; recorded without an expectation; "
                                               if disputed else "") + why), sc.id)
            if not ok:  # a control never stands in for a primary reproduction that cannot run
                continue
            if reported:
                for n, ctl in enumerate(ex.get("controls") or []):
                    suffix = {"absent": "absent", "value": "value"}.get(ctl["shape"], f"ctl{n + 1}")
                    if any(sp.id == _eid(f"{sc.id}_{suffix}") for sp in out.specs):
                        suffix = f"ctl{n + 1}"
                    cmd = " ".join([str(command.get("prog_name") or "cmd"), *ctl["argv"]])
                    add(ExperimentSpec(id=_eid(f"{sc.id}_{suffix}"), scenario_id=sc.id, template="click_option",
                                       params={**params, "argv": list(ctl["argv"])}, expected=_rel(good or bad), role="control",
                                       derived_from=_eid(sc.id), varies="argv",
                                       rationale=f"control ({ctl['origin']}): `{cmd}`; {ctl['why']}"), sc.id)
                continue
            given = _flag_argv(opt["decls"])
            if given and good and (opt["kwargs"].get("is_flag") or "flag_value" in opt["kwargs"] or "/" in opt["decls"][0]):
                add(ExperimentSpec(id=_eid(sc.id + "_given"), scenario_id=sc.id, template="click_option",
                                   params={**params, "argv": given}, expected=_rel(good), role="control",
                                   derived_from=_eid(sc.id), varies="argv",
                                   rationale="control: the flag is passed, which the fix should not change"), sc.id)
        elif template == "python_call":
            call = ex["call"]
            params = {k: call[k] for k in ("module", "function", "args", "kwargs", "clock") if call.get(k) is not None or k == "clock"}
            if params.get("clock") is None:
                params.pop("clock")
            if ex.get("role") == "control":
                add(ExperimentSpec(id=_eid(sc.id), scenario_id=sc.id, template="python_call", params=params,
                                   expected=_literal_expectation(call.get("expected")), role="control",
                                   rationale=("an unchanged row of the project's own test table"
                                              if sc.extraction.get("origin") == "test" else
                                              "a call from the same report that did not show the problem")), sc.id)
                continue
            expected = None if disputed else (_literal_expectation(call.get("expected")) or _rel(good))
            symptom = _literal_expectation(call.get("observed")) if call.get("observed") else _rel(bad)
            if symptom is None:
                out.not_executed[sc.id] = "no version where the problem occurs is among the investigated versions"
                continue
            add(ExperimentSpec(id=_eid(sc.id), scenario_id=sc.id, template="python_call", params=params,
                               symptom=symptom, expected=expected,
                               rationale="row added by the PR's tests" if ex.get("origin") == "test" else "reported call"), sc.id)
    _contrasts(scenarios, out, package)
    return out


def _sig(sc: Scenario) -> dict:
    return {k: v for k, v in sc.signature.items() if k != "argv"}


def _call_contrasts(scenarios: list[Scenario], out: Generated) -> None:
    """Calls of the same function whose arguments differ in exactly one position (kind or value class):
    the two existing experiments already form a controlled pair."""
    by_sid = {s.scenario_id: s for s in out.specs if s.template == "python_call" and s.role in ("scenario", "control")}
    pool = [s for s in scenarios if s.id in by_sid and s.signature.get("template") == "python_call"]
    pairs = [(a, b) for i, a in enumerate(pool) for b in pool[i + 1:]]
    def order(p):  # both scenarios first; a scenario with its report's own working example next; then the rest
        controls = sum(by_sid[x.id].role == "control" for x in p)
        same = p[0].id.split("_")[0] == p[1].id.split("_")[0]
        return (controls, 0 if (controls == 1) == same else 1)
    pairs.sort(key=order)
    for a, b in pairs:
        sa, sb = a.signature, b.signature
        if sa["function"] != sb["function"] or sa["kwargs"] != sb["kwargs"] or len(sa["args"]) != len(sb["args"]):
            continue
        diff = [k for k, (x, y) in enumerate(zip(sa["args"], sb["args"], strict=False)) if x != y]
        if len(diff) != 1 or len(out.contrast_pairs) >= MAX_CONTRASTS or \
                sum(1 for c in out.contrast_pairs if c["left"] == a.id) >= 2:
            continue
        k = diff[0]
        out.contrast_pairs.append({"left": a.id, "right": b.id, "field": f"argument {k + 1}", "left_value": sa["args"][k],
                                   "right_value": sb["args"][k], "experiments": [by_sid[a.id].id, by_sid[b.id].id]})


def _contrasts(scenarios: list[Scenario], out: Generated, package: str | None) -> None:
    """Pairs from different reports whose normalised configurations differ in exactly one field."""
    _call_contrasts(scenarios, out)
    runnable = {s.scenario_id for s in out.specs if s.role == "scenario"}
    pool = [s for s in scenarios if s.id in runnable and s.signature.get("template") == "click_option"]
    by_id = {s.id: s for s in out.specs if s.role == "scenario"}
    made = 0
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            if a.id.split("_")[0] == b.id.split("_")[0]:
                continue
            sa, sb = _sig(a), _sig(b)
            diff = [k for k in sa if sa[k] != sb.get(k)]
            if not diff:
                out.same_configuration.append((a.id, b.id))
                continue
            if len(diff) != 1 or diff[0] not in CONTRAST_FIELDS or made >= MAX_CONTRASTS:
                continue
            fld = diff[0]
            base, other = (a, b) if sa[fld] != "omitted" else (b, a)
            if any(c["left"] == base.id and c["field"] == fld for c in out.contrast_pairs):
                continue  # one controlled variation per scenario and field
            spec = by_id[base.id]
            kwargs = dict(spec.params["kwargs"])
            other_kwargs = other.extraction["option"]["kwargs"]
            if fld in other_kwargs:
                kwargs[fld] = other_kwargs[fld]
            else:
                kwargs.pop(fld, None)
            variant = ExperimentSpec(id=_eid(f"{base.id}_vs_{fld}"), scenario_id=base.id, template="click_option",
                                     params={**spec.params, "kwargs": kwargs}, role="contrast", varies=fld,
                                     derived_from=spec.id,
                                     rationale=f"controlled variation: {fld} as in {other.id}, everything else as in {base.id}")
            try:
                validate(variant, package)
            except TemplateError:
                continue
            out.specs.append(variant)
            out.contrast_pairs.append({"left": base.id, "right": other.id, "field": fld, "left_value": _sig(base)[fld],
                                       "right_value": _sig(other)[fld], "experiments": [spec.id, variant.id]})
            made += 1
