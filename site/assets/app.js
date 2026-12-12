/* Regression Replay page router. The bare URL and #story-* show the landing page (landing.js); every other hash,
   including the links of the retired workspace, opens the console (console.js). This is the only hashchange handler. */
"use strict";
(() => {
  const RR = window.RR;
  const landing = window.RRLanding || null;
  const consoleView = window.RRConsole || null;
  const loading = document.getElementById("loading");
  if (!RR || !landing || !consoleView) {
    if (loading) loading.firstChild.textContent = "The recorded data did not load. ";
    return;
  }
  function route(fromUser) {
    const read = RR.readHash();
    if (!read.malformed && landing.matches(read.hash)) {
      consoleView.hide();
      landing.show(read.hash, fromUser);
      return;
    }
    landing.hide();
    consoleView.show(read.hash, fromUser);
    window.scrollTo(0, 0);
  }
  window.addEventListener("hashchange", () => route(true));
  route(false);
  if (loading) loading.hidden = true;
})();
