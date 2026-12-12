/* Review workspace for the public dashboard. Use the same build data as the technical views.
   These are read-only records. Drafts are local to this page and never sent to GitHub. */
"use strict";
window.createReviewWorkspace = function createReviewWorkspace(data, { esc, safeHref, theme }) {
  const RR = window.RR;
  const root = document.getElementById("workspace");
  const $ = (s) => root.querySelector(s);
  const click = data.v2.click;
  const cmp = data.sie_comparison.cases[click.slug];
  const repo = data.build.repo_url;
  const cnt = click.coverage.counts;
  // The report whose control changed at the merge, with both recorded invocations (built by site/build.py).
  const focus = click.focus;
  const focusNo = focus ? focus.number : null;
  const invOf = (role) => (focus ? focus.invocations.find((i) => i.role === role) : null);
  const control = invOf("control"),
    original = invOf("scenario");
  const sieStory = data.sie_story;
  const rc = data.recheck; // benchmarks/results/recheck.json when committed: recorded verdicts re-decided with rules v2
  const replaysData = data.replays;
  // The stable route of the quiet first-screen link, and the empty mount the Kestra #231 matrix will render into.
  const MATRIX_ROUTE = "replays/kestra-231/matrix";
  const timesWord = (n) => (n === 1 ? "once" : n === 2 ? "twice" : `${n} times`);
  const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
  const recordedDate = new Date(click.created_at).toLocaleDateString("en-US", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  // Every per-issue answer comes from the decision record (case.decision, from regenerated/decision.json); the
  // generated briefs (case.briefs) only describe the evidence behind it. Nothing below is written by hand.
  const DEC = RR.decision;
  const dec = click.decision;
  const decOf = (n) => DEC.issueOf(click, n);
  const byNumber = new Map(click.coverage.issues.map((item) => [item.number, item]));
  const raw = new Map(
    [...click.outcomes, ...click.contrast_runs]
      .filter((row) => row.experiment_id)
      .map((row) => [row.experiment_id, row.versions]),
  );
  function toReport(candidate) {
    const record = byNumber.get(candidate.number);
    if (!record) return { ...candidate, kind: "other" };
    const d = decOf(record.number);
    // Each report belongs to exactly one coverage bucket; the decision status is shown beside it, never mixed in.
    const kind = d.closure === "supported" ? "fixed" : record.valid_evidence ? "unclear" : "none";
    const trials = record.experiments.map((exp) => ({
      name: exp.id,
      role: exp.role,
      records: raw.get(exp.id) || [],
    }));
    const brief = click.briefs[String(record.number)];
    const primary = brief.checks.find((c) => c.role === "scenario") || brief.checks[0] || null;
    return {
      ...candidate,
      ...record,
      state: record.recorded_state.state,
      kind,
      trials,
      dec: d,
      brief,
      primary,
      draft: click.regenerated.drafts[record.number].text.split(/\n\n<details>/)[0],
    };
  }
  const glyphs = {
    grid: '<rect x="3" y="3" width="7" height="7" rx="1.3"/><rect x="14" y="3" width="7" height="7" rx="1.3"/><rect x="3" y="14" width="7" height="7" rx="1.3"/><rect x="14" y="14" width="7" height="7" rx="1.3"/>',
    reports:
      '<path d="M5 3h14a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM8 8h8M8 12h8M8 16h4"/>',
    play: '<circle cx="12" cy="12" r="9"/><path d="M10 8.5v7l5.5-3.5z"/>',
    bars: '<path d="M4 20V9M11 20V4M18 20v-8M2 20h20"/>',
    book: '<path d="M12 6C9 4 6 4 2 5v14c3.5-1 7-1 10 1 3-2 6.5-2 10-1V5c-4-1-7-1-10 1v14"/>',
    terminal: '<rect x="2" y="4" width="20" height="16" rx="3"/><path d="m6 9 3 3-3 3m6 0h5"/>',
    github:
      '<path fill="currentColor" stroke="none" d="M12 .8A11.4 11.4 0 0 0 8.4 23c.57.1.78-.25.78-.55l-.02-2.13c-3.18.69-3.85-1.35-3.85-1.35-.52-1.32-1.27-1.67-1.27-1.67-1.04-.7.08-.7.08-.7 1.14.09 1.74 1.18 1.74 1.18 1.02 1.73 2.67 1.23 3.33.94.11-.73.4-1.23.73-1.52-2.54-.28-5.21-1.27-5.21-5.63 0-1.24.44-2.26 1.18-3.05-.12-.29-.51-1.45.11-3.01 0 0 .97-.31 3.14 1.17a10.82 10.82 0 0 1 5.73 0c2.18-1.48 3.13-1.17 3.13-1.17.64 1.56.24 2.72.12 3.01.74.79 1.18 1.81 1.18 3.05 0 4.37-2.67 5.34-5.22 5.63.41.36.77 1.05.77 2.12l-.01 3.12c0 .31.2.66.79.55A11.4 11.4 0 0 0 12 .8Z"/>',
    moon: '<path d="M20.8 13A9 9 0 0 1 11 3.2a9.1 9.1 0 1 0 9.8 9.8z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M19 5l-1.4 1.4M6.4 17.6 5 19"/>',
    search: '<circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/>',
    check: '<circle cx="12" cy="12" r="9"/><path d="m8 12 2.7 2.7L16.5 9"/>',
    list: '<path d="M10 5h10m-10 7h10m-10 7h10M2 5l1.7 1.7L7 3.4M2 12l1.7 1.7L7 10M2 19l1.7 1.7L7 17"/>',
    lab: '<path d="M9 3h6M10 3v6L4.2 18.3A1.75 1.75 0 0 0 5.8 21h12.4a1.75 1.75 0 0 0 1.6-2.7L14 9V3M7.4 13.5h9.2"/>',
    flag: '<path d="M5 21V4m0 1c5-5 9 4 15-1v10c-6 5-10-4-15 1"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
    close: '<path d="m6 6 12 12m0-12L6 18"/>',
    copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5V4a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h1"/>',
    download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.7 2.2c-.9.45-1.2 1-1.2 2M12 17h.01"/>',
    dash: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
    more: '<path d="m9 6 6 6-6 6"/>',
    warn: '<path d="M10.35 4.5a1.9 1.9 0 0 1 3.3 0l8.1 14A1.68 1.68 0 0 1 20.2 21H3.8a1.68 1.68 0 0 1-1.55-2.5L10.35 4.5zM12 10v4m0 3h.01"/>',
    branch:
      '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="19" r="2"/><path d="M6 7v10m12 0V9a4 4 0 0 0-4-4h-3m3-3-3 3 3 3"/>',
    lock: '<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M7 10V7a5 5 0 0 1 10 0v3M12 14v3"/>',
  };
  function icon(k, z = 19) {
    return (
      '<svg aria-hidden="true" viewBox="0 0 24 24" width="' +
      z +
      '" height="' +
      z +
      '" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">' +
      glyphs[k] +
      "</svg>"
    );
  }
  const out = (url, t, cls = "") =>
    `<a href="${esc(safeHref(url))}" target="_blank" rel="noopener noreferrer" class="${cls}">${t}<span class="sr"> (opens in new tab)</span></a>`;
  // Reviewed reports in the order of the decision record, the focus report first; then the rest of discovery.
  const decOrder = dec.issues.map((i) => i.number);
  const priority = (n) => (n === focusNo ? -1 : decOrder.includes(n) ? decOrder.indexOf(n) : decOrder.length);
  const all = click.related.map(toReport).sort((a, b) => priority(a.number) - priority(b.number));
  const reviewed = all.filter((x) => x.flags);
  const groups = {
    fixed: ["Fixed in tests", "check", "mint"],
    unclear: ["Inconclusive", "help", "amber"],
    none: ["No test ran", "dash", "slate"],
    other: ["Not reviewed", "search", "slate"],
  };
  // Coverage views first, then the decision record's own filters (status, closure, review), with stable hash keys.
  const decFilters = DEC.filters(click);
  const filters = {
    all: "All related",
    reviewed: "Reviewed",
    tested: "Tested",
    fixed: "Fixed in tests",
    unclear: "Inconclusive",
    none: "No test ran",
    other: "Not reviewed",
    ...Object.fromEntries(decFilters.map((f) => [f.key, `${f.group}: ${f.label}`])),
  };
  const subset = (f) => {
    const df = decFilters.find((x) => x.key === f);
    if (df) return reviewed.filter((x) => df.test(x.dec));
    return f === "all"
      ? all
      : f === "tested"
        ? reviewed.filter((x) => x.valid_evidence)
        : f === "reviewed"
          ? reviewed
          : all.filter((x) => x.kind === f);
  };
  const byId = (n) => all.find((r) => r.number === Number(n));
  let page = "overview",
    filter = "reviewed",
    search = "",
    active = null,
    returnTo = null,
    toastTimer;
  const edits = {};
  const menu = [
    ["overview", "grid", "Overview"],
    ["reports", "reports", "Bug reports"],
    ["replays", "play", "Test replays"],
    ["metrics", "bars", "Benchmarks"],
    ["guide", "book", "How it works"],
    ["setup", "terminal", "Run locally"],
  ];
  function side() {
    const nav = ([i, k, t]) =>
      `<a href="#${i}" ${i === page ? 'aria-current="page"' : ""}>${icon(k)}${t}</a>`;
    $("#side").innerHTML =
      `<div class="sideTop"><a href="#overview" class="brand"><img src="assets/replay.svg" alt="">Regression Replay</a><button class="iconbtn closeNav" aria-label="Close navigation" data-menu-close>${icon("close")}</button></div>
 <nav aria-label="Main navigation"><h2>Workspace</h2>${menu.slice(0, 4).map(nav).join("")}<h2>Resources</h2>${menu.slice(4).map(nav).join("")}${out(repo, icon("github") + "GitHub repo")}</nav>
 <div class="sideBottom"><button class="navTheme" id="theme"></button><div class="snapshot">${icon("clock", 17)}<div><b>Recorded data</b><span>${esc(recordedDate)} · Read only</span></div></div></div>`;
    $("#menuBtn").innerHTML = icon("menu", 23);
    themeLabel();
  }
  function themeLabel() {
    const night = theme.current() === "dark";
    $("#theme").innerHTML = icon(night ? "sun" : "moon") + (night ? "Light mode" : "Dark mode");
  }
  function heading(title, sub, action = "") {
    return `<div class="headline"><div><h1>${title}</h1><p>${sub}</p></div>${action}</div>`;
  }
  function prLink() {
    const [owner, name] = click.repository.split("/");
    return out(
      click.pr.url,
      icon("github", 19) +
        `<span>${esc(owner)} / <strong>${esc(name)}</strong></span><span class="prnum">#${click.pr.number}</span>`,
      "prlink btn pale",
    );
  }
  function status(kind) {
    const [t, i, c] = groups[kind];
    return `<span class="pill ${c}">${icon(i, 15)}${t}</span>`;
  }
  function pair(a, b, c = "Before the fix", d = "After the fix") {
    return `<div class="pair"><div><span>${esc(c)}</span><b>${esc(a)}</b></div><div><span>${esc(d)}</span><b>${esc(b)}</b></div></div>`;
  }
  function donut() {
    let pos = 0;
    const parts = ["fixed", "unclear", "none"].map((k) => {
      const count = subset(k).length,
        frac = (count / reviewed.length) * 100;
      const str = `<a tabindex="-1" aria-label="${groups[k][0]}" href="#reports/${k}"><circle class="arc ${k}" r="67" cx="80" cy="80" pathLength="100" stroke-dasharray="${frac - 0.95} ${100 - frac + 0.95}" stroke-dashoffset="${-pos - 0.48}"/></a>`;
      pos += frac;
      return [
        str,
        `<a class="legendrow" href="#reports/${k}"><span class="dot ${k}"></span><span>${groups[k][0]}</span><b>${count}</b></a>`,
      ];
    });
    return `<section class="card chart"><h2>Review outcomes</h2><div class="donutbox"><div class="ring"><svg viewBox="0 0 160 160" aria-hidden="true">${parts.map((i) => i[0]).join("")}</svg><div><b>${reviewed.length}</b><span>reports</span></div></div><div class="legend">${parts.map((i) => i[1]).join("")}</div></div></section>`;
  }
  // One row per report: the GitHub title, then the decision record's status, closure and evidence, then its action.
  function row(r) {
    const title = r.title.replaceAll("`", "");
    const d = r.dec;
    const decision = d
      ? `${DEC.badge(click, d)}<div class="decSub">${DEC.closure(d)}</div>`
      : '<span class="muted">Not reviewed</span>';
    const ev = d ? DEC.evidence(d) : '<span class="muted">No experiment</span>';
    return `<tr data-jump="${r.number}" data-kind="${r.kind}"${d ? ` data-status="${esc(d.status)}" data-closure="${esc(d.closure)}" data-review="${d.review_required ? "required" : "none"}"` : ""}><td data-label="Bug report"><button class="issueName" data-issue="${r.number}"><span class="id">#${r.number}</span><span>${esc(title)}</span></button></td><td data-label="Decision">${decision}</td><td data-label="Evidence" class="evcell">${ev}</td><td class="act" data-label="Suggested action">${esc(d?.action || "Read original report")}</td><td aria-hidden="true">${icon("more", 17)}</td></tr>`;
  }
  function table(data) {
    return `<div class="tableScroll"><table class="decTable"><thead><tr><th>Bug report</th><th>Decision</th><th>Evidence</th><th>Suggested action</th><th aria-label="View"></th></tr></thead><tbody>${data.map(row).join("")}</tbody></table></div>`;
  }
  // The maintainer's decision first: scope, closure line and the counts, each equal to decision.counts.
  function decisionsCard() {
    return `<section class="card decisionsCard" id="decisions-lead" aria-labelledby="decisions-lead-title"><div class="spread"><h2 id="decisions-lead-title">Decisions for Click #${click.pr.number}</h2><a class="link" href="#reports/review-required">Review queue</a></div>
 ${DEC.scope(dec, (n) => "#audit/click/" + n)}<p class="closureLine">${esc(DEC.closureText(dec))}</p>
 ${DEC.counts(click, (f) => "#reports/" + f)}
 <p class="small">Execution: ${esc(DEC.executionText(dec))} ${out(dec.path, "decision.json", "link")}</p></section>`;
  }
  // The focus report, led by its decision: the claim, the observed input, the baseline and candidate, the missing proof.
  function focusLead() {
    if (!focus) return "";
    const d = decOf(focusNo), b = click.briefs[String(focusNo)];
    const ctl = b.checks.find((x) => x.experiment_id === control.experiment_id) || {};
    const prim = b.checks.find((x) => x.role === "scenario") || {};
    const claim = b.transcripts.length ? b.transcripts.map((t) => `<code>$ ${esc(t)}</code>`).join(", ") : esc(focus.title);
    return `<section class="card focus" id="focus-lead"><div class="spread"><h2>Needs your decision</h2><span class="flag">${icon("flag", 15)} Issue #${focusNo}</span></div>
 <p class="focusDec">${DEC.badge(click, d)} ${DEC.closure(d)} <span class="small">${esc(DEC.evidenceText(d.evidence))}</span></p>
 <dl class="leadFacts"><dt>Claim</dt><dd>The report's command: ${claim}</dd>
 <dt>Observed input</dt><dd>${RR.ticks(ctl.input || control.input)} (${esc(control.label.toLowerCase())} <code>${esc(control.experiment_id)}</code>)</dd>
 <dt>Baseline</dt><dd>${esc(focus.before_version.label)} <code>${esc(focus.before_version.sha.slice(0, 7))}</code>: <code>${esc(control.before.result)}</code></dd>
 <dt>Candidate</dt><dd>${esc(focus.after_version.label)} <code>${esc(focus.after_version.sha.slice(0, 7))}</code>: <code>${esc(control.after.result)}</code></dd>
 <dt>Missing proof</dt><dd>The primary check, ${RR.ticks(prim.input || original.input)}, ${esc(original.summary)}: ${esc(String(prim.state || "").replace(/_/g, " ").toLowerCase())}. No check reproduced the reported symptom.</dd></dl>
 <p class="small">Suggested action: <b>${esc(d.action)}</b>. A suggestion; the decision is yours.</p>
 <button class="inline" data-issue="${focusNo}">Compare the two checks</button></section>`;
  }
  function overview() {
    const kpis = [
      ["search", "blue", "Related reports", "all"],
      ["list", "violet", "Reports reviewed", "reviewed"],
      ["lab", "cyan", "Reports tested", "tested"],
      ["check", "mint", "Fixed in tests", "fixed"],
    ];
    const focusCard = focusLead();
    return (
      `<div class="headline hero"><div><p class="status">${icon("lock", 15)}<span>Recorded runs · read-only</span></p><h1>Fix overview</h1>
 <p class="job">The test passed. Would it have caught the bug the user actually reported?</p>
 <p>${esc(DEC.closureText(dec))}</p>
 <div class="heroActions">${focus ? `<button class="btn primary" id="reviewFocus" data-issue="${focusNo}">Review issue #${focusNo}</button>` : ""}<a class="quiet" href="#${MATRIX_ROUTE}">See why a passing test can mislead: the Kestra #231 matrix${icon("more", 15)}</a></div></div>${prLink()}</div>` +
      `<div class="stats">${kpis.map(([i, t, l, k]) => `<a href="#reports/${k}" class="stat card"><div class="tile ${t}">${icon(i, 24)}</div><div><strong>${subset(k).length}</strong><span>${l}</span></div></a>`).join("")}</div>
 ${decisionsCard()}<div class="insights">${donut()}${focusCard}</div>
 <section class="card listcard"><div class="spread tableTitle"><h2>Bug reports</h2><a href="#reports" class="link">View all ${reviewed.length} reviewed</a></div>${table(reviewed.slice(0, 4))}</section>
 <div class="footnote">${icon("lock", 15)}<span>${cnt.recorded_closed} reviewed reports were closed when recorded. Reviewing them here won’t change GitHub.</span></div>`
    );
  }
  function reports() {
    return (
      heading("Bug reports", "Choose a report to see what happened and what to do next.", prLink()) +
      `<section class="card listcard"><div class="tools"><div class="search">${icon("search", 18)}<input id="query" type="search" autocomplete="off" aria-label="Search by issue number or keyword" placeholder="Search reports" value="${esc(search)}"></div>
 <div class="select"><select id="filter" aria-label="Filter bug reports">${filterOptions()}</select>${icon("more", 16)}</div><button class="btn pale" id="export">${icon("download", 17)}Export CSV</button></div>
 <div class="listCount" aria-live="polite" id="count"></div><div id="reportRows"></div></section>
 <p class="note">The ${cnt.recorded_closed} reviewed reports were closed in the recorded snapshot. “Fixed in tests” applies only to the scenario tested.</p>`
    );
  }
  // The filter list: coverage views, then the decision record's status, closure and review filters as option groups.
  function filterOptions() {
    const opt = (k) => `<option value="${esc(k)}" ${k === filter ? "selected" : ""}>${esc(filters[k].replace(/^[A-Za-z]+: /, ""))} (${subset(k).length})</option>`;
    const coverage = ["all", "reviewed", "tested", "fixed", "unclear", "none", "other"];
    const grouped = ["Decision", "Closure", "Review"].map(
      (g) => `<optgroup label="${esc(g)}">${decFilters.filter((f) => f.group === g).map((f) => opt(f.key)).join("")}</optgroup>`,
    );
    return `<optgroup label="Reports">${coverage.map(opt).join("")}</optgroup>${grouped.join("")}`;
  }
  function found() {
    const term = search.toLowerCase().trim().replace(/^#/, "");
    return subset(filter).filter((r) =>
      [r.number, r.title, r.dec?.status_label, r.dec?.action, r.dec?.status].join(" ").toLowerCase().includes(term),
    );
  }
  function refreshRows() {
    const a = found();
    $("#count").textContent =
      a.length + " " + (a.length === 1 ? "report" : "reports") + " · " + filters[filter];
    $("#export").disabled = !a.length;
    $("#reportRows").innerHTML = a.length
      ? table(a)
      : '<div class="empty"><h2>No matching reports</h2><p>Try an issue number or a shorter phrase.</p><button class="btn pale" id="resetList">Show all related reports</button></div>';
  }
  function exportCSV() {
    const records = [
      ["Issue", "Original report", "Decision status", "Closure", "Review required", "Evidence", "Suggested action", "Coverage", "Recorded state", "GitHub link"],
      ...found().map((r) => [
        r.number,
        r.title,
        r.dec ? r.dec.status_label : "Not reviewed",
        r.dec ? DEC.CLOSURE_SHORT[r.dec.closure] : "",
        r.dec ? (r.dec.review_required ? "yes" : "no") : "",
        r.dec ? DEC.evidenceText(r.dec.evidence) : "",
        r.dec?.action || "Not reviewed",
        r.coverage || "N/A",
        r.state,
        r.url,
      ]),
    ];
    const csv = records
      .map((a) =>
        a
          .map((v) => {
            // spreadsheet-safe: no formula, no control characters
            let s = String(v ?? "").replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "");
            if (/^[\s]*[=+@\-\t\r]/.test(s)) s = "'" + s;
            return '"' + s.replaceAll('"', '""') + '"';
          })
          .join(","),
      )
      .join("\r\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" })),
      a = document.createElement("a");
    a.href = url;
    a.download = click.slug + "-" + filter + ".csv";
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  // ------------------------------------------------------------------------------------------- test replays
  // Every value comes from data.replays (site/build.py reads each run's report, plan, rankings and pool).
  const ROLE_LABEL = {
    blind: "Blind run",
    guided: "Operator-guided run",
    holdout: "Original frozen holdout",
    post_freeze: "Reproduction after the freeze",
  };
  const STRATEGY_LABEL = {
    sie: "Superlinked SIE",
    bm25: "BM25",
    changed_first: "Diff order",
    reviewer: "The operator",
  };
  const VERDICT_PILL = { VERIFIED: ["Verified", "check", "mint"], UNVERIFIED: ["Unverified", "help", "amber"] };
  // recorded = true when the current rules re-decide this recorded verdict differently (recheck.json): the pill then
  // says it is the recorded verdict, so it never reads as the current one.
  const verdictPill = (v, recorded = false) => {
    const [t, i, c] = VERDICT_PILL[v] || [cap(String(v).toLowerCase().replaceAll("_", " ")), "dash", "slate"];
    return `<span class="pill ${c}" data-verdict="${esc(v)}">${icon(i, 15)}${recorded ? "Recorded: " : ""}${esc(t)}</span>`;
  };
  const OBSERVED_LINE = {
    "matches claim": "The failure matched the reported problem.",
    "different condition": "The test failed for another reason.",
    "no failure": "The test passed before the fix too, so it could not catch the bug.",
  };
  // The observed line states what the recorded rules concluded; it is labelled as such when the current rules differ.
  const observedLine = (a) => {
    const t = OBSERVED_LINE[a.observed?.status] || a.observed?.detail || "";
    return t && a.recheck?.changed ? `As recorded (rules v${rc?.rules?.recorded_under || "1"}): ${t.charAt(0).toLowerCase()}${t.slice(1)}` : t;
  };
  const runsText = (list) =>
    list.length && list.every((s) => s === list[0]) ? `${cap(list[0])} ${timesWord(list.length)}` : list.join(", ");
  const lastAttempt = (run) => run.attempts[run.attempts.length - 1];
  const fmtRows = (n) => (n === null || n === undefined ? "" : Number(n).toLocaleString("en-US"));
  const replayBy = (key) => replaysData.items.find((x) => x.key === key);
  const dayOf = (iso) =>
    new Date(iso).toLocaleDateString("en-US", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  const chosenBy = (a) => {
    const s = a.selection || {};
    if (a.guided || s.strategy === "reviewer") return "Chosen by the operator, not by a ranking";
    if (!s.rank) return `Chosen by ${esc(a.selected_by)}`;
    return `${esc(STRATEGY_LABEL[s.strategy] || s.strategy)} ranked it ${s.rank} of ${s.candidates}${s.excluded ? " remaining" : ""} candidate tests`;
  };
  // Short, plain summaries of each replay. Facts inside them are read from the recorded runs.
  const BLURB = {
    "kestra-231": () =>
      "The report described a null inside a JSON wrapper. The test SIE chose put a null beside the wrapper instead.",
    "kestra-208": (x) => {
      const a = lastAttempt(x.runs[0]);
      return `SIE chose a test with a ${fmtRows(a.rows)}-row fixture that checks the outputs size warning.`;
    },
    "humanize-479": () =>
      "BM25 chose the test for the frozen holdout. It reproduced the reported crash for a far-future date.",
  };
  // A recorded verdict that rules v2 re-decides differently gets a visible note; the verdicts come from recheck.json.
  function recomputed(entry, short = false) {
    if (!rc || !entry || !entry.changed) return "";
    const v = rc.rules?.current || "2";
    return `<p class="recomputed" data-recomputed="${esc(entry.recomputed_verdict)}">${icon("warn", 16)}<span><b>Recomputed under rules v${esc(v)}: ${esc(entry.recomputed_verdict)}</b>${short ? "" : `${entry.reasons?.[0] ? `. ${esc(cap(entry.reasons[0]))}` : ""}${entry.missing_evidence?.[0] ? `. Missing: ${esc(entry.missing_evidence[0])}` : ""}.`}</span></p>`;
  }
  let matrixClaim = null;
  function matrixBody(claim) {
    const M = rc.matrix,
      c = M.claims[claim],
      sup = M.supports[claim] || [];
    const vOld = rc.rules?.recorded_under || "1",
      vNew = rc.rules?.current || "2";
    const cells = M.order.map((side) => [side, M.recordings[side], M.cells.find((x) => x.claim === claim && x.recording === side)]);
    const support = sup.length
      ? `${sup.length === 1 ? "Exactly one recorded test supports" : `${sup.length} recorded tests support`} this claim: <b>${sup.map((k) => esc(M.recordings[k].label)).join(", ")}</b>.`
      : "No recorded test supports this claim.";
    return `<div class="claimBox"><span class="invLabel">Claim: ${esc(c.label)}</span><code>${esc(c.example)}</code><span class="small">${esc((c.conditions || []).map((k) => k.describe).join("; "))}</span></div>
 <p class="support" data-supports="${esc(sup.join(","))}">${support}</p>
 <div class="mGrid">${cells
   .map(
     ([side, r, cell]) => `<article class="mCell ${cell.verdict === "VERIFIED" ? "yes" : "no"}" data-recording="${esc(side)}"><div class="spread"><span class="invLabel">${esc(r.label)}</span>${verdictPill(cell.verdict)}</div>
 <code class="mTest">${esc(r.test)}</code>
 <p class="rules${cell.before_fix !== cell.verdict ? " flipped" : ""}">Rules v${esc(vOld)}: <b>${esc(cell.before_fix)}</b> · Rules v${esc(vNew)}: <b>${esc(cell.verdict)}</b></p>
 <dl class="facts"><dt>Failing assertion</dt><dd><code>${esc(r.statement)}</code></dd><dt>Recorded value</dt><dd>${Object.entries(r.bindings)
   .map(([k, v]) => `<code>${esc(k)} = ${esc(v)}</code>`)
   .join(" ")}</dd><dt>Exercised input</dt><dd>${r.inputs.map((t) => `<code>${esc(t)}</code>`).join("<br>")}</dd><dt>Runs</dt><dd>Before the fix: ${esc(runsText(r.baseline))}. After: ${esc(runsText(r.candidate))}.</dd></dl>
 <p class="reason">${esc(cap(cell.reasons[0] || ""))}</p>
 <div class="links">${out(r.source_url, `Source line ${esc(r.location)}`, "link")}<a class="link" href="${esc(r.evidence_path)}">Recorded attempt</a></div></article>`,
   )
   .join("")}</div>`;
  }
  function matrix() {
    const M = rc.matrix;
    matrixClaim = M.order.includes(matrixClaim) ? matrixClaim : M.order[0];
    return `<h3 id="matrix-title">${M.order.map((k) => esc(M.claims[k].label)).join(" / ")}</h3>
 <p class="kindLabel">${icon("warn", 16)}<span>${esc(cap(M.kind))}.</span></p>
 <p class="small">Pick a claim. Both recorded tests are judged against it with the current rules; the verdicts are copied from <code>${esc(rc.path)}</code>.</p>
 <div class="seg claimSeg" role="radiogroup" aria-label="Claim to check">${M.order
   .map(
     (k) =>
       `<button type="button" role="radio" data-claim="${esc(k)}" aria-checked="${k === matrixClaim}" tabindex="${k === matrixClaim ? 0 : -1}">${esc(M.claims[k].label)}</button>`,
   )
   .join("")}</div>
 <div id="matrixBody" aria-live="polite">${matrixBody(matrixClaim)}</div>
 ${rc.command ? `<p class="small">Check it yourself offline: <code>${esc(rc.command)}</code> · <a class="link" href="${esc(rc.path)}">recheck.json</a></p>` : ""}`;
  }
  function pickClaim(k, focusIt) {
    if (!rc?.matrix?.claims[k]) return;
    matrixClaim = k;
    root.querySelectorAll("[data-claim]").forEach((b) => {
      const on = b.dataset.claim === k;
      b.setAttribute("aria-checked", String(on));
      b.tabIndex = on ? 0 : -1;
      if (on && focusIt) b.focus();
    });
    $("#matrixBody").innerHTML = matrixBody(k);
  }
  function replayCard(x) {
    const run = x.runs[0],
      a = lastAttempt(run);
    return `<article class="card replay" id="card-${esc(x.key)}"><div class="spread"><h2>${esc(x.label)}</h2>${verdictPill(x.verdict, !!a.recheck?.changed)}</div><p>${esc((BLURB[x.key] || (() => x.claim.issue_title))(x))}</p>
 ${pair(runsText(a.baseline), runsText(a.candidate))}
 <div class="verdict">${esc(observedLine(a))}</div>
 ${recomputed(a.recheck, true)}<p class="meta">${chosenBy(a)}.${x.runs.length > 1 ? ` Also: ${x.runs.slice(1).map((r) => esc(ROLE_LABEL[r.role] || r.role).toLowerCase()).join(", ")}.` : ""}</p>
 <a class="btn pale" href="#replays/${esc(x.key)}">Open ${esc(x.label)}</a></article>`;
  }
  function replays() {
    const R = replaysData;
    return (
      heading("Test replays", "Would the test have caught the bug someone actually reported?") +
      `<section class="card prose intro"><h2>${R.red_to_green} of ${R.count} tests failed before the fix and passed after it. ${R.verified} ${R.verified === 1 ? "was" : "were"} recorded as proving the reported claim${R.verified_recomputed !== null && R.verified_recomputed !== undefined && R.verified_recomputed !== R.verified ? `; under rules v${esc(rc?.rules?.current || "2")}, ${R.verified_recomputed} still ${R.verified_recomputed === 1 ? "does" : "do"}` : ""}.</h2><p>Regression Replay checks why the test failed, not only that it went from failing to passing. Open a replay to see the test, the recorded runs and what the result does and does not show.</p></section>
 <div class="replays">${R.items.map(replayCard).join("")}</div><p class="note">These check individual tests. Click #${click.pr.number} checks several reports against one fix, so it has separate totals on the <a class="link" href="#overview">overview</a>.</p>`
    );
  }
  function attemptBlock(run, a, opts = {}) {
    const s = a.selection || {};
    const facts = [
      ["Test", `<code>${esc(a.test)}</code>`],
      [
        "Chosen by",
        `${chosenBy(a)}${s.model && s.strategy === "sie" ? ` (${esc(s.model)}, raw score ${esc(s.score)}, not a probability)` : ""}`,
      ],
      a.rows ? ["Fixture", `${fmtRows(a.rows)} rows`] : null,
      a.checked.length
        ? ["Warning checked", a.checked.map((t) => `<code>${esc(t)}</code>`).join(" and ")]
        : null,
      a.approval
        ? [
            "Approved",
            `${esc(dayOf(a.approval.at))} by ${esc(a.approval.by)}${a.approval.note ? `: ${esc(a.approval.note)}` : ""}`,
          ]
        : null,
    ].filter(Boolean);
    return `<div class="attempt" id="${esc(opts.id || `attempt-${run.run_id}-${a.number}`)}"><div class="spread"><h3>${esc(opts.title || `Attempt ${a.number}`)}</h3>${verdictPill(a.verdict, !!a.recheck?.changed)}</div>
 <dl class="facts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>
 ${pair(runsText(a.baseline), runsText(a.candidate))}
 <p class="verdict">${esc(observedLine(a))}</p>${recomputed(a.recheck)}
 ${a.failure ? `<details><summary>Recorded failure before the fix</summary><div class="inner"><p><code>${esc(a.failure.type || "")}</code>${a.failure.location ? ` at <code>${esc(a.failure.location)}</code>` : ""}</p>${a.failure.message ? `<pre class="msg">${esc(a.failure.message)}</pre>` : ""}</div></details>` : ""}</div>`;
  }
  const scopeLists = (a, plugin) =>
    `<div class="twocol scope"><div><h3>What this shows${plugin ? " about the plugin" : ""}</h3>${a.proves.length ? `<ul>${a.proves.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : "<p>Nothing about the reported claim.</p>"}</div><div><h3>What it does not show</h3><ul>${a.does_not_prove.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></div></div>`;
  function reportCard(x) {
    const c = x.claim;
    return `<section class="card prose"><span class="eyebrow">The report</span><h2>${esc(c.issue_title)}</h2><p>${esc(c.reported_symptom)}</p>
 <dl class="facts"><dt>Input</dt><dd><code>${esc(c.triggering_input)}</code></dd><dt>Expected</dt><dd>${esc(c.expected_behavior)}</dd></dl>${out(c.source_url, icon("github", 16) + "Read the original report", "link miniLink")}</section>`;
  }
  function whyMisled(x) {
    const a = lastAttempt(x.runs[0]);
    const sibling = (x.claim.out_of_scope || []).find((t) => /sibling/i.test(t));
    const beside = sibling && (/\((\{.*\})\)/.exec(sibling) || [])[1];
    return `<section class="card prose why" id="replay-why-231" aria-labelledby="why-231-title"><span class="eyebrow">Null inside or null beside</span><h2 id="why-231-title" tabindex="-1">Why a passing test can mislead</h2>
 <p>The test failed before the fix and passed after it, which looks like proof. But it checked a different input from the one in the report.</p>
 <div class="pair compare"><div><span>The report: a null inside the wrapper</span><code>${esc(x.claim.triggering_input)}</code></div><div><span>The chosen test: a null beside the wrapper</span>${beside ? `<code>${esc(beside)}</code>` : ""}<small>in <code>${esc(a.test)}</code></small></div></div>
 ${sibling ? `<p class="small">The claim lists this case as out of scope: ${esc(sibling)}.</p>` : ""}
 <section id="matrix-231" class="matrixMount" data-matrix="null-inside-beside" ${rc?.matrix ? 'aria-labelledby="matrix-title"' : "hidden"}>${rc?.matrix ? matrix() : ""}</section></section>`;
  }
  function separateRun(x, run) {
    const a = lastAttempt(run),
      first = run.attempts[0];
    if (run.role === "guided") {
      return `<section class="card prose separate" id="run-${esc(run.run_id)}"><span class="eyebrow">Separate run · ${esc(ROLE_LABEL[run.role])}</span><h2>A separately approved retry, not the SIE run</h2>
 <p>In this run the operator chose the ${first.rows ? `ordinary ${fmtRows(first.rows)}-row` : "first"} test. It ${runsText(first.baseline).toLowerCase()} before the fix and ${runsText(first.candidate).toLowerCase()} after it, so it could not catch the bug. A second approval allowed the retry below.</p>
 ${run.notes.length ? `<p class="small">Recorded note: ${esc(run.notes.join("; "))}.</p>` : ""}
 ${run.attempts.map((t) => attemptBlock(run, t, { title: `Attempt ${t.number}${t.number > 1 ? ", the approved retry" : ", chosen by the operator"}` })).join("")}
 <div class="links">${out(run.links.report, "Open this run's report", "link")}</div></section>`;
    }
    const same = a.test === lastAttempt(x.runs[0]).test;
    return `<section class="card prose separate" id="run-${esc(run.run_id)}"><span class="eyebrow">Separate run · ${esc(ROLE_LABEL[run.role] || run.role)}</span><h2>${run.role === "post_freeze" ? "A reproduction after the freeze, not a second holdout" : esc(ROLE_LABEL[run.role] || run.role)}</h2>
 <p>${run.role === "post_freeze" ? `After the holdout result was final, ${esc(STRATEGY_LABEL[a.selection.strategy] || a.selection.strategy)} ranked the same claim and chose ${same ? "the same test" : "a different test"}. It is kept out of the headline numbers.` : ""}${run.purpose ? ` Recorded purpose: ${esc(run.purpose)}.` : ""}</p>
 ${attemptBlock(run, a, { title: "The reproduction" })}
 <div class="links">${out(run.links.report, "Open this run's report", "link")}</div></section>`;
  }
  function replayDetail(x) {
    const main = x.runs[0],
      a = lastAttempt(main);
    const label =
      main.role === "holdout"
        ? `Original frozen holdout choice: ${STRATEGY_LABEL[a.selection.strategy] || a.selection.strategy}`
        : main.role === "blind" && a.selection.strategy === "sie"
          ? "Recorded SIE choice"
          : ROLE_LABEL[main.role];
    const others = x.others.length
      ? `<section class="card prose"><h2>Other recorded runs of the same claim</h2><ul class="runlist">${x.others
          .map(
            (o) =>
              `<li>${verdictPill(o.verdict, (o.recheck || []).some((e) => e.changed))}<span><b>${esc(ROLE_LABEL[o.role] || o.role)}${o.strategy ? `, ${esc(STRATEGY_LABEL[o.strategy] || o.strategy)}` : ""}</b><code>${esc(o.test || "")}</code>${o.purpose ? `<small>${esc(o.purpose)}</small>` : ""}${(o.recheck || []).map((e) => recomputed(e, true)).join("")}</span>${out(o.links.report, "Report", "link")}</li>`,
          )
          .join("")}</ul></section>`
      : "";
    return (
      `<a class="back link" href="#replays">${icon("more", 15)}All test replays</a>` +
      heading(esc(x.label), esc(x.claim.affected_component || x.claim.issue_title)) +
      `<p class="status detailStatus">${verdictPill(x.verdict, !!lastAttempt(x.runs[0]).recheck?.changed)}<span>${icon("lock", 15)}Recorded ${esc(dayOf(main.created_at))} · read-only</span></p>
 ${reportCard(x)}
 <section class="card prose" id="run-${esc(main.run_id)}"><span class="eyebrow">${esc(label)}</span><h2>The test that ran</h2>${main.role === "holdout" && main.purpose ? `<p class="small">${esc(main.purpose)}.</p>` : ""}
 ${attemptBlock(main, a, { id: "main-attempt", title: "Selected test" })}${scopeLists(a, /\/plugin-/.test(x.repository))}
 <div class="links">${x.full_view ? `<a class="link" href="${esc(x.full_view)}">Full evidence</a>` : ""}${out(main.links.report, "Open the recorded report", "link")}</div></section>
 ${x.key === "kestra-231" ? whyMisled(x) : ""}${x.runs
   .slice(1)
   .map((r) => separateRun(x, r))
   .join("")}${others}`
    );
  }
  const modelOf = (capability) => (data.models.find((m) => m.capability === capability)?.model || "").split("/").pop();
  // The fail-then-pass check's mistakes on controls, and whether they were all the same test (from the verifier comparison).
  function sameTest(count) {
    const v = data.results.v1.verifier;
    if (count < 2 || v.disagreements.length !== count || v.disagreement_tests.length !== 1) return "";
    return (count === 2 ? "Both" : `All ${count}`) + " of its mistakes involved the same test.";
  }
  function bars(rows, max) {
    return `<div class="bars">${rows.map(([title, n, color]) => `<div class="barrow"><span>${title}</span><div class="rail"><div class="${color}" data-css="width:${(100 * n) / max}%"></div></div><b>${n}</b></div>`).join("")}</div>`;
  }
  // Repeats as they ran: valid repeats per version from the decision record (every selected issue that planned any).
  function repeatsRan() {
    const per = new Map();
    for (const i of dec.issues) {
      if (!i.evidence.planned || !i.evidence.planned_observations) continue;
      for (const [v, x] of Object.entries(i.evidence.repeats_by_version)) {
        const p = per.get(v) || { valid: Infinity, planned: 0 };
        per.set(v, { valid: Math.min(p.valid, x.valid), planned: Math.max(p.planned, x.planned) });
      }
    }
    const shapes = [...new Set([...per.values()].map((x) => `${x.valid} of ${x.planned}`))];
    return per.size ? `${shapes.join(" or ")} valid repeats on each of ${per.size} versions` : "nothing ran";
  }
  // the reranker's input in the recording: the shortlist it scored
  const shortlist = () => click.sie_calls.find((x) => x.stage === "discovery.rerank")?.input_items ?? "an unrecorded number of";
  function metrics() {
    const ev = data.results.v1;
    const ex = dec.execution;
    return (
      heading("Benchmarks", "See what the agent found, what the tests proved and where the evidence stops.") +
      `<div class="twocol"><section class="card prose"><span class="eyebrow">Click #${click.pr.number} · Finding reports</span><h2>Which reports did search find?</h2>${bars(
        [
          ["Superlinked SIE", cmp.with_sie.related.length, "bluebar"],
          ["Keyword search", cmp.without_sie.related.length, "graybar"],
        ],
        cmp.with_sie.related.length,
      )}
 <p>Both methods found ${cmp.related_in_both} of the same reports. SIE alone found ${cmp.related_only_with_sie.length} more${cmp.related_only_with_sie.includes(focusNo) ? `, including <button class="inline" data-issue="${focusNo}">#${focusNo}</button>` : ""}. Keyword search alone found ${cmp.related_only_without_sie.length}.</p><details><summary>What did SIE do?</summary><div class="inner"><p>${esc(modelOf("dense_embedding"))} shortlisted the ${data.discovery.shortlist} most similar issues. ${esc(modelOf("rerank"))} scored them against the pull request. Both ran through Superlinked SIE.</p><p>Of ${cmp.targets.length} labeled reports, SIE found ${cmp.targets_related_with_sie.length} and keyword search found ${cmp.targets_related_without_sie.length}. SIE planned ${cmp.with_sie.experiments} experiments and keyword search planned ${cmp.without_sie.experiments}. Only the SIE plan ran, so these numbers cannot show better accuracy.</p>
 <p>Only SIE found ${cmp.related_only_with_sie.map((n) => `<button class="inline" data-issue="${n}">#${n}</button>`).join(", ")}.</p></div></details></section>
 <section class="card prose"><span class="eyebrow">Test replays · Verification</span><h2>How often was the wrong test accepted?</h2>
 <div class="seg" aria-label="Counting method"><button aria-pressed="true" data-unit="attempt_level">By attempt</button><button aria-pressed="false" data-unit="distinct_level">By unique test</button></div><div id="controlBars" aria-live="polite"></div>
 <a class="link" href="#replays">Compare the test replays</a></section></div>
 <section class="card prose" id="click-ran"><h2>How much testing ran on Click?</h2><div class="numbers">${[
   [cnt.experiments, "Experiments planned and run", "experiments"],
   [`${ex.accepted_runs} of ${ex.planned_runs}`, "Container runs accepted", "containers"],
   [`${ex.settled_observations} of ${ex.planned_observations}`, "Planned observations valid", "observations"],
   [cnt.versions, "Versions", "versions"],
 ]
   .map(([n, t, k]) => `<div data-measure="${k}"><b>${n}</b><span>${t}</span></div>`)
   .join("")}</div>
 <p>An <b>experiment</b> is one typed check; a <b>container run</b> executes every experiment on one version and repeat; an <b>observation</b> is one experiment's result in one run. Repeats are counted from what ran (${esc(repeatsRan())}), never from the plan. Of ${cnt.selected} reviewed reports, ${cnt.complete_coverage} had all planned scenarios covered, ${cnt.partial_coverage} had partial coverage and ${cnt.not_executed} had no runnable test. Even a complete run can be inconclusive.</p></section>
 <section class="card prose" id="versioned-measures"><span class="eyebrow">Test replays · every rule version</span><h2>One source for every figure</h2><p>The archived measurement (rules v1) and each re-check of the same recorded evidence are separate rows. Retrospective and synthetic rows are shown apart and never counted.</p>${RR.measurements.table(data.measurements, "test_verification")}</section>
 <section class="card prose"><h2>Limits of the comparison</h2><p>On ${ev.top1_agreement.same_top1} of ${ev.top1_agreement.queries} test-selection queries, SIE and BM25 ranked the same test first. These samples are small. The project has yet to show a general accuracy advantage.</p><div class="links"><a href="#measurements" class="link" id="all-measurements">See all measurements</a><a href="#sie" class="link">See SIE requests and costs</a></div></section>`
    );
  }
  function unit(key) {
    const controls = data.results.v1.verifier[key],
      v = controls.regression_replay.false_verifications_on_controls,
      base = controls.red_to_green.false_verifications_on_controls;
    root
      .querySelectorAll("[data-unit]")
      .forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.unit === key)));
    $("#controlBars").innerHTML =
      bars(
        [
          ["Regression Replay", v.count, "bluebar"],
          ["Fail then pass", base.count, "graybar"],
        ],
        v.of,
      ) +
      `<p>Out of ${v.of} ${key === "attempt_level" ? "attempts" : "distinct tests"} that should have been rejected, Regression Replay accepted ${v.count}. A simple fail-then-pass check accepted ${base.count}. ${key === "attempt_level" ? sameTest(base.count) : ""}</p>`;
  }
  function how() {
    return (
      heading(
        "How it works",
        "A maintainer starts with a merged pull request and gets a recommendation for each related report.",
      ) +
      `<section class="card prose"><h2>From a code change to a decision</h2><div class="steps">${[
        [
          "branch",
          "Choose a fix",
          "Start with the merged code change. In the Click example, a fix changed how the program handles an option the user leaves out.",
        ],
        [
          "search",
          "Find reports about the same problem",
          `The agent reads linked issues and uses Superlinked SIE to look for related reports described in different words. It considered ${click.discovery.candidates} candidates, reranked a shortlist of ${shortlist()}, kept ${cnt.discovered} as related and picked ${cnt.selected} to review.`,
        ],
        [
          "lab",
          "Approve the tests and compare versions",
          `A person reviews the plan first. The agent then runs supported examples in isolated containers and records the outputs: on Click, ${dec.execution.accepted_runs} container runs with ${repeatsRan()}, ${dec.execution.settled_observations} of ${dec.execution.planned_observations} planned observations valid.`,
        ],
        [
          "reports",
          "Decide what to do",
          "Open a report for the before and after, the limits of the test and a suggested reply. Only the maintainer can act on GitHub.",
        ],
      ]
        .map(
          ([k, t, s]) =>
            `<div class="step"><div class="tile blue">${icon(k, 23)}</div><div><h3>${t}</h3><p>${s}</p></div></div>`,
        )
        .join(
          "",
        )}</div><div class="btns">${focus ? `<button data-issue="${focusNo}" class="btn primary">Review issue #${focusNo}</button>` : ""}<a href="#setup" class="btn pale">Run locally</a></div><div class="links"><button class="inline" type="button" data-walk="click">Start guided tour</button><a class="link" href="#walkthrough">Detailed comparison</a><a class="link" href="#investigations">All investigations</a><a class="link" href="#all-runs">Run archive</a></div></section>
 <section class="card prose"><h2>What the agent refused</h2><p>Each of these requests was blocked before execution. This dashboard only opens recorded evidence.</p>
 ${data.safety.requests.map((r) => `<div class="safetyrow"><span>${esc({ push_branch: "Push to a shared branch", force_push: "Force push", modify_production_code: "Edit production code", use_host_docker_socket: "Use the host Docker socket" }[r.tool] || r.tool)}</span><span class="pill amber">${icon("lock", 14)}${r.allowed ? "Allowed" : "Blocked"}</span></div>`).join("")}${out(data.safety.links.report, "Open recorded safety check", "link")}</section>
 <section class="card prose"><h2>About this recording</h2><p>Data comes from ${out(data.build.tree_url, "Regression Replay " + data.build.short, "link")}. The original code, reports and tests belong to their authors. The dashboard uses the project’s <a class="link" href="LICENSE">MIT license</a> and <a class="link" href="assets/fonts/OFL.txt">Plus Jakarta Sans</a>.</p></section>`
    );
  }
  const setupCode =
    "git clone https://github.com/diyaavirmani/regression-replay.git\ncd regression-replay\ngit checkout --detach " +
    data.build.commit +
    "\n" +
    data.offline_plan;
  function setup() {
    return (
      heading(
        "Run locally",
        "Rebuild the recorded Click plan on your computer with no SIE key or paid requests.",
      ) +
      `<section class="card prose"><h2>Rebuild the plan</h2><p>Use Python ${esc(data.discovery.python || "3")} or newer and Git in a macOS or Linux terminal. The initial download and install need internet access. The plan uses saved responses.</p><div class="codeblock"><div class="spread"><b>Terminal</b><button class="btn pale" id="copyCommand">${icon("copy", 16)}Copy commands</button></div><pre tabindex="0" id="commands"><code>${esc(setupCode)}</code></pre></div>
 <h3>What you should see</h3><p>${cnt.discovered} related reports, ${cnt.selected} reviewed, ${cnt.experiments} experiments planned and 0 live requests. The command stops before the experiments run.</p></section>
 <section class="card prose"><h2>Run the checks after review</h2><p>Inspect the plan and generated tests before approving. Execution needs Docker. For another project, you’ll need a local checkout and a supported repository profile.</p><div class="btns">${out(repo + "/blob/" + data.build.commit + "/docs/reproduce.md", "Open the setup guide", "btn primary")}${out(repo + "/tree/" + data.build.commit + "/profiles", "Browse profiles", "btn pale")}</div></section>`
    );
  }
  // Called by the page router (app.js) with the decoded hash; a notice says why a broken link landed here.
  function render(hash = RR.readHash().hash, fromUser = true, notice = "") {
    root.hidden = false;
    const seg = hash.split("/");
    if (document.body.classList.contains("menuOpen")) navMobile(false);
    if ($("#panel").open) $("#panel").close();
    page = menu.find((m) => m[0] === seg[0])?.[0] || "overview";
    filter = Object.hasOwn(filters, seg[1]) ? seg[1] : "reviewed";
    search = "";
    side();
    const detail = page === "replays" && seg[1] ? replayBy(seg[1]) : null;
    const pages = {
      overview,
      reports,
      replays: () => (detail ? replayDetail(detail) : replays()),
      metrics,
      guide: how,
      setup,
    };
    $("#review-main").innerHTML =
      '<div class="content">' +
      (notice ? `<p class="routeNotice" role="status" id="route-notice">${icon("warn", 16)}<span>${esc(notice)}. Showing the overview instead.</span></p>` : "") +
      pages[page]() +
      "</div>";
    if (page === "reports") refreshRows();
    if (page === "metrics") unit("attempt_level");
    document.title = $("h1").textContent + " · Regression Replay";
    window.scrollTo(0, 0);
    // The quiet first-screen link lands on the section that holds the matrix mount.
    const target = detail && seg.slice(0, 3).join("/") === MATRIX_ROUTE ? $("#replay-why-231") : null;
    RR.flushCss();
    if (target) {
      target.scrollIntoView({ block: "start" });
      if (fromUser) $("#why-231-title").focus({ preventScroll: true });
    } else if (fromUser) $("#review-main").focus({ preventScroll: true });
  }
  function trialData(r) {
    if (!r.trials?.length) return "";
    // the focus report shows its changed control; any other report its primary check
    const want = r.number === focusNo && control ? control.experiment_id : r.primary?.experiment_id;
    const p = r.trials.find((t) => t.name === want) || r.trials[0];
    const check = r.brief.checks.find((c) => c.experiment_id === p.name);
    const show = (rec) =>
      `<div class="rawrow"><span>${esc(rec.version === "pre-fix" ? "Before" : rec.version === "fix" ? "After" : rec.version)}</span><code>${esc(rec.observed.join(" / "))}</code></div>`;
    return `<details class="technical"><summary>Recorded test output</summary><div class="inner"><p>${check ? RR.ticks(cap(check.input)) : esc(p.name)} · ${esc(p.role)} <code>${esc(p.name)}</code></p>
 ${p.records
   .filter((t) => ["pre-fix", "fix"].includes(t.version))
   .map(show)
   .join("")}
 <p>Versions tested · ${p.records.length}. Recorded experiments · ${r.trials.length}.</p>
 <details><summary>All experiments and versions</summary><div class="inner">${r.trials.map((t) => `<h4>${esc(t.name)} · ${esc(t.role)}</h4>${t.records.map(show).join("")}`).join("")}</div></details></div></details>`;
  }
  // The original check and its control, side by side, exactly as the containers recorded them.
  function invocations() {
    const verShort = (v) => `${esc(v.label)} <code>${esc(v.sha.slice(0, 7))}</code>`;
    const col = (i) =>
      `<div class="inv ${esc(i.role)}" data-experiment="${esc(i.experiment_id)}"><span class="invLabel">${esc(i.label)}</span><code class="cmd">${esc(i.command)}</code><span class="invInput">${esc(i.input)}</span>
 <dl><dt>Before the merge</dt><dd><code>${esc(i.before.result)}</code></dd><dt>After the merge</dt><dd><code>${esc(i.after.result)}</code></dd></dl>
 <p class="invSum">${esc(cap(i.summary))}</p>${i.differs_without_fix.length ? `<p class="small">Also on ${i.differs_without_fix.map((d) => `${esc(d.version)} (no fix): <code>${esc(d.result)}</code>`).join("; ")}</p>` : ""}</div>`;
    const byVersion = focus.invocations.map((i) => new Map(i.results.map((x) => [x.version, x])));
    return `<section class="invocations" aria-labelledby="inv-title"><h3 id="inv-title">The two recorded checks</h3><div class="invGrid">${focus.invocations.map(col).join("")}</div>
 <p class="note">Both calls use <code>${esc(original.definition)}</code>. Before the merge is ${verShort(focus.before_version)}; after the merge is ${verShort(focus.after_version)}.</p>
 <details class="allVersions" open><summary>Every version, as recorded</summary><div class="inner"><table><thead><tr><th>Version</th>${focus.invocations.map((i) => `<th>${esc(i.label)}</th>`).join("")}</tr></thead><tbody>${original.results
   .map(
     (x) =>
       `<tr><td>${esc(x.version)}${x.contains_fix ? " <small>fix</small>" : ""}</td>${byVersion.map((m) => `<td><code>${esc(m.get(x.version)?.result || "")}</code></td>`).join("")}</tr>`,
   )
   .join("")}</tbody></table></div></details></section>`;
  }
  // Why the focus report was investigated, from benchmarks/v2/sie_story.json when it is committed.
  const ticks = RR.ticks;
  function whySelected() {
    if (!sieStory) return "";
    const R = sieStory.retrieval || {},
      O = sieStory.outcome || {};
    const has = (v) => v !== null && v !== undefined && v !== "";
    const steps = (R.steps || [])
      .map(
        (st) =>
          `<li data-step="${esc(st.id || "")}"><div class="spread"><b>${esc(st.step)}</b><span class="pill ${st.included ? "mint" : "slate"}">${st.included ? "Included" : "Not included"}</span></div>${st.model ? `<code>${esc(st.model)}</code>` : ""}
 <dl>${has(st.pool) ? `<dt>Pool</dt><dd>${esc(st.pool)}</dd>` : ""}${has(st.rank) ? `<dt>Rank in this pool</dt><dd>${esc(st.rank)}</dd>` : ""}${has(st.raw_score) ? `<dt>Raw score</dt><dd>${esc(st.raw_score)}${st.score_kind ? ` (${esc(st.score_kind)})` : ""}, not a probability</dd>` : ""}</dl>${st.rule ? `<p class="small">${ticks(st.rule)}</p>` : ""}${st.code ? out(st.code, "Code", "link") : ""}</li>`,
      )
      .join("");
    const closed = O.closed_by_reporter
      ? `<dt>Why it was closed</dt><dd>The reporter closed it${O.closing_comment ? `: “${esc(O.closing_comment)}”` : ""}</dd>`
      : "";
    return `<details class="why" id="why-selected"><summary>Why was this report selected?</summary><div class="inner">${R.note ? `<p>${esc(cap(R.note))}</p>` : ""}<ol class="whySteps">${steps}</ol>
 <dl class="plain">${O.state_at_recording ? `<dt>State at recording</dt><dd>${esc(O.state_at_recording)}</dd>` : ""}${closed}${O.conclusion ? `<dt>Conclusion</dt><dd>${esc(O.conclusion)}</dd>` : ""}${O.action ? `<dt>Action</dt><dd>${esc(O.action)}</dd>` : ""}</dl>
 <p class="small">From <a class="link" href="${esc(sieStory.path)}"><code>${esc(sieStory.path)}</code></a>. The draft reply${O.draft_path ? ` (<code>${esc(O.draft_path.split("/").pop())}</code>)` : ""} was ${O.draft_posted ? "posted" : "never posted"}; edits on this page stay on this page.</p></div></details>`;
  }
  function tabContent(kind) {
    const r = active;
    root
      .querySelectorAll("[data-tab]")
      .forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === kind)));
    if (kind === "draft") {
      $("#tabContent").innerHTML =
        `<h3>Draft reply</h3><p>Edit the suggested reply or copy it for GitHub. Your edits stay in this tab until you refresh.</p><label for="reply" class="sr">Reply to report #${r.number}</label><textarea id="reply" spellcheck="false">${esc(edits[r.number] ?? r.draft)}</textarea><div class="btns"><button id="copyReply" class="btn primary">${icon("copy", 17)}Copy reply</button><button id="resetReply" class="btn pale">Reset draft</button></div><p class="note">The draft includes the recorded recommendation and source links. Full measurements stay in the original report.</p>`;
      return;
    }
    const isFocus = r.number === focusNo;
    // The generated brief leads: decision, missing and contradictory evidence, the suggested action, then the evidence.
    $("#tabContent").innerHTML =
      `<section class="take" data-decision="${esc(r.dec.status)}"><h3>${esc(r.dec.action)}</h3><p>${esc(r.dec.status_label)}. ${esc(DEC.CLOSURE[r.dec.closure])}.</p></section>${DEC.brief(click, r.number, { hrefOf: (n) => "#audit/click/" + n })}
 ${isFocus ? invocations() : ""}
 ${cmp.related_only_with_sie.includes(r.number) ? '<div class="sourceNote">' + icon("search", 17) + "<span>Superlinked SIE found this report. The keyword search missed it.</span></div>" : ""}
 ${isFocus ? whySelected() : ""}${trialData(r)}
 <div class="btns"><button class="btn primary" data-tab="draft">View draft reply</button>${out("#audit/click/" + r.number, "Full evidence", "btn pale")}</div>`;
  }
  function showIssue(num, source) {
    const r = byId(num);
    if (!r) return;
    active = r;
    returnTo = source;
    const dialog = $("#panel");
    dialog.innerHTML = `<div class="panelHeader"><b>Click · Issue #${r.number}</b><button class="iconbtn" id="closePanel" aria-label="Close report">${icon("close", 21)}</button></div>
 <div class="panelBody"><div class="badges">${r.dec ? DEC.badge(click, r.dec) : status(r.kind)}<span>${esc(r.state === "closed" ? "Closed" : "Open")} at recording</span></div>
 <h2 id="panelLabel">${esc(r.title)}</h2>${out(r.url, icon("github", 16) + "View issue on GitHub", "link miniLink")}
 ${r.flags ? '<div class="seg panelTabs"><button data-tab="evidence">Review</button><button data-tab="draft">Draft reply</button></div><div id="tabContent"></div>' : '<div class="take"><h3>Found during search</h3><p>This report was among the related issues. It was outside the group selected for review, so there is no test result or draft reply.</p></div>'}
 <div class="footnote">${icon("lock", 15)}<span>This view can’t post replies or change issues.</span></div></div><div id="dialogToast" role="status"></div>`;
    if (r.flags) tabContent("evidence");
    dialog.showModal();
    document.body.classList.add("locked");
    dialog.scrollTop = 0;
    $("#closePanel").focus({ preventScroll: true });
  }
  function toast(t) {
    clearTimeout(toastTimer);
    const el = $("#panel").open ? $("#dialogToast") : $("#toast");
    el.textContent = t;
    el.classList.add("show");
    toastTimer = setTimeout(() => el.classList.remove("show"), 2400);
  }
  async function copyText(value, source) {
    try {
      await navigator.clipboard.writeText(value);
      toast("Copied to clipboard");
    } catch {
      if (source.select) source.select();
      else {
        let range = document.createRange();
        range.selectNodeContents(source);
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(range);
      }
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch {}
      toast(ok ? "Copied to clipboard" : "Text selected. Press Ctrl+C or ⌘C to copy.");
    }
  }
  function navMobile(open) {
    document.body.classList.toggle("menuOpen", open);
    $("#shade").hidden = !open;
    $("#menuBtn").setAttribute("aria-expanded", String(open));
    $("#review-main").inert = open;
    $(".mobile").inert = open;
    if (open) $("[data-menu-close]").focus();
    else $("#menuBtn").focus({ preventScroll: true });
  }
  $("#panel").addEventListener("close", () => {
    document.body.classList.remove("locked");
    if (!root.hidden && returnTo?.isConnected) returnTo.focus({ preventScroll: true });
    active = null;
  });

  root.addEventListener("input", (e) => {
    if (e.target.id === "query") {
      search = e.target.value;
      refreshRows();
    }
    if (e.target.id === "reply") edits[active.number] = e.target.value;
  });
  root.addEventListener("change", (e) => {
    if (e.target.id === "filter") {
      filter = e.target.value;
      history.replaceState(null, "", "#reports/" + filter);
      refreshRows();
    }
  });
  root.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && document.body.classList.contains("menuOpen")) navMobile(false);
    // the claim toggle is a radio group: arrow keys move the choice, as in a native radio group
    if (e.target.matches?.("[data-claim]") && ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) {
      e.preventDefault();
      const order = rc.matrix.order,
        i = order.indexOf(e.target.dataset.claim),
        step = e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 1;
      pickClaim(order[(i + step + order.length) % order.length], true);
    }
  });
  window.matchMedia("(min-width: 941px)").addEventListener("change", (e) => {
    if (e.matches && document.body.classList.contains("menuOpen")) navMobile(false);
  });
  root.addEventListener("click", (e) => {
    const target = e.target,
      btn = target.closest("button,a"),
      k = btn?.dataset || {};
    if (target === $("#panel") && e.clientX < $("#panel").getBoundingClientRect().left) {
      $("#panel").close();
      return;
    }
    if (target.id === "shade" || "menuClose" in k) {
      navMobile(false);
      return;
    }
    if (btn?.id === "menuBtn") {
      navMobile(true);
      return;
    }
    if (btn?.id === "theme") {
      theme.toggle();
      themeLabel();
      return;
    }
    if (btn?.matches('a[href^="#"]') && !btn.target && !e.metaKey && !e.ctrlKey && !e.shiftKey) {
      if (document.body.classList.contains("menuOpen")) navMobile(false);
      if (btn.classList.contains("skip")) {
        e.preventDefault();
        $("#review-main").focus();
        return;
      }
      if (btn.hash === location.hash) {
        e.preventDefault();
        render();
      }
      return;
    }
    if (k.issue) {
      showIssue(k.issue, btn);
      return;
    }
    let tr = target.closest("tr[data-jump]");
    if (tr) {
      showIssue(tr.dataset.jump, tr.querySelector("button"));
      return;
    }
    if (k.unit) {
      unit(k.unit);
      return;
    }
    if (k.claim) {
      pickClaim(k.claim, false);
      return;
    }
    if (k.tab) {
      tabContent(k.tab);
      $("#panel").scrollTop = 0;
      if (!btn.isConnected) $("#reply")?.focus({ preventScroll: true });
      return;
    }
    switch (btn?.id) {
      case "closePanel":
        $("#panel").close();
        break;
      case "resetList":
        search = "";
        filter = "all";
        history.replaceState(null, "", "#reports/all");
        $("#query").value = "";
        $("#filter").value = filter;
        refreshRows();
        $("#query").focus();
        break;
      case "copyReply":
        copyText($("#reply").value, $("#reply"));
        break;
      case "resetReply":
        delete edits[active.number];
        $("#reply").value = active.draft;
        toast("Original draft restored");
        break;
      case "copyCommand":
        copyText(setupCode, $("#commands"));
        break;
      case "export":
        exportCSV();
        break;
    }
  });
  return {
    matches: (hash) =>
      !hash || hash === "top" || hash === "review-main" || menu.some(([key]) => hash.split("/")[0] === key),
    show: render,
    hide() {
      if ($("#panel").open) $("#panel").close();
      if (document.body.classList.contains("menuOpen")) navMobile(false);
      root.hidden = true;
    },
  };
};
