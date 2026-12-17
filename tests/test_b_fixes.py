"""The ground check's bugs (B): each fix, without a window on screen."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import logging
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, i18n as L, plugins as PG, whatsnew as WN


def bare_app(**attrs):
    app = A.App.__new__(A.App)
    app.__dict__.update(attrs)
    return app


class Numbers(unittest.TestCase):
    def test_zero_only_where_it_means_something(self):                     # B5
        self.assertEqual(A.number("0", 7, units=False), 7)
        self.assertEqual(A.number("0", 7, units=False, zero=True), 0)
        self.assertEqual(A.number("-1", 7, units=False, zero=True), 7)
        self.assertEqual(A.ZERO_OK, {"target_range", "bag_warn"})


class Hotkeys(unittest.TestCase):
    def test_a_refused_key_set_to_none_is_no_longer_named(self):          # B3
        notes = []
        app = bare_app(settings={"hotkeys_on": True, "hotkeys": {"repair": [2, 0x4B, "Ctrl+K"]}},
                       hotkey_listening=None, hotkeys_refused=["repair", "fusion"],
                       hotkeys=types.SimpleNamespace(apply=lambda keys: []),
                       hotkey_status=object(), game_in_front=lambda: False)
        app._show_hotkeys = lambda note="": notes.append(note)
        with mock.patch.object(PG, "hotkey_on", lambda app, a: True):
            app._apply_hotkeys()                                   # (no KeyError for "fusion")
        self.assertEqual(app.hotkeys_refused, ["repair"])
        self.assertTrue(notes[-1].startswith("Windows refused Ctrl+K:"))

    def test_set_gives_up_and_puts_the_keys_back(self):                   # B2
        applied, shown, cancelled = [], [], []

        class Root:
            def unbind_all(self, seq):
                applied.append(("unbind", seq))

            def after_cancel(self, job):
                cancelled.append(job)

        app = bare_app(root=Root(), hotkey_listening=("repair", "b"), hotkey_timeout="job", hotkey_status=object())
        app._show_hotkeys = lambda note="": shown.append(note)
        app._apply_hotkeys = lambda: applied.append("apply")
        app._cancel_hotkey_listening()
        self.assertIsNone(app.hotkey_listening)
        self.assertEqual(cancelled, ["job"])
        self.assertIn(("unbind", "<KeyPress>"), applied)
        self.assertEqual(applied[-1], "apply")                      # (the old keys registered again)
        app._cancel_hotkey_listening()                              # (not listening: nothing)
        self.assertEqual(applied.count("apply"), 1)


class Language(unittest.TestCase):
    def test_back_to_the_running_language_asks_nothing(self):             # B19
        notes = []
        app = bare_app(settings={L.SETTING: "es"}, v_language=types.SimpleNamespace(get=lambda: "English"),
                       language_note=types.SimpleNamespace(configure=lambda **k: notes.append(k["text"])))
        app.save_settings = lambda: None
        with mock.patch.object(A.messagebox, "askyesno", lambda *a, **k: self.fail("asked")):
            app._pick_language()
        self.assertEqual(app.settings[L.SETTING], "en")
        self.assertEqual(notes, [""])


class UpdateWindowClosed(unittest.TestCase):
    def test_the_update_still_installs_after_later(self):                 # B4
        quit_ = []
        app = types.SimpleNamespace(dialog=None, quit=lambda: quit_.append(True))
        d = A.UpdateDialog.__new__(A.UpdateDialog)
        d.app = app
        d.top = types.SimpleNamespace(winfo_exists=lambda: 0)       # (closed: Later, ×)
        d.status = types.SimpleNamespace(configure=lambda **k: self.fail("a closed window was changed"))
        app.dialog = d
        d.event("say", "Downloading... 50%")
        d.event("installed")
        self.assertEqual(quit_, [True])
        self.assertIsNone(app.dialog)                               # (the hourly check works again)

    def test_a_failed_download_lets_the_hourly_check_try_again(self):
        app = types.SimpleNamespace(dialog=None)
        d = A.UpdateDialog.__new__(A.UpdateDialog)
        d.app, d.top = app, types.SimpleNamespace(winfo_exists=lambda: 0)
        app.dialog = d
        d.event("failed", "no network")
        self.assertIsNone(app.dialog)


class Tours(unittest.TestCase):
    def test_a_tour_that_ends_at_once_isnt_left_running(self):            # B7
        class Over:
            def __init__(self, app, steps, remember):
                self.over = True                                    # (none of its steps could show)

        app = types.SimpleNamespace(tour=None, settings={})
        with mock.patch.object(WN, "Tour", Over):
            self.assertIsNone(WN.start(app, steps=[("1.22.0",)]))
        self.assertIsNone(app.tour)

    def test_the_tour_comes_once_a_run_and_never_with_a_ticket(self):     # B6
        later = []
        root = types.SimpleNamespace(deiconify=lambda: None, lift=lambda: None, focus_force=lambda: None,
                                     after=lambda ms, f: later.append(f))
        app = bare_app(root=root, tour=None, settings={WN.SEEN: "0.0.0", PG.DUE: ["fusion"]})
        app.show_window(tour=False)                                  # (Ctrl+O's ticket)
        self.assertEqual(later, [])
        app.show_window()
        self.assertEqual(len(later), 1)
        app.tour_tried = True                                        # (shown once; then Skip)
        app.show_window()
        self.assertEqual(len(later), 1)

    def test_show_its_guide_clicked_again_waits_once(self):               # B8
        later = []
        app = bare_app(closing=False, tour=object(), root=types.SimpleNamespace(after=lambda ms, f: later.append(f)))
        app._asking_first = lambda: False
        for _ in range(3):
            app._plugin_guides(["fusion"], remember=False)
        app._plugin_guides(["tank"], remember=False)
        self.assertEqual(len(later), 1)                              # (one waiting, not four)
        self.assertEqual(app.guide_waiting, (["tank"], False))       # (the last one asked for)

    def test_returning_players_keep_the_fusion_helper(self):              # B9
        self.assertEqual(PG.used("fusion", {"hotkeys": {"fusion": [2, 0x4A, "Ctrl+J"]}}), "on now")
        self.assertIsNone(PG.used("fusion", {"hotkeys": {}}))


class Overlays(unittest.TestCase):
    def test_the_same_buff_on_you_and_your_partner_counts_down_once_each(self):    # B11
        from imagine_overlay.buffs import overlay as OV, sounds
        from imagine_overlay.buffs.status import Row
        played = []
        o = OV.BuffOverlay.__new__(OV.BuffOverlay)
        o.top = types.SimpleNamespace(after=lambda ms, f: f())
        o.app = types.SimpleNamespace(settings={}, overlays_hidden=lambda: False)
        o.read_at = __import__("time").monotonic()
        o.rows = {"you": [Row(7, "Tarukaja", 3.0, 60.0, "critical")],
                  "partner": [Row(7, "Tarukaja", 3.0, 60.0, "critical")]}
        with mock.patch.object(sounds, "play", lambda kind, path="": played.append(path)):
            for _ in range(4):                                       # (the same second, poll after poll)
                o.count_down({"buff_sounds": {"7": "x.wav"}})
        self.assertEqual(len(played), 6)                             # 3 for you, 3 for the partner: once

    def test_supplies_are_counted_for_the_chime_with_the_badge_off(self):         # B14
        from imagine_overlay import supplies as SU
        badge = SU.SupplyBadge.__new__(SU.SupplyBadge)
        s = {"supplies": [{"item": 339, "want": 5}], "supplies_badge": False}
        badge.settings = lambda: s
        self.assertTrue(badge.watching())
        s.update(supplies_banner=False, supplies_sound=False)
        self.assertFalse(badge.watching())

    def test_a_preview_keeps_each_icon_once(self):                               # B13
        from imagine_overlay import tool_previews as TP
        icon = object()
        p = TP.Preview.__new__(TP.Preview)
        p.app = types.SimpleNamespace(item_icon=lambda item, size: icon)
        p.images = []
        for _ in range(50):
            p.icon(339)
        self.assertEqual(p.icons, {id(icon): icon})
        self.assertEqual(p.images, [])


class Pages(unittest.TestCase):
    def test_the_gear_and_fixer_pages_keep_updating_after_an_error(self):        # B16
        from imagine_overlay import equip_page as EP, ui_fixer_page as UP
        for cls in (EP.GearPage, UP.UiFixerPage):
            later = []
            page = cls.__new__(cls)
            page.frame = types.SimpleNamespace(after=lambda ms, f: later.append(f))
            page._poll = lambda: 1 / 0
            logging.disable(logging.CRITICAL)
            try:
                page.poll()
            finally:
                logging.disable(logging.NOTSET)
            self.assertEqual(later, [page.poll], cls.__name__)

    def test_the_item_guard_stops_store_in_tank_directly(self):                 # B20
        from imagine_overlay import item_guard as IG, store_button as SB
        import threading
        button = types.SimpleNamespace(stopping=threading.Event())
        app = types.SimpleNamespace(gear=None, mixer=None, ui_fixer=None, teleports=None,
                                    storing=types.SimpleNamespace(store=button))
        guard = IG.ItemGuard.__new__(IG.ItemGuard)
        guard.app = app
        guard._stop_runs()
        self.assertTrue(button.stopping.is_set())
        SB.stop_run(types.SimpleNamespace())                       # (no run under way: nothing)


if __name__ == "__main__":
    unittest.main()
