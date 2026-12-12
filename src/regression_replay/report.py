"""Offline evidence reports (JSON, Markdown, HTML) rendered from stored run records only.

The report never decides anything. It re-runs the deterministic verifier over the stored side
records and shows a warning if that disagrees with the stored verdict.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path
from urllib.parse import quote

from .text import md_code, md_text, safe_url
from .models import Candidate, Claim, SideRun
from . import rules_v1
from .plan import AttemptPlan, ReplayPlan
from .verify import ApprovedScope, _identity_problems, decide_under

SYMBOL = {"passed": "✓ PASSED", "failed": "✗ FAILED", "invalid": "! INVALID"}
VERDICT_TEXT = {
    "VERIFIED": "The same test fails on the baseline for the claimed reason and passes on the candidate.",
    "NOT_DEMONSTRATED": "The test passes on both revisions, so it cannot show that the fix changed anything.",
    "STILL_FAILING": "The candidate still shows the reported symptom.",
    "POSSIBLE_REGRESSION": "The baseline passes and the candidate shows the symptom.",
    "UNVERIFIED": "The evidence does not support the claim.",
    "BLOCKED": "The requested operation is outside the permitted scope; nothing ran.",
}
SCORE_NOTE = "Raw reranker relevance scores as returned by the model; they are not probabilities or calibrated confidence."


def _literals(text: str) -> list[str]:
    found = re.findall(r'"([^"]{1,40})"|\'([^\']{1,40})\'', text)
    values = [a or b for a, b in found]
    values += re.findall(r"(?<![\w.])\d+\.\d+|(?<![\w.])\d{3,}(?![\w])", text)
    values += re.findall(r"\$[a-zA-Z]+", text)
    return [v for v in dict.fromkeys(values) if v.strip()]


def _mentions(value: str, text: str) -> bool:
    return re.search(r"(?<![\w.\-$])" + re.escape(value) + r"(?![\w.])", text) is not None


def input_overlap(claim: dict, candidate: dict | None) -> dict:
    """Which literal values of the reported input appear in the selected test's source text.

    Text overlap only: a value written somewhere in a test does not show that the failing assertion exercised it."""
    literals = _literals(claim.get("triggering_input") or "")
    if not literals or candidate is None:
        return {"status": "not assessed", "present": [], "missing": literals,
                "detail": "the claim names no literal input values to compare"}
    text = Candidate.model_validate(candidate).rank_text(limit=10000) + " " + (candidate.get("parameter") or "")
    present = [v for v in literals if _mentions(v, text)]
    missing = [v for v in literals if v not in present]
    if present and not missing:
        status, detail = "all", "the selected test's source mentions every literal value from the reported input: " + ", ".join(present)
    elif present:
        status, detail = "some", f"the selected test's source mentions {', '.join(present)} but not {', '.join(missing)}"
    else:
        status, detail = "none", ("the selected test's source mentions none of the reported input values (" + ", ".join(literals) +
                                  "); a result would concern a related input, not the reported one")
    return {"status": status, "present": present, "missing": missing, "detail": detail}


def observed_failure(runs: list[dict], literals: list[str]) -> dict:
    """What the baseline executions actually show, independent of the test's text."""
    base = [r for r in runs if r["side"] == "baseline"]
    if not base:
        return {"status": "not run", "detail": "the baseline was not executed"}
    problems = [p for r in base for p in r["problems"]]
    if problems:
        return {"status": "invalid", "detail": "the baseline evidence is invalid: " + "; ".join(problems[:3])}
    statuses = {r["status"] for r in base}
    if statuses == {"passed"}:
        return {"status": "no failure", "detail": "the test passed on the baseline, so there is no failure to compare with the claim"}
    if statuses != {"failed"} or len({r["failure_match"] for r in base}) != 1:
        return {"status": "inconsistent", "detail": "the baseline repeats disagree"}
    first = base[0]
    outcome = first["outcome"] or {}
    where = outcome.get("failure_location") or "an unknown location"
    if first["failure_match"]:
        return {"status": "matches claim", "detail": f"every baseline run failed at {where} for the claimed reason: {first['failure_match_reason']}"}
    failing_text = (outcome.get("failing_line") or "") + "\n" + (outcome.get("failure_message") or "")
    named = [v for v in literals if _mentions(v, failing_text)]
    mention = (f"the failing assertion and its message mention {', '.join(named)}" if named
               else "the failing assertion and its message mention none of the reported input values") if literals else ""
    detail = f"every baseline run failed at {where}, but {first['failure_match_reason']}"
    return {"status": "different condition", "detail": detail + (f"; {mention}" if mention else "")}


