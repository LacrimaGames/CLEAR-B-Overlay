"""Those who fight on your side (Susano-o in Mound of Masakado): the game lists them with the enemies, but they
never count as one, a room is clear without them, and the maps show them as "Ally". And the Four Kings of the
same dungeon, who come one after another, each at a place of his own. BABEL's real guide; no game."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import json
import os
import types
import unittest
from unittest import mock

from imagine_overlay import i18n as L, megaten as MT, rooms as R
from imagine_overlay.guides import mapview as MV, steps as ST
from imagine_overlay.overlays import enemies_left as EL
from test_guide_window import Window

NAME = "Mound of Masakado"
HIDDEN = "???"


def everyone():
    """BABEL's 85 guides with steps, as they are in the file."""
    with open(os.path.join(MT.FOLDER, "dungeon-guides.json"), encoding="utf-8") as f:
        return json.load(f)["guides"]


def places(guide, key):
    return guide.places[key].at[0]


class Run:
    """A room of Mound of Masakado, played by hand: what is there, and what the app says of it."""

    def __init__(self, floor, me=None, guide=None, learned=None):
        self.g = guide or ST.guides(HIDDEN)[0]
        self.floor, self.file = floor, self.g.floors[floor]["file"]
        self.r, self.f = R.Rooms(types.SimpleNamespace(label=lambda: "x"), learned), ST.Follower(self.g, HIDDEN)
        self.r.zone, self.r.file = 1240100, self.file
        self.r.me = me or self.g.places[f"{floor}_start"].at[0]
        self.now, self.foes, self.n = 0.0, {}, 0
        self.f.feed(*self.r.me, {}, self.file)
        self.r.guide_is(self.g, self.f.floor, self.f.way)

    def add(self, name, at, n=1, hp=100):
        new = []
        for i in range(n):
            self.n += 1
            foe = self.foes[self.n] = R.Foe(name, at[0] + 4 * i, at[1] - 3 * i, self.n)
            foe.hp = foe.max_hp = hp
            new.append(foe)
        return new

    def look(self, wait=0.2):
        self.now += wait
        self.r.at = self.now
        self.r.feed({i: (foe, False) for i, foe in self.foes.items()}, self.now)
        self.f.feed(*self.r.me, self.r.beaten(self.now), self.file)
        self.r.guide_is(self.g, self.f.floor, self.f.way)
        return self.r.state(self.now)

    def here(self):
        return types.SimpleNamespace(rooms=self.r, state=self.look(), file=self.file, follower=self.f)


def kill(foes):
    for foe in foes:
        foe.hp = 0


