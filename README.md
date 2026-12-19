<p align="center"><img src="brand/audioseam-logo-512.png" width="112" alt="AudioSeam logo"></p>

<h1 align="center">AudioSeam</h1>

<p align="center"><b>One sound at a time, on Windows.</b></p>

<p align="center"><a href="https://github.com/keemfinity/AudioSeam/raw/main/media/audioseam-launch.mp4"><img src="media/audioseam-launch.webp" width="800" alt="AudioSeam launch video: Spotify, YouTube and VLC take turns, so only one plays at a time"></a></p>

<p align="center"><a href="https://github.com/keemfinity/AudioSeam/raw/main/media/audioseam-launch.mp4"><b>Watch with sound</b></a> · 38 seconds · 1080p60</p>

AudioSeam is a small, free app that lets only one thing play sound at a time. Start a YouTube video while
Spotify is playing and Spotify pauses itself; stop the video and Spotify picks up where it left off. It sits
in the system tray, ignores chat pings and system sounds, and everything stays on your computer.

- **Pauses the old sound when a new one starts:** Spotify playing → you start a YouTube video → Spotify pauses.
- **Brings it back when the new one stops:** the video ends → Spotify resumes from the same spot.
- **Remembers the order:** VLC interrupted by Spotify, then by YouTube, comes back as Spotify first, then VLC.
- **Per browser tab** with the optional extension, so two YouTube tabs take turns like two apps.

## Download

Get the latest version from [Releases](../../releases):

- **`AudioSeam-Setup-<version>.exe`:** installer. It installs for your user only (no admin prompt), adds a
  Start menu entry, and can start AudioSeam with Windows.
- **`AudioSeam-<version>-portable.zip`:** no install. Unzip and run `AudioSeam.exe`.

Windows 10 or 11, 64-bit. Python is not needed.

## Works with

- **Players:** Spotify, VLC, Windows Media Player, Media Player, Movies & TV, foobar2000, iTunes, Apple Music,
  AIMP, MusicBee, Winamp, TIDAL, Deezer, YouTube Music Desktop, MPC-HC, MPC-BE, mpv and PotPlayer.
- **Any other app** that shows up in the Windows media controls (the volume pop-up with play/pause).
- **Browsers:** Chrome, Edge, Brave, Opera, Vivaldi and Firefox, each counted as one source.
- **Separate tabs:** with the extension, each tab is its own source (YouTube, YouTube Music, X, SoundCloud,
  Netflix and others). This needs a Chromium browser, so it doesn't work in Firefox.

## Browser extension (per-tab control)

Without it, each browser counts as one source. With it, AudioSeam can tell YouTube Music from a YouTube video
in another tab and pause the right one.

1. Open `chrome://extensions` (Edge: `edge://extensions`, Brave: `brave://extensions`).
2. Turn on **Developer mode**.
3. **Load unpacked** → pick the `extension` folder (next to `AudioSeam.exe`, or in this repo).
4. Reload tabs that were already playing.

The extension only talks to AudioSeam on `127.0.0.1:38917`.

## Settings

Click the tray icon to open settings. Each app or site gets a role:

| Role | Meaning |
| --- | --- |
| Takes turns | Pauses for newer sound, pauses older sound when it starts, resumes afterwards (default for media apps) |
| Never pause | Others pause for it; it is never paused (good for calls) |
| Ignore | Invisible to AudioSeam (default for apps that aren't media players, e.g. chat pings, games) |

You can also set how long it waits before resuming (0.5 s by default) and after how long an app stops
waiting to be resumed. You can also turn it off, or start it with Windows. Settings are stored in
`%APPDATA%\AudioSeam\config.json`.

## Privacy

AudioSeam has no account, analytics or network service. It reads which programs are making sound and sends
them play or pause. It never records audio. Its local server listens only on `127.0.0.1`.

## Limits

- Windows only.
- An app can only be paused if it supports play/pause from outside (the Windows media controls), except
  VLC, which is handled directly.
- Early release (0.1): expect rough edges, and please open an issue when something doesn't pause or resume.

## Run from source

    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt
    .venv\Scripts\pythonw.exe AudioSeam.pyw

Tests: `.venv\Scripts\python.exe tests\test_engine.py`

### Build the installer

    powershell -ExecutionPolicy Bypass -File packaging\build.ps1

Needs PyInstaller (in the venv) and Inno Setup 6. It produces the app folder, the installer and the
portable zip in `dist\`.

### Code layout

| Path | Job |
| --- | --- |
| `audioseam/engine.py` | The rules: who pauses, who resumes, and in what order (pure logic, tested) |
| `audioseam/wasapi.py` | Which programs are sending sound to Windows (WASAPI) |
| `audioseam/smtc.py` | Windows media sessions: state, plus play/pause for Spotify, browsers and others |
| `audioseam/winctl.py` | Play/pause for VLC |
| `audioseam/app.py` | Glue, local web server, settings API |
| `audioseam/ui/index.html` | Settings window |
| `extension/` | Chromium extension (Manifest V3) |
| `packaging/` | PyInstaller spec, Inno Setup script, build script |
| `demo/` | Scripts that record and edit the demo video |
| `media/` | The launch video at the top of this page |

Built with Python 3.10, pycaw, winsdk, pywin32, aiohttp, pywebview and pystray.

### Re-record the demo

    .venv\Scripts\pip install numpy PyAudioWPatch
    cd demo
    ..\.venv\Scripts\python.exe make_media.py
    ..\.venv\Scripts\python.exe record.py
    ..\.venv\Scripts\python.exe edit.py

- **`make_media.py`** makes the music and video clips, so the take has no third-party media.
- **`record.py`** takes over the mouse, speakers and the left of the screen for a minute. It needs VLC,
  Edge and ffmpeg, and the layout assumes 125% display scaling.
- **`record_apps.py`** records with real apps instead (a track in VLC, the song queued in Spotify, and a
  YouTube video). The result contains other people's music and video.
- **`edit.py`** adds the captions, cards and narration (`demo\voice\narration`). The output goes to
  `demo\out`, which is not kept in the repo.

## License

[MIT](LICENSE). This does not cover the launch video: the music, video clips and app logos in it belong to their owners.
