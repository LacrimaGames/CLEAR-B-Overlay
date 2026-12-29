"""At start the overlays wait, with a loading message over the game, until their first reads worked."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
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


class AfterReentering(unittest.TestCase):
    """Re-entering the game (the entity number changes; a zone change keeps it): the loading
    message again, as at start, until the reads work again and your depository is found again."""

    def overlay(self, found_yours):
        who = {"me": 8}
        post = types.SimpleNamespace(check_reentry=lambda: None, look_again=lambda: None,
                                     found_yours=lambda: found_yours["now"])
        o = overlay(("buffs", "target", "party", "gear"))
        o.client.reads = types.SimpleNamespace(me=lambda: who["me"])
        o.client.prices = types.SimpleNamespace(post=post)
        o.client.label = lambda: "Hero"
        o.depository_used = lambda: True
        o.booted, o.boot_at, o.me, o.reentered = True, 5.0, None, False
        OV.BuffOverlay.check_reentry(o)                       # (the entity number first read)
        return o, who

    def test_a_zone_change_doesnt(self):
        o, who = self.overlay({"now": True})
        OV.BuffOverlay.check_reentry(o)
        who["me"] = None                                      # (a loading screen)
        OV.BuffOverlay.check_reentry(o)
        who["me"] = 8
        OV.BuffOverlay.check_reentry(o)
        self.assertTrue(o.booted)

    def test_loading_again_until_your_depository_is_found(self):
        found = {"now": False}
        o, who = self.overlay(found)
        who["me"] = None                                      # logged out ...
        OV.BuffOverlay.check_reentry(o)
        who["me"] = 10                                        # ... and back in
        OV.BuffOverlay.check_reentry(o)
        self.assertFalse(o.booted)
        self.assertIsNone(o.boot_at)
        self.assertEqual(o.boot_reads, set())                 # (read again first)
        o.boot_reads = {"buffs", "target", "party", "gear"}
        self.assertEqual(OV.BuffOverlay._boot_missing(o), "your depository")
        found["now"] = True
        self.assertEqual(OV.BuffOverlay._boot_missing(o), "")

    def test_not_waited_for_at_start(self):
        o, who = self.overlay({"now": False})
        self.assertEqual(OV.BuffOverlay._boot_missing(o), "")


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
        self.assertIn("CLEAR-B", texts)
        self.assertTrue(any(t.startswith("Starting Up") for t in texts))
        self.assertTrue(s.visible)
        s.hide()
        self.assertFalse(s.visible)
        s.close()

    def test_waiting_for_your_depository_shows_the_item_button(self):
        # (asked: opening the inventory speeds up finding the depository: the game's ITEM button shown)
        import tkinter as tk
        from imagine_overlay.overlays import splash as SP
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        real = SP.client_origin_and_size
        SP.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)     # off screen
        self.addCleanup(setattr, SP, "client_origin_and_size", real)
        s = SP.Splash(types.SimpleNamespace(root=root), types.SimpleNamespace(hwnd=0))
        self.addCleanup(s.close)

        def drawn():
            s.show()
            c = s.canvas
            return ([c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "state") != "hidden"],
                    [i for i in c.find_all() if c.type(i) == "image" and c.itemcget(i, "state") != "hidden"])
        s.still_loading(["gear", "your depository"])
        texts, images = drawn()
        self.assertIn("Still loading: Equipment, Depository", texts)
        self.assertIn(SP.DEPOSITORY_SUB, texts)
        self.assertEqual(len(images), 1)
        self.assertGreaterEqual(int(s.canvas.cget("height")), 61)    # (the picture fits)
        s.still_loading(["the status table"])
        self.assertEqual(drawn(), (["Still loading: Buff names"], []))
        self.assertLess(int(s.canvas.cget("height")), 60)            # (a small note)
        s.still_loading(())                                          # (nothing shows yet: the badge)
        texts, images = drawn()
        self.assertTrue(any(t.startswith(SP.SUB) for t in texts))
        self.assertEqual(images, [])

    def test_a_round_badge_at_the_bottom_right_of_the_game(self):
        import tkinter as tk
        from imagine_overlay.overlays import splash as SP
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        real = SP.client_origin_and_size
        SP.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)     # off screen
        self.addCleanup(setattr, SP, "client_origin_and_size", real)
        s = SP.Splash(types.SimpleNamespace(root=root), types.SimpleNamespace(hwnd=0))
        self.addCleanup(s.close)
        s.show()
        root.update()
        x, y = s.top.winfo_x(), s.top.winfo_y()
        self.assertEqual((x, y), (-4000 + 1000 - SP.SIZE - SP.CORNER_GAP, -4000 + 800 - SP.SIZE - SP.CORNER_GAP))
        self.assertEqual((int(s.canvas.cget("width")), int(s.canvas.cget("height"))), (SP.SIZE, SP.SIZE))
        kinds = [s.canvas.type(i) for i in s.canvas.find_all()]
        self.assertIn("oval", kinds)
        self.assertIn("arc", kinds)                                           # (the turning ring)


if __name__ == "__main__":
    unittest.main()
