"""The Dungeon Guide's window in a dungeon with a map (guides/stepview.py, guides/popup.py): what the large and
the small guide show, that they follow you, selecting a step, a floor or a way, their tabs, places and
settings, and that every one of the 85 guides draws. Home II's real map and steps; no game."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import time
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, i18n as L, megaten as MT, plugins as PG, previews as PV, theme as T, whatsnew as WN
from imagine_overlay import tool_previews as TP
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.overlays import floating as FL
from imagine_overlay.guides import data as D, mapart as MA, popup as PO, stepview as SV, steps as ST

ROOM = "Home II Ichigaya Ruins Route"


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        T.setup(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def setUp(self):
        s = self.s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        blank = self.blank = tk.PhotoImage(master=self.root, width=1, height=1)
        self.app = types.SimpleNamespace(
            root=self.root, current="Hero", settings=copy.deepcopy(A.GLOBAL_DEFAULTS), char_settings=lambda n: s,
            status_table=lambda: {}, is_debuff=lambda sid: False, icon_for=lambda *a, **k: blank,
            skill_icon=lambda *a, **k: blank, item_icon=lambda *a, **k: blank, game_picture=lambda *a, **k: blank,
            save_settings=lambda: None,
            durations=types.SimpleNamespace(full=lambda sid: 600, observe=lambda *a: None, flush=lambda **k: None))
        self.app.settings["guide_open_as"] = "large"         # (not as its header only, the default)
        pv = PV.Previews(self.app)
        self.ov = pv._overlay()
        pv.shown_settings = s
        self.client = self.ov.client
        self.client._here = None
        self.p = self.ov.dungeon_guide
        self.p.room, self.p.across = lambda: 760, lambda: None
        self.p.pointer_on_me = lambda: False
        self.canvas = T.ReusingCanvas(self.root, bd=0, highlightthickness=0)
        self.addCleanup(L.use, "en")

    def open(self, here=None, room=ROOM, **what):
        self.client._here = here
        self.p.open({"own": None, "room": room, **what})
        self.p.steps.wait = True
        return self.texts()

    def texts(self):
        self.size = self.p.render(self.canvas)
        return [self.canvas.itemcget(i, "text") for i in self.canvas.find_all() if self.canvas.type(i) == "text"
                and self.canvas.itemcget(i, "state") != "hidden"]

    def marks(self):
        return {(m.look, m.place.key) for m, _, _ in self.p.steps.map_marks}


class Large(Window):
    def test_the_step_you_are_at_the_map_and_the_wave(self):
        said = self.open(PV.Previews.sample_run(2, 8))
        self.assertEqual(self.size, (900, 477 + 20))
        self.assertIn("DUNGEON GUIDE  ·  Home II  ·  Step 7 of 9", said)
        self.assertEqual([t for t in said if t.startswith("Wave 2 of")], ["Wave 2 of 4"])
        for text in ("8 of 20 left", "Hub: beat the four waves, take the gate", "✓ Wave 1", "Wave 3", "Arena waves",
                     "Entrance", "You", "Enemy", "Cleared", "This step", "Door", "Guide and map: BABEL by Rubito"):
            self.assertIn(text, said)
        looks = {look for look, _ in self.marks()}
        self.assertEqual(looks, {"start", "done", "pack", "square"})
        self.assertNotIn("Return to My Step", said)
        self.assertEqual(self.p.steps.floor, "hub")

    def test_a_step_you_select_stays_until_you_walk_on(self):
        here = PV.Previews.sample_run(2, 8)
        self.open(here)
        view, follower = self.p.steps, here.follower
        first = next(i for i, s in enumerate(follower.way.steps) if "ic_p31" in s.packs)
        self.p.pressed(f"step:{first}")
        said = self.texts()
        self.assertEqual((view.step, view.floor), (first, "ic"))
        self.assertIn("Return to My Step", said)
        self.assertNotIn("You", said)                                 # (you are on another floor than the map's)
        self.p.pressed("follow")
        self.assertNotIn("Return to My Step", self.texts())
        self.assertEqual((view.step, view.floor), (follower.at, "hub"))
        self.p.pressed("floor:boss")                                  # a floor, and then another floor is entered
        self.texts()
        self.assertEqual(view.floor, "boss")
        follower.floor = "rest"
        self.texts()
        self.assertEqual((view.floor_picked, view.floor), (None, "rest"))
        self.p.pressed(f"step:{first}")                               # the same step again: back to yours
        self.p.pressed(f"step:{first}")
        self.assertIsNone(view.picked)

    def test_the_ways_and_choosing_one(self):
        here = PV.Previews.sample_run(2, 8)
        self.open(here)
        self.p.scroll = 0
        self.p.pressed("row:ways")
        said = self.texts()
        view, ways = self.p.steps, here.follower.guide.ways
        self.assertIn(f"Route {len(ways)} of {len(ways)}", [i[2] for i in view.items() if i[0] == "row"])
        cards = [i for i in view.items() if i[0] == "card"]
        self.assertEqual([c[3] for c in cards], [f"{w.count()} steps" for w in ways])
        self.assertEqual([c[4] for c in cards], [False, False, True])
        self.assertTrue(said)
        self.p.pressed("way:0")
        self.assertEqual((here.follower.way_n, here.follower.chosen), (0, 0))
        self.assertFalse(self.p.is_open("ways"))
        self.p.pressed("row:ways")
        self.assertIn(("link", "way:auto", "Select the Route Automatically"), view.items())
        self.p.pressed("way:auto")
        self.assertIsNone(here.follower.chosen)

    def test_the_list_scrolls_to_your_step_and_only_then(self):
        here = PV.Previews.sample_run(2, 8)
        self.open(here)
        self.assertGreater(self.p.scroll, 0)
        self.p.scroll = 0
        self.texts()
        self.assertEqual(self.p.scroll, 0)                            # (yours: left where you put it)
        zones = self.p.zones
        left = self.p.steps.at["list"][0]
        self.assertTrue(all(z[0] >= left for k, z in zones.items() if k.startswith("step:")))

    def test_the_other_tabs_keep_the_map(self):
        self.open(PV.Previews.sample_run(2, 8), own=D.clean({"dungeon": "Home II", "floors": [
            {"name": "1F", "route": ["Go east."]}, {"name": "2F", "route": ["Go west."]}]}))
        tabs = [k for k, _ in self.p.tabs()]
        self.assertEqual((tabs[0], tabs[-1]), ("steps", "notes"))
        self.assertNotIn("next", dict(self.p.head_buttons()))
        for tab in tabs:
            self.p.pressed(f"tab:{tab}")
            self.assertEqual(self.p.shown_tab(), tab)
            self.assertIn("Entrance", self.texts())
        self.assertIn("next", dict(self.p.head_buttons()))            # (your guide's floors: on its own tab only)
        self.assertIn("Go east.", self.texts())

    def test_a_dungeon_you_have_not_moved_in_yet(self):
        said = self.open(None)
        self.assertIn("DUNGEON GUIDE  ·  Home II  ·  Step 1 of 9", said)
        self.assertIn("There are no enemies near you.", said)
        self.assertNotIn("You", said)

    def test_hovering_over_a_location_names_it(self):
        self.open(PV.Previews.sample_run(2, 8))
        m, x, y = next(k for k in self.p.steps.map_marks if k[0].look == "pack")
        self.p.pointer_on_me = lambda: True
        at = {"x": x + 3, "y": y + 20 - 3}
        self.p.top = types.SimpleNamespace(winfo_pointerxy=lambda: (at["x"], at["y"]), winfo_rootx=lambda: 0,
                                           winfo_rooty=lambda: 0)
        self.p.hover = None
        self.assertEqual(self.p.note()[0], "Arena waves")
        at["x"] = 2
        self.assertIsNone(self.p.note())
        for name, said in (("small", "Shows the map of your room and the current step."), ("fold", "Shows only the header.")):
            self.p.hover = name
            self.assertEqual(self.p.note()[1], said)

    def test_a_small_game_window(self):
        self.p.room, self.p.across = lambda: 420, lambda: 632
        self.open(PV.Previews.sample_run(2, 8))
        self.assertEqual(self.size[0], 632)
        self.assertLessEqual(self.size[1], 440)
        x, y, w, h = self.p.steps.at["map"]
        self.assertGreaterEqual(h, SV.LEAST_MAP)

    def test_it_draws_quickly_enough_to_follow_you(self):
        self.open(PV.Previews.sample_run(2, 8))
        took = []
        for _ in range(30):
            t = time.perf_counter()
            self.p.render(self.canvas)
            took.append(time.perf_counter() - t)
        self.assertLess(sorted(took)[len(took) // 2], 0.012)

    def test_every_guide_draws_on_every_way(self):
        entries = MT.guides()["guides"]
        names = dict.fromkeys(e["name"] for e in entries if e.get("stories"))
        found = [g for name in names for g in ST.guides(name)]
        self.assertEqual(len(found), 85)
        patch = mock.patch.object(MA.Maps, "get", lambda maps, *a, **k: self.blank)    # (drawing them: test_guide_steps)
        patch.start()
        self.addCleanup(patch.stop)
        for guide in found:
            with self.subTest(guide=guide.name):
                self.p.mode = None
                self.p.open({"own": None, "room": guide.name, "file": next(iter(guide.floors.values()))["file"]})
                self.assertIsNotNone(self.p.steps)
                for n in {0, len(guide.ways) - 1}:
                    self.p.pressed(f"way:{n}")
                    steps = guide.ways[n].steps
                    for i in {0, len(steps) // 2, len(steps) - 1}:
                        self.p.steps.picked = i
                        w, h = self.p.render(self.canvas)
                        self.assertEqual(w, 900)
                self.p.view = SV.SMALL
                self.p.render(self.canvas)


class Small(Window):
    def test_the_room_the_step_and_what_is_left(self):
        self.app.settings["guide_open_as"] = "small"
        said = self.open(PV.Previews.sample_run(4, 3))
        self.assertEqual(self.size[0], 270)
        for text in ("Home II  ·  Step 7 of 9", "Hub: beat the four waves, take the gate", "Wave 4 of 4  ·  3 left"):
            self.assertIn(text, said)
        self.assertNotIn("Guide and map: BABEL by Rubito", said)

    def test_on_the_way_it_shows_the_floor_and_the_steps_text(self):
        self.app.settings["guide_open_as"] = "small"
        said = self.open(None)
        self.assertIn("Before you go", said)
        self.assertNotIn("Entrance", said)
        self.assertLessEqual(len(self.p.steps.lines), 1 + SV.TEXT_LINES)

    def buttons(self):
        """The header's symbols, from the left."""
        self.texts()
        return sorted((n for n in self.p.zones if n in ("large", "small", "fold", "unfold", "gear")),
                      key=lambda n: self.p.zones[n][0])

    def test_the_symbols_switch(self):
        self.open(PV.Previews.sample_run(2, 8))
        self.assertEqual(self.buttons(), ["small", "fold", "gear"])
        self.p.pressed("small")
        self.assertEqual(self.buttons(), ["large", "fold", "gear"])
        self.p.pressed("large")
        self.assertEqual((self.buttons(), self.p.view), (["small", "fold", "gear"], SV.LARGE))

    def test_a_folded_guide_opens_large_or_small(self):
        del self.app.settings["guide_open_as"]               # (the default)
        self.open(PV.Previews.sample_run(2, 8))
        for name, view in (("large", SV.LARGE), ("small", SV.SMALL)):
            self.assertTrue(self.p.folded)
            self.assertEqual(self.size[1], 20)
            self.assertEqual(self.buttons(), ["large", "small", "gear"])
            self.p.hover = name
            self.assertTrue(self.p.note()[1].startswith("Shows the map"))
            self.p.hover = None
            self.p.pulse()
            self.p.pressed(name)
            self.texts()
            self.assertEqual((self.p.folded, self.p.view, self.p.pulse_until), (False, view, 0.0))
            self.p.pressed("fold")
            self.texts()

    def test_a_click_on_the_header_goes_to_the_game(self):
        self.open(PV.Previews.sample_run(2, 8))
        for name in ("small", "large", "fold"):              # (in every size)
            self.p.pressed(name)
            self.texts()
            left = min(x0 for x0, _, _, y1 in self.p.zones.values() if y1 <= 22)
            self.assertGreater(left, self.size[0] - 80)
            self.assertEqual([n for n, z in self.p.zones.items() if z[1] < 20 and z[0] < left], [])

    def test_the_symbols_stay_inside_their_buttons(self):
        c = tk.Canvas(self.canvas.master)
        for draw in (PO.large_symbol, PO.small_symbol):
            c.delete("all")
            draw(c, 100, 50, "#ffffff")
            x0, y0, x1, y1 = c.bbox("all")
            self.assertTrue(100 <= x0 and 50 <= y0 and x1 <= 100 + 18 + 1 and y1 <= 50 + 18 + 1, (x0, y0, x1, y1))


