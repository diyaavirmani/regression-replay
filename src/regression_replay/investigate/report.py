"""Static maintainer decision report for one investigation (HTML dashboard, Markdown and JSON).

Labels are literal: SIE rows say live, recorded, plan, off or historical; evidence says whether it was
executed by Regression Replay in this investigation or quoted from what people reported. Nothing is posted.

Every recommendation, status and count shown comes from the decision record (decision.json, written by finalize()),
so the page, the Markdown, outcomes.json and the drafts cannot disagree. The stored decision.json is shown only when
it equals the record computed now from the recorded files (the run.json files on disk, plan.json, approvals.json and
outcomes.json) by the same path finalize() uses (``finalize.decide``); otherwise (nothing finalized yet, an
interrupted run, or runs changed or removed since) the record computed now is shown and labelled, never the stored
one, and never by a second set of rules. Incomplete scope, mixed evidence, skipped checks and the remaining checks are
shown in the decision section at the top, never only in a secondary section; a scenario of an issue whose closure is
withheld is never shown as a plain resolution. A synthetic counterfactual (a copy with a ``COUNTERFACTUAL.json``
marker) is labelled as such on every surface.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from ..text import md_code, md_text, safe_url
from . import coverage
from . import decision as decision_mod

ACTION_TONE = {
    "Evidence supports closure for the reported scenario": "ok",
    "Clarify intended behaviour": "warn",
    "Keep open for further investigation": "bad",
    "Review the closure decision": "bad",
    "Request additional reproduction information": "warn",
    "Add a regression test for an uncovered scenario": "info",
    "Review whether a release backport is required": "info",
    "Consider linking related issues": "info",
    "Review a behaviour change introduced by the PR": "bad",
    "No action from this investigation": "muted",
}
STATUS_TONE = {"REPRODUCED": "bad", "EXPECTED": "ok", "OTHER": "warn", "INTERMITTENT": "warn", "INCOMPATIBLE": "muted",
               "INCONCLUSIVE": "muted", "NOT_RUN": "muted"}
DECISION_TONE = {"verified_resolution": "ok", "resolved_before_pr": "ok", "partial_execution": "warn", "not_executed": "muted",
                 "partial_resolution": "bad", "mixed_evidence": "bad", "intermittent": "bad", "insufficient_evidence": "muted",
                 "still_reproducible": "bad", "control_not_preserved": "bad", "needs_clarification": "warn",
                 "not_reproduced": "info", "not_executable": "muted", "insufficient_information": "warn"}
OUTCOME_TONE = {"RESOLVED_FOR_SCENARIO": "ok", "PRESERVED": "ok", "STILL_REPRODUCIBLE": "bad", "REPRODUCED": "bad",
                "NEEDS_CLARIFICATION": "warn", "INTERMITTENT": "warn", "INCONCLUSIVE": "muted", "INCOMPATIBLE": "muted",
                "NOT_REPRODUCED": "info", "NOT_EXECUTED": "muted", "BLOCKED": "bad"}

CSS = """
:root{--bg:#f7f7f4;--panel:#fff;--ink:#1d2125;--muted:#5d6670;--line:#dfe2e5;--accent:#2457c5;
--ok:#1f7a45;--ok-bg:#e5f4ea;--bad:#b3261e;--bad-bg:#fbe9e7;--warn:#8a5a00;--warn-bg:#fdf1d8;--info:#2457c5;--info-bg:#e7eefb;
--muted-bg:#eef0f2;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#15181b;--panel:#1d2125;--ink:#e8eaed;--muted:#9aa3ad;
--line:#30363d;--accent:#8ab4ff;--ok:#7bd69b;--ok-bg:#16301f;--bad:#ff9b92;--bad-bg:#3a1d1a;--warn:#f2c46d;--warn-bg:#352a12;
--info:#8ab4ff;--info-bg:#18253d;--muted-bg:#262b31}}
:root[data-theme="dark"]{--bg:#15181b;--panel:#1d2125;--ink:#e8eaed;--muted:#9aa3ad;--line:#30363d;--accent:#8ab4ff;--ok:#7bd69b;
--ok-bg:#16301f;--bad:#ff9b92;--bad-bg:#3a1d1a;--warn:#f2c46d;--warn-bg:#352a12;--info:#8ab4ff;--info-bg:#18253d;--muted-bg:#262b31}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1120px;margin:0 auto;padding:24px 16px 64px}h1{font-size:1.7rem;margin:.2em 0}h2{font-size:1.2rem;margin:2.2em 0 .6em}
h3{font-size:1rem;margin:1.4em 0 .4em}a{color:var(--accent)}code,.mono{font-family:var(--mono);font-size:.86em}
.sub{color:var(--muted)}.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}.kpi b{display:block;font-size:1.5rem}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:.78rem;font-weight:600;white-space:nowrap}
.ok{background:var(--ok-bg);color:var(--ok)}.bad{background:var(--bad-bg);color:var(--bad)}.warn{background:var(--warn-bg);color:var(--warn)}
.info{background:var(--info-bg);color:var(--info)}.muted{background:var(--muted-bg);color:var(--muted)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.88rem}th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:600}td.c{text-align:center}ul{margin:.3em 0 .3em 1.2em;padding:0}
.draft{white-space:pre-wrap;font-family:var(--mono);font-size:.82rem;background:var(--muted-bg);padding:10px;border-radius:8px}
.top{display:flex;justify-content:space-between;gap:12px;align-items:flex-start;flex-wrap:wrap}
button{font:inherit;background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:4px 10px;cursor:pointer}
details summary{cursor:pointer;color:var(--accent)}.note{border-left:3px solid var(--warn);padding-left:10px}
@media (max-width:640px){.matrix td,.matrix th{padding:4px 5px;font-size:.78rem}h1{font-size:1.35rem}}
"""
THEME_JS = """<script>(function(){var k='rr-theme',r=document.documentElement;try{var s=localStorage.getItem(k);if(s)r.dataset.theme=s}catch(e){}
document.addEventListener('DOMContentLoaded',function(){var b=document.getElementById('theme');if(!b)return;b.onclick=function(){
var d=r.dataset.theme==='dark'||(!r.dataset.theme&&matchMedia('(prefers-color-scheme: dark)').matches);r.dataset.theme=d?'light':'dark';
try{localStorage.setItem(k,r.dataset.theme)}catch(e){}}})})();</script>"""


def e(x) -> str:
    return html.escape(str(x), quote=True)


def link(url, text: str) -> str:
    """An https link, or the escaped text alone when the URL is not a plain https URL (never javascript: or data:)."""
    safe = safe_url(url)
    return f"<a href='{e(safe)}'>{text}</a>" if safe else text


def tag(text: str, tone: str) -> str:
    return f'<span class="tag {tone}">{e(text)}</span>'


def load_decision(inv_dir: Path, rec: dict, res: dict, runs: list[dict], plan: dict, led: dict) -> tuple[dict, list[dict]]:
    """decision.json and the recommendations finalize() wrote with it, when the stored record is exactly the one the
    recorded files give now. Otherwise both are computed from the recorded files by ``finalize.decide`` and the record
    is marked ``computed_at_render`` with the reason: a stored closure is never shown for runs that changed or are gone."""
    recs = res.get("recommendations") or []
    fresh, fresh_recs = _decide_now(inv_dir, rec, res, runs, plan, led)
    path = inv_dir / "decision.json"
    why = "no decision.json was stored"
    if path.exists():
        try:
            dec = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            dec = None
        if not isinstance(dec, dict) or dec.get("schema") != decision_mod.SCHEMA:
            why = "the stored decision.json is unreadable"
        elif not _agrees(dec, recs):
            why = "the stored decision.json does not match outcomes.json"
        elif dec != json.loads(decision_mod.dumps(fresh)):
            why = "the stored decision.json does not match the recorded runs, plan, approvals and outcomes"
        else:
            return dec, recs
    return {**fresh, "computed_at_render": True, "computed_because": why}, fresh_recs


def _decide_now(inv_dir: Path, rec: dict, res: dict, runs: list[dict], plan: dict, led: dict) -> tuple[dict, list[dict]]:
    from .finalize import decide
    from .models import BackportFinding, Contrast, ScenarioOutcome
    outcomes = [ScenarioOutcome.model_validate(o) for o in res.get("outcomes") or []] or (
        [ScenarioOutcome(scenario_id=x["scenario_id"], experiment_id=x["id"], outcome="NOT_EXECUTED",
                         reasons=["the experiment was not executed"]) for x in rec.get("experiments", []) if x.get("role") != "contrast"]
        + [ScenarioOutcome(scenario_id=sid, experiment_id=None, outcome="NOT_EXECUTED", reasons=[why])
           for sid, why in (rec.get("not_executed") or {}).items()])
    d = decide(rec, outcomes, [BackportFinding.model_validate(b) for b in res.get("backport") or []],
               [Contrast.model_validate(c) for c in res.get("contrasts") or []], plan, runs, led,
               decision_mod.synthetic_marker(inv_dir))
    for r in d["recommendations"]:
        main = next((x for x in d["recommendations"] if x["issue"] == r["issue"]), None) if r["issue"] is not None else None
        r["draft_response"] = d["replies"][r["issue"]]["text"] if r is main and r["issue"] in d["replies"] else ""
    return d["decision"], d["recommendations"]


def _agrees(dec: dict, recs: list[dict]) -> bool:
    """Whether every issue's main recommendation is the decision record's action (finalize writes them together)."""
    main: dict = {}
    for r in recs:
        if r.get("issue") is not None:
            main.setdefault(r["issue"], r.get("action"))
    return main == {i["number"]: i["action"] for i in dec.get("issues", [])}


def render(inv_dir: Path) -> tuple[str, str]:
    rec = json.loads((inv_dir / "investigation.json").read_text(encoding="utf-8"))
    res = {"executed": False, "runs": 0, "outcomes": [], "contrasts": [], "backport": [], "recommendations": []}
    if (inv_dir / "outcomes.json").exists():
        try:
            res = json.loads((inv_dir / "outcomes.json").read_text(encoding="utf-8"))
        except ValueError:
            pass
    approvals = json.loads((inv_dir / "approvals.json").read_text(encoding="utf-8")) if (inv_dir / "approvals.json").exists() else []
    pr, sie = rec["pr"], rec["sie"]
    outcomes = res["outcomes"]
    by_scen: dict[str, list] = {}
    for o in outcomes:
        by_scen.setdefault(o["scenario_id"], []).append(o)
    specs = {x["id"]: x for x in rec["experiments"]}
    counts: dict[str, int] = {}
    for o in outcomes:
        if o["experiment_id"] is None or specs[o["experiment_id"]]["role"] == "scenario":
            counts[o["outcome"]] = counts.get(o["outcome"], 0) + 1
    title = f"Can we close this issue? {rec['repository']} #{pr['number']}"
    h = [f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
         f"<title>Investigation {e(rec['repository'])} #{pr['number']}</title><style>{CSS}</style>{THEME_JS}</head><body><main>"]
    h.append(f"<div class=top><div><div class=sub>Regression Replay V2 investigation</div><h1>{e(title)}</h1>"
             f"<div class=sub>PR {link(rec['pr_url'], '#' + e(pr['number']))} {e(pr['title'])}<br>merged {e(pr['merged_at'])} "
             f"as <code>{e((pr['merge_sha'] or '')[:12])}</code> · perspective <b>{e(rec['perspective'])}</b>"
             + (f" (cutoff {e(rec['cutoff'])})" if rec.get("cutoff") else "") + f" · generated {e(rec['created_at'])}</div></div>"
             "<button id=theme type=button>Theme</button></div>")
    runs, folders = decision_mod.read_runs(inv_dir)  # the same strict reading as finalize, regenerate and the dashboard
    plan = json.loads((inv_dir / "plan.json").read_text(encoding="utf-8")) if (inv_dir / "plan.json").exists() else {}
    led = decision_mod.ledger(rec, plan, runs, approvals, folders=folders)
    dec, recs = load_decision(inv_dir, rec, res, runs, plan, led)
    res = {**res, "recommendations": recs}
    cov = coverage.summarise(rec, res, recs, runs, plan, ledger=led)
    cc = cov["counts"]
    status = dec["execution"]["status"]
    if dec.get("synthetic"):
        syn = dec["synthetic"]
        h.append(f"<div class='panel note'><b>Synthetic counterfactual: {e(syn.get('label', ''))}.</b> {e(syn.get('description', ''))}. "
                 f"Computed from a modified copy of {e(syn.get('derived_from', 'recorded evidence'))} for testing; not a recorded "
                 "result.</div>")
    h.append("<div class='panel note'>" + (
        f"Executed by Regression Replay in this investigation: <b>{cc['container_runs']}</b> isolated container runs on "
        f"<b>{cc['versions']}</b> exact commits (network disabled). Reported values are quoted separately and labelled."
        if status == "complete" else
        f"<b>Partially executed.</b> {cc['valid_container_runs']} of {cc['expected_container_runs']} planned container runs "
        f"produced valid results, and {dec['execution']['settled_observations']} of {dec['execution']['planned_observations']} "
        "planned observations have a valid result; outcomes for anything that did not run are marked as not executed, "
        "never as a result."
        if status == "partial" else
        f"<b>No accepted run.</b> {len(runs)} recorded run(s) did not pass the evidence checks (see the decision "
        "section); no outcome below is accepted evidence."
        if runs else "<b>Not executed.</b> This page shows discovery, extraction and the plan; "
        "no outcome below is a measurement.") + " Recommendations are advisory; drafts are never posted.</div>")
    h.append("<h2>Executive summary</h2><div class=kpis>")
    h.append(f"<div class='panel kpi'><b>{cc['discovered']}</b>related issues discovered</div>")
    h.append(f"<div class='panel kpi'><b>{cc['selected']}</b>selected for investigation</div>")
    h.append(f"<div class='panel kpi'><b>{cc['with_valid_evidence']} of {cc['selected']}</b>selected issues with executed "
             f"evidence ({cc['complete_coverage']} complete, {cc['partial_coverage']} partial)</div>")
    h.append(f"<div class='panel kpi'><b>{len(rec['scenarios'])}</b>scenarios extracted</div>")
    h.append(f"<div class='panel kpi'><b>{len(rec['experiments'])}</b>experiments</div>")
    sm = sie["summary"]
    failed = sm.get("by_status", {}).get("error", 0)
    h.append(f"<div class='panel kpi'><b>{sm['calls']}</b>SIE calls ({sm.get('live_requests', 0)} live, "
             f"{sm.get('recorded_reused', 0)} replayed from recordings"
             + (f", {failed} failed and fell back" if failed else "") + f"; mode {e(sm['mode'])})</div></div>")
    if counts:
        h.append("<p>" + " ".join(tag(f"{k} {v}", OUTCOME_TONE.get(k, "muted")) for k, v in sorted(counts.items())) + "</p>")
    h.append(_decision_html(rec, dec))
    h.append("<h2>Recommendations</h2><div class=scroll><table><tr><th>Issue</th><th>Recommendation</th><th>Why</th></tr>")
    for r in res["recommendations"]:
        who = link(f"https://github.com/{rec['repository']}/issues/{r['issue']}", f"#{e(r['issue'])}") if r["issue"] else "all"
        h.append(f"<tr><td>{who}</td><td>{tag(r['action'], ACTION_TONE.get(r['action'], 'muted'))}</td>"
                 f"<td><ul>{''.join(f'<li>{e(x)}</li>' for x in r['reasons'][:4])}</ul></td></tr>")
    h.append("</table></div>")
    # issue findings
    h.append("<h2>Issue findings</h2>")
    related = {r["number"]: r for r in rec["related"]}
    vlabels = [v["label"] for v in rec["versions"]]
    vfix = {v["label"]: v["contains_fix"] for v in rec["versions"]}
    withheld = {i["number"]: i for i in dec["issues"] if i["closure"] == "withheld"}
    for n in rec["selected"]:
        r = related.get(n, {})
        ic = next((i for i in cov["issues"] if i["number"] == n), None)
        h.append(f"<div class=panel><h3>{link(r.get('url'), '#' + e(n))} {e(r.get('title', ''))}</h3>"
                 + (f"<p>{tag('coverage: ' + ic['coverage'], {'complete': 'ok', 'partial': 'warn'}.get(ic['coverage'], 'muted'))}"
                    f" {ic['counts']['valid_experiments']} of {ic['counts']['planned_experiments']} planned experiments with valid "
                    f"evidence; {len(ic['scenarios']['not_executed'])} scenario(s) not executable</p>" if ic else "")
                 + f"<div class=sub>recorded status {e(r.get('state', ''))} · opened {e(r.get('created_at', '')[:10])} by {e(r.get('author', ''))} · "
                 f"reproduction information: {e(r.get('reproduction_info', ''))}"
                 + (" · reported after the merge" if r.get("after_merge") else "") + "</div>"
                 f"<p>{e(r.get('reported_symptom', ''))}</p><div class=sub>Why related: {e('; '.join(r.get('relationships', [])))}</div>")
        for sc in [s for s in rec["scenarios"] if s["id"].startswith(f"i{n}_")]:
            h.append(_scenario_html(sc, by_scen.get(sc["id"], []), specs, vlabels, vfix, withheld.get(n)))
        h.append("</div>")
    pr_scen = [s for s in rec["scenarios"] if s["id"].startswith("pr")]
    if pr_scen:
        h.append("<h2>Scenarios from the PR's own tests</h2><div class=panel>")
        for sc in pr_scen:
            h.append(_scenario_html(sc, by_scen.get(sc["id"], []), specs, vlabels, vfix))
        h.append("</div>")
    if res["contrasts"] or rec.get("same_configuration"):
        h.append("<h2>Distinguishing similar reports</h2><div class=panel>")
        for c in res["contrasts"]:
            tone = "info" if c["behaviour_changed"] else "muted"
            h.append(f"<p>{tag('controlled pair', tone)} <b>{e(c['left'])}</b> vs <b>{e(c['right'])}</b> differ only in "
                     f"<code>{e(c['field'])}</code> ({e(c['left_value'])} vs {e(c['right_value'])}). {e(c['finding'])}</p>")
        for a, b in rec.get("same_configuration", []):
            h.append(f"<p>{tag('same configuration', 'info')} {e(a)} and {e(b)} normalise to the same configuration.</p>")
        h.append("</div>")
    if res["backport"]:
        h.append("<h2>Release and backport findings</h2><div class='panel scroll'><table><tr><th>Release</th><th>Contains fix</th>"
                 "<th>Execution evidence</th><th>Recommendation</th><th>Notes</th></tr>")
        for b in res["backport"]:
            h.append(f"<tr><td>{e(b['version'])}<br><code>{e(b['sha'][:10])}</code></td><td>{'yes' if b['contains_fix'] else 'no'}</td>"
                     f"<td>{e(b['symptom'])}</td><td>{tag(b['recommendation'], 'info')}</td><td>{e('; '.join(b['reasons']))}</td></tr>")
        h.append("</table><p class=sub>Ancestry is read from Git; support status is unknown unless a documented policy is supplied. "
                 "The maintainer decides; nothing changes a branch.</p></div>")
    drafts = [r for r in res["recommendations"] if r.get("draft_response")]
    if drafts:
        h.append("<h2>Draft responses (not posted)</h2>")
        for r in drafts:
            h.append(f"<details class=panel><summary>#{r['issue']}: {e(r['action'])}</summary><div class=draft>{e(r['draft_response'])}</div></details>")
    h.append(_sie_html(rec))
    h.append(_discovery_html(rec))
    h.append("<h2>Plan, approvals and reproducibility</h2><div class=panel>")
    if rec.get("plan"):
        h.append(f"<p>Approval scope digest <code>{e(rec['plan']['scope_digest'])}</code>; at most {rec['plan']['executions_max']} executions.</p>")
    for a in approvals:
        h.append(f"<p>{tag('approved', 'ok')} by {e(a['approved_by'])} via {e(a['channel'])} at {e(a['approved_at'])} "
                 f"(<code>{e(a['scope_digest'][:16])}</code>)</p>")
    h.append("<div class=scroll><table class=matrix><tr><th>Version</th><th>Commit</th><th>Kind</th><th>Contains the fix</th></tr>"
             + "".join(f"<tr><td>{e(v['label'])}</td><td><code>{e(v['sha'][:12])}</code></td><td>{e(v['kind'])}</td>"
                       f"<td>{'yes' if v['contains_fix'] else 'no'}</td></tr>" for v in rec["versions"]) + "</table></div>")
    h.append(f"<p class=sub>GitHub reads: {rec['github_requests']} (read-only allow-list; {rec['github_from_snapshot']} served from "
             "saved snapshots). Untrusted text was parsed, never executed.</p></div>")
    h.append("</main></body></html>")
    return "".join(h), _markdown(rec, res, dec, len(runs))


def _repeat_gaps(ev: dict) -> str:
    rows = [f"{label} {c['valid']} of {c['planned']}" for label, c in ev["repeats_by_version"].items() if c["valid"] != c["planned"]]
    return "; ".join(rows)


def _decision_html(rec: dict, dec: dict) -> str:
    """The decision section: scope status, then one row per issue with its status, suggested action, evidence and
    everything a reviewer must see (contradictions, missing checks, review reasons) in the same row."""
    scope = dec["scope_status"]
    head = ({"complete": tag("scope complete", "ok"), "not_planned": tag("nothing planned", "muted")}.get(scope) or
            tag(f"scope incomplete: {len(dec['incomplete_issues'])} issue(s) with incomplete required evidence", "warn"))
    c = dec["counts"]
    parts = [f"<h2>Decision</h2><div class=panel><p>{head} {c['closure_supported']} of {c['selected']} selected issues have "
             f"closure supported for the tested scenario; {c['closure_withheld']} withheld; {c['review_required']} need review. "
             f"Attribution: {c['attribution']['fixed_by_pr']} fixed across the PR's parent and merge commit, "
             f"{c['attribution']['already_working_before_pr']} already working before the PR, "
             f"{c['attribution']['unknown']} unknown.</p>"]
    skipped = decision_mod.skipped_line(dec.get("checks_skipped") or [], bool(dec["plan"]["experiments"]))
    if skipped:
        parts.append(f"<p>{tag('checks skipped', 'warn')} {e(skipped)}</p>")
    if dec.get("computed_at_render"):
        parts.append(f"<p class=sub>Computed from the recorded files while rendering: "
                     f"{e(dec.get('computed_because', 'no decision.json was stored'))}. Run "
                     "<code>rr investigation-report --repo</code> to recompute and store it.</p>")
    parts.append("<div class=scroll><table><tr><th>Issue</th><th>Status</th><th>Suggested action</th><th>Evidence</th>"
                 "<th>Review</th></tr>")
    for i in dec["issues"]:
        ev = i["evidence"]
        evid = (f"{ev['settled_observations']} of {ev['planned_observations']} planned observations valid"
                + (f"<br><span class=sub>{e(_repeat_gaps(ev))}</span>" if _repeat_gaps(ev) else "")) if ev["planned"] else "nothing planned"
        notes = [f"<li><b>Mixed evidence:</b> {link(x['source_url'], e(x['scenario_id']))} ({e(x['origin'])}) is "
                 f"{tag(x['state'], OUTCOME_TONE.get(x['state'], 'muted'))} {e(x['detail'][:160])}</li>" for x in i["contradictions"]]
        notes += [f"<li>Missing: {e(x)}</li>" for x in i["remaining_checks"][:4]]
        notes += [f"<li>{e(x)}</li>" for x in i["review_reasons"][:3]]
        merge = i["attribution"].get("merge")
        if merge not in (None, "not_applicable"):
            notes.append(f"<li>Attribution: <code>{e(merge)}</code> ({e(i['attribution'].get('basis', ''))})</li>")
        if i.get("dispute", {}).get("disputed"):
            notes.append(f"<li><b>Disputed design choice:</b> {e(i['dispute']['note'])}</li>")
        if i["uncovered_scenarios"]:
            notes.append(f"<li>{len(i['uncovered_scenarios'])} scenario(s) not executable: "
                         + e(", ".join(u["scenario_id"] for u in i["uncovered_scenarios"][:6])) + "</li>")
        parts.append(f"<tr><td>{link(i.get('url'), '#' + e(i['number']))}</td>"
                     f"<td>{tag(i['status_label'], DECISION_TONE.get(i['status'], 'muted'))}<div class='sub mono'>{e(i['status'])}</div></td>"
                     f"<td>{tag(i['action'], ACTION_TONE.get(i['action'], 'muted'))}</td><td>{evid}</td>"
                     f"<td><ul>{''.join(notes)}</ul></td></tr>")
    parts.append("</table></div><p class=sub>Suggestions for review: maintainers own every disposition.</p></div>")
    return "".join(parts)


def _withheld_note(issue: dict | None, outcome: str) -> str:
    """The qualifier for an outcome that reads as a resolution while its issue's closure is withheld, or ''."""
    if issue is None or OUTCOME_TONE.get(outcome) != "ok":
        return ""
    return f"closure withheld for #{issue['number']}: {issue['status_label']}"


