"""The map of every dungeon floor: the outlines made from the game's own files (tools/make_floor_maps.py,
assets/guides/maps), which dungeon a room belongs to (steps.names_of, tracker.lookup), a dungeon nobody knows
(tracker), the guide's window without steps (guides/floorview.py), and the walls in the Room Map (rooms.py).
The app's own data and made-up enemies; no game."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import math
import os
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

from imagine_overlay import megaten as MT, previews as PV, rooms as R, zones as Z
from imagine_overlay.guides import data as D, floorview as FV, mapart as MA, steps as ST, stepview as SV, tracker as TR
from imagine_overlay.overlays import enemies_left as EL
from test_guide_window import Window

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import make_floor_maps as MF  # noqa: E402

LOGIC, ABADDON, FOREST = "MD02_026_01", "MD02_023_01", "MD02_015_03"       # (the first two made by us, BABEL's)
ENTRY = "MD02_002_08"                                                    # a floor of Home II without steps


def qmp(parts, lines, points=1, version=1.0, more=b""):
    """A map file: `parts` [(number, kind)], `lines` [(part, x0, y0, x1, y1)] in the game's coordinates."""
    out = struct.pack("<fI", version, len(parts))
    for n, kind in parts:
        name = f"part{n}".encode()
        out += struct.pack("<IBB", n, kind, len(name)) + name
    half = len(lines) // 2
    out += struct.pack("<I", 2)
    for group in (lines[:half], lines[half:]):
        out += struct.pack("<8iI", 1, 100, 0, 0, 0, 0, 0, 0, len(group))
        out += b"".join(struct.pack("<I4i", *line) for line in group)
        out += struct.pack("<I", points)
        out += b"".join(struct.pack("<IiiIIf", n, 5, 5, 1, n, 2.5) for n in range(points))
    return out + more


def square(part, x, y, size):
    a, b, c, d = (x, y), (x + size, y), (x + size, y + size), (x, y + size)
    return [(part, *p, *q) for p, q in ((a, b), (b, c), (c, d), (d, a))]


class Made(unittest.TestCase):
    """tools/make_floor_maps.py: from a map file to an outline."""

    def test_walls_and_doors(self):
        room, door = square(1, -400, -200, 800), [(2, 0, 600, 100, 600)]
        for kind in (1, 2, 3):
            o = ST.Outline(MF.outline(qmp([(1, 0), (2, kind)], room + door)))
            self.assertEqual(o.box, (-20, -30, 20, 10))               # (20 to one, north up)
            self.assertEqual((len(o.lines), o.doors), (4, [(0, -30, 5, -30)]))
            self.assertEqual(o.walls[0][0], o.walls[0][-1])           # (one closed line)
            self.assertTrue(o.inside(0, 0))
            self.assertFalse(o.inside(25, 0))
        self.assertNotIn("gates", MF.outline(qmp([(1, 0)], room)))

    def test_every_line_once_and_joined(self):
        inner, open_end = square(1, 0, 0, 100), [(1, 1000, 0, 1100, 0), (1, 1100, 0, 1100, 100)]
        inner[1] = (1, *inner[1][3:], *inner[1][1:3])                 # (drawn the other way round)
        lines = square(1, -2000, -2000, 4000) + inner + open_end
        o = ST.Outline(MF.outline(qmp([(1, 0)], lines + inner[:2] + [(1, 7, 7, 7, 7)])))     # (two twice, one a point)
        want = {frozenset((ST.to_map(a, b), ST.to_map(c, d))) for _, a, b, c, d in lines}
        self.assertEqual({frozenset(((a, b), (c, d))) for a, b, c, d in o.lines}, want)
        self.assertEqual(len(o.lines), len(want))
        self.assertEqual(sorted(w[0] == w[-1] for w in o.walls), [False, True, True])

    def test_a_file_it_does_not_understand(self):
        good = square(1, 0, 0, 100)
        for data in (qmp([(1, 0)], good, version=2.0), qmp([(1, 0)], good, more=b"\0\0"), qmp([(1, 7)], good),
                     qmp([(1, 0)], good + [(9, 0, 0, 5, 5)]), qmp([(1, 1)], good), qmp([(1, 0)], good)[:-3]):
            with self.assertRaises((ValueError, struct.error)):
                MF.outline(data)

    def test_which_floors_are_made(self):
        zones = {"510101": "THEIRS", "530101": "OURS", "530102": "OURS", "40101": "A_TOWN", "600101": ""}
        self.assertEqual(MF.wanted(zones, {"THEIRS": {}}), ["OURS"])
        with tempfile.TemporaryDirectory() as game:
            folder = os.path.join(game, "Map", "Zone", "Model")
            os.makedirs(folder)
            for name in ("MD01_001_01.qmp", "readme.txt", "sewers.qmp"):
                open(os.path.join(folder, name), "w").close()
            self.assertEqual(list(MF.map_files(game)), ["MD01_001_01"])