class OnePlace(Window):
    """Seen in the game: the guide jumped each time it was made larger or smaller (the small one had a place of its
    own, and the others were placed by their middle)."""
    GAME = (100, 50, 1920, 1071)

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(FL, "client_origin_and_size", lambda hwnd: self.GAME)
        patch.start()
        self.addCleanup(patch.stop)
        self.open(PV.Previews.sample_run(2, 8))

    def places(self):
        """{size: (x, y, width, height)} on the game window, each opened by its symbol."""
        out = {}
        for name in ("fold", "large", "small", "fold", "small", "large", "fold"):
            self.p.pressed(name)
            self.texts()
            x, y = self.p._xy(*self.size)
            place = (x - self.GAME[0], y - self.GAME[1], *self.size)
            self.assertEqual(out.setdefault(name, place), place, name)      # (back in the same place)
        return out

    def test_the_corner_stays_in_every_size(self):
        for kept in ([], [-583, 61], [-402, 107], [0, 90], [50, 400]):
            self.s["guide_position"] = kept
            for self.GAME in ((100, 50, 1920, 1071), (0, 0, 1680, 1050)):
                places = self.places()
                self.assertEqual(len({place[:2] for place in places.values()}), 1, (kept, places))
                self.assertEqual([places[n][2] for n in ("fold", "small", "large")], [380, 270, 900])
        self.s["guide_position"] = [-402, 107]                   # (dragged before: the header is where it was)
        self.GAME = (0, 0, 1920, 1071)
        self.assertEqual(self.places()["fold"][:2], (960 - 402 - 190, 107))

    def test_a_size_without_room_moves_only_as_far_as_it_has_to(self):
        self.s["guide_position"] = [500, 900]
        places = self.places()
        self.assertEqual(places["fold"][:2], (960 + 500 - 190, 900))
        self.assertEqual(places["large"][0], 1920 - 900)
        for x, y, w, h in places.values():
            self.assertTrue(x >= 0 and y >= 0 and x + w <= 1920 and y + h <= 1071, places)
        self.s["guide_position"] = [-900, 90]                    # (dragged halfway out of the window: it stays)
        self.assertEqual({p[0] for p in self.places().values()}, {960 - 900 - 190})
        self.s["guide_position"], self.GAME = [], (0, 0, 1024, 768)
        self.assertEqual({p[0] for p in self.places().values()}, {0})

    def test_dragging_one_size_moves_them_all(self):
        for name in ("fold", "small", "large"):
            self.p.pressed(name)
            self.texts()
            self.p.drag, self.p.dragged_to = (5, 5), (100 + 300, 50 + 200)
            with mock.patch.object(self.p, "top", types.SimpleNamespace(winfo_width=lambda: self.size[0],
                                                                        winfo_height=lambda: self.size[1])):
                self.p._drag_end(None)
            self.assertEqual({p[:2] for p in self.places().values()}, {(300, 200)}, name)

    def test_the_arrange_window_keeps_it_too(self):
        from imagine_overlay import arrange as AR
        self.p.pressed("large")
        self.texts()
        offset = AR.offset_of("guide_position", self.p, 300, 200, *self.size, (1920, 1071))
        self.s["guide_position"] = offset
        self.assertEqual(AR.place_of(self.ov, "guide_position", self.p, *self.size, (1920, 1071)), (300, 200))
        self.assertEqual({p[:2] for p in self.places().values()}, {(300, 200)})