def _scenario_html(sc: dict, outs: list, specs: dict, vlabels: list, vfix: dict, withheld: dict | None = None) -> str:
    """One scenario with its outcomes. ``withheld`` is the decision record's entry for the scenario's issue when its
    closure is withheld: a resolution then gets a neutral tone and says so, never the green badge of a decision."""
    ex = sc["extraction"]
    cfg = ex.get("option") or ex.get("call") or {}
    code = cfg.get("code", "")
    parts = [f"<h3>{e(sc['id'])} <span class=sub>{e(ex.get('origin', ''))}{' · control' if ex.get('role') == 'control' else ''}</span></h3>"]
    if code:
        parts.append(f"<div class=draft>{e(code)}</div>")
    facts = []
    for f in sc["reported_versions"][:4] + sc["observed"][:3] + sc["expected"][:3]:
        facts.append(f"<li>{e(f['field'])}: <code>{e(json.dumps(f['value'], default=str))[:120]}</code> {tag(f['basis'], 'muted')}</li>")
    if facts:
        parts.append("<ul>" + "".join(facts) + "</ul>")
    for o in outs:
        spec = specs.get(o["experiment_id"]) if o["experiment_id"] else None
        role = spec["role"] if spec else "scenario"
        qualifier = _withheld_note(withheld, o["outcome"])
        tone = "muted" if qualifier else OUTCOME_TONE.get(o["outcome"], "muted")
        parts.append(f"<p>{tag(o['outcome'], tone)} <code>{e(o['experiment_id'] or sc['id'])}</code> "
                     + (f"{tag(qualifier, 'warn')} " if qualifier else "")
                     + f"<span class=sub>{e(role)}{' · ' + e(spec['rationale']) if spec else ''}</span><br>{e('; '.join(o['reasons'][:3]))}</p>")
        if o["versions"]:
            row = "".join(f"<th>{e(v)}{'*' if vfix.get(v) else ''}</th>" for v in vlabels)
            cells = []
            for v in vlabels:
                vr = next((x for x in o["versions"] if x["version"] == v), None)
                if vr is None:
                    cells.append("<td class=c>-</td>")
                else:
                    seen = vr["observed"][0] if vr["observed"] else ""
                    cells.append(f"<td class=c title='{e(seen)}'>{tag(vr['status'], STATUS_TONE.get(vr['status'], 'muted'))}"
                                 f"<div class='sub mono'>{e(seen[:40])}</div><div class=sub>{vr['executions']} run(s)</div></td>")
            parts.append(f"<div class=scroll><table class=matrix><tr>{row}</tr><tr>{''.join(cells)}</tr></table></div>"
                         "<div class=sub>* contains the fix</div>")
        for c in o.get("claim_checks", []):
            tone = {"confirmed": "ok", "differs": "warn"}.get(c["verdict"], "muted")
            parts.append(f"<div class=sub>Reporter said {e(c['version'])}: {e(c['stated'])}; measured {e(', '.join(c['measured']) or 'nothing')} "
                         f"{tag(c['verdict'], tone)}</div>")
    if sc["questions"]:
        parts.append("<div class=sub>Questions: " + e(" ".join(dict.fromkeys(sc["questions"]))) + "</div>")
    if sc["uncertainty"]:
        parts.append("<div class=sub>Uncertainty: " + e(" ".join(dict.fromkeys(sc["uncertainty"]))[:600]) + "</div>")
    return "".join(parts)