def verdict_headline(verdict: str, runs: list[dict], identity_problems: list[str]) -> str:
    """One sentence that says what happened, derived from the recorded runs (never from the test's name)."""
    if verdict != "UNVERIFIED":
        return VERDICT_TEXT.get(verdict, verdict)
    if not runs:
        return "No test was executed, so no claim is supported."
    if identity_problems or any(r["problems"] for r in runs):
        return "The evidence is missing, invalid or inconsistent, so no conclusion is possible."
    base = {r["status"] for r in runs if r["side"] == "baseline"}
    cand = {r["status"] for r in runs if r["side"] == "candidate"}
    if base == {"failed"} and cand == {"passed"}:
        return ("The test failed before the fix and passed after it, but the baseline failure concerns a different condition "
                "than the reported bug, so this red-to-green result does not support the claim.")
    if base == {"failed"} and cand == {"failed"}:
        return "Both revisions fail, and the baseline failure does not match the reported symptom."
    if base == {"passed"} and cand == {"failed"}:
        return "The baseline passes and the candidate fails for a reason unrelated to the claim."
    return "The repeated runs do not agree, so no claim is supported."


_ATTEMPT_DIR = re.compile(r"attempt-(\d+)")
_SIDE_DIR = re.compile(r"(baseline|candidate)-(\d+)")


def _side_records(run_dir: Path) -> dict[tuple[int, str, int], Path]:
    """Locate each side record by its position in the run directory, never by a recorded path."""
    found = {}
    for path in sorted(run_dir.glob("attempt-*/*/side.json")):
        a, s = _ATTEMPT_DIR.fullmatch(path.parent.parent.name), _SIDE_DIR.fullmatch(path.parent.name)
        if a and s:
            found[(int(a.group(1)), s.group(1), int(s.group(2)))] = path
    return found


def evidence_links(run_dir: Path, attempt_no: int, run: SideRun, records: dict) -> dict:
    """Links relative to the run directory (where report.html lives), checked against the side record they point to."""
    path = records.get((attempt_no, run.side, run.repeat))
    if path is None:
        return {"status": "missing", "detail": "no side record is present for this run"}
    stored = json.loads(path.read_text(encoding="utf-8"))
    wrong = [k for k in ("side", "repeat", "revision", "selector") if stored.get(k) != getattr(run, k)]
    if wrong:
        return {"status": "mismatch", "detail": "side record disagrees on " + ", ".join(wrong)}
    side_dir = path.parent

    def rel(p: Path) -> str:
        return p.relative_to(run_dir).as_posix()
    links = {"status": "ok", "dir": rel(side_dir), "side_json": rel(path), "junit": []}
    for xml in run.xml_files:
        for found in sorted(side_dir.rglob(xml.get("name", ""))):
            if hashlib.sha256(found.read_bytes()).hexdigest() == xml.get("sha256"):
                links["junit"].append(rel(found))
                break
    for kind in ("stdout", "stderr"):
        for name in (f"{kind}.tail.txt", f"{kind}.txt"):
            if (side_dir / name).exists():
                links[kind] = rel(side_dir / name)
                break
    return links


