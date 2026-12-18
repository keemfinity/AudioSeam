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

    def _hwnd(self) -> int:
        return self._window.native.Handle.ToInt64()

    def close(self):
        self._window.destroy()

    def minimize(self):
        self._window.minimize()

    def zoom(self):
        if ctypes.windll.user32.IsZoomed(ctypes.c_void_p(self._hwnd())):
            self._window.restore()
        else:
            self._window.maximize()

    def drag(self, grab_x: float, grab_y: float):
        """Hand the drag to Windows, as if the mouse went down on a normal title bar.

        Moving the window from the page instead (pywebview's drag region) queues one
        message per mouse event, so it lags and jumps with a fast mouse.

        grab_x, grab_y: where in the window the mouse went down, in physical pixels.
        """
        import win32api
        import win32con
        import win32gui
        from System import Action       # .NET, loaded by pywebview

        hwnd = self._hwnd()

        def start():
            # The primary button, which is the right one when the buttons are swapped.
            swapped = win32api.GetSystemMetrics(win32con.SM_SWAPBUTTON)
            if win32api.GetAsyncKeyState(win32con.VK_RBUTTON if swapped else win32con.VK_LBUTTON) >= 0:
                return                  # already let go; starting now would glue the window to the mouse
            x, y = win32api.GetCursorPos()
            gx = grab_x
            if win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWMAXIMIZED:
                # Like any other window: dragging a maximised one restores it under the mouse.
                left, _, right, _ = win32gui.GetWindowRect(hwnd)
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                l, _, r, _ = win32gui.GetWindowRect(hwnd)
                gx = grab_x * (r - l) / max(1, right - left)
            # Catch up with what the mouse moved before we got here.
            win32gui.SetWindowPos(hwnd, 0, round(x - gx), round(y - grab_y), 0, 0,
                                  win32con.SWP_NOSIZE | win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)
            # The web view captured the mouse on mouse-down; only this thread can release it.
            win32gui.ReleaseCapture()
            win32gui.PostMessage(hwnd, win32con.WM_NCLBUTTONDOWN, win32con.HTCAPTION,
                                 win32api.MAKELONG(x & 0xFFFF, y & 0xFFFF))

        self._window.native.BeginInvoke(Action(start))


def _dress(window):
    """Rounded corners and the app icon, once the native window exists."""
    if not window.events.shown.wait(15):
        return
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
