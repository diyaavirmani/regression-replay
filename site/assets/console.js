/* Regression Replay console: one calm screen over the recorded evidence, in the landing page's colours.
   Every figure comes from assets/data.js (site/build.py). The router (app.js) calls show() and hide(). */
"use strict";
window.RRConsole = (() => {
  const D = window.RR_DATA;
  const RR = window.RR;
  const root = document.getElementById("console-view");
  if (!D || !RR || !root || !D.landing) return null;
  const esc = RR.esc;
  const href = (u) => esc(RR.safeHref(u));
  const click = D.v2.click;
  const dec = click.decision;
  // the Click decisions come from the 2026-12-12 rerun (the run the README shows) when the build provides it
  const RD = D.landing.click_rerun || null;
  const decs = RD ? RD.issues : dec.issues;
  const dcounts = RD ? RD.counts : dec.counts;
  const dpath = RD ? "landing.click_rerun.counts" : "v2.click.decision.counts";
  const rc = D.recheck;
  const L = D.landing;
  const repo = D.build.repo_url;
  const fig = (path, value) => `<span class="fig" data-figure="${esc(path)}">${esc(String(value))}</span>`;
  const pct = (c, of) => (of ? Math.round((100 * c) / of) : 0);
  const tone = (s) => (/verified_resolution|closure_supported/.test(s) ? "good" : /not_executable|insufficient|not_reproduced/.test(s) ? "muted" : "warn");

  const NAV = [["overview", "Overview"], ["decisions", "Decisions"], ["replays", "Replays"], ["evaluation", "Evaluation"], ["sie", "SIE"]];

  function bar(label, a, b, who) {
    return `<div class="cbar"><div class="cbar-h"><span>${esc(label)}</span><span class="mono">${a.count}/${a.of} <i>vs</i> ${b.count}/${b.of}</span></div>
     <div class="cbar-row"><span class="cbar-k">${esc(who[0])}</span><span class="cbar-t"><i class="rr" data-w="${pct(a.count, a.of)}"></i></span><span class="cbar-v">${pct(a.count, a.of)}%</span></div>
     <div class="cbar-row"><span class="cbar-k">${esc(who[1])}</span><span class="cbar-t"><i class="pl" data-w="${pct(b.count, b.of)}"></i></span><span class="cbar-v">${pct(b.count, b.of)}%</span></div></div>`;
  }

  const TITLES = { overview: ["Console", "Recorded runs, read-only. Nothing here runs or posts anything."],
    decisions: ["Decisions", "Which Click #" + click.pr.number + " reports can stay closed, and why."],
    replays: ["Replays", "Each recorded replay of a bug report, re-decided offline."],
    evaluation: ["Evaluation", "How often it is fooled, and how often it is too strict."],
    sie: ["Superlinked SIE", "What the SIE models measurably add, and what they cost."] };

  // where the listed decisions come from, and what changed since the archived run the landing chart shows
  function source() {
    if (!RD) return "";
    const changed = RD.changed.map((c) => `#${c.number} was “${esc(c.archived)}”`).join(", ");
    return `<p class="sub">Rerun of ${esc(String(RD.created_at).slice(0, 10))}, <a href="${href(RD.report)}">open its report</a>.${changed ? ` In the archived run of ${esc(String(click.created_at).slice(0, 10))}, ${changed}.` : ""}</p>`;
  }
  // a replay's verdict as recorded, and under the current rules when the offline re-check covers its runs
  const now = (r) => {
    const ids = (r.runs || []).map((x) => x.run_id);
    const atts = rc.attempts.filter((a) => ids.includes(a.run_id));
    if (!atts.length) return null;
    return atts.some((a) => a.recomputed_verdict === "VERIFIED") ? "VERIFIED" : atts.some((a) => a.recomputed_verdict === "UNVERIFIED") ? "UNVERIFIED" : "NOT_DEMONSTRATED";
  };
  const verdicts = (r) => {
    const v = now(r);
    return `<p class="tile-v ${r.verdict === "VERIFIED" ? "good" : "warn"}">${esc(r.verdict.toLowerCase())} <span class="tile-k">as recorded</span></p>${v ? `<p class="tile-v ${v === "VERIFIED" ? "good" : "warn"}">${esc(v.toLowerCase())} <span class="tile-k">rules v${esc(rc.rules.current)}</span></p>` : ""}`;
  };
  function decisionsPage() {
    return `<section class="card a-full" aria-labelledby="c-dec"><h2 id="c-dec">${fig(dpath + ".closure_supported", dcounts.closure_supported)} of ${fig(dpath + ".selected", dcounts.selected)} reports can stay closed</h2>
     ${source()}
     <ul class="clist big-list">${decs.map((d) => `<li><a class="cnum mono" href="${href(d.url)}" rel="noopener">#${d.number}</a><span class="ctitle">${esc(d.title)}</span>
      <span class="chip ${tone(d.status)}">${esc(d.status_label)}</span><span class="cwhy">${esc(d.action)}${d.reasons && d.reasons[0] ? ` <code>${esc(d.reasons[0])}</code>` : ""}</span></li>`).join("")}</ul></section>`;
  }
  function replaysPage() {
    const n = rc.counts;
    const row = (k, x) => `<tr><th scope="row">${k}</th><td>${x.VERIFIED}</td><td>${x.UNVERIFIED}</td><td>${x.NOT_DEMONSTRATED}</td></tr>`;
    return `<div class="tiles big-tiles">${D.replays.items.map((r) => `<section class="card">${verdicts(r)}
      <h2>${esc(r.label)}</h2><p class="sub">${esc(r.claim.issue_title || "")}</p><p class="sub mono">${esc(r.repository)} · ${r.red_to_green ? "red then green" : "no red-to-green"}</p>
      <p class="sub"><a href="${href(r.claim.source_url)}" rel="noopener">The report</a></p></section>`).join("")}</div>
     <section class="card a-full" aria-labelledby="c-rc"><h2 id="c-rc">${fig("recheck.counts.attempts", n.attempts)} attempts, re-decided offline</h2>
      <table class="ctable"><thead><tr><th scope="col">Rules</th><th scope="col">Verified</th><th scope="col">Unverified</th><th scope="col">Not demonstrated</th></tr></thead>
      <tbody>${row("As recorded", n.recorded)}${row("Rules v2", n.recomputed)}${row("Rules v3", n.recomputed_v3)}</tbody></table>
      <p class="sub">Run <code>python benchmarks/recheck.py</code> to recompute every row from the committed evidence.</p></section>`;
  }
  function evaluationPage() {
    const c = rc.controls.attempt_level, v3 = L.v3;
    return `<div class="cgrid two"><section class="card hero-card" aria-labelledby="c-fv2"><h2 id="c-fv2">False verifications on recorded controls</h2>
      <p class="big">${fig("recheck.controls.attempt_level.regression_replay_recorded", c.regression_replay_recorded)}<span class="of"> of ${fig("recheck.controls.attempt_level.of", c.of)}</span></p>
      <p class="sub">A plain red-to-green check called ${c.red_to_green} of ${c.of} fixed.</p></section>
     <section class="card" aria-labelledby="c-run"><h2 id="c-run">Evaluation v3 runs</h2>
      <dl class="kv"><div><dt>Unseen reports</dt><dd>${v3.cases}</dd></div><div><dt>Execution errors</dt><dd>${v3.execution_errors.count}<i>of ${v3.execution_errors.of} side runs</i></dd></div></dl></section></div>
     <section class="card a-full" aria-labelledby="c-ev2"><h2 id="c-ev2">Regression Replay against a plain red-to-green check</h2>
      <div class="bars">${bar("Wrong \u201cfixed\u201d on controls, lower is better", v3.false_verification.rr, v3.false_verification.red_to_green, ["Regression Replay", "Plain red-to-green"])}
      ${bar("Real fixes accepted, higher is better", v3.valid_positives.rr, v3.valid_positives.red_to_green, ["Regression Replay", "Plain red-to-green"])}</div>
      <p class="sub">Safe on controls, too strict on real fixes: without typed proofs in the claim it abstains. Scores from <code>${esc(v3.path)}</code>.</p></section>`;
  }
  function siePage() {
    const s = L.sie;
    return `<div class="cgrid two"><section class="card"><h2>Finding related reports</h2><p class="big">${s.discovery.sie.count}<span class="of">/${s.discovery.sie.of}</span></p><p class="sub">targets in the first 15 with SIE, against ${s.discovery.bm25.count}/${s.discovery.bm25.of} for BM25, over ${s.discovery.cases} cases. ${s.found_only_through_sie} reports were found only through SIE.</p></section>
     <section class="card"><h2>Ranking the right test first</h2><p class="big">${s.ranking.sie.count}<span class="of">/${s.ranking.sie.of}</span></p><p class="sub">tied with BM25 (${s.ranking.bm25.count}/${s.ranking.bm25.of}).</p></section>
     <section class="card"><h2>Choosing the next test after a miss</h2><p class="big">${s.recovery.charged}<span class="of"> credits</span></p><p class="sub">${s.recovery.same_choice ? "Same choice as BM25" : "A different choice from BM25"}, with <code>${esc(s.recovery.model)}</code>.</p></section>
     <section class="card"><h2>Cost of the measurements</h2><p class="big">${s.cost.charged}<span class="of"> credits</span></p><p class="sub">${s.cost.requests} requests, against ${s.cost.estimated} estimated. Development data, small n.</p></section></div>`;
  }

  function render(view) {
    const c = rc.controls.attempt_level;
    const v3 = L.v3;
    const sie = L.sie;
    const rows = decs
      .map((d) => `<li><span class="cnum mono">#${d.number}</span><span class="ctitle">${esc(d.title)}</span><span class="chip ${tone(d.status)}">${esc(d.status_label)}</span></li>`)
      .join("");
    const replays = D.replays.items
      .map((r) => `<div class="tile">${verdicts(r)}<p class="tile-n">${esc(r.label)}</p><p class="tile-s">${r.red_to_green ? "red then green" : "no red-to-green"}</p></div>`)
      .join("");
    root.innerHTML = `<div class="cshell">
 <aside class="cside" aria-label="Console">
  <a class="cbrand" href="#story-top">Regression Replay</a>
  <nav><ul>${NAV.map(([id, t]) => `<li><a href="#console${id === "overview" ? "" : "/" + id}" data-view="${id}"${id === view ? ' aria-current="page"' : ""}>${t}</a></li>`).join("")}</ul></nav>
  <div class="cside-end"><a href="#story-top">Back to the story</a><a href="${href(repo)}" rel="noopener">GitHub</a></div>
 </aside>
 <main class="cmain" id="c-overview" tabindex="-1">
  <header class="chead"><div><h1>${esc(TITLES[view][0])}</h1><p>${esc(TITLES[view][1])}</p></div>
   <span class="cbuild mono">build ${esc(D.build.short || "")}</span></header>
  ${view === "decisions" ? decisionsPage() : view === "replays" ? replaysPage() : view === "evaluation" ? evaluationPage() : view === "sie" ? siePage() : `<div class="cgrid">
   <section class="card hero-card a-hero" aria-labelledby="c-fv"><h2 id="c-fv">False verifications on controls</h2>
    <p class="big">${fig("recheck.controls.attempt_level.regression_replay_recorded", c.regression_replay_recorded)}<span class="of"> of ${fig("recheck.controls.attempt_level.of", c.of)}</span></p>
    <p class="sub">A plain red-to-green check called ${fig("recheck.controls.attempt_level.red_to_green", c.red_to_green)} of ${c.of} fixed.</p></section>
   <section class="card list-card a-dec" id="c-decisions" aria-labelledby="c-dec"><h2 id="c-dec">Click #${esc(click.pr.number)} decisions</h2>
    <p class="sub">${fig(dpath + ".closure_supported", dcounts.closure_supported)} of ${fig(dpath + ".selected", dcounts.selected)} reports can stay closed${RD ? `, rerun of ${esc(String(RD.created_at).slice(0, 10))}` : ""}.</p>
    <ul class="clist">${rows}</ul></section>
   <section class="card a-rep" id="c-replays" aria-labelledby="c-rep"><h2 id="c-rep">Recorded replays</h2>
    <div class="tiles">${replays}</div>
    <p class="sub">${fig("recheck.counts.attempts", rc.counts.attempts)} attempts re-decided offline with <code>python benchmarks/recheck.py</code>.</p></section>
   <section class="card a-eval" id="c-evaluation" aria-labelledby="c-ev"><h2 id="c-ev">Evaluation v3, ${fig("landing.v3.cases", v3.cases)} unseen reports</h2>
    <div class="bars">${bar("Wrong “fixed” on controls, lower is better", v3.false_verification.rr, v3.false_verification.red_to_green, ["Regression Replay", "Plain red-to-green"])}
    ${bar("Real fixes accepted, higher is better", v3.valid_positives.rr, v3.valid_positives.red_to_green, ["Regression Replay", "Plain red-to-green"])}</div>
    <p class="sub">Safe on controls, too strict on real fixes: without typed proofs in the claim it abstains.</p></section>
   <section class="card a-sie" id="c-sie" aria-labelledby="c-si"><h2 id="c-si">Superlinked SIE</h2>
    <dl class="kv"><div><dt>Targets in the first 15</dt><dd>${sie.discovery.sie.count}/${sie.discovery.sie.of} <i>vs BM25 ${sie.discovery.bm25.count}/${sie.discovery.bm25.of}</i></dd></div>
    <div><dt>Right test ranked first</dt><dd>${sie.ranking.sie.count}/${sie.ranking.sie.of} <i>tied with BM25</i></dd></div></dl>
    <p class="sub">Development data, small n.</p></section>
  </div>`}
 </main></div>`;
    root.querySelectorAll(".cbar-t i").forEach((i) => { i.style.width = `${Math.max(i.dataset.w, 1)}%`; });
  }

  return {
    // every route that is not the landing page opens the console; the earlier workspace pages are retired
    matches: () => true,
    show(h) {
      const m = /^console\/([a-z]+)$/.exec(h || "");
      const view = m && TITLES[m[1]] ? m[1] : "overview";
      render(view);
      root.hidden = false;
      document.body.classList.add("on-console");
      document.title = "Regression Replay · Console";
    },
    hide() {
      root.hidden = true;
      document.body.classList.remove("on-console");
    },
  };
})();
