/* Review workspace for the public dashboard. Use the same build data as the technical views.
   These are read-only records. Drafts are local to this page and never sent to GitHub. */
"use strict";
window.createReviewWorkspace = function createReviewWorkspace(data, { esc, safeHref, theme }) {
  const root = document.getElementById("workspace");
  const $ = (s) => root.querySelector(s);
  const click = data.v2.click;
  const cmp = data.sie_comparison.cases[click.slug];
  const repo = data.build.repo_url;
  const cnt = click.coverage.counts;
  const recordedDate = new Date(click.created_at).toLocaleDateString("en-US", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  const byNumber = new Map(click.coverage.issues.map((item) => [item.number, item]));
  const raw = new Map(
    [...click.outcomes, ...click.contrast_runs]
      .filter((row) => row.experiment_id)
      .map((row) => [row.experiment_id, row.versions]),
  );
  function toReport(candidate) {
    const record = byNumber.get(candidate.number);
    if (!record) return { ...candidate, kind: "other" };
    // Each report belongs to exactly one outcome bucket. Secondary recommendations can overlap.
    const kind = record.flags.closure_supported ? "fixed" : record.valid_evidence ? "unclear" : "none";
    const trials = record.experiments.map((exp) => ({
      name: exp.id,
      role: exp.role,
      records: raw.get(exp.id) || [],
    }));
    return {
      ...candidate,
      ...record,
      state: record.recorded_state.state,
      kind,
      trials,
      draft: click.regenerated.drafts[record.number].text.split(/\n\n<details>/)[0],
      info: story[record.number] || {
        title: record.title,
        action: record.action,
        reason: record.reasons.join(" "),
        limits: record.gaps.join(" "),
        next: record.action,
      },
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
  // Plain-language summaries for the frozen examples. IDs link the text to the exact
  // scenario (or control) whose raw measurements are shown in the report panel.
  const story = {
    3085: {
      title: "A command now requires a value",
      action: "Review the change",
      reason:
        "The command ran when the user supplied the name option without a value. After the fix, the same command stopped with an error.",
      limits:
        "A separate check caught this change. The original replay left the option out entirely, so it never reproduced the reported bug.",
      next: "Should the name option still work without a value? Confirm that with the maintainer before deciding whether to reopen the issue.",
      before: "Command accepted",
      after: "Value required",
      experiment: "i3085_s1_given",
      condition: "Passing the name option without a value",
    },
    3050: {
      title: "An omitted option returned the word “False”",
      action: "Keep closed for this case",
      reason:
        "Leaving out an option used to return the text “False”. After the fix, the program correctly leaves it unset.",
      limits: "The test reproduced this specific bug, then showed that the fix removed it.",
      next: "The tested case supports keeping this issue closed. If it recurs, ask for the exact command and Click version.",
      before: "Text “False”",
      after: "No value",
      experiment: "i3050_s2",
      condition: "Omitting the option with no default set",
    },
    3054: {
      title: "An explicit default still returns text",
      action: "Clarify expected behavior",
      reason: "The program still returned the word “False” when the default was explicitly set to false.",
      limits:
        "The discussion disagrees on what the program should return. An additional setup with a callback could not run.",
      next: "Ask the maintainer whether this option should return text or stay unset when omitted.",
      before: "Text “False”",
      after: "Text “False”",
      experiment: "i3054_s2",
      condition: "Omitting the option with a default of false",
    },
    3024: {
      title: "Flask stopped reloading in debug mode",
      action: "Keep closed for this case",
      reason:
        "The reload option was being switched off even when the user left it out. The fix leaves it unset.",
      limits:
        "The check covered the reported option. Three related configurations from comments still need tests.",
      next: "Keep the issue closed for this case and add tests for the other configurations.",
      before: "Reload forced off",
      after: "No override",
      experiment: "i3024_s1",
      condition: "Leaving out the reload option",
    },
    3025: {
      title: "A Click option overrode the MkDocs URL setting",
      action: "Keep closed for this case",
      reason:
        "Leaving out the directory URL option used to override the setting with false. After the fix, the option stays unset.",
      limits:
        "This verifies the Click option used by the report. The check did not run the entire MkDocs application.",
      next: "The evidence supports the closure for this specific configuration.",
      before: "Setting forced off",
      after: "No override",
      experiment: "i3025_s1",
      condition: "Leaving out the directory URL option",
    },
    2012: {
      title: "A flag passed through the wrong conversion step",
      action: "Add a targeted test",
      reason:
        "The reported setup used two options for the same destination. The agent could only test a related example from a comment.",
      limits:
        "That example returned the same number across all ten versions. It cannot establish what happened to the original report.",
      next: "Write a test with both options pointing to the same destination.",
      before: "Returned 1",
      after: "Returned 1",
      experiment: "i2012_s4",
      condition: "Related example from the comments",
    },
    3028: {
      title: "A prompt showed choices it would reject",
      action: "Add a targeted test",
      reason: "The prompt displayed values but expected people to enter the names behind them.",
      limits:
        "The replay tool cannot combine this kind of choice list with an interactive prompt. No test ran.",
      next: "Add a regression test that enters one of the displayed values.",
    },
    3084: {
      title: "An optional file path became mandatory",
      action: "Add a targeted test",
      reason: "The report combines two options that share a destination with a file path that must exist.",
      limits:
        "The replay tool could not represent that setup. The other examples lacked a known affected version.",
      next: "Add a test for the two options and name a version where the problem occurs.",
    },
    1992: {
      title: "A yes or no flag behaved unexpectedly in a prompt",
      action: "Request a small example",
      reason: "The report describes a problem with an optional flag in a prompt.",
      limits:
        "The agent could not extract a complete, runnable example. The recorded evidence cannot settle the question.",
      next: "Ask for a short example, the command used and the expected result.",
    },
  };
  const order = [3085, 3050, 3054, 3028, 3024, 3025, 2012, 3084, 1992];
  const priority = (n) => (order.includes(n) ? order.indexOf(n) : order.length);
  const all = click.related.map(toReport).sort((a, b) => priority(a.number) - priority(b.number));
  const reviewed = all.filter((x) => x.flags);
  const groups = {
    fixed: ["Fixed in tests", "check", "mint"],
    unclear: ["Inconclusive", "help", "amber"],
    none: ["No test ran", "dash", "slate"],
    other: ["Not reviewed", "search", "slate"],
  };
  const filters = {
    all: "All related",
    reviewed: "Reviewed",
    tested: "Tested",
    fixed: "Fixed in tests",
    unclear: "Inconclusive",
    none: "No test ran",
    other: "Not reviewed",
  };
  const subset = (f) =>
    f === "all"
      ? all
      : f === "tested"
        ? reviewed.filter((x) => x.valid_evidence)
        : f === "reviewed"
          ? reviewed
          : all.filter((x) => x.kind === f);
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
  function row(r) {
    const title = r.info ? r.info.title : r.title.replaceAll("`", "");
    return `<tr data-jump="${r.number}"><td><button class="issueName" data-issue="${r.number}"><span class="id">#${r.number}</span><span>${esc(title)}</span></button></td><td>${status(r.kind)}</td><td class="act">${esc(r.info?.action || "Read original report")}</td><td aria-hidden="true">${icon("more", 17)}</td></tr>`;
  }
  function table(data) {
    return `<table><thead><tr><th>Bug report</th><th>Test outcome</th><th>Next step</th><th aria-label="View"></th></tr></thead><tbody>${data.map(row).join("")}</tbody></table>`;
  }
  function overview() {
    const kpis = [
      ["search", "blue", "Related reports", "all"],
      ["list", "violet", "Reports reviewed", "reviewed"],
      ["lab", "cyan", "Reports tested", "tested"],
      ["check", "mint", "Fixed in tests", "fixed"],
    ];
    const r = byId(3085);
    return (
      heading(
        "Fix overview",
        `We replayed ${cnt.with_valid_evidence} of ${cnt.selected} closed bug reports. In ${cnt.closure_supported} cases, the bug disappeared after the fix.`,
        prLink(),
      ) +
      `<div class="stats">${kpis.map(([i, t, l, k]) => `<a href="#reports/${k}" class="stat card"><div class="tile ${t}">${icon(i, 24)}</div><div><strong>${subset(k).length}</strong><span>${l}</span></div></a>`).join("")}</div>
 <div class="insights">${donut()}<section class="card focus"><div class="spread"><h2>Needs your review</h2><span class="flag">${icon("flag", 15)} Issue #${r.number}</span></div><p>Using the name option without a value used to work. Now it fails. Was that intended?</p>
 ${pair(r.info.before, r.info.after)}
 <button class="btn primary" data-issue="3085">Review issue #3085</button></section></div>
 <section class="card listcard"><div class="spread tableTitle"><h2>Bug reports</h2><a href="#reports" class="link">View all ${reviewed.length} reviewed</a></div>${table(reviewed.slice(0, 4))}</section>
 <div class="footnote">${icon("lock", 15)}<span>${cnt.recorded_closed} reviewed reports were closed when recorded. Reviewing them here won’t change GitHub.</span></div>`
    );
  }
  function reports() {
    return (
      heading("Bug reports", "Choose a report to see what happened and what to do next.", prLink()) +
      `<section class="card listcard"><div class="tools"><div class="search">${icon("search", 18)}<input id="query" type="search" autocomplete="off" aria-label="Search by issue number or keyword" placeholder="Search reports" value="${esc(search)}"></div>
 <div class="select"><select id="filter" aria-label="Filter bug reports">${Object.entries(filters)
   .map(
     ([k, v]) => `<option value="${k}" ${k === filter ? "selected" : ""}>${v} (${subset(k).length})</option>`,
   )
   .join(
     "",
   )}</select>${icon("more", 16)}</div><button class="btn pale" id="export">${icon("download", 17)}Export CSV</button></div>
 <div class="listCount" aria-live="polite" id="count"></div><div id="reportRows"></div></section>
 <p class="note">The ${cnt.recorded_closed} reviewed reports were closed in the recorded snapshot. “Fixed in tests” applies only to the scenario tested.</p>`
    );
  }
  function found() {
    const term = search.toLowerCase().trim().replace(/^#/, "");
    return subset(filter).filter((r) =>
      [r.number, r.title, ...Object.values(r.info || {})].join(" ").toLowerCase().includes(term),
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
      ["Issue", "Original report", "Outcome", "Next step", "Coverage", "Recorded state", "GitHub link"],
      ...found().map((r) => [
        r.number,
        r.title,
        groups[r.kind][0],
        r.action || "Not reviewed",
        r.coverage || "N/A",
        r.state,
        r.url,
      ]),
    ];
    const csv = records
      .map((a) =>
        a
          .map((v) => {
            let s = String(v);
            if (/^[\s]*[=+@-]/.test(s)) s = "'" + s;
            return '"' + s.replaceAll('"', '""') + '"';
          })
          .join(","),
      )
      .join("\r\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" })),
      a = document.createElement("a");
    a.href = url;
    a.download = "click-3030-" + filter + ".csv";
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  function replays() {
    return (
      heading("Test replays", "Would the test have caught the bug someone actually reported?") +
      `<section class="card prose intro"><h2>Both tests went from failing to passing. Only one proved its claim.</h2><p>Regression Replay checks why the original test failed. Open either recording to inspect the test and the results of both attempts.</p></section>
 <div class="twocol">${["kestra", "humanize"]
   .map((key) => {
     const isK = key === "kestra",
       record = data.v1[key],
       r = record.attempts[0],
       pass = record.verdict === "VERIFIED";
     const runLabel = (side) => {
       const statuses = r.runs.filter((q) => q.side === side).map((q) => q.status);
       if (statuses.length === 2 && statuses[0] === statuses[1])
         return statuses[0][0].toUpperCase() + statuses[0].slice(1) + " twice";
       return statuses.join(", ");
     };
     return `<article class="card replay"><div class="spread"><h2>${isK ? "Kestra MongoDB #231" : "Humanize #479"}</h2><span class="pill ${pass ? "mint" : "amber"}">${icon(pass ? "check" : "help", 15)}${pass ? "Verified" : "Unverified"}</span></div><p>${isK ? "The chosen test checked a null next to a JSON wrapper. The report described a null inside it." : "The test reproduced the reported crash for a date far in the future. The same input worked after the fix."}</p>
 ${pair(runLabel("baseline"), runLabel("candidate"))}
 <div class="verdict">${isK ? "The test failed for another reason." : "The failure matched the reported error."}</div>
 <details><summary>Test and recorded runs</summary><div class="inner"><p>${isK ? "Superlinked SIE picked this test." : "BM25 picked this test for the holdout run."}</p><code>${esc(r.test)}</code>${r.runs.map((q) => `<div class="logrow"><span>${q.side === "baseline" ? "Before" : "After"} · Run ${q.repeat}</span><b>${esc(q.status)}</b><span>${q.duration_s.toFixed(1)} s</span></div>`).join("")}</div></details>
 ${out(record.links.report, "Open original report", "link")}</article>`;
   })
   .join(
     "",
   )}</div><p class="note">These check individual tests. Click #3030 checks several reports against one fix, so it has separate totals on the <a class="link" href="#overview">overview</a>.</p>`
    );
  }
  function bars(rows, max) {
    return `<div class="bars">${rows.map(([title, n, color]) => `<div class="barrow"><span>${title}</span><div class="rail"><div class="${color}" style="width:${(100 * n) / max}%"></div></div><b>${n}</b></div>`).join("")}</div>`;
  }
  function metrics() {
    const ev = data.results.v1;
    return (
      heading("Benchmarks", "See what the agent found, what the tests proved and where the evidence stops.") +
      `<div class="twocol"><section class="card prose"><span class="eyebrow">Click #3030 · Finding reports</span><h2>Which reports did search find?</h2>${bars(
        [
          ["Superlinked SIE", cmp.with_sie.related.length, "bluebar"],
          ["Keyword search", cmp.without_sie.related.length, "graybar"],
        ],
        cmp.with_sie.related.length,
      )}
 <p>Both methods found ${cmp.related_in_both} of the same reports. SIE alone found ${cmp.related_only_with_sie.length} more, including <button class="inline" data-issue="3085">#3085</button>. Keyword search alone found ${cmp.related_only_without_sie.length}.</p><details><summary>What did SIE do?</summary><div class="inner"><p>Qwen3-Embedding-4B shortlisted similar issues. Qwen3-Reranker-4B scored them against the pull request. Both ran through Superlinked SIE.</p><p>Both methods found all ${cmp.targets.length} labeled reports. SIE planned ${cmp.with_sie.experiments} experiments and keyword search planned ${cmp.without_sie.experiments}. Only the SIE plan ran, so these numbers cannot show better accuracy.</p>
 <p>Only SIE found ${cmp.related_only_with_sie.map((n) => `<button class="inline" data-issue="${n}">#${n}</button>`).join(", ")}.</p></div></details></section>
 <section class="card prose"><span class="eyebrow">Test replays · Verification</span><h2>How often was the wrong test accepted?</h2>
 <div class="seg" aria-label="Counting method"><button aria-pressed="true" data-unit="attempt_level">By attempt</button><button aria-pressed="false" data-unit="distinct_level">By unique test</button></div><div id="controlBars" aria-live="polite"></div>
 <a class="link" href="#replays">Compare the two test replays</a></section></div>
 <section class="card prose"><h2>How much testing ran on Click?</h2><div class="numbers">${[
   [cnt.experiments, "Experiments"],
   [cnt.versions, "Versions tested"],
   [cnt.repeats, "Runs per version"],
   [cnt.valid_container_runs, "Valid container runs"],
 ]
   .map(([n, t]) => `<div><b>${n}</b><span>${t}</span></div>`)
   .join("")}</div>
 <p>Of ${cnt.selected} reviewed reports, ${cnt.complete_coverage} had all planned scenarios covered, ${cnt.partial_coverage} had partial coverage and ${cnt.not_executed} had no runnable test. Even a complete run can be inconclusive.</p></section>
 <section class="card prose"><h2>Limits of the comparison</h2><p>On ${ev.top1_agreement.queries} test-selection queries, SIE and BM25 ranked the same test first every time. These samples are small. The project has yet to show a general accuracy advantage.</p><div class="links"><a href="#results" class="link">See all measurements</a><a href="#sie" class="link">See SIE requests and costs</a></div></section>`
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
      `<p>Out of ${v.of} ${key === "attempt_level" ? "attempts" : "distinct tests"} that should have been rejected, Regression Replay accepted ${v.count}. A simple fail-then-pass check accepted ${base.count}. ${key === "attempt_level" ? "Both mistakes involved the same test." : ""}</p>`;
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
          `The agent reads linked issues and uses Superlinked SIE to look for related reports described in different words. It found ${cnt.discovered} candidates and picked ${cnt.selected} to review.`,
        ],
        [
          "lab",
          "Approve the tests and compare versions",
          "A person reviews the plan first. The agent then runs supported examples in isolated containers, twice on each version, and records the outputs.",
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
        )}</div><div class="btns"><button data-issue="3085" class="btn primary">Review issue #3085</button><a href="#setup" class="btn pale">Run locally</a></div><div class="links"><button class="inline" type="button" data-walk="click">Start guided tour</button><a class="link" href="#walkthrough">Detailed comparison</a><a class="link" href="#investigations">All investigations</a><a class="link" href="#all-runs">Run archive</a></div></section>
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
      `<section class="card prose"><h2>Rebuild the plan</h2><p>Use Python 3.11 or newer and Git in a macOS or Linux terminal. The initial download and install need internet access. The plan uses saved responses.</p><div class="codeblock"><div class="spread"><b>Terminal</b><button class="btn pale" id="copyCommand">${icon("copy", 16)}Copy commands</button></div><pre tabindex="0" id="commands"><code>${esc(setupCode)}</code></pre></div>
 <h3>What you should see</h3><p>${cnt.discovered} related reports, ${cnt.selected} reviewed, ${cnt.experiments} experiments planned and 0 live requests. The command stops before the experiments run.</p></section>
 <section class="card prose"><h2>Run the checks after review</h2><p>Inspect the plan and generated tests before approving. Execution needs Docker. For another project, you’ll need a local checkout and a supported repository profile.</p><div class="btns">${out(repo + "/blob/" + data.build.commit + "/docs/reproduce.md", "Open the setup guide", "btn primary")}${out(repo + "/tree/" + data.build.commit + "/profiles", "Browse profiles", "btn pale")}</div></section>`
    );
  }
  function render(hash = location.hash.slice(1), fromUser = true) {
    root.hidden = false;
    const seg = hash.split("/");
    if (document.body.classList.contains("menuOpen")) navMobile(false);
    if ($("#panel").open) $("#panel").close();
    page = menu.find((m) => m[0] === seg[0])?.[0] || "overview";
    filter = Object.hasOwn(filters, seg[1]) ? seg[1] : "reviewed";
    search = "";
    side();
    const pages = { overview, reports, replays, metrics, guide: how, setup };
    $("#review-main").innerHTML = '<div class="content">' + pages[page]() + "</div>";
    if (page === "reports") refreshRows();
    if (page === "metrics") unit("attempt_level");
    document.title = $("h1").textContent + " · Regression Replay";
    window.scrollTo(0, 0);
    if (fromUser) $("#review-main").focus({ preventScroll: true });
  }
  function trialData(r) {
    if (!r.trials?.length) return "";
    const p = r.trials.find((t) => t.name === r.info.experiment) || r.trials[0];
    const show = (rec) =>
      `<div class="rawrow"><span>${esc(rec.version === "pre-fix" ? "Before" : rec.version === "fix" ? "After" : rec.version)}</span><code>${esc(rec.observed.join(" / "))}</code></div>`;
    return `<details class="technical"><summary>Recorded test output</summary><div class="inner"><p>${esc(r.info.condition || p.name)} · ${esc(p.role)}</p>
 ${p.records
   .filter((t) => ["pre-fix", "fix"].includes(t.version))
   .map(show)
   .join("")}
 <p>Versions tested · ${p.records.length}. Recorded experiments · ${r.trials.length}.</p>
 <details><summary>All experiments and versions</summary><div class="inner">${r.trials.map((t) => `<h4>${esc(t.name)} · ${esc(t.role)}</h4>${t.records.map(show).join("")}`).join("")}</div></details></div></details>`;
  }
  function tabContent(kind) {
    const r = active,
      info = r.info;
    root
      .querySelectorAll("[data-tab]")
      .forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tab === kind)));
    if (kind === "draft") {
      $("#tabContent").innerHTML =
        `<h3>Draft reply</h3><p>Edit the suggested reply or copy it for GitHub. Your edits stay in this tab until you refresh.</p><label for="reply" class="sr">Reply to report #${r.number}</label><textarea id="reply" spellcheck="false">${esc(edits[r.number] ?? r.draft)}</textarea><div class="btns"><button id="copyReply" class="btn primary">${icon("copy", 17)}Copy reply</button><button id="resetReply" class="btn pale">Reset draft</button></div><p class="note">The draft includes the recorded recommendation and source links. Full measurements stay in the original report.</p>`;
      return;
    }
    $("#tabContent").innerHTML =
      `<section class="take"><h3>${esc(info.action)}</h3><p>${esc(info.next)}</p></section><h3>${r.valid_evidence ? "What the check showed" : "What the report described"}</h3><p>${esc(info.reason)}</p>${r.valid_evidence && info.before ? pair(info.before, info.after) : ""}
 <h3>${r.valid_evidence ? "What this tells us" : "Why no test ran"}</h3><p>${esc(info.limits)}</p>
 ${cmp.related_only_with_sie.includes(r.number) ? '<div class="sourceNote">' + icon("search", 17) + "<span>Superlinked SIE found this report. The keyword search missed it.</span></div>" : ""}
 ${trialData(r)}
 <div class="btns"><button class="btn primary" data-tab="draft">View draft reply</button>${out("#audit/click/" + r.number, "Full evidence", "btn pale")}</div>`;
  }
  function showIssue(num, source) {
    const r = byId(num);
    if (!r) return;
    active = r;
    returnTo = source;
    const dialog = $("#panel");
    dialog.innerHTML = `<div class="panelHeader"><b>Click · Issue #${r.number}</b><button class="iconbtn" id="closePanel" aria-label="Close report">${icon("close", 21)}</button></div>
 <div class="panelBody"><div class="badges">${status(r.kind)}<span>${esc(r.state === "closed" ? "Closed" : "Open")} at recording</span></div>
 <h2 id="panelLabel">${esc(r.info?.title || r.title)}</h2>${out(r.url, icon("github", 16) + "View issue on GitHub", "link miniLink")}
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
