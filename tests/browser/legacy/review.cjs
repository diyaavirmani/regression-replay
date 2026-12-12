// Exercise the public workspace under the same project subpath as GitHub Pages.
// PLAYWRIGHT=playwright node tests/browser/review.cjs http://127.0.0.1:8765/
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const base = process.argv[2] || "http://127.0.0.1:8765/";
const sorted = (xs) => xs.map(Number).sort((a, b) => a - b);
let count = 0;
function check(actual, expected, what) {
  assert.deepEqual(actual, expected, what);
  count++;
}

async function test(browser, data, width, scheme) {
  const click = data.v2.click;
  const issues = click.coverage.issues;
  const ids = (rows) => sorted(rows.map((r) => r.number));
  const expected = {
    all: ids(click.related),
    reviewed: ids(issues),
    tested: ids(issues.filter((i) => i.valid_evidence)),
    fixed: ids(issues.filter((i) => i.flags.closure_supported)),
    unclear: ids(issues.filter((i) => !i.flags.closure_supported && i.valid_evidence)),
    none: ids(issues.filter((i) => !i.valid_evidence)),
    other: ids(click.related.filter((r) => !issues.some((i) => i.number === r.number))),
  };
  const ctx = await browser.newContext({
    viewport: { width, height: width < 600 ? 844 : 900 },
    colorScheme: scheme,
  });
  await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(base).origin });
  const page = await ctx.newPage();
  page.setDefaultTimeout(6000);
  const errors = [],
    external = [],
    missing = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("response", (r) => r.url().startsWith(base) && r.status() >= 400 && missing.push(r.status() + " " + r.url()));
  page.on("request", (req) => {
    if (/^https?:/.test(req.url()) && !req.url().startsWith(base)) external.push(req.url());
  });
  const workspace = page.locator("#workspace");
  const main = workspace.locator("#review-main");
  const modal = workspace.locator("dialog");
  const rows = async () =>
    sorted(await main.locator("tr[data-jump]").evaluateAll((rs) => rs.map((r) => r.dataset.jump)));
  const fit = async () =>
    check(
      await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth),
      true,
      "horizontal fit at " + page.url(),
    );
  const go = async (hash, selector) => {
    await page.goto(base + hash);
    await page.locator(selector).first().waitFor({ state: "visible" });
    await fit();
  };
  await go("#overview", "#workspace .stats");
  check(await page.locator(".brand img, .brand svg").count(), 0, "project links are text only");
  check(await workspace.locator(".brand:visible").innerText(), "Regression Replay", "project name in navigation");
  check(await page.locator("main:visible").count(), 1, "only one visible main landmark");
  const tiles = main.locator(".stat strong");
  check(
    (await tiles.allTextContents()).map(Number),
    ["all", "reviewed", "tested", "fixed"].map((k) => expected[k].length),
    "overview matches the saved investigation",
  );
  check(
    (await main.locator(".legendrow b").allTextContents()).map(Number),
    ["fixed", "unclear", "none"].map((k) => expected[k].length),
    "the three categories are exclusive",
  );
  check(
    sorted([...expected.fixed, ...expected.unclear, ...expected.none]),
    expected.reviewed,
    "every reviewed report appears once",
  );
  await main.locator(".focus button").click();
  check(
    await modal.locator(".technical > .inner > .rawrow code").allTextContents(),
    click.outcomes
      .find((o) => o.experiment_id === "i3085_s1_given")
      .versions.filter((v) => ["pre-fix", "fix"].includes(v.version))
      .map((v) => v.observed.join(" / ")),
    "flagged report shows the control measurements",
  );
  await page.keyboard.press("Escape");
  await modal.waitFor({ state: "hidden" });
  check(
    await main.locator(".focus button").evaluate((el) => el === document.activeElement),
    true,
    "Escape restores focus",
  );
  if (width < 941) {
    await workspace.locator("#menuBtn").click();
    await workspace.locator("#side").waitFor({ state: "visible" });
    await page.keyboard.press("Escape");
    check(await workspace.locator("#menuBtn").getAttribute("aria-expanded"), "false", "menu closes with Escape");
  }
  for (const key of ["all", "reviewed", "tested", "fixed", "unclear", "none"]) {
    await go("#overview", "#workspace .stats");
    await main
      .locator('a.stat[href="#reports/' + key + '"], a.legendrow[href="#reports/' + key + '"]')
      .first()
      .click();
    await main.locator("#filter").waitFor();
    check(await rows(), expected[key], "direct drilldown " + key);
  }
  for (const [key, numbers] of Object.entries(expected)) {
    await main.locator("#filter").selectOption(key);
    check(await rows(), numbers, "filter " + key);
  }
  await main.locator(".issueName").first().click();
  check(await modal.locator("[data-tab]").count(), 0, "unreviewed reports have no draft or verdict");
  await modal.locator("#closePanel").click();
  await main.locator("#filter").selectOption("reviewed");
  for (const issue of issues) {
    await main.locator('[data-issue="' + issue.number + '"]').click();
    check(
      await modal.locator(".technical").count(),
      issue.valid_evidence ? 1 : 0,
      "output only for executed reports",
    );
    check(
      await modal.locator(".btns a").getAttribute("href"),
      "#audit/click/" + issue.number,
      "full evidence link",
    );
    check(
      await modal.locator(".technical h4").count(),
      issue.experiments.length,
      "all measured experiments including contrasts",
    );
    await modal.locator(".panelTabs [data-tab=draft]").click();
    const field = modal.locator("#reply");
    const initial = click.regenerated.drafts[issue.number].text.split(/\n\n<details>/)[0];
    check(await field.inputValue(), initial, "the right regenerated draft");
    await field.fill("Review #" + issue.number);
    await modal.locator("#copyReply").click();
    await modal.locator("#dialogToast.show").waitFor();
    check(
      await page.evaluate(() => navigator.clipboard.readText()),
      "Review #" + issue.number,
      "copy edited text",
    );
    await modal.locator("#resetReply").click();
    check(await field.inputValue(), initial, "reset uses recorded draft");
    await modal.locator("#closePanel").click();
  }
  await main.locator("#query").fill("#3085");
  check(await rows(), [3085], "issue search");
  const [download] = await Promise.all([page.waitForEvent("download"), main.locator("#export").click()]);
  const csv = fs
    .readFileSync(await download.path(), "utf8")
    .trim()
    .split(/\r?\n/);
  check(csv.length, 2, "filtered CSV includes just the header and one row");
  check(csv[1].startsWith('"3085",'), true, "correct CSV row");
  await main.locator("#query").fill("no-such-record-xyz");
  check(await main.locator("#export").isDisabled(), true, "empty export is disabled");
  await main.locator("#resetList").click();
  check(await rows(), expected.all, "empty result recovery");
  await go("#metrics", "#controlBars");
  for (const key of ["attempt_level", "distinct_level"]) {
    await main.locator("[data-unit=" + key + "]").click();
    const v = data.results.v1.verifier[key];
    check(
      (await main.locator("#controlBars .barrow b").allTextContents()).map(Number),
      [v.regression_replay, v.red_to_green].map((m) => m.false_verifications_on_controls.count),
      "control comparison " + key,
    );
  }
  await newPaths(page, data, check, go);
  await go("#setup", "#commands");
  check(
    (await main.locator("#commands").innerText()).includes(data.offline_plan),
    true,
    "offline instructions from docs",
  );
  await go("#guide", "#workspace .steps");
  check(await main.locator(".safetyrow").count(), data.safety.requests.length, "all safety records");
  await main.locator('a[href="#walkthrough"]').click();
  await page.locator("#main-action").waitFor();
  await go("#guide", "#workspace .steps");
  await main.locator("[data-walk=click]").click();
  await page.locator("#walk-next").waitFor();
  check(await page.locator("#walk-step").isVisible(), true, "guided tour works from the phone or desktop guide");
  await page.locator("#walk-stop").click();
  await go("#investigations/kestra", "#case-panel .run-steps");
  await go("#audit/click/3085", "#audit-detail-title");
  await page.locator("#detail-view .brand").click();
  await main.locator(".stats").waitFor();
  check(await page.locator("main:visible").count(), 1, "back from technical evidence");
  check(missing, [], "no missing files under the Pages subpath");
  check(external, [], "no requests outside the built dashboard");
  check(errors, [], "no runtime errors");
  console.log("ok " + width + " " + scheme);
  await ctx.close();
}
// The first screen, the #3085 comparison, the test replays and the #231 matrix. Every expected value is read from
// data.json, which site/build.py generates from committed files.
async function newPaths(page, data, check, go) {
  const main = page.locator("#review-main");
  const modal = page.locator("#panel");
  const focus = data.v2.click.focus;
  const story = data.sie_story;
  const rc = data.recheck;
  const R = data.replays;
  const MATRIX = "#replays/kestra-231/matrix";
  const inView = (sel) =>
    page
      .locator(sel)
      .first()
      .evaluate((el) => {
        const r = el.getBoundingClientRect();
        return r.top >= -1 && r.bottom <= innerHeight + 1;
      });
  // Nothing may run past the right edge (long test names wrap), except inside deliberately scrollable boxes.
  const unclipped = async () =>
    check(
      await page.evaluate(() => {
        const W = document.documentElement.clientWidth,
          bad = [];
        for (const el of document.querySelectorAll("#review-main .content *")) {
          if (!el.getClientRects().length) continue;
          let p = el.parentElement,
            scrolls = false;
          for (; p && p.id !== "review-main"; p = p.parentElement)
            if (/auto|scroll/.test(getComputedStyle(p).overflowX)) scrolls = true;
          if (!scrolls && el.getBoundingClientRect().right > W + 1) bad.push(el.tagName + "." + el.className);
        }
        return bad.slice(0, 5);
      }),
      [],
      "nothing clipped at the right edge of " + page.url(),
    );
  const lastAttempt = (run) => run.attempts[run.attempts.length - 1];

  // First screen: one question, one primary action, one quiet route, and the read-only status.
  await go("#overview", "#reviewFocus");
  check((await main.locator(".hero .job").innerText()).trim(), "The test passed. Would it have caught the bug the user actually reported?", "maintainer job");
  check((await main.locator("#reviewFocus").innerText()).trim(), "Review issue #" + focus.number, "primary action");
  check(await inView("#reviewFocus"), true, "primary action on the first screen");
  check(/recorded.*read-only/i.test(await main.locator(".hero .status").innerText()), true, "recorded, read-only status");
  check(await inView(".hero .status"), true, "status on the first screen");
  check(await main.locator(".hero a.quiet").count(), 1, "one quiet secondary route");
  check(await main.locator(".hero a.quiet").getAttribute("href"), MATRIX, "quiet route uses the stable hash");
  await unclipped();

  // #3085: original check and control side by side, every value from the recorded run.json files.
  await main.locator("#reviewFocus").click();
  await modal.locator(".invGrid").waitFor();
  check(await modal.locator(".invGrid .inv .invLabel").allTextContents(), ["Original check", "Control"], "two labelled checks");
  check(
    await modal.locator(".invGrid .inv").evaluateAll((els) => els.map((e) => e.dataset.experiment)),
    focus.invocations.map((i) => i.experiment_id),
    "checks come from the recorded experiments",
  );
  for (const [n, inv] of focus.invocations.entries()) {
    const col = modal.locator(".invGrid .inv").nth(n);
    check((await col.locator(".cmd").innerText()).trim(), inv.command, inv.label + " command");
    check(await col.locator("dd code").allTextContents(), [inv.before.result, inv.after.result], inv.label + " before and after");
  }
  check(
    await modal.locator(".allVersions tbody tr").evaluateAll((rows) => rows.map((r) => [...r.querySelectorAll("td code")].map((c) => c.textContent))),
    focus.invocations[0].results.map((x) => focus.invocations.map((i) => i.results.find((y) => y.version === x.version)?.result || "")),
    "every version row, as recorded",
  );
  check(await modal.locator("#why-selected").count(), story ? 1 : 0, "selection disclosure only when sie_story.json is committed");
  if (story) {
    check(await modal.locator("#why-selected").evaluate((d) => d.open), false, "selection disclosure starts closed");
    await modal.locator("#why-selected > summary").click();
    const steps = story.retrieval.steps;
    check(await modal.locator("#why-selected li[data-step]").count(), steps.length, "every retrieval step");
    for (const st of steps.filter((x) => x.rank !== null && x.rank !== undefined)) {
      const text = await modal.locator('#why-selected li[data-step="' + st.id + '"]').innerText();
      check(new RegExp("Rank in this pool\\s*" + st.rank + "\\b").test(text), true, st.id + " rank " + st.rank);
      if (st.pool) check(text.includes(st.pool), true, st.id + " pool is labelled");
      if (st.raw_score !== null && st.raw_score !== undefined) check(/not a probability/.test(text), true, st.id + " raw score is not a probability");
    }
    if (story.outcome.action) check((await modal.locator(".take h3").innerText()).trim(), story.outcome.action, "action from the story");
    if (story.outcome.closing_comment) check((await modal.locator("#why-selected").innerText()).includes(story.outcome.closing_comment), true, "closing comment");
  }
  await page.keyboard.press("Escape");
  await modal.waitFor({ state: "hidden" });
  check(await main.locator("#reviewFocus").evaluate((el) => el === document.activeElement), true, "Escape returns focus to the primary action");

  // The quiet route lands on the #231 explanation and its matrix mount; a direct link does the same.
  await main.locator(".hero a.quiet").click();
  await page.locator("#matrix-231").waitFor({ state: "attached" });
  check(new URL(page.url()).hash, MATRIX, "quiet route hash");
  check(await page.locator('#matrix-231[data-matrix="null-inside-beside"]').count(), 1, "matrix mount");
  check(await inView("#why-231-title"), true, "quiet route scrolls to the explanation");
  check(await page.evaluate(() => document.activeElement?.id), "why-231-title", "quiet route moves focus to the heading");
  await go(MATRIX, "#why-231-title");
  check(await inView("#why-231-title"), true, "direct matrix link scrolls to the explanation");
  await unclipped();
  if (rc?.matrix) {
    const M = rc.matrix;
    check(/four tests/i.test(await main.locator("#matrix-231").innerText()), false, "never claims four tests ran");
    check((await main.locator("#matrix-231 .kindLabel").innerText()).toLowerCase().includes(M.kind.toLowerCase()), true, "matrix kind shown");
    const radios = main.locator("#matrix-231 [data-claim]");
    check(await radios.evaluateAll((bs) => bs.map((b) => b.dataset.claim)), M.order, "claim order from recheck.json");
    check(await radios.allTextContents(), M.order.map((k) => M.claims[k].label), "claim labels");
    const shows = async (claim, how) => {
      check(await radios.evaluateAll((bs) => bs.map((b) => b.getAttribute("aria-checked"))), M.order.map((k) => String(k === claim)), how + ": selected claim");
      check(await main.locator("#matrix-231 .mCell").evaluateAll((cs) => cs.map((c) => c.dataset.recording)), M.order, how + ": both recordings");
      check(
        await main.locator("#matrix-231 .mCell .spread .pill").evaluateAll((ps) => ps.map((p) => p.dataset.verdict)),
        M.order.map((side) => M.cells.find((c) => c.claim === claim && c.recording === side).verdict),
        how + ": cell verdicts",
      );
      check(await main.locator("#matrix-231 .support").getAttribute("data-supports"), (M.supports[claim] || []).join(","), how + ": supporting test");
      check(
        await main.locator("#matrix-231 .mCell .links a:first-child").evaluateAll((as) => as.map((a) => a.href)),
        M.order.map((side) => M.recordings[side].source_url),
        how + ": source links",
      );
    };
    await shows(M.order[0], "default");
    await radios.nth(1).click();
    await shows(M.order[1], "click");
    await page.keyboard.press("ArrowLeft");
    await shows(M.order[0], "arrow key");
    check(await radios.nth(0).evaluate((el) => el === document.activeElement), true, "arrow key keeps focus on the choice");
    await page.keyboard.press("ArrowRight");
    await shows(M.order[1], "arrow right");
    await unclipped();
    for (const side of M.order) {
      const res = await page.request.get(new URL(M.recordings[side].evidence_path, base).href);
      check(res.status(), 200, side + " evidence folder is published");
    }
  }

  // Test replays: every replay listed, recorded verdicts, recomputed labels where rules v2 changed them.
  await go("#replays", "#workspace .replay");
  check(await main.locator(".replay").evaluateAll((cs) => cs.map((c) => c.id)), R.items.map((x) => "card-" + x.key), "every replay listed");
  check(await main.locator(".replay > .spread .pill").evaluateAll((ps) => ps.map((p) => p.dataset.verdict)), R.items.map((x) => x.verdict), "replay verdicts");
  check(
    await main.locator(".replay").evaluateAll((cs) => cs.map((c) => c.querySelector("[data-recomputed]")?.dataset.recomputed || null)),
    R.items.map((x) => (rc && lastAttempt(x.runs[0]).recheck?.changed ? lastAttempt(x.runs[0]).recheck.recomputed_verdict : null)),
    "recomputed labels on the cards",
  );
  await unclipped();
  for (const x of R.items) {
    await go("#replays", "#card-" + x.key);
    await main.locator("#card-" + x.key + " a.btn").click();
    await main.locator("#main-attempt").waitFor();
    check(new URL(page.url()).hash, "#replays/" + x.key, x.key + " reachable from the list");
    const a = lastAttempt(x.runs[0]);
    const facts = await main.locator("#main-attempt .facts").innerText();
    check(facts.includes(a.test), true, x.key + " test name");
    if (a.selection?.rank) check(facts.includes("ranked it " + a.selection.rank + " of " + a.selection.candidates), true, x.key + " rank and candidate count");
    if (a.rows) check(facts.includes(a.rows.toLocaleString("en-US") + " rows"), true, x.key + " fixture size");
    for (const t of a.checked) check(facts.includes(t), true, x.key + " checked " + t);
    const changed = x.runs.flatMap((r) => r.attempts).filter((t) => t.recheck?.changed).length + x.others.flatMap((o) => o.recheck || []).filter((e) => e.changed).length;
    check(await main.locator("[data-recomputed]").count(), rc ? changed : 0, x.key + " recomputed labels");
    for (const run of x.runs.slice(1)) {
      const h = (await main.locator('[id="run-' + run.run_id + '"] h2').innerText()).trim();
      if (run.role === "guided") check(h, "A separately approved retry, not the SIE run", x.key + " retry kept apart");
      if (run.role === "post_freeze") check(h, "A reproduction after the freeze, not a second holdout", x.key + " reproduction label");
    }
    if (x.runs[0].role === "holdout")
      check((await main.locator('[id="run-' + x.runs[0].run_id + '"] .eyebrow').innerText()).trim(), "Original frozen holdout choice: " + ({ bm25: "BM25", sie: "Superlinked SIE" }[a.selection.strategy] || a.selection.strategy), x.key + " holdout label");
    if (/\/plugin-/.test(x.repository)) check(await main.locator(".scope h3").first().innerText(), "What this shows about the plugin", x.key + " conclusion limited to the plugin");
    await unclipped();
  }
  // Back and forward keep the hash routes.
  await go("#replays", "#workspace .replay");
  await main.locator("#card-kestra-208 a.btn").click();
  await main.locator("#main-attempt").waitFor();
  await page.goBack();
  await main.locator(".replays").waitFor();
  check(new URL(page.url()).hash, "#replays", "back returns to the replay list");
  await page.goForward();
  await main.locator("#main-attempt").waitFor();
  check(new URL(page.url()).hash, "#replays/kestra-208", "forward reopens the replay");
}

(async () => {
  const data = await (await fetch(base + "assets/data.json")).json();
  const browser = await chromium.launch(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {});
  try {
    for (const [width, scheme] of [
      [1440, "light"],
      [1440, "dark"],
      [768, "light"],
      [768, "dark"],
      [390, "light"],
      [390, "dark"],
      [320, "dark"],
    ])
      await test(browser, data, width, scheme);
    console.log(count + " workspace checks passed");
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
