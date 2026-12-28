"""The ground check's UX items (D): each fix, without a window on screen."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import json
import os
import threading
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, i18n as L, plugins as PG, safety as S, whatsnew as WN, winutil as WU

LANG = os.path.join(os.path.dirname(__file__), "..", "assets", "lang")


def bare_app(**attrs):
    app = A.App.__new__(A.App)
    app.__dict__.update(attrs)
    return app


class Focus(unittest.TestCase):
    def test_news_popups_dont_take_the_keyboard(self):                       # D1
        calls = []
        top = types.SimpleNamespace(update_idletasks=lambda: None, deiconify=lambda: calls.append("shown"),
                                    attributes=lambda *a: None, after=lambda ms, f: None)
        with mock.patch.object(WU, "bring_to_front", lambda t: calls.append("focus")), \
                mock.patch.object(WU, "keep_on_top", lambda t: calls.append("on top")):
            WU.stay_on_top(top, focus=False)
            self.assertEqual(calls, ["shown", "on top"])
            WU.stay_on_top(top)
            self.assertEqual(calls[-1], "focus")


class Wishlist(unittest.TestCase):
    def test_not_checking_when_nothing_would_tell_you(self):                 # D6
        from imagine_overlay import wishlist as W
        page = types.SimpleNamespace(wishlist=types.SimpleNamespace(
            app=types.SimpleNamespace(settings={W.POPUP: False, W.SOUND: False}), in_game=lambda: object()))
        self.assertIn("both off", W.WishlistCard._status(page, None, [1]))
        page.wishlist.app.settings[W.SOUND] = True
        self.assertIn("Checking", W.WishlistCard._status(page, None, [1]))

    def test_prices_as_spanish_and_portuguese_write_them(self):             # D7
        from imagine_overlay.wishlist import parse_price
        self.assertEqual(parse_price("800.000"), 800_000)
        self.assertEqual(parse_price("1.200.000"), 1_200_000)
        self.assertEqual(parse_price("1,5m"), 1_500_000)
        with self.assertRaises(ValueError):
            parse_price("12.5")
        self.assertEqual(A.number("800.000", 1), 800_000)
        self.assertEqual(A.number("1.5m", 1), 1_500_000)


class RunLog(unittest.TestCase):
    def test_what_comes_from_the_depository_isnt_loot(self):                # D3
        from imagine_overlay import runs as R
        run = R.Run("Hero", "Dungeon", {5: 1}, None)
        run.feed({5: 3}, None, loot=False)                    # (taken out of the depository)
        self.assertEqual(run.items, {})
        run.feed({5: 4}, None)                                # (a drop)
        self.assertEqual(run.items, {5: 1})

    def test_talking_or_a_transfer_window_counts_as_moving_items(self):
        from imagine_overlay import runs as R
        o = R.RunOverlay.__new__(R.RunOverlay)
        o.overlay = types.SimpleNamespace(talking=True)
        self.assertTrue(o._moving_items(None))
        o.overlay.talking = False
        o.transfer_windows = [types.SimpleNamespace(window=lambda: None),
                              types.SimpleNamespace(window=lambda: 1234)]
        self.assertTrue(o._moving_items(None))
        o.transfer_windows = [types.SimpleNamespace(window=lambda: None)]
        self.assertFalse(o._moving_items(None))

    def test_the_tables_are_built_again_only_when_a_run_changed(self):      # D2
        from imagine_overlay import runs as R
        built = []
        page = R.RunsPage.__new__(R.RunsPage)
        now = __import__("time").time()
        runs = [{"started": now - 100, "seconds": 60, "macca": 5, "loot": 7, "where": "X"}]
        page.app = types.SimpleNamespace(current="Hero", runs=types.SimpleNamespace(of=lambda who: runs),
                                         root=types.SimpleNamespace(focus_get=lambda: None))
        page.vars, page._settings, page._overlay = {}, lambda: {}, lambda: None
        page.gap_box, page.v_gap = None, types.SimpleNamespace(set=lambda v: None)
        page.start_button = page.farm_note = types.SimpleNamespace(configure=lambda **k: None)
        page.week = types.SimpleNamespace(winfo_children=lambda: built.append(1) or [])
        page.last = types.SimpleNamespace(winfo_children=lambda: [])
        with mock.patch.object(R.T, "label", lambda *a, **k: types.SimpleNamespace(grid=lambda **k: None,
                                                                                  bind=lambda *a: None)), \
                mock.patch.object(R.T, "paragraph", lambda *a, **k: types.SimpleNamespace(grid=lambda **k: None)):
            page.refresh()
            page.refresh()
            page.refresh()
            self.assertEqual(len(built), 1)
            runs.append({"started": now - 50, "seconds": 30, "macca": 1, "loot": 2, "where": "Y"})
            page.refresh()
        self.assertEqual(len(built), 2)


class Prices(unittest.TestCase):
    def test_offline_isnt_blamed_on_the_site(self):                         # D4
        from imagine_overlay import prices as PR
        m = PR.Market.__new__(PR.Market) if hasattr(PR, "Market") else None
        if m is None:
            self.skipTest("no Market class")
        m.retired, m.data, m.error = False, {"items": {}}, "no internet"
        m.oldest = lambda now=None: PR.STALE_AFTER + 60
        m.zones = lambda: {}
        text, stale = m.status(now=1e9)
        self.assertTrue(stale)
        self.assertIn("can't get new prices: no internet", text)
        self.assertNotIn("site may not", text)


class Settings(unittest.TestCase):
    def test_a_callout_range_that_isnt_a_number_says_so(self):              # D8
        from imagine_overlay import callouts_page as CP
        said = []
        page = CP.CalloutsPage.__new__(CP.CalloutsPage) if hasattr(CP, "CalloutsPage") else None
        if page is None:
            page = next(c for c in vars(CP).values() if isinstance(c, type) and hasattr(c, "_form_rule")).__new__(
                next(c for c in vars(CP).values() if isinstance(c, type) and hasattr(c, "_form_rule")))
        page.v = {"range": types.SimpleNamespace(get=lambda: "12m")}
        page.status = types.SimpleNamespace(configure=lambda **k: said.append(k["text"]))
        page._form_rule = lambda: self.fail("saved")
        page.save()
        self.assertIn("whole number", said[0])

    def test_show_hide_brings_a_covered_window_forward(self):               # D10
        calls = []
        root = types.SimpleNamespace(state=lambda: "normal", withdraw=lambda: calls.append("hidden"))
        app = bare_app(root=root)
        app.show_window = lambda: calls.append("shown")
        with mock.patch.object(A, "in_front", lambda hwnd: False), \
                mock.patch.object(A, "bring_to_front", lambda r: calls.append("front")), \
                mock.patch.object(WU, "toplevel_hwnd", lambda t: 1):
            app.toggle_window()
        self.assertEqual(calls, ["shown", "front"])
        calls.clear()
        with mock.patch.object(A, "in_front", lambda hwnd: True), mock.patch.object(WU, "toplevel_hwnd", lambda t: 1):
            app.toggle_window()
        self.assertEqual(calls, ["hidden"])

    def test_a_hidden_plugins_hotkey_isnt_taken_unasked(self):              # D15
        notes = []
        app = bare_app(settings={"hotkeys": {"fusion": [2, 0x4A, "Ctrl+J"]}}, hotkeys_refused=[],
                       hotkey_status=types.SimpleNamespace(configure=lambda **k: None, cget=lambda k: ""))
        app._show_hotkeys = lambda note="": notes.append(note)
        app._apply_hotkeys = lambda: None
        app.save_settings = lambda: self.fail("saved")
        with mock.patch.object(PG, "hotkey_on", lambda app, a: a != "fusion"):
            app._set_hotkey("overlays", [2, 0x4A, "Ctrl+J"])
        self.assertEqual(app.settings["hotkeys"], {"fusion": [2, 0x4A, "Ctrl+J"]})
        self.assertIn("its plugin is off", notes[-1])


class Tours(unittest.TestCase):
    def test_steps_of_plugins_that_are_off_arent_counted(self):              # D11
        step_on = ("9.0.0", ("tools",), ("party_down",), "a", "b")
        with mock.patch.object(PG, "place_on", lambda app, where: True), \
                mock.patch.object(PG, "on", lambda app, key: key != "alerts"):
            self.assertFalse(WN.may_show(None, step_on))             # (a party member down: Alerts is off)
            self.assertTrue(WN.may_show(None, ("9.0.0", ("tools",), ("target_distance",), "a", "b")))


class Restarts(unittest.TestCase):
    def test_open_work_is_named(self):                                       # D17
        app = bare_app(guides_page=None, debug_window=types.SimpleNamespace(started=5.0), dialog=None)
        self.assertEqual(app.open_work(), "A debug recording is running")
        app.debug_window.started = None
        self.assertIsNone(app.open_work())
        app.dialog = object()
        self.assertEqual(app.open_work(), "An update is downloading")

    def test_exit_asks_about_it(self):
        asked = []
        app = bare_app(root=None, closing=False)
        app.why_not_restart = lambda: None
        app.open_work = lambda: "The Guide Editor is open"
        with mock.patch.object(A.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False):
            app.quit()
        self.assertTrue(asked[0].startswith("The Guide Editor is open. Exit anyway?"))
        self.assertFalse(app.closing)


class Mixing(unittest.TestCase):
    def test_stop_ends_buying_and_splitting_at_their_next_wait(self):        # D12
        from imagine_overlay.mixer import core as C
        m = C.Mixer.__new__(C.Mixer)
        m.stop = threading.Event()
        m.stoppable = True
        self.assertEqual(m.until(lambda: 1, "x"), 1)
        m.stop.set()
        with self.assertRaises(C.StopAsked):
            m.until(lambda: 1, "x")
        m.stoppable = False                                        # (a mix itself: it finishes first)
        self.assertEqual(m.until(lambda: 1, "x"), 1)


class MinimizedGame(unittest.TestCase):
    def test_a_minimized_game_isnt_called_a_held_pointer(self):               # D13
        inp = S.EquipInput.__new__(S.EquipInput)
        inp._in_front = lambda: False
        with mock.patch.dict(S._PUT, {"held": False}):
            with self.assertRaises(S.Stop) as caught:
                inp._check_pointer((1, 1), (1, 1))
        self.assertEqual(str(caught.exception), S.NOT_IN_FRONT)
        self.assertNotIsInstance(caught.exception, S.PointerHeld)


class Texts(unittest.TestCase):
    def tearDown(self):
        L.use("en")

    def test_pieces_are_translated_before_they_are_put_together(self):      # D14
        L.use("es", {"Then: ": "A continuación: ", "{n} changes waiting: ": "{n} cambios pendientes: "})
        self.assertEqual(L.tr("Then: ") + "x", "A continuación: x")
        self.assertEqual(L.tr("3 changes waiting: "), "3 cambios pendientes: ")
        self.assertEqual(PG.adds_lines(types.SimpleNamespace(adds=(("tools", "Fusion"),))), ["Adds Tools: Fusion"])
        self.assertEqual(PG.used("combat", {"characters": {"Hero": {"buff_watch_you": [1, 2, 3]}}}),
                         "you watch 3 buffs")

    def test_the_games_damage_types_stay_in_english(self):                  # D16
        for lang in ("es", "pt"):
            with open(os.path.join(LANG, f"{lang}.json"), encoding="utf-8") as f:
                table = json.load(f)
            for name in ("Slash", "Thrust", "Blunt", "Handgun", "Penetrate", "Spread", "Elec"):
                self.assertNotIn(name, table, (lang, name))


if __name__ == "__main__":
    unittest.main()