class Shipped(unittest.TestCase):
    """The outlines that come with the app."""

    def test_every_one_can_be_used(self):
        ours = MT.floor_maps()
        self.assertGreaterEqual(len(ours), 42)
        self.assertFalse(set(ours) & set(MT.guide_maps()))
        for file in ours:
            o = ST.outline(file)
            self.assertIsNotNone(o, file)
            x0, y0, x1, y1 = o.box
            xs, ys = [v for s in o.lines for v in s[::2]], [v for s in o.lines for v in s[1::2]]
            self.assertEqual((min(xs), min(ys), max(xs), max(ys)), o.box, file)
            spots = [(x0 + (x1 - x0) * i / 40, y0 + (y1 - y0) * j / 40) for i in range(1, 40) for j in range(1, 40)]
            self.assertTrue(any(o.inside(*s) for s in spots), file)

    def test_every_one_is_drawn_with_its_floor(self):
        for file in MT.floor_maps():
            o, seen = ST.outline(file), []
            with mock.patch.object(MA, "_floor", side_effect=lambda *a, real=MA._floor: seen.append(real(*a)) or seen[-1]):
                data = MA.draw(o, MA.View(o.box, 150, 110, pad=4))
            self.assertEqual(len(data[data.index(b"255\n") + 4:]), 3 * 150 * 110, file)
            self.assertGreater(sum(map(bool, seen[0])), 100, file)

    def test_a_missing_file_is_none(self):
        self.assertIsNone(ST.outline("MD99_999_99"))
        self.assertFalse(FV.has_map("MD99_999_99") or FV.has_map(None) or FV.has_map(""))


