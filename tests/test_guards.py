"""Guard rails: what can't be used yet is greyed out, and says what to do (ready.py)."""
import tkinter as tk
import types
import unittest
from tkinter import ttk

from imagine_overlay import equip as E, equip_page as EP, ready as R, theme as T
from imagine_overlay.overlays import splash as SPLASH
from imagine_overlay.teleport import page as TP


def app(**kw):
    a = types.SimpleNamespace(busy=None, mixer=types.SimpleNamespace(busy=lambda: False),
                              teleports=types.SimpleNamespace(busy=lambda: False),
                              gear=types.SimpleNamespace(running=None))
    a.__dict__.update(kw)
    return a


class Busy(unittest.TestCase):
    def test_one_run_at_a_time(self):
        self.assertIsNone(R.busy(app()))
        repairing = app(busy=types.SimpleNamespace(label=lambda: "Hero"))
        self.assertEqual(R.busy(repairing), "Wait for the repair on Hero to finish")
        self.assertIsNone(R.busy(repairing, "repair"))
        self.assertIn("gear swap", R.busy(app(gear=types.SimpleNamespace(running=object()))))
        self.assertIn("warp", R.busy(app(teleports=types.SimpleNamespace(busy=lambda: True))))
        self.assertIn("Auto Mixing", R.busy(app(mixer=types.SimpleNamespace(busy=lambda: True))))

    def test_logged_in(self):
        self.assertIsNotNone(R.logged_in(None))
        self.assertIsNotNone(R.logged_in(types.SimpleNamespace(name=None)))
        self.assertIsNone(R.logged_in(types.SimpleNamespace(name="Hero")))


class Kits(unittest.TestCase):
    def client(self, inventory):
        return types.SimpleNamespace(name="Hero", reads=types.SimpleNamespace(inventory=lambda: inventory))

    def test_no_kits_nothing_to_repair_or_ready(self):
        worn = [types.SimpleNamespace(shown=20, most=30)]
        self.assertEqual(R.kits(app(), self.client({}), {}, worn), "No repair kits in your inventory")
        self.assertIn("Hyper", R.kits(app(), self.client({3: (338, 2)}), {"kits_use_hyper": False}, worn))
        self.assertIsNone(R.kits(app(), self.client({3: (338, 2)}), {"kits_use_hyper": True}, worn))
        self.assertIsNone(R.kits(app(), self.client({5: (339, 4)}), {}, worn))
        full = [types.SimpleNamespace(shown=30, most=30)]
        self.assertEqual(R.kits(app(), self.client({5: (339, 4)}), {}, full), "Nothing has lost durability")


class GearSwapper(unittest.TestCase):
    def page(self, worn, bag, boxes, none_found=False):
        p = EP.GearPage.__new__(EP.GearPage)
        p.app, p.running = app(), None
        p.worn = {1: types.SimpleNamespace(none_found=lambda: none_found)}
        p._read = lambda client: (worn, bag, boxes, [])
        return p

    client = types.SimpleNamespace(name="Hero", pid=1)
    s = {"name": "Boss", "pieces": [[0, 5001, 101, 0, 0], [1, 5002, 102, 0, 0]]}

    def test_the_depository_not_seen_yet(self):
        bag = {0: E.Piece(0, 5001, 101)}                       # (the other piece: in a box)
        p = self.page({}, bag, None)
        self.assertIn("Open the Item Depository once", p.why_not_equip(self.client, self.s))

    def test_ready_already_on_and_finding(self):
        bag = {0: E.Piece(0, 5001, 101), 1: E.Piece(1, 5002, 102)}
        self.assertIsNone(self.page({}, bag, [[]] * 10).why_not_equip(self.client, self.s))
        self.assertEqual(self.page({0: 101, 1: 102}, bag, None).why_not_equip(self.client, self.s), "Already on")
        self.assertIn("Finding", self.page(None, bag, None).why_not_equip(self.client, self.s))
        self.assertIsNone(self.page(None, bag, [[]] * 10, none_found=True).why_not_equip(self.client, self.s))

    def test_while_a_set_is_put_on(self):
        p = self.page({}, {}, None)
        p.running = object()
        self.assertIn("being put on", p.why_not_equip(self.client, self.s))
        self.assertNotIn("being put on", p.why_not_equip(self.client, self.s, bar=True) or "")

    def test_save_needs_something_worn(self):
        self.assertIn("aren't wearing", self.page({}, {}, None).why_not_save(self.client))
        bag = {0: E.Piece(0, 5001, 101)}
        self.assertIsNone(self.page({0: 101}, bag, None).why_not_save(self.client))
        self.assertIn("Log in", self.page({0: 101}, bag, None).why_not_save(types.SimpleNamespace(name=None)))


