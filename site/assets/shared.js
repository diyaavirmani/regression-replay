/* Helpers shared by the landing page (landing.js), the console (console.js) and the router (app.js). */
"use strict";
window.RR = (() => {
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);
  // Only in-page anchors, relative paths and https links are rendered as links; anything else (javascript:, data:)
  // becomes an inert "#". Every href in the data passes through here, always as esc(safeHref(href)).
  const safeHref = (href) => {
    const h = String(href ?? "").trim();
    if (/^#[\w\-/.:]*$/.test(h) || /^https:\/\/[\w.-]+(:\d+)?(\/[^\s"'<>`]*)?$/.test(h)) return h;
    if (h && !/^[a-z][a-z0-9+.-]*:/i.test(h) && !h.startsWith("//") && !/[\s"'<>`]/.test(h)) return h;
    return "#";
  };
  // The one reading of location.hash for the whole page: a malformed escape (#%) never throws.
  const readHash = (raw = location.hash) => {
    const h = String(raw || "").replace(/^#/, "");
    try {
      return { hash: decodeURIComponent(h), malformed: false };
    } catch {
      return { hash: "", malformed: true };
    }
  };
  return { esc, safeHref, readHash };
})();
