"""The arbitration logic: newest sound wins, the rest wait their turn.

Pure and clock-injected so it can be unit tested without any audio.

Rules
-----
* When a source starts playing while others are playing, the others are paused
  and remembered ("waiting").
* When nothing has been playing for ``resume_delay`` seconds, the most recently
  paused waiting source is resumed. Waiting sources form a stack, so
  A -> interrupted by B -> interrupted by C unwinds as C, B, A.
* If the user manually restarts a waiting source it simply becomes the newest
  source and takes over.
* Roles: ``normal`` takes turns, ``priority`` interrupts others but is never
  paused, ``ignored`` is invisible.
"""
from __future__ import annotations

from dataclasses import dataclass, field

NORMAL = "normal"
PRIORITY = "priority"
IGNORED = "ignored"

MIN_PLAY = 0.3          # a source must play this long before it counts
PAUSE_RETRY = 1.5       # seconds between pause attempts
PAUSE_ATTEMPTS = 3
RESUME_RETRY = 2.5
RESUME_ATTEMPTS = 2


@dataclass
class Obs:
    """What the outside world currently says about one source."""
    key: str                 # unique instance, e.g. "app:spotify.exe", "tab:ab12:57"
    rule_id: str             # what the user's rule attaches to
    label: str               # "Spotify", "YouTube"
    playing: bool
    controllable: bool = True
    detail: str = ""         # track / tab title


@dataclass
class Track:
    obs: Obs
    playing: bool = False
    play_since: float = 0.0
    waiting: bool = False        # paused by us, to be resumed later
    waiting_since: float = 0.0
    waiting_for: str = ""        # label of what interrupted it
    pending: str | None = None   # "pause" | "resume" command in flight
    cmd_at: float = 0.0
    attempts: int = 0
    stuck: bool = False          # refused to pause; leave it alone until it stops


@dataclass
class Settings:
    enabled: bool = True
    resume_delay: float = 0.5
    forget_after: float = 0.0    # seconds; 0 = never forget a waiting source
    roles: dict = field(default_factory=dict)        # rule_id -> role
    auto_resume: dict = field(default_factory=dict)  # rule_id -> bool

    def role(self, rule_id: str) -> str:
        return self.roles.get(rule_id, NORMAL)

    def resumes(self, rule_id: str) -> bool:
        return self.auto_resume.get(rule_id, True)


class Engine:
    def __init__(self):
        self.tracks: dict[str, Track] = {}
        self.quiet_since: float | None = None

    def update(self, observations: list[Obs], now: float, s: Settings):
        """Returns (commands, events): [(key, 'pause'|'resume')], [str]."""
        commands: list[tuple[str, str]] = []
        events: list[str] = []

        # --- sync observed state -------------------------------------------
        seen = set()
        for o in observations:
            seen.add(o.key)
            t = self.tracks.get(o.key)
            if t is None:
                t = self.tracks[o.key] = Track(obs=o)
            t.obs = o
            if o.playing and not t.playing:
                t.play_since = now
                # Whether we resumed it or the user did, it is no longer waiting.
                t.waiting = False
                t.pending = None
                t.stuck = False
            elif not o.playing and t.playing:
                if t.pending == "pause":
                    t.pending = None          # our pause landed; stays waiting
                t.stuck = False
            t.playing = o.playing
        for key in list(self.tracks):
            if key not in seen:
                del self.tracks[key]

        if not s.enabled:
            for t in self.tracks.values():
                t.waiting = False
                t.pending = None
            self.quiet_since = None
            return commands, events

        live = [t for t in self.tracks.values() if s.role(t.obs.rule_id) != IGNORED]
        for t in self.tracks.values():
            if t.waiting and s.role(t.obs.rule_id) == IGNORED:
                t.waiting = False
        playing = [t for t in live if t.playing]
        active = [t for t in playing if now - t.play_since >= MIN_PLAY]

        # --- more than one thing playing: newest wins -----------------------
        if len(active) >= 2:
            winner = max(active, key=lambda t: t.play_since)
            for t in active:
                if t is winner or t.stuck:
                    continue
                if s.role(t.obs.rule_id) == PRIORITY or not t.obs.controllable:
                    continue
                if t.pending == "pause":
                    if now - t.cmd_at < PAUSE_RETRY:
                        continue
                    if t.attempts >= PAUSE_ATTEMPTS:
                        t.pending, t.waiting, t.stuck = None, False, True
                        events.append(f"Couldn't pause {t.obs.label}")
                        continue
                else:
                    t.attempts = 0
                    events.append(f"Paused {t.obs.label} for {winner.obs.label}")
                t.pending = "pause"
                t.attempts += 1
                t.cmd_at = now
                t.waiting = s.resumes(t.obs.rule_id)
                t.waiting_since = now
                t.waiting_for = winner.obs.label
                commands.append((t.obs.key, "pause"))

        # --- silence: bring back whoever was interrupted last ---------------
        if playing:
            self.quiet_since = None
            return commands, events
        if self.quiet_since is None:
            self.quiet_since = now

        if s.forget_after > 0:
            for t in live:
                if t.waiting and t.pending is None and now - t.waiting_since > s.forget_after:
                    t.waiting = False
                    events.append(f"Stopped waiting to resume {t.obs.label}")

        resuming = next((t for t in live if t.pending == "resume"), None)
        if resuming is not None:
            if now - resuming.cmd_at >= RESUME_RETRY:
                if resuming.attempts >= RESUME_ATTEMPTS:
                    resuming.pending, resuming.waiting = None, False
                    events.append(f"Couldn't resume {resuming.obs.label}")
                else:
                    resuming.attempts += 1
                    resuming.cmd_at = now
                    commands.append((resuming.obs.key, "resume"))
            return commands, events

        if now - self.quiet_since >= s.resume_delay:
            waiting = [t for t in live if t.waiting and t.pending is None]
            if waiting:
                t = max(waiting, key=lambda t: t.waiting_since)
                t.pending = "resume"
                t.attempts = 1
                t.cmd_at = now
                commands.append((t.obs.key, "resume"))
                events.append(f"Resumed {t.obs.label}")
        return commands, events
