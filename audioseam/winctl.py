"""Play/pause for players with no media-session support (VLC 3)."""
from __future__ import annotations

import win32con
import win32gui
import win32process

WM_APPCOMMAND = 0x0319
# Only this command is used. On VLC 3.0 the BROWSER_* app commands crash the
# player, so do not "improve" this with pause-only / play-only codes.
APPCOMMAND_MEDIA_PLAY_PAUSE = 14


def toggle_play_pause(pids) -> bool:
    """Send play/pause to the main window of the given processes.

    It is a toggle, so callers must only send it when the observed state is the
    opposite of what they want.
    """
    pids = set(pids)
    targets = []

    def cb(hwnd, _):
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid in pids and win32gui.GetClassName(hwnd).startswith("Qt5QWindowIcon") \
                    and win32gui.GetWindowText(hwnd):
                targets.append(hwnd)
        except Exception:
            pass
        return True

    win32gui.EnumWindows(cb, None)
    # One window per process is enough; the main interface has the longest title.
    by_pid = {}
    for h in targets:
        _, pid = win32process.GetWindowThreadProcessId(h)
        if win32gui.GetWindowText(h).endswith("VLC media player") or pid not in by_pid:
            by_pid[pid] = h
    for h in by_pid.values():
        try:
            win32gui.SendMessageTimeout(h, WM_APPCOMMAND, 0, APPCOMMAND_MEDIA_PLAY_PAUSE << 16,
                                        win32con.SMTO_ABORTIFHUNG, 800)
        except Exception:
            pass
    return bool(by_pid)
