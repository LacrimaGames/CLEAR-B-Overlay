"""The guides with maps and steps (guides/steps.py), the maps' pictures (guides/mapart.py), and the zone
table's map files (zones.py): BABEL's data as it is in assets/megaten, and made-up walls."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import struct
import tempfile
import time
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import megaten as MT, zones as Z
from imagine_overlay.guides import mapart as MA, steps as ST

ICHIGAYA = "Home II Ichigaya Ruins Route"
ROUTE_MAP, HUB_MAP, BOSS_MAP = "MD02_002_05", "MD02_002_12", "MD02_002_13"


class Data(unittest.TestCase):
    def test_every_guide_can_be_used(self):
        """All 85: each way's steps, each step's places and maps, each map's walls."""
        made = [g for name in {e["name"] for e in MT.guides()["guides"] if e.get("stories")} for g in ST.guides(name)]
        self.assertGreaterEqual(len(made), 85)
        for g in made:
            for floor in g.floors:
                self.assertIsNotNone(g.outline(floor), (g.name, floor))
            for way in g.ways:
                self.assertTrue(way.steps and way.title, g.name)
                self.assertGreater(way.count(), 0, g.name)
            for step in g.steps:
                self.assertTrue(step.title and step.text, g.name)
                self.assertTrue(set(step.maps) <= set(g.floors), (g.name, step.title))

    def test_the_text_says_how_many_waves(self):
        """"Four waves of 20 one after another" is four; one pack is not known to be more."""
        say = lambda tip: ST.Place("x", {"map": "m", "kind": "camp", "at": [[0, 0]], "tip": tip}).waves()
        for tip, n in (("Four waves of 20 one after another · beat all four to open the east door", 4),
                       ("Two packs one after another · beat both to open the door west", 2),
                       ("Two packs, one after the other, in the great east hall · beat them", 2),
                       ("Three waves of two packs each, one after the other · the chests appear", 3),
                       ("Seven large packs one after another · beat all seven", 7),
                       ("Four waves appear one after another when you walk in", 4),
                       ("Pack · beat it to open the door east", None), ("Lv 64 flies also come back here", None)):
            self.assertEqual(say(tip), n, tip)

    def test_what_beating_it_opens(self):
        says = lambda tip: ST.Place("x", {"map": "m", "kind": "camp", "at": [[0, 0]], "tip": tip}).says()
        self.assertEqual(says("Pack · beat it to open the door east"), "Beat it to open the door east.")
        self.assertEqual(says("Pack · two in the plaza; the second opens the door to the geyser"),
                         "The second opens the door to the geyser.")
        self.assertEqual(says("Pack of ten"), "")
        nothing = ST.Place("x", {"map": "m", "kind": "camp", "at": [], "tip": "Pack · wakes as you pass; no door needs it"})
        self.assertTrue(nothing.opens_nothing())

    def test_guides_by_name(self):
        self.assertEqual(ST.guide(ICHIGAYA).name, "Home II")          # (a room named after the way in)
        self.assertIsNone(ST.guide("Shinjuku"))
        self.assertIsNone(ST.guide(None))
        # two dungeons share a name: the one with that map
        name = "Nakano Forest"
        for g in ST.guides(name):
            files = {f["file"] for f in g.floors.values()}
            others = {f["file"] for o in ST.guides(name) if o is not g for f in o.floors.values()}
            for file in files - others:
                self.assertIs(ST.guide(name, file), g)
        self.assertEqual(ST.guide_of("???", ["End of Days - Ichigaya"]).name, "End of Days - Ichigaya")

    def test_side_rooms_are_packs_of_their_own(self):
        g = ST.guide(ICHIGAYA)
        self.assertEqual(len(g.groups(g.places["ic_side"])), 4)       # "Four rooms off the corridor, one pack each"
        self.assertEqual(len(g.groups(g.places["hub_waves"])), 1)     # (four corners of one arena)


class Walls(unittest.TestCase):
    def setUp(self):
        self.o = ST.Outline({"box": [0, 0, 100, 50], "d": "M0 0H100V50H0Z", "gates": "M50 0V50"})

    def test_paths(self):
        self.assertEqual(ST.polygons("M1 2l3 4h-1v2z"), [[(1, 2), (4, 6), (3, 6), (3, 8), (1, 2)]])
        self.assertEqual(ST.polygons(""), [])

    def test_inside_and_in_sight(self):
        self.assertTrue(self.o.inside(20, 20))
        self.assertFalse(self.o.inside(120, 20))
        self.assertTrue(self.o.holds(105, 20))                        # (right by the wall)
        self.assertFalse(self.o.holds(140, 20))
        self.assertTrue(self.o.in_sight((10, 10), (40, 40)))
        self.assertFalse(self.o.in_sight((10, 10), (90, 40)))         # (the door between)

    def test_a_room_ends_at_its_door(self):
        x0, y0, x1, y1 = self.o.room([(20, 25)])
        for a, b in zip((x0, y0, x1, y1), (0, 0, 50, 50)):
            self.assertAlmostEqual(a, b, delta=6)

    def test_open_lines_make_a_room_too(self):
        """The boss room of Home II: its two halves are lines that don't meet at the doors."""
        o = ST.guide(ICHIGAYA).outline("boss")
        for at in ((300, -4), (260, -12), (194, 9), (350, -1)):
            self.assertTrue(o.inside(*at), at)
        self.assertFalse(o.inside(300, 200))