class WhichDungeon(unittest.TestCase):
    """Rooms the game names otherwise than BABEL."""

    def test_the_floor_at_the_end_of_a_name(self):
        for room, dungeon in (("Logic Space Floor 3", "Logic Space"), ("Denshi Kairo 012F", "Denshi Kairo"),
                              ("Old Ichigaya Camp B12F", "Old Ichigaya Camp"), ("Home II", "Home II"),
                              ("TMG Building (False) South F05", "TMG Building (False)"), ("Room 13", "Room 13"),
                              ("Shinjuku Docks (B13F)", "Shinjuku Docks (B13F)"), ("Floor of Malice", "Floor of Malice"),
                              ("Old Tokyo Metro - To Ueno", "Old Tokyo Metro: Ueno (B)"), (None, "")):
            self.assertEqual(MT.dungeon_name(room), dungeon)

    def test_each_room_finds_its_guide(self):
        """As the game's zone table has them: (room, the other rooms on its map, its map file, the dungeon,
        whether it has steps)."""
        end, tmg = ["End of Days - Ichigaya", "Satan", "???"], ["TMG Building (False) North F01", "TMG Building (False)"]
        for room, others, file, dungeon, steps in (
                ("Satan", ["End of Days - Ichigaya", "???"], "MD02_033_04", "End of Days - Ichigaya", True),
                ("???", end, "MD02_033_06", "End of Days - Ichigaya", True),
                ("???", ["Masakado"], "MD02_025_01", "???", True),
                ("Masakado", ["???"], "MD01_003_02", "???", True),
                ("TMG Building (False) North F02", tmg, "MD03_003_10", "TMG Building (False)", True),
                ("Demon World", tmg, "MD02_031_02", "TMG Building (False)", True),
                ("TMG Building", [], "MD03_003_02", "TMG Building", True),
                ("Egg Space", ["Chamber of Creation"], "MD02_006_03", "Chamber of Creation", True),
                ("Shinjuku Docks (B14F)", ["Shinjuku Docks (B13F)"], "MD01_002_05", "Shinjuku Docks (B13F)", True),
                ("Denshi Kairo 036F", ["Denshi Kairo 035F"], "MD02_003_03", "Denshi Kairo", True),
                ("Nakano Boundless Domain Floor 04", ["Nakano Boundless Domain"], "MD02_025_02",
                 "Nakano Boundless Domain", True),
                ("Virtual Beach: South Country", [], "MD01_004_04", "Virtual Beach-Southern Country", True),
                ("Home II", ["Home II Shinagawa Waterway Route"], ENTRY, "Home II", True),
                ("Expert Logic Space Floor 12", ["Expert Logic Space Floor 11"], LOGIC, "Expert Logic Space", False),
                ("Shinagawa Ice Cave (Land)", ["Celu Tower (Land)"], "MD02_017_02", "Shinagawa Ice Cave (Land)", False),
                ("Celu Tower (Land)", ["Shinagawa Ice Cave (Land)"], "MD03_002_02", "Celu Tower (Land)", False),
                ("Tiger Nest", ["Nakano Forest"], "MD02_012_01", "Tiger Nest", False)):
            found = TR.lookup({}, 1000101, room, others, file)
            self.assertEqual(found[0], D.key(dungeon), room)
            guide = ST.guide_of(room, others, file)
            self.assertEqual(guide is not None and guide.name, dungeon if steps else False, room)
            self.assertIs(ST.guide_of(found[1]["room"], others, file), guide, room)     # (the window's and rooms.py's)

    def test_without_its_map_file_as_before(self):
        self.assertEqual(TR.lookup({}, 1260108, "???", ["End of Days - Ichigaya", "Satan"])[0], "end of days - ichigaya")
        self.assertEqual(TR.lookup({}, 1240107, "Masakado", ["???"])[0], "???")
        self.assertIsNone(TR.lookup({}, 1000101, "Tree Forest", []))

    def test_your_own_guide_comes_first(self):
        own = D.clean({"dungeon": "Satan", "floors": [{"name": "1F", "route": ["Go."]}]})
        found = TR.lookup({"satan": own}, 1260106, "Satan", ["End of Days - Ichigaya"], "MD02_033_04")
        self.assertEqual((found[0], found[1]["own"]), ("satan", own))


