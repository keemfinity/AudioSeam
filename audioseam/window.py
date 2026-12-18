"""The settings window: a frameless native window with its own title bar.

Runs as its own process (``python -m audioseam.window``) so the tray app's
event loop never depends on a GUI toolkit. Closing it only closes the window.
"""
from __future__ import annotations

import ctypes
import os
import sys

from . import PORT

TITLE = "AudioSeam"
URL = f"http://127.0.0.1:{PORT}/"
ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "audioseam.ico")
MUTEX = "AudioSeam.SettingsWindow"


def _focus_existing() -> bool:
    """If a settings window is already open, bring it forward."""
    import win32con
    import win32gui

    found = []

    def cb(hwnd, _):
        if win32gui.GetWindowText(hwnd) == TITLE and win32gui.GetClassName(hwnd).startswith("WindowsForms"):
            found.append(hwnd)
        return True

    win32gui.EnumWindows(cb, None)
    for hwnd in found:
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
    return bool(found)


class Api:
    """Called from the page's traffic-light buttons."""

    def __init__(self):
        self._window = None
        self._maximized = False

    def close(self):
        self._window.destroy()

    def minimize(self):
        self._window.minimize()

    def zoom(self):
        if self._maximized:
            self._window.restore()
        else:
            self._window.maximize()
        self._maximized = not self._maximized


def _dress(window):
    """Rounded corners and the app icon, once the native window exists."""
    hwnd = window.native.Handle.ToInt64()
    try:
        DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 33, 2
        pref = ctypes.c_int(DWMWCP_ROUND)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd), DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass
    _set_icon(hwnd)


def _set_icon(hwnd):
    """Big and small window icons from the .ico, so the taskbar and Alt+Tab show AudioSeam."""
    try:
        import win32con
        import win32gui

        for which, metric in ((win32con.ICON_BIG, win32con.SM_CXICON), (win32con.ICON_SMALL, win32con.SM_CXSMICON)):
            size = ctypes.windll.user32.GetSystemMetrics(metric)
            h = win32gui.LoadImage(0, ICON, win32con.IMAGE_ICON, size, size, win32con.LR_LOADFROMFILE)
            win32gui.SendMessage(hwnd, win32con.WM_SETICON, which, h)
    except Exception:
        pass


def main():
    import win32api
    import win32event
    import winerror

    handle = win32event.CreateMutex(None, False, MUTEX)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS and _focus_existing():
        return
    # Own taskbar identity instead of grouping under Python.
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AudioSeam.Settings")
    except Exception:
        pass

    import webview

    api = Api()
    window = webview.create_window(
        TITLE, URL, js_api=api, width=940, height=860, min_size=(640, 480),
        frameless=True, easy_drag=False, shadow=True, background_color="#141415",
        text_select=True)
    api._window = window
    # icon= is applied when the native window is built, so it never shows Python's icon
    webview.start(_dress, (window,), private_mode=False, icon=ICON,
                  storage_path=os.path.join(os.environ.get("APPDATA", "."), "AudioSeam", "webview"))
    del handle


if __name__ == "__main__":
    if sys.stdout is None:
        sys.stdout = sys.stderr = open(os.devnull, "w")
    main()