def _sie_html(rec: dict) -> str:
    s = rec["sie"]["summary"]
    rows = []
    for c in rec["sie"]["calls"]:
        mode_tone = {"live": "ok", "recorded": "info", "historical": "info"}.get(c["mode"], "muted")
        st_tone = "ok" if c["status"] == "ok" else "warn" if c["status"] in ("planned", "skipped") else "bad"
        tokens = c["input_tokens"] if c["input_tokens"] is not None else f"~{c['estimated_tokens']} (est.)"
        credits = c["credits"] if c["credits"] is not None else f"~{c['estimated_credits']} (est.)"
        rows.append(f"<tr><td>{e(c['call_id'])}</td><td>{tag(c['mode'], mode_tone)}</td><td>{tag(c['status'], st_tone)}</td>"
                    f"<td>{e(c['stage'])}</td><td><code>{e(c['model'])}</code></td><td>{c['input_items']} / {c['output_items']}</td>"
                    f"<td>{e(tokens)}</td><td>{e(credits)}</td><td>{e(c['latency_ms'] or '')}</td><td><code>{e((c['request_id'] or '')[:14])}</code></td>"
                    f"<td>{e(c['influence'] or c['error'] or c['purpose'])}</td></tr>")
    return ("<h2>SIE activity trace</h2><div class=panel><p>Mode <b>" + e(s["mode"]) + f"</b>: {s['live_requests']} live request(s), "
            f"{s['recorded_reused']} recorded response(s) reused, {s['calls']} call(s) in total. Live means sent during this run; recorded "
            "means replayed from a saved response to the identical request; plan and off mean nothing was sent. Credits are SIE's own "
            "figures when reported, otherwise catalog estimates marked est.</p><div class=scroll><table><tr><th>Call</th><th>Mode</th>"
            "<th>Status</th><th>Stage</th><th>Model</th><th>Items in/out</th><th>Tokens</th><th>Credits</th><th>ms</th><th>Request</th>"
            "<th>Effect on the investigation</th></tr>" + "".join(rows) + "</table></div></div>")