class Counting(unittest.TestCase):
    def test_who_is_an_ally(self):
        found = {(g["name"], p.key) for g in everyone()
                 for made in ST.guides(g["name"]) for p in made.places.values() if p.ally}
        self.assertEqual(found, {(HIDDEN, "r4_ally"), (HIDDEN, "r5_ally"), (HIDDEN, "r6_ally")})
        for g in ST.guides(HIDDEN):
            self.assertFalse(g.places["r5_ally"].fight)
            self.assertTrue(g.places["r3_susa"].fight)
            for step in g.steps:
                self.assertFalse([k for k in step.packs if k.endswith("ally")])
            self.assertIs(g.ally("r5", "SUSANO-O"), g.places["r5_ally"])
            self.assertIs(g.ally("r5", "Susanoo"), g.places["r5_ally"])
            for floor, name in (("r3", "Susano-o"), ("r5", "Atavaka"), ("r5", ""), ("r5", None), (None, "Susano-o")):
                self.assertIsNone(g.ally(floor, name))

    def test_the_room_is_clear_without_him(self):
        for guide in ST.guides(HIDDEN):
            run = Run("r5", guide=guide)
            ally = run.add("Susano-o", places(guide, "r5_ally"))
            foes = run.add("Atavaka", places(guide, "r5_ata")) + run.add("Yaksa", places(guide, "r5_ata"), 4)
            s = run.look()
            self.assertEqual((s.kind, s.label, s.left, s.of), ("fight", "Atavaka", 5, 5))
            self.assertNotIn(ally[0], [f for f, _ in s.foes] + [f for f, _ in run.r.foes()])
            self.assertEqual([f for f, _ in run.r.allies.values()], ally)
            title = run.f.way.steps[run.f.at].title
            kill(foes[1:])
            self.assertEqual(run.look().left, 1)
            kill(foes)
            s = run.look()
            self.assertEqual((s.kind, s.left, EL.sentence(s)[0]), ("clear", 0, "The room is clear."))
            self.assertEqual(run.r.beaten(), {"r5_ata": True, "r5_ally": False})
            self.assertEqual((title, run.f.way.steps[run.f.at].title),
                             ("Beat Atavaka and his Yaksa", "Beat Amaterasu and her three helpers"))
            self.assertIsNone(run.look(R.CLEAR_FOR + 1))              # (nothing more to say, he still being there)

    def test_he_stands_among_the_enemies(self):
        run = Run("r5")
        foes = run.add("Atavaka", places(run.g, "r5_ata"), 1) + run.add("Yaksa", places(run.g, "r5_ata"), 4)
        run.look()
        run.add("Susano-o", places(run.g, "r5_ata"))                   # (he comes, right beside Atavaka)
        self.assertEqual((run.look().left, run.look().of), (5, 5))
        kill(foes)
        self.assertEqual(run.look().kind, "clear")

    def test_in_room_three_you_fight_him(self):
        run = Run("r3")
        foes = run.add("Susano-o", places(run.g, "r3_susa"))
        run.r.me = foes[0].x, foes[0].y + 20
        s = run.look()
        self.assertEqual((s.kind, s.label, s.left, run.r.allies), ("fight", "Susano-o", 1, {}))
        kill(foes)
        self.assertEqual(run.look().kind, "clear")

    def test_before_the_floor_is_known(self):
        run = Run("r5")
        run.r.guide_is(None, None, None)
        foes = run.add("Atavaka", places(run.g, "r5_ata")) + run.add("Susano-o", places(run.g, "r5_ally"))
        run.r.feed({f.eid: (f, False) for f in foes}, 0.0)
        self.assertEqual((sum(p.left for p in run.r.packs.values()), run.r.allies), (2, {}))
        run.r.guide_is(run.g, "r5", run.f.way)
        s = run.look()
        self.assertEqual((s.left, len(run.r.allies)), (1, 1))

    def test_alone_dead_or_not_read_yet(self):
        run = Run("r5")
        ally = run.add("Susano-o", places(run.g, "r5_ally"))
        self.assertIsNone(run.look())                                  # (no enemy there: nothing to say)
        self.assertEqual((len(run.r.allies), run.r.packs), (1, {}))
        ally[0].hp = None
        run.look()
        self.assertEqual(len(run.r.allies), 1)
        kill(ally)
        run.look()
        self.assertEqual((run.r.allies, run.r.packs), ({}, {}))
        ally[0].hp = 50
        run.look()
        self.assertEqual(len(run.r.allies), 1)
        run.foes.clear()                                               # (he leaves)
        run.look()
        self.assertEqual((run.r.allies, run.r.packs), ({}, {}))
        run.foes[ally[0].eid] = ally[0]
        run.look()
        run.r.leave()
        self.assertEqual(run.r.allies, {})

    def test_elsewhere_the_name_means_nothing(self):
        rooms = R.Rooms(None)
        rooms.zone, rooms.me = 1200000, (0.0, 0.0)
        foe = R.Foe("Susano-o", 10, 10, 1)
        foe.hp = foe.max_hp = 100
        rooms.at = 1.0
        rooms.feed({1: (foe, False)}, 1.0)
        self.assertEqual((rooms.state(1.0).left, rooms.allies), (1, {}))

    def test_he_shows_which_way_it_goes(self):
        run = Run("r5")
        joined = next(n for n, w in enumerate(run.g.ways) if "r5_ally" in w.places)
        run.f.way_n = next(n for n, w in enumerate(run.g.ways) if "r5_ally" not in w.places)
        run.add("Atavaka", places(run.g, "r5_ata"))
        other = run.f.way_n
        run.look()
        self.assertEqual(run.f.way_n, other)
        run.add("Susano-o", places(run.g, "r5_ally"))
        run.look()
        self.assertEqual(run.f.way_n, joined)

    def test_the_kings_come_one_after_another(self):
        for ally in (True, False):
            run = Run("r4")
            if ally:
                run.add("Susano-o", places(run.g, "r4_ally"))
            kings = ["r4_zou", "r4_kou", "r4_jik", "r4_bis"]
            for n, key in enumerate(kings):
                label = run.g.places[key].label
                foes = run.add("King", places(run.g, key), 5)
                s = run.look()
                self.assertEqual((s.kind, s.label, s.left, s.of), ("fight", label, 5, 5))
                kill(foes)
                s = run.look()
                if key == kings[-1]:
                    self.assertEqual((s.kind, s.label), ("clear", label))
                    self.assertTrue(run.f.way.steps[run.f.at].title.startswith("Beat Atavaka"))
                else:
                    self.assertEqual((s.kind, s.label, EL.sentence(s)[0]),
                                     ("next", run.g.places[kings[n + 1]].label, "The next wave is coming."))
                    self.assertIsNotNone(run.look(R.CLEAR_FOR + 1))
            self.assertIsNone(run.look(R.CLEAR_FOR + 1))

    def test_no_king_comes_after_all(self):
        run = Run("r4")
        kill_me = run.add("King", places(run.g, "r4_zou"), 5)
        run.look()
        kill(kill_me)
        run.look()
        self.assertIsNone(run.look(R.NEXT_FOR + 1))

    def test_who_takes_turns(self):
        turns = {(g["name"], p.key): p.turn for g in everyone()
                 for made in ST.guides(g["name"]) for p in made.places.values() if p.turn}
        self.assertEqual(turns, {(HIDDEN, "r4_zou"): 1, (HIDDEN, "r4_kou"): 2, (HIDDEN, "r4_jik"): 3, (HIDDEN, "r4_bis"): 99})
        g = ST.guides(HIDDEN)[0]
        self.assertIsNone(g.after([]))
        self.assertIsNone(g.after([g.places["r5_ata"]]))
        self.assertEqual(g.after([g.places["r4_jik"], g.places["r4_zou"]]).key, "r4_bis")