class Title(Window):
    LONG = "Kagurazaka Zhu Que Cavern (Gold)"

    def title(self):
        return next(w for w in self.texts() if "Kagurazaka" in w and "  ·  " in w)

    def test_the_step_stays_readable(self):
        for lang, step in (("en", "Step 1 of 8"), ("es", "Paso 1 de 8"), ("pt", "Etapa 1 de 8")):
            L.use(lang)
            self.p.mode = None
            self.p.open({"own": None, "room": self.LONG})
            first = L.tr("DUNGEON GUIDE")
            self.p.pressed("large")
            self.assertEqual(self.title(), f"{first}  ·  {self.LONG}  ·  {step}")
            self.p.pressed("fold")
            self.assertEqual(self.title(), f"{self.LONG}  ·  {step}")       # (no room for "DUNGEON GUIDE")
            self.p.pressed("small")
            said = self.title()
            self.assertTrue(said.startswith("Kagurazaka") and said.endswith(f"…  ·  {step}"), said)

    def test_a_short_title_is_whole(self):
        self.open(PV.Previews.sample_run(2, 8))
        self.p.pressed("fold")
        self.assertIn("DUNGEON GUIDE  ·  Home II  ·  Step 7 of 9", self.texts())


class Languages(Window):
    def test_nothing_is_wider_than_the_window(self):
        for lang in ("es", "pt"):
            L.use(lang)
            for view in (SV.LARGE, SV.SMALL):
                with self.subTest(lang=lang, view=view):
                    self.p.mode = None
                    self.open(PV.Previews.sample_run(2, 8))
                    self.p.view = view
                    self.texts()
                    for i in self.canvas.find_all():
                        if self.canvas.type(i) != "text" or self.canvas.itemcget(i, "state") == "hidden":
                            continue
                        x0, _, x1, _ = self.canvas.bbox(i) or (0, 0, 0, 0)
                        self.assertLessEqual(x1, self.size[0] + 2, self.canvas.itemcget(i, "text"))
                        self.assertGreaterEqual(x0, -2, self.canvas.itemcget(i, "text"))