class NobodyKnows(unittest.TestCase):
    """A dungeon that neither BABEL nor you have a guide for."""

    def setUp(self):
        self.t = TR.Tracker()

    def feed(self, now, name="Tree Forest", zone=642001, fight=True, **more):
        return self.t.feed(1, zone, name, {}, now, file="MD02_015_04", fight=fight, **more)

    def test_its_map_shows_once_enemies_are_there(self):
        self.assertIsNone(self.feed(0, fight=False))
        self.assertIsNone(self.feed(60, fight=False))                 # (a lobby: never)
        self.assertEqual(self.feed(61), ("show", {"own": None, "room": "Tree Forest"}, 0))
        self.assertIsNone(self.feed(62))                              # (once a run)

    def test_not_before_the_game_could_say_its_full_name(self):
        self.assertIsNone(self.feed(0, "Celu Tower", 550101))
        self.assertIsNone(self.feed(1, "Celu Tower", 550101))
        self.assertEqual(self.feed(2, "Celu Tower (Gold)", 550101)[1]["room"], "Celu Tower (Gold)")
        self.assertIsNone(self.feed(9, "Celu Tower (Gold)", 550101))
        self.assertIsNone(self.feed(10, "Tree Forest"))               # (another room: the wait starts again)
        self.assertIsNone(self.feed(10 + TR.NOBODY_KNOWS - 0.1, "Tree Forest"))
        self.assertEqual(self.feed(10 + TR.NOBODY_KNOWS, "Tree Forest")[0], "show")

    def test_only_in_dungeons_with_a_name_and_not_when_hidden(self):
        for more in ({"zone": 40101}, {"name": "???"}, {"name": None}, {"hidden": ("tree forest",)}):
            self.setUp()
            self.feed(0, **more)
            self.assertIsNone(self.feed(9, **more), more)
        self.setUp()
        self.feed(0, "???", others=("Old Ichigaya Camp B12F",))       # (by its map's named rooms, without a floor)
        self.assertEqual(self.feed(9, "???", others=("Old Ichigaya Camp B12F",))[1]["room"], "Old Ichigaya Camp")

    def test_a_closed_client_is_forgotten(self):
        self.feed(0)
        self.t.forget(1)
        self.assertEqual((self.t.unknown, self.t.where), ({}, {}))


def here(file, me=None, foes=(), room=None):
    """rooms.Here as it is on the floor of map `file`: you at `me`, enemies at `foes`; with `room`, in its guide."""
    rooms = R.Rooms(types.SimpleNamespace(label=lambda: "Hero"))
    rooms.zone, rooms.file, rooms.me = 990101, file, me
    guide = ST.guide(room) if room else None
    follower = ST.Follower(guide, room) if guide else None
    if follower and me:
        follower.feed(*me, {}, file)
        rooms.guide_is(guide if follower.floor else None, follower.floor, follower.way)
    listed = {}
    for i, (x, y) in enumerate(foes):
        foe = R.Foe("Slime", x, y, i)
        foe.hp = foe.max_hp = 100
        listed[i] = (foe, False)
    rooms.at = 1.0
    rooms.feed(listed, 1.0)
    return types.SimpleNamespace(rooms=rooms, state=rooms.state(1.0), file=file, follower=follower)


