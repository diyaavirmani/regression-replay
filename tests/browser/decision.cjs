// Browser checks for the decision record (rr.decision/1) on every surface, the generated issue briefs, the one
// versioned measurement source, hash routing (including malformed and unknown links), keyboard focus, reduced
// motion and the content security policy. Not part of the Python suite (CI has no browser).
//
//   python site/build.py --out /tmp/rr-site
//   python -m http.server 8765 --bind 127.0.0.1 --directory /tmp/rr-site &
//   PLAYWRIGHT=playwright node tests/browser/decision.cjs http://127.0.0.1:8765/
//
// PW_CHANNEL=chrome uses an installed Chrome instead of the bundled browser; SHOTS=<dir> saves screenshots.
// Every expected figure is read from the built assets/data.json or the committed files it names, never typed in.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const fs = require("node:fs");
const base = process.argv[2] || "http://127.0.0.1:8765/";
const shots = process.env.SHOTS || "";
let failures = 0, passed = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (ok) passed++; else failures++; };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const hashOf = (page) => new URL(page.url()).hash;
const CLOSURE_SHORT = { supported: "supported", withheld: "withheld", not_applicable: "not applicable" };
const evidenceText = (ev) => (ev.planned ? `${ev.settled_observations} of ${ev.planned_observations} planned observations valid` : "nothing planned");

