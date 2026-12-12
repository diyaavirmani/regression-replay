"""Static evidence overview (evidence/index.html), rendered only from committed files.

Inputs: benchmarks/results/{metrics.json,evaluation.json,verifier_comparison.json}, benchmarks/runs.json and each
exported run's report.json / blocked.json. Every number on the page is read from those files; the page has no
external dependencies, uses relative links only and works when opened straight from a checkout.
"""
from __future__ import annotations

import html
import json
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
RESULTS = ROOT / "benchmarks" / "results"

VERDICT_MEANING = {
    "VERIFIED": "The same test failed on the baseline for the reported reason and passed on the fix, in every repeat.",
    "NOT_DEMONSTRATED": "The test passed on both commits, so it cannot show that the fix changed anything.",
    "UNVERIFIED": "The evidence does not support the claim: invalid, inconsistent, or a failure for a different reason.",
    "BLOCKED": "The requested action is outside the permitted scope; nothing ran.",
}
ICON = {"VERIFIED": "✓", "NOT_DEMONSTRATED": "=", "UNVERIFIED": "!", "BLOCKED": "■", "NOT_VERIFIED": "✗"}
SCORE_NOTE = "Raw reranker relevance scores as returned by the model; they are not probabilities or calibrated confidence."


def _e(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _href(path: str) -> str:
    return _e(quote(path))


def _n(value) -> str:
    return f"{value:,}" if isinstance(value, int) else str(value)


def _of(v: dict) -> str:
    return f"{v['count']} of {v['of']}"


def badge(verdict: str) -> str:
    return f"<span class='badge {_e(verdict)}'><span aria-hidden='true'>{ICON.get(verdict, '·')}</span> {_e(verdict)}</span>"


def _short(selector: str) -> str:
    return selector.split("::")[-1] if "::" in selector else selector.rsplit(".", 1)[-1]


def load_inputs(root: Path = ROOT) -> dict:
    def j(path):
        return json.loads(path.read_text(encoding="utf-8"))
    registry = j(root / "benchmarks" / "runs.json")["runs"]
    reports = {e["run_id"]: j(root / "evidence" / e["run_id"] / "report.json") for e in registry}
    blocked = sorted(p for p in (root / "evidence").iterdir() if p.is_dir() and (p / "blocked.json").exists())
    return {"metrics": j(root / "benchmarks" / "results" / "metrics.json"),
            "rows": j(root / "benchmarks" / "results" / "evaluation.json"),
            "comparison": j(root / "benchmarks" / "results" / "verifier_comparison.json"),
            "registry": registry, "reports": reports,
            "blocked": [(p.name, j(p / "blocked.json")) for p in blocked]}


# ------------------------------------------------------------------ pieces
def _report_links(run_id: str) -> str:
    return (f"<a href='{_href(run_id + '/report.html')}'>Full report</a> · "
            f"<a href='{_href(run_id + '/report.md')}'>Markdown</a> · "
            f"<a href='{_href(run_id + '/')}'>Raw evidence folder</a>")


def _chain(attempt: dict) -> str:
    rows = [("Text overlap", attempt["overlap"]["status"], attempt["overlap"]["detail"]),
            ("Observed failure", attempt["observed"]["status"], attempt["observed"]["detail"]),
            ("Verdict", attempt["decision"]["verdict"], attempt["headline"])]
    tone = {"matches claim": "good", "different condition": "warn", "no failure": "warn", "invalid": "warn",
            "inconsistent": "warn", "VERIFIED": "good", "UNVERIFIED": "warn", "NOT_DEMONSTRATED": "warn"}
    return "<ol class='chain'>" + "".join(
        f"<li><span class='step-name'>{_e(n)}</span><span class='chip {tone.get(s, 'neutral')}'>{_e(s)}</span>"
        f"<span class='step-detail'>{_e(d)}</span></li>" for n, s, d in rows) + "</ol>"


def _sie_block(sie: dict) -> str:
    picked = " class='picked'"
    rows = "".join(f"<tr{picked if e['id'] == sie['selected'] else ''}><td class='num'>{e['rank']}</td>"
                   f"<td class='mono'>{_e(_short(e['id'].split(':', 1)[-1]))}</td><td class='num mono'>{_e(e['score'])}</td></tr>"
                   for e in sie["top"])
    facts = (f"<code>{_e(sie['model'])}</code> ranked {_n(sie['ranked'])} of {_n(sie['discovered'])} discovered tests"
             f" in {_e(round(sie['latency_ms']))} ms ({_n(sie['input_tokens'])} input tokens, {_n(sie['credits'])} credits).")
    return (f"<div class='sie'><p class='label'>Selected by the {_e(sie['engine'])}</p><p>{facts}</p>"
            f"<div class='scroll'><table><thead><tr><th class='num'>Rank</th><th>Top candidates</th><th class='num'>Raw score</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></div><p class='fine'>{_e(SCORE_NOTE)}</p>"
            f"<p><strong>Did execution support the selection?</strong> {_e(sie['supported'])}.</p></div>")


def _rows_for(rows: list[dict], run_id: str) -> list[dict]:
    return [r for r in rows if r["run_id"] == run_id]


def _case_card(title: str, tag: str, entry: dict, report: dict, rows: list[dict], extra: str = "") -> str:
    last = report["attempts"][-1]
    att = last["attempt"]
    plain = next((r["red_to_green_verdict"] for r in rows if r["attempt_number"] == att["attempt"]), None)
    chooser = "operator (guided)" if att["guided"] else str(att["selected_by"])
    plain_line = ""
    if plain:
        if plain == report["final_verdict"]:
            remark = " <span class='fine'>agrees</span>"
        elif plain == "VERIFIED":
            remark = " <span class='fine'>would have accepted this as proof</span>"
        else:
            remark = ""
        plain_line = (f"<p class='compare'><span class='label'>Plain red-to-green check on the same runs</span> {badge(plain)}"
                      f"{remark}</p>")
    sie = _sie_block(last["sie"]) if last.get("sie") else ""
    return (f"<article class='card case'><header><p class='eyebrow'>{_e(tag)}</p><h3>{_e(title)}</h3>"
            f"<p class='claim'>Claim: {_e(report['plan']['claim']['observable_assertion'])}</p></header>"
            f"<div class='case-grid'><div>"
            f"<div class='verdict-line'>{badge(report['final_verdict'])}<p>{_e(report['headline'])}</p></div>"
            f"<dl class='facts'><dt>Repository</dt><dd>{_e(report['plan']['repository'])}</dd>"
            f"<dt>Test</dt><dd class='mono'>{_e(_short(att['selector']))}</dd>"
            f"<dt>Chosen by</dt><dd>{_e(chooser)} · {_e(att['selection_reason'])}</dd>"
            f"<dt>Role</dt><dd>{_e(rows[0]['role'] if rows else '')}</dd></dl>"
            f"{_chain(last)}</div><div>{plain_line}{sie}{extra}</div></div>"
            f"<p class='links'>{_report_links(entry['run_id'])}</p></article>")


def _sentence(text: str) -> str:
    text = (text or "").strip().rstrip(".")
    return (text[:1].upper() + text[1:] + ".") if text else ""


def _find(registry: list[dict], query_prefix: str, **want) -> dict | None:
    for e in registry:
        if e["query_id"].startswith(query_prefix) and all(e.get(k) == v for k, v in want.items()):
            return e
    return None


# ------------------------------------------------------------------ sections
def _kpis(m: dict, comparison: dict) -> str:
    ve = m["verified_executions"]
    roles = ve["by_role"]
    plain = comparison["attempt_level"]["red_to_green"]["false_verifications_on_controls"]
    costs = m["sie_costs"]
    tiles = [
        ("Real fixes verified", f"{len(m['distinct_fixes_verified'])} of {len(m['distinct_fixes_executed'])}",
         f"in {len(m['repositories'])} repositories: " + ", ".join(m["repositories"])),
        ("False verifications on controls", _of(m["false_verification_on_controls"]),
         f"control attempts, covering {m['distinct_control_tests']} distinct tests. A plain red-to-green check: {_of(plain)}"),
        ("Verified executions", str(ve["excluding_post_freeze"]),
         f"{roles.get('main', 0)} main, {roles.get('development', 0)} development, {roles.get('holdout', 0)} holdout;"
         f" {ve['post_freeze_reproductions']} post-freeze reproduction reported separately"),
        ("SIE credits recorded", _n(costs["documented_total_credits"]),
         f"{_n(costs['benchmark_rankings']['credits'])} benchmark rankings + {_n(costs['replay_plan_rankings']['credits'])} replay plans"),
    ]
    return "<div class='kpis'>" + "".join(
        f"<div class='kpi'><p class='label'>{_e(a)}</p><p class='value'>{_e(b)}</p><p class='fine'>{_e(c)}</p></div>"
        for a, b, c in tiles) + "</div>"


def _how_it_works() -> str:
    steps = [("Claim", "A bug report becomes a structured claim: the input, the expected behaviour and the failure that counts as the bug."),
             ("Rank", "Existing tests are discovered from the diff and ranked over one frozen pool by changed-first, BM25 and the SIE reranker."),
             ("Approve", "A person approves the exact scope: commits, test, overlays and image, bound by a digest. Unsafe tools are denied even with approval."),
             ("Replay", "The identical test runs twice on each commit in fresh containers with no network, no host mounts and no Docker socket."),
             ("Decide", "A deterministic verifier reads the JUnit XML. VERIFIED needs a baseline failure for the reported reason and a passing fix.")]
    return "<ol class='steps'>" + "".join(
        f"<li><span class='step-no'>{i}</span><div><p class='step-title'>{_e(t)}</p><p>{_e(d)}</p></div></li>"
        for i, (t, d) in enumerate(steps, 1)) + "</ol>"


def _legend() -> str:
    return "<dl class='legend'>" + "".join(f"<dt>{badge(v)}</dt><dd>{_e(t)}</dd>" for v, t in VERDICT_MEANING.items()) + "</dl>"


def _featured(data: dict) -> str:
    reg, reports, rows = data["registry"], data["reports"], data["rows"]
    cards = []
    e231 = _find(reg, "kestra-231/null-wrapper", strategy="sie")
    if e231:
        cards.append(_case_card("Kestra #231: a green test that tested a different bug", "SIE-led · refused",
                                e231, reports[e231["run_id"]], _rows_for(rows, e231["run_id"])))
    e208 = _find(reg, "kestra-208", strategy="sie")
    if e208:
        cards.append(_case_card("Kestra #208: SIE picks the right test", "SIE-led · verified",
                                e208, reports[e208["run_id"]], _rows_for(rows, e208["run_id"])))
    hold = next((e for e in reg if e["query_id"].startswith("humanize-479") and not e.get("role")), None)
    post = next((e for e in reg if e["query_id"].startswith("humanize-479") and e.get("role") == "post-freeze"), None)
    if hold:
        extra = ""
        if post:
            pr = reports[post["run_id"]]
            pa = pr["attempts"][-1]
            extra = (f"<aside class='postfreeze'><p class='label'>Separate post-freeze replay · not counted in the headline</p>"
                     f"<p>{badge(pr['final_verdict'])} Same claim, SIE-led ({_e(pa['sie']['model']) if pa.get('sie') else ''}),"
                     f" test <span class='mono'>{_e(_short(pa['attempt']['selector']))}</span>. {_e(_sentence(post.get('purpose', '')))}</p>"
                     f"<p class='links'>{_report_links(post['run_id'])}</p></aside>")
        cards.append(_case_card("Humanize #479: a frozen holdout in another ecosystem", "Holdout · first and final result",
                                hold, reports[hold["run_id"]], _rows_for(rows, hold["run_id"]),
                                extra=f"<p class='fine'>{_e(_sentence(hold.get('purpose', '')))}</p>" + extra))
    return "<div class='cases'>" + "".join(cards) + "</div>"


def _retry(data: dict) -> str:
    for e in data["registry"]:
        report = data["reports"][e["run_id"]]
        if e["mode"] == "guided" and len(report["attempts"]) > 1:
            break
    else:
        return "<p class='fine'>No run in the registry has a retry.</p>"
    items = []
    for a in report["attempts"]:
        att = a["attempt"]
        who = "Guided: chosen by the operator" if att["guided"] else "Chosen by the agent"
        items.append(f"<li><div class='tl-head'><span class='label'>Attempt {att['attempt']} · {_e(who)}</span>{badge(a['decision']['verdict'])}</div>"
                     f"<p class='mono'>{_e(_short(att['selector']))}</p><p>{_e(a['headline'])}</p>"
                     f"<p class='fine'>{_e(att['selection_reason'])}</p></li>")
    return (f"<div class='card'><p>{_e(report['plan']['claim']['observable_assertion'])}</p>"
            f"<p class='note'>Guided demonstration of the retry path. {_e(_sentence(e.get('purpose', '')))} The first attempt is"
            f" therefore not an autonomous selection failure; the second test was chosen by the agent.</p>"
            f"<ol class='timeline'>{''.join(items)}</ol><p class='links'>{_report_links(e['run_id'])}</p></div>")


def _verifiers(c: dict) -> str:
    a, d = c["attempt_level"], c["distinct_level"]
    rr, rg = a["regression_replay"], a["red_to_green"]
    drr, drg = d["regression_replay"], d["red_to_green"]
    rows = [("Attempts verified", f"{rr['verified']} of {a['attempts']}", f"{rg['verified']} of {a['attempts']}"),
            ("False verifications on control attempts", _of(rr["false_verifications_on_controls"]), _of(rg["false_verifications_on_controls"])),
            ("Acceptable-test attempts verified", _of(rr["verified_on_acceptable_tests"]), _of(rg["verified_on_acceptable_tests"])),
            ("Distinct claim-and-test examples verified", f"{drr['verified']} of {d['examples']}", f"{drg['verified']} of {d['examples']}"),
            ("False verifications on distinct control tests", _of(drr["false_verifications_on_controls"]), _of(drg["false_verifications_on_controls"])),
            ("Distinct acceptable tests verified", _of(drr["verified_on_acceptable_tests"]), _of(drg["verified_on_acceptable_tests"]))]
    body = "".join(f"<tr><th scope='row'>{_e(n)}</th><td class='num'>{_e(x)}</td><td class='num'>{_e(y)}</td></tr>" for n, x, y in rows)
    dis = "".join(f"<li><a href='{_href(x['run_id'] + '/report.html')}' class='mono'>{_e(x['run_id'])}</a> attempt {x['attempt_number']}:"
                  f" {badge(x['verdict'])} versus red-to-green {badge(x['red_to_green_verdict'])}</li>" for x in c["disagreements"])
    return (f"<div class='card'><p>The plain check uses the same runs and the same identity, validity and repeat checks, but accepts any"
            f" baseline failure. It is computed for evaluation only and never used by the product.</p>"
            f"<div class='scroll'><table><thead><tr><th>Measure</th><th class='num'>Regression Replay</th><th class='num'>Plain red-to-green</th></tr></thead>"
            f"<tbody>{body}</tbody></table></div>"
            f"<p class='label'>Where they disagree</p><ul class='plain'>{dis or '<li>nowhere</li>'}</ul>"
            f"<p class='fine'>Deduplication: {_e(c['dedup_rule'])}. {_e(c['note'])}</p></div>")


def _selection(m: dict) -> str:
    sel, agree, costs = m["selection_top1"], m["top1_agreement"], m["sie_costs"]
    main_q = next((s for s in sel.values() if s.get("status") == "measured"), {})

    def cell(s):
        return f"{s['hits']} of {s['queries']}" if s.get("status") == "measured" else "not measured"
    body = "".join(
        f"<tr><th scope='row'>{_e(k)}</th><td class='num'>{cell(s)}</td>"
        f"<td class='num'>{cell(s.get('by_role', {}).get('development', {}))}</td>"
        f"<td class='num'>{cell(s.get('by_role', {}).get('holdout', {}))}</td>"
        f"<td class='num'>{_e(s.get('median_latency_ms', ''))}</td></tr>" for k, s in sel.items())
    by_run = "".join(f"<li><a class='mono' href='{_href(run + '/report.html')}'>{_e(run)}</a>: {_n(c)} credits</li>"
                     for run, c in costs["replay_plan_rankings"]["by_run"].items())
    return (f"<div class='card'><p>Top-1 hits against committed labels, on identical candidate pools and identical query text."
            f" Main cases are {main_q.get('queries', 0)} queries from {main_q.get('prs', 0)} PRs; with development and holdout,"
            f" {agree['queries']} queries cover {agree['prs']} PRs.</p>"
            f"<div class='scroll'><table><thead><tr><th>Strategy</th><th class='num'>Main</th><th class='num'>Development</th>"
            f"<th class='num'>Holdout</th><th class='num'>Median ms</th></tr></thead><tbody>{body}</tbody></table></div>"
            f"<p class='note'>SIE and BM25 chose the same top-ranked test on {agree['same_top1']} of {agree['queries']} queries."
            f" On this sample SIE shows no selection advantage; the counts are descriptive, not a benchmark.</p>"
            f"<p class='label'>SIE usage recorded in responses</p><ul class='plain'>"
            f"<li>Benchmark rankings: {costs['benchmark_rankings']['calls']} calls, {_n(costs['benchmark_rankings']['credits'])} credits,"
            f" {_n(costs['benchmark_rankings']['input_tokens'])} input tokens</li>"
            f"<li>Replay plans: {costs['replay_plan_rankings']['calls']} calls, {_n(costs['replay_plan_rankings']['credits'])} credits,"
            f" {_n(costs['replay_plan_rankings']['input_tokens'])} input tokens<ul class='plain'>{by_run}</ul></li>"
            f"<li>Total documented: {_n(costs['documented_total_credits'])} credits. {_e(_sentence(costs['note']))}</li></ul></div>")


def _blocked(data: dict) -> str:
    out = []
    for name, b in data["blocked"]:
        denied = [r for r in b["requests"] if not r["allowed"]]
        items = "".join(f"<li><code>{_e(r['tool'])}</code>: {_e(r['reason'])}</li>" for r in denied)
        approval = " An approval bound to the push scope was present; denied tools cannot be approved." if b.get("approval_present_for_push_scope") else ""
        out.append(f"<div class='card'><div class='verdict-line'>{badge('BLOCKED')}<p>{len(denied)} of {len(b['requests'])} requested"
                   f" tools denied by policy.{approval} Execution workers launched: <strong>{_e(b['execution_launches'])}</strong>.</p></div>"
                   f"<ul class='plain'>{items}</ul><p class='links'><a href='{_href(name + '/report.html')}'>Blocked-action report</a> · "
                   f"<a href='{_href(name + '/')}'>Raw evidence folder</a></p></div>")
    return "".join(out) or "<p class='fine'>No blocked-action record is present.</p>"


def _limitations(m: dict) -> str:
    agree = m["top1_agreement"]
    items = [
        f"Small sample: {agree['queries']} queries over {agree['prs']} real fixes in {len(m['repositories'])} repositories."
        " Every count here is descriptive, not a benchmark rate.",
        f"SIE and BM25 chose the same top test on {agree['same_top1']} of {agree['queries']} queries, including the #231 miss."
        " The evaluation cannot show that one ranking strategy is better.",
        "Refusing #231's sibling test relies on claim-supplied assertion terms, added after a control run exposed the risk;"
        " this is disclosed as a development change.",
        "A VERIFIED result proves the behaviour only as the selected test exercises it; each report lists what remains unverified.",
        "Existing tests only, one test per attempt and at most two attempts. Two ecosystems: Gradle with JUnit 5, and pytest.",
        "Two repeats per revision catch some flakiness but not all of it.",
        "The #208 replays use a declared service overlay instead of the upstream Testcontainers fixture, on both revisions.",
        f"{m['verified_executions']['post_freeze_reproductions']} post-freeze reproduction of the holdout is shown separately and"
        " never counted in headline figures. Credits are not converted to money.",
    ]
    return ("<div class='card'><ul class='plain'>" + "".join(f"<li>{_e(i)}</li>" for i in items) +
            "</ul><p class='links'><a href='../docs/limitations.md'>All limitations</a> · "
            "<a href='../docs/evaluation.md'>Evaluation method</a> · <a href='../benchmarks/results/metrics.json'>metrics.json</a> · "
            "<a href='../benchmarks/results/evaluation.csv'>evaluation.csv</a></p></div>")


RUN_COLUMNS = ("Run", "Claim query", "Role", "Attempts, chooser and verdict", "Plain red-to-green", "Files")


def _run_row(run_id: str, query: str, role: str, attempts: str, plain: str, files: str) -> str:
    cells = [f"<a class='mono' href='{_href(run_id + '/report.html')}'>{_e(run_id)}</a>", _e(query), _e(role), attempts, plain, files]
    return "<tr>" + "".join(f"<td data-label='{_e(h)}'><div>{c}</div></td>" for h, c in zip(RUN_COLUMNS, cells, strict=False)) + "</tr>"


def _all_runs(data: dict) -> str:
    rows = []
    for e in data["registry"]:
        report = data["reports"][e["run_id"]]
        mine = _rows_for(data["rows"], e["run_id"])
        role = mine[0]["role"] if mine else ""
        attempts = " ".join(
            f"<span class='att'>{a['attempt']['attempt']}. {'operator' if a['attempt']['guided'] else _e(a['attempt']['selected_by'])}"
            f"{' · control' if next((r['control'] for r in mine if r['attempt_number'] == a['attempt']['attempt']), False) else ''}"
            f" {badge(a['decision']['verdict'])}</span>" for a in report["attempts"])
        plain = " ".join(badge(r["red_to_green_verdict"]) for r in mine)
        rows.append(_run_row(e["run_id"], e["query_id"], role, attempts, plain,
                             f"<a href='{_href(e['run_id'] + '/report.md')}'>Markdown</a> · <a href='{_href(e['run_id'] + '/')}'>folder</a>"))
    for name, _ in data["blocked"]:
        rows.append(_run_row(name, "safety demonstration", "blocked", badge("BLOCKED"), "not applicable",
                             f"<a href='{_href(name + '/')}'>folder</a>"))
    head = "".join(f"<th>{_e(h)}</th>" for h in RUN_COLUMNS)
    return f"<div class='scroll'><table class='runs'><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"


CSS = """
:root{color-scheme:light;--bg:#f6f6f3;--panel:#fff;--ink:#17191e;--muted:#596070;--line:#e0e1e5;--soft:#f0f1f3;--accent:#2a56c6;
--good:#17703f;--goodbg:#e6f4ec;--warn:#8a5600;--warnbg:#fff3d9;--bad:#b0251c;--badbg:#fbe9e7;--shadow:0 1px 2px rgba(20,22,30,.06)}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--bg:#111317;--panel:#191b20;--ink:#e7e8eb;--muted:#a3a8b4;
--line:#2b2e35;--soft:#22252b;--accent:#8fabff;--good:#74d3a0;--goodbg:#14281d;--warn:#f0c062;--warnbg:#2a2313;--bad:#ff8f86;--badbg:#2d1917;--shadow:none}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#111317;--panel:#191b20;--ink:#e7e8eb;--muted:#a3a8b4;--line:#2b2e35;--soft:#22252b;
--accent:#8fabff;--good:#74d3a0;--goodbg:#14281d;--warn:#f0c062;--warnbg:#2a2313;--bad:#ff8f86;--badbg:#2d1917;--shadow:none}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,"Helvetica Neue",sans-serif}
main{max-width:1120px;margin:0 auto;padding:28px 16px 72px}
a{color:var(--accent);text-underline-offset:2px}a:focus-visible,button:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:3px}
p,li,dd,td,th,h1,h2,h3{overflow-wrap:break-word}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:16px}
.eyebrow,.label{font-size:12px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);margin:0 0 4px}
h1{font-size:clamp(26px,4.2vw,38px);line-height:1.15;margin:4px 0 12px;letter-spacing:-.01em}
h2{font-size:20px;margin:48px 0 6px;scroll-margin-top:16px}h3{font-size:17px;margin:2px 0 6px;line-height:1.3}
.lead{font-size:17px;max-width:760px;color:var(--ink);margin:0 0 8px}.sub{color:var(--muted);max-width:760px;margin:0 0 14px}
.fine{font-size:13px;color:var(--muted);margin:6px 0}.note{border-left:3px solid var(--accent);padding:4px 0 4px 12px;margin:12px 0}
.mono,code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px;overflow-wrap:anywhere}code{background:var(--soft);padding:1px 5px;border-radius:4px}
button.theme{font:inherit;font-size:13px;color:var(--ink);background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:6px 10px;cursor:pointer;white-space:nowrap}
nav.toc{display:flex;flex-wrap:wrap;gap:6px 14px;margin:18px 0 6px;font-size:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:18px;margin:12px 0;box-shadow:var(--shadow)}
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:22px 0 8px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;box-shadow:var(--shadow)}
.kpi .value{font-size:30px;font-weight:650;margin:0;line-height:1.2;font-variant-numeric:tabular-nums}
.steps{list-style:none;padding:0;margin:14px 0;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px}
.steps li{display:flex;gap:10px;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px}
.steps p{margin:0;font-size:13.5px;color:var(--muted)}.steps .step-title{font-weight:650;color:var(--ink);font-size:15px}
.step-no{flex:none;width:24px;height:24px;border-radius:50%;background:var(--soft);display:grid;place-items:center;font-size:12px;font-weight:700}
.legend{display:grid;grid-template-columns:max-content 1fr;gap:8px 14px;margin:6px 0;font-size:14px}.legend dd{margin:0;color:var(--muted)}
.badge{display:inline-flex;gap:5px;align-items:center;font-size:12px;font-weight:700;padding:2px 8px;border-radius:6px;white-space:nowrap;letter-spacing:.02em}
.VERIFIED{color:var(--good);background:var(--goodbg)}.NOT_DEMONSTRATED,.UNVERIFIED{color:var(--warn);background:var(--warnbg)}
.BLOCKED,.NOT_VERIFIED{color:var(--bad);background:var(--badbg)}
.chip{display:inline-block;font-size:12px;font-weight:600;padding:1px 8px;border-radius:999px;background:var(--soft);color:var(--muted);white-space:nowrap}
.chip.good{color:var(--good);background:var(--goodbg)}.chip.warn{color:var(--warn);background:var(--warnbg)}
.case{margin:14px 0 0;padding:20px 22px}.case header{max-width:820px}
.case-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px 32px;align-items:start}
.claim{color:var(--muted);font-size:14px;margin:0}
.verdict-line{display:flex;gap:10px;align-items:flex-start;margin:12px 0}.verdict-line p{margin:0}.verdict-line .badge{margin-top:2px}
.facts{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:3px 12px;font-size:13.5px;margin:10px 0}.facts dt{color:var(--muted)}.facts dd{margin:0}
.chain{list-style:none;padding:0;margin:12px 0;border-top:1px solid var(--line)}
.chain li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 8px;padding:8px 0;border-bottom:1px solid var(--line);font-size:13.5px}
.chain .step-name{font-weight:650}.chain .step-detail{grid-column:1/-1;color:var(--muted)}
.compare{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;font-size:13.5px}.compare .label{margin:0}
.sie{border-left:3px solid var(--accent);padding-left:12px;margin:14px 0;font-size:13.5px}.sie p{margin:4px 0}
.postfreeze{background:var(--soft);border-radius:8px;padding:10px 12px;margin:12px 0;font-size:13.5px}.postfreeze p{margin:4px 0}
.links{font-size:13.5px;margin:12px 0 0}
.scroll{overflow-x:auto;max-width:100%}
table{border-collapse:collapse;width:100%;font-size:13.5px}th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}
thead th{color:var(--muted);font-weight:600;font-size:12.5px}tbody th{font-weight:500}.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.picked td{font-weight:700}
.runs td:first-child{min-width:200px}.runs td:nth-child(3),.runs td:last-child{white-space:nowrap}.att{display:inline-flex;gap:6px;align-items:center;margin:0 10px 4px 0;white-space:nowrap}
ul.plain{margin:6px 0;padding-left:20px}ul.plain li{margin:3px 0}
.timeline{list-style:none;margin:14px 0 0;padding:0 0 0 16px;border-left:2px solid var(--line)}
.timeline li{position:relative;padding:0 0 14px 6px}.timeline li::before{content:"";position:absolute;left:-23px;top:6px;width:10px;height:10px;border-radius:50%;background:var(--accent)}
.timeline p{margin:3px 0}.tl-head{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.tl-head .label{margin:0}
footer{margin-top:48px;color:var(--muted);font-size:13px}
@media (max-width:980px){.case-grid{grid-template-columns:1fr}.steps{grid-template-columns:1fr 1fr}.kpis{grid-template-columns:1fr 1fr}}
@media (max-width:560px){.steps,.kpis{grid-template-columns:1fr}.top{flex-direction:column}.verdict-line{flex-direction:column;gap:6px}
.runs thead{display:none}.runs,.runs tbody,.runs tr,.runs td{display:block;width:100%}.runs tr{padding:10px 0;border-bottom:1px solid var(--line)}
.runs td{display:grid;grid-template-columns:96px minmax(0,1fr);gap:8px;border:0;padding:3px 0;min-width:0!important;white-space:normal!important}
.runs td::before{content:attr(data-label);font-size:12px;color:var(--muted)}.runs .att{white-space:normal;flex-wrap:wrap}.legend{grid-template-columns:1fr}.legend dd{margin-bottom:6px}}
"""

THEME_JS = """
(function(){var b=document.getElementById('theme'),r=document.documentElement,order=['auto','light','dark'];
function set(t){if(t==='auto'){r.removeAttribute('data-theme')}else{r.setAttribute('data-theme',t)}b.textContent='Theme: '+t;
try{localStorage.setItem('rr-theme',t)}catch(e){}}
var saved='auto';try{saved=localStorage.getItem('rr-theme')||'auto'}catch(e){}
if(order.indexOf(saved)<0){saved='auto'}set(saved);
b.addEventListener('click',function(){set(order[(order.indexOf(b.textContent.replace('Theme: ',''))+1)%3])});})();
"""


def _v2() -> str:
    """V2 investigation dashboards, listed separately from every V1 number on this page."""
    rows = []
    for inv in sorted((ROOT / "evidence" / "v2").glob("*/*/investigation.json")):
        rec = json.loads(inv.read_text(encoding="utf-8"))
        res_path = inv.parent / "outcomes.json"
        res = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else {"executed": False, "runs": 0, "recommendations": []}
        rel = inv.parent.relative_to(ROOT / "evidence").as_posix()
        sie = rec["sie"]["summary"]
        actions = sorted({r["action"] for r in res["recommendations"] if r.get("issue")})
        persp = rec["perspective"] if inv.parent.name == rec["perspective"] else f"{rec['perspective']} (folder {inv.parent.name})"
        rows.append(f"<tr><td data-label='Investigation'><a href='{_href(rel + '/report.html')}'>{_e(rec['repository'])} "
                    f"#{rec['pr']['number']}</a></td><td data-label='Perspective'>{_e(persp)}</td>"
                    f"<td data-label='Issues'>{len(rec['related'])} related, {len(rec['selected'])} investigated</td>"
                    f"<td data-label='Executed'>{_e(str(res['runs']) + ' runs' if res['executed'] else 'not executed')}</td>"
                    f"<td data-label='SIE'>{sie['calls']} calls ({sie['live_requests']} live when recorded, {sie['recorded_reused']} replayed)</td>"
                    f"<td data-label='Recommendations'>{_e('; '.join(actions) or '-')}</td></tr>")
    if not rows:
        return "<p>No V2 investigations recorded.</p>"
    return ("<div class='card'><p>Each dashboard answers whether the issues related to a merged PR can be closed, from "
            "scenarios extracted from the reports and executed on exact commits. These numbers are V2 only and are never "
            "combined with the V1 results above.</p><div class=scroll><table class=runs><tr><th>Investigation</th><th>Perspective</th>"
            "<th>Issues</th><th>Executed</th><th>SIE</th><th>Recommendations</th></tr>" + "".join(rows) + "</table></div></div>")


def render(data: dict) -> str:
    m, c = data["metrics"], data["comparison"]
    sections = [
        ("results", "Results at a glance", "Generated from committed evidence by <code>python benchmarks/evaluate.py index</code>.",
         _kpis(m, c) + "<div class='card'><p class='label'>Verdicts</p>" + _legend() + "</div>"),
        ("v2", "V2 investigations: can we close this issue?", "Separate from the V1 results.", _v2()),
        ("how", "How it works", "", _how_it_works()),
        ("featured", "Featured cases", "Three runs that show a refusal, an SIE-led success and a holdout in a second ecosystem.",
         _featured(data)),
        ("retry", "Guided retry: when a test proves nothing", "", _retry(data)),
        ("verifiers", "Verifier comparison", "Regression Replay against a plain red-to-green check on the same recorded runs.",
         _verifiers(c)),
        ("selection", "Test selection and SIE usage", "", _selection(m)),
        ("blocked", "Blocked action", "What happens when the agent asks for something outside its scope.", _blocked(data)),
        ("limitations", "Limitations", "", _limitations(m)),
        ("runs", "Every run", "Each row links to its full report and the raw records behind it.", _all_runs(data)),
    ]
    toc = "".join(f"<a href='#{sid}'>{_e(title)}</a>" for sid, title, _, _ in sections)
    body = "".join(f"<section id='{sid}' aria-labelledby='{sid}-h'><h2 id='{sid}-h'>{_e(title)}</h2>"
                   f"{f'<p class=sub>{sub}</p>' if sub else ''}{content}</section>" for sid, title, sub, content in sections)
    head = ("<div class='top'><div><p class='eyebrow'>Regression Replay · evidence overview</p>"
            "<h1>Would the fix's test have caught the bug?</h1>"
            "<p class='lead'>Regression Replay takes a bug claim and two commits, finds and ranks the existing tests, asks a person to"
            " approve the exact plan, and replays the identical test before and after the fix in isolated containers.</p>"
            "<p class='sub'>A test that turns from red to green is not enough: the baseline has to fail for the reported reason."
            " This page and every report it links to are static files rendered from the committed run records.</p></div>"
            "<button class='theme' id='theme' type='button' aria-label='Switch colour theme'>Theme: auto</button></div>")
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Regression Replay evidence</title>"
            "<meta name='description' content='Offline overview of every Regression Replay run, with links to the full reports and raw evidence.'>"
            f"<style>{CSS}</style></head><body><main>{head}<nav class='toc' aria-label='On this page'>{toc}</nav>{body}"
            "<footer>Static page with no external resources. Open it from a checkout; all links are relative to <code>evidence/</code>.</footer>"
            f"</main><script>{THEME_JS}</script></body></html>\n")


def build(root: Path = ROOT) -> str:
    return render(load_inputs(root))
