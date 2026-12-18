"""The AudioSeam settings window as used for the demo take: the normal window,
kept above other windows so nothing covers it while recording."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if sys.stdout is None:
    sys.stdout = sys.stderr = open(os.devnull, "w")

import webview

_create = webview.create_window
webview.create_window = lambda *a, **k: _create(*a, **{**k, "on_top": True})

from audioseam.window import main

main()