def _discovery_html(rec: dict) -> str:
    d = rec["discovery"]
    cands = sorted(d["candidates"], key=lambda c: (c.get("rerank_rank", 999), c.get("bm25_rank", 999)))[:25]
    related = {r["number"] for r in rec["related"]}
    rows = "".join(f"<tr><td>#{c['number']}</td><td>{e(c['title'][:80])}</td><td>{c.get('bm25_rank', '')}</td><td>{c.get('dense_rank', '')}</td>"
                   f"<td>{c.get('rerank', '')}</td><td>{'yes' if c['number'] in related else ''}</td><td>{e(', '.join(dict.fromkeys(c['sources']))[:60])}</td></tr>"
                   for c in cands)
    return (f"<h2>Related-issue discovery</h2><div class=panel><p>Strategy <b>{e(d['strategy'])}</b>; {len(d['candidates'])} candidates "
            f"from {len(d['queries'])} read-only queries; {len(d['excluded_after_cutoff'])} excluded as created after the cutoff.</p>"
            + "".join(f"<div class='sub mono'>{e(q)}</div>" for q in d["queries"])
            + "<div class=scroll><table><tr><th>Issue</th><th>Title</th><th>BM25</th><th>Dense</th><th>Rerank</th><th>Related</th><th>Found by</th></tr>"
            + rows + "</table></div></div>")


