"""Enemy Tracker (rooms.py, overlays/enemies_left.py): the enemies of the room you are in, its waves, what
opens the door, enemies the game lost sight of, what is learned of rooms without a map, and the three
overlays. A made-up client; Home II's real map."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import copy
import os
import struct
import tempfile
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, plugins as PG, previews as PV, rooms as R, theme as T, whatsnew as WN
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.guides import steps as ST
from imagine_overlay.overlays import enemies_left as EL
from imagine_overlay.world import MAX_HP_AT

ICHIGAYA, HUB = "Home II Ichigaya Ruins Route", 1100001


class Fight:
    """A Rooms fed by hand: enemies that appear, die, and get out of the client's reach."""

    def __init__(self, guide=True, learned=None, zone=HUB):
        self.r, self.now, self.next = R.Rooms(None, learned), 0.0, 1
        self.r.zone, self.r.me = zone, (0.0, 0.0)
        self.foes, self.far = {}, set()
        if guide:
            g = ST.guide(ICHIGAYA)
            self.r.guide_is(g, "hub", g.ways[-1])
            self.at = lambda key: g.places[key].at[0]

    def spawn(self, at, n=1, spread=6.0, name="Slime"):
        new = []
        for i in range(n):
            foe = R.Foe(name, at[0] + spread * (i % 5), at[1] + spread * (i // 5), self.next)
            foe.hp = foe.max_hp = 100
            self.foes[self.next] = foe
            new.append(self.next)
            self.next += 1
        return new

    def kill(self, ids):
        for e in ids:
            self.foes[e].hp = 0

    def look(self, me=None, wait=0.2):
        self.now += wait
        self.r.me, self.r.at = me or self.r.me, self.now
        self.r.feed({e: (f, False) for e, f in self.foes.items() if e not in self.far}, self.now)
        return self.r.state(self.now)


class Counting(unittest.TestCase):
    def test_one_pack_then_the_door(self):
        f = Fight()
        at = f.at("hub_p2")
        pack = f.spawn(at, 15)
        s = f.look(at)
        self.assertEqual((s.kind, s.label, s.left, s.of, s.waves, s.optional),
                         ("fight", "South room pack", 15, 15, 1, False))
        self.assertIn("door east", s.says)
        f.kill(pack[:9])
        self.assertEqual(f.look().left, 6)
        f.kill(pack)
        s = f.look()
        self.assertEqual((s.kind, s.door), ("clear", True))
        self.assertEqual(f.r.beaten(), {"hub_p2": True})
        self.assertIsNone(f.look(wait=R.CLEAR_FOR + 1))                # (shown for a moment)

    def test_four_waves(self):
        f = Fight()
        at = f.at("hub_waves")
        for wave in range(1, 5):
            pack = f.spawn(at, 20)
            s = f.look(at)
            self.assertEqual((s.kind, s.left, s.wave, s.waves), ("fight", 20, wave, 4))
            self.assertEqual(f.r.beaten(), {"hub_waves": False})
            f.kill(pack)
            s = f.look()
            self.assertEqual(s.kind, "next" if wave < 4 else "clear")
        self.assertEqual(f.r.beaten(), {"hub_waves": True})

    def test_the_rest_of_one_pack_seen_late_is_no_second_wave(self):
        f = Fight()
        at = f.at("hub_p2")
        first = f.spawn(at, 5)
        f.look(at)
        f.kill(first)
        f.look()
        f.spawn(at, 10)
        s = f.look()
        self.assertEqual((s.kind, s.left, s.of, s.wave, s.waves), ("fight", 10, 15, 1, 1))

    def test_a_missed_one_the_game_lost_sight_of_still_counts(self):
        f = Fight()
        at = f.at("hub_p2")
        pack = f.spawn(at, 3, spread=20)
        f.look(at)
        f.kill(pack[:2])
        away = (at[0] + 150, at[1])
        f.look(away)
        f.far.add(pack[2])                                             # (not listed any more, though it lives)
        s = f.look(away)
        self.assertEqual((s.kind, s.left), ("fight", 1))
        s = f.look(at)                                                 # (where it was, and it isn't there: dead)
        self.assertEqual(s.kind, "clear")

    def test_a_dead_body_stays_dead(self):
        f = Fight()
        at = f.at("hub_p2")
        pack = f.spawn(at, 2, spread=20)
        f.look(at)
        f.kill(pack[:1])
        f.look()
        f.foes[pack[0]].hp = None                                      # (its record moved: HP not read this time)
        self.assertEqual(f.look().left, 1)
        f.foes[pack[0]].hp = 100                                       # (its number given to a new enemy)
        self.assertEqual(f.look().left, 2)

    def test_bodies_already_there_are_not_counted(self):
        """The HP of many enemies at once is read a few at a time: the ones not read yet may be dead."""
        f = Fight()
        at = f.at("hub_p2")
        pack = f.spawn(at, 4, spread=20)
        for e in pack[1:]:
            f.foes[e].hp = None
        self.assertEqual(f.look(at).of, 1)
        f.kill(pack[1:3])
        f.foes[pack[3]].hp = 80
        self.assertEqual((f.look().of, f.look().left), (2, 2))
        f.foes[pack[1]].hp = f.foes[f.spawn(at)[0]].hp = None          # (one that never shows its HP is alive)
        self.assertEqual(f.look().left, 2)
        self.assertEqual(f.look(wait=R.UNREAD_FOR).left, 3)

    def test_the_next_room_behind_a_wall_is_not_this_room(self):
        f = Fight()
        here, there = f.at("hub_p2"), f.at("hub_p3")
        f.spawn(here, 15)
        f.spawn(there, 10)
        self.assertEqual(f.look(here).left, 15)

    def test_optional_enemies(self):
        g = ST.guide(ICHIGAYA)
        f = Fight()
        f.r.guide_is(g, "ic", g.ways[-1])
        at = g.places["ic_ambush"].at[0]                               # "no door needs it"
        f.spawn(at, 5)
        s = f.look(at)
        self.assertEqual((s.optional, s.left), (True, 5))
        self.assertEqual(EL.sentence(s)[1], "ready")

    def test_a_far_room_says_nothing(self):
        f = Fight()
        f.spawn(f.at("hub_p2"), 3)
        self.assertIsNone(f.look((10.0, 10.0)))


class WithoutAMap(unittest.TestCase):
    """A dungeon BABEL has no map of: packs by where enemies appear, waves from your own runs."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "rooms.json")

    def run_once(self, learned, leave_last=False, zone=700101):
        f = Fight(False, learned, zone)
        states = []
        for n in (8, 14):
            pack = f.spawn((100, 100), n)
            states.append(f.look((90, 90)))
            if n == 14 and leave_last:
                break
            f.kill(pack)
            states.append(f.look())
        f.r.leave()
        return states

    def test_learned_after_three_runs(self):
        learned = R.Learned(self.path)
        for _ in range(3):
            first, after, *_ = self.run_once(learned)
            self.assertEqual((first.left, first.waves, after.kind), (8, None, "maybe"))
        learned = R.Learned(self.path)                                 # (kept in a file)
        self.assertEqual(learned.waves(700101, (100, 100)), 2)
        first, after, second, end = self.run_once(learned)
        self.assertEqual((first.waves, after.kind, second.wave, end.kind), (2, "next", 2, "clear"))

    def test_a_wave_you_always_leave_is_optional(self):
        learned = R.Learned(self.path)
        for _ in range(3):
            self.run_once(learned, leave_last=True)
        *_, second = self.run_once(learned, leave_last=True)
        self.assertTrue(second.optional)

    def test_a_room_that_differs_is_not_known(self):
        learned = R.Learned(self.path)
        self.run_once(learned)
        self.run_once(learned)
        self.run_once(learned, leave_last=True)
        self.assertIsNone(learned.waves(700101, (100, 100)))

    def test_nothing_is_learned_outside_dungeons(self):
        learned = R.Learned(self.path)
        self.run_once(learned, zone=10101)
        self.assertEqual(learned.zones, {})

    def test_a_broken_file_is_no_problem(self):
        with open(self.path, "w") as f:
            f.write('{"1": [{"at": 5}]}')
        self.assertEqual(R.Learned(self.path).zones, {})


class Client:
    """Enemies in the game's own coordinates, their HP in made-up memory."""
    pid, name = 1, "Hero"

    def __init__(self, zone=HUB):
        self.zone_now, self.me_at, self.list, self.hp = zone, (0.0, 0.0), {}, {}
        me = self
        self.reads = types.SimpleNamespace(
            zone=lambda: me.zone_now, me=lambda: 9, position=lambda eid: {"x": me.me_at[0], "y": me.me_at[1], "z": 0.0},
            enemies=lambda: [{"entityID": e, "type": 1, "currentX": x, "currentY": y} for e, (x, y) in me.list.items()],
            entity_records=lambda eid: (eid * 0x1000,))
        self.mem = types.SimpleNamespace(read=self.read)

    def label(self):
        return self.name

    def demon_name(self, dtype):
        return "Slime"

    def read(self, at, n):
        if n == 8 and at % 0x1000 == MAX_HP_AT:
            return struct.pack("<ii", 100, self.hp[at // 0x1000])
        return bytes(n)                                                # (doing nothing)


class Here(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        names = types.SimpleNamespace(of=lambda pid, zone: ICHIGAYA if zone == HUB else "Shinjuku",
                                      file=lambda pid, zone: "MD02_002_12" if zone == HUB else None)
        self.app = types.SimpleNamespace(zone_names=names, dungeon_rooms=None,
                                         _rooms_learned=R.Learned(os.path.join(tempfile.gettempdir(), "none", "x.json")))
        self.here = R.here(self.app, self.client)

    def enemies(self, key, n):
        x, y = ST.guide(ICHIGAYA).places[key].at[0]
        for i in range(n):
            self.client.list[100 + i], self.client.hp[100 + i] = (x * 20 + 60 * i, -y * 20), 100
        self.client.me_at = (x * 20, -y * 20)

    def test_from_the_game_to_the_count(self):
        self.enemies("hub_p2", 6)
        now = 100.0
        for i in range(4):
            self.here.look(now + i * 0.25)
        s = self.here.state
        self.assertEqual((s.left, s.label), (6, "South room pack"))
        self.assertEqual(self.here.follower.floor, "hub")
        self.client.hp[100] = 0
        self.here.look(now + 2)
        self.assertEqual(self.here.state.left, 5)
        box = self.here.rooms.room_box()
        self.assertTrue(box[0] < s.foes[0][0].x < box[2] and box[1] < s.foes[0][0].y < box[3])

    def test_out_of_the_dungeon_there_is_nothing(self):
        self.enemies("hub_p2", 6)
        self.here.look(100.0)
        self.client.zone_now = 10101
        self.assertFalse(self.here.look(101.0))
        self.assertIsNone(self.here.state)
        self.assertIsNone(self.here.follower)

    def test_the_app_looks_only_for_who_wants_it(self):
        app = types.SimpleNamespace(settings={}, clients={1: self.client}, overlays_hidden=lambda: False,
                                    allowed=lambda name: True, char_settings=lambda name: self.s,
                                    callouts=types.SimpleNamespace(names_ready=lambda c: True))
        self.client.buffs = self.client.game = object()
        self.s = {}
        with mock.patch.object(R.Here, "look") as look:
            A.App._rooms_look(app, 1.0)
            self.assertEqual(look.call_count, 1)
            app.settings = {PG.CHOSEN: True, PG.ON: ["combat"], PG.KNOWN: list(PG.LATER)}
            A.App._rooms_look(app, 2.0)
            self.assertEqual(look.call_count, 1)                       # (neither plugin is on)
            app.settings[PG.ON] = ["enemies"]
            self.s = {"enemies_left_enabled": False, "room_map_enabled": False, "room_arrow_enabled": False}
            A.App._rooms_look(app, 3.0)
            self.assertEqual(look.call_count, 1)                       # (all three parts are off)
            self.s = {"enemies_left_enabled": False, "room_map_enabled": False}
            A.App._rooms_look(app, 4.0)
            self.assertEqual(look.call_count, 2)


class Overlays(unittest.TestCase):
    def setUp(self):
        root = tk.Tk()
        root.withdraw()
        T.setup(root)
        self.addCleanup(root.destroy)
        s = self.s = copy.deepcopy(A.CHARACTER_DEFAULTS)
        blank = tk.PhotoImage(master=root, width=1, height=1)
        self.app = types.SimpleNamespace(
            root=root, current="Hero", settings=copy.deepcopy(A.GLOBAL_DEFAULTS), char_settings=lambda n: s,
            status_table=lambda: {}, is_debuff=lambda sid: False, icon_for=lambda *a, **k: blank,
            skill_icon=lambda *a, **k: blank, item_icon=lambda *a, **k: None, save_settings=lambda: None,
            durations=types.SimpleNamespace(full=lambda sid: 600, observe=lambda *a: None, flush=lambda **k: None))
        self.previews = PV.Previews(self.app)
        self.ov = self.previews._overlay()
        self.previews.shown_settings = self.previews.settings_for("enemies")
        self.addCleanup(self.ov.close)

    def texts(self, part):
        part.render(part.canvas)
        c = part.canvas
        return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text" and c.itemcget(i, "state") != "hidden"]

    def show(self, *sample):
        self.previews.client._here = PV.Previews.sample_room(*sample)
        return self.ov

    def test_the_count(self):
        said = self.texts(self.show(4, 1).enemies_left)
        for text in ("ARENA WAVES", "1 left", "of 20", "wave 4 of 4", "Beat all four to open the east door."):
            self.assertIn(text, said)
        self.assertIn("One more wave follows.", self.texts(self.show(3, 7).enemies_left))
        self.assertIn("The room is clear. The door is open.", self.texts(self.show(4, 0).enemies_left))
        self.assertIn("optional", self.texts(self.show(4, 5, True).enemies_left))

    def test_the_map_has_a_dot_for_each(self):
        ov = self.show(2, 7)
        ov.room_map.wait = True
        ov.room_map.render(ov.room_map.canvas)
        c = ov.room_map.canvas
        dots = [i for i in c.find_all() if c.type(i) == "oval" and c.itemcget(i, "state") != "hidden"]
        self.assertEqual(len(dots), 7)
        self.assertTrue([i for i in c.find_all() if c.type(i) == "image" and c.itemcget(i, "state") != "hidden"])

    def test_the_arrow_points_to_the_nearest_of_the_last(self):
        ov = self.show(4, 2)
        here = self.previews.client._here
        unit = ov.room_arrow.target(1.0)
        near = min((f for f, _ in here.state.foes), key=lambda f: (f.x - here.rooms.me[0]) ** 2 + (f.y - here.rooms.me[1]) ** 2)
        self.assertEqual(unit.eid, near.eid)
        self.assertIsNone(self.show(4, 9).room_arrow.target(1.0))      # (too many left)
        self.assertIsNone(self.show(4, 2, True).room_arrow.target(1.0))   # (optional ones: no arrow)
        eye = mock.Mock(place=lambda eid, now: None)
        with mock.patch.object(ov.room_arrow, "eye", eye):
            x, y, z = ov.room_arrow.place(unit, 1.0)
        self.assertAlmostEqual(x, near.x * 20)                         # (out of the client's reach: where it was)
        self.assertAlmostEqual(y, -near.y * 20)

    def test_it_is_part_of_everything(self):
        for part in ("enemies_left", "room_map", "room_arrow"):
            self.assertIn(getattr(self.ov, part), self.ov.floating)
            self.assertIn(part, PG.BY_KEY["enemies"].kinds)
        self.assertIn(("overlays", "enemies"), [s[1] for s in WN.STEPS if s[0] == "1.23.0"])
        for kind in ("enemies_left", "room_map"):
            self.assertIn(kind, OV.TITLES)
            for key, *_ in OV.SIZES[kind] + OV.SWITCHES[kind]:
                self.assertIn(key, A.CHARACTER_DEFAULTS)
        self.assertEqual(dict(zip(A.App.PREVIEW_TABS, A.App.OVERLAY_CARDS))["enemies"][0], "Enemy Tracker")

    def test_the_preview_draws_each_part_that_is_on(self):
        c = T.ReusingCanvas(self.app.root)
        tall = []
        for on in (True, False):
            for key in ("enemies_left_enabled", "room_map_enabled", "room_arrow_enabled"):
                self.s[key] = on
            self.previews.draw("enemies", c)
            tall.append(int(c.cget("height")))
        self.assertGreater(tall[0], 400)
        self.assertEqual(tall[1], 60)


if __name__ == "__main__":
    unittest.main()
