"""Settings, stored in %APPDATA%\\AudioSeam\\config.json."""
from __future__ import annotations

import json
import os
import sys
import winreg

from .apps import SEED_RULES
from .engine import IGNORED, NORMAL, PRIORITY, Settings

DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "AudioSeam")
PATH = os.path.join(DIR, "config.json")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
FROZEN = bool(getattr(sys, "frozen", False))     # running as the packaged AudioSeam.exe
# Folder that holds the launcher and the browser extension.
ROOT = os.path.dirname(sys.executable) if FROZEN \
    else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Config:
    def __init__(self, path: str = PATH):
        self.path = path
        self.enabled = True
        self.resume_delay = 0.5
        self.forget_after_min = 0
        # rule_id -> {"label", "role", "auto_resume"}
        self.rules: dict[str, dict] = {}
        self.load()
        for rule_id, label in SEED_RULES:
            self.ensure_rule(rule_id, label, NORMAL, save=False)

    def load(self):
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self.enabled = bool(d.get("enabled", True))
        self.resume_delay = float(d.get("resume_delay", 0.5))
        self.forget_after_min = float(d.get("forget_after_min", 0))
        self.rules = {k: v for k, v in d.get("rules", {}).items() if isinstance(v, dict)}

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"enabled": self.enabled, "resume_delay": self.resume_delay,
                       "forget_after_min": self.forget_after_min, "rules": self.rules}, f, indent=2)
        os.replace(tmp, self.path)

    def ensure_rule(self, rule_id: str, label: str, default_role: str, save=True) -> dict:
        r = self.rules.get(rule_id)
        if r is None:
            r = self.rules[rule_id] = {"label": label, "role": default_role, "auto_resume": True}
            if save:
                self.save()
        return r

    def set_rule(self, rule_id: str, role=None, auto_resume=None):
        r = self.rules.get(rule_id)
        if r is None:
            return
        if role in (NORMAL, PRIORITY, IGNORED):
            r["role"] = role
        if auto_resume is not None:
            r["auto_resume"] = bool(auto_resume)
        self.save()

    def forget_rule(self, rule_id: str):
        if self.rules.pop(rule_id, None) is not None:
            self.save()

    def settings(self) -> Settings:
        return Settings(
            enabled=self.enabled,
            resume_delay=max(0.0, self.resume_delay),
            forget_after=max(0.0, self.forget_after_min) * 60,
            roles={k: v.get("role", NORMAL) for k, v in self.rules.items()},
            auto_resume={k: v.get("auto_resume", True) for k, v in self.rules.items()},
        )


# --- start with Windows ------------------------------------------------------

def _launch_command() -> str:
    if FROZEN:
        return f'"{sys.executable}" --background'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    return f'"{exe}" "{os.path.join(ROOT, "AudioSeam.pyw")}" --background'


def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "AudioSeam")
            return True
    except OSError:
        return False


def set_autostart(on: bool):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "AudioSeam", 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(k, "AudioSeam")
            except OSError:
                pass
