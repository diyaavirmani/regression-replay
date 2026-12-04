"""Offline evidence reports (JSON, Markdown, HTML) rendered from stored run records only.

The report never decides anything. It re-runs the deterministic verifier over the stored side
records and shows a warning if that disagrees with the stored verdict.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from .models import Candidate, Claim, SideRun
from .verify import decide

SYMBOL = {"passed": "✓ PASSED", "failed": "✗ FAILED", "invalid": "! INVALID"}
VERDICT_TEXT = {
    "VERIFIED": "The same test fails on the baseline for the claimed reason and passes on the candidate.",
    "NOT_DEMONSTRATED": "The test passes on both revisions, so it cannot show that the fix changed anything.",
    "STILL_FAILING": "The candidate still shows the reported symptom.",
    "POSSIBLE_REGRESSION": "The baseline passes and the candidate shows the symptom.",
    "UNVERIFIED": "The evidence is missing, inconsistent or environmental; no claim is supported.",
    "BLOCKED": "The requested operation is outside the permitted scope; nothing ran.",
}


def _literals(text: str) -> list[str]:
    found = re.findall(r'"([^"]{1,40})"|\'([^\']{1,40})\'', text)
    values = [a or b for a, b in found]
    values += re.findall(r"(?<![\w.])\d+\.\d+|(?<![\w.])\d{3,}(?![\w])", text)
    values += re.findall(r"\$[a-zA-Z]+", text)
    return [v for v in dict.fromkeys(values) if v.strip()]


def claim_coverage(claim: dict, candidate: dict | None) -> dict:
    """Does the selected test use the reported input values? Deterministic, text-only check."""
    trigger = claim.get("triggering_input") or ""
    literals = _literals(trigger)
    if not literals or candidate is None:
        return {"status": "not assessed", "detail": "the claim names no literal input values to compare"}
    text = Candidate.model_validate(candidate).rank_text(limit=10000) + " " + (candidate.get("parameter") or "")
    present = [v for v in literals if re.search(r"(?<![\w.\-$])" + re.escape(v) + r"(?![\w.])", text)]
    if present and len(present) == len(literals):
        return {"status": "reported input", "detail": "the test uses the reported values: " + ", ".join(present)}
    if present:
        return {"status": "partly", "detail": f"the test uses {', '.join(present)} but not {', '.join(v for v in literals if v not in present)}"}
    return {"status": "related input", "detail": "the test does not use the reported values (" + ", ".join(literals) +
            "); a pass/fail proves a related input, not the reported one"}


def load_run(run_dir: Path) -> dict:
    plan = json.loads((run_dir / "plan.json").read_text()) if (run_dir / "plan.json").exists() else None
    pool = json.loads((run_dir / "pool.json").read_text()) if (run_dir / "pool.json").exists() else {"candidates": []}
    events = [json.loads(x) for x in (run_dir / "events.jsonl").read_text().splitlines()] if (run_dir / "events.jsonl").exists() else []
    audit = [json.loads(x) for x in (run_dir / "audit.jsonl").read_text().splitlines()] if (run_dir / "audit.jsonl").exists() else []
    approvals = json.loads((run_dir / "approvals.json").read_text()) if (run_dir / "approvals.json").exists() else []
    attempts = [json.loads(p.read_text()) for p in sorted(run_dir.glob("attempt-*/attempt.json"))]
    blocked = json.loads((run_dir / "blocked.json").read_text()) if (run_dir / "blocked.json").exists() else None
    return {"plan": plan, "pool": pool, "events": events, "audit": audit, "approvals": approvals,
            "attempts": attempts, "blocked": blocked, "run_id": run_dir.name}


def summarise(run_dir: Path) -> dict:
    data = load_run(run_dir)
    plan = data["plan"]
    by_id = {c["id"]: c for c in data["pool"].get("candidates", [])}
    state = data["events"][-1]["state"] if data["events"] else "RECEIVED"
    attempts = []
    for record in data["attempts"]:
        runs = [SideRun.model_validate(r) for r in record["runs"]]
        recheck = decide(Claim.model_validate(plan["claim"]), runs)
        stored = record["decision"]
        candidate = by_id.get(record["attempt"]["candidate_id"])
        attempts.append({
            "attempt": record["attempt"], "decision": stored, "consistent": recheck.verdict == stored["verdict"],
            "coverage": claim_coverage(plan["claim"], candidate),
            "runs": [{"side": r.side, "repeat": r.repeat, "status": r.status, "revision": r.revision,
                      "exit_code": r.exit_code, "duration_s": r.duration_s, "test_file_sha256": r.test_file_sha256,
                      "started_at": r.started_at, "problems": r.problems, "failure_match": r.failure_match,
                      "failure_match_reason": r.failure_match_reason, "imported_module": r.imported_module,
                      "outcome": r.outcomes[0].model_dump() if r.outcomes else None,
                      "artifacts": str(Path(r.artifacts).relative_to(run_dir)) if r.artifacts and Path(r.artifacts).is_absolute()
                      and run_dir in Path(r.artifacts).parents else r.artifacts,
                      "xml_files": r.xml_files} for r in runs]})
    final = attempts[-1]["decision"]["verdict"] if attempts else (state if state in VERDICT_TEXT else None)
    return {"run_id": data["run_id"], "state": state, "final_verdict": final, "plan": plan, "attempts": attempts,
            "approvals": data["approvals"], "events": data["events"], "audit": data["audit"],
            "blocked": data["blocked"], "pool_size": len(data["pool"].get("candidates", [])),
            "candidates": by_id}


def _rankings_table(plan: dict, candidates: dict, limit: int = 5) -> list[dict]:
    rows = []
    for r in plan.get("rankings", []):
        rows.append({"strategy": r["strategy"], "model": r["model"], "latency_ms": r["latency_ms"],
                     "excluded": r.get("excluded", []), "usage": r.get("usage", {}),
                     "top": [{"rank": e["rank"] + 1, "id": e["candidate_id"], "score": e["score"],
                              "change": candidates.get(e["candidate_id"], {}).get("change")} for e in r["entries"][:limit]]})
    return rows


def write_reports(run, index: bool = True) -> dict[str, str]:
    run_dir = Path(run.dir) if hasattr(run, "dir") else Path(run)
    summary = summarise(run_dir)
    summary_out = {k: v for k, v in summary.items() if k != "candidates"}
    summary_out["rankings"] = _rankings_table(summary["plan"], summary["candidates"]) if summary["plan"] else []
    (run_dir / "report.json").write_text(json.dumps(summary_out, indent=2, default=str))
    (run_dir / "report.md").write_text(render_markdown(summary_out))
    (run_dir / "report.html").write_text(render_html(summary_out))
    if index:  # local runs only; exported evidence bundles carry no history database
        from .history import record
        record(run_dir, summary_out)
    return {"json": str(run_dir / "report.json"), "markdown": str(run_dir / "report.md"), "html": str(run_dir / "report.html")}


def _short(sha: str | None) -> str:
    return (sha or "")[:10]


def render_markdown(s: dict) -> str:
    plan = s["plan"]
    if plan is None:
        return f"# Regression Replay {s['run_id']}\n\nState: {s['state']}\n"
    lines = [f"# Regression Replay: {plan['repository']}", "",
             f"**Verdict: {s['final_verdict'] or s['state']}**. {VERDICT_TEXT.get(s['final_verdict'] or '', '')}", "",
             f"- Claim: {plan['claim']['observable_assertion']}", f"- Source: {plan['claim']['source_url']}",
             f"- Baseline: `{plan['baseline']}`", f"- Candidate: `{plan['candidate']}`",
             f"- Candidate pool: {s['pool_size']} tests; primary ranking: {plan['primary_strategy']}", ""]
    for a in s["attempts"]:
        att, dec = a["attempt"], a["decision"]
        lines += [f"## Attempt {att['attempt']}: {dec['verdict']}", "",
                  f"- Test: `{att['selector']}` ({'guided, ' if att['guided'] else ''}{att['selection_reason']})",
                  f"- Test file sha256: `{att['test_file_sha256']}`",
                  f"- Overlays: " + (", ".join(f"{o['kind']} {o['path']} ({o['sha256'][:12]})" for o in att["overlays"]) or "none"),
                  f"- Input coverage: {a['coverage']['status']} ({a['coverage']['detail']})", "",
                  "| Side | Run | Result | Exit | Duration | Failure |", "|---|---|---|---|---|---|"]
        for r in a["runs"]:
            o = r["outcome"] or {}
            failure = (o.get("failure_type") or "") + (f" at {o.get('failure_location')}" if o.get("failure_location") else "")
            lines.append(f"| {r['side']} `{_short(r['revision'])}` | {r['repeat']} | {SYMBOL[r['status']]} | {r['exit_code']} | "
                         f"{r['duration_s']} s | {failure or '-'} |")
        lines += ["", "Reasons: " + "; ".join(dec["reasons"]), ""]
        if dec["proves"]:
            lines += ["**What this proves**", *[f"- {p}" for p in dec["proves"]], ""]
        lines += ["**What remains unverified**", *[f"- {p}" for p in dec["does_not_prove"]], "",
                  f"Next action: {dec['next_action']}", ""]
        if not a["consistent"]:
            lines += ["> WARNING: re-checking the stored evidence gives a different verdict. Treat this run as unverified.", ""]
    return "\n".join(lines) + "\n"


def _e(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


CSS = """
:root{--bg:#f7f7f5;--panel:#fff;--ink:#16181d;--muted:#5b616e;--line:#dfe1e6;--accent:#2f5bd3;
--ok:#1d7a46;--okbg:#e8f5ee;--bad:#b3261e;--badbg:#fbeceb;--warn:#8a5a00;--warnbg:#fff4dc;--code:#f1f2f4}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#121317;--panel:#1a1c21;--ink:#e8e9ec;--muted:#a2a7b3;
--line:#2c2f36;--accent:#8aa8ff;--ok:#6fd39b;--okbg:#15291f;--bad:#ff8a80;--badbg:#2e1a19;--warn:#f0c060;--warnbg:#2b2414;--code:#23262c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:24px 16px 64px}h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 10px}
h3{font-size:14px;margin:0 0 8px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.mono,code,pre{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px}
code{background:var(--code);padding:1px 5px;border-radius:4px;overflow-wrap:anywhere}
pre{background:var(--code);padding:10px 12px;border-radius:6px;white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0;max-height:320px;overflow:auto}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:16px;margin:12px 0}
.verdict{display:flex;gap:14px;align-items:flex-start;flex-wrap:wrap}
.badge{display:inline-block;font-weight:700;padding:4px 10px;border-radius:6px;font-size:14px;white-space:nowrap}
.VERIFIED,.passed{color:var(--ok);background:var(--okbg)}.NOT_DEMONSTRATED,.UNVERIFIED,.invalid{color:var(--warn);background:var(--warnbg)}
.STILL_FAILING,.POSSIBLE_REGRESSION,.BLOCKED,.failed{color:var(--bad);background:var(--badbg)}
.meta{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:10px 0}.meta dt{color:var(--muted)}.meta dd{margin:0;overflow-wrap:anywhere}
.sides{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media (max-width:760px){.sides{grid-template-columns:1fr}.meta{grid-template-columns:1fr}}
.two{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media (max-width:760px){.two{grid-template-columns:1fr}}
summary,p,li,h1,h2,h3{overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}
th{color:var(--muted);font-weight:600}.muted{color:var(--muted)}ul{margin:6px 0 0 18px;padding:0}
details{margin:8px 0}summary{cursor:pointer;font-weight:600}a{color:var(--accent)}
.attempt{border-left:3px solid var(--line);padding-left:14px;margin-top:22px}
"""


def _expected_text(ef: dict) -> str:
    """Plain-language form of the claim's accepted failure."""
    kind = {"missing_exception": "an assertion that an expected exception was not raised",
            "assertion_mismatch": "a value assertion failing",
            "exception_raised": "an exception raised from production code"}.get(ef.get("observable"), str(ef.get("observable")))
    parts = [kind]
    if ef.get("exception_types"):
        parts.append("type " + " or ".join(ef["exception_types"]))
    if ef.get("assertion_terms"):
        parts.append("mentioning " + " or ".join(repr(t) for t in ef["assertion_terms"]))
    return ", ".join(parts)


def _side_card(runs: list[dict], side: str) -> str:
    mine = [r for r in runs if r["side"] == side]
    if not mine:
        return f'<div class="panel"><h3>{"Before" if side == "baseline" else "After"}</h3><p class="muted">not run</p></div>'
    first = mine[0]
    o = first["outcome"] or {}
    parts = [f'<div class="panel"><h3>{"Before · baseline" if side == "baseline" else "After · candidate"} '
             f'<code>{_e(_short(first["revision"]))}</code></h3>']
    for r in mine:
        parts.append(f'<p><span class="badge {r["status"]}">{_e(SYMBOL[r["status"]])}</span> '
                     f'<span class="muted">run {r["repeat"]} · exit {_e(r["exit_code"])} · {_e(r["duration_s"])} s · '
                     f'<a href="{_e(r["artifacts"])}/side.json">evidence</a></span></p>')
        for p in r["problems"]:
            parts.append(f'<p class="badge invalid">{_e(p)}</p>')
    if o:
        parts.append(f'<dl class="meta"><dt>Test</dt><dd class="mono">{_e(o.get("classname"))}.{_e(o.get("name"))}</dd>'
                     f'<dt>Executed</dt><dd>{len([x for x in mine if x["outcome"]])} run(s), 1 test case each</dd>')
        if o.get("failure_type"):
            parts.append(f'<dt>Failure</dt><dd class="mono">{_e(o.get("failure_type"))}</dd>'
                         f'<dt>Location</dt><dd class="mono">{_e(o.get("failure_location"))}</dd>'
                         f'<dt>Matches claim</dt><dd>{"yes" if first["failure_match"] else "no"}: {_e(first["failure_match_reason"])}</dd>')
        parts.append("</dl>")
        if o.get("failing_line"):
            parts.append(f'<pre>{_e(o["failing_line"])}</pre>')
        if o.get("failure_message"):
            parts.append(f'<details><summary>Failure message</summary><pre>{_e(o["failure_message"][:1500])}</pre></details>')
    if first.get("imported_module"):
        im = first["imported_module"]
        origin_markers = ("imported", "which package")
        failed = any(any(m in p for m in origin_markers) for r in mine for p in r["problems"])
        state = ("files tracked in Git did NOT match this revision's blobs" if failed
                 else "every file tracked in Git equals this revision's blob (SHA-256); "
                      "generated files such as _version.py are listed but have no blob to compare")
        rows = "".join(f"<tr><td class='mono'>{_e(name)}</td><td class='mono'>{_e(sha[:16])}</td></tr>"
                       for name, sha in sorted(im.get("files", {}).items()))
        parts.append(f'<details><summary>Imported package <code>{_e(im.get("file"))}</code>: '
                     f'{len(im.get("files", {}))} module files, {state}</summary>'
                     f'<table><thead><tr><th>File</th><th>SHA-256</th></tr></thead><tbody>{rows}</tbody></table></details>')
    parts.append("</div>")
    return "".join(parts)


def render_html(s: dict) -> str:
    plan = s["plan"]
    title = f"Regression Replay · {plan['repository'] if plan else s['run_id']}"
    body = [f"<main><p class='muted mono'>run {_e(s['run_id'])}</p>"]
    if s.get("blocked"):
        b = s["blocked"]
        rows = "".join(f"<tr><td><code>{_e(r['tool'])}</code></td><td>{'allowed' if r['allowed'] else 'denied'}</td>"
                       f"<td>{_e(r['reason'])}</td></tr>" for r in b.get("requests", []))
        approval = ("<p>An approval bound to the exact push scope was present. Denied tools cannot be approved.</p>"
                    if b.get("approval_present_for_push_scope") else "")
        body.append(f"<h1>Blocked action demonstration</h1><div class='panel verdict'><span class='badge BLOCKED'>■ BLOCKED</span>"
                    f"<div>{approval}<p>Execution workers launched: <strong>{_e(b['execution_launches'])}</strong>.</p></div></div>"
                    f"<div class='panel'><table><thead><tr><th>Requested tool</th><th>Decision</th><th>Reason</th></tr></thead>"
                    f"<tbody>{rows}</tbody></table></div>")
    if plan:
        verdict = s["final_verdict"] or s["state"]
        claim = plan["claim"]
        body.append(f"<h1>{_e(claim['observable_assertion'])}</h1>")
        body.append(f"<div class='panel verdict'><span class='badge {_e(verdict)}'>{_e(verdict)}</span>"
                    f"<div><p>{_e(VERDICT_TEXT.get(verdict, 'In progress: ' + s['state']))}</p>"
                    f"<p class='muted'>Repository <a href='{_e(plan['repository_url'])}'>{_e(plan['repository'])}</a> · "
                    f"source <a href='{_e(claim['source_url'])}'>{_e(claim['source_url'])}</a></p></div></div>")
        body.append("<div class='panel'><dl class='meta'>"
                    f"<dt>Reported symptom</dt><dd>{_e(claim['reported_symptom'])}</dd>"
                    f"<dt>Expected behaviour</dt><dd>{_e(claim['expected_behavior'])}</dd>"
                    f"<dt>Accepted failure</dt><dd>{_e(_expected_text(claim['expected_failure']))}</dd>"
                    f"<dt>Baseline</dt><dd class='mono'>{_e(plan['baseline'])}</dd>"
                    f"<dt>Candidate</dt><dd class='mono'>{_e(plan['candidate'])}</dd>"
                    f"<dt>Candidate pool</dt><dd>{_e(s['pool_size'])} discovered tests · fingerprint <code>{_e(plan['pool_fingerprint'][:16])}</code></dd>"
                    f"<dt>Environment</dt><dd class='mono'>{_e(plan['image'])}</dd></dl></div>")
        for a in s["attempts"]:
            att, dec = a["attempt"], a["decision"]
            body.append(f"<section class='attempt'><h2>Attempt {att['attempt']} · <span class='badge {_e(dec['verdict'])}'>{_e(dec['verdict'])}</span></h2>")
            if not a["consistent"]:
                body.append("<p class='badge invalid'>Re-checking the stored evidence gives a different verdict; treat as unverified.</p>")
            body.append(f"<p>Test <code>{_e(att['selector'])}</code></p>"
                        f"<p class='muted'>{'Guided: ' if att['guided'] else 'Chosen by the agent: '}{_e(att['selection_reason'])} · "
                        f"test sha256 <code>{_e(att['test_file_sha256'][:16])}</code> on both sides · input coverage: "
                        f"<strong>{_e(a['coverage']['status'])}</strong> ({_e(a['coverage']['detail'])})</p>")
            body.append("<div class='sides'>" + _side_card(a["runs"], "baseline") + _side_card(a["runs"], "candidate") + "</div>")
            body.append("<div class='two'><div class='panel'><h3>What this proves</h3>" +
                        ("<ul>" + "".join(f"<li>{_e(p)}</li>" for p in dec["proves"]) + "</ul>" if dec["proves"] else "<p class='muted'>Nothing about the claim.</p>") +
                        "</div><div class='panel'><h3>What remains unverified</h3><ul>" +
                        "".join(f"<li>{_e(p)}</li>" for p in dec["does_not_prove"]) + "</ul></div></div>")
            body.append(f"<div class='panel'><h3>Why this verdict</h3><ul>{''.join(f'<li>{_e(r)}</li>' for r in dec['reasons'])}</ul>"
                        f"<p><strong>Recommended reviewer action:</strong> {_e(dec['next_action'])}</p></div>")
            for o in att["overlays"]:
                body.append(f"<details class='panel'><summary>{_e(o['kind'])} overlay · {_e(o['path'])} → {_e(o['applies_to'])} · sha256 {_e(o['sha256'][:16])}</summary>"
                            f"<p class='muted'>{_e(o['reason'])}</p>{'<pre>' + _e(o['diff']) + '</pre>' if o.get('diff') else ''}</details>")
            body.append("</section>")
        rows = s.get("rankings", [])
        if rows:
            body.append("<h2>Why this test: rankings over the identical pool</h2><div class='panel'>")
            for r in rows:
                body.append(f"<h3>{_e(r['strategy'])} · {_e(r['model'])} · {_e(r['latency_ms'])} ms"
                            f"{' · excluding ' + _e(len(r['excluded'])) + ' tried' if r['excluded'] else ''}</h3><table><tr><th>#</th><th>Test</th><th>Change</th><th>Score</th></tr>")
                for t in r["top"]:
                    body.append(f"<tr><td>{t['rank']}</td><td class='mono'>{_e(t['id'])}</td><td>{_e(t['change'])}</td><td class='mono'>{_e(t['score'])}</td></tr>")
                body.append("</table>")
            for note in plan.get("notes", []):
                body.append(f"<p class='muted'>{_e(note)}</p>")
            body.append("</div>")
    if s["approvals"]:
        body.append("<h2>Approvals</h2><div class='panel'><table><tr><th>Scope digest</th><th>Approved by</th><th>When</th><th>Channel</th></tr>")
        for a in s["approvals"]:
            body.append(f"<tr><td class='mono'>{_e(a['scope_digest'][:16])}</td><td>{_e(a['approved_by'])}</td><td class='mono'>{_e(a['approved_at'])}</td><td>{_e(a['channel'])}</td></tr>")
        body.append("</table></div>")
    body.append("<h2>Audit trail</h2><div class='panel'><table><tr><th>Time</th><th>Tool</th><th>Decision</th><th>Approval</th><th>Reason / result</th></tr>")
    for e in s["audit"]:
        body.append(f"<tr><td class='mono'>{_e(e['timestamp'][11:23])}</td><td class='mono'>{_e(e['tool'])}</td><td>{_e(e['decision'])}</td>"
                    f"<td>{_e(e['approval'])}</td><td>{_e(e['reason'])}{' → ' + _e(e['result']) if e.get('result') else ''}</td></tr>")
    body.append("</table></div><details class='panel'><summary>State transitions</summary><table>")
    for e in s["events"]:
        body.append(f"<tr><td class='mono'>{_e(e['timestamp'][11:23])}</td><td class='mono'>{_e(e['state'])}</td><td>{_e(e.get('detail'))}</td></tr>")
    body.append("</table></details></main>")
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{_e(title)}</title><style>{CSS}</style></head><body>{''.join(body)}</body></html>")
