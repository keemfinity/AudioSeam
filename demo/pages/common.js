// Tells the recording script where this page's play button is on screen.
function reportButton(id, el) {
  const send = () => {
    const r = el.getBoundingClientRect();
    fetch("/geom", { method: "POST", body: JSON.stringify({
      id, x: r.left + r.width / 2, y: r.top + r.height / 2, dpr: window.devicePixelRatio }) }).catch(() => {});
  };
  send(); setTimeout(send, 500); setTimeout(send, 2000);
  window.addEventListener("resize", send);
}
const fmt = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
