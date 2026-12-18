# PyInstaller spec. Build with packaging\build.ps1
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(ROOT, "AudioSeam.pyw")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "audioseam", "ui"), os.path.join("audioseam", "ui"))],
    hiddenimports=[
        "pystray._win32",
        "winsdk.windows.media.control",
        "winsdk.windows.media",
        "winsdk.windows.foundation",
        "winsdk.windows.foundation.collections",
        "winsdk.windows.storage.streams",
        "audioseam.window",
        "comtypes.stream",
    ],
    excludes=["tkinter", "numpy", "matplotlib", "PyQt5", "PyQt6", "PySide6", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="AudioSeam",
    console=False,
    icon=os.path.join(ROOT, "audioseam", "ui", "audioseam.ico"),
    version=os.path.join(SPECPATH, "version.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="AudioSeam")
