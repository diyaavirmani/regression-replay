// Browser checks for the dashboard shell: detailed walkthrough, How it works, Results, Safety, Run locally
// and the run archive. Not part of the Python suite (CI has no browser).
//
//   python site/build.py --out /tmp/rr-site
//   python -m http.server 8765 --bind 127.0.0.1 --directory /tmp/rr-site &
//   PLAYWRIGHT=playwright node tests/browser/shell.cjs http://127.0.0.1:8765/
//
// Every expected figure is read from the built assets/data.json, never typed in here.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const base = process.argv[2] || "http://127.0.0.1:8765/";
const shots = process.env.SHOTS || "";
let failures = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failures++; };

// The parts of the page this file covers; investigations and audit views are checked by dashboard.cjs.
const SCOPES = { overview: "#workspace", walkthrough: ".topbar, #overview", how: "#how", results: "#results", run: "#run", "all-runs": "#all-runs" };
const KEY_CLASSES = [".muted", ".card-sub", ".kpi span", "th", ".tag", ".lede", ".page-sub", ".menu a", ".dec-meta", ".dec-note",
  ".dec-counts", ".tour-note", ".small", ".kicker", ".cond", ".verdict", ".next", ".status-pill", ".filter-label", ".rid", ".record dt",
  ".credit", ".mk-who", ".chip", ".cfg-name code", ".dbasis", ".dlegend dt", ".dsmall", ".dmeasure th"];

// Runs in the page: contrast of every visible text element in the scope against the opaque background behind it,
// and its font size. Colours are composited through translucent ancestors.
function audit({ scope, keys }) {
  const parse = (s) => {
    let m = s.match(/^rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)$/);
    if (m) return [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]];
    m = s.match(/^color\(srgb ([\d.e-]+) ([\d.e-]+) ([\d.e-]+)(?: \/ ([\d.]+))?\)$/);
    if (m) return [m[1] * 255, m[2] * 255, m[3] * 255, m[4] === undefined ? 1 : +m[4]];
    return null;
  };
  const over = (top, bottom) => { const a = top[3]; return [0, 1, 2].map((x) => top[x] * a + bottom[x] * (1 - a)).concat(1); };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const bgOf = (el) => {
    const layers = [];
    for (let n = el; n; n = n.parentElement) {
      const c = parse(getComputedStyle(n).backgroundColor);
      if (c && c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
    }
    let bg = [255, 255, 255, 1];
    for (const c of layers.reverse()) bg = over(c, bg);
    return bg;
  };
  const visible = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && !el.closest(".sr-only, .sr, [hidden]"); };
  const ownText = (el) => [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) || (el.matches("td, th") && el.textContent.trim());
  const roots = [...document.querySelectorAll(scope)];
  const els = roots.flatMap((r) => [r, ...r.querySelectorAll("*")]).filter((el) => !(el instanceof SVGElement) && ownText(el) && visible(el));
  const low = [], small = [], unparsed = [];
  for (const el of els) {
    const s = getComputedStyle(el), fs = parseFloat(s.fontSize), fg = parse(s.color);
    const name = `${el.tagName.toLowerCase()}${el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).join(".") : ""} "${el.textContent.trim().slice(0, 40)}"`;
    if (fs < 12) small.push(`${name} ${fs}px`);
    if (!fg) { unparsed.push(`${name} ${s.color}`); continue; }
    const bg = bgOf(el), r = ratio(over(fg, bg), bg);
    const large = fs >= 24 || (fs >= 18.66 && Number(s.fontWeight) >= 700);
    if (r < (large ? 3 : 4.5)) low.push(`${name} ${r.toFixed(2)}`);
  }
  const perKey = {};
  for (const k of keys) {
    const rs = roots.flatMap((r) => [...r.querySelectorAll(k)]).filter(visible).filter((el) => el.textContent.trim())
      .map((el) => { const fg = parse(getComputedStyle(el).color); const bg = bgOf(el); return fg ? ratio(over(fg, bg), bg) : null; }).filter((x) => x !== null);
    if (rs.length) perKey[k] = Math.min(...rs);
  }
  return { count: els.length, low, small, unparsed, perKey };
}

