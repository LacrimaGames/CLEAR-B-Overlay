"""The clock on the game's compass (game_clock.py, overlays/clock.py) and the teleport window
(teleport/window.py): the Moon's pace, the server's time, where the clock goes; when the window opens,
its three looks, its search, stars and clicks. No window is shown."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import struct
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, game_clock as GC
from imagine_overlay.overlays import clock as CL
from imagine_overlay.teleport import places as P, window as W

QUARTZ, DARK = "Dungeons / Shibuya Quartz", "Other Dungeons / Dark Babel"
SCREEN = (100, 50, 1920, 1071)


def memory(minutes, phase):
    return types.SimpleNamespace(read=lambda at, n: {GC.MINUTES_AT: struct.pack("<f", minutes),
                                                     GC.PHASE_AT: struct.pack("<i", phase)}[at])


class TheMoon(unittest.TestCase):
    def test_a_phase_lasts_half_a_game_day(self):
        # (12:41 in the game: 41 game minutes into the phase, 679 left, two seconds each)
        self.assertEqual(GC.seconds_until(12 * 60 + 41, 15, GC.NEW), 679 * 2)
        self.assertEqual(GC.seconds_until(41, 15, GC.NEW), 679 * 2)
        self.assertEqual(GC.seconds_until(0.5, 0, GC.FULL), 8 * 24 * 60 - 1)
        self.assertEqual(GC.seconds_until(500, 8, GC.FULL), 0)

    def test_as_seen_in_the_game(self):
        """2026-12-28, in UTC: 15 -> 0 at 11:11:43 (00:02 in the game), 1 at 11:37 (13:00)."""
        midnight = 1798416000
        now = GC.expected(midnight + 11 * 3600 + 11 * 60 + 43)
        self.assertEqual((now.phase, now.game_time()), (0, "00:01"))
        self.assertEqual(GC.expected(midnight + 11 * 3600 + 11 * 60 + 38).phase, 15)
        now = GC.expected(midnight + 11 * 3600 + 37 * 60 + 40)
        self.assertEqual((now.phase, now.game_time()), (1, "12:59"))

    def test_a_countdown_agrees_with_what_comes(self):
        start = GC.expected(1_798_457_000)
        left = GC.seconds_until(start.minutes, start.phase, GC.FULL)
        self.assertNotEqual(GC.expected(start.at + left - 1).phase, GC.FULL)
        self.assertEqual(GC.expected(start.at + left + 1).phase, GC.FULL)

    def test_the_names(self):
        self.assertEqual([GC.short_phase(p) for p in range(16)],
                         ["New", "1/8", "2/8", "3/8", "Half", "5/8", "6/8", "7/8", "Full", "7/8", "6/8", "5/8", "Half",
                          "3/8", "2/8", "1/8"])
        self.assertEqual(GC.phase_name(0), "New Moon")
        self.assertEqual((GC.lit(0), GC.lit(4), GC.lit(8), GC.lit(15)), (0, 0.5, 1, 0.125))

    def test_how_long(self):
        self.assertEqual([GC.span(s) for s in (0, 1, 60, 61, 3599, 3600, 6 * 3600 + 46 * 60)],
                         ["now", "1 min", "1 min", "2 min", "1:00 h", "1:00 h", "6:46 h"])

    def test_the_server_is_nine_hours_ahead_of_utc(self):
        self.assertEqual(GC.server_time(0), "09:00")
        self.assertEqual(GC.server_time(16 * 3600), "01:00")

    def test_only_what_can_be_a_time_is_taken(self):
        self.assertEqual(GC.read(memory(981.5, 15)).game_time(), "16:21")
        for minutes, phase in ((0.0, 0), (1440.0, 3), (-5.0, 3), (float("nan"), 3), (100.0, 16), (100.0, -1)):
            self.assertIsNone(GC.read(memory(minutes, phase)), (minutes, phase))


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.s = dict(A.CHARACTER_DEFAULTS, teleport_places=[QUARTZ, DARK], teleport_group_of={}, teleport_list=[],
                      teleport_show="window")
        self.went, self.closed_panels, self.why = [], [], None
        self.saved = 0

        def save():
            self.saved += 1
        teleports = types.SimpleNamespace(going=lambda c: None, why_not=lambda c: self.why,
                                          go=lambda c, place: self.went.append(place))
        self.app = types.SimpleNamespace(root=self.root, settings={}, teleports=teleports, save_settings=save)
        self.client = types.SimpleNamespace(name="Hero", hwnd=1, mem=memory(761, 15), label=lambda: "Hero",
                                            gui=types.SimpleNamespace(size=lambda: (1920, 1071)), reads=None)
        self.overlay = types.SimpleNamespace(
            app=self.app, client=self.client, unlocked=False, settings=lambda: self.s, watch_focus=lambda w: None,
            typing=None, panel_is=lambda k: False, take_focus=lambda w: None, give_back_focus=lambda: None,
            hand_back=lambda: self.went.append("front"),
            close_panel=self.closed_panels.append, toggle_panel=lambda kind, spot: self.closed_panels.append(kind))
        for module in (W, CL):
            p = mock.patch.object(module, "client_origin_and_size", lambda hwnd: SCREEN)
            p.start()
            self.addCleanup(p.stop)
        import imagine_overlay.overlays.floating as F
        p = mock.patch.object(F, "client_origin_and_size", lambda hwnd: SCREEN)
        p.start()
        self.addCleanup(p.stop)


class TheClock(Base):
    def setUp(self):
        super().setUp()
        self.at = (1761, 3, 156, 175)
        self.clock = CL.ClockOverlay(self.overlay)
        self.clock.compass = types.SimpleNamespace(window=lambda: self.at and 1, rect=lambda w: self.at)

    def test_the_card_is_the_default(self):
        self.assertEqual((A.CHARACTER_DEFAULTS["clock_style"], CL.STYLES[0]), ("card", "card"))

    def test_as_wide_as_the_compass(self):
        """Both its edges on the compass's, whatever it says and in every language."""
        from imagine_overlay import i18n as L
        self.addCleanup(L.use, "en")
        for lang in ("en", "es", "pt"):
            L.use(lang)
            for style in ("card", "strip"):
                for text in (7, 8, 9):
                    self.s["clock_style"], self.s["clock_text"] = style, text
                    self.clock.show()
                    x, _, w, _ = self.clock.spot_was
                    self.assertEqual((x, w), (100 + 1761, 156), (lang, style, text))

    def test_larger_text_makes_it_wider(self):
        for style in ("card", "strip"):
            self.assertGreater(CL.size_of(style, 14, 156, self.clock.font)[0], 156)

    def test_nothing_in_it_overlaps(self):
        """In every style, size and language, whatever the Moon is called there."""
        from imagine_overlay import i18n as L
        self.addCleanup(L.use, "en")
        c = tk.Canvas(self.root)
        looks = [(style, text, 1.0) for style in ("card", "strip") for text in (7, 8, 9, 20)] + \
            [("title", 9, scale) for scale in (1.0, 1.25, 1.5)]
        for lang in ("en", "es", "pt"):
            L.use(lang)
            for style, text, scale in looks:
                for now in (GC.Now(1, 4), GC.Now(690, 7), GC.Now(1, 9), GC.Now(700, 0), GC.Now(700, 8)):
                    c.delete("all")
                    w, h = CL.size_of(style, text, 156, self.clock.font, scale)
                    CL.draw(c, style, now, w, h, text, self.clock.font)
                    boxes = [c.bbox(i) for i in c.find_all() if c.type(i) == "text"]
                    for i, a in enumerate(boxes):
                        self.assertTrue(a[0] >= 1 and a[2] <= w, (lang, style, text, a))
                        for b in boxes[i + 1:]:
                            apart = a[2] <= b[0] + 2 or b[2] <= a[0] + 2 or a[3] <= b[1] + 2 or b[3] <= a[1] + 2
                            self.assertTrue(apart, (lang, style, text, scale, now.phase, a, b))

    def test_the_moon_has_words_of_its_own(self):
        """(it borrowed the inventory's "Full" in Spanish and Portuguese)"""
        from imagine_overlay import i18n as L
        self.addCleanup(L.use, "en")
        for lang, words in (("en", ("New", "Half", "Full", "3/8")), ("es", ("Nueva", "Media", "Llena", "3/8")),
                            ("pt", ("Nova", "Meia", "Cheia", "3/8"))):
            L.use(lang)
            self.assertEqual(tuple(map(CL.moon_word, (0, 4, 8, 3))), words)
        self.assertEqual(CL.next_full("now"), "Cheia agora")
        self.assertEqual(CL.next_full("19:05"), "Cheia 19:05")
        self.assertNotIn("Full", (L.tr("Full"), CL.moon_word(8)))
        self.assertNotEqual(L.tr("Full"), CL.moon_word(8))

    def test_in_the_title_bar_its_button_stays_free(self):
        self.s["clock_style"] = "title"
        self.clock.show()
        x, y, w, h = self.clock.spot_was
        self.assertEqual((x, y), (100 + 1762, 50 + 4))
        self.assertLessEqual(x + w, 100 + 1761 + 142)       # (the compass's small button starts there)
        self.assertLessEqual(y + h, 50 + 3 + 18)

    def test_under_the_compass_at_its_right_edge(self):
        for style in ("strip", "card"):
            self.s["clock_style"] = style
            self.clock.show()
            x, y, w, h = self.clock.spot_was
            self.assertEqual((x + w, y), (100 + 1761 + 156, 50 + 3 + 175 + CL.GAP), style)

    def test_above_it_without_room_below(self):
        self.s["clock_style"], self.at = "card", (1761, 890, 156, 175)
        self.clock.show()
        x, y, w, h = self.clock.spot_was
        self.assertEqual(y + h, 50 + 890 - CL.GAP)

    def test_it_hides_with_the_compass(self):
        self.clock.show()
        self.assertTrue(self.clock.visible)
        self.at = None
        self.clock.show()
        self.assertFalse(self.clock.visible)
        self.at = (2020, 1171, 156, 175)                    # (parked off the screen)
        self.clock.show()
        self.assertFalse(self.clock.visible)

    def test_off_or_without_a_time(self):
        self.s["clock_enabled"] = False
        self.clock.show()
        self.assertFalse(self.clock.visible)
        self.s["clock_enabled"], self.client.mem = True, memory(0.0, 0)
        self.clock.show()
        self.assertFalse(self.clock.visible)

    def test_drawn_again_only_as_it_changes(self):
        self.clock.show()
        with mock.patch.object(CL, "draw") as draw:
            self.clock.show()
            self.assertFalse(draw.called)
            self.s["clock_style"] = "strip"
            self.clock.show()
            self.assertTrue(draw.called)

    def test_it_never_takes_a_click(self):
        self.clock.show()
        self.assertEqual(self.clock.zones, {})
        self.assertIsNone(self.clock.zone_at(100 + 1770, 60))
        self.assertTrue(self.clock.beside())                # (Arrange overlays leaves it out)

    def test_everything_fits_in_every_style_and_size(self):
        c = tk.Canvas(self.root)
        for style in CL.STYLES:
            for text in (7, 9, 20):
                for now in (GC.Now(1439, 4), GC.Now(1, 8), GC.Now(700, 9)):
                    c.delete("all")
                    w, h = CL.size_of(style, text, 156, self.clock.font)
                    CL.draw(c, style, now, w, h, text, self.clock.font)
                    x0, y0, x1, y1 = c.bbox("all")
                    self.assertGreaterEqual(x0, -2, (style, text))
                    self.assertLessEqual(x1, w + 2, (style, text))