class TheWindow(Window):
    def show(self, room, file, now=None):
        self.client._here = now
        self.p.open({"own": None, "room": room, "file": file})
        if self.p.steps is not None:
            self.p.steps.wait = True
        return self.texts()

    def test_the_large_one(self):
        said = self.show("Momi Forest", FOREST, here(FOREST, (0, 0), [(5, 5), (9, 2), (12, 8)]))
        self.assertIsInstance(self.p.steps, FV.FloorView)
        self.assertEqual(self.size, (900, 477 + 20))
        for text in ("DUNGEON GUIDE  ·  Momi Forest", "This Room", "3 of 3 left", "You", "Enemy", "Door",
                     "Guide and map: BABEL by Rubito", "The map follows you automatically."):
            self.assertIn(text, said)
        for text in ("This step", "Cleared", "Return to My Step"):
            self.assertNotIn(text, said)
        self.assertEqual([k for k, _ in self.p.tabs()][0], "guide")
        self.assertTrue(any(i[0] == "step" for i in self.p.build()))        # (the text guide beside it)
        self.assertEqual(self.p.steps.map_marks, [])
        self.assertIsNone(self.p.steps.note())

    def test_the_small_one_and_switching(self):
        for foes, line in (([(5, 5), (9, 2)], "2 of 2 left"), ([], "There are no enemies near you.")):
            self.app.settings["guide_open_as"] = "small"
            self.p.key = None
            said = self.show("Momi Forest", FOREST, here(FOREST, (0, 0), foes))
            self.assertTrue(self.p.small)
            self.assertIn("Momi Forest", said)
            self.assertIn(line, said)
        self.p.clicked("large")
        self.assertFalse(self.p.small)
        self.assertIn("DUNGEON GUIDE  ·  Momi Forest", self.texts())
        self.app.settings["guide_open_as"], self.p.key = "header", None
        self.show("Momi Forest", FOREST)
        self.assertTrue(self.p.folded)

    def test_it_is_the_floor_you_are_on(self):
        now = here(FOREST, (0, 0))
        self.show("Momi Forest", FOREST, now)
        with mock.patch.object(MA.Maps, "get", return_value=None) as get:
            self.texts()
            now.file = now.rooms.file = ABADDON
            self.texts()
            now.file = None                                          # (not known for a moment: the one it opened on)
            self.texts()
        self.assertEqual([c.args[0] for c in get.call_args_list], [FOREST, ABADDON, FOREST])
        now.file = "MD99_999_99"
        self.assertIn("No map is available for this floor.", self.texts())

    def test_what_is_babels(self):
        for room, file, said in (("Momi Forest", FOREST, "Guide and map: BABEL by Rubito"),
                                 ("Inside Abaddon", ABADDON, "Guide: BABEL by Rubito"),
                                 ("Tree Forest", FOREST, "Map: BABEL by Rubito"), ("Tree Forest", ABADDON, None)):
            texts = self.show(room, file, here(file, (0, 0)))
            self.assertEqual([t for t in texts if "BABEL" in t and "Rubito" in t], [said] if said else [], (room, file))
            self.p.close_guide()

    def test_a_dungeon_nobody_knows(self):
        said = self.show("Tree Forest", "MD02_015_04", here("MD02_015_04", (0, 0)))
        self.assertTrue(any(t.startswith("There is no guide for this dungeon yet.") for t in said))
        self.assertFalse(any("BABEL" in t for t in said))
        self.p.close_guide()
        self.show("Tree Forest", None)
        self.assertIsNone(self.p.steps)
        self.assertIn(("text", "No information is available for this dungeon yet.", EL.COLORS["faint"], 0, ""),
                      self.p.build())

    def test_your_guides_floors(self):
        own = D.clean({"dungeon": "Momi Forest", "floors": [{"name": "1F", "route": ["Go east."]},
                                                          {"name": "2F", "route": ["Go west."]}]})
        self.p.open({"own": own, "room": "Momi Forest", "file": FOREST})
        self.assertIn("next", dict(self.p.head_buttons()))
        self.assertIn(("step", 1, "Go east.", 12), [(*i[:3], 12) for i in self.p.build() if i[0] == "step"])
        self.p.clicked("next")
        self.assertEqual(self.p.floor, 1)
        self.p.view = SV.SMALL
        self.assertNotIn("next", dict(self.p.head_buttons()))
        self.p.close_guide()
        self.p.open(own)                                             # (the guide maker's Show Guide: no map file)
        self.assertIsNone(self.p.steps)

    def test_from_one_dungeon_to_the_next(self):
        self.show("Momi Forest", FOREST, here(FOREST, (0, 0)))
        self.show("Home II", "MD02_002_12", PV.Previews.sample_run(2, 8))
        self.assertIsInstance(self.p.steps, SV.StepView)
        self.assertNotIsInstance(self.p.steps, FV.FloorView)
        self.show("Inside Abaddon", ABADDON, here(ABADDON, (0, 0)))
        self.assertIsInstance(self.p.steps, FV.FloorView)
        first = self.p.steps
        self.show("Inside Abaddon", ABADDON, here(ABADDON, (0, 0)))
        self.assertIs(self.p.steps, first)
        self.show("Home II", ENTRY)
        self.p.steps = FV.FloorView(self.p, "Home II", ENTRY)        # (its steps found only later)
        self.show("Home II", ENTRY)
        self.assertTrue(self.p.steps.has_steps)

    def looking(self, zones, start):
        """The popup looks at which room you are in, a client in `zones` {zone: (name, map file)}."""
        self.zone = start
        self.app.guide_tracker, self.app.guides, self.app.dungeon_rooms = TR.Tracker(), {}, None
        names = types.SimpleNamespace(of=lambda pid, z: zones[z][0], others=lambda z: [], file=lambda pid, z: zones[z][1])
        self.app.zone_names = names
        self.client.pid, self.client.reads = 1, types.SimpleNamespace(zone=lambda: self.zone)
        self.client.label = lambda: "Hero"
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(Z, "place_name", lambda app, client, zone, room: room).start()

    def look(self, after=1.0):
        self.now = getattr(self, "now", 100.0) + after
        with mock.patch("imagine_overlay.guides.popup.time.monotonic", lambda: self.now):
            self.p.look()

    def test_opened_on_a_floor_without_a_map(self):
        self.looking({570104: ("Shibuya Quartz", "MD03_006_05"), 570105: ("Shibuya Quartz", "MD03_006_06"),
                      640101: ("Momi Forest", FOREST)}, 570104)
        self.look()
        self.assertEqual((self.p.mode, self.p.steps, self.p.folded), ("open", None, True))
        self.zone = 570105
        self.look()
        self.assertIsInstance(self.p.steps, FV.FloorView)
        self.assertTrue(self.p.folded)                               # (as it was: only the map is there now)

    def test_a_dungeon_nobody_knows_opens_with_its_enemies(self):
        self.looking({642001: ("Tree Forest", "MD02_015_04"), 642101: ("A Lobby", "MD99_999_99")}, 642001)
        now = self.client._here = here("MD02_015_04", (0, 0))
        now.rooms.zone = 642001
        for _ in range(5):
            self.look()
        self.assertIsNone(self.p.mode)
        now.rooms.packs = {"?1": object()}
        now.rooms.zone = 1                                           # (still the enemies of the room before)
        self.look()
        self.assertIsNone(self.p.mode)
        now.rooms.zone = 642001
        self.look()
        self.assertEqual((self.p.mode, self.p.name()), ("open", "Tree Forest"))
        self.p.close_guide()
        self.zone = now.rooms.zone = 642101                          # (without a map there is nothing to show)
        for _ in range(5):
            self.look()
        self.assertIsNone(self.p.mode)


