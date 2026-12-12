// Browser checks for the console (assets/console.js): every route that is not the landing page opens it, its figures
// equal assets/data.json, and it fits a phone screen. The earlier workspace suites are kept in tests/browser/legacy.
//
//   python site/build.py --out /tmp/rr-site
//   python -m http.server 8765 --bind 127.0.0.1 --directory /tmp/rr-site &
//   PLAYWRIGHT=playwright node tests/browser/console.cjs http://127.0.0.1:8765/
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const base = process.argv[2] || "http://127.0.0.1:8765/";
let failures = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failures++; };
const get = (obj, path) => path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj);

(async () => {
  const browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});
  for (const [w, h] of [[1440, 900], [390, 844]]) {
    const page = await browser.newPage({ viewport: { width: w, height: h } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    page.on("response", (r) => r.url().startsWith(base) && r.status() >= 400 && errors.push(`${r.status()} ${r.url()}`));
    const data = await (await page.request.get(new URL("assets/data.json", base).href)).json();
    for (const hash of ["#console", "#overview", "#investigations/click", "#metrics"]) {
      await page.goto(base + hash, { waitUntil: "load" });
      await page.locator("#console-view .cgrid").waitFor({ state: "visible" });
      const shown = await page.evaluate(() => ({
        console: !document.getElementById("console-view").hidden, landing: !document.getElementById("landing").hidden,
        workspace: !document.getElementById("workspace").hidden, viewer: !document.getElementById("detail-view").hidden,
      }));
      check(shown.console && !shown.landing && !shown.workspace && !shown.viewer, `${w} ${hash} opens the console only`);
    }
    const figs = await page.$$eval("#console-view [data-figure]", (els) => els.map((e) => [e.dataset.figure, e.textContent.trim()]));
    check(figs.length >= 6, `${w} the console shows ${figs.length} traced figures`);
    for (const [path, text] of figs) check(String(get(data, path)) === text, `${w} ${path} = ${text}`);
    const issues = await page.$$eval("#console-view .clist li .cnum", (els) => els.map((e) => e.textContent.trim()));
    check(issues.join() === data.v2.click.decision.issues.map((d) => `#${d.number}`).join(), `${w} every Click decision is listed, in order`);
    check(!(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)), `${w} no horizontal scroll`);
    await page.goto(base, { waitUntil: "load" });
    await page.locator("#landing h1").waitFor({ state: "visible" });
    check(await page.evaluate(() => document.getElementById("console-view").hidden), `${w} the bare URL shows the landing, not the console`);
    check(errors.length === 0, `${w} no console errors or failed requests${errors.length ? ": " + errors.join(" | ") : ""}`);
    await page.close();
  }
  await browser.close();
  console.log(failures ? `${failures} failure(s)` : "all console checks passed");
  process.exit(failures ? 1 : 0);
})();