class TheWindow(Base):
    def setUp(self):
        super().setUp()
        self.list_open = True
        self.window = W.TeleportWindow(self.overlay)
        self.window.list = types.SimpleNamespace(window=lambda: self.list_open and 1)
        self.addCleanup(self.window.close)

    def look(self):
        self.window.looked_at = 0.0
        self.window.show()

    def click(self, name):
        x0, y0, x1, y1 = self.window.zones[name]
        self.window.press(types.SimpleNamespace(x=(x0 + x1) / 2, y=(y0 + y1) / 2 if name[:4] != "plac" else y1 - 3))

    def test_it_opens_and_closes_with_the_games_list(self):
        self.list_open = False
        self.look()
        self.assertFalse(self.window.visible)
        self.list_open = True
        self.look()
        self.assertTrue(self.window.visible)
        self.list_open = False
        self.look()
        self.assertFalse(self.window.visible)

    def test_on_unless_turned_off(self):
        self.assertTrue(A.CHARACTER_DEFAULTS["teleport_enabled"])
        self.assertTrue(self.window.enabled())
        self.s["teleport_enabled"] = False
        self.assertFalse(self.window.enabled())
        self.look()
        self.assertFalse(self.window.visible)

    def test_closed_until_the_list_opens_again(self):
        self.look()
        self.click("close")
        self.look()
        self.assertFalse(self.window.visible)
        self.list_open = False
        self.look()
        self.list_open = True
        self.look()
        self.assertTrue(self.window.visible)

    def test_a_click_on_a_place_warps_there(self):
        for style in W.STYLES:
            self.s["teleport_style"], self.went[:] = style, []
            self.look()
            self.click(f"place:{QUARTZ}")
            # (and the game gets the front back: with the mouse held still nothing else does it, and
            # the warp waited; reported 2026-12-28)
            self.assertEqual(self.went, [("Dungeons", "Shibuya Quartz"), "front"], style)

    def test_out_of_the_way_before_the_warp_starts(self):
        self.look()
        self.app.teleports.go = lambda c, place: self.went.append(self.window.visible)
        self.click(f"place:{QUARTZ}")
        self.assertEqual(self.went, [False, "front"])

    def test_not_while_it_cant(self):
        self.why = "Wait for the current warp to finish"
        self.look()
        self.click(f"place:{QUARTZ}")
        self.assertEqual(self.went, [])
        self.assertEqual(self.window.message(), (self.why, True))

    def test_every_place_is_reached_in_every_style(self):
        everywhere = {f"place:{P.key(p)}" for p in P.places(P.KNOWN)}
        self.s["teleport_style"] = "all"
        self.look()
        self.assertEqual({z for z in self.window.zones if z.startswith("place:")}, everywhere)
        for style in ("groups", "favourites"):
            self.s["teleport_style"], seen = style, set()
            for group in dict.fromkeys(g for g, _ in P.places(P.KNOWN)):
                self.window.group = None
                self.look()
                self.click(f"group:{group}")
                seen |= {z for z in self.window.zones if z.startswith("place:")}
            self.assertEqual(seen, everywhere, style)

    def test_everything_stays_in_the_window(self):
        self.s["teleport_places"] = [P.key(p) for p in P.places(P.KNOWN)][:20]
        for style in W.STYLES:
            for size in (60, 100, 150):
                self.s["teleport_style"], self.s["teleport_window_size"] = style, size
                self.look()
                w, h = self.window.dims
                self.assertLessEqual((w <= SCREEN[2], h <= SCREEN[3]), (True, True))
                for name, (x0, y0, x1, y1) in self.window.zones.items():
                    self.assertTrue(-1 <= x0 < x1 <= w + 2 and -1 <= y0 < y1 <= h + 2, (style, size, name))

    def test_smaller_in_a_small_game_window(self):
        self.s["teleport_style"] = "all"
        with mock.patch.object(W, "client_origin_and_size", lambda hwnd: (0, 0, 800, 600)):
            self.look()
            self.assertLessEqual(self.window.dims[0], 800)
            self.assertLessEqual(self.window.dims[1], 600)

    def test_the_star(self):
        self.look()
        self.click(f"star:{QUARTZ}")
        self.assertEqual(self.s["teleport_places"], [DARK])
        self.assertEqual((self.went, self.saved), ([], 1))   # (the star, not the place under it)
        self.window.keep(QUARTZ)
        self.assertEqual(self.s["teleport_places"], [DARK, QUARTZ])

    def test_at_most_twenty(self):
        self.s["teleport_places"] = [P.key(p) for p in P.places(P.KNOWN)][:20]
        self.look()
        self.window.keep(QUARTZ)
        self.assertEqual(len(self.s["teleport_places"]), 20)
        self.assertTrue(self.window.message()[1])

    def test_the_search(self):
        groups = W.grouped(P.KNOWN)
        self.assertEqual({P.key(p) for p in W.found(groups, "QUARTZ")}, {QUARTZ})
        self.assertTrue(all(g == "Shibuya Field" for g, _ in W.found(groups, "shibuya field")))
        self.look()
        self.window.search.set("dark babel")
        self.look()
        self.assertEqual([z for z in self.window.zones if z.startswith("place:")], [f"place:{DARK}"])
        self.list_open = False
        self.look()
        self.list_open = True
        self.look()
        self.assertEqual(self.window.search.get(), "")       # (from the start again)

    def test_the_characters_own_list(self):
        self.s["teleport_list"] = [["Dungeons", True], ["Shibuya Quartz", False]]
        self.s["teleport_style"] = "all"
        self.look()
        self.assertEqual([z for z in self.window.zones if z.startswith("place:")], [f"place:{QUARTZ}"])

    def test_a_click_beside_a_place_does_nothing_but_stays_in_the_window(self):
        self.look()
        w, h = self.window.dims
        self.assertEqual(self.window.zone_here(w - 6, h - 6), "window")
        self.assertFalse(self.window.press(types.SimpleNamespace(x=w - 6, y=h - 6)))
        self.assertEqual(self.went, [])

    def test_drawn_again_only_as_it_changes(self):
        for _ in range(60):
            self.look()
            if self.window.drawn is not None:                # (all its pictures made)
                break
        with mock.patch.object(self.window, "render", side_effect=AssertionError("drawn again")):
            self.look()

    def test_the_columns_keep_the_games_order(self):
        groups = W.grouped(P.KNOWN)
        cols = W.columns_of(groups)
        self.assertLessEqual(len(cols), W.COLUMNS)
        self.assertEqual([g for col in cols for g in col], groups)
        self.assertEqual(W.columns_of([]), [])


class Settings(unittest.TestCase):
    def test_a_wrong_choice_is_the_first(self):
        self.assertEqual(A._clean("clock_style", "sundial"), "card")
        self.assertEqual(A._clean("teleport_style", "none"), "groups")
        self.assertEqual(A._clean("teleport_style", "all"), "all")
        self.assertEqual(A._clean("teleport_window_size", 900), 150)
        self.assertEqual(A._clean("clock_text", 99), 20)

    def test_the_styles_have_names(self):
        self.assertEqual(tuple(A.CHOICES["clock_style"]), CL.STYLES)
        self.assertEqual(tuple(A.CHOICES["teleport_style"]), W.STYLES)


if __name__ == "__main__":
    unittest.main()
