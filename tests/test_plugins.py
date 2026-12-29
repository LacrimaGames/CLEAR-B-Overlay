"""Plugins: which are on, who used what, choosing, the guides due, the restart's command."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import json
import os
import sys
import tempfile
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, hotkeys as HK, plugins as PG, whatsnew as WN


def settings(**kw):
    s = {"characters": {}, PG.CHOSEN: False, PG.ON: [], PG.SEEN: [], PG.DUE: [], PG.KNOWN: list(PG.LATER)}
    s.update(kw)
    return s


class WhatIsOn(unittest.TestCase):
    def test_everything_until_chosen(self):
        for app in (settings(), types.SimpleNamespace(settings={}), types.SimpleNamespace(), None):
            self.assertTrue(all(PG.on(app, k) for k in PG.KEYS))
            self.assertTrue(PG.tool_on(app, "teleport") and PG.kind_on(app, "run") and PG.hotkey_on(app, "teleport3"))

    def test_only_those_chosen(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["bazaar", "teleport"]})
        self.assertEqual(PG.turned_on(s), ["bazaar", "teleport"])
        self.assertTrue(PG.tool_on(s, "prices") and PG.tool_on(s, "teleport"))
        self.assertFalse(PG.tool_on(s, "mixing") or PG.tool_on(s, "lookup"))
        self.assertTrue(PG.tool_on(s, "no such tool"))              # (not a plugin's: always)
        self.assertFalse(PG.kind_on(s, "list") or PG.kind_on(s, "run"))
        self.assertTrue(PG.kind_on(s, "teleport_window"))
        self.assertFalse(PG.part_on(s, "fusion") or PG.part_on(s, "hover_slots"))
        self.assertTrue(PG.part_on(s, "stall_prices"))
        self.assertTrue(PG.hotkey_on(s, "teleport12") and PG.hotkey_on(s, "overlays") and PG.hotkey_on(s, "mute"))
        self.assertFalse(PG.hotkey_on(s, "gearset2") or PG.hotkey_on(s, "lookup_open") or PG.hotkey_on(s, "run"))

    def test_every_hotkey_belongs_somewhere_known(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: []})
        core = {a for a, _, _ in HK.ACTIONS if PG.hotkey_on(s, a)}
        self.assertEqual(core, {"overlays", "mute", "window", "unlock"})

    def test_every_tool_is_a_plugins(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: []})
        self.assertEqual([k for k in A.App.TOOLS if PG.tool_on(s, k)], [])

    def test_the_party_frames_tab_is_combat_overlays_alone(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["combat"]})
        self.assertTrue(PG.overlay_tab_on(s, "party"))
        self.assertTrue(PG.kind_on(s, "callouts"))              # (the banner: a party member is down)
        s = settings(**{PG.CHOSEN: True, PG.ON: ["alerts"]})
        self.assertFalse(PG.overlay_tab_on(s, "party"))
        self.assertFalse(PG.overlay_tab_on(s, "buffs"))
        self.assertTrue(PG.overlay_tab_on(s, "general"))
        self.assertFalse(PG.place_on(s, ("overlays", "list")))
        self.assertTrue(PG.place_on(s, ("callouts",)))
        self.assertFalse(PG.place_on(s, ("runs",)))

    def test_the_settings_are_kept(self):
        kept = A._checked({PG.CHOSEN: True, PG.ON: ["gear"], PG.DUE: ["gear"]}, A.GLOBAL_DEFAULTS)
        self.assertEqual((kept[PG.CHOSEN], kept[PG.ON], kept[PG.DUE]), (True, ["gear"], ["gear"]))


class WhoUsedWhat(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_a_returning_player(self):
        with open(os.path.join(self.dir, "runs.json"), "w", encoding="utf-8") as f:
            json.dump([{}, {}, {}], f)
        hero = {"buff_watch_you": [1, 2], "teleport_places": ["a", "b", "c"], "gear_sets": [{}]}
        s = settings(characters={"Hero": hero}, wishlist=[{"item": 1}], callouts=[{"on": True}])
        why = {p.key: PG.used(p.key, s, self.dir) for p in PG.PLUGINS}
        self.assertEqual(why["combat"], "you watch 2 buffs")
        self.assertEqual(why["teleport"], "3 saved places")
        self.assertEqual(why["gear"], "1 gear set saved")
        self.assertEqual(why["bazaar"], "1 item on your Wishlist")
        self.assertEqual(why["runlog"], "3 runs in your Run Log")
        self.assertEqual(why["alerts"], "callouts are on")
        self.assertIsNone(why["mixing"])
        self.assertIsNone(why["fusion"])
        rows = PG.first_choice(s, returning=True, data_dir=self.dir)
        ticked = [p.key for p, on, _ in rows if on]
        self.assertNotIn("mixing", ticked)
        self.assertIn("teleport", ticked)
        self.assertEqual(dict((p.key, w) for p, _, w in rows)["fusion"], "not used yet")

    def test_switched_off_isnt_used(self):
        s = settings(digi_info=False, tank_search=False, tank_store_button=False)
        self.assertIsNone(PG.used("digitalize", s, self.dir))
        self.assertIsNone(PG.used("tank", s, self.dir))
        self.assertIsNone(PG.used("teleport", s, self.dir))     # (no places)

    def test_a_new_player(self):
        rows = PG.first_choice(settings(), returning=False, data_dir=self.dir)
        self.assertEqual([p.key for p, on, _ in rows if on], list(PG.NEW_PLAYER))


class Choosing(unittest.TestCase):
    def test_the_first_choice(self):
        s = settings()
        PG.choose(s, ["teleport", "combat", "nonsense"], known=["combat"])
        self.assertEqual((s[PG.ON], s[PG.CHOSEN]), (["combat", "teleport"], True))
        self.assertEqual(s[PG.DUE], ["teleport"])                  # (combat: known already)
        self.assertEqual(s[PG.SEEN], ["combat"])

    def test_applying_on_the_tab(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["combat"], PG.SEEN: ["combat", "fusion"]})
        new = PG.choose(s, ["combat", "fusion", "mixing"])
        self.assertEqual(new, ["mixing", "fusion"])
        self.assertEqual(s[PG.DUE], ["mixing"])                    # (fusion's guide was seen once)
        PG.choose(s, ["combat"])                                   # (turned off again before its guide)
        self.assertEqual(s[PG.DUE], [])

    def test_guides_done(self):
        s = settings(**{PG.DUE: ["teleport", "fusion"]})
        PG.guide_done(s, ["teleport"])
        self.assertEqual((s[PG.DUE], s[PG.SEEN]), (["fusion"], ["teleport"]))


class ALaterPlugin(unittest.TestCase):
    """The Game clock came after players had chosen: on once where Combat overlays is on."""

    def before(self, *on):
        s = settings(**{PG.CHOSEN: True, PG.ON: list(on)})
        del s[PG.KNOWN]                                      # (settings from a version without it)
        return s

    def test_on_beside_combat_overlays(self):
        s = self.before("combat", "bazaar")
        self.assertTrue(PG.on(s, "clock") and PG.kind_on(s, "clock") and PG.overlay_tab_on(s, "clock"))
        self.assertEqual(s[PG.ON], ["combat", "marker", "range", "colours", "bag", "clock", "bazaar"])
        self.assertEqual(s[PG.DUE], [])                      # (the "This is new:" tour shows it)

    def test_not_without_them(self):
        s = self.before("bazaar")
        self.assertFalse(PG.on(s, "clock"))
        self.assertEqual(s[PG.ON], ["bazaar"])

    def test_turned_off_it_stays_off(self):
        s = self.before("combat")
        self.assertTrue(PG.on(s, "clock"))
        PG.choose(s, ["combat"])
        self.assertFalse(PG.on(s, "clock"))
        kept = A._checked(dict(s), A.GLOBAL_DEFAULTS)        # (saved and read again)
        self.assertFalse(PG.on(kept, "clock"))
        self.assertTrue(PG.on(kept, "combat"))

    def test_combat_overlays_turned_on_later_does_not_bring_it(self):
        s = self.before("bazaar")
        PG.choose(s, ["combat", "bazaar"])
        self.assertFalse(PG.on(s, "clock"))

    def test_the_older_split_too(self):
        s = self.before("combat", "dungeons")
        self.assertEqual(PG.turned_on(s), ["combat", "marker", "range", "colours", "bag", "clock", "guide", "quests", "runlog"])

    def test_bag_and_recap_stay_with_who_had_them(self):
        """They were parts of Combat overlays and Combat alerts, also in the test builds that knew the clock."""
        s = settings(**{PG.CHOSEN: True, PG.ON: ["combat", "alerts"], PG.KNOWN: ["clock"]})
        self.assertEqual(PG.turned_on(s), ["combat", "marker", "range", "colours", "bag", "alerts", "recap"])   # (the clock: turned off before)
        s = settings(**{PG.CHOSEN: True, PG.ON: ["alerts"], PG.KNOWN: ["clock"]})
        self.assertEqual(PG.turned_on(s), ["alerts", "recap"])
        PG.choose(s, ["alerts"])
        self.assertEqual(PG.turned_on(s), ["alerts"])                                # (off is off)

    def test_bag_and_recap_run_on_their_own(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["bag"]})
        self.assertTrue(PG.kind_on(s, "bag") and PG.kind_on(s, "supplies") and PG.overlay_tab_on(s, "bag"))
        self.assertTrue(PG.kind_on(s, "callouts"))              # (its banner: into a dungeon low on supplies)
        self.assertFalse(PG.kind_on(s, "recap") or PG.overlay_tab_on(s, "recap") or PG.tool_on(s, "callouts"))
        s = settings(**{PG.CHOSEN: True, PG.ON: ["recap"]})
        self.assertTrue(PG.kind_on(s, "recap") and PG.overlay_tab_on(s, "recap"))
        self.assertFalse(PG.kind_on(s, "callouts") or PG.kind_on(s, "bag") or PG.overlay_tab_on(s, "party"))
        s = settings(**{PG.CHOSEN: True, PG.ON: ["combat", "alerts"]})
        self.assertFalse(any(PG.kind_on(s, k) for k in ("bag", "supplies", "recap")))

    def test_the_target_marker_and_skill_range_go_with_combat_overlays(self):
        known = ["clock", "bag", "recap", "enemies"]                    # (a test build's settings, with it in there)
        s = settings(**{PG.CHOSEN: True, PG.ON: ["combat"], PG.KNOWN: list(known)})
        self.assertEqual(PG.turned_on(s), ["combat", "marker", "range", "colours"])
        PG.choose(s, ["combat"])
        self.assertFalse(PG.on(s, "marker") or PG.kind_on(s, "marker") or PG.overlay_tab_on(s, "marker"))
        s = settings(**{PG.CHOSEN: True, PG.ON: ["bazaar"], PG.KNOWN: list(known)})
        self.assertEqual(PG.turned_on(s), ["bazaar"])
        PG.choose(s, ["marker"])                                        # (without Combat overlays)
        self.assertTrue(PG.kind_on(s, "marker") and PG.place_on(s, ("overlays", "marker")))
        self.assertFalse(PG.kind_on(s, "target") or PG.overlay_tab_on(s, "target") or PG.kind_on(s, "skill_range"))
        self.assertIn("marker", PG.NEW_PLAYER)

    def test_skill_colours_come_to_who_had_skill_range_in_a_test_build(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["combat", "range"], PG.KNOWN: ["clock", "bag", "recap", "enemies", "marker", "range"]})
        self.assertEqual(PG.turned_on(s), ["combat", "range", "colours"])     # (the marker: turned off before)
        PG.choose(s, ["combat", "range"])
        self.assertEqual(PG.turned_on(s), ["combat", "range"])

    def test_the_window_on_the_skill_bar_is_for_both(self):
        for keys, there in ((["range"], True), (["colours"], True), (["range", "colours"], True), (["combat"], False)):
            s = settings(**{PG.CHOSEN: True, PG.ON: keys})
            self.assertEqual(PG.kind_on(s, "skill_range"), there, keys)
            self.assertEqual((PG.overlay_tab_on(s, "skill_range"), PG.overlay_tab_on(s, "skill_colours")),
                             ("range" in keys, "colours" in keys))

    def test_it_runs_on_its_own(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["clock"]})
        self.assertTrue(PG.kind_on(s, "clock") and PG.place_on(s, ("overlays", "clock")))
        self.assertFalse(PG.kind_on(s, "list") or PG.overlay_tab_on(s, "list"))


class TheSplit(unittest.TestCase):
    """Dungeons became Dungeon Guide, Quest Tracker and Run Log: on, seen or due carries over to all three."""

    def test_dungeons_on_means_all_three(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["combat", "dungeons"], PG.SEEN: ["dungeons"],
                        PG.DUE: ["dungeons"]})
        self.assertTrue(all(PG.on(s, k) for k in ("guide", "quests", "runlog")))
        self.assertEqual(s[PG.ON], ["combat", "guide", "quests", "runlog"])
        self.assertEqual(s[PG.SEEN], ["guide", "quests", "runlog"])
        self.assertEqual(s[PG.DUE], ["guide", "quests", "runlog"])
        self.assertNotIn("dungeons", PG.KEYS)

    def test_dungeons_off_stays_off(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["combat"]})
        self.assertFalse(any(PG.on(s, k) for k in ("guide", "quests", "runlog")))

    def test_each_its_own_parts(self):
        s = settings(**{PG.CHOSEN: True, PG.ON: ["quests"]})
        self.assertTrue(PG.tool_on(s, "quests") and PG.kind_on(s, "quests"))
        self.assertFalse(PG.tool_on(s, "guides") or PG.kind_on(s, "guide"))
        self.assertFalse(PG.tool_on(s, "runs") or PG.kind_on(s, "run") or PG.hotkey_on(s, "run"))

    def test_the_game_is_looked_at_only_for_those_on(self):
        from imagine_overlay.buffs import overlay as O
        looked = []
        part = lambda name: types.SimpleNamespace(kind=name, look=lambda: looked.append(name))
        o = types.SimpleNamespace(app=types.SimpleNamespace(settings=settings(**{PG.CHOSEN: True, PG.ON: ["guide"]})),
                                  dungeon_guide=part("guide"), quest_panel=part("quests"),
                                  client=types.SimpleNamespace(label=lambda: "x"))
        O.BuffOverlay.look_for_dungeon(o)
        self.assertEqual(looked, ["guide"])


class EveryGuide(unittest.TestCase):
    def test_each_plugin_has_one_and_its_places_are_its_own(self):
        self.assertEqual(set(PG.GUIDES), set(PG.KEYS))
        for key, steps in PG.GUIDES.items():
            only = settings(**{PG.CHOSEN: True, PG.ON: [key]})
            for where, spots, title, text in steps:
                self.assertTrue(PG.place_on(only, where), (key, title))
                for name in spots:
                    self.assertTrue(name.split(":")[0] in ("tool", "ovtab", "tab") or name == "digi"
                                    or name in WN.SPOTS, name)

    def test_the_tour_has_the_plugins_tab(self):
        self.assertIn("plugins", WN.SPOTS)
        self.assertTrue(any(s[1] == ("plugins",) for s in WN.STEPS))


class Restart(unittest.TestCase):
    def test_the_command_waits_for_this_copy(self):
        cmd = PG.restart_command(pid=1234)
        self.assertTrue(cmd[-3:] == [PG.AFTER, "1234", PG.SHOW])
        self.assertTrue(cmd[1].endswith("run.pyw"))
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", r"C:\x\CLEAR-B.exe"):
            self.assertEqual(PG.restart_command(pid=7), [r"C:\x\CLEAR-B.exe", PG.AFTER, "7", PG.SHOW])

    def test_reading_it_back(self):
        self.assertEqual(PG.waited_for([PG.AFTER, "55", PG.SHOW]), (55, True))
        self.assertEqual(PG.waited_for([]), (None, False))
        self.assertEqual(PG.waited_for([PG.AFTER, "x"]), (None, False))

    def test_not_while_something_runs(self):
        app = types.SimpleNamespace(busy=None, storing=None, mixer=None, teleports=None, gear=None, ui_fixer=None)
        self.assertIsNone(A.App.why_not_restart(app))
        app.mixer = types.SimpleNamespace(busy=lambda: True)
        self.assertIn("Auto Mixing", A.App.why_not_restart(app))
        app.mixer, app.gear = None, types.SimpleNamespace(running=object())
        self.assertIn("Gear Swapper", A.App.why_not_restart(app))
        restarted = []
        app.restart = lambda: restarted.append(1)
        app.why_not_restart = lambda: A.App.why_not_restart(app)
        app.settings = settings(**{PG.CHOSEN: True, PG.ON: list(PG.KEYS)})
        app.save_settings = lambda: None
        self.assertIn("wait", A.App.apply_plugins(app, ["combat"]))
        self.assertEqual((restarted, app.settings[PG.ON]), ([], list(PG.KEYS)))     # (nothing changed)
        app.gear = None
        app.open_work = lambda: "A debug recording is running"       # (work the restart would lose)
        self.assertIn("finish it first", A.App.apply_plugins(app, ["combat"]))
        self.assertEqual(restarted, [])
        app.open_work = lambda: None
        self.assertIsNone(A.App.apply_plugins(app, ["combat"]))
        self.assertEqual((restarted, app.settings[PG.ON]), ([1], ["combat"]))


class TheTab(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        from imagine_overlay import theme as T
        T.setup(self.root)

    def page(self, on):
        from imagine_overlay.plugins_page import PluginsPage
        applied, guided = [], []
        app = types.SimpleNamespace(settings=settings(**{PG.CHOSEN: True, PG.ON: on}),
                                    apply_plugins=lambda keys: applied.append(keys) or None,
                                    _plugin_guides=lambda keys, remember=True: guided.append(keys))
        return PluginsPage(app, self.root), applied, guided

    def test_changes_wait_for_apply(self):
        page, applied, _ = self.page(["combat", "bazaar"])
        self.assertEqual(page.changes(), [])
        page.toggle("teleport")
        page.toggle("bazaar")
        self.assertEqual(page.changes(), [("Bazaar Checker", "off"), ("Teleporter", "on")])
        self.assertIn("2 pending changes: Bazaar Checker off, Teleporter on.", page.bar_text.cget("text"))
        self.assertEqual(page.cards["teleport"]["pill"].cget("text"), "On after Apply")
        self.assertEqual(page.cards["teleport"]["button"].cget("text"), "Undo")
        page.apply()
        self.assertEqual(applied, [["combat", "teleport"]])

    def test_undo(self):
        page, applied, _ = self.page(["combat"])
        page.toggle("fusion")
        page.toggle("fusion")
        self.assertEqual(page.changes(), [])
        page.toggle("mixing")
        page.undo_all()
        self.assertEqual(page.changes(), [])
        page.apply()
        self.assertEqual(applied, [])
        self.assertEqual(page.cards["combat"]["pill"].cget("text"), "On")
        self.assertEqual(page.cards["mixing"]["button"].cget("text"), "Turn On")

    def test_why_it_cant_now(self):
        page, _, _ = self.page(["combat"])
        page.app.apply_plugins = lambda keys: "Auto Mixing is running: wait for it to finish."
        page.toggle("teleport")
        page.apply()
        self.assertIn("Auto Mixing", page.status.cget("text"))


class TheFirstStartsWindow(unittest.TestCase):
    """Taller than a small laptop's screen, its buttons would be out of reach: the list of plugins
    scrolls then, between the title and the buttons."""

    def window(self, screen, returning=False):
        from imagine_overlay import plugins_page as PP, theme as T
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        T.setup(root)
        app = types.SimpleNamespace(root=root, settings=settings())
        with mock.patch.object(PP, "work_area", lambda w: screen):
            first = PP.FirstStart(app, returning)
        first.win.update()
        canvas, bar = first.list.winfo_children()[:2]
        return first, first.win.winfo_height() + first.TITLE_BAR, canvas, bar

    def test_a_big_screen_shows_every_plugin(self):
        first, height, canvas, bar = self.window((0, 0, 1920, 2000))
        self.assertFalse(bar.winfo_ismapped())
        self.assertEqual(canvas.yview(), (0.0, 1.0))

    def test_a_small_laptop_scrolls_them(self):
        for returning, screen in ((False, (0, 0, 1366, 728)), (False, (0, 0, 1093, 574)), (True, (0, 40, 1093, 534))):
            with self.subTest(screen=screen, returning=returning):
                first, height, canvas, bar = self.window(screen, returning)
                self.assertLessEqual(height, screen[3])
                self.assertGreaterEqual(first.win.winfo_y(), screen[1])       # (not under a taskbar at the top)
                self.assertTrue(bar.winfo_ismapped())
                canvas.yview_moveto(1)
                self.assertEqual(canvas.yview()[1], 1.0)                      # (down to the last plugin)
                buttons = [w for f in first.win.winfo_children() for w in f.winfo_children()
                           if w.winfo_class() == "TButton"]
                self.assertEqual(len(buttons), 2)
                for b in buttons:
                    self.assertLessEqual(b.winfo_rooty() + b.winfo_height(),
                                         first.win.winfo_rooty() + first.win.winfo_height())

    def test_what_is_ticked_out_of_sight_counts(self):
        first, *_ = self.window((0, 0, 1366, 728))
        first.vars["digitalize"].set(True)                                    # (the last one: scrolled to)
        first.chosen()
        self.assertEqual(first.result, [k for k in PG.KEYS if k in PG.NEW_PLAYER + ("digitalize",)])


class TheGuide(unittest.TestCase):
    """One guide for several plugins: a plugin at a time; done ones aren't due any more."""

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        from imagine_overlay import theme as T
        T.setup(self.root)
        self.shown = []
        s = settings(**{PG.CHOSEN: True, PG.ON: ["bag", "mixing", "fusion"], PG.DUE: ["bag", "mixing", "fusion"]})
        self.app = types.SimpleNamespace(root=self.root, settings=s, save_settings=lambda: None, tour=None)
        from imagine_overlay import plugins_page as PP
        for name in ("_place_card", "_pulse"):                 # (the card stays hidden: no window shows)
            patcher = mock.patch.object(PP.PluginTour, name, lambda self: None)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(PP.PluginTour, "_show", lambda tour, step: self.shown.append(step[0]) or True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.PP = PP

    def test_a_plugin_at_a_time(self):
        tour = self.PP.PluginTour(self.app, ["bag", "mixing", "fusion"])
        self.app.tour = tour
        self.assertEqual(self.shown, ["bag"])
        tour.next()
        self.assertEqual(self.app.settings[PG.DUE], ["bag", "mixing", "fusion"])      # (one step left)
        tour.next()
        self.assertEqual(self.app.settings[PG.DUE], ["mixing", "fusion"])      # (the bag's two steps: done)
        tour.skip_plugin()
        self.assertEqual(self.shown, ["bag", "bag", "mixing", "fusion"])
        self.assertEqual(self.app.settings[PG.DUE], ["fusion"])
        tour.next()
        self.assertEqual(self.app.settings[PG.DUE], [])
        self.assertIsNone(self.app.tour)

    def test_skip_all(self):
        tour = self.PP.PluginTour(self.app, ["bag", "mixing"])
        tour.skip()
        self.assertEqual(self.app.settings[PG.DUE], ["fusion"])

    def test_show_its_guide_isnt_remembered(self):
        tour = self.PP.PluginTour(self.app, ["fusion"], remember=False)
        tour.next()
        self.assertEqual(self.app.settings[PG.DUE], ["bag", "mixing", "fusion"])


if __name__ == "__main__":
    unittest.main()