class Settings(unittest.TestCase):
    def test_defaults_sizes_plugin_and_tour(self):
        self.assertEqual(A.GLOBAL_DEFAULTS["guide_open_as"], "header")
        self.assertEqual(list(A.CHOICES["guide_open_as"]), ["header", "small", "large"])
        self.assertEqual(A._clean("guide_open_as", "huge"), "header")
        kept = A._checked({"guide_opens": "large"}, A.GLOBAL_DEFAULTS)          # (the test builds' setting)
        self.assertEqual((kept["guide_open_as"], "guide_opens" in kept), ("header", False))
        for key, _, lo, hi, _ in OV.SIZES["guide"]:
            self.assertTrue(lo <= A.CHARACTER_DEFAULTS[key] <= hi, key)
        self.assertEqual([spots for _, spots, _, _ in PG.GUIDES["guide"]], [("tool:guides",), ("guide_opens",)])
        steps = [s for s in WN.STEPS if s[0] == "1.23.0" and s[1] == ("guides",)]
        self.assertEqual([s[2] for s in steps], [("guide_preview",), ("guide_opens",)])


class ThePreview(unittest.TestCase):
    def test_it_shows_the_guide_as_it_opens(self):
        """(the size selected, and nothing else: it changed between the two by itself)"""
        settings = {}
        drawn = []
        p = types.SimpleNamespace(view=None, folded=None, folded_width=0, steps=types.SimpleNamespace(),
                                  render=lambda c: drawn.append((p.view, p.folded)))
        card = TP.GuidePreview.__new__(TP.GuidePreview)
        card.app, card.popup, card.how, card.w = types.SimpleNamespace(settings=settings), p, None, 420
        card.canvas = types.SimpleNamespace(delete=lambda what: None)
        tall, said = [], []
        card.card, card.scene = object(), types.SimpleNamespace(configure=lambda height: tall.append(height))
        card.c = types.SimpleNamespace(delete=lambda what: said.clear(), create_text=lambda *a, **k: said.append(k["text"]))
        for how, want in ((None, ("large", True)), ("small", ("small", False)), ("header", ("large", True)),
                          ("large", ("large", False))):
            if how:
                settings["guide_open_as"] = how
            for t in (0.0, 6.5, 12.0):
                card.frame(t)
            self.assertEqual(drawn[-3:], [want] * 3, how)
            self.assertEqual((tall[-1], said), ((TP.GuidePreview.FOLDED_H, [
                "Select the four arrows for the large guide, or the small screen for the small guide."])
                                                if want[1] else (TP.H, [])), how)
        settings["guide_open_as"] = "header"     # (while the tour explains the maps: open)
        card.app.tour = types.SimpleNamespace(target=[card.card])
        card.frame(0.0)
        self.assertEqual((drawn[-1], tall[-1]), (("large", False), TP.H))
        card.app.tour.target = [object()]        # (its next step)
        card.frame(0.0)
        self.assertEqual((drawn[-1], tall[-1]), (("large", True), TP.GuidePreview.FOLDED_H))
        card.w = 270                             # (the narrowest window: nothing is cut off)
        card.frame(0.0)
        self.assertLessEqual(max(p.folded_width, p.steps.least_w), 258)


if __name__ == "__main__":
    unittest.main()
