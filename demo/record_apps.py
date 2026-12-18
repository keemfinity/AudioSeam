"""Records the demo with real apps: a local track in VLC, the song queued in the
Spotify app, and a YouTube video in Edge.

    cd demo
    ..\.venv\Scripts\python.exe record_apps.py "C:\path\track.mp3" https://www.youtube.com/watch?v=...
    add --dry to lay everything out and save demo\out\_layout.png without recording
    set SEAM_DEBUG=1 to print what the YouTube page is doing while it gets ready

Same rules as record.py (takes over the mouse, speakers and the left of the
screen; uses a separate AudioSeam with empty settings). Before running it, play
the song you want in the Spotify app and pause it: the take starts and stops
whatever Spotify has queued through the Windows media controls (the pointer only
moves to Spotify's play button). The result contains other people's music and
video, so check where you are allowed to post it.
"""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time

import record as R
from record import (EDGE, HERE, OUT, PROFILE, APPDATA, PY, PYW, ROOT, SEAM, VLC, Loopback, Screen, click, find, glide,
                    kill_matching, now, place, px, start_normal_audioseam, stop_normal_audioseam, summary, viewport)

import aiohttp
import numpy as np
import psutil
import win32api
import win32con
import win32gui
import win32process
from PIL import ImageGrab

args = [a for a in sys.argv[1:] if not a.startswith("--")]
TRACK, YOUTUBE = args[:2]
DRY = "--dry" in sys.argv
CDP = 9333
YT_START = 62                           # seconds into the video where the take begins
VLC_START = 20

R.REGION = (0, 0, 2560, 1440)           # 2048 x 1152 in scaled units
LAYOUT = {
    "vlc": px(24, 24, 800, 306),
    "spotify": px(24, 350, 800, 620),
    "video": px(844, 24, 520, 946),
    "seam": px(1384, 24, 640, 946),
}
PARK = px(1374, 500)
states, events, procs = [], [], []


async def page(sess):
    async with sess.get(f"http://127.0.0.1:{CDP}/json") as r:
        for t in await r.json(content_type=None):
            if t.get("type") == "page" and ("youtube.com" in t.get("url", "") or "consent." in t.get("url", "")):
                return t
    return None


async def js(sess, expr):
    t = await page(sess)
    if not t:
        return None
    async with sess.ws_connect(t["webSocketDebuggerUrl"], max_msg_size=0) as ws:
        await ws.send_json({"id": 1, "method": "Runtime.evaluate",
                            "params": {"expression": expr, "returnByValue": True, "userGesture": True, "awaitPromise": True}})
        async for m in ws:
            d = json.loads(m.data)
            if d.get("id") == 1:
                return d.get("result", {}).get("result", {}).get("value")


STATUS = """(() => { const v = document.querySelector('video'); const p = document.querySelector('.html5-video-player');
  if (!v || !p) return {ready: false, host: location.host};
  const r = v.getBoundingClientRect();
  return {ready: true, ad: p.classList.contains('ad-showing'), t: v.currentTime, paused: v.paused, state: v.readyState,
          meta: !!(document.querySelector('ytd-watch-metadata h1') || {innerText: ''}).innerText.trim(),
          x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, dpr: devicePixelRatio}; })()"""


# The cookie dialog on a fresh profile: decline.
CONSENT = """(() => { const b = [...document.querySelectorAll('ytd-consent-bump-v2-lightbox button, tp-yt-paper-dialog button')]
  .find(b => b.offsetParent !== null && /reject/i.test((b.innerText || '') + (b.getAttribute('aria-label') || ''))); if (b) b.click(); return !!b; })()"""


