// Browser checks for the case pages under Investigations: the tours, the case header, the three views, the decisions
// table, the selected issue and its draft reply. Not part of the Python suite (CI has no browser).
//
//   python site/build.py --out /tmp/rr-site
//   python -m http.server 8765 --bind 127.0.0.1 --directory /tmp/rr-site &
//   PLAYWRIGHT=playwright node tests/browser/case.cjs http://127.0.0.1:8765/
//
// Every expected figure, number, title and commit is read from the built assets/data.json, never typed in here.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const base = process.argv[2] || "http://127.0.0.1:8765/";
let failures = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failures++; };
const hashOf = (page) => decodeURIComponent(new URL(page.url()).hash);
const times = (n) => (n === 1 ? "once" : n === 2 ? "twice" : `${n} times`);

// The open sections of an issue's detail panel, in order, derived from decision.json and the generated brief:
// missing evidence first, the three lead cards, then the brief's parts that have data, the draft and the local command.
function leadSections(c, n) {
  const d = c.decision.issues.find((x) => x.number === n), b = c.briefs[String(n)];
  return ["missing", "What changed", "What remains uncertain", "Next action",
    ...(b && b.sources.length ? ["reported"] : []), "checks",
    ...(d.evidence.planned && d.evidence.planned_observations ? ["repeats"] : []),
    ...(b && b.timeline ? ["timeline"] : []),
    ...(b && (b.duplicate || (b.duplicates || []).length) ? ["duplicates"] : []),
    "Draft reply", "post"];
}

// wait until the page stops scrolling (tour steps scroll smoothly)
async function settle(page) {
  let last = -1, same = 0;
  for (let k = 0; k < 60 && same < 3; k++) {
    const y = await page.evaluate(() => window.scrollY);
    same = y === last ? same + 1 : 0;
    last = y;
    await page.waitForTimeout(70);
  }
}
async function open(page, hash) {
  await page.goto(base + "#" + hash, { waitUntil: "load" });
  await page.waitForTimeout(150);
}
function track(page) {
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
}

