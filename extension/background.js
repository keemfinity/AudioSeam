// AudioSeam background worker: collects per-tab play state and talks to the
// desktop app over a local WebSocket (127.0.0.1 only).
const URL_WS = "ws://127.0.0.1:38917/ws/ext";

const frames = new Map();   // tabId -> Map(frameId -> {playing, has})
let ws = null;
let instance = null;
let sendTimer = null;
let keepalive = null;

function brand() {
  const brands = (navigator.userAgentData?.brands || []).map(b => b.brand).join(" ");
  if (/Brave/i.test(brands)) return "brave";
  if (/Edge/i.test(brands)) return "edge";
  if (/Opera/i.test(brands)) return "opera";
  if (/Vivaldi/i.test(navigator.userAgent)) return "vivaldi";
  return "chrome";
}

async function getInstance() {
  if (instance) return instance;
  const got = await chrome.storage.local.get("instance");
  instance = got.instance || Math.random().toString(36).slice(2, 10);
  if (!got.instance) await chrome.storage.local.set({ instance });
  return instance;
}

async function snapshot() {
  const tabs = await chrome.tabs.query({});
  const out = [];
  for (const tab of tabs) {
    const f = frames.get(tab.id);
    let has = false, mediaPlaying = false;
    if (f) for (const s of f.values()) { has = has || s.has; mediaPlaying = mediaPlaying || s.playing; }
    const muted = !!tab.mutedInfo?.muted;
    // Trust the page's media elements when we can see them; otherwise fall back
    // to the browser's own "this tab is making sound" flag (Web Audio, plugins).
    const playing = !muted && (has ? mediaPlaying : !!tab.audible);
    if (!has && !tab.audible) continue;
    out.push({ id: tab.id, url: tab.url || "", title: tab.title || "", playing, controllable: has });
  }
  return { type: "snapshot", brand: brand(), instance: await getInstance(), tabs: out };
}

function scheduleSend() {
  if (sendTimer) return;
  sendTimer = setTimeout(async () => {
    sendTimer = null;
    if (!ws || ws.readyState !== WebSocket.OPEN) return connect();
    try { ws.send(JSON.stringify(await snapshot())); } catch (e) {}
  }, 40);
}

function connect() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  try { ws = new WebSocket(URL_WS); } catch (e) { ws = null; return; }
  ws.onopen = () => {
    scheduleSend();
    // Regular traffic keeps this worker (and the connection) alive.
    clearInterval(keepalive);
    keepalive = setInterval(scheduleSend, 20000);
    askAllTabs();
  };
  ws.onmessage = e => {
    let m; try { m = JSON.parse(e.data); } catch (err) { return; }
    if (m.type === "cmd" && Number.isInteger(m.tabId) && (m.action === "pause" || m.action === "resume")) {
      chrome.tabs.sendMessage(m.tabId, { t: m.action }).catch(() => {});
    }
  };
  ws.onclose = () => { ws = null; clearInterval(keepalive); };
  ws.onerror = () => {};
}

async function askAllTabs() {
  for (const tab of await chrome.tabs.query({})) {
    chrome.tabs.sendMessage(tab.id, { t: "report" }).catch(() => {});
  }
}

// Tabs that were already open when the extension was installed have no content
// scripts yet; add them so the user doesn't have to reload everything.
async function injectEverywhere() {
  for (const tab of await chrome.tabs.query({ url: ["http://*/*", "https://*/*"] })) {
    const target = { tabId: tab.id, allFrames: true };
    chrome.scripting.executeScript({ target, files: ["main.js"], world: "MAIN" }).catch(() => {});
    chrome.scripting.executeScript({ target, files: ["bridge.js"] }).catch(() => {});
  }
}

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (!msg || msg.t !== "state" || !sender.tab) return;
  let f = frames.get(sender.tab.id);
  if (!f) frames.set(sender.tab.id, f = new Map());
  if (!msg.has && !msg.playing) f.delete(sender.frameId);
  else f.set(sender.frameId, { playing: !!msg.playing, has: !!msg.has });
  scheduleSend();
});

chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.status === "loading" && change.url) frames.delete(tabId);
  if ("audible" in change || "mutedInfo" in change || "url" in change || "title" in change || change.status) scheduleSend();
});
chrome.tabs.onRemoved.addListener(tabId => { frames.delete(tabId); scheduleSend(); });
chrome.tabs.onReplaced.addListener((added, removed) => { frames.delete(removed); scheduleSend(); });

chrome.runtime.onInstalled.addListener(() => { injectEverywhere(); connect(); });
chrome.runtime.onStartup.addListener(connect);
chrome.alarms.create("reconnect", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(connect);
connect();