def sie_selection(plan: dict, attempt: dict, decision: dict, observed: dict, pool_size: int) -> dict | None:
    """What the SIE ranking contributed to an attempt it selected, from the recorded ranking only."""
    if not str(attempt.get("selected_by", "")).startswith("sie"):
        return None
    tried = attempt["attempt"] > 1
    ranking = next((r for r in plan.get("rankings", []) if r["strategy"] == "sie" and bool(r.get("excluded")) == tried), None)
    if ranking is None:
        return None
    usage = ranking.get("usage") or {}
    verdict = decision["verdict"]
    if verdict == "VERIFIED":
        supported = "yes: the baseline failed for the claimed reason and the candidate passed"
    elif observed["status"] == "different condition":
        supported = "no: the selected test ran cleanly, but its baseline failure concerns a different condition than the claim"
    elif verdict == "NOT_DEMONSTRATED":
        supported = "no: the selected test passed on both revisions"
    else:
        supported = "no: " + "; ".join(decision["reasons"][:2])
    return {"engine": "Superlinked Inference Engine", "model": ranking["model"], "discovered": pool_size,
            "ranked": ranking["candidate_count"], "excluded": len(ranking.get("excluded", [])),
            "selected": attempt["candidate_id"],
            "top": [{"rank": e["rank"] + 1, "id": e["candidate_id"], "score": e["score"]} for e in ranking["entries"][:3]],
            "latency_ms": ranking.get("latency_ms"),
            "server_inference_ms": (usage.get("server_timing") or {}).get("X-Inference-Time"),
            "input_tokens": usage.get("input_tokens"), "credits": usage.get("credits_charged"),
            "verdict": verdict, "supported": supported}


def load_run(run_dir: Path) -> dict:
    plan = json.loads((run_dir / "plan.json").read_text(encoding="utf-8")) if (run_dir / "plan.json").exists() else None
    pool = json.loads((run_dir / "pool.json").read_text(encoding="utf-8")) if (run_dir / "pool.json").exists() else {"candidates": []}
    events = [json.loads(x) for x in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()] if (run_dir / "events.jsonl").exists() else []
    audit = [json.loads(x) for x in (run_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()] if (run_dir / "audit.jsonl").exists() else []
    approvals = json.loads((run_dir / "approvals.json").read_text(encoding="utf-8")) if (run_dir / "approvals.json").exists() else []
    attempts = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(run_dir.glob("attempt-*/attempt.json"))]
    blocked = json.loads((run_dir / "blocked.json").read_text(encoding="utf-8")) if (run_dir / "blocked.json").exists() else None
    return {"plan": plan, "pool": pool, "events": events, "audit": audit, "approvals": approvals,
            "attempts": attempts, "blocked": blocked, "run_id": run_dir.name}


def _approved_source(run_dir: Path, sha256: str) -> str | None:
    """The approved test source when the run folder keeps it (``sources/<sha256>.<ext>``) and it hashes to ``sha256``."""
    from .models import digest

    for path in sorted((run_dir / "sources").glob(f"{sha256}.*")) if (run_dir / "sources").is_dir() else []:
        text = path.read_bytes().decode("utf-8")
        if digest(text) == sha256:
            return text
    return None