(async () => {
  const get = async (path) => { const r = await fetch(new URL(path, base)); return { status: r.status, text: r.ok ? await r.text() : "" }; };
  const data = JSON.parse((await get("assets/data.json")).text);
  const click = data.v2.click, dec = click.decision, k = dec.counts, issues = dec.issues;
  const M = data.measurements, recheck = JSON.parse((await get("benchmarks/results/recheck.json")).text);
  const summary = (await get(dec.path.replace(/decision\.json$/, "summary.md"))).text;
  const byStatus = (s) => issues.filter((i) => i.status === s).length;
  const browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});

  // The committed sources agree with the record the page receives (checked once, outside the browser).
  check(same(M.rows.find((r) => r.id === "v3-recheck").values.verdicts, recheck.counts.recomputed_v3), "rules v3 verdicts in the measurements equal recheck.json counts.recomputed_v3");
  check(same(M.rows.find((r) => r.id === "v2-recheck").values.verdicts, recheck.counts.recomputed), "rules v2 verdicts equal recheck.json counts.recomputed");
  check(same(M.rows.find((r) => r.id === "v1-recorded").values.verdicts, recheck.counts.recorded), "archived v1 verdicts equal recheck.json counts.recorded");
  check(summary.includes(`closure supported for ${k.closure_supported} of ${k.selected} selected issues, withheld for ${k.closure_withheld}; ${k.review_required} need review`),
    "the regenerated Markdown summary states the same closure counts");

  for (const [width, scheme, motion] of [[1440, "light", "no-preference"], [390, "dark", "reduce"], [320, "light", "no-preference"]]) {
    const L = `${width}px ${scheme}${motion === "reduce" ? " reduced-motion" : ""}`;
    const ctx = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 900 }, colorScheme: scheme, reducedMotion: motion, acceptDownloads: true });
    await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(base).origin });
    const page = await ctx.newPage();
    page.setDefaultTimeout(8000);
    const errors = [], csp = [], outside = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => { if (m.type() !== "error") return; (/^CSP /.test(m.text()) ? csp : errors).push(m.text()); });
    page.on("request", (r) => { if (/^https?:/.test(r.url()) && !r.url().startsWith(base)) outside.push(r.url()); });
    page.on("response", (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${r.url()}`); });
    await page.addInitScript(() => document.addEventListener("securitypolicyviolation", (e) => console.error(`CSP ${e.violatedDirective} ${e.blockedURI} ${e.sample || ""}`)));
    const go = async (hash, sel) => { await page.goto(base + hash); if (sel) await page.locator(sel).first().waitFor({ state: "visible" }); await page.waitForTimeout(150); };
    const fits = async (what) => check(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${L} ${what}: no horizontal page scroll`);
    const shot = async (name, sel) => { if (!shots) return; const p = `${shots}/decision-${name}-${width}-${scheme}.png`; if (sel) await page.locator(sel).first().screenshot({ path: p }); else await page.screenshot({ path: p }); };

    // ----- workspace overview: the decision card leads; tiles carry the decision.counts key they show
    await go("#overview", "#decisions-lead");
    const tiles = await page.$$eval("#decisions-lead .dtiles [data-count-key]", (ls) => ls.map((l) => [l.dataset.countKey, Number(l.querySelector("b").textContent)]));
    const wantTiles = [["selected", k.selected], ["closure_supported", k.closure_supported], ["closure_withheld", k.closure_withheld],
      ["closure_not_applicable", issues.filter((i) => i.closure === "not_applicable").length], ["review_required", k.review_required],
      ["with_contradictions", k.with_contradictions], ["incomplete_evidence", k.incomplete_evidence]];
    check(same(tiles, wantTiles), `${L} overview tiles equal decision.counts (${tiles.map((t) => t.join("=")).join(", ")})`);
    const st = await page.$$eval("#decisions-lead .dstatus [data-count-key]", (ls) => ls.map((l) => [l.dataset.countKey, Number(l.textContent.match(/(\d+)\s*$/)[1])]));
    check(same(st, Object.keys(dec.status_labels).filter((s) => k[s] > 0).map((s) => [s, k[s]])) && st.every(([s, n]) => byStatus(s) === n),
      `${L} status counts equal decision.counts and the issues (${st.map((t) => t.join("=")).join(", ")})`);
    const scope = await page.$eval("#decisions-lead .dscope", (p) => [p.dataset.scope, p.dataset.incomplete]);
    check(same(scope, [dec.scope_status, dec.incomplete_issues.join(",")]), `${L} scope status "${scope[0]}" with incomplete issues [${scope[1]}]`);
    check((await page.textContent("#decisions-lead")).includes(`Closure supported for ${k.closure_supported} of ${k.selected} selected issues; ${k.closure_withheld} withheld; ${k.review_required} need review.`),
      `${L} the overview states the CLI's closure line`);
    // the focus report: claim, observed input, baseline, candidate and the missing proof, before any action
    const lead = await page.$$eval("#focus-lead dt", (ds) => ds.map((d) => d.textContent.trim()));
    check(same(lead, ["Claim", "Observed input", "Baseline", "Candidate", "Missing proof"]), `${L} the focus report leads with ${lead.join(" / ")}`);
    const quiet = page.locator('#workspace a.quiet[href*="kestra-231"]');
    check(await quiet.count() === 1, `${L} a visible route to the Kestra #231 matrix`);
    await shot("overview");
    await fits("overview");

    // ----- workspace reports: one row per decision issue with badge, closure and S of P; filters by status/closure/review
    await go("#reports", "#reportRows tr[data-jump]");
    await page.selectOption("#filter", "reviewed");
    await page.waitForTimeout(100);
    const rows = await page.$$eval("#reportRows tr[data-jump]", (rs) => rs.map((r) => ({ n: Number(r.dataset.jump), status: r.dataset.status, closure: r.dataset.closure, review: r.dataset.review,
      badge: r.querySelector(".dbadge")?.textContent.trim(), ev: r.querySelector(".dobs")?.textContent.trim(), settled: r.querySelector(".dobs")?.dataset.settled })));
    const bad = rows.filter((r) => { const i = issues.find((x) => x.number === r.n); return !i || r.status !== i.status || r.closure !== i.closure || r.review !== (i.review_required ? "required" : "none") || r.badge !== i.status_label || r.ev !== evidenceText(i.evidence); });
    check(rows.length === issues.length && bad.length === 0, `${L} reports: ${rows.length} rows match decision.json in status, closure, review, label and evidence${bad.length ? " (bad: " + bad.map((r) => r.n).join(",") + ")" : ""}`);
    const mdBad = rows.filter((r) => { const i = issues.find((x) => x.number === r.n); const line = summary.split("\n").find((l) => l.startsWith(`| #${r.n} `)) || ""; return !line.includes(`${i.status_label} (${r.ev}; closure ${CLOSURE_SHORT[i.closure]})`); });
    check(mdBad.length === 0, `${L} every row's evidence and closure read the same as the regenerated Markdown${mdBad.length ? " (differs: " + mdBad.map((r) => r.n).join(",") + ")" : ""}`);
    for (const key of [...new Set(issues.map((i) => "status-" + i.status)), "closure-supported", "closure-withheld", "closure-not_applicable", "review-required", "review-none"]) {
      const test = key.startsWith("status-") ? (i) => i.status === key.slice(7) : key.startsWith("closure-") ? (i) => i.closure === key.slice(8) : key === "review-required" ? (i) => i.review_required : (i) => !i.review_required;
      const want = issues.filter(test).map((i) => i.number).sort((a, b) => a - b);
      await go("#reports/" + key, "#reportRows");
      const got = (await page.$$eval("#reportRows tr[data-jump]", (rs) => rs.map((r) => Number(r.dataset.jump)))).sort((a, b) => a - b);
      check(same(got, want) && (await page.inputValue("#filter")) === key, `${L} #reports/${key} lists ${got.length} (${want.join(", ")})`);
    }
    // CSV export carries the decision columns, read from the record
    await go("#reports", "#reportRows tr[data-jump]");
    await page.selectOption("#filter", "reviewed");
    const [dl] = await Promise.all([page.waitForEvent("download"), page.click("#export")]);
    const csv = fs.readFileSync(await dl.path(), "utf8").trim().split(/\r?\n/);
    const head = csv[0].split(",").map((x) => x.replace(/^"|"$/g, ""));
    check(["Decision status", "Closure", "Review required", "Evidence"].every((h) => head.includes(h)), `${L} CSV header has the decision columns`);
    const csvBad = issues.filter((i) => { const line = csv.find((l) => l.startsWith(`"${i.number}",`)) || ""; return !line.includes(`"${i.status_label}"`) || !line.includes(`"${evidenceText(i.evidence)}"`); });
    check(csv.length === issues.length + 1 && csvBad.length === 0, `${L} CSV rows match decision.json (${csv.length - 1} rows)`);
    await shot("reports");
    await fits("reports");

    // ----- workspace dialog: the generated brief for #3084 and #3085
    const b3084 = click.briefs["3084"], b3085 = click.briefs["3085"];
    await go("#reports", "#reportRows tr[data-jump]");
    await page.selectOption("#filter", "reviewed");
    await page.click('#reportRows tr[data-jump="3084"] td');
    await page.locator('#panel .dbrief[data-brief="3084"]').waitFor();
    const src84 = await page.$$eval('#panel .dsources [data-origin]', (xs) => xs.map((x) => [x.dataset.origin, x.textContent.replace(/\s+/g, " ").trim()]));
    check(same(src84.map((s) => s[0]), b3084.sources.map((s) => s.kind)), `${L} #3084 separates its inputs by origin: ${src84.map((s) => s[0]).join(" / ")}`);
    const fileSrc = b3084.sources.find((s) => s.kind !== "report");
    check(!!fileSrc && src84.some(([o, t]) => o === fileSrc.kind && t.includes(fileSrc.label.replace(/`/g, ""))), `${L} #3084 names the linked file and the comment it came from`);
    check(src84.length > 0 && src84[0][1].includes(b3084.sources[0].scenarios[0]), `${L} #3084 report-body input ${b3084.sources[0].scenarios[0]} is listed apart from the linked-file inputs`);
    check(!(await page.locator('#panel [data-repeats="3084"]').count()), `${L} #3084 (nothing planned) shows no repeats table`);
    // the copyable local command copies exactly; the page itself never posts
    const cmdBtn = page.locator("#panel .dcopy").first();
    if (await cmdBtn.count()) {
      const want = await cmdBtn.getAttribute("data-copy");
      await cmdBtn.click();
      await page.waitForTimeout(150);
      check(/^gh issue comment 3084 --repo \S+ --body-file \S+issue-3084\.md$/.test(want) && (await page.evaluate(() => navigator.clipboard.readText())) === want, `${L} Copy command puts the local gh command on the clipboard`);
    } else check(false, `${L} #3084 has a copyable local command`);
    await page.keyboard.press("Escape");
    await page.click('#reportRows tr[data-jump="3085"] td');
    await page.locator('#panel .dbrief[data-brief="3085"]').waitFor();
    check((await page.getAttribute("#panel [data-duplicate-of]", "data-duplicate-of")) === String(b3085.duplicate.of), `${L} #3085 shows it was closed as a duplicate of #${b3085.duplicate.of}`);
    const tl = await page.$$eval("#panel .dtimeline tbody tr", (rs) => rs.map((r) => r.dataset.version));
    check(same(tl, click.versions.map((v) => v.label)), `${L} #3085 version timeline lists all ${tl.length} recorded versions in date order`);
    const roles = await page.$$eval("#panel .dchecktable tbody tr", (rs) => rs.map((r) => r.dataset.role));
    check(roles[0] === "scenario" && roles.slice(1).every((r) => r !== "scenario") && roles.length === b3085.checks.length, `${L} #3085 primary check first, then ${roles.length - 1} control(s)`);
    const order = await page.$$eval("#panel .dbrief > *", (xs) => xs.map((x) => x.dataset.sec || x.className));
    check(order.indexOf("missing") >= 0 && order.indexOf("missing") < order.indexOf("action"), `${L} missing and contradictory evidence comes before the suggested action`);
    const reps = await page.$$eval('#panel [data-repeats="3085"] td[data-valid]', (ts) => ts.map((t) => [Number(t.dataset.valid), Number(t.dataset.of)]));
    const want85 = Object.values(issues.find((i) => i.number === 3085).evidence.repeats_by_version).map((x) => [x.valid, x.planned]);
    check(same(reps, want85), `${L} #3085 valid repeats per version come from the record (${reps.length} versions)`);
    await shot("dialog-3085", "#panel");
    await page.keyboard.press("Escape");

    // ----- workspace metrics: experiments, container runs and observations stay distinct; one route to every measurement
    await go("#metrics", "#click-ran");
    const ran = Object.fromEntries(await page.$$eval("#click-ran [data-measure]", (xs) => xs.map((x) => [x.dataset.measure, x.querySelector("b").textContent.trim()])));
    const ex = dec.execution;
    check(ran.experiments === String(click.counts.experiments) && ran.containers === `${ex.accepted_runs} of ${ex.planned_runs}` && ran.observations === `${ex.settled_observations} of ${ex.planned_observations}`,
      `${L} metrics: ${ran.experiments} experiments, ${ran.containers} container runs, ${ran.observations} observations`);
    await page.click("#all-measurements");
    await page.locator("#measurements table.dmeasure").first().waitFor();
    check(hashOf(page) === "#measurements", `${L} "See all measurements" opens #measurements`);

    // ----- viewer measurements: every row, its rule version, basis and counted flag, from data.measurements
    const mrows = await page.$$eval("#measurements tr[data-row]", (rs) => rs.map((r) => [r.dataset.row, r.dataset.counted, [...r.querySelectorAll(".dbasis")].map((b) => b.dataset.basis)]));
    check(same(mrows.map((r) => r[0]).sort(), M.rows.map((r) => r.id).sort()), `${L} #measurements lists all ${M.rows.length} measurement rows`);
    const mBad = mrows.filter(([id, counted, basis]) => { const r = M.rows.find((x) => x.id === id); return String(r.counted) !== counted || !same(basis, r.basis); });
    check(mBad.length === 0, `${L} each row's basis labels and counted flag match the source${mBad.length ? ": " + mBad.map((r) => r[0]).join(",") : ""}`);
    const v3 = M.rows.find((r) => r.id === "v3-recheck");
    const v3cells = await page.$eval('#measurements tr[data-row="v3-recheck"]', (r) => [r.querySelector('[data-col="verdicts"]').textContent, r.querySelector('[data-col="verified"]').textContent]);
    check(Object.entries(recheck.counts.recomputed_v3).every(([verdict, n]) => v3cells[0].split(", ").includes(`${n} ${verdict}`)) && v3cells[1] === `${v3.values.verified.count} of ${v3.values.verified.of}`,
      `${L} rules v3 row shows ${Object.entries(recheck.counts.recomputed_v3).map(([a, b]) => `${b} ${a}`).join(", ")} from recheck.json`);
    const trade = await page.$$eval("#measurements [data-tradeoff]", (xs) => xs.map((x) => x.dataset.tradeoff));
    check(same(trade, ["v1-recorded", "v2-recheck", "v3-recheck"]), `${L} acceptance against abstention is listed for v1, v2 and v3`);
    const legend = await page.$$eval("#measurements .dlegend .dbasis", (xs) => xs.map((x) => x.dataset.basis));
    check(same(legend.sort(), Object.keys(M.basis).sort()), `${L} the legend defines every basis label (${legend.length})`);
    await shot("measurements", "#measurements");
    await fits("#measurements");

    // ----- viewer decisions: the same counts, filter chips grouped by decision, closure and review, deep-linkable
    await go("#investigations/click/decisions", "#audit-decision");
    const vt = await page.$$eval("#audit-decision .dtiles [data-count-key]", (ls) => ls.map((l) => [l.dataset.countKey, Number(l.querySelector("b").textContent)]));
    check(same(vt, wantTiles), `${L} investigation decision tiles equal decision.counts`);
    for (const key of ["status-not_executable", "closure-withheld", "review-required"]) {
      await go(`#audit/click/${key}`, ".audit-table");
      const got = await page.$$eval(".audit-table tbody tr[data-issue-row]", (rs) => rs.map((r) => Number(r.dataset.issueRow)).sort((a, b) => a - b));
      const want = issues.filter((i) => key === "review-required" ? i.review_required : key.startsWith("status-") ? i.status === key.slice(7) : i.closure === key.slice(8)).map((i) => i.number).sort((a, b) => a - b);
      check(same(got, want) && (await page.getAttribute(`[data-af="${key}"]`, "aria-pressed")) === "true", `${L} #audit/click/${key} lists ${want.join(", ")}`);
    }
    // empty search explains itself and recovers
    await go("#investigations/click/decisions", ".audit-table");
    await page.fill("#audit-q", "zzzz-no-such-report");
    await page.waitForTimeout(150);
    const showAll = page.locator('.audit-table button[data-af="all"]');
    if (await showAll.count()) { await showAll.click(); await page.waitForTimeout(150); }
    check((await page.$$(".audit-table tbody tr[data-issue-row]")).length === issues.length, `${L} empty search recovers to all ${issues.length} reviewed reports`);

    // ----- viewer detail: badge, closure, S of P, gaps before the generated brief; the command follows the draft
    for (const i of issues) {
      await go(`#audit/click/${i.number}`, "#audit-detail-title");
      const head = await page.$eval("#audit-decision-head", (h) => ({ status: h.querySelector(".dbadge").dataset.status, closure: h.querySelector(".dclosure").dataset.closure,
        ev: h.querySelector(".dobs").textContent.trim(), repeats: !!document.querySelector(`#audit-detail [data-repeats="${h.querySelector(".dhead").dataset.issue}"]`) }));
      check(head.status === i.status && head.closure === i.closure && head.ev === evidenceText(i.evidence) && head.repeats === !!(i.evidence.planned && i.evidence.planned_observations),
        `${L} #${i.number}: ${i.status_label}, closure ${CLOSURE_SHORT[i.closure]}, ${head.ev}${head.repeats ? ", repeats per version" : ", no repeats row"}`);
    }
    await go("#audit/click/3085", "#audit-brief");
    await shot("detail-3085", "#audit-detail");
    await go("#audit/click/3084", "#audit-brief");
    check(await page.locator("#audit-brief [data-origin]").count() === b3084.sources.length, `${L} the investigation detail for #3084 shows ${b3084.sources.length} input sources`);
    await fits("#audit/click/3084");

    // ----- recorded walkthrough: nine steps, each with a source that resolves on this site
    await go("#investigations/click/decisions", "#walk-start");
    await page.click("#walk-start");
    const steps = [];
    for (let n = 0; n < 12; n++) {
      await page.locator("#walk-title").waitFor();
      await page.waitForTimeout(motion === "reduce" ? 50 : 500);
      const s = await page.evaluate(() => ({ step: document.querySelector("#walk-step").textContent, title: document.querySelector("#walk-title").textContent, text: document.querySelector("#walk-text").textContent,
        src: document.querySelector("#walk-src a")?.getAttribute("href") || null }));
      steps.push(s);
      if (/Step (\d+) of \1$/.test(s.step)) break;
      await page.click("#walk-next");
    }
    check(same(steps.map((s) => s.title), ["Discovery", "The reranking shortlist", "Selected reports", "Experiments", "Approval", "Container runs and observations", "Interpretations", "Contradictions and behaviour changes", "Draft reply"]),
      `${L} the Click walkthrough has ${steps.length} recorded steps: ${steps.map((s) => s.title).join(" / ")}`);
    const srcs = [...new Set(steps.map((s) => s.src).filter(Boolean))];
    const resolved = await Promise.all(srcs.map(async (s) => [s, (await page.request.get(new URL(s, base).href)).status()]));
    check(steps.every((s) => s.src) && resolved.every(([, code]) => code === 200), `${L} every step links its source and all ${srcs.length} sources resolve${resolved.filter(([, c]) => c !== 200).map(([s, c]) => ` (${c} ${s})`).join("")}`);
    const rr = click.sie_calls.find((x) => x.stage === "discovery.rerank");
    check(steps[0].text.startsWith(`${click.discovery.candidates} candidate reports`) && steps[1].text.includes(`shortlist of ${rr.input_items}`) &&
      steps[3].text.startsWith(`${click.counts.experiments} typed experiments`) && steps[5].text.startsWith(`${ex.accepted_runs} of ${ex.planned_runs} container runs`),
      `${L} step counters come from the recording (${click.discovery.candidates} candidates, ${rr.input_items} shortlisted, ${click.counts.experiments} experiments, ${ex.accepted_runs} container runs)`);
    if (motion === "reduce") {
      const sm = await page.evaluate(() => [getComputedStyle(document.documentElement).scrollBehavior, getComputedStyle(document.querySelector("[data-walk-target]") || document.body).animationDuration]);
      check(sm[0] !== "smooth" && /^(0s|1e-0\d+s|0\.0+\d*s)$/.test(sm[1]) || sm[1] === "0s", `${L} reduced motion: no smooth scroll or flash animation (${sm.join(", ")})`);
    }
    await shot("walk-step9");
    // a malformed fragment during the walk ends it cleanly
    await page.evaluate(() => { location.hash = "%"; });
    await page.waitForTimeout(300);
    check(!(await page.isVisible("#walk")) && hashOf(page) === "#overview" && (await page.isVisible("#route-notice")), `${L} "#%" during the walkthrough ends it and shows the overview with a notice`);

    // ----- broken and hostile routes never throw
    for (const [h, want] of [["#%", "#overview"], ["#%E0%A4%A", "#overview"], ["#no-such-page", "#overview"], ["#investigations/click/constructor", "#investigations/click/decisions"],
      ["#investigations/__proto__/decisions", null], ["#audit/click/99999999", null], ["#reports/status-nonsense", null], ["#replays/no-such-replay", null]]) {
      const before = errors.length;
      await page.goto(base + h);
      await page.waitForTimeout(250);
      const now = hashOf(page);
      check(errors.length === before && (want ? now === want : true) && !/function|native code|undefined|null/.test(decodeURIComponent(now)) && (await page.locator("main:visible").count()) >= 1,
        `${L} ${h} → ${now}${(await page.isVisible("#route-notice")) ? " (notice shown)" : ""}`);
    }
    await page.goto(base + "#no-such-page");
    await page.locator("#route-notice").waitFor();
    await shot("route-notice");

    // ----- keyboard: a skip link is first in tab order on both views; focus outlines on case cards and decision chips
    for (const h of ["#overview", "#investigations"]) {
      await page.goto(base + "#guide"); // leave the notice page first: going to the same hash again is not a navigation
      await page.goto(base + h);
      await page.waitForTimeout(300);
      const first = await page.evaluateHandle(() => [...document.querySelectorAll('a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])')]
        .find((e) => !e.disabled && !e.closest("[hidden], dialog:not([open])") && e.getClientRects().length && getComputedStyle(e).visibility !== "hidden"));
      const isSkip = await first.evaluate((e) => !!e && e.classList.contains("skip"));
      check(isSkip, `${L} ${h}: the first focusable element is the skip link`);
      if (!isSkip) continue;
      // reach it by keyboard (Tab past it and back), so the browser treats the focus as keyboard focus
      await first.focus();
      await page.keyboard.press("Tab");
      await page.keyboard.press("Shift+Tab");
      check(await first.evaluate((e) => e === document.activeElement), `${L} ${h}: Shift+Tab returns to the skip link`);
      const pos = await first.evaluate((e) => { const r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.bottom), innerHeight, getComputedStyle(e).outlineStyle]; });
      const shown = pos[0] >= 0 && pos[1] <= pos[2] && pos[3] !== "none";
      await page.keyboard.press("Enter");
      await page.waitForTimeout(150);
      const landed = await page.evaluate(() => [document.activeElement?.closest("main")?.id || document.activeElement?.tagName, location.hash]);
      check(shown && /main/i.test(landed[0]) && !(await page.isVisible("#route-notice")),
        `${L} ${h}: the focused skip link is on screen and moves focus into the main content (${landed.join(" ")}; link at ${pos.join(",")}) without a broken route`);
    }
    await page.goto(base + "#investigations");
    await page.waitForTimeout(300);
    const tab = page.locator(".case-tab").first();
    await tab.focus();
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Tab");
    const ring = await page.evaluate(() => { const el = document.activeElement, s = getComputedStyle(el); return [el.className, s.outlineStyle, parseFloat(s.outlineWidth)]; });
    check(/case-tab/.test(ring[0]) && ring[1] !== "none" && ring[2] >= 2, `${L} keyboard focus on a case card shows an outline (${ring[1]} ${ring[2]}px)`);
    await page.keyboard.press("Enter");
    await page.waitForTimeout(300);
    const panel = await page.evaluate(() => { const el = document.querySelector(".case-card"); const s = getComputedStyle(el); return [document.activeElement === el, el.matches(":focus-visible"), s.outlineStyle, parseFloat(s.outlineWidth)]; });
    check(!panel[0] || !panel[1] || (panel[2] !== "none" && panel[3] >= 2), `${L} the opened case panel keeps a visible outline when it takes keyboard focus (${panel.join(", ")})`);
    await go("#investigations/click/decisions", ".audit-table");
    await page.focus('[data-af="closure-withheld"]');
    const chipRing = await page.$eval('[data-af="closure-withheld"]', (b) => { const s = getComputedStyle(b); return [s.outlineStyle, parseFloat(s.outlineWidth)]; });
    check(chipRing[0] !== "none" && chipRing[1] >= 2, `${L} keyboard focus on a decision filter shows an outline`);

    // ----- JUnit XML under .rr-out stays published; evidence listings carry their own policy
    const junit = JSON.stringify(data).match(/evidence\/[^"]*\.rr-out\/[^"]*junit\.xml/g) || [];
    const jr = await Promise.all([...new Set(junit)].map(async (p) => (await page.request.get(new URL(p, base).href)).status()));
    check(junit.length > 0 && jr.every((s) => s === 200), `${L} all ${jr.length} JUnit links under .rr-out resolve`);
    // the folder holding the first JUnit file has no committed index, so the build writes a listing page for it
    const folder = junit[0].replace(/[^/]*$/, "");
    const cspBefore = csp.length;
    await page.goto(base + folder);
    const listing = await page.evaluate(() => document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.content || "");
    const listed = await page.$$eval("table a", (as) => as.map((x) => x.textContent.trim()));
    await page.waitForTimeout(100);
    check(/default-src 'none'/.test(listing) && /style-src 'sha256-/.test(listing) && csp.length === cspBefore && listed.includes("junit.xml"),
      `${L} the generated folder listing has its own policy, renders its pinned style without a violation and lists junit.xml`);

    // ----- the policy on the main page, and nothing broke anywhere
    await page.goto(base + "#overview");
    const pol = await page.evaluate(() => document.querySelector('meta[http-equiv="Content-Security-Policy"]')?.content || "");
    check(/script-src 'self'/.test(pol) && /style-src 'self'/.test(pol) && !/unsafe-inline|unsafe-eval/.test(pol), `${L} the page's policy allows only its own scripts and styles`);
    check(csp.length === 0, `${L} no content security policy violations${csp.length ? ": " + csp.slice(0, 3).join(" | ") : ""}`);
    check(errors.length === 0, `${L} no console errors${errors.length ? ": " + errors.slice(0, 3).join(" | ") : ""}`);
    check(outside.length === 0, `${L} no requests left this site${outside.length ? ": " + outside.slice(0, 3).join(" ") : ""}`);
    await ctx.close();
  }
  await browser.close();
  console.log(failures ? `${failures} failure(s), ${passed} passed` : `all ${passed} decision checks passed`);
  process.exitCode = failures ? 1 : 0;
})().catch((e) => { console.error(e); process.exitCode = 1; });