def _markdown(rec: dict, res: dict, dec: dict | None = None, recorded_runs: int | None = None) -> str:
    """Untrusted text (titles, reasons, model output) is escaped so it renders as text, never as links or HTML.
    ``recorded_runs`` is the number of run.json files on disk now (outcomes.json may predate them)."""
    pr = rec["pr"]
    url = safe_url(rec["pr_url"])
    runs = res["runs"] if recorded_runs is None else recorded_runs
    lines = [f"# Can we close this issue? {md_text(rec['repository'])} #{pr['number']}", "",
             f"PR: {url or md_code(rec['pr_url'])} ({md_text(pr['title'])})",
             f"Perspective: {md_text(rec['perspective'])}. Executed: "
             f"{'yes, ' + str(runs) + ' runs' if runs else 'no'}.", ""]
    if dec is not None:
        lines += _decision_markdown(dec)
    lines += ["## Recommendations", ""]
    for r in res["recommendations"]:
        lines.append(f"- {'#' + str(r['issue']) if r['issue'] else 'all'}: **{md_text(r['action'])}**. "
                     + "; ".join(md_text(x, 300) for x in r["reasons"][:3]))
    lines += ["", "## Outcomes", ""]
    withheld = {i["number"]: i for i in (dec or {}).get("issues", []) if i["closure"] == "withheld"}
    for o in res["outcomes"]:
        m = re.match(r"i(\d+)_", o["scenario_id"])
        qualifier = _withheld_note(withheld.get(int(m.group(1))) if m else None, o["outcome"])
        lines.append(f"- {md_text(o['scenario_id'])} {md_code(o['experiment_id'])}: {md_text(o['outcome'])}"
                     + (f" ({md_text(qualifier)})" if qualifier else "") + ". "
                     + "; ".join(md_text(x, 300) for x in o["reasons"][:2]))
    lines += ["", "## SIE", "", md_code(json.dumps(rec["sie"]["summary"]))]
    return "\n".join(lines) + "\n"


