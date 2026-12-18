"""Watches which programs are actually sending sound to Windows.

Runs in its own thread (COM) and publishes a snapshot:
    {exe: {"playing": bool, "pids": set[int]}}
"""
from __future__ import annotations

import threading
import time

import comtypes
import psutil
from pycaw.constants import CLSID_MMDeviceEnumerator
from pycaw.pycaw import (
    IAudioMeterInformation,
    IAudioSessionControl2,
    IAudioSessionManager2,
    IMMDeviceEnumerator,
)

from .apps import STREAM_STOPS_ON_PAUSE

E_RENDER = 0
DEVICE_STATE_ACTIVE = 1
SESSION_ACTIVE = 1
PEAK_FLOOR = 0.0005
SILENCE_SHORT = 0.9     # silence before an app with no media session counts as stopped
SILENCE_PAUSED = 0.3    # same, when the app's own media session already says "paused"
POLL = 0.1


class AudioWatcher(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="wasapi")
        self.snapshot: dict[str, dict] = {}
        self._names: dict[int, str] = {}
        self._heard: dict[str, float] = {}   # exe -> last time it was audibly loud
        self._sessions: list = []
        self.error: str | None = None

    def _exe_name(self, pid: int) -> str | None:
        n = self._names.get(pid)
        if n is None:
            try:
                n = psutil.Process(pid).name().lower()
            except (psutil.Error, OSError):
                return None
            self._names[pid] = n
        return n

    def _enumerate(self, enumerator):
        """The expensive part: find every audio session. Done a few times a second."""
        found = []
        devices = enumerator.EnumAudioEndpoints(E_RENDER, DEVICE_STATE_ACTIVE)
        for i in range(devices.GetCount()):
            dev = devices.Item(i)
            mgr = dev.Activate(IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None)
            sessions = mgr.QueryInterface(IAudioSessionManager2).GetSessionEnumerator()
            for j in range(sessions.GetCount()):
                ctl = sessions.GetSession(j)
                try:
                    pid = ctl.QueryInterface(IAudioSessionControl2).GetProcessId()
                    exe = self._exe_name(pid) if pid else None
                    if exe is not None:
                        found.append((exe, pid, ctl, ctl.QueryInterface(IAudioMeterInformation)))
                except comtypes.COMError:
                    continue
        self._sessions = found

    def _scan(self):
        """The cheap part: read state and loudness of the known sessions."""
        raw: dict[str, dict] = {}
        for exe, pid, ctl, meter in self._sessions:
            e = raw.setdefault(exe, {"active": False, "peak": 0.0, "pids": set()})
            e["pids"].add(pid)
            try:
                if ctl.GetState() == SESSION_ACTIVE:
                    e["active"] = True
                    e["peak"] = max(e["peak"], meter.GetPeakValue())
            except comtypes.COMError:
                continue
        return raw

    def run(self):
        comtypes.CoInitialize()
        try:
            enumerator = comtypes.CoCreateInstance(
                CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER)
        except Exception as e:  # pragma: no cover
            self.error = repr(e)
            return
        tick = 0
        while True:
            try:
                if tick % 4 == 0:
                    self._enumerate(enumerator)
                raw = self._scan()
                now = time.monotonic()
                snap = {}
                for exe, e in raw.items():
                    if not e["active"]:
                        self._heard.pop(exe, None)
                    elif e["peak"] > PEAK_FLOOR:
                        self._heard[exe] = now
                    heard = self._heard.get(exe)
                    quiet_for = now - heard if (e["active"] and heard is not None) else float("inf")
                    if exe in STREAM_STOPS_ON_PAUSE:
                        # An open stream means playing, even through silence.
                        playing = e["active"]
                    else:
                        playing = quiet_for <= SILENCE_SHORT
                    snap[exe] = {"playing": playing, "quiet_for": quiet_for, "pids": e["pids"]}
                self.snapshot = snap
                self.error = None
            except Exception as e:
                self.error = repr(e)
            tick += 1
            if tick % 300 == 0:
                self._names.clear()
            time.sleep(POLL)
