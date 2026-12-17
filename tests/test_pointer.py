"""A pointer held by something else (pointer.py). Reported 2026-12-02: gear swaps and Repair All
stopped working for one player; every move of the pointer landed back where the player's hand
was ("the cursor landed at screen (1104, 749), not (1324, 620), for 3s"). Now the run stops at
once and says why, and the debug report shows what can be holding it."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import types
import unittest

from imagine_overlay import equip as E, equip_page as EP, pointer as P, safety as S
from calm_game import setUpModule, tearDownModule  # noqa: F401  (no vendor open, the game in front)

try:
    from imagine_overlay.bundle import input_ as I
except Exception:          # (IMAGINATION's bundle isn't installed)
    I = None

BUNDLE_TEXT = ("can't click inventory slot 37: the cursor landed at screen (1104, 749), not (1324, 620), "
               "for 3s: something holds it there (another program confining it, or the point off the screen)")


class Suspects(unittest.TestCase):
    def test_programs_that_move_the_pointer(self):
        names = ["explorer.exe", "ds4windows.exe", "parsecd.exe", "rewasdengine.exe", "imagineclient.exe"]
        self.assertEqual(P.suspects(names), ["DS4Windows", "reWASD", "Parsec"])
        self.assertEqual(P.suspects(["explorer.exe", "discord.exe"]), [])
        self.assertEqual(P.suspects(["wtabletservicepro.exe", "wacom_tablet.exe"]), ["Wacom tablet"])

    def test_the_running_ones_are_named(self):
        self.assertIn("Running now: Parsec", P.held_text(["Parsec"]))
        self.assertNotIn("Running now", P.held_text([]))
        self.assertIn("graphics tablet", P.held_text([]))

    def test_the_game_inputs_own_words(self):
        self.assertTrue(P.held(BUNDLE_TEXT))
        self.assertTrue(P.held(P.held_text([])))
        self.assertFalse(P.held("the mouse moved, or another window covered the button"))

    def test_the_report_section(self):
        lines = P.report_lines()
        self.assertTrue(any("programs that can move the pointer" in line for line in lines))
        self.assertTrue(any("confined" in line for line in lines))

    def test_the_process_list_is_read(self):
        names = P._process_names()
        self.assertTrue(any(n.startswith("py") and n.endswith(".exe") for n in names), names[:5])   # (this one)


@unittest.skipIf(I is None, "IMAGINATION's bundle isn't installed")
class RepairSays(unittest.TestCase):
    def test_repair_all_and_the_kits_say_what_holds_it(self):
        from imagine_overlay.repair import bot as RB
        short, full = RB.why_stopped(I.CantClick(BUNDLE_TEXT))
        self.assertEqual(short, "Stopped: the pointer is held")
        self.assertIn("graphics tablet", full)
        short, _ = RB.why_stopped(I.CantClick("can't click it: the window closed"))
        self.assertEqual(short, "Stopped: click not taken")       # (other click failures as before)


class GearSwap(unittest.TestCase):
    """EquipInput._check_pointer, after the game didn't see the pointer arrive."""

    def inp(self, game_cursor):
        inp = S.EquipInput.__new__(S.EquipInput)
        object.__setattr__(inp, "_gui", types.SimpleNamespace(cursor=lambda: game_cursor))
        object.__setattr__(inp, "notify", None)
        object.__setattr__(inp, "stop", lambda: False)
        return inp

    def setUp(self):
        real = P.stays, S.hands_off, S.HOVER_WAIT, dict(S._PUT)
        self.addCleanup(lambda: (setattr(P, "stays", real[0]), setattr(S, "hands_off", real[1]),
                                 setattr(S, "HOVER_WAIT", real[2]), S._PUT.update(real[3])))
        S.hands_off = lambda *a, **k: False
        S.HOVER_WAIT = 0.1
        S._PUT.update(held=False)

    def test_moved_back_stops_the_run(self):
        P.stays = lambda x, y: False
        with self.assertRaises(S.PointerHeld) as caught:
            self.inp((200, 300))._check_pointer((1324, 620), (200, 300))
        self.assertTrue(E._forbidden(caught.exception))          # (no more box steps)

    def test_the_game_not_following_stops_it_too(self):
        P.stays = lambda x, y: True
        with self.assertRaises(S.PointerHeld):
            self.inp((640, 480))._check_pointer((1324, 620), (200, 300))

    def test_a_slow_game_is_only_a_failed_step(self):
        P.stays = lambda x, y: True
        self.assertIsNone(self.inp((203, 298))._check_pointer((1324, 620), (200, 300)))

    def test_never_mid_drag(self):
        moved = []
        P.stays = lambda x, y: moved.append((x, y)) or False
        S._PUT.update(held=True)
        self.assertIsNone(self.inp((640, 480))._check_pointer((1324, 620), (200, 300)))
        self.assertEqual(moved, [])                              # (no extra moves with a piece held)


class Summary(unittest.TestCase):
    def test_one_reason_said_once(self):
        a, b, c = (types.SimpleNamespace(item=i, status=E.BOX) for i in (1, 2, 3))
        lines, failed = EP.summary([(a, "the pointer is held"), (b, "the pointer is held"), (c, "gone")])
        self.assertEqual(len(failed), 3)
        self.assertEqual(len(lines), 3)                          # the first line, and one per reason
        self.assertEqual(sum("the pointer is held" in line for line in lines), 1)


if __name__ == "__main__":
    unittest.main()