def _decision_markdown(dec: dict) -> list[str]:
    ex, c = dec["execution"], dec["counts"]
    out = ["## Decision", ""]
    if dec.get("synthetic"):
        syn = dec["synthetic"]
        out += [f"**Synthetic counterfactual: {md_text(syn.get('label', ''))}.** {md_text(syn.get('description', ''))}. "
                f"Computed from a modified copy of {md_text(syn.get('derived_from', 'recorded evidence'))}; not a recorded result.", ""]
    out.append(f"Scope: `{dec['scope_status']}`; execution `{ex['status']}` ({ex['settled_observations']} of "
               f"{ex['planned_observations']} planned observations valid, {ex['accepted_runs']} accepted of "
               f"{ex['recorded_runs']} recorded runs, {len(ex['rejected_runs'])} rejected, {len(ex['duplicate_runs'])} duplicate)."
               + (" Incomplete required evidence for " + ", ".join(f"#{n}" for n in dec["incomplete_issues"]) + "."
                  if dec["incomplete_issues"] else ""))
    out.append(f"Closure supported for {c['closure_supported']} of {c['selected']} selected issues; {c['closure_withheld']} "
               f"withheld; {c['review_required']} need review. Suggestions only: maintainers own every disposition.")
    skipped = decision_mod.skipped_line(dec.get("checks_skipped") or [], bool(dec["plan"]["experiments"]))
    if skipped:
        out.append(md_text(skipped, 2000))
    if dec.get("computed_at_render"):
        out.append("Computed from the recorded files while rendering: "
                   f"{md_text(dec.get('computed_because', 'no decision.json was stored'))}.")
    out.append("")
    for i in dec["issues"]:
        ev = i["evidence"]
        evid = (f"{ev['settled_observations']} of {ev['planned_observations']} planned observations valid"
                + (f" ({_repeat_gaps(ev)})" if _repeat_gaps(ev) else "")) if ev["planned"] else "nothing planned"
        out.append(f"- #{i['number']}: `{i['status']}` ({md_text(i['status_label'])}). Suggested action: "
                   f"**{md_text(i['action'])}**. Evidence: {md_text(evid)}.")
        for x in i["contradictions"]:
            out.append(f"  - Mixed evidence: {md_code(x['scenario_id'])} ({md_text(x['origin'])}, "
                       f"{safe_url(x['source_url']) or md_code(x['source_url'])}) is `{x['state']}`. {md_text(x['detail'], 200)}")
        for x in i["remaining_checks"][:4]:
            out.append(f"  - Missing: {md_text(x, 200)}")
        merge = i["attribution"].get("merge")
        if merge not in (None, "not_applicable"):
            out.append(f"  - Attribution: `{merge}` ({md_text(i['attribution'].get('basis', ''), 240)})")
        if i.get("dispute", {}).get("disputed"):
            out.append(f"  - Disputed design choice: {md_text(i['dispute']['note'])}")
    return out + [""]


def write(inv_dir: Path) -> Path:
    page, md = render(inv_dir)
    (inv_dir / "report.html").write_text(page, encoding="utf-8", newline="\n")
    (inv_dir / "report.md").write_text(md, encoding="utf-8", newline="\n")
    return inv_dir / "report.html"
