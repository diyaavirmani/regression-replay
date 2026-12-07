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
    external = [];
  page.on("pageerror", (e) => errors.push(e.message));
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
  await go("", "#workspace .stats");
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
  await go("#replays", "#workspace .replay");
  check(
    (await main.locator(".replay .pill").allTextContents()).map((s) => s.trim().toUpperCase()),
    ["kestra", "humanize"].map((k) => data.v1[k].verdict),
    "replay verdicts",
  );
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
  check(external, [], "no requests outside the built dashboard");
  check(errors, [], "no runtime errors");
  console.log("ok " + width + " " + scheme);
  await ctx.close();
}
(async () => {
  const data = await (await fetch(base + "assets/data.json")).json();
  const browser = await chromium.launch();
  try {
    for (const [width, scheme] of [
      [1366, "light"],
      [1280, "dark"],
      [390, "light"],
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