def summarise(run_dir: Path) -> dict:
    data = load_run(run_dir)
    plan = data["plan"]
    by_id = {c["id"]: c for c in data["pool"].get("candidates", [])}
    state = data["events"][-1]["state"] if data["events"] else "RECEIVED"
    records = _side_records(run_dir)
    pool_size = len(data["pool"].get("candidates", []))
    attempts = []
    for record in data["attempts"]:
        runs = [SideRun.model_validate(r) for r in record["runs"]]
        claim = Claim.model_validate(plan["claim"])
        stored = record["decision"]
        # Re-check the stored verdict with the rules it was recorded under; a record never changes its own verdict.
        if stored.get("rules", rules_v1.RULES) == rules_v1.RULES:
            recheck = rules_v1.decide(claim, runs)
        else:
            attempt_plan = next((a for a in plan.get("attempts", []) if a["attempt"] == record["attempt"]["attempt"]), None)
            # rules v3 read the approved test source; a run folder may hold it content-addressed under sources/
            source = _approved_source(run_dir, attempt_plan["test_file_sha256"]) if attempt_plan else None
            scope = ApprovedScope.from_plan(ReplayPlan.model_validate(plan), AttemptPlan.model_validate(attempt_plan),
                                            test_source=source) if attempt_plan else None
            recheck = decide_under(stored["rules"], claim, runs, scope)
        number = record["attempt"]["attempt"]
        candidate = by_id.get(record["attempt"]["candidate_id"])
        run_rows = [{"side": r.side, "repeat": r.repeat, "status": r.status, "revision": r.revision,
                     "exit_code": r.exit_code, "duration_s": r.duration_s, "test_file_sha256": r.test_file_sha256,
                     "started_at": r.started_at, "problems": r.problems, "failure_match": r.failure_match,
                     "failure_match_reason": r.failure_match_reason, "imported_module": r.imported_module,
                     # older records have no assertion evidence; leave the key out so their reports stay identical
                     "outcome": r.outcomes[0].model_dump(exclude={"assertion"} if r.outcomes[0].assertion is None else None)
                     if r.outcomes else None,
                     "evidence": evidence_links(run_dir, number, r, records), "xml_files": r.xml_files} for r in runs]
        overlap = input_overlap(plan["claim"], candidate)
        observed = observed_failure(run_rows, overlap["present"] + overlap["missing"])
        attempts.append({
            "attempt": record["attempt"], "decision": stored, "consistent": recheck.verdict == stored["verdict"],
            "overlap": overlap, "observed": observed,
            "headline": verdict_headline(stored["verdict"], run_rows, _identity_problems(runs)),
            "sie": sie_selection(plan, record["attempt"], stored, observed, pool_size),
            "runs": run_rows})
    final = attempts[-1]["decision"]["verdict"] if attempts else (state if state in VERDICT_TEXT else None)
    headline = attempts[-1]["headline"] if attempts else VERDICT_TEXT.get(final or "", "")
    return {"run_id": data["run_id"], "state": state, "final_verdict": final, "headline": headline, "plan": plan,
            "attempts": attempts, "approvals": data["approvals"], "events": data["events"], "audit": data["audit"],
            "blocked": data["blocked"], "pool_size": pool_size, "candidates": by_id}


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
    (run_dir / "report.json").write_text(json.dumps(summary_out, indent=2, default=str), encoding="utf-8", newline="\n")
    (run_dir / "report.md").write_text(render_markdown(summary_out), encoding="utf-8", newline="\n")
    (run_dir / "report.html").write_text(render_html(summary_out), encoding="utf-8", newline="\n")
    if index:  # local runs only; exported evidence bundles carry no history database
        from .history import record
        record(run_dir, summary_out)
    return {"json": str(run_dir / "report.json"), "markdown": str(run_dir / "report.md"), "html": str(run_dir / "report.html")}


def _count(value) -> str:
    return f"{value:,}" if isinstance(value, int) else str(value if value is not None else "not reported")


def _short(sha: str | None) -> str:
    return (sha or "")[:10]


def _md_links(ev: dict) -> str:
    if ev.get("status") != "ok":
        return md_text(ev.get("detail", "no evidence"))
    parts = [f"[side.json]({quote(ev['side_json'])})"]
    parts += [f"[JUnit XML]({quote(x)})" for x in ev["junit"]]
    if ev.get("stdout"):
        parts.append(f"[stdout]({quote(ev['stdout'])})")
    return " · ".join(parts)


