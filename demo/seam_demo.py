"""AudioSeam as used for the demo take: the normal app, except that it does not
list the recording script itself (python.exe opens an audio stream to capture
the speakers, which would otherwise show up in the queue as "Python"), and the
settings list leaves out other apps installed on the recording machine."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if sys.stdout is None:
    sys.stdout = sys.stderr = open(os.devnull, "w")

import audioseam.wasapi as wasapi

_exe_name = wasapi.AudioWatcher._exe_name


def _without_recorder(self, pid):
    name = _exe_name(self, pid)
    return None if name in ("python.exe", "pythonw.exe") else name


wasapi.AudioWatcher._exe_name = _without_recorder

import audioseam.app as app

_state = app.App.state
SHOWN_APPS = ("app:vlc.exe", "app:spotify.exe")


def _demo_state(self):
    st = _state(self)
    st["rules"] = [r for r in st["rules"] if r["id"].startswith("site:") or r["id"] in SHOWN_APPS]
    return st


app.App.state = _demo_state

from audioseam.__main__ import main

main()
