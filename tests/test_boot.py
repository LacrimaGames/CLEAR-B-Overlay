"""At start the overlays wait, with a loading message over the game, until their first reads worked."""
import types
import unittest

from imagine_overlay.buffs import overlay as OV


def overlay(reads=(), table=True, gear_waiting=False, switches="found"):
    sw = None if switches is None else types.SimpleNamespace(
        head=1 if switches == "found" else None, search_at=5.0 if switches == "not found" else 0.0)
    return types.SimpleNamespace(
        boot_reads=set(reads), client=types.SimpleNamespace(_table={1: "x"} if table else None, switches=sw),
        settings=lambda: {"list_switches": True},
        durability=types.SimpleNamespace(enabled=lambda: True, waiting=gear_waiting))


class Boot(unittest.TestCase):
    def test_ready_once_everything_was_read(self):
        o = overlay(("buffs", "target", "party", "gear"))
        self.assertEqual(OV.BuffOverlay._boot_missing(o), "")

    def test_what_it_still_waits_for(self):
        self.assertEqual(OV.BuffOverlay._boot_missing(overlay(("buffs", "target"))), "party, gear")
        self.assertIn("the status table", OV.BuffOverlay._boot_missing(overlay(("buffs", "target", "party", "gear"),
                                                                               table=None)))
        self.assertIn("the gear's names", OV.BuffOverlay._boot_missing(overlay(("buffs", "target", "party", "gear"),
                                                                               gear_waiting=True)))

    def test_the_switch_skills_arent_waited_for(self):
        done = ("buffs", "target", "party", "gear")
        self.assertEqual(OV.BuffOverlay._boot_missing(overlay(done, switches="searching")), "")

    def test_a_saved_status_table_isnt_enough(self):
        self.assertIn("the status table", OV.BuffOverlay._boot_missing(overlay(("buffs", "target", "party", "gear"),
                                                                               table=False)))

    def test_never_longer_than_a_while(self):
        self.assertLessEqual(OV.BOOT_MOST, 60)


class Message(unittest.TestCase):
    def test_the_loading_message_shows_and_hides(self):
        import tkinter as tk
        from imagine_overlay.overlays import splash as SP
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        real = SP.client_origin_and_size
        SP.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)     # off screen
        self.addCleanup(setattr, SP, "client_origin_and_size", real)
        s = SP.Splash(types.SimpleNamespace(root=root), types.SimpleNamespace(hwnd=0))
        s.show()
        root.update()
        texts = [s.canvas.itemcget(i, "text") for i in s.canvas.find_all() if s.canvas.type(i) == "text"]
        self.assertTrue(any(t.startswith("Booting CLEAR-B and loading overlays") for t in texts))
        self.assertTrue(s.visible)
        s.hide()
        self.assertFalse(s.visible)
        s.close()


if __name__ == "__main__":
    unittest.main()