def render_markdown(s: dict) -> str:
    """Markdown report. Text that comes from reports, repositories or test output is escaped (md_text, md_code)
    so it cannot add links, HTML, table cells or headings."""
    plan = s["plan"]
    if plan is None:
        return f"# Regression Replay {md_text(s['run_id'])}\n\nState: {md_text(s['state'])}\n"
    source = plan["claim"]["source_url"]
    lines = [f"# Regression Replay: {md_text(plan['repository'])}", "",
             f"**Verdict: {md_text(s['final_verdict'] or s['state'])}**. {md_text(s.get('headline', ''))}", "",
             f"- Claim: {md_text(plan['claim']['observable_assertion'])}",
             f"- Source: {safe_url(source) or md_code(source)}",
             f"- Baseline: {md_code(plan['baseline'])}", f"- Candidate: {md_code(plan['candidate'])}",
             f"- Candidate pool: {s['pool_size']} tests; primary ranking: {md_text(plan['primary_strategy'])}", ""]
    for a in s["attempts"]:
        att, dec = a["attempt"], a["decision"]
        lines += [f"## Attempt {att['attempt']}: {md_text(dec['verdict'])}", "", md_text(a["headline"]), "",
                  f"- Test: {md_code(att['selector'])} ({'guided, ' if att['guided'] else ''}{md_text(att['selection_reason'])})",
                  f"- Test file sha256: {md_code(att['test_file_sha256'])}",
                  "- Overlays: " + (", ".join(f"{md_text(o['kind'])} {md_text(o['path'])} ({md_text(o['sha256'][:12])})"
                                              for o in att["overlays"]) or "none"),
                  "", "| Evidence step | Finding |", "|---|---|",
                  f"| Text overlap ({md_text(a['overlap']['status'])}) | {md_text(a['overlap']['detail'])}. Text overlap alone does not show the input was exercised. |",
                  f"| Observed failure ({md_text(a['observed']['status'])}) | {md_text(a['observed']['detail'])} |",
                  f"| Verdict | **{md_text(dec['verdict'])}** |", ""]
        if a.get("sie"):
            sie = a["sie"]
            lines += [f"**{md_text(sie['engine'])}** ({md_code(sie['model'])}) ranked {sie['ranked']} of {sie['discovered']} discovered tests"
                      f" in {sie['latency_ms']} ms ({_count(sie['input_tokens'])} input tokens, {_count(sie['credits'])} credits). {SCORE_NOTE}", "",
                      "| Rank | Test | Raw score |", "|---|---|---|",
                      *[f"| {e['rank']} | {md_code(e['id'])} | {e['score']} |" for e in sie["top"]],
                      "", f"Execution evidence supported the selection: {md_text(sie['supported'])}.", ""]
        lines += ["| Side | Run | Result | Exit | Duration | Failure | Evidence |", "|---|---|---|---|---|---|---|"]
        for r in a["runs"]:
            o = r["outcome"] or {}
            failure = (o.get("failure_type") or "") + (f" at {o.get('failure_location')}" if o.get("failure_location") else "")
            lines.append(f"| {md_text(r['side'])} {md_code(_short(r['revision']))} | {r['repeat']} | {SYMBOL[r['status']]} | {r['exit_code']} | "
                         f"{r['duration_s']} s | {md_text(failure) or '-'} | {_md_links(r['evidence'])} |")
        lines += ["", "Reasons: " + "; ".join(md_text(x) for x in dec["reasons"]), ""]
        if dec["proves"]:
            lines += ["**What this proves**", *[f"- {md_text(p)}" for p in dec["proves"]], ""]
        if dec.get("proof"):  # rules v3: each step with its evidence, observed value and reason
            lines += [f"**Proof chain (rules {md_text(dec.get('rules', '?'))})**",
                      *[f"- {md_text(x['step'])}: {md_text(x['status'])}. {md_text(x['reason'])}"
                        + (f" Observed: {md_text(x['observed'])}." if x.get("observed") else "")
                        + f" Evidence: {md_text(x['evidence'])}." for x in dec["proof"]], ""]
        lines += ["**What remains unverified**", *[f"- {md_text(p)}" for p in dec["does_not_prove"]], "",
                  f"Next action: {md_text(dec['next_action'])}", ""]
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
.chip{display:inline-block;font-size:12px;font-weight:600;padding:2px 8px;border-radius:999px;white-space:nowrap}
.chip.neutral{background:var(--code);color:var(--muted)}
.step{display:grid;grid-template-columns:150px 170px 1fr;gap:6px 14px;padding:8px 0;border-top:1px solid var(--line)}
.step:first-of-type{border-top:0}.step-name{font-weight:600}
@media (max-width:760px){.step{grid-template-columns:1fr}}
.sie{border-left:3px solid var(--accent)}tr.selected td{font-weight:700}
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


def _html_links(ev: dict) -> str:
    if ev.get("status") != "ok":
        return f'<span class="badge invalid">{_e(ev.get("detail", "no evidence"))}</span>'
    links = [f'<a href="{_e(quote(ev["side_json"]))}">side.json</a>']
    links += [f'<a href="{_e(quote(x))}">JUnit XML</a>' for x in ev["junit"]]
    if ev.get("stdout"):
        links.append(f'<a href="{_e(quote(ev["stdout"]))}">stdout</a>')
    return " · ".join(links)


STEP_CLASS = {"all": "neutral", "some": "neutral", "none": "neutral", "not assessed": "neutral",
              "matches claim": "VERIFIED", "different condition": "UNVERIFIED", "no failure": "NOT_DEMONSTRATED",
              "invalid": "UNVERIFIED", "inconsistent": "UNVERIFIED", "not run": "neutral"}


