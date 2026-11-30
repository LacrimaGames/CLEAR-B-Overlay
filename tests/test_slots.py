"""Two character slots: a third character gets no overlays and no features (slots.py)."""
import copy
import types
import unittest

from imagine_overlay import app as A, slots as SL


def chars(**seen):
    return {name: {"last_seen": t} for name, t in seen.items()}


class WhoHasASlot(unittest.TestCase):
    def test_two_slots(self):
        self.assertEqual(SL.SLOTS, 2)

    def test_free_slots_take_new_characters(self):
        self.assertTrue(SL.allowed({}, "Hero"))
        self.assertTrue(SL.allowed(chars(Hero=5), "Other"))
        self.assertFalse(SL.allowed(chars(Hero=5, Other=6), "Third"))
        self.assertFalse(SL.allowed({}, None))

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
        app.settings = {"characters": registered, "new_character": copy.deepcopy(A.CHARACTER_DEFAULTS)}
        app.saved = []
        app.save_settings = lambda: app.saved.append(1)
        app.clients = {}
        return app

    def test_a_free_slot_registers(self):
        app = self.app(chars(Hero=5))
        app.char_settings("Other")
        self.assertEqual(set(app.settings["characters"]), {"Hero", "Other"})

    def test_a_third_isnt_kept(self):
        app = self.app(chars(Hero=5, Other=6))
        s = app.char_settings("Third")
        self.assertEqual(set(app.settings["characters"]), {"Hero", "Other"})
        self.assertEqual(app.saved, [])
        s["level"] = 99                              # its throwaway settings change nothing
        self.assertNotIn("Third", app.settings["characters"])

    def test_the_sidebar_shows_the_registered_only(self):
        app = self.app(chars(Hero=5, Other=6))
        app.clients = {1: types.SimpleNamespace(name="Third"), 2: types.SimpleNamespace(name="Hero")}
        names, live = A.App._names(app)
        self.assertEqual(names, ["Hero", "Other"])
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
        app = self.app(chars(Hero=5, Other=6))
        app.slots_asked, app.slots_window, opened = set(), None, []
        real = SL.SlotsWindow
        SL.SlotsWindow = lambda a, newcomer=None: opened.append(newcomer) or "window"
        self.addCleanup(setattr, SL, "SlotsWindow", real)
        A.App._no_slot(app, "Third")
        app.slots_window = None
        A.App._no_slot(app, "Third")
        self.assertEqual(opened, ["Third"])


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
        self.assertIn("Busy", client.kits_note[0])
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
        app = self.app(chars(Hero=300, Other=200), live=("Hero", "Third"))
        w = SL.SlotsWindow(app, "Third")
        self.assertIn("community guidelines", SL.RULE)
        w.delete("Other")
        self.assertEqual(set(app.settings["characters"]), {"Hero", "Third"})
        self.assertFalse(w.top.winfo_exists())

    def test_too_many_closes_at_two(self):
        app = self.app(chars(A=1, B=2, Hero=300, Other=200))
        w = SL.SlotsWindow(app)
        w.delete("A")
        self.assertTrue(w.top.winfo_exists())          # three left: still asking
        w.delete("B")
        self.assertFalse(w.top.winfo_exists())
        self.assertEqual(set(app.settings["characters"]), {"Hero", "Other"})

    def test_dont_register_changes_nothing(self):
        app = self.app(chars(Hero=300, Other=200), live=("Third",))
        w = SL.SlotsWindow(app, "Third")
        w.close()
        self.assertEqual(set(app.settings["characters"]), {"Hero", "Other"})


if __name__ == "__main__":
    unittest.main()
