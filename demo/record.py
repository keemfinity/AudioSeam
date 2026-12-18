"""Records the AudioSeam demo: lays out the windows, drives the mouse through
the scenario, and captures the screen (ffmpeg) and system audio (WASAPI loopback).

    .venv\\Scripts\\python.exe demo\\record.py          # real take -> demo\\out\\take.mp4/.wav/.json
    .venv\\Scripts\\python.exe demo\\record.py --dry    # layout only -> demo\\out\\_layout.png

It takes over the left part of the screen, the mouse and the speakers for about
a minute. A separate AudioSeam with empty settings is used for the take; the
normal one is stopped first and started again afterwards.
"""
import asyncio
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import wave

ctypes.windll.shcore.SetProcessDpiAwareness(2)

import aiohttp
import win32api
import win32con
import win32gui
import win32process
from aiohttp import web

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "out")
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
PYW = os.path.join(ROOT, ".venv", "Scripts", "pythonw.exe")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
VLC = r"C:\Program Files\VideoLAN\VLC\vlc.exe"
PROFILE = os.path.join(OUT, "edge-profile")
APPDATA = os.path.join(OUT, "appdata")
PORT = 38955
SEAM = "http://127.0.0.1:38917"
DRY = "--dry" in sys.argv

SCALE = 1.25                       # Windows display scaling on this screen
REGION = (0, 0, 2304, 1296)        # x, y, w, h in real pixels (16:9)


def px(*v):
    return [round(n * SCALE) for n in v]


LAYOUT = {                          # in scaled units, like CSS pixels
    "vlc": px(24, 24, 520, 420),
    "music": px(24, 464, 520, 420),
    "video": px(564, 24, 575, 860),
    "seam": px(1159, 24, 660, 860),
}
PARK = px(1080, 600)                 # where the mouse rests at the start

now = time.perf_counter
geom = {}
states = []
events = []
procs = []


# ---------- windows ----------

def top_windows():
    found = []
    win32gui.EnumWindows(lambda h, _: found.append(h) or True, None)
    return [h for h in found if win32gui.IsWindowVisible(h)]


async def find(pred, timeout=20):
    end = now() + timeout
    while now() < end:
        for h in top_windows():
            try:
                if pred(h, win32gui.GetWindowText(h), win32gui.GetClassName(h)):
                    return h
            except Exception:
                pass
        await asyncio.sleep(0.2)
    raise RuntimeError("window not found")


def frame_bounds(hwnd):
    r = ctypes.wintypes.RECT()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r))
    return r.left, r.top, r.right, r.bottom


async def place(hwnd, x, y, w, h):
    """Put the visible edges of a window exactly on the given rectangle, above everything."""
    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    flags = win32con.SWP_SHOWWINDOW | win32con.SWP_NOACTIVATE
    win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, x, y, w, h, flags)
    await asyncio.sleep(0.15)
    wl, wt, wr, wb = win32gui.GetWindowRect(hwnd)
    fl, ft, fr, fb = frame_bounds(hwnd)
    win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, x - (fl - wl), y - (ft - wt),
                          w + (fl - wl) + (wr - fr), h + (ft - wt) + (wb - fb), flags)


def viewport(hwnd):
    """Screen rectangle of the web page inside a browser window."""
    best = None

    def cb(h, _):
        nonlocal best
        if win32gui.GetClassName(h) == "Chrome_RenderWidgetHostHWND" and win32gui.IsWindowVisible(h):
            r = win32gui.GetWindowRect(h)
            if best is None or (r[2] - r[0]) * (r[3] - r[1]) > (best[2] - best[0]) * (best[3] - best[1]):
                best = r
        return True
    win32gui.EnumChildWindows(hwnd, cb, None)
    return best


# ---------- mouse ----------

async def glide(x, y, dur=0.9):
    x0, y0 = win32api.GetCursorPos()
    t0 = now()
    while True:
        k = min(1, (now() - t0) / dur)
        e = k * k * (3 - 2 * k)
        win32api.SetCursorPos((round(x0 + (x - x0) * e), round(y0 + (y - y0) * e)))
        if k >= 1:
            return
        await asyncio.sleep(1 / 120)


def click():
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
    time.sleep(0.06)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)


# ---------- audio ----------