class FloorsWithoutSteps(Window):
    """A dungeon with steps, on a floor they have nothing of."""

    def test_the_floor_you_are_on_is_shown(self):
        now = here(ENTRY, (0, 0), [(6, 6)], "Home II")
        f = now.follower
        self.assertEqual((f.floor, f.elsewhere, f.standing), (None, ENTRY, ENTRY))
        self.open(now, "Home II", file=ENTRY)
        view, said = self.p.steps, self.texts()
        self.assertEqual((view.floor, view.shown_map()), (ENTRY, (ENTRY, True)))
        self.assertIn("This Floor", said)
        self.assertIn("You", said)
        self.assertNotIn("Return to My Step", said)
        self.p.pressed("floor:hub")
        said = self.texts()
        self.assertEqual(view.shown_map(), ("MD02_002_12", False))
        self.assertNotIn("You", said)
        self.assertIn("Return to My Step", said)
        self.p.pressed(f"floor:{ENTRY}")
        self.assertEqual((view.floor_picked, view.floor), (None, ENTRY))
        self.p.pressed("step:2")                                     # (a step's own map, and yours again)
        self.assertNotEqual(view.floor, ENTRY)
        self.p.pressed(f"floor:{ENTRY}")
        self.assertEqual(view.shown_map(), (ENTRY, True))
        f.feed(*PV.Previews.sample_room(2, 8).me, {}, "MD02_002_12") if hasattr(PV.Previews.sample_room(2, 8), "me") else \
            f.feed(1235, 285, {}, "MD02_002_12")
        self.texts()
        self.assertEqual((f.floor, f.elsewhere, view.floor), ("hub", None, "hub"))

    def test_no_floor_is_guessed_when_the_game_says_which(self):
        g = ST.guide("Home II")
        hub = g.outline("hub")
        spot = next((x, y) for x in range(1000, 1500, 10) for y in range(100, 500, 10) if hub.inside(x, y))
        self.assertIsNotNone(g.floor(None, [spot]))
        self.assertIsNone(g.floor(ENTRY, [spot]))
        self.assertIsNotNone(g.floor("MD99_999_99", [spot]))         # (a file nobody has: by the walls, as before)


