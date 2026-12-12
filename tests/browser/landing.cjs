// Browser checks for the landing page (assets/landing.js): the bare URL shows it, #console shows the console,
// every figure equals the built data, the replay player steps through the recorded lines, the calls to action go
// where they should, copy buttons copy, and nothing scrolls sideways at 390 px.
//
//   python site/build.py --out /tmp/rr-site
//   python -m http.server 8765 --bind 127.0.0.1 --directory /tmp/rr-site &
//   PLAYWRIGHT=playwright node tests/browser/landing.cjs http://127.0.0.1:8765/
//
// Every expected value is read from the built assets/data.json, never typed in here.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const base = process.argv[2] || "http://127.0.0.1:8765/";
let failures = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failures++; };
const at = (obj, path) => path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
const fmt = (v, d) => (d ? Number(v).toFixed(d) : Number(v).toLocaleString("en-US"));

(async () => {
  const data = await (await fetch(base + "assets/data.json")).json();
  const browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});
  for (const [width, height, motion] of [[1440, 900, "reduce"], [390, 844, "reduce"], [1440, 900, "no-preference"]]) {
    const label = `${width} ${motion}`;
    const ctx = await browser.newContext({ viewport: { width, height }, reducedMotion: motion });
    await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(base).origin });
    const page = await ctx.newPage();
    page.setDefaultTimeout(8000);
    const errors = [], failed = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    page.on("requestfailed", (r) => failed.push(r.url()));
    page.on("response", (r) => { if (r.url().startsWith(base) && r.status() >= 400) failed.push(r.status() + " " + r.url()); });

    await page.goto(base, { waitUntil: "load" });
    await page.locator("#landing h1").waitFor({ state: "visible" });
    const shown = await page.evaluate(() => ({ landing: !document.getElementById("landing").hidden,
      workspace: !document.getElementById("workspace").hidden, viewer: !document.getElementById("detail-view").hidden,
      h1: document.querySelectorAll("#landing h1").length, mains: [...document.querySelectorAll("main")].filter((m) => m.offsetParent !== null).length }));
    check(shown.landing && !shown.workspace && !shown.viewer, `${label} the bare URL shows the landing only`);
    check(shown.h1 === 1 && shown.mains === 1, `${label} one h1 and one visible main`);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(overflow <= 0, `${label} no horizontal scroll (${overflow}px)`);

    if (motion === "reduce") {
      // every figure on the page is a path into data.json and shows that value
      const figs = await page.$$eval("#landing [data-figure]", (els) => els.map((e) => ({ path: e.dataset.figure, text: e.textContent.trim(), d: Number(e.dataset.decimals || 0) })));
      const wrong = figs.filter((f) => at(data, f.path) === undefined || fmt(at(data, f.path), f.d) !== f.text);
      check(figs.length >= 20 && wrong.length === 0, `${label} ${figs.length} figures equal data.json${wrong.length ? ": " + JSON.stringify(wrong.slice(0, 3)) : ""}`);
      const giant = await page.$eval("#landing .giant", (e) => e.textContent.replace(/\s+/g, " ").trim());
      const c = data.recheck.controls.attempt_level;
      check(giant === `${c.red_to_green} of ${c.of}`, `${label} the giant stat reads "${giant}"`);
      const quotes = await page.$$eval("#landing .quote p", (ps) => ps.map((p) => p.textContent));
      check(JSON.stringify(quotes) === JSON.stringify(data.landing.quotes.map((q) => q.text)), `${label} the two maintainer quotes equal the data`);
    }

    // the replay player: step through every line; each rendered line equals the recorded slice
    const lines = data.landing.film.lines;
    await page.locator("#film-restart").scrollIntoViewIfNeeded();
    await page.click("#film-restart");
    await page.click("#film-play"); // pause
    // playback may advance a line before the pause lands, so count from wherever it stopped
    await page.waitForTimeout(300);
    const before = Number(await page.$eval("#film-bar", (b) => b.getAttribute("aria-valuenow")));
    for (let i = 0; i < 3; i++) await page.click("#film-next");
    await page.waitForFunction((n) => Number(document.getElementById("film-bar").getAttribute("aria-valuenow")) >= n, Math.min(before + 3, lines.length), { timeout: 3000 }).catch(() => {});
    check(Number(await page.$eval("#film-bar", (b) => b.getAttribute("aria-valuenow"))) === Math.min(before + 3, lines.length), `${label} the player steps one line at a time`);
    await page.locator("#film-log").focus();
    await page.keyboard.press("End");
    const rendered = await page.$$eval("#film-log li.on", (lis) => lis.map((li) => ({ t: li.querySelector("time").textContent, state: li.querySelector(".st").textContent, text: li.querySelector(".tx").textContent })));
    check(rendered.length === lines.length && rendered.every((r, i) => r.t === lines[i].t && r.state === lines[i].state && r.text === lines[i].text),
      `${label} the player shows ${rendered.length} of ${lines.length} recorded lines, in order`);
    check(await page.$eval("#film-end", (e) => !e.hidden), `${label} the end card shows the verdicts`);

    // calls to action and navigation
    const hrefs = await page.$$eval("#landing a", (as) => as.map((a) => a.getAttribute("href")));
    check(hrefs.includes("#story-run") && hrefs.includes(data.build.repo_url), `${label} CTAs: run locally and GitHub`);
    // the landing stands alone: the only link out of the story is "Open the console" under the hero description
    const outside = hrefs.filter((h) => h && h.startsWith("#") && !h.startsWith("#story-"));
    const consoleLinks = await page.$$eval('#landing a[href="#console"]', (as) => as.map((a) => !!a.closest(".hero-alt")));
    check(outside.length === 1 && outside[0] === "#console" && consoleLinks.length === 1 && consoleLinks[0],
      `${label} the only link from the landing into the workspace is #console in .hero-alt${outside.length !== 1 ? ": " + outside.join(", ") : ""}`);
    check(!(await page.$("#landing .lnav .wordmark svg")), `${label} the navbar wordmark is the name only`);
    const ids = await page.$$eval("#landing [id^='story-']", (els) => els.map((e) => e.id));
    const dangling = hrefs.filter((h) => h && h.startsWith("#story-") && !ids.includes(h.slice(1)));
    check(dangling.length === 0, `${label} every section link has a target${dangling.length ? ": " + dangling.join(", ") : ""}`);
    await page.locator("#landing .lnav .pill").click();
    await page.waitForTimeout(motion === "reduce" ? 200 : 1200);
    const runTop = await page.$eval("#story-run", (e) => Math.round(e.getBoundingClientRect().top));
    check(page.url().endsWith("#story-run") && Math.abs(runTop) < 120, `${label} "Run it locally" scrolls to the run section (${runTop}px)`);

    // copy buttons copy the command shown
    await page.locator("#landing [data-cmd='0']").click();
    await page.locator("#landing [data-cmd='0'].done").waitFor({ state: "attached" });
    const copied = await page.evaluate(() => navigator.clipboard.readText()).catch(() => null);
    check(copied === data.landing.quickstart[0].command, `${label} the copy button copies "${(copied || "").slice(0, 40)}"`);

    // the console route works and the landing hides
    await page.goto(base + "#console", { waitUntil: "load" });
    await page.locator("#console-view").waitFor({ state: "visible" });
    check(await page.evaluate(() => document.getElementById("landing").hidden && !document.getElementById("console-view").hidden), `${label} #console shows the console and hides the landing`);
    await page.goto(base + "#story-eval", { waitUntil: "load" });
    await page.locator("#story-eval").waitFor({ state: "visible" });
    check(await page.evaluate(() => !document.getElementById("landing").hidden), `${label} #story-eval opens the landing at the scoreboard`);
    check(errors.length === 0, `${label} no console errors${errors.length ? ": " + errors.slice(0, 2).join(" | ") : ""}`);
    check(failed.length === 0, `${label} no failed requests${failed.length ? ": " + failed.slice(0, 2).join(" | ") : ""}`);
    await ctx.close();
  }
  await browser.close();
  console.log(failures ? `${failures} failure(s)` : "all landing checks passed");
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