def _evidence_chain(a: dict) -> str:
    dec = a["decision"]
    rows = [("Text overlap", a["overlap"]["status"], a["overlap"]["detail"] +
             ". Text in a test does not show that its failing assertion exercised this input."),
            ("Observed failure", a["observed"]["status"], a["observed"]["detail"]),
            ("Verdict", dec["verdict"], a["headline"])]
    body = "".join(f"<div class='step'><div class='step-name'>{_e(name)}</div>"
                   f"<div><span class='chip {_e(STEP_CLASS.get(status, status))}'>{_e(status)}</span></div>"
                   f"<div class='step-detail'>{_e(detail)}</div></div>" for name, status, detail in rows)
    return f"<div class='panel chain'><h3>Evidence chain</h3>{body}</div>"


def _sie_panel(sie: dict) -> str:
    rows = "".join(f"<tr{' class=selected' if e['id'] == sie['selected'] else ''}><td>{e['rank']}</td>"
                   f"<td class='mono'>{_e(e['id'])}</td><td class='mono'>{_e(e['score'])}</td></tr>" for e in sie["top"])
    facts = [("Model", f"<code>{_e(sie['model'])}</code>"),
             ("Candidates", f"{_e(sie['discovered'])} discovered · {_e(sie['ranked'])} ranked" +
              (f" ({_e(sie['excluded'])} already tried excluded)" if sie["excluded"] else "")),
             ("Latency", f"{_e(sie['latency_ms'])} ms round trip" +
              (f" · {_e(sie['server_inference_ms'])} ms inference" if sie.get("server_inference_ms") else "")),
             ("Usage", f"{_e(_count(sie['input_tokens']))} input tokens · {_e(_count(sie['credits']))} credits"),
             ("Verification", f"<span class='badge {_e(sie['verdict'])}'>{_e(sie['verdict'])}</span>"),
             ("Execution evidence supported the selection", _e(sie["supported"]))]
    dl = "".join(f"<dt>{name}</dt><dd>{value}</dd>" for name, value in facts)
    return (f"<div class='panel sie'><h3>Selected by the {_e(sie['engine'])}</h3><dl class='meta'>{dl}</dl>"
            f"<table><thead><tr><th>Rank</th><th>Top candidates</th><th>Raw score</th></tr></thead><tbody>{rows}</tbody></table>"
            f"<p class='muted'>{_e(SCORE_NOTE)}</p></div>")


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
                     f'{_html_links(r["evidence"])}</span></p>')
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
                    f"<div><p>{_e(s.get('headline') or VERDICT_TEXT.get(verdict, 'In progress: ' + s['state']))}</p>"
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
                        f"<p class='muted'>{'Guided (chosen by the operator): ' if att['guided'] else 'Chosen by the agent: '}"
                        f"{_e(att['selection_reason'])} · test sha256 <code>{_e(att['test_file_sha256'][:16])}</code> on both sides</p>")
            body.append(_evidence_chain(a))
            if a.get("sie"):
                body.append(_sie_panel(a["sie"]))
            body.append("<div class='sides'>" + _side_card(a["runs"], "baseline") + _side_card(a["runs"], "candidate") + "</div>")
            body.append("<div class='two'><div class='panel'><h3>What this proves</h3>" +
                        ("<ul>" + "".join(f"<li>{_e(p)}</li>" for p in dec["proves"]) + "</ul>" if dec["proves"] else "<p class='muted'>Nothing about the claim.</p>") +
                        "</div><div class='panel'><h3>What remains unverified</h3><ul>" +
                        "".join(f"<li>{_e(p)}</li>" for p in dec["does_not_prove"]) + "</ul></div></div>")
            body.append(f"<div class='panel'><h3>Why this verdict</h3><ul>{''.join(f'<li>{_e(r)}</li>' for r in dec['reasons'])}</ul>"
                        f"<p><strong>Recommended reviewer action:</strong> {_e(dec['next_action'])}</p></div>")
            if dec.get("proof"):  # rules v3: each step with its evidence, observed value and reason
                body.append(f"<div class='panel'><h3>Proof chain (rules {_e(dec.get('rules', '?'))})</h3><ul>" + "".join(
                    f"<li><strong>{_e(x['step'])}: {_e(x['status'])}.</strong> {_e(x['reason'])}"
                    + (f" Observed: <code>{_e(x['observed'])}</code>." if x.get("observed") else "")
                    + f" <span class='muted'>Evidence: {_e(x['evidence'])}</span></li>" for x in dec["proof"]) + "</ul></div>")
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
