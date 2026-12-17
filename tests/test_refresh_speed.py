"""Refresh speed (refresh.py): the three stops, the poll and cast loop following them, the round of
reads spread one a poll, two clients not beginning their rounds in the same poll, and the
conversation check on its own timer. No window is shown."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, refresh as R
from imagine_overlay.buffs import overlay as O
from imagine_overlay.world import Unit


class Speeds(unittest.TestCase):
    def tearDown(self):
        R.apply("normal")

    def test_normal_is_the_old_pace(self):
        self.assertEqual(R.apply("normal"), "normal")
        self.assertEqual((R.get("poll_ms"), R.get("cast_ms"), R.get("read_every")), (100, 33, O.READ_EVERY))      # (the pace before Refresh speed)

    def test_the_stops_go_from_slow_to_fast(self):
        for key in ("poll_ms", "cast_ms", "read_every", "talk_every"):
            slow, normal, fast = (R.SPEEDS[n][key] for n in R.NAMES)
            self.assertGreater(slow, normal, key)
            self.assertGreater(normal, fast, key)
        self.assertLess(R.SPEEDS["normal"]["talk_every"], 0.5)     # (quicker than with the reads, as before)

    def test_an_unknown_name_is_normal(self):
        R.apply("fast")
        self.assertEqual(R.apply("warp speed"), "normal")
        self.assertEqual(R.get("poll_ms"), R.SPEEDS["normal"]["poll_ms"])

    def test_the_poll_follows_the_speed_and_keeps_the_brake(self):
        R.apply("fast")
        self.assertEqual(A.next_poll(0.010), 50)
        self.assertEqual(A.next_poll(0.120), 240)          # (a slow update: still twice its time)
        R.apply("slow")
        self.assertEqual(A.next_poll(0.010), 150)
        self.assertEqual(A.next_poll(2.0), A.POLL_MOST_MS)


def overlay(app, kind_reads):
    ov = O.BuffOverlay.__new__(O.BuffOverlay)
    ov.client = types.SimpleNamespace(label=lambda: "Hero")
    ov.app = app
    ov.read_at = ov.cycle_at = ov.talk_at = 0.0
    ov.to_read, ov.boot_reads = [], set()
    ov.read = lambda: kind_reads.append("buffs")
    ov.check_reentry = lambda: None
    for kind, attr in (("target", "target"), ("party", "party"), ("gear", "durability")):
        setattr(ov, attr, types.SimpleNamespace(kind=kind, read=lambda k=kind: kind_reads.append(k)))
    return ov


class RoundOfReads(unittest.TestCase):
    def setUp(self):
        self.clock = [100.0]
        p = mock.patch.object(O.time, "monotonic", lambda: self.clock[0])
        p.start()
        self.addCleanup(p.stop)
        self.app = types.SimpleNamespace()

    def test_one_read_a_poll(self):
        reads = []
        ov = overlay(self.app, reads)
        for _ in range(6):
            ov.read_game()
            self.clock[0] += 0.1
        self.assertEqual(reads, ["buffs", "target", "party", "gear"])     # (then nothing till the next round)
        self.assertEqual(ov.boot_reads, {"buffs", "target", "party", "gear"})
        self.clock[0] = ov.cycle_at + R.get("read_every")
        ov.read_game()
        self.assertEqual(reads[-1], "buffs")

    def test_two_clients_begin_a_poll_apart(self):
        a_reads, b_reads = [], []
        a, b = overlay(self.app, a_reads), overlay(self.app, b_reads)
        a.read_game()
        b.read_game()                          # (same poll: waits)
        self.assertEqual((a_reads, b_reads), (["buffs"], []))
        self.clock[0] += 0.1
        a.read_game()
        b.read_game()
        self.assertEqual((a_reads, b_reads), (["buffs", "target"], ["buffs"]))


class TalkCheck(unittest.TestCase):
    def test_on_its_own_timer(self):
        clock, asked = [100.0], []
        ov = O.BuffOverlay.__new__(O.BuffOverlay)
        ov.talk_at, ov.talking = 0.0, False
        game = types.SimpleNamespace(in_conversation=lambda: asked.append(1) or True)
        ov.client = types.SimpleNamespace(game=game, label=lambda: "Hero")
        with mock.patch.object(O.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(O, "trading", lambda client: False):
            ov.look_for_talk()
            self.assertTrue(ov.talking)
            clock[0] += R.get("talk_every") / 2
            ov.look_for_talk()                 # (too soon)
            clock[0] += R.get("talk_every")
            ov.look_for_talk()
        self.assertEqual(len(asked), 2)


class CastLoop(unittest.TestCase):
    def tearDown(self):
        R.apply("normal")

    def test_a_new_target_every_second_time_and_the_speeds_pace(self):
        R.apply("fast")
        calls, looked = [], []
        frame = types.SimpleNamespace(unit=Unit(5, "Old", effects={}), cast=object(), enabled=lambda: True,
                                      read=lambda: calls.append("read"), show=lambda fresh=True: calls.append("show"),
                                      update_cast=lambda: calls.append("cast"))
        ov = types.SimpleNamespace(target=frame, game_shown=lambda: True, talking=False, mixing=lambda: False)
        client = types.SimpleNamespace(name="Hero", buffs=ov,
                                       reads=types.SimpleNamespace(target=lambda: looked.append(1) or 5))
        app = types.SimpleNamespace(closing=False, clients={1: client}, allowed=lambda n: True,
                                    root=types.SimpleNamespace(after=lambda ms, f: calls.append(("after", ms))),
                                    _cast_tick=None, overlays_hidden=lambda: False)
        for _ in range(4):
            A.App._cast_tick(app)
        self.assertEqual(len(looked), 2)
        self.assertEqual(calls.count("cast"), 4)                  # (the cast itself: every time)
        self.assertEqual(calls[-1], ("after", R.SPEEDS["fast"]["cast_ms"]))


if __name__ == "__main__":
    unittest.main()