class Around(unittest.TestCase):
    def test_a_very_long_floor_in_part(self):
        box = (-100, 0, 100, 2000)
        self.assertEqual(FV.around(box, None), box)
        self.assertEqual(FV.around((0, 0, 700, 200), (5, 5)), (0, 0, 700, 200))
        for y in (0, 10, 480, 1000, 1711, 2000, 2050):
            x0, y0, x1, y1 = FV.around(box, (0, y))
            self.assertEqual((x0, x1, y1 - y0), (-100, 100, 600))
            self.assertTrue(0 <= y0 and y1 <= 2000)
            self.assertTrue(y0 <= min(2000, y) <= y1, y)
            self.assertGreaterEqual(min(y - y0, y1 - y) + 1, 200 if 300 < y < 1700 else -60)
        self.assertEqual(FV.around(box, (0, 1000)), FV.around(box, (0, 1040)))      # (in steps)
        flat = FV.around((0, -100, 2000, 100), (1000, 0))
        self.assertEqual((flat[1], flat[3], flat[2] - flat[0]), (-100, 100, 600))


class TheRoomMap(Window):
    """Enemy Tracker on a floor without steps."""

    def test_the_walls_of_your_room(self):
        o = ST.outline(ENTRY)
        me = next((x, y) for x in range(400, 1500, 7) for y in range(-300, 500, 7)
                  if o.inside(x, y) and all(ST._off(x, y, *s) > 15 for s in o.lines))
        now = here(ENTRY, me, [(me[0] + 5, me[1] + 5)])
        box = now.rooms.room_box()
        room = o.room([(me[0] + 5, me[1] + 5)])
        self.assertTrue(all(abs(a - b) <= 60 for a, b in zip(box, room)), (box, room))
        self.client._here = now
        c = self.canvas
        with mock.patch.object(MA.Maps, "get", return_value=None) as get:
            EL.paint_room(self.app, c, 0, 0, 250, 170, now.state, now.rooms, self.p.font(8), True)
            self.assertEqual(get.call_args.args[0], ENTRY)
            now.rooms.file = None                                    # (no map known: the enemies all the same)
            get.reset_mock()
            EL.paint_room(self.app, c, 0, 0, 250, 170, now.state, now.rooms, self.p.font(8), True)
            get.assert_not_called()

    def test_enemies_behind_a_wall_are_not_your_rooms(self):
        o = ST.outline(ENTRY)
        spots = [(x, y) for x in range(0, 1500, 20) for y in range(-300, 560, 20) if o.inside(x, y)]
        me, other = next((a, b) for a in spots for b in spots if 90 < math.dist(a, b) < 200 and not o.in_sight(a, b)
                         and all(not o.in_sight(a, (b[0] + d, b[1])) for d in (-4, 4)))
        self.assertIsNone(here(ENTRY, me, [other]).state)
        self.assertEqual(here(None, me, [other]).state.left, 1)      # (without a map: whoever is near)
        self.assertEqual(here(ENTRY, me, [(me[0] + 4, me[1]), other]).state.left, 1)


if __name__ == "__main__":
    unittest.main()
