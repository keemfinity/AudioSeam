"""Ties detection, the engine, the browser extension and the settings UI together."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
import webbrowser
from collections import deque

from aiohttp import WSMsgType, web

from . import PORT, __version__
from . import config as cfgmod
from .apps import (APPCOMMAND_TOGGLE, BRAND_EXE, BROWSERS, MEDIA_APPS, app_label,
                   aumid_label, aumid_to_exe, site_label)
from .engine import IGNORED, NORMAL, Engine, Obs
from .smtc import MediaSessions
from .wasapi import SILENCE_PAUSED, AudioWatcher
from .winctl import toggle_play_pause

UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
URL = f"http://127.0.0.1:{PORT}/"
TICK = 0.1


class App:
    def __init__(self):
        self.cfg = cfgmod.Config()
        self.engine = Engine()
        self.audio = AudioWatcher()
        self.media = MediaSessions()
        self.exts: dict[str, dict] = {}      # instance id -> {"ws", "brand", "tabs"}
        self.ui_clients: set[web.WebSocketResponse] = set()
        self.controllers: dict[str, tuple] = {}
        self.log: deque = deque(maxlen=40)
        self.loop: asyncio.AbstractEventLoop | None = None
        self.on_state = None                 # callback(enabled) for the tray
        self._last_state = ""
        self._stop = asyncio.Event()

    # ------------------------------------------------------------ observation
    def observe(self) -> list[Obs]:
        obs: list[Obs] = []
        self.controllers = {}
        audio = self.audio.snapshot
        sessions = self.media.poll()
        ext_exes = {BRAND_EXE.get(e["brand"]) for e in self.exts.values()}

        # Browser tabs reported by the extension
        for inst, ext in self.exts.items():
            for tab in ext["tabs"].values():
                label = site_label(tab.get("url", ""))
                key = f"tab:{inst}:{tab['id']}"
                rule_id = f"site:{label}"
                self.cfg.ensure_rule(rule_id, label, NORMAL) if tab.get("playing") else None
                obs.append(Obs(key, rule_id, label, bool(tab.get("playing")),
                               bool(tab.get("controllable")), tab.get("title", "")))
                self.controllers[key] = ("tab", inst, tab["id"])

        # Apps: merge media sessions and raw audio per exe
        apps: dict[str, dict] = {}
        for aumid, s in sessions.items():
            exe = aumid_to_exe(aumid)
            ident = exe or f"smtc:{aumid}"
            a = apps.setdefault(ident, {"exe": exe, "aumids": [], "smtc_playing": False,
                                        "title": "", "label": app_label(exe) if exe else aumid_label(aumid)})
            a["aumids"].append(aumid)
            a["smtc_playing"] = a["smtc_playing"] or s["playing"]
            if s["title"] and (s["playing"] or not a["title"]):
                a["title"] = s["title"]
        for exe, e in audio.items():
            a = apps.setdefault(exe, {"exe": exe, "aumids": [], "smtc_playing": False,
                                      "title": "", "label": app_label(exe)})
            a["audio_playing"] = e["playing"]
            a["quiet_for"] = e["quiet_for"]
            a["pids"] = e["pids"]

        for ident, a in apps.items():
            exe = a["exe"]
            if exe in ext_exes:
                continue                     # the extension reports this browser per tab
            rule_id = f"app:{exe}" if exe else ident
            has_session = bool(a["aumids"])
            audio_playing = a.get("audio_playing", False)
            if has_session and exe not in BROWSERS:
                playing = a["smtc_playing"]
            elif has_session:
                # A browser's session covers its main video; raw audio catches the
                # rest. Once the session says paused, a moment of silence is enough.
                playing = a["smtc_playing"] or a.get("quiet_for", float("inf")) <= SILENCE_PAUSED
            else:
                playing = audio_playing
            known = has_session or exe in MEDIA_APPS
            if rule_id not in self.cfg.rules:
                if not (known or playing):
                    continue                 # silent unknown app: not interesting
                self.cfg.ensure_rule(rule_id, a["label"], NORMAL if known else IGNORED)
            key = rule_id
            if has_session:
                self.controllers[key] = ("smtc", a["aumids"])
                controllable = True
            elif exe in APPCOMMAND_TOGGLE:
                self.controllers[key] = ("toggle", a.get("pids", set()), playing)
                controllable = True
            else:
                controllable = False
            obs.append(Obs(key, rule_id, self.cfg.rules[rule_id].get("label", a["label"]),
                           playing, controllable, a["title"]))
        return obs

    # --------------------------------------------------------------- commands
    def execute(self, key: str, action: str):
        c = self.controllers.get(key)
        if not c:
            return
        if c[0] == "smtc":
            for aumid in c[1]:
                asyncio.create_task(self.media.command(aumid, action))
        elif c[0] == "toggle":
            is_playing = c[2]
            if (action == "pause") == is_playing:
                self.loop.run_in_executor(None, toggle_play_pause, c[1])
        elif c[0] == "tab":
            ext = self.exts.get(c[1])
            if ext:
                asyncio.create_task(self._send(ext["ws"], {"type": "cmd", "tabId": c[2], "action": action}))

    @staticmethod
    async def _send(ws, msg):
        try:
            await ws.send_json(msg)
        except Exception:
            pass

    # ------------------------------------------------------------------ state
    def state(self) -> dict:
        sources = []
        for t in self.engine.tracks.values():
            rule = self.cfg.rules.get(t.obs.rule_id, {})
            role = rule.get("role", NORMAL)
            if t.playing:
                status = "playing"
            elif t.waiting:
                status = "waiting"
            else:
                continue
            sources.append({"key": t.obs.key, "label": t.obs.label, "detail": t.obs.detail,
                            "status": status, "role": role, "for": t.waiting_for,
                            "controllable": t.obs.controllable,
                            # waiting sources list in the order they will come back
                            "since": t.waiting_since if status == "waiting" else t.play_since})
        sources.sort(key=lambda s: (s["status"] != "playing", -s["since"]))
        for s in sources:
            del s["since"]
        rules = [{"id": k, **v} for k, v in self.cfg.rules.items()]
        rules.sort(key=lambda r: (r["id"].split(":")[0] != "app" and r["id"].split(":")[0] != "smtc",
                                  r["label"].lower()))
        connected = sorted({e["brand"] for e in self.exts.values()})
        return {
            "version": __version__,
            "enabled": self.cfg.enabled,
            "resume_delay": self.cfg.resume_delay,
            "forget_after_min": self.cfg.forget_after_min,
            "autostart": cfgmod.autostart_enabled(),
            "sources": sources,
            "rules": rules,
            "extensions": connected,
            "extension_path": os.path.join(cfgmod.ROOT, "extension"),
            "log": list(self.log),
            "audio_error": self.audio.error,
        }

    async def broadcast(self, force=False):
        if not self.ui_clients:
            self._last_state = ""
            return
        st = self.state()
        blob = json.dumps(st)
        if blob == self._last_state and not force:
            return
        self._last_state = blob
        for ws in list(self.ui_clients):
            try:
                await ws.send_str(blob)
            except Exception:
                self.ui_clients.discard(ws)

    def set_enabled(self, on: bool):
        self.cfg.enabled = bool(on)
        self.cfg.save()
        self.note("AudioSeam turned " + ("on" if on else "off"))
        if self.on_state:
            self.on_state(self.cfg.enabled)

    def note(self, text: str):
        self.log.appendleft({"t": time.strftime("%H:%M:%S"), "text": text})

    # ------------------------------------------------------------------- loop
    async def tick_loop(self):
        while not self._stop.is_set():
            try:
                obs = self.observe()
                cmds, events = self.engine.update(obs, time.monotonic(), self.cfg.settings())
                for e in events:
                    self.note(e)
                for key, action in cmds:
                    self.execute(key, action)
                await self.broadcast()
            except Exception as e:  # keep running whatever happens
                self.note(f"Error: {e!r}")
            await asyncio.sleep(TICK)

    # ----------------------------------------------------------------- server
    @staticmethod
    def _local(request: web.Request) -> bool:
        return request.host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    async def h_index(self, request):
        if not self._local(request):
            raise web.HTTPForbidden()
        return web.FileResponse(os.path.join(UI_DIR, "index.html"),
                                headers={"Cache-Control": "no-store"})

    async def h_ping(self, request):
        return web.json_response({"app": "audioseam", "version": __version__})

    async def h_ui_ws(self, request):
        origin = request.headers.get("Origin", "")
        if not self._local(request) or origin not in (URL[:-1], f"http://localhost:{PORT}"):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        self.ui_clients.add(ws)
        await ws.send_str(json.dumps(self.state()))
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    self.handle_ui(json.loads(msg.data))
                except (ValueError, KeyError, TypeError):
                    pass
                await self.broadcast(force=True)
        finally:
            self.ui_clients.discard(ws)
        return ws

    def handle_ui(self, m: dict):
        t = m.get("type")
        if t == "enabled":
            self.set_enabled(m["value"])
        elif t == "resume_delay":
            self.cfg.resume_delay = min(60.0, max(0.0, float(m["value"])))
            self.cfg.save()
        elif t == "forget_after_min":
            self.cfg.forget_after_min = min(1440.0, max(0.0, float(m["value"])))
            self.cfg.save()
        elif t == "rule":
            self.cfg.set_rule(m["id"], m.get("role"), m.get("auto_resume"))
        elif t == "forget_rule":
            self.cfg.forget_rule(m["id"])
        elif t == "autostart":
            cfgmod.set_autostart(bool(m["value"]))
        elif t == "open_extension_folder":
            os.startfile(os.path.join(cfgmod.ROOT, "extension"))

    async def h_ext_ws(self, request):
        origin = request.headers.get("Origin", "")
        if not origin.startswith(("chrome-extension://", "moz-extension://")):
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=25)
        await ws.prepare(request)
        inst = None
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    m = json.loads(msg.data)
                except ValueError:
                    continue
                if m.get("type") == "snapshot":
                    new = str(m.get("instance", ""))[:16] or "x"
                    if inst is None:
                        inst = new
                        self.note(f"Browser extension connected ({m.get('brand', 'browser')})")
                    self.exts[inst] = {
                        "ws": ws, "brand": str(m.get("brand", "chrome")),
                        "tabs": {t["id"]: t for t in m.get("tabs", []) if isinstance(t, dict) and "id" in t},
                    }
        finally:
            if inst and self.exts.get(inst, {}).get("ws") is ws:
                del self.exts[inst]
                self.note("Browser extension disconnected")
        return ws

    async def run(self):
        self.loop = asyncio.get_running_loop()
        self.audio.start()
        await self.media.start()
        app = web.Application()
        app.add_routes([web.get("/", self.h_index), web.get("/ping", self.h_ping),
                        web.get("/ws/ui", self.h_ui_ws), web.get("/ws/ext", self.h_ext_ws)])
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", PORT).start()
        self.note("AudioSeam started")
        ticker = asyncio.create_task(self.tick_loop())
        await self._stop.wait()
        ticker.cancel()
        await runner.cleanup()

    def stop(self):
        if self.loop:
            self.loop.call_soon_threadsafe(self._stop.set)


def open_settings():
    """Open the settings window (its own frameless native window)."""
    import sys
    if cfgmod.FROZEN:
        subprocess.Popen([sys.executable, "--window"], cwd=cfgmod.ROOT)
        return
    try:
        import importlib.util
        if importlib.util.find_spec("webview") is None:
            raise ImportError
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        subprocess.Popen([pyw if os.path.exists(pyw) else exe, "-m", "audioseam.window"], cwd=cfgmod.ROOT)
        return
    except Exception:
        pass
    # Fallback: a browser app window.
    for exe in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
        if os.path.exists(exe):
            try:
                subprocess.Popen([exe, f"--app={URL}", "--window-size=920,860"])
                return
            except OSError:
                pass
    webbrowser.open(URL)