(async () => {
  const data = await (await fetch(base + "assets/data.json")).json();
  const click = data.v2.click, cov = click.coverage, R = data.results;
  const browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});
  const minContrast = {};

  for (const [width, height, scheme] of [[1280, 720, "light"], [1280, 720, "dark"], [1440, 900, "light"], [390, 844, "light"], [390, 844, "dark"]]) {
    const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme });
    await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(base).origin });
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    const label = `${width}x${height} ${scheme}`;
    const go = async (hash) => { await page.goto(base + "#" + hash, { waitUntil: "load" }); await page.waitForTimeout(150); };
    const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    const inView = (sel) => page.$eval(sel, (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth; });
    const shownPage = () => page.$eval("main", (m) => [...m.querySelectorAll(":scope > [data-page]")].filter((s) => !s.hidden).map((s) => s.id).join(","));
    const current = () => page.$$eval("[data-nav][aria-current='page']", (as) => as.map((x) => x.dataset.nav).join(","));

    // The full walkthrough keeps its original menu and comparison table. See review.cjs for the default workspace.
    await go("walkthrough");
    const menu = await page.evaluate(() => ({
      navs: [...document.querySelectorAll("nav")].filter((n) => n.querySelector("[data-nav]")).length,
      rail: document.querySelectorAll(".rail, .side-rail").length,
      labels: [...document.querySelectorAll("#site-menu a")].map((x) => x.textContent.replace(/\s*\(external\)/, "").replace("↗", "").trim()),
      name: document.querySelector(".brand .brand-name")?.textContent.trim(),
    }));
    check(menu.navs === 1 && menu.rail === 0, `${label} a single menu (${menu.navs} nav with page links, ${menu.rail} rails)`);
    check(JSON.stringify(menu.labels) === JSON.stringify(["Overview", "Investigations", "Results", "How it works", "Run locally", "GitHub"]), `${label} menu items: ${menu.labels.join(" / ")}`);
    check(menu.name === "Regression Replay", `${label} product name beside the logo`);

    // the first screen: one start, then three decisions with values from data.json
    const main = await page.$eval("#main-action", (x) => ({ text: x.textContent.trim(), href: x.getAttribute("href") }));
    check(main.href === `#investigations/${click.key}/decisions` && main.text.includes(`#${click.pr.number}`), `${label} main action "${main.text}" → ${main.href}`);
    check(await page.$eval("#tour-action", (b) => b.hasAttribute("data-walk") && !b.classList.contains("primary")), `${label} the guided tour is a separate secondary action`);
    check((await page.$$("#overview .btn.primary")).length === 1, `${label} one primary action on the overview`);
    const meta = await page.$eval(".dec-meta", (x) => x.textContent.replace(/\s+/g, " ").trim());
    const [owner, repo] = click.repository.split("/");
    check(meta.includes(`${owner} / ${repo} #${click.pr.number}`) && /read-only/i.test(meta), `${label} decisions header: ${meta}`);
    const sup = cov.issues.filter((i) => i.flags.closure_supported).map((i) => `#${i.number}`);
    const answer = await page.$eval(".dec-answer", (x) => x.textContent);
    check(sup.every((n) => answer.includes(n)), `${label} answer lists the supported reports ${sup.join(", ")}`);
    const rows = await page.$$eval(".dec-table tbody tr", (trs) => trs.map((tr) => ({
      n: Number(tr.querySelector(".dec-issue").textContent.replace("#", "")), href: tr.dataset.href, focus: tr.classList.contains("is-focus"),
      vals: [...tr.querySelectorAll(".val")].map((v) => ({ text: v.textContent, full: v.getAttribute("title") })),
      verdict: tr.querySelector(".verdict")?.textContent.trim(), next: tr.querySelector(".next")?.textContent.replace("→", "").trim(),
    })));
    check(rows.length === 3, `${label} decisions table has 3 rows (${rows.map((r) => "#" + r.n).join(", ")})`);
    const issueOf = (n) => cov.issues.find((i) => i.number === n);
    const kinds = rows.map((r) => issueOf(r.n)?.flags || {});
    check(kinds.some((f) => f.closure_supported) && kinds.some((f) => f.clarification) && kinds.some((f) => f.behaviour_changed), `${label} rows cover a supported closure, a disputed expectation and a changed control`);
    const pre = click.versions.find((v) => v.kind === "pre_fix").label, fix = click.versions.find((v) => v.kind === "fix").label;
    const shown = (t) => { let m = t.match(/^returned (.*) \(([^()]*)\)$/); if (m) return m[1]; m = t.match(/^exited (\d+)/); return m ? `exited ${m[1]}` : t; };
    for (const r of rows) {
      const i = issueOf(r.n);
      if (!i) { check(false, `${label} row #${r.n} is not a selected report`); continue; }
      const ids = (i.controls_changed || []).length ? [i.controls_changed[0].experiment_id] : i.experiments.map((e) => e.id);
      const match = click.outcomes.filter((o) => ids.includes(o.experiment_id)).find((o) => {
        const b = o.versions.find((v) => v.version === pre)?.observed?.[0], a = o.versions.find((v) => v.version === fix)?.observed?.[0];
        return r.vals.length === 2 && b === r.vals[0].full && a === r.vals[1].full && shown(b) === r.vals[0].text && shown(a) === r.vals[1].text;
      });
      check(!!match, `${label} #${r.n} ${r.vals.map((v) => v.text).join(" → ")} equals ${match ? match.experiment_id : "no recorded outcome"} at ${pre} and ${fix}`);
      check(r.verdict === i.reply.labels[0] && r.next === i.action && r.href === `#audit/${click.key}/${r.n}`, `${label} #${r.n} verdict "${r.verdict}", next "${r.next}", opens ${r.href}`);
    }
    const focus = rows.find((r) => r.focus);
    check(!!focus && issueOf(focus.n).flags.behaviour_changed && await page.$eval("#review-focus", (x) => x.getAttribute("href")) === `#audit/${click.key}/${focus.n}`,
      `${label} the focus row and "Review #${focus && focus.n}" point at the changed behaviour`);
    const control = rows.find((r) => (issueOf(r.n).controls_changed || []).length);
    if (control) {
      const note = await page.$eval(".dec-note", (x) => x.textContent);
      check(note.includes(`For #${control.n}, the comparison uses`), `${label} the note explains the control used for #${control.n}`);
    }
    check(await page.$$eval(".dec-table .val", (vs) => vs.every((v) => !/^returned /.test(v.textContent))), `${label} values are shown without the "returned" wrapper, quotes kept`);
    if (width >= 1280) {
      check(await inView("#main-action"), `${label} main action above the fold`);
      check(await page.$$eval(".dec-table tbody tr", (trs) => trs.every((tr) => tr.getBoundingClientRect().bottom <= innerHeight)), `${label} all decision rows above the fold`);
      check(await inView(".dec-note"), `${label} the decision note above the fold`);
    } else {
      check(await inView("#main-action"), `${label} one action in the first screen`);
      check(await page.$eval(".dec-table .verdict", (v) => { const r = v.getBoundingClientRect(); return r.bottom <= innerHeight && r.right <= innerWidth; }), `${label} first verdict readable in the first screen`);
      check(await page.$$eval(".intro .btn", (bs) => bs.filter((b) => b.getBoundingClientRect().width > 0).length) === 1, `${label} one visible action in the intro`);
      // the collapsed menu opens and closes
      check(!(await page.isVisible("#site-menu a[data-nav='results']")), `${label} menu collapsed behind the Menu button`);
      await page.click("#menu-toggle");
      check(await page.isVisible("#site-menu a[data-nav='results']") && await page.$eval("#menu-toggle", (b) => b.getAttribute("aria-expanded")) === "true", `${label} Menu button opens the menu`);
      await page.keyboard.press("Escape");
      check(!(await page.isVisible("#site-menu a[data-nav='results']")) && await page.$eval("#menu-toggle", (b) => b.getAttribute("aria-expanded")) === "false", `${label} Escape closes the menu`);
    }
    check(await overflow() === 0, `${label} overview has no horizontal scroll`);
    // a row opens its decision
    await page.click(`.dec-table tbody tr[data-href$="/${rows[1].n}"] td:first-of-type`, { position: { x: 2, y: 2 } });
    await page.waitForTimeout(150);
    check(page.url().endsWith(`#audit/${click.key}/${rows[1].n}`), `${label} clicking a row opens #audit/${click.key}/${rows[1].n}`);

    // routes: #how, #sie and #safety land in How it works; #all-runs in Investigations
    for (const [hash, pg, nav, part] of [["how", "how", "how", false], ["sie", "how", "how", false], ["safety", "how", "how", false], ["results", "results", "results", false],
      ["run", "run", "run", false], ["all-runs", "investigations", "investigations", true], ["investigations", "investigations", "investigations", true], ["walkthrough", "overview", "overview", false]]) {
      await go(hash);
      const ok = (await shownPage()) === pg && (await current()) === nav && (await page.isVisible("#all-runs")) === part;
      check(ok, `${label} #${hash} shows ${pg}${part ? " with the run archive" : ""}, menu marks ${nav}`);
      if (await overflow() > 0) check(false, `${label} #${hash} has horizontal overflow`);
    }

    // figures equal data.json
    const ab = R.v2.ablation_total;
    await go("sie");
    check(await inView("#sie-title") || await page.$eval("#sie-title", (x) => x.getBoundingClientRect().top < innerHeight), `${label} #sie scrolls to the SIE section`);
    const sieTitle = await page.textContent("#sie-title");
    check(sieTitle.startsWith(`${ab.calls_removed} fewer calls.`), `${label} SIE title "${sieTitle}"`);
    const optional = data.models.filter((m) => !m.default_on);
    const lead = await page.textContent("#sie-finding .lead");
    const offToday = await page.$$eval("#cfg-today + ul .tag", (ts) => ts.filter((t) => /^off/.test(t.textContent.trim())).length);
    check(/optional stages/.test(lead) && lead.includes(String(ab.calls_removed)) && offToday === optional.length,
      `${label} SIE finding explains the ${optional.length} optional stages (off today: ${offToday})`);
    const sp = R.v2.spend;
    const fmt = (n) => Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 });
    const spend = await page.$$eval("#sie-spend .kpi b", (bs) => bs.map((b) => b.textContent.trim()));
    check(spend.length === 4 && spend[2] === fmt(sp.ledger_requests), `${label} spend ledger (${spend.join(" / ")})`);
    check((await page.textContent("#sie-finding")).includes("Configuration used in the saved runs") && (await page.textContent("#sie-finding")).includes("Today's defaults"), `${label} saved-run configuration kept apart from today's defaults`);

    await go("results");
    const at = R.v1.verifier.attempt_level, rr = at.regression_replay.false_verifications_on_controls, rg = at.red_to_green.false_verifications_on_controls, ag = R.v1.top1_agreement;
    const mk = await page.$$eval("#results-findings .finding:first-child .markrow", (rs) => rs.map((r) => [r.querySelectorAll(".mark.bad").length, r.querySelectorAll(".mark").length]));
    check(JSON.stringify(mk) === JSON.stringify([[rr.count, rr.of], [rg.count, rg.of]]), `${label} marks ${mk.map((x) => x.join(" of ")).join(" vs ")} equal the verifier counts`);
    check((await page.textContent("#results-findings .finding:first-child .finding-title")) === `${rr.count} of ${rr.of} versus ${rg.count} of ${rg.of}`, `${label} finding title ${rr.count} of ${rr.of} versus ${rg.count} of ${rg.of}`);
    check((await page.textContent("#results-findings .finding:nth-child(2)")).includes(`${ag.same_top1} of ${ag.queries} queries`), `${label} BM25 tie ${ag.same_top1} of ${ag.queries}`);
    check((await page.textContent("#results-v1 .card-title")).trim() === "Test verification" && (await page.textContent("#results-v2 .card-title")).trim() === "Issue resolution", `${label} V1 "Test verification", V2 "Issue resolution"`);
    check(/small samples/i.test(await page.textContent("#results-findings")), `${label} small-sample caveat visible`);

    await go("safety");
    const s = data.safety, blocked = s.requests.filter((r) => !r.allowed);
    check((await page.textContent("#safety-body")).includes(`${blocked.length} of ${s.requests.length} blocked as intended`), `${label} safety: ${blocked.length} of ${s.requests.length} blocked as intended`);
    const denied = await page.$$eval("#safety-body li.denied:not(.allowed)", (ls) => ls.map((l) => {
      const bad = getComputedStyle(document.documentElement).getPropertyValue("--bad").trim(); const probe = document.createElement("i"); probe.style.color = bad; document.body.append(probe);
      const want = getComputedStyle(probe).color; probe.remove(); return [l.querySelector("b").textContent, getComputedStyle(l).borderLeftColor === want];
    }));
    check(denied.length === blocked.length && denied.every(([t, red], x) => t === blocked[x].tool && red), `${label} each denied action in red (${denied.map((d) => d[0]).join(", ")})`);
    const appr = click.approvals[0];
    const record = await page.textContent("#safety-body .record");
    check(!!appr && record.includes(appr.by) && record.includes(appr.digest) && record.includes(appr.channel), `${label} approval record shows who, channel and digest`);
    check(await page.isVisible("#safety-body .status-pill:has-text('Read-only · drafts stay local')"), `${label} "Read-only · drafts stay local" status`);

    await go("run");
    const paths = await page.$$eval("#run-body .path", (ps) => ps.map((p) => [p.querySelector(".card-title").textContent, !!p.querySelector(".credit"), !!p.querySelector(".needs li")]));
    check(JSON.stringify(paths.map((p) => p[0])) === JSON.stringify(["Browse recordings", "Run in Docker", "Use live SIE"]) && paths.every((p) => p[1] && p[2]), `${label} three run paths with needs and credits first`);
    check(/open a second terminal/i.test(await page.textContent("#run-browse")), `${label} step 1 says the server occupies the terminal and to open a second one`);

    // archive: rows, filters, copy run ID, links to logs
    await go("all-runs");
    const total = data.runs.length;
    check((await page.$$("#runs-table tbody tr")).length === total && (await page.textContent("#archive-count")) === `${total} of ${total} runs shown`, `${label} archive lists ${total} runs`);
    const visibleRows = () => page.$$eval("#runs-table tbody tr", (trs) => trs.filter((t) => !t.hidden).length);
    for (const key of ["project", "verdict"]) {
      const chips = await page.$$eval(`#runs-table [data-arch="${key}"]`, (bs) => bs.map((b) => [b.dataset.val, b.textContent]));
      let bad = 0;
      for (const [val, text] of chips) {
        await page.click(`#runs-table [data-arch="${key}"][data-val="${val}"]`);
        const n = Number(text.match(/\((\d+)\)$/)[1]);
        const pressed = await page.$eval(`#runs-table [data-arch="${key}"][data-val="${val}"]`, (b) => b.getAttribute("aria-pressed"));
        if ((await visibleRows()) !== n || pressed !== "true" || (await page.textContent("#archive-count")) !== `${n} of ${total} runs shown`) bad++;
      }
      await page.click(`#runs-table [data-arch="${key}"][data-val="all"]`);
      check(bad === 0 && chips.length > 2, `${label} archive ${key} filter: ${chips.length} chips, each count equals its rows`);
    }
    const p0 = await page.$eval('#runs-table [data-arch="project"]:not([data-val="all"])', (b) => b.dataset.val);
    const v0 = await page.$eval('#runs-table [data-arch="verdict"]:not([data-val="all"])', (b) => b.dataset.val);
    await page.click(`#runs-table [data-arch="project"][data-val="${p0}"]`);
    await page.click(`#runs-table [data-arch="verdict"][data-val="${v0}"]`);
    const both = await page.$$eval("#runs-table tbody tr", (trs, [p, v]) => trs.filter((t) => t.dataset.project === p && t.dataset.verdict === v).length, [p0, v0]);
    check((await visibleRows()) === both, `${label} project and verdict filters combine (${p0} + ${v0}: ${both})`);
    await page.click('#runs-table [data-arch="project"][data-val="all"]');
    await page.click('#runs-table [data-arch="verdict"][data-val="all"]');
    const labelsOk = await page.$$eval("#runs-table tbody tr", (trs) => trs.every((t) => t.querySelector(".run-label b")?.textContent.trim() && t.querySelector(".run-label .tag") && t.querySelector("pre.rid")));
    check(labelsOk, `${label} every run has a readable label and verdict, run ID on its own line`);
    const ids = await page.$$eval("#runs-table pre.rid", (ps) => ps.map((p) => p.textContent));
    check(JSON.stringify(ids) === JSON.stringify(data.runs.map((r) => r.run_id)), `${label} run IDs equal data.json`);
    const logs = await page.$$eval("#runs-table tbody tr", (trs) => trs.map((t) => [...t.querySelectorAll("a")].find((x) => x.textContent === "Logs and raw files")?.getAttribute("href")));
    check(logs.every((h, x) => !data.runs[x].report || h === data.runs[x].report.replace(/[^/]*$/, "")), `${label} each run links to its logs folder`);
    if (width === 1440 || width === 390) {
      const target = data.runs[data.runs.length - 1].run_id;
      await page.click(`#runs-table button[data-copy="${target}"]`);
      check((await page.evaluate(() => navigator.clipboard.readText())) === target, `${label} Copy puts the run ID on the clipboard`);
    }

    // contrast and minimum type size on every page this file covers
    for (const [hash, scope] of Object.entries(SCOPES)) {
      await go(hash);
      const res = await page.evaluate(audit, { scope, keys: KEY_CLASSES });
      check(res.low.length === 0, `${label} #${hash}: ${res.count} text elements at contrast ≥4.5 (≥3 large)${res.low.length ? ": " + res.low.slice(0, 6).join(" | ") : ""}`);
      check(res.small.length === 0, `${label} #${hash}: no text under 12px${res.small.length ? ": " + res.small.slice(0, 6).join(" | ") : ""}`);
      if (res.unparsed.length) check(false, `${label} #${hash}: colours not checked: ${res.unparsed.slice(0, 3).join(" | ")}`);
      for (const [k, r] of Object.entries(res.perKey)) minContrast[`${scheme} ${k}`] = Math.min(minContrast[`${scheme} ${k}`] ?? 99, r);
    }

    // focus ring on the main action, reached by keyboard
    if (width >= 1280) {
      await go("walkthrough");
      let tabs = 0;
      while (tabs++ < 30 && !(await page.evaluate(() => document.activeElement?.id === "main-action"))) await page.keyboard.press("Tab");
      const ring = await page.$eval("#main-action", (b) => { const s = getComputedStyle(b); return [s.outlineStyle, s.outlineWidth, b.matches(":focus-visible")]; });
      check(ring[0] === "solid" && ring[1] === "2px" && ring[2] && await inView("#main-action"), `${label} Tab reaches the main action after ${tabs - 1} presses with a 2px focus ring (${ring.slice(0, 2).join(" ")})`);
    }
    // the theme toggle switches the page
    if (width === 1440) {
      await go("walkthrough");
      await page.click("#theme-toggle");
      const dark = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
      const bg = await page.$eval("body", (b) => getComputedStyle(b).backgroundColor);
      check(dark === "dark" && /^rgb\((\d+), (\d+), (\d+)\)$/.test(bg) && bg.match(/\d+/g).slice(0, 3).every((x) => Number(x) < 60), `${label} theme toggle switches to dark (${bg})`);
      await page.evaluate(() => { try { localStorage.removeItem("rr-theme"); } catch { /* ignore */ } });
    }

    if (shots) { await go("overview"); await page.screenshot({ path: `${shots}/shell-${width}x${height}-${scheme}.png` }); }
    check(errors.length === 0, `${label} no console errors${errors.length ? ": " + errors.join(" | ") : ""}`);
    await ctx.close();
  }
  await browser.close();
  console.log("lowest contrast per key class:");
  for (const [k, r] of Object.entries(minContrast).sort()) console.log(`  ${k.padEnd(28)} ${r.toFixed(2)}`);
  console.log(failures ? `${failures} failure(s)` : "all shell checks passed");
  process.exit(failures ? 1 : 0);
})();
