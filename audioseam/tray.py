"""System tray icon."""
from __future__ import annotations

import pystray
from PIL import Image, ImageDraw

ACCENT = (242, 107, 58)     # the tally-lamp orange used in the settings window
MUTED = (133, 133, 139)


def make_icon(size: int = 64, on: bool = True) -> Image.Image:
    """Two blocks meeting at a seam: the one that waits, and the one that plays."""
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = ACCENT if on else MUTED
    u = s / 24                      # same 24-unit grid as the SVG mark
    r = int(2.5 * u)
    d.rounded_rectangle((2 * u, 4 * u, 10 * u, 20 * u), radius=r, fill=c + (110,))
    d.rounded_rectangle((12 * u, 4 * u, 22 * u, 20 * u), radius=r, fill=c + (255,))
    return img.resize((size, size), Image.LANCZOS)


class Tray:
    def __init__(self, app, open_settings):
        self.app = app
        self.icon = pystray.Icon(
            "AudioSeam", make_icon(on=app.cfg.enabled), "AudioSeam",
            menu=pystray.Menu(
                pystray.MenuItem("Open AudioSeam", lambda: open_settings(), default=True),
                pystray.MenuItem("Enabled", self._toggle, checked=lambda item: app.cfg.enabled),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", self._quit),
            ),
        )
        app.on_state = self._refresh

    def _toggle(self):
        self.app.loop.call_soon_threadsafe(self.app.set_enabled, not self.app.cfg.enabled)

    def _refresh(self, enabled: bool):
        self.icon.icon = make_icon(on=enabled)
        self.icon.title = "AudioSeam" if enabled else "AudioSeam (off)"
        self.icon.update_menu()

    def _quit(self):
        self.icon.stop()
        self.app.stop()

    def start(self):
        self.icon.run_detached()
