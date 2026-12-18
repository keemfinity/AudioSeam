"""Windows media sessions (the thing the volume flyout / media keys talk to).

Gives exact play state, track titles and real pause/play for apps that support
it: Spotify, browsers, most modern players.
"""
from __future__ import annotations

import asyncio

from winsdk.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as Manager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
)


class MediaSessions:
    def __init__(self):
        self.mgr = None
        self.titles: dict[str, str] = {}
        self._sessions: dict[str, list] = {}

    async def start(self):
        self.mgr = await Manager.request_async()
        asyncio.create_task(self._title_loop())

    def poll(self) -> dict[str, dict]:
        """aumid -> {"playing": bool, "title": str}"""
        out: dict[str, dict] = {}
        sessions: dict[str, list] = {}
        if self.mgr is None:
            return out
        try:
            for s in self.mgr.get_sessions():
                aumid = s.source_app_user_model_id
                info = s.get_playback_info()
                playing = info is not None and info.playback_status == Status.PLAYING
                sessions.setdefault(aumid, []).append((s, playing))
                e = out.setdefault(aumid, {"playing": False, "title": self.titles.get(aumid, "")})
                e["playing"] = e["playing"] or playing
        except OSError:
            pass
        self._sessions = sessions
        return out

    async def _title_loop(self):
        while True:
            titles = {}
            for aumid, items in list(self._sessions.items()):
                # prefer the playing session's title
                items = sorted(items, key=lambda it: not it[1])
                try:
                    props = await items[0][0].try_get_media_properties_async()
                    t = props.title or ""
                    if props.artist:
                        t = f"{t} — {props.artist}" if t else props.artist
                    titles[aumid] = t
                except Exception:
                    titles[aumid] = self.titles.get(aumid, "")
            self.titles = titles
            await asyncio.sleep(1.5)

    async def command(self, aumid: str, action: str):
        for s, playing in self._sessions.get(aumid, []):
            try:
                if action == "pause" and playing:
                    await s.try_pause_async()
                elif action == "resume" and not playing:
                    await s.try_play_async()
                    return   # only ever start one session
            except Exception:
                pass