class Loopback:
    """Records what the speakers play. Windows sends nothing while the speakers
    are silent, so each chunk is timestamped and the gaps are filled in on stop."""

    def __init__(self, path):
        import pyaudiowpatch as pa
        self.pa_mod = pa
        self.pa = pa.PyAudio()
        self.path = path
        self.chunks = []
        dev = self.pa.get_default_wasapi_loopback()
        self.rate = int(dev["defaultSampleRate"])
        self.ch = dev["maxInputChannels"]
        self.inp = self.pa.open(format=pa.paInt16, channels=self.ch, rate=self.rate, input=True,
                                input_device_index=dev["index"], frames_per_buffer=1024,
                                stream_callback=self._cb)

    def _cb(self, data, n, t, status):
        self.chunks.append((now(), data))
        return None, self.pa_mod.paContinue

    def stop(self):
        """Writes the wav and returns the time of its first sample."""
        self.inp.stop_stream()
        self.inp.close(); self.pa.terminate()
        width = 2 * self.ch
        t_first, first = self.chunks[0]
        start = t_first - len(first) / width / self.rate
        buf = bytearray()
        for t, data in self.chunks:
            want = round((t - start) * self.rate) - len(data) // width
            have = len(buf) // width
            if want - have > 4096:                     # a real gap: keep the timeline honest
                buf += b"\0" * ((want - have) * width)
            buf += data
        with wave.open(self.path, "wb") as w:
            w.setnchannels(self.ch); w.setsampwidth(2); w.setframerate(self.rate)
            w.writeframes(bytes(buf))
        return start


# ---------- screen ----------

class Screen:
    def __init__(self, path):
        x, y, w, h = REGION
        self.samples = []
        self.p = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-progress", "pipe:1", "-stats_period", "0.1",
             "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1", "-offset_x", str(x), "-offset_y", str(y),
             "-video_size", f"{w}x{h}", "-i", "desktop", "-r", "30",
             "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "constqp", "-qp", "16", "-g", "30", path],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            if line.startswith("out_time_us="):
                try:
                    self.samples.append((now(), int(line.split("=")[1]) / 1e6))
                except ValueError:
                    pass

    def t0(self):
        """Clock time of the first frame."""
        return min(w - t for w, t in self.samples if t > 0)

    def stop(self):
        self.p.stdin.write("q"); self.p.stdin.flush()
        self.p.wait(timeout=20)
        err = self.p.stderr.read()
        if err.strip():
            print("ffmpeg:", err.strip()[:600])


# ---------- processes ----------

def ps(cmd):
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True).stdout


def kill_matching(pattern):
    ps("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '" + pattern + "' -and "
       "$_.ProcessId -ne " + str(os.getpid()) + " -and $_.Name -in 'python.exe','pythonw.exe','msedge.exe' } | "
       "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")


def stop_normal_audioseam():
    kill_matching("*AudioSeam.pyw*")
    kill_matching("*audioseam.window*")
    kill_matching("*-m audioseam*")
    ps("Stop-Process -Name AudioSeam -Force -ErrorAction SilentlyContinue")
    time.sleep(1.0)


