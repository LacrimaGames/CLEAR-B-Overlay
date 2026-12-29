"""The "This is new:" tour, the Tools pages' previews, and this update's smaller changes (the Run Log's
end wait, its Finish button, Magnetite, the XP estimate, Choose buffs, the Quest Tracker tab)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import shutil
import sys
import tempfile
import time
import tkinter as tk
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from imagine_overlay import runs as RU, theme as T, tool_previews as TP, whatsnew as WN


class Root(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        T.setup(self.root)


# ---------------------------------------------------------------- the Run Log

class RunLog(unittest.TestCase):
    def test_magnetite_is_not_loot(self):
        run = RU.Run("Hero", "Inside Abaddon", {RU.MAGNETITE: 100, 702: 1}, None, now=0)
        run.feed({RU.MAGNETITE: 565, 702: 3}, None)
        self.assertEqual(run.items, {702: 2})
        self.assertEqual(run.drops, [(702, 2)])

    def test_level_in_only_when_near(self):
        run = RU.Run("Hero", "x", {}, (97, 10, 100), now=0)
        run.xp = 0.001                                       # 0.1 % in 20 minutes: about 330 hours
        self.assertNotIn("level in", RU.RunOverlay._xp_line(run, 1200))
        run.xp = 0.2                                         # 20 % in 20 minutes
        self.assertIn("level in", RU.RunOverlay._xp_line(run, 1200))

    def test_the_wait_before_a_run_ends(self):
        self.assertEqual(RU.gap_of({}), RU.RUN_GAP)
        self.assertEqual(RU.gap_of({"run_gap": 300}), 300)
        self.assertEqual(RU.gap_of({"run_gap": 2}), 10)           # at least 10 seconds
        self.assertEqual(RU.gap_of({"run_gap": "x"}), RU.RUN_GAP)
        from imagine_overlay import app as A
        self.assertEqual(A.CHARACTER_DEFAULTS["run_gap"], 120)
        from imagine_overlay.buffs import overlay as OV
        self.assertIn("run_gap", [k for k, *_ in OV.SIZES["run"]])

    def test_a_run_ends_after_the_wait(self):
        s = {"run_log": True, "run_gap": 30}
        ended = []
        over = RU.RunOverlay.__new__(RU.RunOverlay)
        zone = [50101]
        client = types.SimpleNamespace(name="Hero", label=lambda: "Hero",
                                       reads=types.SimpleNamespace(zone=lambda: zone[0], inventory=lambda: {0: (702, 1)}))
        over.overlay = types.SimpleNamespace(client=client)
        over.app = types.SimpleNamespace()
        over.settings = lambda: s
        over.read_at, over.where = -1e9, None
        over.run = RU.Run("Hero", "Somewhere", {702: 1}, None)
        over.run.area = 0
        over.finish = lambda: ended.append(1) or setattr(over, "run", None)
        from unittest import mock
        with mock.patch.object(RU.Z, "area", lambda z: 1 if z == 1 else 60), \
                mock.patch.object(RU.world, "xp", lambda c: None):
            zone[0] = 1                                   # out of the dungeons
            over.tick()
            self.assertEqual(ended, [])
            over.run.out_since -= 29
            over.read_at = -1e9
            over.tick()
            self.assertEqual(ended, [])
            over.run.out_since -= 2                       # 31 seconds out: it ends
            over.read_at = -1e9
            over.tick()
            self.assertEqual(ended, [1])

    def test_finish_run_now(self):
        over = RU.RunOverlay.__new__(RU.RunOverlay)
        done = []
        over.finish = lambda: done.append("finish")
        over.hide = lambda: done.append("hide")
        over.pressed("finish")
        self.assertEqual(done, ["finish", "hide"])


class ChooseBuffs(unittest.TestCase):
    def test_only_the_buff_overlays_have_it(self):
        from imagine_overlay.buffs import overlay as OV
        self.assertEqual(set(OV.BUFF_KINDS), {"list", "bar", "target", "party", "focus"})
        for kind in ("run", "recap", "bag", "supplies", "quests", "guide", "teleport_window", "gear_sets", "callouts"):
            self.assertNotIn(kind, OV.BUFF_KINDS)


# ---------------------------------------------------------------- the tour

class Tour(Root):
    def test_versions(self):
        self.assertGreater(WN.version_key("1.21.0"), WN.version_key("1.20.9"))
        self.assertGreater(WN.version_key("1.21.0"), WN.version_key(""))
        self.assertEqual(WN.version_key("1.18.1-wine.2")[:3], (1, 18, 1))
        steps = [("1.20.0", ("a",), ("x",), "A", ""), ("1.21.0", ("b",), ("x",), "B", "")]
        self.assertEqual([s[3] for s in WN.pending("", steps)], ["A", "B"])
        self.assertEqual([s[3] for s in WN.pending("1.20.0", steps)], ["B"])
        self.assertEqual(WN.pending("1.21.0", steps), [])
        self.assertEqual([s[3] for s in WN.newest_steps(steps)], ["B"])

    def test_every_step_has_its_place_and_spot(self):
        from imagine_overlay import app as A
        tabs = {k for k, _ in A.App.TOP_TABS} | {k for k, _ in A.App.TOOL_TABS} | {"prices", "tank", "hotkeys"}
        for version, where, spots, title, text in WN.STEPS:
            self.assertIn(where[0], tabs, title)
            for spot in spots:
                self.assertIn(spot, WN.SPOTS, title)
            self.assertTrue(title and text)
        self.assertGreaterEqual(WN.version_key(WN.latest()), WN.version_key(A.__version__))

    def app(self, shown):
        self.root.deiconify()                               # (a window in the tray ends the tour)
        self.root.geometry("300x200+40+40")
        frame = tk.Frame(self.root, width=50, height=20)
        frame.pack()
        saved = []
        app = types.SimpleNamespace(root=self.root, settings={WN.SEEN: ""}, save_settings=lambda: saved.append(1),
                                    _show_tab=lambda key: shown.append(key), _show_overlay_tab=lambda key: shown.append(key),
                                    tour=None, frame=frame)
        return app, saved

    def steps(self):
        WN.SPOTS["test"] = lambda app: app.frame
        WN.SPOTS["gone"] = lambda app: None
        self.addCleanup(WN.SPOTS.pop, "test", None)
        self.addCleanup(WN.SPOTS.pop, "gone", None)
        return [("9.0.0", ("tools",), ("test",), "One", "a"), ("9.0.0", ("overlays", "general"), ("gone",), "Gone", "b"),
                ("9.0.0", ("hotkeys",), ("test",), "Two", "c")]

    def test_next_to_the_end_counts_as_seen(self):
        shown = []
        app, saved = self.app(shown)
        tour = WN.start(app, self.steps())
        self.assertIs(app.tour, tour)
        self.assertEqual(tour.title.cget("text"), "One")
        self.assertEqual(tour.count.cget("text"), "step 1 of 3")       # (as the plugin guides say it: translated)
        tour.next()                                         # (the step whose spot is gone is passed over)
        self.assertEqual(tour.title.cget("text"), "Two")
        self.assertEqual(tour.next_button.cget("text"), "Done")
        tour.next()
        self.assertEqual(app.settings[WN.SEEN], "9.0.0")
        self.assertEqual(saved, [1])
        self.assertIsNone(app.tour)
        self.assertEqual(shown[:2], ["tools", "overlays"])

    def test_skip_shows_it_again_unless_ticked(self):
        app, saved = self.app([])
        WN.start(app, self.steps()).skip()
        self.assertEqual(app.settings[WN.SEEN], "")
        self.assertEqual(saved, [])
        tour = WN.start(app, self.steps())
        tour.v_done.set(True)
        tour.skip()
        self.assertEqual(app.settings[WN.SEEN], "9.0.0")

    def test_show_whats_new_again_remembers_nothing(self):
        app, saved = self.app([])
        tour = WN.start(app, self.steps(), remember=False)
        tour.next()
        tour.next()
        self.assertEqual(app.settings[WN.SEEN], "")
        self.assertEqual(saved, [])

    def test_a_test_build_plays_it_once_more(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        path = os.path.join(folder, WN.AGAIN_FILE)
        app, saved = self.app([])
        steps = self.steps() + [("8.0.0", ("tools",), ("test",), "Old", "d")]
        app.settings[WN.SEEN] = "9.0.0"
        self.assertEqual(WN.again(), "")                                 # (the app itself has no such file)
        self.assertEqual(WN.due(app.settings, steps), [])
        with mock.patch.object(WN, "asset", lambda name: os.path.join(folder, name)):
            self.assertEqual(WN.due(app.settings, steps), [])
            with open(path, "w", encoding="utf-8") as f:
                f.write("test 17\n")
            self.assertEqual([s[3] for s in WN.due(app.settings, steps)], ["One", "Gone", "Two"])
            self.assertEqual([s[3] for s in WN.due({WN.SEEN: "7.0.0"}, steps)], ["One", "Gone", "Two", "Old"])
            WN.start(app, WN.due(app.settings, steps)).skip()            # (Skip: at the next start again)
            self.assertEqual(len(WN.due(app.settings, steps)), 3)
            tour = WN.start(app, WN.due(app.settings, steps))
            tour.next()
            tour.next()
            self.assertEqual((app.settings[WN.SEEN], app.settings[WN.AGAIN]), ("9.0.0", "test 17"))
            self.assertEqual(WN.due(app.settings, steps), [])
            with open(path, "w", encoding="utf-8") as f:
                f.write("test 18")
            self.assertEqual(len(WN.due(app.settings, steps)), 3)

    def test_a_release_never_plays_it_again(self):
        import importlib.util
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        spec = importlib.util.spec_from_file_location("build_exe", os.path.join(root, "tools", "build_exe.py"))
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        os.makedirs(os.path.join(folder, "_internal", "assets"))
        for dist in (os.path.join(root, "dist"), os.path.join(root, "DIST") if os.name == "nt" else os.path.join(root, "dist")):
            with self.assertRaises(SystemExit):
                build.show_tour(folder, "x", dist)
        self.assertEqual(os.listdir(os.path.join(folder, "_internal", "assets")), [])
        with open(build.show_tour(folder, "x", os.path.join(root, "dist-test")), encoding="utf-8") as f:
            self.assertEqual(f.read(), "x")
        self.assertFalse(os.path.exists(os.path.join(root, "assets", WN.AGAIN_FILE)))

    def test_one_tour_at_a_time(self):
        app, _ = self.app([])
        first = WN.start(app, self.steps())
        self.assertIsNone(WN.start(app, self.steps()))
        first.skip()

    def test_the_pulse_frames_it(self):
        app, _ = self.app([])
        self.root.deiconify()
        self.root.geometry("300x200+40+40")
        self.root.update()
        tour = WN.start(app, self.steps())
        self.root.update()
        tour._pulse()
        self.assertTrue(all(e.winfo_manager() == "place" for e in tour.edges))
        tour.skip()


# ---------------------------------------------------------------- the previews

class Previews(Root):
    def test_a_preview_takes_no_clicks(self):
        f = tk.Frame(self.root)
        entry = tk.Entry(f)
        entry.pack()
        TP.block(f)
        self.assertEqual(entry.bindtags()[0], TP.BLOCK)
        self.assertEqual(self.root.bind_class(TP.BLOCK, "<Button>").strip() != "", True)

    def test_its_settings_are_never_saved(self):
        app = types.SimpleNamespace(settings={"bazaar_tab": "listing"}, save_settings=lambda: 1 / 0, current=None,
                                    item_icon=lambda *a: None)
        view = TP.AppView(app)
        view.settings["bazaar_tab"] = "buying"
        view.save_settings()                                # (no error: nothing is saved)
        self.assertEqual(app.settings["bazaar_tab"], "listing")
        self.assertIsNone(view.item_icon(5))               # the rest is the app's

    def test_example_items_by_whole_word(self):
        found = TP.items_named(("Hat",), 30)
        self.assertTrue(all(" Hat" in f" {n}" or n.startswith("Hat") for _, n in found))
        self.assertFalse(any(w in n for _, n in found for w in TP.NOT_THE_ITEM))

    def test_the_fixer_preview_plays(self):
        from imagine_overlay import app as A
        app = types.SimpleNamespace(settings={}, current=None, item_icon=lambda *a: None,
                                    _section=lambda parent, title, sub=None: A.App._section(None, parent, title, sub))
        self.root.deiconify()
        page = tk.Frame(self.root, width=600)
        page.pack(fill="both", expand=True)
        p = TP.FixerPreview(app, page)
        self.root.update()
        p._tick()
        self.assertTrue(p.built and not p.broken)
        p.t0 = time.monotonic() - 1.5                      # after the "crash"
        p._tick()
        self.assertEqual(p.names[0], "Item Depository 1")
        p.t0 = time.monotonic() - 14                       # every box fixed
        p._tick()
        self.assertEqual(p.names[0], FixerPreviewNames[0])


FixerPreviewNames = [n for n, _ in TP.FixerPreview.BOXES]


class QuestTab(Root):
    def test_the_quest_tracker_has_its_own_page(self):
        from imagine_overlay import app as A
        from imagine_overlay.guides import page as PG
        self.assertIn(("quests", "Quest Tracker"), A.App.TOOL_TABS)
        chars = {"Hero": {"quest_tracker": True, "quests_hidden": [5, 6]}}
        app = types.SimpleNamespace(root=self.root, settings={}, save_settings=lambda: None, current="Hero",
                                    char_settings=lambda n: chars[n], item_icon=lambda *a: None,
                                    _section=lambda parent, title, sub=None: A.App._section(None, parent, title, sub))
        page = PG.QuestsPage(app, self.root)
        self.assertIn("2 quests", page.quests_note.cget("text"))
        page.v_quests.set(False)
        page.toggle_quests()
        self.assertFalse(chars["Hero"]["quest_tracker"])
        page.show_quests()
        self.assertEqual(chars["Hero"]["quests_hidden"], [])


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- the class first, the tour after

class ClassFirst(Root):
    """A new character's class (and the character places) come before the tour and the guides,
    and the tour's card stays above the app's window."""

    def app(self, classes=(), plugins=None, picker=None):
        from imagine_overlay import app as A
        settings = {"characters": {"Hero": {"classes": list(classes)}}, WN.SEEN: "", "plugin_guides_due": []}
        if plugins is not None:
            settings.update({"plugins_on": plugins, "plugins_chosen": True})
        later = []
        fake = types.SimpleNamespace(
            settings=settings, class_picker=picker, slots_window=None, closing=False, tour=None,
            clients={1: types.SimpleNamespace(name="Hero")}, allowed=lambda name: True,
            root=types.SimpleNamespace(after=lambda ms, f: later.append(f), state=lambda: "normal",
                                       winfo_viewable=lambda: True))
        fake._asking_first = types.MethodType(A.App._asking_first, fake)
        fake._plugin_guides = lambda *a, **k: None
        fake._whats_new = types.MethodType(A.App._whats_new, fake)
        return A, fake, later

    def test_waits_for_a_class(self):
        A, app, later = self.app()
        self.assertTrue(app._asking_first())
        started = []
        real = WN.start
        WN.start = lambda a: started.append(a)
        try:
            A.App._whats_new(app)
        finally:
            WN.start = real
        self.assertEqual(started, [])
        self.assertEqual(len(later), 1)                      # (it looks again later)

    def test_goes_once_the_class_is_picked(self):
        _, app, _ = self.app(classes=["vanguard"])
        self.assertFalse(app._asking_first())

    def test_waits_while_the_picker_is_open(self):
        _, app, _ = self.app(classes=["vanguard"], picker=object())
        self.assertTrue(app._asking_first())

    def test_no_class_asked_without_combat_overlays(self):
        _, app, _ = self.app(plugins=["bazaar"])
        self.assertFalse(app._asking_first())

    def test_the_card_is_owned_by_the_window(self):
        if sys.platform != "win32":
            self.skipTest("Windows only")
        import ctypes
        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        user32.GetWindow.restype = ctypes.c_void_p
        user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        card = tk.Toplevel(self.root)
        card.withdraw()
        card.overrideredirect(True)
        self.root.update_idletasks()
        WN.keep_above(card, self.root)
        own, owner = (user32.GetAncestor(w.winfo_id(), 2) for w in (card, self.root))
        self.assertEqual(user32.GetWindow(own, 4), owner)    # GW_OWNER
        card.destroy()
