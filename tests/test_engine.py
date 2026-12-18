import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from audioseam.engine import Engine, Obs, Settings, PRIORITY, IGNORED


class World:
    """Fake players that obey pause/resume commands."""

    def __init__(self, **settings):
        self.e = Engine()
        settings.setdefault("resume_delay", 1.5)
        self.s = Settings(**settings)
        self.now = 0.0
        self.playing = {}
        self.obey = {}
        self.events = []

    def add(self, name, playing=False, obey=True):
        self.playing[name] = playing
        self.obey[name] = obey

    def run(self, seconds, step=0.1):
        end = self.now + seconds
        while self.now < end - 1e-9:
            obs = [Obs(k, k, k, p) for k, p in self.playing.items()]
            cmds, ev = self.e.update(obs, self.now, self.s)
            self.events += ev
            for key, action in cmds:
                if self.obey[key]:
                    self.playing[key] = action == "resume"
            self.now += step


def test_interrupt_and_resume():
    w = World()
    w.add("spotify", True); w.add("youtube")
    w.run(2)
    w.playing["youtube"] = True
    w.run(1)
    assert w.playing == {"spotify": False, "youtube": True}
    w.run(30)                       # stays paused while the video plays
    assert not w.playing["spotify"]
    w.playing["youtube"] = False    # video ends
    w.run(1)
    assert not w.playing["spotify"]  # resume delay not reached
    w.run(1.5)
    assert w.playing["spotify"]


def test_stack_unwinds_in_order():
    w = World()
    w.add("ytmusic", True); w.add("spotify"); w.add("vlc")
    w.run(1)
    w.playing["spotify"] = True; w.run(1)
    w.playing["vlc"] = True; w.run(1)
    assert w.playing == {"ytmusic": False, "spotify": False, "vlc": True}
    w.playing["vlc"] = False; w.run(3)
    assert w.playing == {"ytmusic": False, "spotify": True, "vlc": False}
    w.playing["spotify"] = False; w.run(3)   # user stops spotify
    assert w.playing["ytmusic"]


def test_manual_pause_is_not_resumed():
    w = World()
    w.add("spotify", True); w.add("youtube")
    w.run(1)
    w.playing["spotify"] = False    # user paused it themselves
    w.run(1)
    w.playing["youtube"] = True; w.run(5)
    w.playing["youtube"] = False; w.run(10)
    assert not w.playing["spotify"]


def test_user_restarts_waiting_source_takes_over():
    w = World()
    w.add("spotify", True); w.add("youtube")
    w.run(1)
    w.playing["youtube"] = True; w.run(2)
    w.playing["spotify"] = True; w.run(2)    # user hits play on Spotify
    assert w.playing == {"spotify": True, "youtube": False}
    w.playing["spotify"] = False; w.run(3)
    assert w.playing["youtube"]              # the video comes back in turn


def test_priority_never_paused_and_ignored_invisible():
    w = World(roles={"call": PRIORITY, "game": IGNORED})
    w.add("call", True); w.add("spotify"); w.add("game", True)
    w.run(1)
    w.playing["spotify"] = True; w.run(3)
    assert w.playing["call"] and w.playing["spotify"] and w.playing["game"]
    w.playing["spotify"] = False; w.playing["call"] = False; w.run(1)
    w.playing["spotify"] = True; w.run(1)
    w.playing["call"] = True; w.run(2)       # priority still interrupts
    assert not w.playing["spotify"]


def test_no_auto_resume_rule():
    w = World(auto_resume={"spotify": False})
    w.add("spotify", True); w.add("youtube")
    w.run(1)
    w.playing["youtube"] = True; w.run(2)
    w.playing["youtube"] = False; w.run(10)
    assert not w.playing["spotify"]


def test_unpausable_source_is_left_alone():
    w = World()
    w.add("stubborn", True, obey=False); w.add("youtube")
    w.run(1)
    w.playing["youtube"] = True; w.run(10)
    assert any("Couldn't pause" in e for e in w.events)
    assert w.e.tracks["stubborn"].stuck
    w.playing["youtube"] = False; w.playing["stubborn"] = False; w.run(5)
    assert not w.playing["stubborn"]         # we never paused it, so no resume


def test_disabled_does_nothing():
    w = World(enabled=False)
    w.add("spotify", True); w.add("youtube", True)
    w.run(5)
    assert w.playing == {"spotify": True, "youtube": True}


def test_forget_after():
    w = World(forget_after=60)
    w.add("spotify", True); w.add("youtube")
    w.run(1)
    w.playing["youtube"] = True; w.run(120)   # interrupted for longer than the limit
    w.playing["youtube"] = False; w.run(10)
    assert not w.playing["spotify"]
    w.playing["spotify"] = True; w.run(1)
    w.playing["youtube"] = True; w.run(20)    # short interruption still resumes
    w.playing["youtube"] = False; w.run(5)
    assert w.playing["spotify"]


def test_closed_source_dropped():
    w = World()
    w.add("spotify", True); w.add("youtube")
    w.run(1)
    w.playing["youtube"] = True; w.run(2)
    del w.playing["spotify"]; del w.obey["spotify"]
    w.playing["youtube"] = False; w.run(5)
    assert w.e.tracks.keys() == {"youtube"}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
