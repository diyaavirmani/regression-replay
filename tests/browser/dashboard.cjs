// Browser checks for the built dashboard. Not part of the Python suite (CI has no browser).
//
//   python site/build.py --out /tmp/rr-site
//   python -m http.server 8765 --bind 127.0.0.1 --directory /tmp/rr-site &
//   npm install playwright@1 && npx playwright install chromium   # once, anywhere
//   PLAYWRIGHT=playwright node tests/browser/dashboard.cjs http://127.0.0.1:8765/
//
// Every expected figure is read from the built assets/data.json, never typed in here.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const base = process.argv[2] || "http://127.0.0.1:8765/";
const shots = process.env.SHOTS || "";
let failures = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failures++; };

(async () => {
  const data = await (await fetch(base + "assets/data.json")).json();
  const click = data.v2.click, cov = click.coverage;
  const browser = await chromium.launch();

  for (const [width, scheme] of [[1366, "light"], [1440, "light"], [1440, "dark"], [390, "light"], [390, "dark"]]) {
    const ctx = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 900 }, colorScheme: scheme, acceptDownloads: true });
    await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(base).origin });
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    const label = `${width}px ${scheme}`;
    const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

    // pages and deep links, each loaded directly (as after a refresh)
    for (const hash of ["overview", "investigations/click/summary", "investigations/click/drafts", "audit", "audit/click",
      "audit/click/review", "audit/humanize", "audit/kestra", ...cov.issues.map((i) => `audit/click/${i.number}`), "sie", "results", "safety", "run", "all-runs"]) {
      await page.goto(base + "#" + hash, { waitUntil: "load" });
      await page.waitForTimeout(150);
      const o = await overflow();
      if (o > 0) check(false, `${label} #${hash} has ${o}px horizontal overflow`);
    }
    check(true, `${label} every page and audit deep link loaded without horizontal overflow`);

    // summary figures equal the aggregation in data.json
    await page.goto(base + "#audit/click", { waitUntil: "load" });
    const kpis = await page.$$eval("#audit-summary .kpi b", (els) => els.map((e) => e.textContent.trim()));
    const k = cov.counts;
    check(JSON.stringify(kpis) === JSON.stringify([String(k.discovered), String(k.selected), `${k.with_observations} of ${k.selected}`,
      String(k.without_executable_scenarios), String(k.closure_supported), String(k.review_recommended)]), `${label} summary cards match coverage counts ${kpis.join(" / ")}`);
    check(await page.isVisible("text=not their live status"), `${label} recorded status is labelled as a snapshot`);

    // filters: every chip's count equals its rows; search by number and by title
    for (const key of await page.$$eval("[data-af]", (bs) => bs.map((b) => b.dataset.af))) {
      await page.click(`[data-af="${key}"]`);
      const btn = await page.$(`[data-af="${key}"]`);
      const [name, n] = (await btn.textContent()).match(/^(.*) \((\d+)\)$/).slice(1);
      const rows = await page.$$eval(".audit-table tbody tr", (r) => r.filter((x) => !x.querySelector("td[colspan]")).length);
      if (rows !== Number(n)) check(false, `${label} filter ${name}: ${rows} rows, chip says ${n}`);
      check(await btn.evaluate((b) => b.getAttribute("aria-pressed") === "true"), `${label} filter ${name} pressed (${n})`);
    }
    await page.click('[data-af="all"]');
    await page.fill("#audit-q", String(cov.issues[0].number));
    check((await page.$$(".audit-table tbody tr")).length === 1, `${label} search by number`);
    await page.fill("#audit-q", "zzzz-no-such-title");
    check(await page.isVisible("text=No selected report matches"), `${label} empty search result is explained`);
    await page.fill("#audit-q", "");

    // keyboard: tab to the first issue link, Enter opens the detail panel with a stable hash
    const first = cov.issues[0].number;
    await page.focus(`.audit-table a[href$="/${first}"]`);
    await page.keyboard.press("Enter");
    await page.waitForTimeout(200);
    check(page.url().endsWith(`#audit/click/${first}`) && await page.isVisible("#audit-detail"), `${label} keyboard opens #${first} at a stable link`);
    check((await page.$$("#audit-detail .audit-sec")).length === 13, `${label} detail panel has the 13 sections`);
    await page.reload({ waitUntil: "load" });
    check(await page.isVisible(`#audit-detail >> text=#${first}`), `${label} detail survives a refresh`);

    // copy reply and copy link (clipboard), exports (download, generated locally)
    if (width === 1440 && scheme === "light") {
      await page.click('#audit-detail [data-copy]:has-text("Copy reply")');
      const copied = await page.evaluate(() => navigator.clipboard.readText());
      check(copied === click.regenerated.drafts[first].text, `${label} copy reply puts the regenerated draft on the clipboard`);
      await page.click('#audit-detail [data-copy]:has-text("Copy investigation link")');
      check((await page.evaluate(() => navigator.clipboard.readText())).endsWith(`#audit/click/${first}`), `${label} copy investigation link`);
      for (const kind of ["md", "json"]) {
        const [dl] = await Promise.all([page.waitForEvent("download"), page.click(`[data-export="${kind}"]`)]);
        const text = require("fs").readFileSync(await dl.path(), "utf8");
        if (kind === "json") {
          const j = JSON.parse(text);
          check(j.issues.length === cov.issues.length && j.counts.selected === k.selected && /nothing was posted/.test(j.source), `${label} JSON export (${j.issues.length} issues)`);
        } else check(text.includes("| Issue |") && text.includes("never posted"), `${label} Markdown export`);
      }
      // external links are marked; the overview feed links to internal evidence first
      const unmarked = await page.$$eval("#audit a.ext", (as) => as.filter((x) => !/external/i.test(x.textContent)).length);
      check(unmarked === 0, `${label} every GitHub link in the audit is marked external`);
      await page.goto(base + "#overview", { waitUntil: "load" });
      const feed = await page.$$eval("#overview-recs .feed-item", (items) => items.map((x) => [x.querySelector(".fi-main")?.getAttribute("href"), x.querySelector("a.ext")?.textContent]));
      check(feed.length > 0 && feed.every(([h, e]) => /^#audit\/click\/\d+$/.test(h) && /external/i.test(e || "")), `${label} recommendation feed: internal link first, GitHub marked external`);
      // missing data: an investigation where nothing ran still renders, with no outcome claims
      await page.goto(base + "#audit/kestra", { waitUntil: "load" });
      const table = page.locator("#audit-table-card");
      check(await table.getByText("nothing executed").first().isVisible() && await table.getByText("Reproduced and resolved").count() === 0,
        `${label} Kestra audit (nothing executed) renders honestly`);
      await page.goto(base + "#audit/click/999999", { waitUntil: "load" });
      check(await page.isVisible("text=is not among the selected reports"), `${label} unknown issue in a deep link is explained`);
    }
    if (shots) await page.screenshot({ path: `${shots}/audit-${width}-${scheme}.png`, fullPage: false });
    check(errors.length === 0, `${label} no console errors${errors.length ? ": " + errors.join(" | ") : ""}`);
    await ctx.close();
  }
  await browser.close();
  console.log(failures ? `${failures} failure(s)` : "all browser checks passed");
  process.exit(failures ? 1 : 0);
})();