def start_normal_audioseam():
    subprocess.Popen([PYW, os.path.join(ROOT, "AudioSeam.pyw"), "--background"], cwd=ROOT,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


BACKDROP = """
import ctypes, tkinter as tk
ctypes.windll.shcore.SetProcessDpiAwareness(2)
r = tk.Tk(); r.overrideredirect(True); r.configure(bg="#0e0e10")
r.geometry("%dx%d+%d+%d"); r.attributes("-topmost", True); r.title("AudioSeamDemoBackdrop"); r.mainloop()
"""


# ---------- demo web server ----------

async def h_geom(req):
    d = json.loads(await req.text())
    geom[d["id"]] = d
    return web.Response(text="ok")


async def start_server():
    app = web.Application()
    pages = os.path.join(HERE, "pages")
    nocache = {"Cache-Control": "no-store"}
    app.add_routes([
        web.get("/music", lambda r: web.FileResponse(os.path.join(pages, "music.html"), headers=nocache)),
        web.get("/video", lambda r: web.FileResponse(os.path.join(pages, "video.html"), headers=nocache)),
        web.get("/common.js", lambda r: web.FileResponse(os.path.join(pages, "common.js"), headers=nocache)),
        web.post("/geom", h_geom),
        web.static("/media", os.path.join(HERE, "media")),
    ])
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", PORT).start()
    return runner


def button(name, hwnd):
    g = geom[name]
    l, t, _, _ = viewport(hwnd)
    return round(l + g["x"] * g["dpr"]), round(t + g["y"] * g["dpr"])


def summary(st):
    return [(s["label"], s["status"]) for s in st.get("sources", [])]


async def main():
    os.makedirs(OUT, exist_ok=True)
    for d in (PROFILE, APPDATA):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(APPDATA)
    env = dict(os.environ, APPDATA=APPDATA)
    runner = await start_server()
    state = {}
    screen = audio = None
    try:
        stop_normal_audioseam()
        procs.append(subprocess.Popen([PYW, os.path.join(HERE, "seam_demo.py"), "--no-tray", "--background"], cwd=ROOT, env=env))
        procs.append(subprocess.Popen([PY, "-c", BACKDROP % (REGION[2], REGION[3], REGION[0], REGION[1])]))

        async with aiohttp.ClientSession() as sess:
            for _ in range(40):
                try:
                    async with sess.get(SEAM + "/ping") as r:
                        if r.status == 200:
                            break
                except aiohttp.ClientError:
                    await asyncio.sleep(0.25)
            ws = await sess.ws_connect(SEAM + "/ws/ui", origin=SEAM)

            async def reader():
                nonlocal state
                last = None
                async for m in ws:
                    state = json.loads(m.data)
                    s = summary(state)
                    if s != last:
                        last = s
                        states.append((now(), s))
            asyncio.create_task(reader())
            await asyncio.sleep(1.0)
            others = [s for s in summary(state)]
            if others:
                raise RuntimeError(f"something is already playing on this PC: {others}. Stop it and run again.")

            procs.append(subprocess.Popen([PYW, os.path.join(HERE, "window_demo.py")], cwd=ROOT, env=env))
            edge = [EDGE, f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
                    "--disable-sync", "--hide-crash-restore-bubble", f"--load-extension={os.path.join(ROOT, 'extension')}",
                    "--disable-features=DisableLoadExtensionCommandLineSwitch,msEdgeSidebarV2,msUndersideButton",
                    "--window-size=700,600", "--window-position=40,40"]
            subprocess.Popen(edge + [f"http://video.localhost:{PORT}/video"])
            h_video = await find(lambda h, t, c: c == "Chrome_WidgetWin_1" and "Demo Video" in t, 30)
            subprocess.Popen(edge + ["--new-window", f"http://music.localhost:{PORT}/music"])
            h_music = await find(lambda h, t, c: c == "Chrome_WidgetWin_1" and "Demo Music" in t, 30)
            h_seam = await find(lambda h, t, c: t == "AudioSeam" and c.startswith("WindowsForms"), 30)
            h_back = await find(lambda h, t, c: t == "AudioSeamDemoBackdrop", 10)

            vlc = subprocess.Popen([VLC, "--no-qt-privacy-ask", "--no-video-title-show", "--loop", "--no-one-instance",
                                    "--no-qt-video-autoresize", "--no-qt-updates-notif", "--no-osd",
                                    os.path.join(HERE, "media", "Night Drive.mp4")])
            procs.append(vlc)

            def is_vlc(h, t, c):
                return c == "Qt5QWindowIcon" and "VLC" in t and win32process.GetWindowThreadProcessId(h)[1] == vlc.pid
            h_vlc = await find(is_vlc, 20)

            win32gui.SetWindowPos(h_back, win32con.HWND_TOP, *REGION, win32con.SWP_NOACTIVATE)
            for _ in range(2):          # twice: browsers sometimes settle their size late
                await place(h_vlc, *LAYOUT["vlc"]); await place(h_music, *LAYOUT["music"])
                await place(h_video, *LAYOUT["video"]); await place(h_seam, *LAYOUT["seam"])
                await asyncio.sleep(1.0)
            # Edge shows a "developer mode extensions" bubble on a fresh profile: close it with Escape.
            try:
                win32gui.SetForegroundWindow(h_video)
            except Exception:
                pass
            await asyncio.sleep(0.4)
            win32api.keybd_event(win32con.VK_ESCAPE, 0, 0, 0)
            win32api.keybd_event(win32con.VK_ESCAPE, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.SetCursorPos(tuple(PARK))

            for _ in range(60):         # wait for the extension, the pages and VLC to be seen
                if state.get("extensions") and {"music", "video"} <= set(geom) and summary(state) == [("VLC", "playing")]:
                    break
                await asyncio.sleep(0.5)
            else:
                raise RuntimeError(f"not ready: ext={state.get('extensions')} geom={list(geom)} sources={summary(state)}")
            # Pin everything above the rest of the desktop: backdrop first, demo windows over it.
            flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE
            pinned = [h_back, h_vlc, h_music, h_video, h_seam]
            for _ in range(10):
                for h in pinned:
                    win32gui.SetWindowPos(h, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags)
                await asyncio.sleep(0.3)
                if all(win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST for h in pinned):
                    break
            else:
                raise RuntimeError("could not keep the demo windows on top: " + str(
                    [bool(win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST) for h in pinned]))
            await asyncio.sleep(2.0)
            V, M = button("video", h_video), button("music", h_music)
            print("ready. video button", V, "music button", M)

            if DRY:
                for n, h in (("vlc", h_vlc), ("music", h_music), ("video", h_video), ("seam", h_seam), ("back", h_back)):
                    print(n, hex(h), win32gui.GetWindowRect(h), win32gui.IsWindowVisible(h), win32gui.IsIconic(h),
                          hex(win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE)))
                for h in top_windows():
                    if win32gui.GetWindowText(h) == "AudioSeam":
                        print("  AudioSeam-titled:", hex(h), win32gui.GetClassName(h), win32gui.GetWindowRect(h))
                x, y, w, h = REGION
                g = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1",
                                      "-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{h}", "-i", "desktop",
                                      "-t", "4", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "constqp", "-qp", "16",
                                      os.path.join(OUT, "_gdi.mp4")])
                await asyncio.sleep(1.2)
                await glide(*M, dur=1.2)
                await glide(*V, dur=1.2)
                g.wait()
                return

            audio = Loopback(os.path.join(OUT, "take.wav"))
            screen = Screen(os.path.join(OUT, "take.mp4"))
            while len(screen.samples) < 8:
                await asyncio.sleep(0.1)
                if screen.p.poll() is not None:
                    raise RuntimeError("ffmpeg stopped: " + screen.p.stderr.read())
            t0 = screen.t0()

            async def at(t):
                await asyncio.sleep(max(0, t0 + t - now()))

            async def press(name, pos, t, move=1.0):
                await at(t - move)
                await glide(*pos, dur=move * 0.85)
                await at(t)
                click()
                events.append((name, now()))

            await press("video_play", V, 4.5)
            await press("video_stop", V, 14.2, move=0.2)
            await press("music_play", M, 20.0)
            await press("video_play_2", V, 26.0)
            await press("video_stop_2", V, 37.2, move=0.2)
            await press("music_stop", M, 43.5)
            await at(49.5)
            moved = win32api.GetCursorPos() != tuple(M)
            covered = not all(win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST for h in pinned)

            screen.stop()
            a0 = audio.stop()
            t0 = screen.t0()
            if moved:
                print("WARNING: the mouse was moved by hand during the take")
            take = {"video_t0": 0.0, "mouse_moved": moved, "lost_topmost": covered, "audio_offset": a0 - t0,
                    "events": [(n, round(t - t0, 3)) for n, t in events],
                    "states": [(round(t - t0, 3), s) for t, s in states if t >= t0 - 5],
                    "log": [l["text"] for l in state.get("log", [])]}
            with open(os.path.join(OUT, "take.json"), "w", encoding="utf-8") as f:
                json.dump(take, f, indent=1)
            print(json.dumps(take, indent=1))
            await ws.close()
    finally:
        if screen and screen.p.poll() is None:
            screen.p.kill()
        kill_matching("*edge-profile*")
        for p in procs:
            try:
                p.kill()
            except Exception:
                pass
        kill_matching("*audioseam.window*")
        kill_matching("*seam_demo*")
        kill_matching("*window_demo*")
        await runner.cleanup()
        time.sleep(1.5)
        shutil.rmtree(PROFILE, ignore_errors=True)
        start_normal_audioseam()


if __name__ == "__main__":
    import ctypes.wintypes  # noqa: F401
    asyncio.run(main())
