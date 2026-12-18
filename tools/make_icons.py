"""Regenerate extension icons and the app .ico from the tray artwork."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from audioseam.tray import make_icon

for size in (16, 48, 128):
    make_icon(size).save(os.path.join(ROOT, "extension", f"icon{size}.png"))
make_icon(256).save(os.path.join(ROOT, "audioseam", "ui", "audioseam.ico"),
                    sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (256, 256)])
print("icons written")
