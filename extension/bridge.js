// Relays between the page script (main.js) and the extension's background worker.
(() => {
  if (window.__audioSeamBridge) return;
  window.__audioSeamBridge = true;

  const send = msg => {
    try { chrome.runtime.sendMessage(msg).catch(() => {}); } catch (e) { /* extension reloaded */ }
  };
  const toPage = cmd => document.dispatchEvent(new CustomEvent("audioseam:cmd", { detail: cmd }));

  document.addEventListener("audioseam:state", e => {
    try {
      const s = JSON.parse(e.detail);
      send({ t: "state", playing: !!s.playing, has: !!s.has });
    } catch (err) {}
  });
  try {
    chrome.runtime.onMessage.addListener(msg => {
      if (msg && (msg.t === "pause" || msg.t === "resume" || msg.t === "report")) toPage(msg.t);
    });
  } catch (e) {}
  window.addEventListener("pagehide", () => send({ t: "state", playing: false, has: false }));
  toPage("report");
})();