class Following(unittest.TestCase):
    """The way a real run of Home II went (positions of 2026-12-28)."""

    def setUp(self):
        self.f = ST.Follower(ST.guide(ICHIGAYA), ICHIGAYA)

    def step(self):
        return self.f.way.number(self.f.at), self.f.floor

    def test_the_way_is_the_one_you_came_in_by(self):
        self.assertIn("Ichigaya", self.f.way.title)
        shibuya = ST.Follower(self.f.guide, "Home II Shibuya Underground Route")
        self.assertIn("Shibuya", shibuya.way.title)

    def test_from_the_first_room_to_the_boss(self):
        f = self.f
        f.feed(300, 60, {}, ROUTE_MAP)
        self.assertEqual(self.step(), (2, "ic"))
        self.assertTrue(f.done(0))                                     # ("Before you go")
        f.feed(625, 271, {"ic_p31": True, "ic_p41": False}, ROUTE_MAP)
        self.assertEqual(self.step(), (2, "ic"))
        f.feed(625, 271, {"ic_p31": True, "ic_p41": True}, ROUTE_MAP)
        self.assertEqual(self.step(), (3, "ic"))
        f.entered_zone(HUB_MAP)
        f.feed(223, 301, {}, HUB_MAP)
        self.assertEqual(self.step(), (5, "hub"))
        f.feed(1200, 260, {"hub_waves": False}, HUB_MAP)               # (steps skipped: you are where you are)
        self.assertEqual(self.step(), (7, "hub"))
        f.entered_zone(BOSS_MAP)
        f.feed(-1, -79, {}, BOSS_MAP)
        self.assertEqual(self.step(), (8, "boss"))
        f.feed(300, 0, {"boss_kuroe": True, "boss_helpers": True}, BOSS_MAP)
        self.assertEqual(self.step(), (9, "boss"))                     # (not "After the fight" yet, right by it)
        f.feed(268, 65, {}, BOSS_MAP)
        f.feed(296, -24, {}, BOSS_MAP)
        self.assertEqual(f.way.steps[f.at].title, "After the fight: Kuroe and the doors")

    def test_without_the_map_file_the_place_tells_the_floor(self):
        f = self.f
        f.feed(534, 328)
        f.feed(557, 291)
        self.assertEqual(f.floor, "ic")
        f.entered_zone()
        for at in ((223, 301), (250, 269), (279, 254)):
            f.feed(*at)
        self.assertEqual(f.floor, "hub")
        f.entered_zone()
        f.feed(-1, -79)                                                # (many maps have floor there: by the entrance)
        self.assertEqual(f.floor, "boss")

    def test_a_side_trip_shows_while_you_are_there(self):
        f = self.f
        f.feed(300, 60, {}, ROUTE_MAP)
        side = f.guide.places["ic_treasure"].at[0]
        f.feed(*side, {"ic_treasure": False}, ROUTE_MAP)
        self.assertTrue(f.way.steps[f.at].optional)
        f.feed(300, 60, {"ic_treasure": False}, ROUTE_MAP)
        self.assertEqual(self.step(), (2, "ic"))

    def test_your_own_choice_of_the_way_stays(self):
        self.f.choose(0)
        self.f.feed(300, 60, {}, ROUTE_MAP)
        self.assertEqual(self.f.way_n, 0)
        self.f.choose(None)
        self.f.feed(300, 60, {}, ROUTE_MAP)
        self.assertIn("Ichigaya", self.f.way.title)


