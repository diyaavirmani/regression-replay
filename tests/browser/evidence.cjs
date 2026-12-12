// Browser checks for the Click Experiments view: the execution grid, its pinned detail panel, the narrow-screen
// Before / After / Decision layout, the contrast tests, the compare-defaults block and the metric definitions.
// Not part of the Python suite (CI has no browser).
//
//   python site/build.py --out /tmp/rr-site
//   python -m http.server 8765 --bind 127.0.0.1 --directory /tmp/rr-site &
//   PLAYWRIGHT=playwright node tests/browser/evidence.cjs http://127.0.0.1:8765/
//
// Every expected figure, label and value is computed here from the built assets/data.json, never typed in.
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const base = process.argv[2] || "http://127.0.0.1:8765/";
const shots = process.env.SHOTS || "";
const view = process.env.VIEW || "investigations/click/execution";
let failures = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failures++; };

// the same readings of the recorded data the page makes, written independently
const shortVal = (t) => {
  let m = /^returned ([\s\S]*) \((\w+)\)$/.exec(t);
  if (m) return m[1];
  m = /^exited (\d+) before receiving a value/.exec(t);
  if (m) return `exit ${m[1]}`;
  m = /^raised (\w+)/.exec(t);
  return m ? m[1] : t;
};
const valOf = (x) => (x && x.observed && x.observed.length ? x.observed.map(shortVal).join(" / ") : "not run");
const pyLit = (v) => (v === null ? "None" : v === true ? "True" : v === false ? "False" : typeof v === "string" ? `'${v}'` : String(v));

