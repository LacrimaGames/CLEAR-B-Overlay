"""Character slots: four registered at most, two of them active; the others locked (slots.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import types
import unittest

from imagine_overlay import app as A, slots as SL


def chars(**seen):
    return {name: {"last_seen": t} for name, t in seen.items()}


class WhoHasASlot(unittest.TestCase):
    def test_two_active_of_four(self):
        self.assertEqual((SL.SLOTS, SL.MOST), (2, 4))

    def test_free_slots_take_new_characters(self):
        self.assertTrue(SL.allowed({}, "Hero"))
        self.assertTrue(SL.allowed(chars(Hero=5), "Other"))
        self.assertFalse(SL.allowed(chars(Hero=5, Other=6), "Third"))   # registered, but locked
        self.assertFalse(SL.allowed({}, None))

    def test_the_chosen_two_are_active(self):
        c = chars(Hero=1, Other=2, Third=3, Fourth=4)
        active = ["Hero", "Third"]
        self.assertTrue(SL.allowed(c, "Hero", active=active))
        self.assertFalse(SL.allowed(c, "Fourth", active=active))          # played last, but locked
        self.assertTrue(SL.allowed(c, "Third", live={"Third"}, active=active))
        self.assertFalse(SL.allowed(c, "Fifth", active=["Hero"]))         # all four places taken

    def test_making_one_active_locks_another(self):
        active = ["Hero", "Other"]
        with self.assertRaises(ValueError):
            SL.make_active(active, "Third")                               # which one to lock?
        self.assertTrue(SL.make_active(active, "Third", instead="Hero"))
        self.assertEqual(active, ["Other", "Third"])
        self.assertTrue(SL.lock(active, "Other"))
        self.assertTrue(SL.make_active(active, "Hero"))                    # a free slot: no question
        self.assertEqual(active, ["Third", "Hero"])

    def test_the_two_played_last_keep_theirs(self):
        c = chars(Old=10, Hero=300, Other=200)
        self.assertEqual(SL.in_slots(c), {"Hero", "Other"})
        self.assertFalse(SL.allowed(c, "Old"))
        self.assertFalse(SL.allowed(c, "Old", live={"Old"}))     # logging in doesn't win a slot back
        self.assertTrue(SL.allowed(c, "Hero"))

    def test_never_seen_ones_logged_in_first(self):
        c = chars(Alpha=0, Beta=0, Hero=0)          # settings from before slots
        self.assertEqual(SL.in_slots(c, live={"Hero"}), {"Hero", "Alpha"})
        self.assertEqual(SL.in_slots(c, live={"Hero", "Beta"}), {"Hero", "Beta"})

    def test_seen_is_written_once_a_minute(self):
        s = {"last_seen": 0}
        self.assertTrue(SL.seen(s, now=1000))
        self.assertFalse(SL.seen(s, now=1030))
        self.assertTrue(SL.seen(s, now=1060))
        self.assertEqual(s["last_seen"], 1060)


class NoThirdIsRegistered(unittest.TestCase):
    def app(self, registered):
        app = A.App.__new__(A.App)
        app.settings = {"characters": registered, "new_character": copy.deepcopy(A.CHARACTER_DEFAULTS),
                        "active_characters": sorted(SL.in_slots(registered))}
        app.saved = []
        app.save_settings = lambda: app.saved.append(1)
        app.clients = {}
        return app

    def test_a_free_slot_registers(self):
        app = self.app(chars(Hero=5))
        app.char_settings("Other")
        self.assertEqual(set(app.settings["characters"]), {"Hero", "Other"})

    def test_a_third_is_kept_locked(self):
        app = self.app(chars(Hero=5, Other=6))
        app.char_settings("Third")
        self.assertIn("Third", app.settings["characters"])
        self.assertEqual(app.settings["active_characters"], ["Hero", "Other"])
        self.assertTrue(app.is_locked("Third"))

    def test_a_fifth_isnt_kept(self):
        app = self.app(chars(Hero=5, Other=6, Third=7, Fourth=8))
        s = app.char_settings("Fifth")
        self.assertEqual(app.saved, [])
        s["level"] = 99                              # its throwaway settings change nothing
        self.assertNotIn("Fifth", app.settings["characters"])

    def test_a_new_one_takes_a_free_active_slot(self):
        app = self.app(chars(Hero=5))
        app.char_settings("Other")
        self.assertEqual(app.settings["active_characters"], ["Hero", "Other"])

    def test_locking_and_making_active(self):
        app = self.app(chars(Hero=5, Other=6, Third=7))
        app.settings["active_characters"] = ["Hero", "Other"]
        app._refresh_view = app._layout = lambda: None
        app.lock_character("Hero")
        self.assertTrue(app.is_locked("Hero"))
        app.set_active("Third")
        app.set_active("Hero", instead="Other")
        self.assertEqual(app.settings["active_characters"], ["Third", "Hero"])
        self.assertTrue(app.is_locked("Other"))

    def test_the_sidebar_shows_the_registered_only(self):
        app = self.app(chars(Hero=5, Other=6))
        app.settings["characters"].update(chars(A=1, B=2))
        app.clients = {1: types.SimpleNamespace(name="Third"), 2: types.SimpleNamespace(name="Hero")}
        names, live = A.App._names(app)
        self.assertEqual(names, ["Hero", "A", "B", "Other"])
        self.assertEqual(live, {"Third", "Hero"})

    def test_a_locked_client_isnt_handed_out(self):
        app = self.app(chars(Old=1, Hero=300, Other=200))
        old = types.SimpleNamespace(name="Old")
        app.clients = {1: old}
        self.assertIsNone(app._client_of("Old"))     # repair, mixing, unlock, picture: nothing
        self.assertIs(app._client_of("Old", locked_too=True), old)

    def test_a_locked_client_gets_no_overlays(self):
        app = self.app(chars(Old=1, Hero=300, Other=200))
        hidden = []
        client = types.SimpleNamespace(
            name="Old", label=lambda: "Old",
            repair=types.SimpleNamespace(hide=lambda: hidden.append("repair"),
                                         follow=lambda: self.fail("its repair button followed")),
            buffs=types.SimpleNamespace(_hide=lambda: hidden.append("buffs"),
                                        tick=lambda: self.fail("its overlays were drawn")))
        app.clients = {1: client}
        app.update_events = app.events = __import__("queue").Queue()
        app.tray, app.closing, app.portrait_at = None, True, 1e18
        A.App.poll(app)
        self.assertEqual(hidden, ["repair", "buffs"])

    def test_a_newcomer_is_told_once(self):
        app = self.app(chars(Hero=5, Other=6, A=1, B=2))         # (all four places taken)
        app.slots_asked, app.slots_window, opened = set(), None, []
        real = SL.SlotsWindow
        SL.SlotsWindow = lambda a, newcomer=None: opened.append(newcomer) or "window"
        self.addCleanup(setattr, SL, "SlotsWindow", real)
        A.App._no_slot(app, "Third")
        app.slots_window = None
        A.App._no_slot(app, "Third")
        self.assertEqual(opened, ["Third"])

    def test_a_new_one_with_room_is_registered_locked_without_a_window(self):
        app = self.app(chars(Hero=5, Other=6))
        app.settings["active_characters"] = ["Hero", "Other"]
        app.slots_asked, app.slots_window, opened = set(), None, []
        app._refresh_view = lambda: None
        real = SL.SlotsWindow
        SL.SlotsWindow = lambda a, newcomer=None: opened.append(newcomer) or "window"
        self.addCleanup(setattr, SL, "SlotsWindow", real)
        A.App._no_slot(app, "Mixer")
        self.assertEqual(opened, [])
        self.assertIn("Mixer", app.settings["characters"])
        self.assertTrue(app.is_locked("Mixer"))

    def test_a_locked_one_logging_in_opens_no_window(self):
        app = self.app(chars(Hero=5, Other=6, Third=7))
        app.settings["active_characters"] = ["Hero", "Other"]
        app.slots_asked, app.slots_window, opened, views = set(), None, [], []
        app._refresh_view = lambda: views.append(1)
        real = SL.SlotsWindow
        SL.SlotsWindow = lambda a, newcomer=None: opened.append(newcomer) or "window"
        self.addCleanup(setattr, SL, "SlotsWindow", real)
        A.App._no_slot(app, "Third")
        self.assertEqual(opened, [])                 # (the app shows it as locked)
        self.assertEqual(views, [1])

    def test_the_locked_page_offers_to_swap_it_in(self):
        import tkinter as tk
        from tkinter import ttk
        from imagine_overlay import theme as T
        root = tk.Tk()
        root.withdraw()
        T.setup(root)
        self.addCleanup(root.destroy)
        app = self.app(chars(Hero=5, Other=6, Third=7))
        app.settings["active_characters"] = ["Hero", "Other"]
        app.empty = tk.Label(root)
        A.App._show_locked(app, "Third")
        buttons = [w.cget("text") for w in app.locked_page.winfo_children() if isinstance(w, ttk.Button)]
        self.assertEqual(buttons, ["Activate Third and lock Hero", "Activate Third and lock Other"])

    def test_settings_from_before_start_with_the_two_played_last_active(self):
        import json
        import os
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "settings.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"characters": {"Old": {"last_seen": 1}, "Hero": {"last_seen": 300},
                                      "Other": {"last_seen": 200}}, "new_character": {}}, f)
        real = A.SETTINGS_PATH
        A.SETTINGS_PATH = path
        self.addCleanup(setattr, A, "SETTINGS_PATH", real)
        s = A.load_settings()
        self.assertEqual(s["active_characters"], ["Hero", "Other"])
        self.assertTrue(s["active_chosen"])


class KitsFromTheDurabilityList(unittest.TestCase):
    def app(self, busy=None):
        started, said = [], []
        app = types.SimpleNamespace(busy=busy, allowed=lambda n: True, settings={"characters": {}},
                                    mixer=types.SimpleNamespace(busy=lambda: False),
                                    teleports=types.SimpleNamespace(busy=lambda: False),
                                    char_settings=lambda n: {"kits_most": 5, "kits_use_hyper": False},
                                    work_kits=lambda c, s: started.append(s), clients={})
        app._kits_said = lambda c, text, result=False: A.App._kits_said(app, c, text, result)
        client = types.SimpleNamespace(name="Hero", label=lambda: "Hero",
                                       repair=types.SimpleNamespace(say=lambda t, result=False: said.append(t),
                                                                    draw=lambda: None))
        app.clients = {1: client}
        return app, client, started, said

    def test_it_starts_the_kits_and_the_line_says_so(self):
        app, client, started, said = self.app()
        A.App.start_kits(app, client, from_list=True)
        import time
        time.sleep(0.05)
        self.assertIs(app.busy, client)
        self.assertEqual(len(started), 1)
        self.assertEqual(client.kits_note[0], "Using kits, hands off...")

    def test_not_while_something_else_runs(self):
        other = types.SimpleNamespace(label=lambda: "Other")
        app, client, started, said = self.app(busy=other)
        A.App.start_kits(app, client, from_list=True)
        self.assertEqual(started, [])
        self.assertIn("Wait for", client.kits_note[0])
        self.assertFalse(client.kits_from_list)


class TheSlotsWindow(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from imagine_overlay import theme as T
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)

    def app(self, registered, live=()):
        app = types.SimpleNamespace(root=self.root, settings={"characters": registered, "dashboard_theme": "clean"},
                                    clients={i: types.SimpleNamespace(name=n) for i, n in enumerate(live)},
                                    deleted=[], views=[])
        app.slots_window = None

        def delete(name, parent=None):
            app.deleted.append(name)
            registered.pop(name)
            return True
        app._delete_character = delete
        app.char_settings = lambda n: registered.setdefault(n, {"last_seen": 0})
        app._refresh_view = lambda: app.views.append(1)
        app._layout = lambda: None
        return app

    def test_freeing_a_slot_registers_the_newcomer(self):
        app = self.app(chars(Hero=300, Other=200, A=1, B=2), live=("Hero", "Fifth"))
        w = SL.SlotsWindow(app, "Fifth")
        self.assertIn("community guidelines", SL.RULE)
        self.assertIn("community guidelines", SL.THIRD_CLIENT)
        w.delete("A")
        self.assertEqual(set(app.settings["characters"]), {"Hero", "Other", "B", "Fifth"})
        self.assertFalse(w.top.winfo_exists())

    def test_too_many_closes_at_four(self):
        app = self.app(chars(A=1, B=2, C=3, D=4, Hero=300, Other=200))
        w = SL.SlotsWindow(app)
        w.delete("A")
        self.assertTrue(w.top.winfo_exists())          # five left: still asking
        w.delete("B")
        self.assertFalse(w.top.winfo_exists())
        self.assertEqual(set(app.settings["characters"]), {"C", "D", "Hero", "Other"})

    def test_dont_register_changes_nothing(self):
        app = self.app(chars(Hero=300, Other=200, A=1, B=2), live=("Fifth",))
        w = SL.SlotsWindow(app, "Fifth")
        w.close()
        self.assertEqual(set(app.settings["characters"]), {"Hero", "Other", "A", "B"})


if __name__ == "__main__":
    unittest.main()