async def prepare_youtube(sess):
    """Gets past consent and adverts, then leaves the video paused at YT_START."""
    end = now() + 150
    started = False
    waited = 0
    while now() < end:
        s = await js(sess, STATUS)
        if os.environ.get("SEAM_DEBUG"):
            print("  yt", s, (await page(sess) or {}).get("url"), flush=True)
        if not s or not s.get("ready"):
            if s and "consent" in s.get("host", ""):
                await js(sess, "[...document.querySelectorAll('button')].find(b => b.offsetParent !== null && /reject/i.test(b.innerText + b.ariaLabel))?.click()")
            waited += 1
            if waited % 20 == 0:        # a page that never built its player: say what it shows, then reload
                print("  page:", await js(sess, "document.title + ' | ' + (document.body ? document.body.innerText.slice(0, 300) : '')"), flush=True)
                await js(sess, "location.reload()")
            await asyncio.sleep(1)
            continue
        if await js(sess, CONSENT):
            await asyncio.sleep(2)
            continue
        if s["ad"]:
            await js(sess, "document.querySelector('.ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern')?.click()")
            await js(sess, "document.querySelector('video').play().catch(() => 0)")
        elif s["paused"] and not started:
            await js(sess, "document.querySelector('video').play().catch(() => 0)")
        elif not s["paused"] and s["t"] > 1.5:
            started = True
            # Play on from YT_START with the sound off until that part has loaded, then rewind to it.
            await js(sess, f"(() => {{ const v = document.querySelector('video'); v.muted = true; v.currentTime = {YT_START}; }})()")
            for _ in range(60):
                await asyncio.sleep(0.5)
                s = await js(sess, STATUS)
                if s and s.get("ready") and not s["ad"] and s["t"] > YT_START + 6 and s["meta"]:
                    break
                if os.environ.get("SEAM_DEBUG"):
                    print("  preload", s, flush=True)
                if await js(sess, CONSENT) or (s and s.get("ready") and s["paused"]):   # YouTube pauses for its cookie dialog
                    await asyncio.sleep(1.0)
                    await js(sess, "(() => { const v = document.querySelector('video'); v.muted = true; v.play().catch(() => 0); })()")
            else:
                await js(sess, "document.querySelector('video')?.pause()")
                raise RuntimeError(f"YouTube is loading too slowly to record: {s}")
            await js(sess, f"(() => {{ const v = document.querySelector('video'); v.pause(); v.currentTime = {YT_START}; v.muted = false; }})()")
            await asyncio.sleep(2.0)
            s = await js(sess, STATUS)
            if s and s["ready"] and not s["ad"] and s["paused"] and s["state"] >= 3:
                return s
            started = False
        await asyncio.sleep(0.7)
    x, y, w, h = R.REGION
    ImageGrab.grab((x, y, x + w, y + h), all_screens=True).save(os.path.join(OUT, "_layout.png"))
    raise RuntimeError("YouTube video did not become ready (advert or consent page in the way?)")


def spotify_window():
    for h in R.top_windows():
        try:
            pid = win32process.GetWindowThreadProcessId(h)[1]
            if (psutil.Process(pid).name().lower() == "spotify.exe" and win32gui.GetWindowText(h)
                    and win32gui.GetClassName(h).startswith("Chrome_WidgetWin")):
                return h
        except Exception:
            pass
    return None


async def spotify_media(action):
    """Play or pause Spotify through the Windows media controls, like a media key."""
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    for s in (await Manager.request_async()).get_sessions():
        if "spotify" in s.source_app_user_model_id.lower():
            return await (s.try_play_async() if action == "play" else s.try_pause_async())
    raise RuntimeError("Spotify has nothing queued: play a song in it, pause it, and run again")


def play_button(hwnd):
    """Centre of the round white play button in Spotify's bottom bar."""
    l, t, r, b = R.frame_bounds(hwnd)
    cx = (l + r) // 2
    box = (cx - 90, b - 130, cx + 90, b - 30)
    im = np.asarray(ImageGrab.grab(box, all_screens=True).convert("RGB")).astype(int)
    ys, xs = np.nonzero(im.min(axis=2) > 235)
    if len(xs) < 300:
        raise RuntimeError("could not see Spotify's play button")
    return round(box[0] + xs.mean()), round(box[1] + ys.mean()), len(xs)


