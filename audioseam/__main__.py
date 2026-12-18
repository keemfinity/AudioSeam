import asyncio
import socket
import sys

from . import PORT
from .app import App, open_settings


def already_running() -> bool:
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect(("127.0.0.1", PORT))
        return True
    except OSError:
        return False
    finally:
        s.close()


def main():
    if "--window" in sys.argv:          # the packaged exe is both the tray app and its window
        from .window import main as window_main
        return window_main()
    background = "--background" in sys.argv
    if already_running():
        if not background:
            open_settings()
        return
    app = App()
    if "--no-tray" not in sys.argv:
        from .tray import Tray
        Tray(app, open_settings).start()
    if not background:
        import threading
        threading.Timer(1.0, open_settings).start()
    asyncio.run(app.run())


if __name__ == "__main__":
    main()
