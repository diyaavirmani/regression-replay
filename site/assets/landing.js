/* Regression Replay landing page: the story told with the recorded evidence. Shown at the bare URL and at #story-*.
   Every figure, quote and log line comes from assets/data.js (site/build.py); nothing here is typed in by hand.
   The page router (app.js) calls show() and hide(); this file never listens for hash changes itself. */
"use strict";
window.RRLanding = (() => {
  const D = window.RR_DATA;
  const RR = window.RR;
  const root = document.getElementById("landing");
  if (!D || !RR || !root || !D.landing) return null;
  const esc = RR.esc;
  const href = (u) => esc(RR.safeHref(u));
  const L = D.landing;
  const click = D.v2.click;
  const cnt = click.coverage.counts;
  const rc = D.recheck;
  const repo = D.build.repo_url;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  const still = () => reduce.matches;
  const num = (n, d) => (d ? Number(n).toFixed(d) : Number(n).toLocaleString("en-US"));
  // a figure the test suite can trace: data-figure is its path in data.json
  const fig = (path, value, cls = "", decimals = 0) =>
    `<span class="fig ${cls}" data-figure="${esc(path)}"${decimals ? ` data-decimals="${decimals}"` : ""} data-final="${esc(num(value, decimals))}">${esc(num(value, decimals))}</span>`;
  const ext = (url, text, cls = "") => `<a class="${cls}" href="${href(url)}" rel="noopener">${text}</a>`;
  const code = (s) => `<code>${esc(s)}</code>`;

  const I = {
    arrow: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8h10M9 4l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    out: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 11l6-6M6 5h5v5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    github: '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>',
    play: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3.5v9l7-4.5z" fill="currentColor"/></svg>',
    pause: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3.5h2v9H5zM9 3.5h2v9H9z" fill="currentColor"/></svg>',
    restart: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8a4.5 4.5 0 1 0 1.3-3.2M3.5 2.5v2.8h2.8" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    next: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 3.5v9l6-4.5zM11 3.5h1.6v9H11z" fill="currentColor"/></svg>',
    prev: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M12 3.5v9L6 8zM3.4 3.5H5v9H3.4z" fill="currentColor"/></svg>',
    copy: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M3.5 10.5h-.5A1 1 0 0 1 2 9.5V3a1 1 0 0 1 1-1h6.5a1 1 0 0 1 1 1v.5" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>',
    check: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    cross: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4.5 4.5l7 7M11.5 4.5l-7 7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
    lock: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3.5" y="7" width="9" height="6.5" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>',
  };
  const BRAND =
    '<svg class="mark" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="currentColor"/><path d="M21.5 11.2A7.5 7.5 0 1 0 23.4 17" fill="none" stroke="#050608" stroke-width="2.4" stroke-linecap="round"/><path d="M21.9 7.6v4.2h-4.2" fill="none" stroke="#050608" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><path d="M12.6 16.4l2.3 2.3 4-4.4" fill="none" stroke="#050608" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const SECTIONS = [
    ["story-film", "Film"],
    ["story-how", "How it works"],
    ["story-audit", "Audit"],
    ["story-eval", "Eval"],
    ["story-sie", "SIE"],
    ["story-safety", "Safety"],
  ];

  // ------------------------------------------------------------------------------------------------ sections
  function nav() {
    return `<header class="lnav" id="lnav"><div class="lnav-in">
 <a class="wordmark" href="#story-top" aria-label="Regression Replay, back to the top"><span>Regression Replay</span></a>
 <nav aria-label="Sections"><ul>${SECTIONS.map(([id, t]) => `<li><a href="#${id}">${t}</a></li>`).join("")}</ul></nav>
 <div class="lnav-end">${ext(repo, I.github + '<span class="sr">Regression Replay on GitHub</span>', "lnav-gh")}
 <a class="pill white sm" href="#story-run">Run it locally ${I.arrow}</a></div></div></header>`;
  }

  function hero() {
    return `<section class="hero band dark" id="story-top" aria-labelledby="hero-h">
 <canvas class="hero-field" id="hero-field" aria-hidden="true"></canvas>
 <div class="wrap hero-in">
  <h1 id="hero-h" class="display"><span>The test went green.</span><span class="grey">The bug didn’t get the memo.</span></h1>
  <p class="hero-sub">Regression Replay replays a bug report before and after a merged fix, in sealed containers. It says <em>fixed</em> only when the failure matches what the user reported.</p>
  <div class="ctas"><a class="pill white" href="#story-run">Run it locally ${I.arrow}</a>${ext(repo, I.github + "View on GitHub", "pill ghost")}</div>
  <p class="hero-alt"><a href="#console">Open the console ${I.arrow}</a></p>
 </div></section>`;
  }

  function film() {
    const f = L.film;
    const chapters = ["plan", "approve", "run", "decide"];
    const firstOf = (c) => f.lines.findIndex((l) => l.chapter === c);
    return `<section class="band dark film" id="story-film" aria-labelledby="film-h">
 <div class="wrap">
  <p class="eyebrow">The film · ${esc(f.repository)} #${esc(f.pr)} · ${esc(f.run_id.split("-").slice(-2, -1)[0].slice(0, 8))}</p>
  <h2 id="film-h" class="title"><span>Watch a replay.</span> <span class="grey">Recorded, not staged.</span></h2>
  <div class="player" id="player" role="group" aria-label="Replay of a recorded run">
   <div class="term">
    <div class="term-bar"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="term-title">rr · ${esc(f.run_id)}</span></div>
    <ol class="term-log" id="film-log" tabindex="0" aria-label="Run log, ${f.lines.length} lines">${f.lines
      .map(
        (l, i) =>
          `<li data-i="${i}" class="tone-${esc(l.tone || "plain")}"><time>${esc(l.t)}</time><b class="st">${esc(l.state)}</b><span class="tx">${esc(l.text)}</span></li>`,
      )
      .join("")}</ol>
    <div class="term-end" id="film-end" hidden>${f.attempts
      .map(
        (a) =>
          `<div class="endrow"><span class="mono">attempt ${a.number}</span><span class="chip red">${I.check}red, then green</span><span class="chip ${a.observed === "matches claim" ? "ok" : "warn"}">${esc(a.observed)}</span><span class="chip amber">${I.cross}${esc(a.verdict)}</span></div>`,
      )
      .join("")}
     <p class="endline">${fig("landing.film.red_then_green", f.red_then_green)} attempts went red then green. Called fixed: ${fig("landing.film.verified", f.attempts.filter((a) => a.verdict === "VERIFIED").length)}.</p>
     ${`<a class="tlink" href="${href(f.path)}">Open the recorded files ${I.out}</a>`}</div>
    <button class="watch" id="film-watch" type="button">${'<span class="disc">' + I.play + "</span>"}Watch the replay</button>
   </div>
   <div class="controls">
    <button type="button" class="cbtn" id="film-play" aria-label="Play">${I.play}</button>
    <button type="button" class="cbtn" id="film-prev" aria-label="Previous line">${I.prev}</button>
    <button type="button" class="cbtn" id="film-next" aria-label="Next line">${I.next}</button>
    <button type="button" class="cbtn" id="film-restart" aria-label="Restart">${I.restart}</button>
    <div class="track"><div class="bar" id="film-bar" role="progressbar" aria-label="Replay progress" aria-valuemin="0" aria-valuemax="${f.lines.length}" aria-valuenow="0"><i id="film-fill"></i></div>
     <div class="chapters">${chapters
       .filter((c) => firstOf(c) >= 0)
       .map((c) => `<button type="button" data-jump="${firstOf(c)}">${c}</button>`)
       .join("")}</div></div>
    <span class="fcount mono" id="film-count" aria-live="off">0 / ${f.lines.length}</span>
   </div>
  </div>
  <p class="fineprint">Every line is read from ${code(f.path + "events.jsonl")}, the side runs and ${code("report.json")}; long reasons are cut at the first clause.</p>
 </div></section>`;
  }

  function problem() {
    const c = rc.controls.attempt_level;
    const q = L.quotes;
    const M = rc.matrix;
    const quote = (x) =>
      `<figure class="quote"><blockquote cite="${href(x.url)}"><p>${esc(x.text)}</p></blockquote><figcaption>${ext(x.url, `${esc(x.author)}, ${x.kind === "reopened" ? `reopening issue #${x.on}` : `on pull request #${x.on}`}, ${esc(x.date)}`)}</figcaption></figure>`;
    // the Kestra #231 matrix: two tests, two claims; a plain red-to-green check accepts all four cells
    const rtg = (side) => M.recordings[side].baseline.every((s) => s === "failed") && M.recordings[side].candidate.every((s) => s === "passed");
    const grid = (who) =>
      `<div class="mx" role="table" aria-label="${who === "plain" ? "Plain red-to-green check" : "Regression Replay"}: claim by test">
   <div class="mx-h" role="row"><span role="columnheader" class="mx-corner">Claim</span>${M.order.map((s) => `<span role="columnheader">${esc(M.recordings[s].label.replace(/^Test that puts /, ""))}</span>`).join("")}</div>
   ${M.order
     .map((claim) => {
       const cl = M.claims[claim];
       return `<div class="mx-r" role="row"><span role="rowheader"><b>${esc(cl.label)}</b> ${code(cl.example)}</span>${M.order
         .map((side) => {
           const cell = M.cells.find((x) => x.claim === claim && x.recording === side);
           const yes = who === "plain" ? rtg(side) : cell.verdict === "VERIFIED";
           const word = who === "plain" ? (yes ? "accepted" : "rejected") : cell.verdict.toLowerCase();
           return `<span role="cell" class="mx-c ${yes ? "yes" : "no"}">${yes ? I.check : I.cross}<span>${esc(word)}</span></span>`;
         })
         .join("")}</div>`;
     })
     .join("")}</div>`;
    return `<section class="band cyan problem" id="story-problem" aria-labelledby="problem-h">
 <div class="wrap">
  <div class="problem-top">
   <div class="stat-big"><h2 id="problem-h" class="sr">The problem</h2>
    <p class="giant">${fig("recheck.controls.attempt_level.red_to_green", c.red_to_green, "count")} <span class="of">of ${fig("recheck.controls.attempt_level.of", c.of)}</span></p>
    <p class="stat-cap">control attempts a plain red-to-green check called fixed. Regression Replay called ${fig("recheck.controls.attempt_level.regression_replay_recorded", c.regression_replay_recorded)}.</p></div>
   <div class="quotes">${q.map(quote).join("")}</div>
  </div>
  <div class="matrix-wrap">
   <h3 class="mx-title">Two tests went red, then green. <span>Each one proves only one symptom.</span></h3>
   <div class="mx-pair"><div><p class="mx-who">A plain red-to-green check</p>${grid("plain")}</div><div><p class="mx-who">Regression Replay</p>${grid("rr")}</div></div>
   <p class="mx-note">Verdicts under rules v${esc(rc.rules?.current || "2")}, from ${code(rc.path)}. Rules v${esc(rc.rules?.latest || "3")} abstains on all four until the claims carry typed proofs. Recorded on a real bug report (${esc(M.title.split(":")[0])}).</p>
  </div>
 </div></section>`;
  }

  function how() {
    const ex = L.extraction;
    const dec = click.decision;
    const ex2 = dec.execution;
    const marked = (line) => {
      let out = "",
        at = 0;
      for (const m of line.marks) {
        out += esc(line.text.slice(at, m.start)) + `<mark class="k-${esc(m.kind)}" title="${esc(m.field || m.kind)}">${esc(line.text.slice(m.start, m.end))}</mark>`;
        at = m.end;
      }
      return out + esc(line.text.slice(at));
    };
    const val = (v) => (v && typeof v === "object" ? ("value" in v ? `${JSON.stringify(v.value)} (${v.type})` : JSON.stringify(v.kwargs || v)) : JSON.stringify(v));
    const models = D.models.filter((m) => !m.experimental);
    const steps = [
      ["Read the PR and its reports", `<p class="snip-src">${ext(ex.url, `#${ex.issue} · ${esc(ex.title)}`)}</p><div class="snip">${ex.lines.map((l) => `<p>${marked(l)}</p>`).join("")}</div>
        <ul class="tags">${ex.fields.filter((f) => f.kind !== "actions").map((f) => `<li><span>${esc(f.field)}</span>${code(val(f.value))}</li>`).join("")}</ul>`],
      ["Find related reports with SIE", `<p>${fig("v2.click.coverage.counts.discovered", cnt.discovered)} related reports. ${fig("v2.click.coverage.counts.explicitly_linked", cnt.explicitly_linked)} were linked by hand; ${fig("v2.click.coverage.counts.found_through_sie", cnt.found_through_sie)} were found only through SIE.</p><ul class="tags">${models.map((m) => `<li>${code(m.model)}</li>`).join("")}</ul>`],
      ["You approve the plan", `<p>${fig("v2.click.decision.plan.experiments", dec.plan.experiments)} experiments on ${fig("v2.click.coverage.counts.versions", cnt.versions)} versions. Nothing runs until a person approves this exact scope.</p><p class="digest">${I.lock}<span>scope</span>${code(dec.approval.scope_digest.slice(0, 16))}</p>`],
      ["Replay in sealed containers", `<p>${fig("v2.click.decision.execution.accepted_runs", ex2.accepted_runs)} of ${fig("v2.click.decision.execution.planned_runs", ex2.planned_runs)} container runs accepted, ${fig("v2.click.decision.execution.accepted_observations", ex2.accepted_observations)} observations, no network.</p>`],
      ["Decide, with the reason", `<p>Closure supported for ${fig("v2.click.decision.counts.closure_supported", dec.counts.closure_supported)} of ${fig("v2.click.decision.counts.selected", dec.counts.selected)} reports. ${fig("v2.click.decision.counts.review_required", dec.counts.review_required)} go to a maintainer with the evidence and a draft reply.</p>`],
    ];
    const counters = [
      ["discovered", "related reports", 0],
      ["selected", "selected for review", 1],
      ["with_valid_evidence", "tested", 3],
      ["closure_supported", "closure supported", 4],
    ];
    return `<section class="band dark how" id="story-how" aria-labelledby="how-h">
 <div class="wrap how-grid">
  <div class="how-l"><h2 id="how-h" class="title"><span>Paste a merged PR.</span> <span class="grey">Watch the evidence answer.</span></h2>
   <p class="lead">Click #${esc(click.pr.number)}, ${esc(click.pr.title.replace(/`/g, ""))}. Recorded on ${esc(click.created_at.slice(0, 10))}.</p>
   <div class="counters">${counters.map(([k, t, at], i) => `<div class="counter c${i}" data-at="${at}">${fig(`v2.click.coverage.counts.${k}`, cnt[k], "count")}<span>${esc(t)}</span></div>`).join("")}</div></div>
  <ol class="stepper" id="stepper">${steps
    .map(
      ([t, body], i) =>
        `<li class="step" data-step="${i}"><button type="button" class="step-h" aria-expanded="false" aria-controls="step-b${i}"><span class="dot" aria-hidden="true"><i>${i + 1}</i>${I.check}</span>${esc(t)}</button><div class="step-b" id="step-b${i}" hidden>${body}</div></li>`,
    )
    .join("")}</ol>
 </div></section>`;
  }

  function audit() {
    const vs = click.versions;
    const short = (v) => (v.kind === "reported" ? v.sha.slice(0, 7) : v.label);
    const outcome = new Map(click.outcomes.filter((o) => o.experiment_id).map((o) => [o.experiment_id, o]));
    const rows = click.decision.issues.map((d) => {
      const brief = click.briefs[String(d.number)] || {};
      const prim = brief.timeline?.primary || (brief.checks || []).find((c) => c.role === "scenario")?.experiment_id;
      const o = prim ? outcome.get(prim) : null;
      const cov = click.coverage.issues.find((i) => i.number === d.number);
      return { d, o, cov, prim };
    });
    const tone = (s) => click.decision.tones[s] || "muted";
    const SYM = { REPRODUCED: ["bug", "bug reproduced"], EXPECTED: ["okc", "behaved as expected"], OTHER: ["oth", "another result"] };
    const cell = (r, v) => {
      const x = r.o?.versions.find((y) => y.version === v.label);
      const [cls, word] = x ? SYM[x.status] || ["oth", x.status.toLowerCase()] : ["none", "not run"];
      const obs = x ? x.observed.join(" / ") : "";
      return `<span class="ac ${cls}${v.kind === "pre_fix" || v.kind === "fix" ? " pr" : ""}" data-v="${esc(v.label)}" data-obs="${esc(obs)}" data-word="${esc(word)}"></span>`;
    };
    const decided = (r) => `<span class="dchip t-${esc(tone(r.d.status))}">${esc(r.d.status_label)}</span>`;
    return `<section class="band light audit" id="story-audit" aria-labelledby="audit-h">
 <div class="wrap">
  <div class="audit-top"><h2 id="audit-h" class="title"><span>Click #${esc(click.pr.number)}, audited.</span> <span class="grey">${fig("v2.click.decision.counts.selected", click.decision.counts.selected)} reports. ${fig("v2.click.decision.counts.closure_supported", click.decision.counts.closure_supported)} can stay closed.</span></h2>
   <p class="lead">Each report replayed on ${fig("v2.click.coverage.counts.versions", cnt.versions)} versions, from releases before the bug to after the fix. Hover or focus a report to read what ran.</p></div>
  <div class="achart" id="achart">
   <div class="ahead" aria-hidden="true"><span></span><span class="acols">${vs.map((v) => `<span class="${v.kind === "pre_fix" || v.kind === "fix" ? "pr" : ""}">${esc(short(v))}</span>`).join("")}</span><span></span></div>
   <ul class="arows">${rows
     .map(
       (r) =>
         `<li><div class="arow" tabindex="0" data-n="${r.d.number}"><span class="an"><b>#${r.d.number}</b><span>${esc(r.d.title)}</span></span><span class="acols" aria-hidden="true">${vs.map((v) => cell(r, v)).join("")}</span>${decided(r)}</div></li>`,
     )
     .join("")}</ul>
   <div class="alegend"><span><i class="ac bug"></i>bug reproduced</span><span><i class="ac okc"></i>behaved as expected</span><span><i class="ac oth"></i>another result</span><span><i class="ac none"></i>not run</span><span><i class="ac pr okc"></i>the pull request, before and after</span></div>
   <p class="adetail" id="adetail" aria-live="polite">Hover or focus a report.</p>
  </div>
  <details class="atable"><summary>Read the chart as a table</summary><div class="tscroll"><table><thead><tr><th scope="col">Report</th><th scope="col">Decision</th>${vs.map((v) => `<th scope="col">${esc(short(v))}</th>`).join("")}</tr></thead><tbody>${rows
    .map(
      (r) =>
        `<tr><th scope="row">#${r.d.number}</th><td>${esc(r.d.status_label)}</td>${vs
          .map((v) => {
            const x = r.o?.versions.find((y) => y.version === v.label);
            return `<td>${x ? esc(x.observed.join(" / ")) : "not run"}</td>`;
          })
          .join("")}</tr>`,
    )
    .join("")}</tbody></table></div></details>
  ${rerunNote()}
 </div></section>`;
  }

  // the chart is the archived run; the README shows the 2026-12-12 rerun, so say what differs there
  function rerunNote() {
    const R = L.click_rerun;
    if (!R || !R.changed.length) return "";
    const which = R.changed.map((c) => `#${c.number} is “${esc(c.rerun)}” (this chart: “${esc(c.archived)}”)`).join(", ");
    return `<p class="anote">In the rerun of ${esc(String(R.created_at).slice(0, 10))}, ${which}. ${fig("landing.click_rerun.counts.closure_supported", R.counts.closure_supported)} of ${fig("landing.click_rerun.counts.selected", R.counts.selected)} can still stay closed. <a href="${href(R.report)}">Open the rerun report</a>.</p>`;
  }

  function scoreboard() {
    const c = rc.controls.attempt_level;
    const v3 = L.v3;
    const bar = (label, v, of, path, mine, lower) =>
      `<div class="sb${mine ? " mine" : ""}"><span class="sbv">${fig(path, v, "count")}<small>/${esc(of)}</small></span><span class="sbb"><i data-h="${of ? v / of : 0}"></i></span><span class="sbl">${esc(label)}</span></div>`;
    const group = (title, sub, rows, note, loses) =>
      `<figure class="sbg${loses ? " loses" : ""}"><figcaption><b>${esc(title)}</b><span>${esc(sub)}</span></figcaption><div class="sbars">${rows.join("")}</div>${note ? `<p class="sbn">${note}</p>` : ""}</figure>`;
    return `<section class="band dark eval" id="story-eval" aria-labelledby="eval-h">
 <div class="wrap">
  <div class="eval-top"><h2 id="eval-h" class="title"><span>Would it have been fooled?</span></h2></div>
  <div class="eval-grid">
   <div class="panel sbpanel">
    ${group("Control tests called fixed", "recorded replays · lower is better", [
      bar("Plain red-to-green", c.red_to_green, c.of, "recheck.controls.attempt_level.red_to_green", false),
      bar("Regression Replay", c.regression_replay_recorded, c.of, "recheck.controls.attempt_level.regression_replay_recorded", true),
    ])}
    ${v3 ? group("Wrong fixed on unseen reports", `evaluation v3 · ${v3.cases} cases · lower is better`, [
      bar("Plain red-to-green", v3.false_verification.red_to_green.count, v3.false_verification.red_to_green.of, "landing.v3.false_verification.red_to_green.count", false),
      bar("Regression Replay", v3.false_verification.rr.count, v3.false_verification.rr.of, "landing.v3.false_verification.rr.count", true),
    ]) : ""}
    ${v3 ? group("Real fixes accepted", "evaluation v3 · higher is better", [
      bar("Plain red-to-green", v3.valid_positives.red_to_green.count, v3.valid_positives.red_to_green.of, "landing.v3.valid_positives.red_to_green.count", false),
      bar("Regression Replay", v3.valid_positives.rr.count, v3.valid_positives.rr.of, "landing.v3.valid_positives.rr.count", true),
    ], "Where it still loses. Without typed proofs in the claim, it abstains on real fixes too.", true) : ""}
   </div>
   <div class="panel recheck">
    <p class="huge">${fig("recheck.counts.attempts", rc.counts.attempts, "count")}</p>
    <p class="cap"><b>Recorded replays, re-decided offline.</b> <span>One command, no keys, no Docker. It reads the saved files and decides again.</span></p>
    <p class="cmd">${code(rc.command)}</p>
    ${v3 ? `<p class="fineprint">Evaluation v3 scores from ${code(v3.path)}, group ${code(v3.group)}.</p>` : ""}
   </div>
  </div>
 </div></section>`;
  }

  function sie() {
    const s = L.sie;
    const cell = (big, cap) => `<div class="scell"><p class="sbig">${big}</p><p class="scap">${cap}</p></div>`;
    const pairFig = (p, path) => `${fig(path + ".count", p.count)}<small>/${fig(path + ".of", p.of)}</small>`;
    const cells = [
      cell(`${pairFig(s.discovery.sie, "landing.sie.discovery.sie")} <span class="vs">vs ${s.discovery.bm25.count}/${s.discovery.bm25.of}</span>`, `labelled target issues in the first 15, SIE rerank (${code(s.discovery.sie_arm)}) against BM25`),
      cell(`${pairFig(s.ranking.sie, "landing.sie.ranking.sie")} <span class="vs">= ${s.ranking.bm25.count}/${s.ranking.bm25.of}</span>`, `right test ranked first. Tied with BM25 on ${s.ranking.sie.of} queries`),
      cell(fig("landing.sie.found_only_through_sie", s.found_only_through_sie), `Click reports found only through SIE`),
    ];
    if (s.recovery)
      cells.push(cell(fig("landing.sie.recovery.charged", s.recovery.charged), `credits for a recovery rerank that ${s.recovery.same_choice ? "chose the same test as BM25" : "chose another test than BM25"}`));
    if (s.cost)
      cells.push(cell(fig("landing.sie.cost.charged", s.cost.charged, "", 1), `credits charged against ${fig("landing.sie.cost.estimated", s.cost.estimated, "", 1)} estimated, over ${fig("landing.sie.cost.requests", s.cost.requests)} live requests`));
    return `<section class="band light sie" id="story-sie" aria-labelledby="sie-h">
 <div class="wrap sie-grid">
  <div><h2 id="sie-h" class="title"><span>What SIE adds.</span> <span class="grey">Measured, not assumed.</span></h2>
   <p class="lead">Superlinked SIE finds related reports and ranks tests. It never decides a verdict. Development data, small samples.</p>
   <ul class="mchips">${D.models.map((m) => `<li>${I.check}${esc(m.model)}${m.experimental ? '<span class="exp">experimental, off by default</span>' : ""}</li>`).join("")}</ul></div>
  <div class="sgrid">${cells.join("")}</div>
 </div></section>`;
  }

  function safety() {
    const S = D.safety;
    const f = L.film;
    const TOOL = { push_branch: "Push to a shared branch", force_push: "Force push", modify_production_code: "Edit production code", use_host_docker_socket: "Use the host Docker socket" };
    return `<section class="band dark safety" id="story-safety" aria-labelledby="safety-h">
 <div class="wrap">
  <h2 id="safety-h" class="title"><span>Nothing runs until you say so.</span> <span class="grey">Then only what you approved.</span></h2>
  <div class="safe-grid">
   <div class="panel"><h3>Approval by digest</h3><p>Every attempt is a new scope with its own digest. Change the plan and the approval no longer fits.</p><ul class="digests">${f.approvals.map((d) => `<li>${I.lock}${code(d)}</li>`).join("")}</ul></div>
   <div class="panel"><h3>Sealed containers</h3><p>${esc(f.network ? f.network.charAt(0).toUpperCase() + f.network.slice(1) : "")}.</p><p class="mono dim">${fig("landing.film.side_runs", f.side_runs)} side runs in the film above</p></div>
   <div class="panel"><h3>Refused, even with approval</h3><ul class="refused">${S.requests.map((r) => `<li>${I.cross}<span>${esc(TOOL[r.tool] || r.tool)}</span><b>${r.allowed ? "allowed" : "blocked"}</b></li>`).join("")}</ul><p class="mono dim">${fig("safety.execution_launches", S.execution_launches)} workers launched</p></div>
  </div>
  <div class="term small"><div class="term-bar"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="term-title">audit.jsonl · ${esc(S.run_id)}</span></div>
   <ol class="term-log static">${S.audit.map((a) => `<li class="tone-bad"><time>${esc(String(a.timestamp).slice(11, 19))}</time><b class="st">${esc(a.decision.toUpperCase())}</b><span class="tx">${esc(a.tool)}: ${esc(a.reason)}</span></li>`).join("")}</ol>
   <p class="term-foot">${esc(S.headline)} ${ext(S.links.report, "Open the report " + I.out, "tlink")}</p></div>
 </div></section>`;
  }

  function run() {
    return `<section class="band dark run" id="story-run" aria-labelledby="run-h">
 <div class="wrap run-grid">
  <div><h2 id="run-h" class="title"><span>Run it in two minutes.</span> <span class="grey">Offline.</span></h2>
   <p class="lead">No keys, no Docker, no clones of other projects. The recorded runs ship in the repository.</p>
   ${ext(repo, I.github + "View on GitHub", "pill white")}</div>
  <ol class="cmds">${L.quickstart
    .map(
      (c, i) =>
        `<li><p class="cstep"><span class="n">${i + 1}</span>${esc(c.step)}</p><div class="cmd-row"><span class="pr" aria-hidden="true">$</span><code id="cmd-${i}">${esc(c.command)}</code><button type="button" class="copy" data-cmd="${i}" aria-label="Copy: ${esc(c.command)}">${I.copy}<span>Copy</span></button></div></li>`,
    )
    .join("")}</ol>
 </div></section>`;
  }

  function closing() {
    const b = D.build;
    return `<section class="band dark closing" aria-labelledby="close-h">
 <div class="wrap close-in"><div><h2 id="close-h" class="display sm"><span>Close the issue when the bug is gone.</span><span class="grey">Not when the test is green.</span></h2>
  <div class="ctas"><a class="pill white" href="#story-run">Run it locally ${I.arrow}</a>${ext(repo, I.github + "View on GitHub", "pill ghost")}</div></div>
  <svg class="close-mark" viewBox="0 0 32 32" aria-hidden="true"><path d="M21.5 11.2A7.5 7.5 0 1 0 23.4 17" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/><path d="M21.9 7.6v4.2h-4.2" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/><path d="M12.6 16.4l2.3 2.3 4-4.4" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg></div>
 <footer class="wrap lfoot">
  <div class="fcols">
   <div class="fbrand"><p class="wordmark"><span>Regression Replay</span></p><p>Checks whether a merged fix resolves the bug that was reported, not only the test that was written. Built for Superlinked × Geek Room Infer-a-Thon 2026, Track 2.</p></div>
   <div><h3>On this page</h3><ul>${SECTIONS.map(([id, x]) => `<li><a href="#${id}">${x}</a></li>`).join("")}<li><a href="#story-run">Run it locally</a></li></ul></div>
   <div><h3>Project</h3><ul><li>${ext(repo, "Source on GitHub")}</li><li>${ext(`${repo}/blob/${b.commit}/CHANGELOG.md`, "Changelog")}</li><li>${ext(`${repo}/blob/${b.commit}/docs/release-notes.md`, "Release notes")}</li><li><a href="LICENSE">Licence (MIT)</a></li></ul></div>
   <div><h3>Sources</h3><ul><li><a href="evidence/index.html">Evidence index</a></li><li>${ext(`${repo}/tree/${b.commit}/docs`, "Docs")}</li></ul></div>
  </div>
  <div class="fbottom"><p>Built from commit ${ext(b.tree_url, code(b.short || "unknown"))}. Released under the <a href="LICENSE">MIT License</a>. Superlinked has permission to republish this project as an example.</p>
   <p>Type: Instrument Sans (<a href="assets/fonts/InstrumentSans-OFL.txt">OFL</a>) and JetBrains Mono (<a href="assets/fonts/JetBrainsMono-OFL.txt">OFL</a>). The upstream fixes, tests and excerpts belong to their authors.</p></div>
  <p class="giantmark" aria-hidden="true">REPLAY</p>
 </footer></section>`;
  }

  // ------------------------------------------------------------------------------------------------ behaviour
  let built = false;
  function build() {
    if (built) return;
    built = true;
    root.innerHTML = `<a class="skip" href="#story-main">Skip to content</a>${nav()}<main id="story-main" tabindex="-1">${hero()}${film()}${problem()}${how()}${audit()}${scoreboard()}${sie()}${safety()}${run()}${closing()}</main>`;
    setupNav();
    setupField();
    setupPlayer();
    setupStepper();
    setupAudit();
    setupCopy();
    setupReveal();
  }

  function setupNav() {
    const bar = root.querySelector("#lnav");
    const onScroll = () => bar.classList.toggle("stuck", window.scrollY > 24);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    // current section in the menu
    const links = new Map([...root.querySelectorAll(".lnav nav a")].map((a) => [a.getAttribute("href").slice(1), a]));
    if (!("IntersectionObserver" in window)) return;
    const io = new IntersectionObserver(
      (es) => {
        for (const e of es) {
          if (!e.isIntersecting) continue;
          links.forEach((a, id) => (id === e.target.id ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current")));
        }
      },
      { rootMargin: "-45% 0px -50% 0px" },
    );
    links.forEach((_, id) => {
      const el = root.querySelector("#" + id);
      if (el) io.observe(el);
    });
  }

  // hero: a field of tiny test cells. A replay head sweeps across; cells it passes flip red to green, and a few stay
  // ringed: green, but unverified. With reduced motion one still frame is drawn.
  function setupField() {
    const cv = root.querySelector("#hero-field");
    const ctx = cv.getContext && cv.getContext("2d");
    if (!ctx) return;
    let w = 0,
      h = 0,
      cells = [],
      raf = 0,
      t0 = performance.now();
    const S = 7,
      G = 15;
    const seed = (i) => {
      const x = Math.sin(i * 12.9898) * 43758.5453;
      return x - Math.floor(x);
    };
    function layout() {
      const r = cv.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = r.width;
      h = r.height;
      cv.width = Math.round(w * dpr);
      cv.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      cells = [];
      const cols = Math.ceil(w / G),
        rows = Math.ceil(h / G);
      for (let y = 0; y < rows; y++)
        for (let x = 0; x < cols; x++) {
          const i = y * cols + x,
            r1 = seed(i + 1),
            // denser on the right and lower half, sparse behind the headline
            nx = x / cols,
            ny = y / rows,
            weight = Math.min(1, Math.max(0, nx * 1.25 - 0.2)) * (0.55 + ny * 0.45);
          if (r1 > weight * 0.55) continue;
          cells.push({ x: x * G, y: y * G, d: seed(i + 7) * 0.35, unv: seed(i + 3) < 0.035, a: 0.25 + seed(i + 5) * 0.55 });
        }
    }
    function draw(now) {
      ctx.clearRect(0, 0, w, h);
      const period = 9000;
      const p = still() ? 1.4 : ((now - t0) % period) / period * 1.6;
      const headX = p * w;
      for (const c of cells) {
        const passed = c.x + c.d * w < headX;
        const near = Math.abs(c.x + c.d * w - headX) < 40;
        let col;
        if (!passed) col = `rgba(255,107,90,${c.a * 0.55})`;
        else col = c.unv ? `rgba(255,207,112,${Math.min(1, c.a + 0.3)})` : `rgba(76,201,228,${c.a * 0.7})`;
        ctx.fillStyle = col;
        ctx.fillRect(c.x, c.y, S, S);
        if (passed && c.unv) {
          ctx.strokeStyle = "rgba(255,207,112,.85)";
          ctx.lineWidth = 1;
          ctx.strokeRect(c.x - 3.5, c.y - 3.5, S + 7, S + 7);
        }
        if (near && !still()) {
          ctx.fillStyle = "rgba(255,255,255,.55)";
          ctx.fillRect(c.x, c.y, S, S);
        }
      }
      if (!still() && headX < w) {
        const g = ctx.createLinearGradient(headX - 120, 0, headX, 0);
        g.addColorStop(0, "rgba(76,201,228,0)");
        g.addColorStop(1, "rgba(76,201,228,.05)");
        ctx.fillStyle = g;
        ctx.fillRect(headX - 120, 0, 120, h);
      }
    }
    function loop(now) {
      draw(now);
      if (!still() && !root.hidden) raf = requestAnimationFrame(loop);
    }
    const start = () => {
      cancelAnimationFrame(raf);
      layout();
      if (still()) draw(performance.now());
      else raf = requestAnimationFrame(loop);
    };
    window.addEventListener("resize", start);
    reduce.addEventListener?.("change", start);
    api.resumeField = start;
    start();
  }

  function setupPlayer() {
    const f = L.film;
    const el = (id) => root.querySelector("#" + id);
    const items = [...root.querySelectorAll("#film-log li")];
    const log = el("film-log");
    let shown = 0,
      timer = 0,
      playing = false;
    const delay = (l) => (l.chapter === "decide" ? 1500 : l.chapter === "run" ? 950 : l.tone === "ok" || l.tone === "warn" ? 900 : 620);
    function paint() {
      items.forEach((li, i) => li.classList.toggle("on", i < shown));
      items.forEach((li, i) => li.classList.toggle("now", i === shown - 1));
      el("film-fill").style.width = `${(shown / items.length) * 100}%`;
      el("film-bar").setAttribute("aria-valuenow", String(shown));
      el("film-bar").setAttribute("aria-valuetext", `${shown} of ${items.length} lines`);
      el("film-count").textContent = `${shown} / ${items.length}`;
      el("film-end").hidden = shown < items.length;
      const last = items[shown - 1];
      if (last) log.scrollTop = Math.max(0, last.offsetTop + last.offsetHeight - log.clientHeight + 8);
      else log.scrollTop = 0;
      el("film-play").innerHTML = playing ? I.pause : I.play;
      el("film-play").setAttribute("aria-label", playing ? "Pause" : shown >= items.length ? "Play again" : "Play");
      root.querySelector(".player").classList.toggle("playing", playing);
    }
    function tick() {
      if (!playing) return;
      if (shown >= items.length) {
        playing = false;
        paint();
        return;
      }
      shown++;
      paint();
      timer = setTimeout(tick, delay(f.lines[shown - 1]));
    }
    function play() {
      el("film-watch").hidden = true;
      if (shown >= items.length) shown = 0;
      playing = true;
      paint();
      clearTimeout(timer);
      timer = setTimeout(tick, 250);
    }
    function pause() {
      playing = false;
      clearTimeout(timer);
      paint();
    }
    function go(n) {
      el("film-watch").hidden = true;
      pause();
      shown = Math.max(0, Math.min(items.length, n));
      paint();
    }
    el("film-watch").addEventListener("click", () => {
      play();
      log.focus({ preventScroll: true });
    });
    el("film-play").addEventListener("click", () => (playing ? pause() : play()));
    el("film-next").addEventListener("click", () => go(shown + 1));
    el("film-prev").addEventListener("click", () => go(shown - 1));
    el("film-restart").addEventListener("click", () => {
      go(0);
      play();
    });
    root.querySelector(".chapters").addEventListener("click", (e) => {
      const b = e.target.closest("[data-jump]");
      if (b) go(Number(b.dataset.jump) + 1);
    });
    root.querySelector("#player").addEventListener("keydown", (e) => {
      if (e.target.closest("button") && (e.key === " " || e.key === "Enter")) return;
      if (e.key === " " || e.key === "k") {
        e.preventDefault();
        playing ? pause() : play();
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        go(shown + 1);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        go(shown - 1);
      } else if (e.key === "Home") {
        e.preventDefault();
        go(0);
      } else if (e.key === "End") {
        e.preventDefault();
        go(items.length);
      }
    });
    // reduced motion: the whole log is shown at once; the controls still step through it
    if (still()) {
      shown = items.length;
      el("film-watch").hidden = true;
    }
    api.pauseFilm = pause;
    paint();
  }

  function setupStepper() {
    const list = root.querySelector("#stepper");
    const steps = [...list.querySelectorAll(".step")];
    const counters = [...root.querySelectorAll(".counters .counter")];
    let at = -1,
      timer = 0,
      started = false;
    function open(i, user) {
      at = i;
      steps.forEach((s, k) => {
        s.classList.toggle("done", k < i || (k === i && i === steps.length - 1 && !user));
        s.classList.toggle("active", k === i);
        s.querySelector(".step-h").setAttribute("aria-expanded", String(k === i));
        s.querySelector(".step-b").hidden = k !== i;
      });
      counters.forEach((c) => {
        const reached = Number(c.dataset.at) <= i;
        c.classList.toggle("lit", reached);
        const n = c.querySelector(".fig");
        if (reached && !n.dataset.counted) {
          n.dataset.counted = "1";
          countUp(n);
        }
      });
    }
    function auto() {
      if (at >= steps.length - 1) return;
      open(at + 1, false);
      timer = setTimeout(auto, 2600);
    }
    list.addEventListener("click", (e) => {
      const b = e.target.closest(".step-h");
      if (!b) return;
      clearTimeout(timer);
      open(Number(b.parentElement.dataset.step), true);
    });
    counters.forEach((c) => {
      const n = c.querySelector(".fig");
      if (!still()) n.textContent = "0";
    });
    if (still() || !("IntersectionObserver" in window)) {
      counters.forEach((c) => (c.querySelector(".fig").dataset.counted = "1"));
      open(steps.length - 1, false);
      steps.forEach((s) => s.classList.add("done"));
      counters.forEach((c) => {
        c.classList.add("lit");
        const n = c.querySelector(".fig");
        n.textContent = n.dataset.final;
      });
      return;
    }
    const io = new IntersectionObserver(
      (es) => {
        if (started || !es.some((e) => e.isIntersecting)) return;
        started = true;
        io.disconnect();
        auto();
      },
      { threshold: 0.35 },
    );
    io.observe(list);
  }

  function countUp(n) {
    const end = Number(String(n.dataset.final).replace(/,/g, ""));
    const dec = Number(n.dataset.decimals || 0);
    if (still() || !isFinite(end) || end === 0) {
      n.textContent = n.dataset.final;
      return;
    }
    const t0 = performance.now(),
      dur = 900;
    const step = (now) => {
      const p = Math.min(1, (now - t0) / dur),
        e = 1 - Math.pow(1 - p, 3);
      n.textContent = p < 1 ? num(end * e, dec ? dec : 0).replace(/\..*$/, dec ? (s) => s : "") : n.dataset.final;
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function setupAudit() {
    const out = root.querySelector("#adetail");
    const rows = [...root.querySelectorAll(".arow")];
    const vs = click.versions;
    const say = (a, cellEl) => {
      const d = click.decision.issues.find((x) => x.number === Number(a.dataset.n));
      const cells = [...a.querySelectorAll(".ac")];
      const pre = cells.find((c) => c.dataset.v === vs.find((v) => v.kind === "pre_fix").label);
      const fix = cells.find((c) => c.dataset.v === vs.find((v) => v.kind === "fix").label);
      const one = (c) => (c.dataset.obs ? `${c.dataset.v}: ${c.dataset.obs} (${c.dataset.word})` : `${c.dataset.v}: not run`);
      rows.forEach((r) => r.classList.toggle("hot", r === a));
      out.innerHTML = `<b>#${d.number}</b> ${esc(d.status_label)}. <span>${esc(d.action)}.</span> ${cellEl ? `<code>${esc(one(cellEl))}</code>` : `<code>${esc(one(pre))}</code> <code>${esc(one(fix))}</code>`}`;
    };
    rows.forEach((a) => {
      a.addEventListener("mouseenter", () => say(a));
      a.addEventListener("focus", () => say(a));
      a.addEventListener("mousemove", (e) => {
        const c = e.target.closest(".ac");
        if (c) say(a, c);
      });
    });
    root.querySelector("#achart").addEventListener("mouseleave", () => rows.forEach((r) => r.classList.remove("hot")));
  }

  function setupCopy() {
    root.addEventListener("click", async (e) => {
      const b = e.target.closest("[data-cmd]");
      if (!b) return;
      const text = L.quickstart[Number(b.dataset.cmd)].command;
      let ok = false;
      try {
        await navigator.clipboard.writeText(text);
        ok = true;
      } catch {
        const r = document.createRange();
        r.selectNodeContents(root.querySelector("#cmd-" + b.dataset.cmd));
        const s = getSelection();
        s.removeAllRanges();
        s.addRange(r);
        ok = document.execCommand && document.execCommand("copy");
      }
      b.querySelector("span").textContent = ok ? "Copied" : "Press Ctrl+C";
      b.classList.toggle("done", ok);
      setTimeout(() => {
        b.querySelector("span").textContent = "Copy";
        b.classList.remove("done");
      }, 1800);
    });
  }

  // bars grow and big numbers count up as they scroll into view; with reduced motion they are drawn final
  function setupReveal() {
    const bars = [...root.querySelectorAll(".sbb i")];
    const counts = [...root.querySelectorAll(".problem .fig.count, .eval .fig.count")];
    const final = () => {
      bars.forEach((b) => (b.style.height = `${Math.max(0.6, Number(b.dataset.h) * 100)}%`));
      counts.forEach((n) => (n.textContent = n.dataset.final));
    };
    if (still() || !("IntersectionObserver" in window)) return final();
    bars.forEach((b) => (b.style.height = "0.6%"));
    counts.forEach((n) => (n.textContent = "0"));
    const io = new IntersectionObserver(
      (es) => {
        for (const e of es) {
          if (!e.isIntersecting) continue;
          io.unobserve(e.target);
          e.target.querySelectorAll(".sbb i").forEach((b) => (b.style.height = `${Math.max(0.6, Number(b.dataset.h) * 100)}%`));
          e.target.querySelectorAll(".fig.count").forEach((n) => countUp(n));
        }
      },
      { threshold: 0.3 },
    );
    root.querySelectorAll(".problem-top, .sbpanel, .recheck").forEach((x) => io.observe(x));
  }

  // ------------------------------------------------------------------------------------------------ router API
  const api = {
    matches: (h) => h === "" || h === "story" || /^story-[a-z-]+$/.test(h),
    show(h, fromUser) {
      build();
      root.hidden = false;
      document.body.classList.add("on-landing");
      document.title = "Regression Replay · Close the issue when the bug is gone";
      if (api.resumeField) api.resumeField();
      const target = h && h !== "story" && h !== "story-top" ? root.querySelector("#" + CSS.escape(h)) : null;
      const behavior = still() || !fromUser ? "auto" : "smooth";
      if (target) {
        target.scrollIntoView({ behavior, block: "start" });
        if (fromUser && h === "story-main") target.focus({ preventScroll: true });
      } else if (fromUser) window.scrollTo({ top: 0, behavior });
      else window.scrollTo(0, 0);
    },
    hide() {
      if (!built && root.hidden) return;
      root.hidden = true;
      document.body.classList.remove("on-landing");
      if (api.pauseFilm) api.pauseFilm();
    },
  };
  return api;
})();
