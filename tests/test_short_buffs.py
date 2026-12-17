"""Short buffs and debuffs warn and blink by their own settings (Rotation bar tab); long buffs by
the Buff list tab's."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import types
import unittest

from imagine_overlay import app as A
from imagine_overlay.buffs import status as B
from imagine_overlay.buffs.overlay import short_levels
from imagine_overlay.overlays import floating as F, look as LOOK


class Durations:
    def __init__(self, full):
        self.full_of = full

    def full(self, sid):
        return self.full_of.get(sid)

    def observe(self, *a, **k):
        pass

    def flush(self):
        pass


class Limits(unittest.TestCase):
    def frame(self, full, debuffs=()):
        s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        f = F.Floating.__new__(F.Floating)
        f.app = types.SimpleNamespace(is_debuff=lambda sid: sid in debuffs, durations=Durations(full))
        f.settings = lambda: s
        return f, s

    def test_short_long_and_debuffs(self):
        f, s = self.frame({1: 30, 2: 1800}, debuffs=(3,))
        s.update(short_warn_seconds=8, short_critical_seconds=2, buff_warn_minutes=5, buff_critical_seconds=60)
        self.assertEqual(f.limits(1), (2, 8, True))             # 30 s: up to the bar's 60 s
        self.assertEqual(f.limits(2), (60, 300, False))         # 30 minutes: long
        self.assertEqual(f.limits(3), (2, 8, True))             # a debuff: short, however long
        self.assertEqual(f.limits(4), (60, 300, False))         # its duration not known yet: long
        self.assertEqual(f.limits(2, full=20), (2, 8, True))    # (the full duration given)
        s["bar_max_seconds"] = 20
        self.assertFalse(f.limits(1)[2])                        # the bar's limit decides


class Tracker(unittest.TestCase):
    def test_short_rows_by_their_own_levels(self):
        s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        s.update(short_warn_seconds=10, short_critical_seconds=3)
        t = B.Tracker(Durations({1: 30, 2: 1800}))
        table = {}
        rows, _ = t.update({1: 1, 2: 1}, {1: 20, 2: 50}, [1, 2], table, 300, 60, short_levels(s))
        states = {r.sid: r.state for r in rows}
        self.assertEqual(states[1], "ok")                       # 20 s of a 30 s buff: not yet
        self.assertEqual(states[2], "critical")                 # 50 s of a long one: under 60
        rows, _ = t.update({1: 1, 2: 1}, {1: 2, 2: 50}, [1, 2], table, 300, 60, short_levels(s))
        self.assertEqual({r.sid: r.state for r in rows}[1], "critical")


class Colors(unittest.TestCase):
    def tearDown(self):
        LOOK.apply()

    def test_own_colours_or_the_defaults(self):
        LOOK.apply(warn="#111111", blink="#222222")
        warn, blink = LOOK.default_colors()
        self.assertEqual(F.warn_colors(True), (blink, warn))     # (not the long buffs' chosen ones)
        self.assertEqual(F.warn_colors(False), ("#222222", "#111111"))
        LOOK.apply(short_warn="#333333", short_blink="#444444")
        self.assertEqual(F.warn_colors(True), ("#444444", "#333333"))


if __name__ == "__main__":
    unittest.main()