class Teleporter(unittest.TestCase):
    def test_the_ariadne_key_and_other_runs(self):
        s = {"teleport_skill": True, "teleport_key": ""}
        page = TP.TeleportPage.__new__(TP.TeleportPage)
        page.app = app(char_settings=lambda name: s)
        page.running = None
        client = types.SimpleNamespace(name="Hero")
        self.assertIn("Ariadne", page.why_not(client))
        s["teleport_key"] = "F5"
        self.assertIsNone(page.why_not(client))
        page.app.busy = types.SimpleNamespace(label=lambda: "Hero")
        self.assertIn("repair", page.why_not(client))


class Greying(unittest.TestCase):
    def test_greyed_out_while_there_is_a_reason(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        why = {"now": "Log in with this character first"}
        b = ttk.Button(root, text="Equip set")
        T.guard(b, lambda: why["now"])
        self.assertTrue(b.instate(["disabled"]))
        why["now"] = None
        T.update_guards()
        self.assertFalse(b.instate(["disabled"]))
        b.destroy()
        T.update_guards()                                       # (a gone button is forgotten)
        self.assertFalse(any(w is b for w, _ in T._GUARDS))


class LongReasons(unittest.TestCase):
    """The gear sets bar is narrow: a reason that doesn't fit its header shows in full by the
    cursor (reported: "Open the Item Depository once ..." was cut off)."""

    def test_the_full_reason_in_the_tooltip(self):
        import copy
        from imagine_overlay import app as A
        from imagine_overlay.overlays import floating as FL, gear_sets as GS
        root = tk.Tk()
        root.withdraw()
        T.setup(root)
        self.addCleanup(root.destroy)
        self.addCleanup(setattr, FL, "client_origin_and_size", FL.client_origin_and_size)
        FL.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)
        reason = "Open the Item Depository once (talk to its NPC), so the app can find the pieces in your boxes"
        sets = [{"name": "Boss", "icon": "sword", "pieces": []}]
        page = types.SimpleNamespace(sets_of=lambda name: sets, running=None, running_set=None,
                                     why_not_equip=lambda client, s, bar=False: reason)
        s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        overlay = types.SimpleNamespace(app=types.SimpleNamespace(root=root, gear=page),
                                        client=types.SimpleNamespace(hwnd=0, name="Hero"), unlocked=False,
                                        settings=lambda: s, watch_focus=lambda w: None,
                                        panel_is=lambda kind: False)
        bar = GS.GearSetsBar(overlay)
        bar.pointer_on_me = lambda: True
        bar.hover = "set:0"
        c = T.ReusingCanvas(root)
        bar.render(c)
        self.assertEqual(bar.note(), ("Boss", reason + ".", "Not ready yet"))
        bar.hover = None
        bar.pressed("set:0")                                  # (clicked: the reason in the header)
        bar.render(c)
        self.assertEqual(bar.header_cut, reason)              # (too long for it: cut ...)
        self.assertEqual(bar.note(), ("Gear sets", reason, ""))   # (... and shown in full)
        bar.pointer_on_me = lambda: False
        self.assertIsNone(bar.note())                         # (only while the pointer is on the bar)


class Banner(unittest.TestCase):
    def test_the_unlocked_banner_says_so(self):
        self.assertEqual(SPLASH.UNLOCKED_TEXT, "Preview active. Move overlays to your desired position")
        s = SPLASH.Splash(None, None, text=SPLASH.UNLOCKED_TEXT, sub=SPLASH.UNLOCKED_SUB, dots=False, at_top=True)
        self.assertEqual((s.text, s.dots, s.at_top), (SPLASH.UNLOCKED_TEXT, False, True))


if __name__ == "__main__":
    unittest.main()