(async () => {
  const data = await (await fetch(base + "assets/data.json")).json();
  const click = data.v2.click, cov = click.coverage, k = cov.counts, issues = cov.issues;
  const draftIssue = (issues.find((i) => i.group === "closure_supported" && i.coverage === "complete") || issues[0]).number;
  const draft = click.regenerated.drafts[draftIssue];
  const browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});

  // ---------------------------------------------------------------- tours: every stop, keyboard only, two window sizes
  for (const [width, height] of [[1363, 936], [682, 468]]) {
    const ctx = await browser.newContext({ viewport: { width, height } });
    const page = await ctx.newPage();
    const errors = track(page);
    for (const key of ["click", "kestra", "humanize"]) {
      const label = `${width}x${height} ${key} tour`;
      await open(page, `investigations/${key}/decisions`);
      // reach "Play walkthrough" with Tab from the case title, then start it with Enter
      await page.focus("#case-title");
      let reached = false;
      for (let t = 0; t < 40 && !reached; t++) {
        await page.keyboard.press("Tab");
        reached = await page.evaluate(() => document.activeElement?.id === "walk-start");
      }
      check(reached, `${label}: Tab reaches "Play walkthrough"`);
      if (!reached) continue;
      await page.keyboard.press("Enter");
      let n = 0, total = null, triedBack = false;
      for (let guard = 0; guard < 12; guard++) {
        await settle(page);
        if (!(await page.isVisible("#walk"))) break;
        const m = await page.evaluate(() => {
          const r = (el) => { const b = el.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, left: b.left, right: b.right }; };
          const t = document.querySelector("[data-walk-target]"), top = document.querySelector(".topbar");
          return { step: document.querySelector("#walk-step").textContent, active: document.activeElement?.id, vh: innerHeight, vw: innerWidth,
            next: r(document.querySelector("#walk-next")), walk: r(document.querySelector("#walk")), header: top ? r(top) : null,
            target: t ? r(t) : null, targetName: t ? (t.id ? "#" + t.id : t.className) : null, text: document.querySelector("#walk-title").textContent };
        });
        const sm = m.step.match(/^Step (\d+) of (\d+)$/);
        n++;
        if (!sm) { check(false, `${label}: step label "${m.step}"`); break; }
        total = total ?? Number(sm[2]);
        const where = `${label} step ${n}/${total} (${m.text})`;
        check(Number(sm[1]) === n && Number(sm[2]) === total, `${where}: reads "Step ${n} of ${total}"`);
        check(m.active === "walk-next", `${where}: focus is on Next`);
        check(m.next.top >= 0 && m.next.bottom <= m.vh && m.next.left >= 0 && m.next.right <= m.vw, `${where}: Next is inside the viewport`);
        check(!m.header || m.walk.top >= m.header.bottom - 1, `${where}: the tour bar sits below the site header`);
        check(!!m.target, `${where}: its evidence target exists${m.target ? "" : " (none marked)"}`);
        if (m.target) {
          const visible = m.target.bottom > m.walk.bottom && m.target.top < m.vh && m.target.right > 0 && m.target.left < m.vw;
          check(visible, `${where}: target ${m.targetName} is in view below the tour bar`);
          check(m.target.top >= m.walk.bottom - 2, `${where}: target ${m.targetName} starts below the tour bar, not under it`);
        }
        // Back once, with Shift+Tab then Enter; focus stays on Back, and Tab returns to Next
        if (n === 3 && !triedBack) {
          triedBack = true;
          await page.keyboard.press("Shift+Tab");
          const onBack = await page.evaluate(() => document.activeElement?.id === "walk-prev");
          await page.keyboard.press("Enter");
          await settle(page);
          check(onBack && (await page.textContent("#walk-step")) === `Step 2 of ${total}` && await page.evaluate(() => document.activeElement?.id === "walk-prev"),
            `${label}: Back returns to step 2 and keeps focus on Back`);
          await page.keyboard.press("Tab");
          check(await page.evaluate(() => document.activeElement?.id === "walk-next"), `${label}: Tab from Back reaches Next`);
          await page.keyboard.press("Enter");
          n = 2;
          continue;
        }
        if (n === total) check((await page.textContent("#walk-next")).trim() === "Finish", `${label}: the last step offers Finish`);
        await page.keyboard.press("Enter");
      }
      check(total !== null && n === total, `${label}: visited all ${total} stops`);
      check(!(await page.isVisible("#walk")) && await page.evaluate(() => document.activeElement?.id === "walk-start"),
        `${label}: Finish closes the tour and returns focus to "Play walkthrough"`);
    }
    // Escape leaves a tour
    await page.click("#walk-start");
    await settle(page);
    await page.keyboard.press("Escape");
    check(!(await page.isVisible("#walk")), `${width}x${height} Escape exits the tour`);
    check(errors.length === 0, `${width}x${height} tours: no console errors${errors.length ? ": " + errors.join(" | ") : ""}`);
    await ctx.close();
  }

  // ---------------------------------------------------------------- desktop: header, history, tables, detail and draft
  {
    const ctx = await browser.newContext({ viewport: { width: 1363, height: 936 } });
    await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(base).origin });
    const page = await ctx.newPage();
    const errors = track(page);
    const L = "1363";

    // index: case cards only there; a case page has the compact switcher instead
    await open(page, "investigations");
    check((await page.$$("#case-tabs .case-tab")).length === 3 && await page.isVisible("#case-tabs") && !(await page.isVisible("#case-panel")),
      `${L} the index lists the 3 recorded cases`);
    await open(page, "investigations/click/decisions");
    check(!(await page.isVisible("#case-tabs")) && await page.isVisible("#case-switch"), `${L} a case page hides the cards and shows "Change case"`);

    // views: exactly Decisions, Experiments, Files; old view names redirect
    const views = await page.$$eval(".views .view-tab", (as) => as.map((x) => [x.textContent.trim(), x.getAttribute("aria-current")]));
    check(JSON.stringify(views.map((v) => v[0])) === JSON.stringify(["Decisions", "Experiments", "Files"]) && views[0][1] === "page",
      `${L} views are Decisions / Experiments / Files with Decisions current`);
    for (const [old, want] of [["summary", "#investigations/click/decisions"], ["execution", "#investigations/click/experiments"],
      ["sie", "#investigations/click/files"], ["evidence", "#investigations/click/files"], ["issues", "#audit/click/candidates"],
      ["drafts", `#audit/click/${draftIssue}`]]) {
      await open(page, `investigations/click/${old}`);
      check(hashOf(page) === want, `${L} old view #investigations/click/${old} redirects to ${want} (got ${hashOf(page)})`);
    }
    check(await page.isVisible("#audit-detail #draft-out"), `${L} the old drafts link opens the reply inside the selected issue #${draftIssue}`);

    // header: repo, PR, dates and the recorded state; commits only under Run details
    await open(page, "investigations/click/decisions");
    const head = await page.textContent("#case-panel .case-head");
    check(head.includes(click.repository) && head.includes(`PR #${click.pr.number}`) && head.includes("Recorded · read-only · nothing is posted to GitHub"),
      `${L} header keeps repository, PR #${click.pr.number} and the read-only line`);
    const merge7 = click.pr.merge_sha.slice(0, 7), ev7 = click.evidence_commit.short;
    check(!head.includes(merge7) && !head.includes(ev7), `${L} header itself carries no commit hashes`);
    check(await page.$eval("#run-details", (d) => d.tagName === "DETAILS" && !d.open), `${L} Run details starts closed`);
    await page.click("#run-details > summary");
    const rd = await page.innerText("#run-details");
    check(await page.$eval("#run-details", (d) => d.open) && rd.includes(merge7) && rd.includes(click.pr.base_sha.slice(0, 7)) && rd.includes(ev7),
      `${L} Run details shows the merge ${merge7}, parent and evidence ${ev7} commits`);
    const est = await page.innerText("#case-established");
    check(est.includes(`${k.discovered} related reports`) && est.includes(`${k.selected} reviewed`) && est.includes(`${k.with_valid_evidence} produced executed evidence`) &&
      est.includes(`${k.without_executable_scenarios} had no runnable test`), `${L} the header says what the run established, from coverage counts`);
    check(!/pick one|then switch/i.test(await page.innerText("#investigations")), `${L} no "pick one, then switch" directions`);

    // change case: the menu opens, Escape closes it, a choice switches the case
    await page.click("#case-switch");
    check(await page.isVisible("#case-menu") && await page.getAttribute("#case-switch", "aria-expanded") === "true" &&
      await page.evaluate(() => !!document.activeElement?.closest("#case-menu")), `${L} Change case opens a menu and focuses it`);
    await page.keyboard.press("Escape");
    check(!(await page.isVisible("#case-menu")) && await page.evaluate(() => document.activeElement?.id === "case-switch"), `${L} Escape closes the menu back to its button`);
    await page.click("#case-switch");
    await page.click('#case-menu a[href="#investigations/kestra/decisions"]');
    await page.waitForTimeout(200);
    check(hashOf(page) === "#investigations/kestra/decisions" && (await page.textContent("#case-title")).includes(`#${data.v2.kestra.pr.number}`),
      `${L} Change case switches to Kestra #${data.v2.kestra.pr.number}`);
    await page.goBack();
    await page.waitForTimeout(200);
    check(hashOf(page) === "#investigations/click/decisions" && (await page.textContent("#case-title")).includes(`#${click.pr.number}`), `${L} Back returns to Click`);

    // the decisions table: the reviewed reports by default, lead columns first, text similarity after the decision, frozen header
    const heads = await page.$$eval(".audit-table thead th", (ths) => ths.map((t) => t.textContent.trim()));
    check(JSON.stringify(heads.slice(0, 4)) === JSON.stringify(["Issue", "Decision", "Recommendation", "Evidence"]), `${L} reviewed table leads with Issue / Decision / Recommendation / Evidence`);
    // the Decision column shows the decision record's status and closure on every reviewed row
    const decCells = await page.$$eval(".audit-table tbody tr[data-issue-row]", (rs) => rs.map((r) => [Number(r.dataset.issueRow), r.dataset.status, r.dataset.closure]));
    check(JSON.stringify(decCells.sort((x, y) => x[0] - y[0])) === JSON.stringify(click.decision.issues.map((i) => [i.number, i.status, i.closure]).sort((x, y) => x[0] - y[0])),
      `${L} the Decision column matches decision.json on all ${decCells.length} rows`);
    check(heads.includes("Text similarity") && heads.indexOf("Text similarity") > heads.indexOf("Recommendation") && !heads.some((h) => /^score$/i.test(h)),
      `${L} "Text similarity" comes after the decision (${heads.join(" / ")})`);
    check(await page.isVisible("text=cannot tell whether a fix worked"), `${L} text similarity is explained`);
    check((await page.$$(".audit-table tbody tr[data-href]")).length === k.selected &&
      (await page.textContent('.list-toggle [aria-current="true"]')).includes(`(${k.selected})`), `${L} default list is the ${k.selected} reviewed reports`);
    check(await page.$eval(".audit-table thead th", (th) => getComputedStyle(th).position === "sticky"), `${L} the table header is frozen`);
    await page.evaluate(() => { const t = document.querySelector(".audit-table"); window.scrollTo(0, t.getBoundingClientRect().top + scrollY + 160); });
    await page.waitForTimeout(100);
    const frozen = await page.evaluate(() => { const th = document.querySelector(".audit-table thead th").getBoundingClientRect(), hb = document.querySelector(".topbar")?.getBoundingClientRect().bottom || 0; return th.top >= hb - 1 && th.top <= hb + 4; });
    check(frozen, `${L} scrolled down, the header row stays just under the site header`);
    const noRunnable = await page.$$eval(".audit-table tbody td[data-label='Evidence']", (tds) => tds.filter((x) => /No runnable test/.test(x.textContent)).length);
    check(noRunnable === k.without_executable_scenarios, `${L} "No runnable test" on ${noRunnable} rows (data: ${k.without_executable_scenarios})`);

    // rows open #audit/click/<n>; selection lives in the URL and history
    const [A, B] = [issues[0].number, issues[1].number];
    await page.click(`.audit-table tr[data-href$="/${A}"] td[data-label="How found"]`);
    await page.waitForTimeout(200);
    check(hashOf(page) === `#audit/click/${A}` && (await page.textContent("#audit-detail-title")).includes(`#${A}`), `${L} clicking a row opens #audit/click/${A}`);
    await page.click(`.audit-table tr[data-href$="/${B}"] td[data-label="How found"]`);
    await page.waitForTimeout(200);
    check(hashOf(page) === `#audit/click/${B}`, `${L} a second row opens #audit/click/${B}`);
    await page.goBack(); await page.waitForTimeout(200);
    check(hashOf(page) === `#audit/click/${A}` && (await page.textContent("#audit-detail-title")).includes(`#${A}`), `${L} Back reselects #${A}`);
    await page.goBack(); await page.waitForTimeout(200);
    check(hashOf(page) === "#investigations/click/decisions" && !(await page.isVisible("#audit-detail")), `${L} Back again clears the selection`);
    await page.goForward(); await page.waitForTimeout(200);
    check(hashOf(page) === `#audit/click/${A}` && await page.isVisible("#audit-detail"), `${L} Forward reselects #${A}`);
    await page.goForward(); await page.waitForTimeout(200);
    check(hashOf(page) === `#audit/click/${B}` && (await page.textContent("#audit-detail-title")).includes(`#${B}`), `${L} Forward again reselects #${B}`);

    // all candidates: a separate list, count from data, with its own filters and empty states
    await open(page, "audit/click/candidates");
    const togg = await page.textContent('.list-toggle [aria-current="true"]');
    check(click.related.length === k.discovered && togg.includes(`All ${k.discovered} candidates`), `${L} candidates view is "All ${k.discovered} candidates"`);
    check((await page.$$("#issue-table tbody tr")).length === k.discovered, `${L} candidates table lists all ${k.discovered}`);
    const cheads = await page.$$eval("#issue-table thead th", (ths) => ths.map((t) => t.textContent.trim()));
    check(cheads.indexOf("Text similarity") > cheads.indexOf("Recommendation") && cheads[0] === "Issue", `${L} candidates: text similarity after the decision`);
    const notRev = await page.$$eval("#issue-table td[data-label='Recommendation']", (tds) => tds.filter((x) => x.textContent.trim() === "Not reviewed").length);
    check(notRev === k.discovered - k.selected, `${L} "Not reviewed" on ${notRev} candidates (data: ${k.discovered - k.selected})`);
    for (const cf of await page.$$eval("[data-cf]", (bs) => bs.map((b) => b.dataset.cf))) {
      await page.click(`[data-cf="${cf}"]`);
      const t = await page.textContent(`[data-cf="${cf}"]`), n = Number(t.match(/\((\d+)\)$/)[1]);
      const rows = (await page.$$("#issue-table tbody tr")).length;
      check(rows === n && await page.getAttribute(`[data-cf="${cf}"]`, "aria-pressed") === "true", `${L} candidate filter ${t.trim()} shows ${rows} rows`);
    }
    await page.click('[data-cf="all"]');

    // external links are labelled, in every view of every case
    for (const h of ["investigations/click/decisions", `audit/click/${draftIssue}`, "audit/click/candidates", "investigations/click/experiments",
      "investigations/click/files", "investigations/kestra/decisions", "investigations/kestra/experiments", "investigations/kestra/files",
      "investigations/humanize/decisions", "investigations/humanize/experiments", "investigations/humanize/files"]) {
      await open(page, h);
      const links = await page.$$eval("#investigations a[href^='http']", (as) => as.map((x) => [x.href, `${x.textContent} ${x.getAttribute("aria-label") || ""}`]));
      const bad = links.filter(([, t]) => !/external/i.test(t));
      check(bad.length === 0, `${L} #${h}: all ${links.length} outside links are labelled external${bad.length ? ": " + bad.map(([u]) => u).join(" ") : ""}`);
    }

    // the selected issue: number and title, recorded state, then what changed / what remains uncertain / next action
    for (const i of issues) {
      await open(page, `audit/click/${i.number}`);
      const title = await page.textContent("#audit-detail-title");
      check(title.trim().startsWith(`#${i.number}`) && title.includes(i.title), `${L} #${i.number}: detail leads with number and title`);
      const st = i.recorded_state, line = await page.textContent("#audit-detail .state-line");
      check(line.includes(`${st.state === "closed" ? "Closed" : "Open"} at recording`) && line.includes(st.retrieved_at ? "GitHub snapshot" : ""), `${L} #${i.number}: "${line.trim()}"`);
      const secs = await page.$$eval("#audit-detail [data-sec]", (els) => els.map((e) => [e.dataset.sec, e.tagName, e.hasAttribute("open")]));
      const lead = leadSections(click, i.number);
      check(JSON.stringify(secs.slice(0, lead.length).map((s) => s[0])) === JSON.stringify(lead),
        `${L} #${i.number}: missing evidence first, then what changed / uncertain / next action, the generated brief, the draft and the local command (${secs.slice(0, lead.length).map((s) => s[0]).join(" / ")})`);
      check(secs.slice(lead.length).length > 0 && secs.slice(lead.length).every(([, tag, o]) => tag === "DETAILS" && !o), `${L} #${i.number}: the other ${secs.length - lead.length} sections are closed disclosures`);
      const next = await page.innerText('#audit-detail [data-sec="Next action"]');
      const closedNote = i.reasons.find((x) => /already closed/i.test(x));
      if (closedNote) check(next.toLowerCase().includes(closedNote.toLowerCase().replace(/\.$/, "")), `${L} #${i.number}: Next action carries the saved "already closed" explanation`);
      // a closed issue is never told to stay open (data-driven: fails until the engine's wording is regenerated)
      if (st.state === "closed") check(!/keep open/i.test(next), `${L} #${i.number}: closed at recording and the next action does not say "Keep open" (recorded action: ${i.action})`);
      const tests = i.experiments.reduce((s, e) => s + (click.outcomes.find((o) => o.experiment_id === e.id)?.versions.length || 0), 0);
      const shown = await page.$$eval('#audit-detail [data-sec="Show test results"] .ver-table tbody tr', (r) => r.length);
      check(shown === tests, `${L} #${i.number}: "Show test results" holds the ${tests} recorded version results`);
    }
    // the resolved, fully covered report carries no warning (yellow) fill in the decision panels
    await open(page, `audit/click/${draftIssue}`);
    const yellow = await page.evaluate(() => {
      const probe = document.createElement("i"); probe.style.background = "var(--warn-soft)"; document.body.append(probe);
      const warn = getComputedStyle(probe).backgroundColor; probe.remove();
      return [...document.querySelectorAll("#audit-detail, #audit-detail .lead-sec, #audit-detail .draft-sec, .audit-table tr.sel > td")]
        .filter((x) => getComputedStyle(x).backgroundColor === warn).length;
    });
    check(yellow === 0, `${L} resolved #${draftIssue}: no warning fill on its panels or row`);

    // draft reply: Preview / Raw, archived link, copy with a visible Copied state, local edit + Reset
    check(await page.getAttribute('[data-dmode="preview"]', "aria-pressed") === "true" && await page.isVisible(".draft-preview") && !(await page.isVisible(".draft-raw")),
      `${L} draft opens in Preview`);
    const pv = await page.evaluate(() => { const p = document.querySelector(".draft-preview"); return { text: p.textContent, script: p.querySelectorAll("script, iframe, img, style").length,
      on: [...p.querySelectorAll("*")].some((e) => [...e.attributes].some((a) => /^on/i.test(a.name))), bad: [...p.querySelectorAll("a")].some((a) => !/^(https:|#|[a-z0-9._/-]+$)/i.test(a.getAttribute("href") || "")) }; });
    check(!/\*\*|<details|<summary|\|\s*---/.test(pv.text) && !pv.script && !pv.on && !pv.bad, `${L} Preview renders the Markdown (no raw markup, no scripts or handlers, safe links)`);
    await page.click('[data-dmode="raw"]');
    check(await page.getAttribute('[data-dmode="raw"]', "aria-pressed") === "true" && await page.getAttribute('[data-dmode="preview"]', "aria-pressed") === "false" &&
      (await page.textContent(".draft-raw")) === draft.text && !(await page.isVisible(".draft-preview")), `${L} Raw shows the archived Markdown exactly`);
    await page.click('[data-dmode="preview"]');
    const archived = async () => page.$eval("a[data-archived]", (x) => [x.getAttribute("href"), x.textContent]);
    const arch0 = await archived();
    check(arch0[0] === draft.path && arch0[1] === draft.path, `${L} link to the exact archived draft ${draft.path}`);
    await page.click("[data-copy-reply]");
    await page.waitForTimeout(100);
    check((await page.textContent("[data-copy-reply] .lbl")) === "Copied" && /Copied/.test(await page.textContent(".draft-status")) &&
      await page.getAttribute(".draft-status", "aria-live") === "polite", `${L} Copy reply shows a visible, announced "Copied" state`);
    check((await page.evaluate(() => navigator.clipboard.readText())) === draft.text, `${L} the clipboard holds the archived reply`);
    await page.click("[data-dedit]");
    check(await page.isVisible(".draft-edit textarea") && (await page.inputValue(".draft-edit textarea")) === draft.text, `${L} Edit locally starts from the archived text`);
    check(await page.isVisible(".edit-note") && /Local edit, not saved/.test(await page.textContent(".edit-note")), `${L} the edit is labelled "Local edit, not saved"`);
    const hostile = 'LOCAL-EDIT <img src=x onerror="window.__xss=1"> **bold** [x](javascript:window.__xss=2) <script>window.__xss=3</script>';
    await page.fill(".draft-edit textarea", hostile);
    check(await page.isVisible("[data-dreset]"), `${L} Reset appears once the text differs`);
    await page.click("[data-copy-reply]");
    await page.waitForTimeout(100);
    check((await page.evaluate(() => navigator.clipboard.readText())) === hostile && /local edit/i.test(await page.textContent(".draft-status")), `${L} Copy reply copies the local edit and says so`);
    await page.click('[data-dmode="preview"]');
    const safe = await page.evaluate(() => { const p = document.querySelector(".draft-preview");
      return { tags: p.querySelectorAll("img, script").length, js: [...p.querySelectorAll("a")].some((a) => /^javascript:/i.test(a.getAttribute("href") || "")), xss: window.__xss, bold: p.querySelector("strong")?.textContent, text: p.textContent }; });
    check(!safe.tags && !safe.js && safe.xss === undefined && safe.bold === "bold" && safe.text.includes("<img"), `${L} Preview of a hostile edit stays inert (text only, no tags, no javascript: link)`);
    check(JSON.stringify(await archived()) === JSON.stringify(arch0), `${L} the archived link is unchanged by the local edit`);
    await page.click("[data-dreset]");
    await page.click('[data-dmode="raw"]');
    check((await page.textContent(".draft-raw")) === draft.text && !(await page.isVisible("[data-dreset]")) && !(await page.isVisible(".edit-note")),
      `${L} Reset restores the archived text and clears the edit label`);
    check(JSON.stringify(await archived()) === JSON.stringify(arch0), `${L} the archived link is unchanged after Reset`);

    // experiments: an issue chosen in the grid carries its title and decision to the draft
    const inChart = issues.find((i) => i.experiments.some((e) => click.outcomes.find((o) => o.experiment_id === e.id)?.versions.length));
    await open(page, `investigations/click/experiments/${inChart.number}`);
    const chip = await page.textContent('.issue-strip .chip[aria-current="true"]');
    check(chip.includes(`#${inChart.number}`) && chip.includes(inChart.title.slice(0, 20)), `${L} experiments: #${inChart.number} is selected with its title`);
    check((await page.textContent(".strip-sel")).includes(inChart.action), `${L} experiments: the selected issue shows its decision "${inChart.action}"`);
    await page.click('.strip-sel a:has-text("Open its decision and draft reply")');
    await page.waitForTimeout(200);
    check(hashOf(page) === `#audit/click/${inChart.number}` && await page.isVisible("#draft-out"), `${L} experiments: one link opens #${inChart.number}'s decision and draft`);

    // V1 cases: the verdict's reason right under the title; commits below it, under Run details
    for (const key of ["kestra", "humanize"]) {
      const r = data.v1[key], att = r.attempts[0];
      const base_ = att.runs.filter((x) => x.side === "baseline"), cand = att.runs.filter((x) => x.side === "candidate");
      const types = [...new Set(base_.map((x) => x.failure_type))];
      const lead = base_.length && cand.length && types.length === 1 && types[0] && base_.every((x) => x.status === "failed" && x.failure_match === true) &&
        cand.every((x) => x.status === "passed") ? `The same test failed ${times(base_.length)} with ${types[0]} and passed ${times(cand.length)} after the fix.` : r.headline;
      await open(page, `investigations/${key}/decisions`);
      const pos = await page.evaluate(() => ["#case-title", "#case-established .est-lead", "#run-details"].map((s) => document.querySelector(s)?.getBoundingClientRect().top ?? -1));
      const estLead = await page.textContent("#case-established .est-lead");
      check(estLead.includes(att.verdict) && estLead.includes(lead), `${L} ${key}: the verdict and its reason follow the title: "${lead}"`);
      check(pos[0] >= 0 && pos[0] < pos[1] && pos[1] < pos[2], `${L} ${key}: title, then reason, then Run details`);
      const top = await page.innerText("#case-panel .case-head") + await page.innerText("#case-established");
      check(!top.includes(r.baseline.slice(0, 7)) && !top.includes(r.candidate.slice(0, 7)), `${L} ${key}: no commit hashes above Run details`);
      await page.click("#run-details > summary");
      const rdv = await page.innerText("#run-details");
      check(rdv.includes(r.baseline.slice(0, 7)) && rdv.includes(r.candidate.slice(0, 7)), `${L} ${key}: baseline and fix commits are under Run details`);
      check(new RegExp(r.strategy.replace(/_/g, "."), "i").test(await page.textContent("#case-panel .case-kind")), `${L} ${key}: the test strategy (${r.strategy}) sits with the case label`);
      check((await page.textContent("#verdict-h")).includes(att.verdict.toLowerCase()) &&
        (await page.$$eval("#verdict .decision-why li", (li) => li.length)) === att.reasons.length, `${L} ${key}: one verdict block with its ${att.reasons.length} recorded reason(s)`);
      check((await page.$$("#verdict")).length === 1 && (await page.$$("text=" + lead)).length <= 1, `${L} ${key}: the verdict is stated once`);
    }
    check(errors.length === 0, `${L} no console errors${errors.length ? ": " + errors.join(" | ") : ""}`);
    await ctx.close();
  }

  // ---------------------------------------------------------------- copy blocked: the reply is selected and the shortcut shown
  {
    const ctx = await browser.newContext({ viewport: { width: 1363, height: 936 } });
    await ctx.addInitScript(() => {
      Object.defineProperty(Clipboard.prototype, "writeText", { configurable: true, value: () => Promise.reject(new DOMException("Write permission denied.", "NotAllowedError")) });
    });
    const page = await ctx.newPage();
    const errors = track(page);
    await open(page, `audit/click/${draftIssue}`);
    await page.click("[data-copy-reply]");
    await page.waitForTimeout(150);
    const st = await page.evaluate(() => ({ text: document.querySelector(".draft-status").textContent, err: document.querySelector(".draft-status").classList.contains("is-error"),
      sel: getSelection().toString(), raw: !document.querySelector(".draft-raw").hidden, lbl: document.querySelector("[data-copy-reply] .lbl").textContent }));
    check(st.err && /⌘C|Ctrl\+C/.test(st.text) && st.lbl === "Copy reply", `copy blocked: the failure is announced with the shortcut ("${st.text}")`);
    check(st.raw && st.sel.trim() === draft.text.trim(), `copy blocked: the raw reply is selected for the keyboard shortcut`);
    await page.click("[data-dedit]");
    await page.click("[data-copy-reply]");
    await page.waitForTimeout(150);
    const ta = await page.evaluate(() => { const t = document.querySelector(".draft-edit textarea"); return document.activeElement === t && t.selectionStart === 0 && t.selectionEnd === t.value.length; });
    check(ta, `copy blocked while editing: the whole edit is selected in the text box`);
    check(errors.length === 0, `copy blocked: no console errors${errors.length ? ": " + errors.join(" | ") : ""}`);
    await ctx.close();
  }

  // ---------------------------------------------------------------- phone: identifiers stay whole; a view selector replaces the tabs
  for (const scheme of ["light", "dark"]) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, colorScheme: scheme });
    const page = await ctx.newPage();
    const errors = track(page);
    const L = `390 ${scheme}`;
    for (const key of ["click", "kestra", "humanize"]) {
      await open(page, `investigations/${key}/decisions`);
      const ids = await page.$$eval("#case-panel .case-ids .nw", (els) => els.map((e) => [e.textContent.trim(), e.getClientRects().length]));
      const pr = ids.find(([t]) => /^PR #\d+/.test(t));
      check(!!pr && pr[1] === 1, `${L} ${key}: "${pr ? pr[0].replace(/\s*\(.*$/, "") : "PR"}" stays on one line`);
      check(!(await page.isVisible(".views")) && await page.isVisible("#view-select"), `${L} ${key}: a view selector replaces the tabs`);
      const o = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      check(o <= 0, `${L} ${key}: no horizontal overflow (${o}px)`);
    }
    await open(page, "investigations/click/decisions");
    await page.selectOption("#view-select", "experiments");
    await page.waitForTimeout(200);
    check(hashOf(page) === "#investigations/click/experiments" && await page.inputValue("#view-select") === "experiments", `${L} choosing Experiments in the selector opens it`);
    await page.click("#case-switch");
    const menu = await page.$eval("#case-menu", (m) => { const b = m.getBoundingClientRect(); return b.left >= 0 && b.right <= innerWidth; });
    check(menu, `${L} the Change case menu fits the screen`);
    await page.keyboard.press("Escape");
    for (const h of [`audit/click/${draftIssue}`, "audit/click/candidates", "investigations/click/files", "investigations/kestra/decisions", "investigations/kestra/experiments",
      "investigations/kestra/files", "investigations/humanize/decisions", "investigations/humanize/experiments", "investigations/humanize/files"]) {
      await open(page, h);
      const o = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      check(o <= 0, `${L} #${h}: no horizontal overflow (${o}px)`);
      // open every disclosure so their contents count too; visually hidden text (sr-only, clipped headers) is skipped
      await page.evaluate(() => document.querySelectorAll("#investigations details").forEach((d) => { d.open = true; }));
      const small = await page.evaluate(() => [...document.querySelectorAll("#investigations *")].filter((e) => {
        if (!e.offsetParent || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) || e.closest(".sr-only")) return false;
        const b = e.getBoundingClientRect();
        return b.width > 1 && b.height > 1 && parseFloat(getComputedStyle(e).fontSize) < 12;
      }).map((e) => `${e.tagName.toLowerCase()}.${e.className} "${e.textContent.trim().slice(0, 24)}"`).slice(0, 5));
      check(small.length === 0, `${L} #${h}: no visible text under 12px${small.length ? ": " + small.join(", ") : ""}`);
    }
    check(errors.length === 0, `${L} no console errors${errors.length ? ": " + errors.join(" | ") : ""}`);
    await ctx.close();
  }

  await browser.close();
  console.log(failures ? `${failures} failure(s)` : "all case checks passed");
  process.exit(failures ? 1 : 0);
})();
