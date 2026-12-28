"""Guard rails: what can't be used yet is greyed out, and says what to do (ready.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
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
        self.assertEqual(R.kits(app(), self.client({}), {}, worn), "No Repair Kits in your inventory")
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
        self.assertIn("Open the Item Depository by speaking", p.why_not_equip(self.client, self.s))

    def test_ready_already_on_and_finding(self):
        bag = {0: E.Piece(0, 5001, 101), 1: E.Piece(1, 5002, 102)}
        self.assertIsNone(self.page({}, bag, [[]] * 10).why_not_equip(self.client, self.s))
        self.assertEqual(self.page({0: 101, 1: 102}, bag, None).why_not_equip(self.client, self.s), "Already "
                                                                                                    "equipped")
        self.assertIn("Reading your gear", self.page(None, bag, None).why_not_equip(self.client, self.s))
        self.assertIsNone(self.page(None, bag, [[]] * 10, none_found=True).why_not_equip(self.client, self.s))

    def test_while_a_set_is_put_on(self):
        p = self.page({}, {}, None)
        p.running = object()
        self.assertIn("being equipped", p.why_not_equip(self.client, self.s))
        self.assertNotIn("being equipped", p.why_not_equip(self.client, self.s, bar=True) or "")

    def test_save_needs_something_worn(self):
        self.assertIn("no gear equipped", self.page({}, {}, None).why_not_save(self.client))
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
        b = ttk.Button(root, text="Equip Set")
        T.guard(b, lambda: why["now"])
        self.assertTrue(b.instate(["disabled"]))
        why["now"] = None
        T.update_guards()
        self.assertFalse(b.instate(["disabled"]))
        b.destroy()
        T.update_guards()                                       # (a gone button is forgotten)
        self.assertFalse(any(w is b for w, _ in T._GUARDS))


class LongReasons(unittest.TestCase):
    """The gear sets bar is narrow: a reason or a run's message never shows cut short (reported:
    "Open the Item Depository once ..." was cut off). On hover: in full by the cursor; clicked or
    while a run goes: in the status strip under the icons, wrapped."""

    def bar(self, reason, running=None):
        import copy
        from imagine_overlay import app as A
        from imagine_overlay.overlays import floating as FL, gear_sets as GS
        root = tk.Tk()
        root.withdraw()
        T.setup(root)
        self.addCleanup(root.destroy)
        self.addCleanup(setattr, FL, "client_origin_and_size", FL.client_origin_and_size)
        FL.client_origin_and_size = lambda hwnd: (-4000, -4000, 1000, 800)
        sets = [{"name": "Boss", "icon": "sword", "pieces": []}]
        client = types.SimpleNamespace(hwnd=0, name="Hero")
        page = types.SimpleNamespace(sets_of=lambda name: sets, running=client if running else None,
                                     running_set=running, why_not_equip=lambda client, s, bar=False: reason)
        s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        overlay = types.SimpleNamespace(app=types.SimpleNamespace(root=root, gear=page), client=client,
                                        unlocked=False, settings=lambda: s, watch_focus=lambda w: None,
                                        panel_is=lambda kind: False)
        return GS.GearSetsBar(overlay), T.ReusingCanvas(root)

    def texts(self, c):
        return " ".join(c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text")

    def test_the_full_reason_in_the_tooltip_and_the_strip(self):
        from imagine_overlay.overlays import gear_sets as GS
        reason = ("Open the Item Depository once (its NPC or the Remote Item Depository skill), so the app can "
                  "find the pieces in your boxes")
        bar, c = self.bar(reason)
        bar.pointer_on_me = lambda: True
        bar.hover = "set:0"
        bar.render(c)
        self.assertEqual(bar.note(), ("Boss", reason + ".", "Not ready yet"))
        bar.hover = None
        bar.pointer_on_me = lambda: False
        w0, h0 = bar._icons_size()
        bar.pressed("set:0")                                  # (clicked: the reason in the strip)
        w, h = bar.render(c)
        self.assertGreaterEqual(w, GS.STRIP_W)
        self.assertGreater(bar.below, 0)                      # (the bar grows downward for it)
        self.assertNotIn("…", self.texts(c))                  # (never cut short: wrapped)
        self.assertIn("Remote Item Depository", self.texts(c))
        self.assertIsNone(bar.note())                         # (only while the pointer is on the bar)

    def test_a_run_shows_its_step_count_and_how_to_cancel(self):
        from imagine_overlay import equip as E
        bar, c = self.bar(None, running="Digi XP")
        bar.pointer_on_me = lambda: False
        bar.say(E.Status(E.RUNNING, "Taking out pieces · 3 of 10", "Righteous Vest from Box 3",
                         2, 3, 3, 10))
        bar.render(c)
        text = self.texts(c)
        for part in ("Taking out pieces · 3 of 10", "step 2 of 3", "Righteous Vest", "select Digi XP to cancel"):
            self.assertIn(part, text)
        bar.say("Paused: you're using the mouse. It goes on once you leave it still.")
        bar.render(c)
        self.assertIn("Paused", self.texts(c))                # (a passing word: the progress stays)
        self.assertIn("Taking out pieces", self.texts(c))
        bar.say("Going on…")
        bar.render(c)
        self.assertIn("select Digi XP to cancel", self.texts(c))

    def test_a_failed_run_stays_until_seen(self):
        from imagine_overlay import equip as E
        from imagine_overlay.overlays import gear_sets as GS
        bar, c = self.bar(None)
        bar.pointer_on_me = lambda: False
        why = "\n".join(f"Piece {i}: your bag is full" for i in range(5))
        bar.say(E.Status(E.FAILED, "Boss: 5 of 10 pieces not put on", why), True)
        bar.said = (bar.said[0], bar.said[1])                 # (no time limit)
        self.assertEqual(bar.said[1], float("inf"))
        bar.render(c)
        self.assertIn("Hover to see the full list", self.texts(c))
        bar.pointer_on_me = lambda: True                      # seen: the full list by the cursor ...
        self.assertIn("• Piece 4: your bag is full", bar.note()[1])
        bar.status()
        self.assertLess(bar.said[1], float("inf"))            # (... and it goes a while after)
        bar.said = (bar.said[0], 0.0)
        bar.pointer_on_me = lambda: False
        self.assertIsNone(bar.status())

    def test_no_strip_when_idle(self):
        bar, c = self.bar(None)
        bar.pointer_on_me = lambda: False
        bar.render(c)
        self.assertEqual(bar.below, 0)

    def test_finding_the_depository_shows_the_item_button(self):
        # (asked: opening the inventory speeds it up: the game's ITEM button at the strip's left)
        from imagine_overlay import equip as E
        from imagine_overlay.overlays import gear_sets as GS
        bar, c = self.bar(GS.FINDING + " in the game")
        bar.pointer_on_me = lambda: False
        st = bar.status()
        self.assertEqual((st.kind, st.picture), (E.WAITING, E.ITEM_PICTURE))
        self.assertIn(E.ITEM_HINT, st.detail)
        image = bar.picture(E.ITEM_PICTURE)
        self.assertIsNotNone(image)                                  # (the asset is there)
        bar.render(c)
        self.assertTrue([i for i in c.find_all() if c.type(i) == "image"])
        self.assertGreaterEqual(bar.below, image.height() + 2 * GS.STRIP_PAD)
        self.assertIn("Select ITEM", self.texts(c))
        words = [i for i in c.find_all() if c.type(i) == "text" and "Select ITEM" in c.itemcget(i, "text")]
        self.assertGreaterEqual(c.coords(words[0])[0], GS.STRIP_PAD + image.width())   # (beside it, not over it)

    def test_setup_clicked_while_the_depository_is_still_being_found(self):
        from imagine_overlay import equip as E, equip_page as EP
        looked = []
        post = types.SimpleNamespace(check_reentry=lambda: None, yours=lambda: [], look_again=lambda: looked.append(1))
        page = types.SimpleNamespace(running=None, app=types.SimpleNamespace(
            busy=None, mixer=types.SimpleNamespace(busy=lambda: False),
            teleports=types.SimpleNamespace(busy=lambda: False)))
        said = []
        EP.GearPage.setup_depository(page, types.SimpleNamespace(prices=types.SimpleNamespace(post=post)),
                                     lambda *a: said.append(a))
        st = said[0][0]
        self.assertEqual((st.kind, st.picture), (E.WAITING, E.ITEM_PICTURE))
        self.assertIn(E.ITEM_HINT, st.detail)
        self.assertEqual(looked, [1])                                # (the search started)
        self.assertIsNone(page.running)                              # (nothing run)

    def test_the_same_width_with_and_without_the_strip(self):
        # (asked: the bar doesn't get wider when the strip shows: it has that width from the start)
        from imagine_overlay import equip as E
        from imagine_overlay.overlays import gear_sets as GS
        bar, c = self.bar(None, running="Boss")
        bar.pointer_on_me = lambda: False
        idle = bar.size()[0]
        self.assertGreaterEqual(idle, GS.STRIP_W)
        bar.say(E.Status(E.NEEDS, "Open the Item Depository", "Use its NPC or the Remote Item Depository skill."))
        self.assertEqual(bar.size()[0], idle)
        self.assertGreater(bar.below, 0)


class Banner(unittest.TestCase):
    def test_the_unlocked_banner_says_so(self):
        self.assertEqual(SPLASH.UNLOCKED_TEXT, "Preview active. Move overlays to your desired position")
        s = SPLASH.Splash(None, None, text=SPLASH.UNLOCKED_TEXT, sub=SPLASH.UNLOCKED_SUB, dots=False, at_top=True)
        self.assertEqual((s.text, s.dots, s.at_top), (SPLASH.UNLOCKED_TEXT, False, True))


if __name__ == "__main__":
    unittest.main()
