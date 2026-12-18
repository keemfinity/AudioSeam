"""What we know about apps and sites."""
from __future__ import annotations

from urllib.parse import urlparse

# exe (lowercase) -> friendly name. These take turns by default.
MEDIA_APPS = {
    "spotify.exe": "Spotify",
    "vlc.exe": "VLC",
    "chrome.exe": "Chrome",
    "msedge.exe": "Edge",
    "brave.exe": "Brave",
    "firefox.exe": "Firefox",
    "opera.exe": "Opera",
    "vivaldi.exe": "Vivaldi",
    "mpc-hc64.exe": "MPC-HC",
    "mpc-hc.exe": "MPC-HC",
    "mpc-be64.exe": "MPC-BE",
    "mpv.exe": "mpv",
    "potplayermini64.exe": "PotPlayer",
    "wmplayer.exe": "Windows Media Player",
    "microsoft.media.player.exe": "Media Player",
    "video.ui.exe": "Movies & TV",
    "foobar2000.exe": "foobar2000",
    "itunes.exe": "iTunes",
    "applemusic.exe": "Apple Music",
    "aimp.exe": "AIMP",
    "musicbee.exe": "MusicBee",
    "winamp.exe": "Winamp",
    "tidal.exe": "TIDAL",
    "deezer.exe": "Deezer",
    "youtube music.exe": "YouTube Music Desktop",
}

BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}

# Extension brand -> exe it replaces while connected.
BRAND_EXE = {"chrome": "chrome.exe", "edge": "msedge.exe", "brave": "brave.exe",
             "opera": "opera.exe", "vivaldi": "vivaldi.exe", "firefox": "firefox.exe"}

# Players that stop their audio stream the instant they pause. For these a
# long silent scene still counts as "playing", so we tolerate much more silence.
STREAM_STOPS_ON_PAUSE = {"vlc.exe", "mpc-hc64.exe", "mpc-hc.exe", "mpc-be64.exe",
                         "mpv.exe", "potplayermini64.exe"}

# Players with no Windows media-session support that accept WM_APPCOMMAND play/pause.
APPCOMMAND_TOGGLE = {"vlc.exe"}

SITES = [
    ("music.youtube.com", "YouTube Music"),
    ("youtube.com", "YouTube"),
    ("youtu.be", "YouTube"),
    ("youtube-nocookie.com", "YouTube"),
    ("x.com", "X"),
    ("twitter.com", "X"),
    ("open.spotify.com", "Spotify Web"),
    ("music.apple.com", "Apple Music Web"),
    ("soundcloud.com", "SoundCloud"),
    ("netflix.com", "Netflix"),
    ("primevideo.com", "Prime Video"),
    ("twitch.tv", "Twitch"),
    ("tiktok.com", "TikTok"),
    ("instagram.com", "Instagram"),
    ("facebook.com", "Facebook"),
    ("reddit.com", "Reddit"),
    ("vimeo.com", "Vimeo"),
    ("disneyplus.com", "Disney+"),
    ("audiomack.com", "Audiomack"),
    ("boomplay.com", "Boomplay"),
]

# Rules shown in settings before the app/site has ever been seen.
SEED_RULES = [
    ("app:spotify.exe", "Spotify"),
    ("app:vlc.exe", "VLC"),
    ("site:YouTube Music", "YouTube Music"),
    ("site:YouTube", "YouTube"),
    ("site:X", "X"),
]


def site_label(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        host = ""
    if not host:
        return "Browser tab"
    for domain, label in SITES:
        if host == domain or host.endswith("." + domain):
            return label
    return host[4:] if host.startswith("www.") else host


def aumid_to_exe(aumid: str) -> str | None:
    """Map a Windows media-session app id to the exe that makes the sound."""
    a = aumid.lower()
    if "spotify" in a:
        return "spotify.exe"
    if a.startswith("chrome"):
        return "chrome.exe"
    if a.startswith("msedge"):
        return "msedge.exe"
    if a.startswith("brave"):
        return "brave.exe"
    if "firefox" in a or a == "308046b0af4a39cb":
        return "firefox.exe"
    if a.endswith(".exe"):
        return a.rsplit("\\", 1)[-1]
    return None


def aumid_label(aumid: str) -> str:
    name = aumid.split("!")[0].split("_")[0].split(".")[-1]
    return name or aumid


def app_label(exe: str) -> str:
    if exe in MEDIA_APPS:
        return MEDIA_APPS[exe]
    stem = exe[:-4] if exe.endswith(".exe") else exe
    return stem[:1].upper() + stem[1:]