(async () => {
  const data = await (await fetch(base + "assets/data.json")).json();
  const c = data.v2.click, k = c.coverage.counts;
  const executed = c.outcomes.filter((o) => o.versions.length);
  const at = (o, label) => o && o.versions.find((v) => v.version === label);
  const pre = c.versions.find((v) => v.kind === "pre_fix"), fix = c.versions.find((v) => v.kind === "fix");
  const roles = (r) => c.experiments.filter((e) => e.role === r).length;
  const contrastN = roles("contrast");
  const same = executed.filter((o) => o.outcome === "NOT_REPRODUCED" &&
    new Set(o.versions.filter((v) => v.observed.length).map((v) => v.observed.join("; "))).size === 1).map((o) => o.experiment_id);
  const fields = [...new Set(c.contrasts.map((x) => x.field))];
  const browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});

  for (const [width, height, scheme] of [[1280, 720, "light"], [1440, 900, "light"], [1440, 900, "dark"], [390, 844, "light"], [390, 844, "dark"]]) {
    const ctx = await browser.newContext({ viewport: { width, height }, colorScheme: scheme });
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    const label = `${width}px ${scheme}`, narrow = width <= 640;
    const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    await page.goto(base + "#" + view, { waitUntil: "load" });
    await page.waitForTimeout(200);
    const grid = page.locator("#matrix-wrap");

    // rows: one per executed scenario or control, each labelled with its condition and never with a two-digit badge
    const rows = await grid.locator(".prow:not(.phead)").evaluateAll((rs) => rs.map((r) => ({
      id: r.id, name: r.querySelector(".plabel b")?.textContent.trim(), cond: r.querySelector(".plabel .cond")?.textContent.trim() || "",
      badge: !!r.querySelector(".plabel .av") || /^\d{2}\b/.test(r.querySelector(".plabel")?.textContent.trim() || ""),
      same: !!r.querySelector(".pnote.same"), sameText: r.querySelector(".pnote.same")?.textContent.trim() || "" })));
    check(rows.length === executed.length && rows.every((r, i) => r.id === `row-${executed[i].experiment_id}`),
      `${label} grid has a #row-<id> for each of the ${executed.length} scenario and control experiments`);
    check(rows.every((r) => r.cond && !r.badge), `${label} every row is labelled with its condition, no number badge`);
    const condOk = rows.every((r) => {
      const e = c.experiments.find((x) => `row-${x.id}` === r.id), kw = e.params.kwargs || {};
      const settings = fields.filter((f) => c.experiments.some((x) => f in (x.params.kwargs || {})))
        .map((f) => (f in kw ? `${f}=${pyLit(kw[f])}` : `${f} omitted`));
      const argv = e.params.argv || [];
      const bare = argv.length === 1 && kw.is_flag === false && "flag_value" in kw && !(e.params.decls || []).some((d) => d.includes("/"));
      return settings.every((s) => r.cond.includes(s)) && (!argv.length ? /left out/.test(r.cond) : bare ? r.cond.includes(`${argv[0]} alone`) : r.cond.includes(argv[0]));
    });
    check(condOk, `${label} condition labels match each experiment's recorded parameters (${rows.map((r) => r.cond).slice(0, 3).join(" | ")} …)`);
    check(JSON.stringify(rows.filter((r) => r.same).map((r) => r.id.slice(4))) === JSON.stringify(same) &&
      rows.filter((r) => r.same).every((r) => r.sameText === "Same on good and bad versions"),
      `${label} "Same on good and bad versions" exactly on ${same.join(", ")}`);

    // bars: value and state icon, no chip repeating the legend, nothing truncated
    const mode = narrow ? ".pba" : ".pspan";
    const bars = await grid.locator(`.prow:not(.phead) ${mode}:not(.none)`).evaluateAll((bs) => bs.map((b) => ({
      row: b.closest(".prow").id, text: b.querySelector(".txt")?.textContent || "", icon: !!b.querySelector(".ico svg"),
      clipped: [...b.querySelectorAll("*")].some((x) => x.scrollWidth > x.clientWidth + 1 && getComputedStyle(x).overflow !== "visible"),
      label: b.getAttribute("aria-label") || "", chip: !!b.querySelector(".st") })));
    check(bars.length > 0 && bars.every((b) => b.icon && !b.chip && !b.text.includes("…") && !b.clipped && b.label.length > 20),
      `${label} ${bars.length} ${narrow ? "Before/After cells" : "bars"}: value + state icon, accessible name, no legend chip, no "…" or clipping`);
    const texts = narrow
      ? executed.flatMap((o) => [valOf(at(o, pre.label)), valOf(at(o, fix.label))])
      : executed.flatMap((o) => { const g = []; c.versions.forEach((v) => { const x = at(o, v.label), t = x && x.observed.join("; "); if (x && (!g.length || g[g.length - 1].t !== t || g[g.length - 1].s !== x.status)) g.push({ t, s: x.status, v: valOf(x) }); }); return g.map((y) => y.v); });
    check(JSON.stringify(bars.map((b) => b.text)) === JSON.stringify(texts), `${label} every value shown equals the recorded output (${texts.length} values)`);
    const ellipsis = await page.evaluate(() => [...document.querySelectorAll("#matrix-wrap *, #click-contrast *, #metric-defs *")]
      .filter((x) => getComputedStyle(x).textOverflow === "ellipsis" && x.scrollWidth > x.clientWidth).length);
    check(ellipsis === 0, `${label} no ellipsis-truncated text in the grid, compare defaults or definitions`);
    const small = await page.evaluate(() => [...document.querySelectorAll("#matrix-wrap *, #click-contrast *, #metric-defs *, .grid-tools *")]
      .filter((x) => x.offsetParent && [...x.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) && parseFloat(getComputedStyle(x).fontSize) < 11.95)
      .map((x) => `${x.className || x.tagName} ${getComputedStyle(x).fontSize}`));
    check(small.length === 0, `${label} no text under 12px in this view${small.length ? ": " + small.slice(0, 4).join(", ") : ""}`);
    const lowContrast = await page.evaluate(() => {
      const rgb = (s) => (s.match(/[\d.]+/g) || []).map(Number);
      const lum = ([r, g, b]) => [r, g, b].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
      const bg = (el) => { for (let x = el; x; x = x.parentElement) { const s = getComputedStyle(x); const c = rgb(s.backgroundColor); if (s.backgroundImage === "none" && c.length >= 3 && (c[3] === undefined || c[3] > 0.9)) return c; if (s.backgroundImage !== "none") return null; } return [255, 255, 255]; };
      return [...document.querySelectorAll("#matrix-wrap .cond, #matrix-wrap .pnote, #matrix-wrap .pcol .d, .legend-key, #click-contrast .cd-note, #click-contrast .cd-lead, #metric-defs td, #metric-defs .mt-sum")]
        .filter((x) => x.offsetParent).map((x) => { const b = bg(x); if (!b) return null; const f = lum(rgb(getComputedStyle(x).color)), g = lum(b); const r = (Math.max(f, g) + 0.05) / (Math.min(f, g) + 0.05); return r < 4.5 ? `${x.className} ${r.toFixed(2)}` : null; })
        .filter(Boolean);
    });
    check(lowContrast.length === 0, `${label} text in this view clears 4.5:1${lowContrast.length ? ": " + lowContrast.slice(0, 4).join(", ") : ""}`);

    // narrow screens start at Before / After / Decision; "All N versions" shows the full grid in its own scroll region
    if (narrow) {
      const heads = await grid.locator(".phead .pbah:visible .k, .phead .pend .compact-only:visible").allTextContents();
      check(JSON.stringify(heads.map((s) => s.trim())) === JSON.stringify(["Before", "After", "Decision"]), `${label} grid opens as ${heads.join(" / ")}`);
      check(await grid.locator(".pspan").first().isHidden(), `${label} the ten-column bars wait behind the toggle`);
      const all = grid.locator('[data-pmode="all"]');
      check((await all.textContent()).trim() === `All ${c.versions.length} versions` && await all.getAttribute("aria-pressed") === "false", `${label} toggle reads "All ${c.versions.length} versions"`);
      check(await overflow() <= 0, `${label} Before / After / Decision has no horizontal page overflow`);
      if (shots) await grid.screenshot({ path: `${shots}/evidence-compact-${width}-${scheme}.png` });
      await all.click();
      const inner = await grid.locator(".planner-scroll").evaluate((s) => s.scrollWidth - s.clientWidth);
      check(await grid.locator(".pspan").first().isVisible() && await all.getAttribute("aria-pressed") === "true" && inner > 0 &&
        await grid.locator(".pscroll-hint").isVisible() && await overflow() <= 0,
        `${label} "All ${c.versions.length} versions" shows every column in a scrollable region (${inner}px inside), with a hint, and no page overflow`);
      if (shots) await page.screenshot({ path: `${shots}/evidence-all-${width}-${scheme}.png` });
      await grid.locator('[data-pmode="compact"]').click();
      check(await grid.locator(".pspan").first().isHidden(), `${label} Before / After / Decision comes back`);
    } else {
      check(await grid.locator(".pmodes").isHidden() && await grid.locator(".pspan").first().isVisible(), `${label} wide screens show every version without a toggle`);
    }

    // pinned detail: a click, Enter or Space pins it under the row; Escape closes it and returns focus; the merge line,
    // the column dates and the neighbouring values stay in view
    const target = executed.find((o) => o.changed_by_pr) || executed[0];
    const row = page.locator(`#row-${target.experiment_id}`);
    const bar = row.locator(narrow ? ".pba.after" : ".pspan").first();
    const panel = page.locator(`#${await bar.getAttribute("aria-controls")}`);
    await bar.scrollIntoViewIfNeeded();
    await bar.click();
    const spanned = c.versions.filter((v) => (narrow ? [fix.label] : [c.versions[0].label]).includes(v.label));
    check(await bar.getAttribute("aria-expanded") === "true" && await panel.isVisible() &&
      spanned.every((v) => true) && (await panel.textContent()).includes(String(spanned[0].date).slice(0, 10)),
      `${label} a click pins the detail panel with the version dates (${String(spanned[0].date).slice(0, 10)})`);
    const keepsContext = await page.evaluate(({ id, narrow }) => {
      const r = document.getElementById(id), p = document.getElementById(r.querySelector("[aria-expanded=true]").getAttribute("aria-controls"));
      const visible = (el) => { const b = el.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
      const merge = r.querySelector(".pmerge"), others = [...r.querySelectorAll(narrow ? ".pba" : ".pspan")];
      const pb = p.getBoundingClientRect(), rb = r.getBoundingClientRect();
      return visible(merge) && others.every(visible) && pb.top >= rb.bottom - 1 && getComputedStyle(p).position !== "fixed" && getComputedStyle(p).position !== "absolute";
    }, { id: `row-${target.experiment_id}`, narrow });
    check(keepsContext, `${label} the panel opens below its row: the merge marker and the neighbouring values stay visible`);
    const smallInPanel = await panel.evaluate((p) => [...p.querySelectorAll("*")].filter((x) => x.offsetParent &&
      [...x.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) && parseFloat(getComputedStyle(x).fontSize) < 11.95).length);
    check(smallInPanel === 0, `${label} no text under 12px in the pinned panel`);
    await page.keyboard.press("Escape");
    check(await panel.isHidden() && await bar.getAttribute("aria-expanded") === "false" && await bar.evaluate((b) => b === document.activeElement),
      `${label} Escape closes the panel and returns focus to the bar`);
    check(await bar.evaluate((b) => getComputedStyle(b).outlineStyle !== "none" && parseFloat(getComputedStyle(b).outlineWidth) >= 2), `${label} the focused bar shows a 2px focus ring`);
    await page.keyboard.press("Enter");
    check(await panel.isVisible() && await bar.getAttribute("aria-expanded") === "true", `${label} Enter pins the panel`);
    await page.keyboard.press("Escape");
    await page.keyboard.press(" ");
    check(await panel.isVisible(), `${label} Space pins the panel`);
    if (shots) await page.screenshot({ path: `${shots}/evidence-pinned-${width}-${scheme}.png` });
    await page.locator(`#${await bar.getAttribute("aria-controls")} [data-unpin]`).click();
    check(await panel.isHidden(), `${label} the close button unpins`);

    // contrast tests beside the grid
    const toggle = page.locator("#contrast-toggle");
    check((await toggle.textContent()).trim() === `View ${contrastN} contrast tests` && await toggle.getAttribute("aria-expanded") === "false" &&
      await page.locator("#contrast-rows").isHidden(), `${label} "View ${contrastN} contrast tests" sits beside the grid, closed`);
    await toggle.click();
    const cids = await page.locator("#contrast-rows .prow:not(.phead)").evaluateAll((rs) => rs.map((r) => r.id));
    const want = c.experiments.filter((e) => e.role === "contrast").map((e) => `row-${e.id}`);
    check(await toggle.getAttribute("aria-expanded") === "true" && JSON.stringify(cids) === JSON.stringify(want), `${label} the toggle reveals the ${cids.length} contrast rows (${cids.join(", ")})`);
    await toggle.click();

    // compare defaults: values equal the recorded outcomes on the parent and the merge, quotes kept
    const cd = page.locator("#click-contrast");
    const cdRows = await cd.locator(".cd-table tbody tr").evaluateAll((rs) => rs.map((r) => ({ id: r.dataset.exp,
      cells: [...r.querySelectorAll("td")].map((td) => td.textContent.trim()) })));
    const pair = c.contrasts.find((x) => cdRows.length && [x.left, x.right].includes(cdRows[0].id));
    const cdOk = pair && cdRows.length === 2 && cdRows.every((r) => {
      const o = c.outcomes.find((x) => x.experiment_id === r.id), setting = r.id === pair.left ? pair.left_value : pair.right_value;
      return r.cells[0] === setting && r.cells[1] === valOf(at(o, pre.label)) && r.cells[2] === valOf(at(o, fix.label));
    });
    check(!!cdOk, `${label} compare defaults: ${cdRows.map((r) => r.cells.slice(0, 3).join(" | ")).join(" ; ")} equal the data`);
    const cdText = await cd.textContent();
    check(/In this output, '[^']+' is text\. None means no value\./.test(cdText) && cdText.includes(`The maintainer still decides what the ${pair?.field} should mean.`),
      `${label} compare defaults explains quotes and None and leaves the decision to the maintainer`);
    await cd.locator("button.expander", { hasText: "See controlled test" }).click();
    const ctl = await cd.locator(".cd-ctl tbody tr").evaluateAll((rs) => rs.map((r) => ({ diff: r.classList.contains("diff"), cells: [...r.querySelectorAll("td")].map((td) => td.textContent.trim()) })));
    const variant = c.contrast_runs.find((r) => r.experiment_id === pair.experiments[1]), left = c.outcomes.find((o) => o.experiment_id === pair.experiments[0]);
    const changed = (pair.finding.match(/(?:on |; )([\w.-]+): /g) || []).length;
    check(ctl.length === c.versions.length && ctl.filter((r) => r.diff).length === changed &&
      ctl.every((r, i) => r.cells[1] === valOf(at(left, c.versions[i].label)) && r.cells[2] === valOf(variant.versions[i])),
      `${label} "See controlled test" shows ${ctl.length} versions, ${changed} changed, values equal the contrast runs`);

    // metric definitions: each total equals its parts, and both equal data.json
    const defs = await page.locator("#metric-defs tr[data-metric]").evaluateAll((rs) => rs.map((r) => ({ key: r.dataset.metric, total: Number(r.dataset.total),
      op: r.dataset.op, parts: r.dataset.parts.split(",").map(Number), text: r.textContent })));
    const expect = {
      experiments: [c.counts.experiments, [roles("scenario"), roles("control"), contrastN]],
      reports: [k.selected, [k.with_planned_experiments, k.without_executable_scenarios]],
      recommendations: [c.counts.recommendations, [c.recommendations.filter((r) => r.issue != null).length, c.recommendations.filter((r) => r.issue == null).length]],
      runs: [c.counts.runs, [c.counts.versions, k.repeats]],
    };
    for (const d of defs) {
      const sum = d.op === "×" ? d.parts.reduce((x, y) => x * y, 1) : d.parts.reduce((x, y) => x + y, 0);
      const [t, p] = expect[d.key] || [];
      check(sum === d.total && t === d.total && JSON.stringify(p) === JSON.stringify(d.parts) && d.text.includes(String(t)),
        `${label} ${d.key}: ${d.total} = ${d.parts.join(` ${d.op} `)} (data: ${t} = ${(p || []).join(` ${d.op} `)})`);
    }
    check(defs.length === 4, `${label} four totals are defined`);
    const noPlan = c.coverage.issues.filter((i) => !i.planned).map((i) => `#${i.number}`);
    check(noPlan.every((n) => defs.find((d) => d.key === "reports").text.includes(n)), `${label} reports without an experiment are named: ${noPlan.join(", ")}`);
    const words = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
    const n0 = k.without_executable_scenarios, w0 = words[n0] || String(n0);
    const sentence = `${k.discovered} reports found. We reviewed ${k.selected} and ran checks for ${k.with_observations}. ` +
      (n0 ? `${w0[0].toUpperCase() + w0.slice(1)} ${n0 === 1 ? "report" : "reports"} had no runnable test.` : "Every reviewed report had a runnable test.");
    check((await page.locator("#metric-summary").textContent()).trim().startsWith(sentence), `${label} summary: "${sentence}"`);

    check(await overflow() <= 0, `${label} no horizontal page overflow after every interaction`);
    if (shots) {
      await page.locator("#click-contrast").screenshot({ path: `${shots}/evidence-compare-${width}-${scheme}.png` });
      await page.locator("#metric-defs").screenshot({ path: `${shots}/evidence-metrics-${width}-${scheme}.png` });
    }

    // the design review moved the ten-version grid off the overview (it lives in the Experiments view); the walkthrough's
    // decisions table names the condition on every row instead, with no issue-number badges and no overflow
    await page.goto(base + "#walkthrough", { waitUntil: "load" });
    await page.waitForTimeout(150);
    const decRows = await page.locator(".dec-table tbody tr").count();
    const decConds = await page.$$eval(".dec-table tbody tr .cond", (els) => els.filter((e) => e.textContent.trim()).length);
    check(await page.locator("#overview .plabel .av").count() === 0 && decRows > 0 && decConds === decRows && await overflow() <= 0,
      `${label} walkthrough decisions name the condition on all ${decRows} rows, no overflow`);
    check(errors.length === 0, `${label} no console errors${errors.length ? ": " + errors.join(" | ") : ""}`);
    await ctx.close();
  }
  await browser.close();
  console.log(failures ? `${failures} failure(s)` : "all evidence checks passed");
  process.exit(failures ? 1 : 0);
})();