class Shown(Window):
    def play(self, ally=True, **more):
        run = Run("r5")
        if ally:
            run.add("Susano-o", places(run.g, "r5_ally"))
        run.enemies = run.add("Atavaka", places(run.g, "r5_ata")) + run.add("Yaksa", places(run.g, "r5_ata"), 4)
        return run

    def dots(self):
        return [i for i in self.canvas.find_all() if self.canvas.type(i) == "oval" and
                self.canvas.itemcget(i, "state") != "hidden" and self.canvas.itemcget(i, "fill") == MV.ALLY]

    def test_the_large_guide(self):
        run = self.play()
        said = self.open(run.here(), HIDDEN)
        self.assertIn("5 of 5 left", said)
        self.assertEqual(said.count("Ally"), 1)                        # (in the legend)
        self.assertFalse([t for t in said if "your ally" in t])
        self.assertEqual(len(self.dots()), 2)                          # (on the map, and in the legend)
        self.assertNotIn("r5_ally", {k for _, k in self.marks()})
        kill(run.enemies)
        self.client._here = run.here()
        self.p.steps.look()
        said = self.texts()
        self.assertIn("The room is clear.", said)
        self.assertFalse([t for t in said if "your ally" in t])

    def test_the_dungeons_real_name(self):
        """The game calls its rooms "???"."""
        said = self.open(self.play().here(), HIDDEN)
        self.assertTrue([t for t in said if t.startswith(f"DUNGEON GUIDE  ·  {NAME}  ·  Step")], said[:5])
        self.assertFalse([t for t in said if "???" in t])
        self.assertEqual((self.p.name(), self.p.key), (NAME, HIDDEN))

    def test_he_is_not_there(self):
        said = self.open(self.play(ally=False).here(), HIDDEN)
        self.assertNotIn("Ally", said)
        self.assertEqual(self.dots(), [])
        self.assertIn(("place", "r5_ally"), self.marks())              # (where the guide says he will be)

    def test_the_small_guide_and_the_room_map(self):
        self.s["guide_view"] = "small"
        run = self.play()
        here = run.here()
        self.p.view = "small"
        said = self.open(here, HIDDEN)
        self.p.view = "small"
        said = self.texts()
        self.assertIn("5 left", said)
        self.assertIn("Ally", said)
        self.assertEqual(len(self.dots()), 1)

    def test_no_room_map_beside_the_small_guide(self):
        """The small guide's map is the Room Map's: only one of them shows."""
        run = self.play()
        here = run.here()
        self.open(here, HIDDEN)
        room_map, self.ov.unlocked = self.ov.room_map, False
        self.assertTrue(room_map.has_content())                        # (the large guide: the whole floor)
        self.p.view = "small"
        self.assertFalse(room_map.has_content())
        self.assertTrue(self.ov.enemies_left.has_content())            # (the number stays)
        self.ov.unlocked = True
        self.assertTrue(room_map.has_content())                        # (there to be moved)
        self.ov.unlocked = False
        self.p.folded = True
        self.assertTrue(room_map.has_content())                        # (only its header: no map)
        self.p.folded = False
        self.app.settings["dungeon_guide"] = False
        self.assertTrue(room_map.has_content())                        # (turned off)
        self.app.settings["dungeon_guide"] = True
        with mock.patch.object(EL.PG, "kind_on", lambda app, kind: kind != "guide"):
            self.assertTrue(room_map.has_content())                    # (its plugin is off)
        self.assertFalse(room_map.has_content())
        self.p.close_guide()
        self.assertTrue(room_map.has_content())
        kill(run.enemies)
        here.state = run.look()
        self.assertFalse(room_map.has_content())                       # (the room is clear)

    def test_the_arrow_never_points_to_him(self):
        run = self.play()
        self.client._here = run.here()
        ally = next(f for f, _ in run.r.allies.values())
        run.r.me = ally.x, ally.y                                      # (he is the nearest one)
        self.client._here.state = run.look()
        kill(run.enemies[:4])
        self.client._here.state = run.look()
        arrow = next(o for o in vars(self.ov).values() if isinstance(o, EL.RoomArrow))
        self.assertEqual(arrow.target(0.0).eid, run.enemies[4].eid)
        kill(run.enemies)
        self.client._here.state = run.look()
        self.assertIsNone(arrow.target(0.0))

    def test_in_every_language(self):
        run = self.play()
        here = run.here()
        for lang, word in (("es", "Aliado"), ("pt", "Aliado")):
            L.use(lang)
            L.install()
            self.assertIn(word, self.open(here, HIDDEN))


if __name__ == "__main__":
    unittest.main()