class Pictures(unittest.TestCase):
    def pixel(self, data, w, x, y):
        at = len(data) - 3 * w * (len(data) // (3 * w)) + 3 * (y * w + x)
        return tuple(data[at:at + 3])

    def test_a_room_and_its_door(self):
        o = ST.Outline({"box": [0, 0, 100, 50], "d": "M0 0H100V50H0Z", "gates": "M48 20H52V30H48Z"})
        v = MA.View(o.box, 120, 70, pad=10)
        data = MA.draw(o, v)
        self.assertTrue(data.startswith(b"P6\n120 70\n255\n"))
        at = lambda x, y: self.pixel(data, 120, *(round(n) for n in v.at(x, y)))
        self.assertEqual(at(25, 25), MA.FLOOR)
        self.assertEqual(self.pixel(data, 120, 1, 1), MA.GROUND)
        self.assertEqual(at(50, 25), MA.GATE)
        self.assertGreater(sum(at(25, 0)), sum(MA.FLOOR) + 150)        # (the wall's line)

    def test_a_room_that_is_not_closed_is_filled_from_a_place_in_it(self):
        o = ST.Outline({"box": [0, 0, 100, 50], "d": "M0 24V0H100V24M0 26V50H100V26"})
        v = MA.View(o.box, 120, 70, pad=10)
        at = lambda data, x, y: self.pixel(data, 120, *(round(n) for n in v.at(x, y)))
        self.assertEqual(at(MA.draw(o, v, [(50, 25)]), 30, 25), MA.FLOOR)

    def test_it_is_drawn_in_the_background_and_kept(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        maps, o = MA.Maps(root), ST.outline(HUB_MAP)
        v = MA.View(o.box, 230, 126)
        self.assertIsNone(maps.get(HUB_MAP, v))
        until = time.monotonic() + 10
        while (image := maps.get(HUB_MAP, v)) is None and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual((image.width(), image.height()), (230, 126))
        self.assertIs(maps.get(HUB_MAP, MA.View(o.box, 230, 126)), image)
        self.assertIsNotNone(maps.get(BOSS_MAP, v, wait=True))         # (a preview's: at once)
        self.assertIsNone(maps.get("no such map", v, wait=True))
        for n in range(MA.KEPT):                                       # so many others that it is dropped
            maps.get(HUB_MAP, MA.View(o.box, 40 + n, 40), wait=True)
        self.assertNotIn(image, maps.images.values())
        until = time.monotonic() + 10
        while maps.get(HUB_MAP, v) is None and time.monotonic() < until:
            time.sleep(0.01)
        self.assertIsNotNone(maps.get(HUB_MAP, v))                     # (and drawn again)


class MapFiles(unittest.TestCase):
    """The game's zone table: records of 1320 bytes, each naming the zone's map file."""

    def table(self, rows):
        out = b"\0" * Z.RECORD
        for zone, name, file in rows:
            raw = bytearray(Z.RECORD)
            struct.pack_into("<I", raw, 0, zone)
            raw[4:4 + len(name)] = name.encode()
            if file:
                at, text = file
                raw[at:at + len(text)] = text.encode()
            out += bytes(raw)
        return out + b"\0" * Z.RECORD

    def test_names_and_files(self):
        data = self.table([(1100301, ICHIGAYA, (128, "MD02_002_05.qmp")), (1100001, "Home II", (300, "MD02_002_12")),
                           (10101, "Shinjuku", None)])
        found = Z.parse(data, 2 * Z.RECORD)
        self.assertEqual(found, {1100301: ICHIGAYA, 1100001: "Home II", 10101: "Shinjuku"})
        self.assertEqual(found.maps, {1100301: ROUTE_MAP, 1100001: HUB_MAP})

    def test_kept_and_looked_up_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path, maps = os.path.join(folder, "names.json"), os.path.join(folder, "maps.json")
            names = Z.Names(path, maps)
            names.names = {1100301: ICHIGAYA}                          # (names kept before there were map files)
            table = Z.parse(self.table([(1100301, ICHIGAYA, (128, "MD02_002_05.qmp")), (10101, "Shinjuku", None)]),
                            Z.RECORD)
            with mock.patch.object(Z, "find_names", return_value=table) as look:
                self.assertIsNone(names.file(1, 1100301))
                until = time.monotonic() + 5
                while names.file(1, 1100301) is None and time.monotonic() < until:
                    time.sleep(0.01)
                self.assertEqual(names.file(1, 1100301), ROUTE_MAP)
                self.assertIsNone(names.file(1, 10101))                # (it has none: known, not looked for again)
                self.assertEqual(look.call_count, 1)
            time.sleep(0.1)
            self.assertEqual(Z.Names(path, maps).file(1, 1100301), ROUTE_MAP)

    def test_the_place_with_its_difficulty(self):
        app = types.SimpleNamespace(dungeon_rooms=None, zone_names=None)
        client = types.SimpleNamespace(reads=None, mem=None, label=lambda: "Hero")
        with mock.patch.object(Z.Entered, "read", return_value="Celu Tower (Bronze)"):
            self.assertEqual(Z.place_name(app, client, 550101, "Celu Tower"), "Celu Tower (Bronze)")
        self.assertEqual(Z.other_names(app, 550101), [])


if __name__ == "__main__":
    unittest.main()
