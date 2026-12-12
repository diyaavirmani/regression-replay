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

  function render() {
    const c = rc.controls.attempt_level;
    const v3 = L.v3;
    const sie = L.sie;
    const rows = dec.issues
      .map((d) => `<li><span class="cnum mono">#${d.number}</span><span class="ctitle">${esc(d.title)}</span><span class="chip ${tone(d.status)}">${esc(d.status_label)}</span></li>`)
      .join("");
    const replays = D.replays.items
      .map((r) => `<div class="tile"><p class="tile-v ${r.verdict === "VERIFIED" ? "good" : "warn"}">${esc(r.verdict.toLowerCase())}</p><p class="tile-n">${esc(r.label)}</p><p class="tile-s">${r.red_to_green ? "red then green" : "no red-to-green"}</p></div>`)
      .join("");
    root.innerHTML = `<div class="cshell">
 <aside class="cside" aria-label="Console">
  <a class="cbrand" href="#story-top">Regression Replay</a>
  <nav><ul>${NAV.map(([id, t], i) => `<li><a href="#console" data-to="c-${id}"${i === 0 ? ' aria-current="true"' : ""}>${t}</a></li>`).join("")}</ul></nav>
  <div class="cside-end"><a href="#story-top">Back to the story</a><a href="${href(repo)}" rel="noopener">GitHub</a></div>
 </aside>
 <main class="cmain" id="c-overview" tabindex="-1">
  <header class="chead"><div><h1>Console</h1><p>Recorded runs, read-only. Nothing here runs or posts anything.</p></div>
   <span class="cbuild mono">build ${esc(D.build.short || "")}</span></header>
  <div class="cgrid">
   <section class="card hero-card a-hero" aria-labelledby="c-fv"><h2 id="c-fv">False verifications on controls</h2>
    <p class="big">${fig("recheck.controls.attempt_level.regression_replay_recorded", c.regression_replay_recorded)}<span class="of"> of ${fig("recheck.controls.attempt_level.of", c.of)}</span></p>
    <p class="sub">A plain red-to-green check called ${fig("recheck.controls.attempt_level.red_to_green", c.red_to_green)} of ${c.of} fixed.</p></section>
   <section class="card list-card a-dec" id="c-decisions" aria-labelledby="c-dec"><h2 id="c-dec">Click #${esc(click.pr.number)} decisions</h2>
    <p class="sub">${fig("v2.click.decision.counts.closure_supported", dec.counts.closure_supported)} of ${fig("v2.click.decision.counts.selected", dec.counts.selected)} reports can stay closed.</p>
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
  </div>
 </main></div>`;
    root.querySelectorAll(".cbar-t i").forEach((i) => { i.style.width = `${Math.max(i.dataset.w, 1)}%`; });
    root.querySelectorAll("[data-to]").forEach((a) =>
      a.addEventListener("click", (e) => {
        e.preventDefault();
        root.querySelectorAll("[data-to]").forEach((x) => x.removeAttribute("aria-current"));
        a.setAttribute("aria-current", "true");
        document.getElementById(a.dataset.to).scrollIntoView({ behavior: "smooth", block: "start" });
      }),
    );
  }

  let built = false;
  return {
    // every route that is not the landing page opens the console; the earlier workspace pages are retired
    matches: () => true,
    show() {
      if (!built) { render(); built = true; }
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
