// Runs in the page itself. Keeps track of <audio>/<video> elements, reports
// whether any is audibly playing, and pauses/resumes them on request.
(() => {
  if (window.__audioSeamMain) return;
  window.__audioSeamMain = true;

  const tracked = new Set();
  const pausedByUs = new Set();
  let last = null;
  let timer = null;

  const audible = el =>
    !el.paused && !el.ended && !el.muted && el.volume > 0 && el.readyState >= 2 &&
    !(Number.isFinite(el.duration) && el.duration < 2.5);   // skip blips and UI sounds

  const report = force => {
    timer = null;
    for (const el of tracked) {
      if (!el.isConnected && el.paused && !pausedByUs.has(el)) tracked.delete(el);
    }
    let playing = false;
    for (const el of tracked) if (audible(el)) { playing = true; break; }
    const state = JSON.stringify({ playing, has: tracked.size > 0 });
    if (state !== last || force) {
      last = state;
      document.dispatchEvent(new CustomEvent("audioseam:state", { detail: state }));
    }
  };
  const schedule = () => { if (timer === null) timer = setTimeout(report, 30); };

  const EVENTS = ["play", "playing", "pause", "ended", "volumechange", "emptied", "loadeddata", "durationchange"];
  const track = el => {
    if (tracked.has(el)) return;
    tracked.add(el);
    for (const ev of EVENTS) el.addEventListener(ev, schedule, { passive: true });
    schedule();
  };

  // Elements that are started from script (including ones never added to the page).
  const origPlay = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (...args) {
    try { track(this); } catch (e) {}
    return origPlay.apply(this, args);
  };
  // Elements that start on their own (autoplay attribute).
  for (const ev of ["play", "playing"]) {
    document.addEventListener(ev, e => {
      if (e.target instanceof HTMLMediaElement) track(e.target);
    }, true);
  }
  setInterval(report, 1000);

  document.addEventListener("audioseam:cmd", e => {
    const cmd = e.detail;
    if (cmd === "pause") {
      for (const el of tracked) {
        if (audible(el)) { pausedByUs.add(el); el.pause(); }
      }
    } else if (cmd === "resume") {
      for (const el of pausedByUs) {
        if (el.paused) { const p = origPlay.call(el); if (p && p.catch) p.catch(() => {}); }
      }
      pausedByUs.clear();
    } else if (cmd === "report") {
      report(true);
    }
    schedule();
  });
})();