async def main():
    os.makedirs(OUT, exist_ok=True)
    for d in (PROFILE, APPDATA):
        shutil.rmtree(d, ignore_errors=True)
    os.makedirs(APPDATA)
    env = dict(os.environ, APPDATA=APPDATA)
    state = {}
    screen = audio = None
    h_sp = sp_place = None
    try:
        stop_normal_audioseam()
        procs.append(subprocess.Popen([PYW, os.path.join(HERE, "seam_demo.py"), "--no-tray", "--background"], cwd=ROOT, env=env))
        procs.append(subprocess.Popen([PY, "-c", R.BACKDROP % (R.REGION[2], R.REGION[3], R.REGION[0], R.REGION[1])]))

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
            await asyncio.sleep(1.5)
            if summary(state):
                raise RuntimeError(f"something is already playing on this PC: {summary(state)}. Stop it and run again.")

            procs.append(subprocess.Popen([PYW, os.path.join(HERE, "window_demo.py")], cwd=ROOT, env=env))
            subprocess.Popen([EDGE, f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
                              "--disable-sync", "--hide-crash-restore-bubble",
                              f"--load-extension={os.path.join(ROOT, 'extension')}",
                              "--disable-features=DisableLoadExtensionCommandLineSwitch,msEdgeSidebarV2,msUndersideButton",
                              f"--remote-debugging-port={CDP}", "--remote-allow-origins=*",
                              "--window-size=700,600", "--window-position=40,40", YOUTUBE])
            def is_demo_edge(h, t, c):
                if c != "Chrome_WidgetWin_1" or "Edge" not in t:
                    return False
                return any(PROFILE in a for a in psutil.Process(win32process.GetWindowThreadProcessId(h)[1]).cmdline())
            h_video = await find(is_demo_edge, 40)
            h_seam = await find(lambda h, t, c: t == "AudioSeam" and c.startswith("WindowsForms"), 30)
            h_back = await find(lambda h, t, c: t == "AudioSeamDemoBackdrop", 10)

            h_sp = spotify_window()
            if not h_sp:
                raise RuntimeError("Spotify window not found: open Spotify first")
            sp_place = win32gui.GetWindowPlacement(h_sp)

            win32gui.SetWindowPos(h_back, win32con.HWND_TOP, *R.REGION, win32con.SWP_NOACTIVATE)
            for _ in range(2):
                await place(h_sp, *LAYOUT["spotify"]); await place(h_video, *LAYOUT["video"])
                await place(h_seam, *LAYOUT["seam"])
                await asyncio.sleep(1.0)
            try:
                win32gui.SetForegroundWindow(h_video)
            except Exception:
                pass
            await asyncio.sleep(0.4)
            win32api.keybd_event(win32con.VK_ESCAPE, 0, 0, 0)
            win32api.keybd_event(win32con.VK_ESCAPE, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.SetCursorPos(tuple(PARK))

            yt = await prepare_youtube(sess)
            print("youtube ready", yt)

            vlc = subprocess.Popen([VLC, "--no-qt-privacy-ask", "--no-video-title-show", "--loop", "--no-one-instance",
                                    "--no-qt-video-autoresize", "--no-qt-updates-notif", "--no-osd",
                                    "--audio-visual=visual", "--effect-list=spectrum", f"--start-time={VLC_START}", os.path.normpath(TRACK)])
            procs.append(vlc)
            h_vlc = await find(lambda h, t, c: c == "Qt5QWindowIcon" and "VLC" in t
                               and win32process.GetWindowThreadProcessId(h)[1] == vlc.pid, 20)
            for _ in range(2):
                await place(h_vlc, *LAYOUT["vlc"])
                await asyncio.sleep(0.6)

            for _ in range(60):
                if state.get("extensions") and summary(state) == [("VLC", "playing")]:
                    break
                await asyncio.sleep(0.5)
            else:
                raise RuntimeError(f"not ready: ext={state.get('extensions')} sources={summary(state)}")
            flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE
            pinned = [h_back, h_vlc, h_sp, h_video, h_seam]
            for _ in range(10):
                for h in pinned:
                    win32gui.SetWindowPos(h, win32con.HWND_TOPMOST, 0, 0, 0, 0, flags)
                await asyncio.sleep(0.3)
                if all(win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST for h in pinned):
                    break
            else:
                raise RuntimeError("could not keep the demo windows on top")
            await asyncio.sleep(2.5)

            yt = await js(sess, STATUS)
            if not yt or yt["ad"] or not yt["paused"]:
                raise RuntimeError(f"YouTube is not paused on the video: {yt}")
            vl, vt, _, _ = viewport(h_video)
            V = (round(vl + yt["x"] * yt["dpr"]), round(vt + yt["y"] * yt["dpr"]))
            BELOW = (V[0] + 40, round(V[1] + yt["w"] * yt["dpr"] * 0.5))
            *M, n = play_button(h_sp)
            M = tuple(M)
            print("ready. youtube", V, "spotify button", M, "white pixels", n)

            if DRY:
                x, y, w, h = R.REGION
                ImageGrab.grab((x, y, x + w, y + h), all_screens=True).save(os.path.join(OUT, "_layout.png"))
                await glide(*M, dur=1.0)
                ImageGrab.grab((x, y, x + w, y + h), all_screens=True).save(os.path.join(OUT, "_layout_m.png"))
                await glide(*V, dur=1.0)
                for n_, h_ in (("vlc", h_vlc), ("spotify", h_sp), ("video", h_video), ("seam", h_seam)):
                    print(n_, win32gui.GetWindowText(h_)[:60], R.frame_bounds(h_))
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

            async def press(name, pos, t, move=1.0, media=None):
                await at(t - move)
                await glide(*pos, dur=move * 0.85)
                await at(t)
                if media:
                    await spotify_media(media)
                else:
                    click()
                events.append((name, now()))

            await press("video_play", V, 4.5)
            await glide(*BELOW, dur=0.6)
            await press("video_stop", V, 14.2, move=0.7)
            await press("music_play", M, 20.0, media="play")
            await press("video_play_2", V, 26.0)
            await glide(*BELOW, dur=0.6)
            await press("video_stop_2", V, 37.2, move=0.7)
            await press("music_stop", M, 43.5, media="pause")
            await at(49.5)
            moved = win32api.GetCursorPos() != M
            covered = not all(win32gui.GetWindowLong(h, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST for h in pinned)
            end_yt = await js(sess, STATUS)

            screen.stop()
            a0 = audio.stop()
            t0 = screen.t0()
            take = {"video_t0": 0.0, "mouse_moved": moved, "lost_topmost": covered, "audio_offset": a0 - t0,
                    "youtube_end": end_yt,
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
        if h_sp:
            try:
                if any(l == "Spotify" and s == "playing" for l, s in summary(state)):
                    win32gui.SendMessage(h_sp, win32con.WM_APPCOMMAND, 0, 47 << 16)      # media pause
                win32gui.SetWindowPos(h_sp, win32con.HWND_NOTOPMOST, 0, 0, 0, 0,
                                      win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)
                if sp_place:
                    win32gui.SetWindowPlacement(h_sp, sp_place)
            except Exception as e:
                print("could not put Spotify back:", e)
        kill_matching("*edge-profile*")
        for p in procs:
            try:
                p.kill()
            except Exception:
                pass
        kill_matching("*audioseam.window*")
        kill_matching("*seam_demo*")
        kill_matching("*window_demo*")
        time.sleep(1.5)
        shutil.rmtree(PROFILE, ignore_errors=True)
        start_normal_audioseam()


if __name__ == "__main__":
    import ctypes.wintypes  # noqa: F401
    asyncio.run(main())
