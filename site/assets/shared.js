/* Shared by the review workspace (review.js) and the evidence viewer (app.js): escaping, safe links, hash parsing and
   the decision record (regenerated/decision.json, schema rr.decision/1) as the dashboard shows it. Every figure here
   is read from assets/data.js; the wording of counts follows investigate/report.py so the CLI, Markdown, JSON and the
   dashboard say the same thing. Nothing here posts, fetches or stores anything. */
"use strict";
window.RR = (() => {
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
  // Only in-page anchors, relative paths and https links are rendered as links; anything else (javascript:, data:)
  // becomes an inert "#". Every href in the data passes through here.
  const safeHref = (href) => {
    const h = String(href ?? "").trim();
    if (/^#[\w\-/.:]*$/.test(h) || /^https:\/\/[\w.-]+(:\d+)?(\/[^\s"'<>`]*)?$/.test(h)) return h;
    if (h && !/^[a-z][a-z0-9+.-]*:/i.test(h) && !h.startsWith("//") && !/[\s"'<>`]/.test(h)) return h;
    return "#";
  };
  const own = (o, k) => o !== null && typeof o === "object" && Object.prototype.hasOwnProperty.call(o, k);
  // The one reading of location.hash for the whole page: a malformed escape (#%) or an unknown fragment never throws.
  const readHash = (raw = location.hash) => {
    const h = String(raw || "").replace(/^#/, "");
    try {
      return { hash: decodeURIComponent(h), malformed: false };
    } catch {
      return { hash: "", malformed: true };
    }
  };
  // The content security policy allows no inline style attributes. Rendered markup carries data-css="prop:value;..."
  // instead, applied through the CSSOM (which the policy permits) as soon as the markup is inserted.
  const applyCss = (root) => {
    const els = root.matches?.("[data-css]") ? [root] : [];
    els.push(...(root.querySelectorAll ? root.querySelectorAll("[data-css]") : []));
    for (const el of els) {
      for (const decl of el.getAttribute("data-css").split(";")) {
        const at = decl.indexOf(":");
        if (at > 0) el.style.setProperty(decl.slice(0, at).trim(), decl.slice(at + 1).trim());
      }
      el.removeAttribute("data-css");
    }
  };
  // The observer runs after the current task; code that measures layout right after rendering flushes first.
  const flushCss = () => applyCss(document.documentElement);
  if (typeof MutationObserver === "function") {
    new MutationObserver((list) => {
      for (const m of list) for (const n of m.addedNodes) if (n.nodeType === 1) applyCss(n);
    }).observe(document.documentElement, { childList: true, subtree: true });
  }
  const ticks = (t) => esc(t).replace(/`([^`]+)`/g, (_, c) => `<code>${c}</code>`);
  const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
  const link = (href, text, cls = "") => `<a href="${esc(safeHref(href))}"${cls ? ` class="${cls}"` : ""}>${text}</a>`;
  const ext = (href, text, cls = "") =>
    `<a href="${esc(safeHref(href))}" rel="noopener noreferrer"${cls ? ` class="${cls}"` : ""}>${text}<span class="dsr"> (external)</span></a>`;

  // ------------------------------------------------------------------------------------------- decision record
  const CLOSURE = { supported: "Closure supported", withheld: "Closure withheld", not_applicable: "Closure not applicable" };
  const CLOSURE_SHORT = { supported: "supported", withheld: "withheld", not_applicable: "not applicable" };
  const issueOf = (c, n) => (c?.decision?.issues || []).find((i) => i.number === Number(n)) || null;
  const toneOf = (c, status) => (c?.decision?.tones || {})[status] || "muted";
  const badge = (c, i) =>
    `<span class="dbadge tone-${esc(toneOf(c, i.status))}" data-status="${esc(i.status)}" title="${esc(i.status)}">${esc(i.status_label)}</span>`;
  const closure = (i) =>
    `<span class="dclosure is-${esc(i.closure)}" data-closure="${esc(i.closure)}">${esc(CLOSURE[i.closure] || i.closure)}</span>`;
  const review = (i) =>
    i.review_required ? `<span class="dreview" data-review="required">Review required</span>` : `<span class="dreview is-none" data-review="none">No review flagged</span>`;
  // the evidence figure exactly as report.py writes it: "S of P planned observations valid", or "nothing planned"
  const gaps = (ev) =>
    Object.entries(ev.repeats_by_version || {})
      .filter(([, x]) => x.valid !== x.planned)
      .map(([v, x]) => `${v} ${x.valid} of ${x.planned}`)
      .join("; ");
  const evidenceText = (ev) =>
    ev.planned ? `${ev.settled_observations} of ${ev.planned_observations} planned observations valid` : "nothing planned";
  const evidence = (i) => {
    const ev = i.evidence, g = ev.planned ? gaps(ev) : "";
    return `<span class="dobs${ev.planned ? (ev.complete ? " is-complete" : " is-short") : " is-none"}" data-settled="${esc(ev.settled_observations)}" data-planned="${esc(ev.planned ? ev.planned_observations : 0)}">${esc(evidenceText(ev))}</span>${g ? `<span class="dgaps">${esc(g)}</span>` : ""}`;
  };
  // valid repeats per version from the record; never the plan's repeat count. Nothing planned: no repeats row at all.
  const repeatsTable = (i, caption = "Valid repeats per version") => {
    const ev = i.evidence;
    if (!ev.planned || !ev.planned_observations) return "";
    const rows = Object.entries(ev.repeats_by_version || {});
    const short = rows.filter(([, x]) => x.valid < x.planned);
    const same = rows.length && new Set(rows.map(([, x]) => `${x.valid}/${x.planned}`)).size === 1;
    const line = short.length ? `${plural(short.length, "version")} short of the planned repeats: ${short.map(([v, x]) => `${v} ${x.valid} of ${x.planned}`).join(", ")}.`
      : same ? `${rows[0][1].valid} of ${rows[0][1].planned} planned repeats valid on each of ${plural(rows.length, "version")}.` : `Every planned repeat is valid on all ${plural(rows.length, "version")}.`;
    const table = `<div class="dscroll"><table class="drepeats" data-repeats="${esc(i.number)}"><caption>${esc(caption)}</caption><thead><tr><th scope="col">Version</th><th scope="col">Valid of planned repeats</th></tr></thead><tbody>${rows
      .map(([v, x]) => `<tr${x.valid < x.planned ? ' class="short"' : ""}><td>${esc(v)}</td><td data-valid="${esc(x.valid)}" data-of="${esc(x.planned)}">${esc(x.valid)} of ${esc(x.planned)}</td></tr>`)
      .join("")}</tbody></table></div>`;
    // complete evidence collapses to one line with the table one click away; any shortfall keeps the table open
    return `<section class="dsec drep" data-sec="repeats"><h3>Valid repeats per version</h3><p class="drepline${short.length ? " is-short" : ""}">${esc(line)}</p>` +
      `<details class="drepdetail"${short.length ? " open" : ""}><summary>Repeats on each version</summary>${table}</details></section>`;
  };
  const scopeText = (dec) => {
    if (dec.scope_status === "complete") return "Scope complete: every planned observation has a valid result.";
    if (dec.scope_status === "not_planned") return "Nothing planned: no experiment could be generated, so nothing ran.";
    return `Scope incomplete: ${plural(dec.incomplete_issues.length, "issue")} with incomplete required evidence (${dec.incomplete_issues.map((n) => "#" + n).join(", ")}).`;
  };
  const scope = (dec, hrefOf) =>
    `<p class="dscope is-${esc(dec.scope_status)}" data-scope="${esc(dec.scope_status)}" data-incomplete="${esc(dec.incomplete_issues.join(","))}"><b>${esc(scopeText(dec).split(":")[0])}</b>${esc(scopeText(dec).slice(scopeText(dec).indexOf(":")))}${dec.incomplete_issues.length && hrefOf ? ` ${dec.incomplete_issues.map((n) => link(hrefOf(n), "#" + esc(n))).join(" ")}` : ""}</p>`;
  const executionText = (dec) => {
    const x = dec.execution || {};
    return `${x.settled_observations} of ${x.planned_observations} planned observations valid, ${x.accepted_runs} accepted of ${x.recorded_runs} recorded container runs, ${(x.rejected_runs || []).length} rejected, ${(x.duplicate_runs || []).length} duplicate.`;
  };
  const closureText = (dec) => {
    const k = dec.counts;
    return `Closure supported for ${k.closure_supported} of ${k.selected} selected issues; ${k.closure_withheld} withheld; ${k.review_required} need review. Suggestions only: maintainers own every disposition.`;
  };
  // Filters over the decision record. Keys are stable hash segments: status-<status>, closure-<closure>, review-<state>.
  function filters(c) {
    const is = c?.decision?.issues || [];
    const labels = c?.decision?.status_labels || {};
    const statuses = [...new Set(is.map((i) => i.status))];
    return [
      ...statuses.map((s) => ({ key: `status-${s}`, group: "Decision", label: labels[s] || s, test: (i) => i.status === s })),
      ...["supported", "withheld", "not_applicable"].map((k) => ({ key: `closure-${k}`, group: "Closure", label: CLOSURE[k], test: (i) => i.closure === k })),
      { key: "review-required", group: "Review", label: "Review required", test: (i) => i.review_required },
      { key: "review-none", group: "Review", label: "No review flagged", test: (i) => !i.review_required },
    ].map((f) => ({ ...f, count: is.filter(f.test).length }));
  }
  // Aggregate tiles. Each tile carries the decision.counts key it shows, so tests can compare it with the record.
  function counts(c, hrefOf) {
    const dec = c.decision, k = dec.counts, labels = dec.status_labels || {};
    const na = k.selected - k.closure_supported - k.closure_withheld;
    const tile = (key, n, label, href, tone = "") =>
      `<li class="dtile${tone ? " tone-" + tone : ""}" data-count-key="${esc(key)}"${key === "closure_not_applicable" ? ` data-derived="selected - closure_supported - closure_withheld"` : ""}>${href ? `<a href="${esc(safeHref(href))}">` : "<span>"}<b>${esc(n)}</b><span>${esc(label)}</span>${href ? "</a>" : "</span>"}</li>`;
    const status = Object.keys(labels).filter((s) => k[s] > 0);
    return `<ul class="dtiles" aria-label="Decision counts">${tile("selected", k.selected, "selected issues", hrefOf && hrefOf("all"))}${tile("closure_supported", k.closure_supported, "closure supported", hrefOf && hrefOf("closure-supported"), "ok")}${tile("closure_withheld", k.closure_withheld, "closure withheld", hrefOf && hrefOf("closure-withheld"), "warn")}${tile("closure_not_applicable", na, "closure not applicable", hrefOf && hrefOf("closure-not_applicable"), "muted")}${tile("review_required", k.review_required, "need review", hrefOf && hrefOf("review-required"))}${tile("with_contradictions", k.with_contradictions, "with contradictions", null, k.with_contradictions ? "bad" : "")}${tile("incomplete_evidence", k.incomplete_evidence, "with incomplete evidence", null, k.incomplete_evidence ? "warn" : "")}</ul>` +
      `<ul class="dstatus" aria-label="Issues by decision status">${status.map((s) => `<li data-count-key="${esc(s)}">${hrefOf ? `<a href="${esc(safeHref(hrefOf("status-" + s)))}">` : ""}<span class="dbadge tone-${esc(toneOf(c, s))}">${esc(labels[s])}</span> <b>${esc(k[s])}</b>${hrefOf ? "</a>" : ""}</li>`).join("")}</ul>`;
  }

  // ------------------------------------------------------------------------------------------- generated briefs
  // case.briefs holds only what the rest of the data lacks (input provenance, the report's command lines, how each
  // check invoked the code, the duplicate chain); results are joined here from the recorded outcomes.
  const ROLE = { scenario: "Primary check (from the report)", control: "Control (behaviour the fix should not change)", contrast: "Contrast" };
  const outcomeOf = (c, id) => (c.outcomes || []).find((o) => o.experiment_id === id) || null;
  const atLabel = (o, label) => (o && label ? o.versions.find((v) => v.version === label) || null : null);
  const atKind = (c, o, kind) => atLabel(o, (c.versions || []).find((v) => v.kind === kind)?.label);
  const obs = (r) => (r && r.observed && r.observed.length ? r.observed.join("; ") : "not run");
  const sha = (r) => (r && r.sha ? ` <code>${esc(r.sha.slice(0, 7))}</code>` : "");
  const words = (st) => String(st || "").replace(/_/g, " ").toLowerCase();
  // Missing and contradictory evidence, always shown before the suggested action.
  function gapsBlock(c, i) {
    const parts = [];
    for (const x of i.contradictions || [])
      parts.push(`<li class="contra" data-contradiction="${esc(x.scenario_id)}"><b>Contradiction:</b> <code>${esc(x.scenario_id)}</code> (${esc(x.origin)}) is ${esc(x.state)}. ${esc(x.detail || "")} ${x.source_url ? ext(x.source_url, "source") : ""}</li>`);
    const byReason = new Map();
    for (const m of i.uncovered_scenarios || []) byReason.set(m.reason, [...(byReason.get(m.reason) || []), m.scenario_id]);
    for (const [reason, ids] of byReason)
      parts.push(`<li class="missing" data-missing="${esc(ids.join(","))}"><b>Not tested:</b> ${esc(ids.join(", "))}: ${esc(reason)}.</li>`);
    for (const m of i.remaining_checks || []) parts.push(`<li class="missing" data-missing="check"><b>Missing:</b> ${esc(m)}</li>`);
    if (i.evidence.planned && !i.evidence.complete) {
      const g = gaps(i.evidence);
      parts.push(`<li class="missing" data-missing="repeats"><b>Incomplete:</b> ${esc(evidenceText(i.evidence))}${g ? ` (${esc(g)})` : ""}.</li>`);
    }
    const none = !i.evidence.planned
      ? "Nothing was planned for this report, so there is no evidence either way."
      : "Nothing missing: every planned observation has a valid result, and no contradiction is recorded.";
    return `<section class="dsec dgapsec" data-sec="missing"><h3>Missing and contradictory evidence</h3>${parts.length ? `<ul>${parts.join("")}</ul>` : `<p class="dnone">${esc(none)}</p>`}</section>`;
  }
  // The suggested action is a suggestion: acting on it is the maintainer's explicit decision, made outside this page.
  const commandOf = (c, i) => {
    const draft = c.regenerated?.drafts?.[i.number];
    return draft ? `gh issue comment ${i.number} --repo ${c.repository} --body-file ${draft.path}` : null;
  };
  function commandBlock(c, i) {
    const cmd = commandOf(c, i);
    return `<section class="dsec dpost" data-sec="post"><h3>Posting is your decision</h3><p class="dsmall">This page is read-only and never closes, labels or comments.${cmd ? " If you decide to post the draft after editing it, run this yourself from a clone of the repository:" : " No draft was written for this report."}</p>` +
      `${cmd ? `<div class="dcmd"><pre tabindex="0" aria-label="Local command">${esc(cmd)}</pre><button type="button" class="dcopy" data-copy="${esc(cmd)}">Copy command</button></div>` : ""}</section>`;
  }
  function actionBlock(c, i, opts = {}) {
    const cmd = commandOf(c, i);
    return `<section class="dsec daction" data-sec="action"><h3>Suggested action</h3><p class="dact"><b>${esc(i.action)}</b></p>${(i.follow_up_actions || []).length ? `<p class="dsmall">Also: ${i.follow_up_actions.map(esc).join("; ")}</p>` : ""}<p class="dsmall">A suggestion for review. Acting on this issue is your decision: this page is read-only and never closes, labels or comments.${cmd && opts.command !== false ? " If you decide to post the draft after editing it, run this yourself from a clone of the repository:" : ""}</p>${cmd && opts.command !== false ? `<div class="dcmd"><pre tabindex="0" aria-label="Local command">${esc(cmd)}</pre><button type="button" class="dcopy" data-copy="${esc(cmd)}">Copy command</button></div>` : ""}</section>`;
  }
  function sourcesBlock(c, b) {
    if (!b || !b.sources.length) return "";
    const blocks = b.sources.map((f) => {
      const head = f.kind === "report" ? "From the report body" : `From ${ticks(f.label)}`;
      return `<div class="dsrc" data-origin="${esc(f.kind)}" data-scenarios="${esc(f.scenarios.join(","))}"><p><b>${head}</b> ${ext(f.url, "source")}${f.via_url ? ` ${ext(f.via_url, "comment")}` : ""}</p><ul>${f.scenarios
        .map((sid) => {
          const code = c.scenarios?.[sid]?.code;
          return `<li><code>${esc(sid)}</code>${code ? ` <code class="dcode">${esc(code)}</code>` : ""}</li>`;
        })
        .join("")}</ul></div>`;
    });
    const facts = new Map();
    for (const f of b.sources)
      for (const sid of f.scenarios) for (const v of c.scenarios?.[sid]?.reported_versions || []) if (!facts.has(String(v.value))) facts.set(String(v.value), v);
    const tr = b.transcripts.length
      ? `<p class="dsmall">The report's own command line${b.transcripts.length > 1 ? "s" : ""}: ${b.transcripts.map((t) => `<code>$ ${esc(t)}</code>`).join(", ")}${b.report_source ? ` (${link(b.report_source, "saved snapshot")})` : ""}.</p>`
      : "";
    const vs = facts.size
      ? `<p class="dsmall">Versions named: ${[...facts.values()].map((v) => `<code>${esc(v.value)}</code> (${esc(v.basis)}${v.basis === "inferred" ? `: ${esc(v.quote)}` : ""})`).join(", ")}.</p>`
      : "";
    return `<section class="dsec dsources" data-sec="reported"><h3>What the report gives</h3>${blocks.join("")}${tr}${vs}</section>`;
  }
  function checksBlock(c, b) {
    if (!b || !b.checks.length) return `<section class="dsec dchecks" data-sec="checks"><h3>What ran</h3><p class="dnone">No check ran for this report.</p></section>`;
    const before = (c.versions || []).find((v) => v.kind === "pre_fix"),
      after = (c.versions || []).find((v) => v.kind === "fix");
    const order = [...b.checks].sort((x, y) => (y.role === "scenario" ? 1 : 0) - (x.role === "scenario" ? 1 : 0));
    const cell = (r) => `<code>${esc(obs(r))}</code>${sha(r)}${r?.evidence?.[0] ? ` ${link(r.evidence[0], "run")}` : ""}`;
    return `<section class="dsec dchecks" data-sec="checks"><h3>What ran: primary check and controls</h3><div class="dscroll"><table class="dchecktable"><thead><tr><th scope="col">Check</th><th scope="col">Input</th><th scope="col">Before the merge (${esc(before?.label || "parent")})</th><th scope="col">After the merge (${esc(after?.label || "merge")})</th><th scope="col">Outcome</th></tr></thead><tbody>${order
      .map((x) => {
        const o = outcomeOf(c, x.experiment_id);
        return `<tr data-experiment="${esc(x.experiment_id)}" data-role="${esc(x.role)}"><th scope="row">${esc(ROLE[x.role] || x.role)}<br><code>${esc(x.experiment_id)}</code></th><td>${ticks(x.input)}</td><td data-side="baseline">${cell(atKind(c, o, "pre_fix"))}</td><td data-side="candidate">${cell(atKind(c, o, "fix"))}</td><td>${esc(words(x.state))}${x.changed_by_pr ? "; <b>changed at the merge</b>" : ""}</td></tr>`;
      })
      .join("")}</tbody></table></div></section>`;
  }
  function timelineBlock(c, b) {
    const t = b?.timeline;
    if (!t) return "";
    const p = outcomeOf(c, t.primary), k = t.control ? outcomeOf(c, t.control) : null;
    const named = new Set(b.named_versions || []);
    return `<section class="dsec dtimeline" data-sec="timeline"><h3>Version timeline</h3><p class="dsmall">Every recorded version in date order: the primary check${t.primary ? ` (<code>${esc(t.primary)}</code>)` : ""}${t.control ? ` and the control <code>${esc(t.control)}</code>` : ""}. A mark shows a version the report names.</p><div class="dscroll"><table><thead><tr><th scope="col">Version</th><th scope="col">Date</th><th scope="col">Has the fix</th><th scope="col">Primary check</th>${t.control ? '<th scope="col">Control</th>' : ""}</tr></thead><tbody>${(c.versions || [])
      .map(
        (v) =>
          `<tr data-version="${esc(v.label)}"${named.has(v.label) ? ' class="named"' : ""}><td>${esc(v.label)}${named.has(v.label) ? ' <span class="dnamed">named in the report</span>' : ""}</td><td>${esc(String(v.date || "").slice(0, 10))}</td><td>${v.contains_fix ? "yes" : "no"}</td><td data-col="primary"><code>${esc(obs(atLabel(p, v.label)))}</code></td>${t.control ? `<td data-col="control"><code>${esc(obs(atLabel(k, v.label)))}</code></td>` : ""}</tr>`,
      )
      .join("")}</tbody></table></div></section>`;
  }
  function duplicateBlock(c, b, hrefOf) {
    if (!b) return "";
    const parts = [];
    const d = b.duplicate;
    if (d) {
      const t = d.target, td = issueOf(c, d.of);
      parts.push(`<li data-duplicate-of="${esc(d.of)}">Closed by ${esc(d.by)} on ${esc(String(d.at).slice(0, 10))} with the comment “${esc(d.comment)}” (${link(d.source, "saved comments")}).</li>`);
      parts.push(
        `<li>${hrefOf && td ? link(hrefOf(d.of), "#" + esc(d.of)) : "#" + esc(d.of)}${t.title ? ` “${esc(t.title)}”` : ""}: ${t.state ? `${esc(t.state)} in the saved snapshot${t.closed_at ? ` (closed ${esc(String(t.closed_at).slice(0, 10))})` : ""}` : "state not in the saved snapshots"}. ${td ? `This investigation's decision for it: ${esc(td.status_label)}; suggested action: ${esc(td.action)}.` : "It was not selected for this investigation, so it has no decision here."}</li>`,
      );
    }
    for (const n of b.duplicates || [])
      parts.push(`<li data-duplicate-from="${esc(n)}">${hrefOf ? link(hrefOf(n), "#" + esc(n)) : "#" + esc(n)} was closed as a duplicate of this report.</li>`);
    if (!parts.length) return "";
    return `<section class="dsec ddup" data-sec="duplicates"><h3>Duplicate chain</h3><ul>${parts.join("")}</ul></section>`;
  }
  // The whole generated description. Order: decision, missing and contradictory evidence, suggested action, then the
  // report, what ran, the valid repeats, the version timeline and the duplicate chain.
  function brief(c, n, opts = {}) {
    const i = issueOf(c, n);
    if (!i) return "";
    const b = c.briefs?.[String(n)] || null;
    const head = `<div class="dhead" data-issue="${esc(i.number)}">${badge(c, i)} ${closure(i)} ${review(i)}<p class="dev">${evidence(i)}</p></div>`;
    return `<div class="dbrief" data-brief="${esc(i.number)}">${head}${gapsBlock(c, i)}${actionBlock(c, i, opts)}${sourcesBlock(c, b)}${checksBlock(c, b)}${repeatsTable(i)}${timelineBlock(c, b)}${duplicateBlock(c, b, opts.hrefOf)}<p class="dsmall dsrcnote">Generated from ${link(c.decision.path, "decision.json")}, the recorded outcomes and the saved GitHub snapshots; nothing in this description is written by hand.</p></div>`;
  }

  // ------------------------------------------------------------------------------------------- measurements
  // Verdict counts in a fixed order (positive first), exactly as the source file gives them.
  const VERDICT_ORDER = ["VERIFIED", "UNVERIFIED", "NOT_DEMONSTRATED"];
  const verdictText = (v) => Object.entries(v).sort(([a], [b]) => (VERDICT_ORDER.indexOf(a) + 1 || 99) - (VERDICT_ORDER.indexOf(b) + 1 || 99)).map(([x, n]) => `${n} ${x}`).join(", ");
  const BASIS_LABEL = { approved: "approved claim", retrospective: "retrospective", simulated: "simulated", recorded: "recorded",
    newly_executed: "newly executed", offline: "offline", live: "live", planned_only: "planned only" };
  const pairText = (v) => (v && typeof v === "object" && "count" in v ? `${v.count} of ${v.of}` : v === null || v === undefined ? "n/a" : String(v));
  function basisTags(row) {
    return row.basis.map((b) => `<span class="dbasis b-${esc(b)}" data-basis="${esc(b)}">${esc(BASIS_LABEL[b] || b)}</span>`).join(" ");
  }
  function measurementsTable(M, family) {
    const rows = M.rows.filter((r) => r.family === family);
    if (family === "test_verification") {
      const cols = [
        ["verified", "Attempts verified"],
        ["verdicts", "Verdicts"],
        ["distinct_fixes", "Distinct real fixes verified"],
        ["false_on_control_attempts", "False verifications on control attempts"],
        ["false_on_distinct_controls", "On distinct control tests"],
        ["abstentions_on_acceptable", "Abstentions on acceptable tests"],
      ];
      return `<div class="dscroll"><table class="dmeasure" data-family="${esc(family)}"><thead><tr><th scope="col">Measurement</th><th scope="col">Rules</th><th scope="col">Basis</th>${cols.map(([, l]) => `<th scope="col">${esc(l)}</th>`).join("")}<th scope="col">Counted</th><th scope="col">Source</th></tr></thead><tbody>${rows
        .map(
          (r) =>
            `<tr data-row="${esc(r.id)}" data-counted="${r.counted}"><th scope="row">${esc(r.label)}${r.note ? `<span class="dsmall">${esc(r.note)}</span>` : ""}</th><td>${r.rules ? "v" + esc(r.rules) : "n/a"}</td><td>${basisTags(r)}</td>${cols
              .map(([k]) => `<td data-col="${esc(k)}">${k === "verdicts" ? (r.values.verdicts ? esc(verdictText(r.values.verdicts)) : "n/a") : r.values[k] !== undefined ? esc(pairText(r.values[k])) : "n/a"}</td>`)
              .join("")}<td>${r.counted ? "yes" : "no, shown apart"}</td><td>${r.sources.map((s) => link(s, `<code>${esc(s.split("/").pop())}</code>`)).join(" ")}</td></tr>`,
        )
        .join("")}</tbody></table></div>`;
    }
    return `<div class="dscroll"><table class="dmeasure" data-family="${esc(family)}"><thead><tr><th scope="col">Measurement</th><th scope="col">Basis</th><th scope="col">Figures</th><th scope="col">Counted</th><th scope="col">Source</th></tr></thead><tbody>${rows
      .map((r) => {
        const v = r.values;
        const figs = v.figures !== undefined
          ? v.figures
          : v.selected !== undefined
          ? `${v.closure_supported} of ${v.selected} selected with closure supported; ${v.closure_withheld} withheld; ${v.review_required} need review; ${v.experiments} experiments; ${pairText(v.container_runs)} container runs; ${pairText(v.observations)} observations; scope ${v.scope_status}`
          : v.related_with_sie !== undefined
            ? `related ${v.related_with_sie} with SIE, ${v.related_without_sie} without; labelled targets ${v.targets_with_sie} and ${v.targets_without_sie} of ${v.targets}; experiments planned ${v.experiments_with_sie} and ${v.experiments_without_sie}`
            : v.requests !== undefined
              ? `${v.requests} live requests; ${v.spend?.credits_reported_by_sie ?? "n/a"} credits reported in ${v.spend?.recordings ?? "n/a"} recordings`
              : JSON.stringify(v);
        return `<tr data-row="${esc(r.id)}" data-counted="${r.counted}"><th scope="row">${esc(r.label)}${r.note ? `<span class="dsmall">${esc(r.note)}</span>` : ""}</th><td>${basisTags(r)}</td><td>${esc(figs)}</td><td>${r.counted ? "yes" : "no, shown apart"}</td><td>${r.sources.map((s) => link(s, `<code>${esc(s.split("/").pop())}</code>`)).join(" ")}</td></tr>`;
      })
      .join("")}</tbody></table></div>`;
  }
  const basisLegend = (M) =>
    `<dl class="dlegend">${Object.entries(M.basis).map(([k, v]) => `<div><dt>${`<span class="dbasis b-${esc(k)}" data-basis="${esc(k)}">${esc(BASIS_LABEL[k] || k)}</span>`}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`;
  const row = (M, id) => M.rows.find((r) => r.id === id) || null;

  return {
    esc, safeHref, own, readHash, ticks, cap, plural, applyCss, flushCss,
    decision: { issueOf, toneOf, badge, closure, review, evidence, evidenceText, gaps, repeatsTable, scope, scopeText, commandBlock,
      executionText, closureText, filters, counts, brief, gapsBlock, actionBlock, sourcesBlock, checksBlock, timelineBlock,
      duplicateBlock, CLOSURE, CLOSURE_SHORT },
    measurements: { table: measurementsTable, legend: basisLegend, row, pairText, BASIS_LABEL, basisTags },
  };
})();
