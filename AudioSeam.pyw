"""Double-click launcher (no console window). Add --background to skip opening settings."""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

if sys.stdout is None:  # pythonw has no console
    sys.stdout = sys.stderr = open(os.devnull, "w")

from audioseam.__main__ import main

main()
