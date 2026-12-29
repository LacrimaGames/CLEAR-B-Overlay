"""Dungeon Guide (guides/, zones.dungeon_of): reading pasted steps and loot, a guide's cleaning and
files, finding the guide and floor for a room, when the pop-up shows (tracker), the pop-up's
layout and buttons, and the guide maker. No window is shown."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import base64
import os
import shutil
import tempfile
import time
import tkinter as tk
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, zones as Z
from imagine_overlay.guides import data as D, tracker as TR, popup as PO
from imagine_overlay.overlays import panel as PN

MALICE, SLOTH, ENTRY = 1060101, 1060201, 1060001
QUARTZ_1, QUARTZ_2 = 600101, 600201


def guide(dungeon="Dark Babel", floors=None):
    g = D.new_guide(dungeon)
    g["floors"] = floors or [
        dict(D.new_floor("Floor of Malice"), zones=[MALICE], route=["Left door", "Lever"]),
        dict(D.new_floor("Floor of Sloth"), zones=[SLOTH]),                       # nothing of its own
        dict(D.new_floor("Floor of Wrath"), zones=[1060301], bosses=[{"name": "Boss", "weak": ["Fire"], "watch": ""}]),
    ]
    return D.clean(g)


class Steps(unittest.TestCase):
    def test_every_way_of_numbering(self):
        for text in ("1. one\n2. two", "1) one\n2) two", "(1) one\n(2) two", "A) one\nB) two", "a. one\nb. two",
                     "i) one\nii) two", "Step 1: one\nStep 2 - two", "#1 one\n#2 two", "1 - one\n2 - two",
                     "- one\n- two", "• one\n• two", "1: one\n2: two", "1.\none\n2.\ntwo"):
            self.assertEqual(D.split_steps(text), ["one", "two"], text)

    def test_a_line_without_a_number_joins_the_step_above(self):
        self.assertEqual(D.split_steps("1) Take the left door\n2) Pull the lever,\n   then go back\n\n3) Stairs"),
                         ["Take the left door", "Pull the lever, then go back", "Stairs"])
        self.assertEqual(D.split_steps("1. Wait 1.5 seconds\ne.g. by the door"), ["Wait 1.5 seconds e.g. by the door"])

    def test_without_numbers_a_step_a_line(self):
        self.assertEqual(D.split_steps("Go left\n\nThen right"), ["Go left", "Then right"])

    def test_steps_on_one_line(self):
        self.assertEqual(D.split_steps("1. Go left 2. Pull the lever 3) Stairs"), ["Go left", "Pull the lever", "Stairs"])

    def test_back_to_text_and_again(self):
        steps = ["Go left", "Pull the lever, then go back"]
        self.assertEqual(D.split_steps(D.join_steps(steps)), steps)
        self.assertEqual(D.split_steps(""), [])

    def test_loot(self):
        self.assertEqual(D.split_loot("Gem ; Ore x2;; Rare ring\nCoin "), ["Gem", "Ore x2", "Rare ring", "Coin"])
        self.assertEqual(D.split_loot(D.join_loot(["a", "b"])), ["a", "b"])


class Guides(unittest.TestCase):
    def test_cleaning(self):
        png = base64.b64encode(b"\x89PNG\r\n\x1a\n...").decode()
        g = D.clean({"dungeon": "  Dark   Babel ", "level": 60, "floors": [
            {"name": "", "zones": [MALICE, MALICE, -1, "x"], "route": ["a", 5, ""],
             "map": {"png": png, "w": 100, "h": 50, "marks": [[10, 10], [200, 10], [1, "y"]]},
             "bosses": [{"name": "B", "weak": ["Fire", "Curse", "Death"]}, {}], "loot": ["x", ""]},
            "junk"]})
        floor = g["floors"][0]
        self.assertEqual((g["dungeon"], g["level"], floor["name"]), ("Dark Babel", "60", "Floor 1"))
        self.assertEqual(floor["zones"], [MALICE])
        self.assertEqual(floor["route"], ["a", "5"])
        self.assertEqual(floor["map"]["marks"], [[10, 10]])                 # (off the map, or not numbers: gone)
        self.assertEqual(floor["bosses"], [{"name": "B", "weak": ["Fire", "Death"], "watch": ""}])
        self.assertEqual(floor["loot"], ["x"])
        self.assertIsNone(D.clean({"floors": []}))
        self.assertEqual(len(D.clean({"dungeon": "X"})["floors"]), 1)     # (always a floor)
        self.assertIsNone(D.clean({"dungeon": "X", "floors": [{"map": {"png": "notapng", "w": 1, "h": 1}}]})
                          ["floors"][0]["map"])

    def test_the_elements(self):
        self.assertEqual(len(D.ELEMENTS), 16)
        for e in ("Slash", "Thrust", "Blunt", "Handgun", "Rifle", "Spread", "Death", "Mystic", "Almighty"):
            self.assertIn(e, D.ELEMENTS)
        self.assertNotIn("Curse", D.ELEMENTS)

    def test_content(self):
        g = guide()
        self.assertEqual([D.floor_has_content(f) for f in g["floors"]], [True, False, True])


class Files(unittest.TestCase):
    def setUp(self):
        self.mine, self.shipped = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.mine, True)
        self.addCleanup(shutil.rmtree, self.shipped, True)

    def test_yours_win_over_the_apps(self):
        D.export(guide(), os.path.join(self.shipped, "Dark_Babel.json"))
        D.export(guide("Shibuya Quartz"), os.path.join(self.shipped, "q.json"))
        with open(os.path.join(self.shipped, "bad.json"), "w") as f:
            f.write("{not json")
        with self.assertLogs("guides", "WARNING"):                    # (a file that isn't a guide: skipped)
            D.load_all(self.mine, self.shipped)
        os.remove(os.path.join(self.shipped, "bad.json"))
        mine = guide()
        mine["level"] = "99"
        D.save(mine, self.mine)
        files = D.load_all(self.mine, self.shipped)
        self.assertEqual(sorted(files), ["dark babel", "shibuya quartz"])
        self.assertEqual((files["dark babel"][0]["level"], files["dark babel"][1]), ("99", "yours"))
        self.assertEqual(files["shibuya quartz"][1], "app")
        self.assertTrue(D.delete("Dark Babel", self.mine))
        self.assertEqual(D.load_all(self.mine, self.shipped)["dark babel"][1], "app")

    def test_a_file_round_trip_and_a_bad_one(self):
        path = os.path.join(self.mine, "x.json")
        D.export(guide(), path)
        self.assertEqual(D.read_file(path), guide())
        with open(path, "w") as f:
            f.write('{"floors": []}')
        with self.assertRaises(ValueError):
            D.read_file(path)


class Finding(unittest.TestCase):
    def guides(self):
        return {D.key(g["dungeon"]): g for g in (guide(), guide("Shibuya Quartz", [D.new_floor("Hall")]))}

    def test_by_the_floors_rooms_then_by_name(self):
        gs = self.guides()
        g, floor = D.find(gs, SLOTH, None)                        # (its name not read yet: the room is enough)
        self.assertEqual((g["dungeon"], floor), ("Dark Babel", 1))
        g, floor = D.find(gs, QUARTZ_1, "Shibuya Quartz (!)")
        self.assertEqual((g["dungeon"], floor), ("Shibuya Quartz", None))
        self.assertEqual(D.find(gs, 1069901, "Floor of Envy")[0]["dungeon"], "Dark Babel")
        self.assertIsNone(D.find(gs, QUARTZ_1, None))
        self.assertIsNone(D.find(gs, 100101, "Shibuya Quartz"))   # (its entrance, a town: not the dungeon)
        self.assertIsNone(D.find(gs, 700101, "Ueno Mirage"))      # (no guide for it)

    def test_dungeon_of(self):
        self.assertEqual(Z.dungeon_of(MALICE, "Floor of Malice"), "Dark Babel")
        self.assertEqual(Z.dungeon_of(QUARTZ_2, "Shibuya Quartz (Love)"), "Shibuya Quartz")
        self.assertEqual(Z.dungeon_of(600101, "Masakado"), "Mound of Masakado")
        self.assertIsNone(Z.dungeon_of(600101, "???"))
        self.assertIn("Mound of Masakado", Z.PICK)
        self.assertNotIn("Floor of", " ".join(Z.PICK))


# BABEL's data, a little of it (megaten.py reads this instead of assets/megaten)
FIXTURE = {
    "dungeons.json": {
        "dungeons": [
            {"name": "Celu Tower (Bronze)", "kind": "Dungeon", "levels": "14–35", "areas": 12,
             "mobs": [{"m": "1-35", "boss": True, "drops": [{"i": 799, "rate": 45, "max": 2000}, {"i": 702, "rate": 10},
                                                       {"i": 704, "rate": 1}]},
                      {"m": "2-20", "drops": [{"i": 703, "rate": 5}]}, {"m": "2-20"}, {"m": "3-1", "own": True}],
             "bossChest": [{"i": 701, "rate": 100, "max": 2}, {"i": 9, "rate": 2.5}]},
            {"name": "???", "kind": "Dungeon", "levels": "75–90", "areas": 7, "mobs": []},     # (Mound of Masakado)
            {"name": "End of Days - Ichigaya", "kind": "Dungeon", "levels": "90–98", "areas": 12, "mobs": []},
            {"name": "Shinjuku", "kind": "Town", "mobs": []},
            {"name": "Nakano Forest", "kind": "Field", "mobs": [{"m": "2-20"}]}],
        "mobs": {"1-35": {"name": "Hathor", "level": 35, "hp": 5000, "icon": "icon_D9_hathor",
                          "aff": [{"el": "Spread", "res": -20}, {"el": "Fire", "res": 50},
                                  {"el": "Expel", "kind": "Null", "pct": 100},
                                  {"el": "Strike", "kind": "Reflect", "pct": 100}, {"el": "Curse", "res": -100},
                                  {"el": "Support", "res": -50}]},
                 "2-20": {"name": "Pixie", "level": 20, "aff": [{"el": "Pierce", "res": -50}]},
                 "3-1": {"name": "Your own demon"}},
        "items": {"799": "Macca", "701": "Gem", "702": "Feather", "703": "Leaf", "704": "DCM: Hathor"},
        "itemIcons": {"702": "icon_I_feather"}},
    "dungeon-guides.json": {"guides": [
        {"name": "Celu Tower (Bronze)", "outcomes": [{"steps": [
            {"where": "First platform", "do": "Take the Key Cards", "needs": "A free slot"},
            {"do": "Open the doors"}], "result": "Open the doors", "fails": "The cards run out."}]},
        {"name": "Plain", "outcomes": [{"steps": []}]}]},
    "npc-pictures.json": {"101": "N101.png", "102": "../evil.png"},
    "quest-guide.json": {"quests": [
        {"id": 1, "title": "Training", "steps": [
            {"label": "Accept", "phase": -1, "ways": []},
            {"phase": 0, "objective": "Talk", "ways": [{"do": "Talk to", "kind": "npc", "who": "Snakeman",
                                                         "where": "Virtual Battle", "zoneId": 10102,
                                                         "pick": ["I do.", "Yes"]}]},
            {"phase": 1, "goals": ["Defeat 5 × Slime"], "goalCount": [[0, 5, "kill"]],
             "ways": [{"do": "Talk to", "kind": "npc", "who": "Snakeman", "where": "Virtual Battle", "zoneId": 10102}]}]},
        {"id": 3, "title": "Cards", "steps": [
            {"phase": 0, "goals": ["Collect 3 × VB Training Card"], "goalCount": [[0, 3, "other"]],
             "ways": [{"do": "Talk to", "kind": "npc", "who": "Snakeman", "npc": 101, "where": "Virtual Battle",
                       "zoneId": 10102, "lose": ["3 × VB Training Card", "A demon of your choice"],
                       "needs": ["Have Trade Ticket B with you", "Be level 10 or higher"]}]}]},
        {"id": 2, "title": "Elsewhere", "steps": [
            {"phase": 0, "ways": [{"do": "Talk to", "kind": "npc", "who": "Kano", "where": "Home III",
                                   "zoneId": 20101, "grid": "18, 19"}]}]}]},
}
CELU = 600101


class BabelData(unittest.TestCase):
    """A small copy of BABEL's data in a folder of its own, for megaten.py."""

    def setUp(self):
        import json
        from imagine_overlay import megaten as MT
        self.MT = MT
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        for name, data in FIXTURE.items():
            with open(os.path.join(self.folder, name), "w", encoding="utf-8") as f:
                json.dump(data, f)
        patch = mock.patch.object(MT, "FOLDER", self.folder)
        patch.start()
        self.addCleanup(patch.stop)


class Database(BabelData):
    def test_a_dungeon_its_bosses_and_chest(self):
        p = self.MT.place("celu tower (bronze)")
        self.assertEqual((p["name"], p["kind"], p["levels"]), ("Celu Tower (Bronze)", "Dungeon", "14–35"))
        self.assertEqual([b["name"] for b in p["bosses"]], ["Hathor"])
        self.assertEqual([e["name"] for e in p["enemies"]], ["Pixie"])           # (once; not your own demon)
        self.assertEqual(p["chest"], [{"id": 701, "name": "Gem", "rate": 100, "max": 2, "icon": None},
                                      {"id": 9, "name": "Item 9", "rate": 2.5, "max": None, "icon": None}])
        self.assertEqual(p["bosses"][0]["icon"], "icon_D9_hathor")
        self.assertEqual(p["bosses"][0]["drops"][0]["name"], "Macca")
        self.assertIsNone(self.MT.place("Shinjuku"))                              # (a town)
        self.assertEqual(self.MT.place("Celu Tower (Bronze) (2)")["name"], "Celu Tower (Bronze)")
        self.assertIsNone(self.MT.place("Nakano Forest Ruins"))                   # (not "Nakano Forest")

    def test_affinities_in_the_games_names(self):
        aff = self.MT.place("Celu Tower (Bronze)")["bosses"][0]["aff"]
        self.assertEqual(aff["weak"], [("Spread", 20), ("Death", 100)])
        self.assertEqual((aff["reflect"], aff["null"], aff["resist"]), (["Blunt"], ["Expel"], [("Fire", 50)]))
        self.assertEqual(self.MT.affinities({"aff": [{"el": "Pierce", "res": -50}, {"el": "Long-range", "res": 10},
                                                     {"el": "Magic force", "kind": "Absorb", "pct": 100}]}),
                         {"weak": [("Rifle", 50)], "resist": [("Handgun", 10)], "null": [], "reflect": [],
                          "absorb": ["Mystic"]})

    def test_mechanics(self):
        steps = self.MT.mechanics("Celu Tower (Bronze)")[0]["steps"]
        self.assertEqual(steps[0]["do"], "Take the Key Cards")
        self.assertEqual(self.MT.mechanics("Plain"), [])
        self.assertIsNone(self.MT.mechanics("Ueno Mirage"))

    def test_quest_steps(self):
        q = self.MT.quests()[1]
        step = self.MT.step_of(q, 1)
        self.assertEqual(self.MT.goals(step, [9, 0, 0, 0, 0]), [("Defeat 5 × Slime", 5, 5)])
        self.assertEqual(self.MT.goals(step, [3]), [("Defeat 5 × Slime", 3, 5)])
        self.assertEqual(self.MT.way_text(self.MT.quests()[2]["steps"][0]["ways"][0]), "Talk to Kano in Home III (18, 19)")
        self.assertTrue(self.MT.quest_here(q, 0, 10102))
        self.assertFalse(self.MT.quest_here(q, 0, 20101))


class Tracking(BabelData):
    def setUp(self):
        super().setUp()
        self.t = TR.Tracker()
        self.gs = {"dark babel": guide()}

    def feed(self, client, zone, name=None, now=0.0, hidden=(), others=()):
        said = self.t.feed(client, zone, name, self.gs, now, hidden, others)
        if not said:
            return said
        what = said[1]
        return ((what["own"] or {}).get("dungeon") or what["room"], said[2])

    def test_entering_shows_at_the_floor_youre_on(self):
        self.assertIsNone(self.feed(1, 100101, "Shinjuku"))
        self.assertEqual(self.feed(1, SLOTH, now=1), ("Dark Babel", 1))
        self.assertIsNone(self.feed(1, SLOTH, now=2))                 # (still there)

    def test_entering_by_name_opens_on_the_first_floor(self):
        self.assertEqual(self.feed(1, 1069901, "Floor of Envy", now=1), ("Dark Babel", 0))

    def test_a_dungeon_only_babel_knows(self):
        self.assertEqual(self.feed(1, CELU, "Celu Tower (Bronze)", now=1), ("Celu Tower (Bronze)", 0))
        self.assertIsNone(self.feed(1, CELU + 1, "Celu Tower (Bronze)", now=2))     # (another room of it)
        self.assertIsNone(self.feed(1, 100201, "Celu Tower (Bronze)", now=3))       # (its lobby: not the dungeon)
        self.assertEqual(self.feed(1, CELU, "Celu Tower (Bronze)", now=3.5), ("Celu Tower (Bronze)", 0))
        self.assertIsNone(self.feed(1, 700101, "Nakano Forest", now=4))             # (a field)

    def test_a_new_floor_shows_only_with_something_of_its_own(self):
        self.feed(1, MALICE, now=1)
        self.assertIsNone(self.feed(1, SLOTH, now=2))                 # (nothing written for it)
        self.assertEqual(self.feed(1, 1060301, now=3), ("Dark Babel", 2))
        self.assertIsNone(self.feed(1, 1069999, "Floor of Wrath", now=4))   # (a room not on a floor: no change)

    def test_every_time_you_go_in(self):
        self.assertEqual(self.feed(1, MALICE, now=1), ("Dark Babel", 0))
        for at in (10, 100, 190):                                     # (a run every minute and a half)
            self.assertIsNone(self.feed(1, 100101, "Shinjuku", now=at))
            self.assertIsNone(self.feed(1, 100101, "Shinjuku", now=at + 1))
            self.assertEqual(self.feed(1, MALICE, now=at + 30), ("Dark Babel", 0))
            self.assertIsNone(self.feed(1, MALICE, now=at + 31))      # (once)
            self.assertIsNone(self.feed(1, SLOTH, now=at + 32))       # (from floor to floor: still in there)
        self.assertEqual(self.feed(1, MALICE, now=300 + TR.RUN_GAP), ("Dark Babel", 0))      # (logged out in there)

    def test_a_room_not_known_for_a_moment(self):
        self.feed(1, CELU, "Celu Tower (Bronze)", now=1)
        self.assertIsNone(self.feed(1, CELU + 1, None, now=2))        # (its name isn't read yet)
        self.assertIsNone(self.feed(1, CELU + 1, "Celu Tower (Bronze)", now=3))
        self.assertIsNone(self.feed(1, 0, None, now=4))               # (a loading screen)
        self.assertIsNone(self.feed(1, CELU, "Celu Tower (Bronze)", now=5))

    def test_a_client_closed_in_there(self):
        self.feed(1, MALICE, now=1)
        self.t.forget(1)
        self.assertEqual(self.feed(1, MALICE, now=2), ("Dark Babel", 0))      # (another one with its number)

    def test_straight_into_another_dungeon_and_back(self):
        self.feed(1, CELU, "Celu Tower (Bronze)", now=1)
        self.assertEqual(self.feed(1, MALICE, now=2), ("Dark Babel", 0))
        self.assertEqual(self.feed(1, CELU, "Celu Tower (Bronze)", now=3), ("Celu Tower (Bronze)", 0))

    def test_again_for_both_clients(self):
        hidden = ["???", "Masakado"]
        room = lambda c, now: self.feed(c, 1131301, "???", now=now, others=hidden)
        town = lambda c, now: self.feed(c, 110101, "Ueno", now=now)
        self.assertEqual((room(1, 1), room(2, 2)), (("???", 0), None))
        town(1, 180), town(2, 181)
        self.assertEqual((room(2, 190), room(1, 191)), (("???", 0), None))     # (whoever goes in first)
        town(1, 300)
        self.assertIsNone(room(1, 310))                               # (the other one still shows it)
        town(2, 320)
        self.assertEqual(room(2, 330), ("???", 0))                    # (it had closed there)
        town(2, 340)
        self.assertIsNone(room(1, 341))                               # (in there all along: not in the middle)
        self.assertEqual(self.feed(2, 1131301, "???", now=350, others=hidden, hidden=["???"]), None)

    def test_once_for_both_clients(self):
        self.assertEqual(self.feed(1, MALICE, now=1), ("Dark Babel", 0))
        self.assertIsNone(self.feed(2, MALICE, now=2))
        self.assertIsNone(self.feed(2, 1060301, now=3))               # (the other client's floors: no)
        self.t.forget(1)
        self.assertIsNone(self.feed(2, MALICE, now=4))
        self.assertEqual(self.feed(2, 1060301, now=5), ("Dark Babel", 2))     # (the run is its now)

    def test_rooms_whose_name_the_game_hides(self):
        """Satan's room ("???") is End of Days - Ichigaya's, by its map's other rooms, not BABEL's
        "???" (Mound of Masakado); Masakado straight after is a run of its own, and its last room
        ("Masakado") is Masakado's too."""
        end = ["End of Days - Ichigaya", "???"]
        self.assertEqual(self.feed(1, 1260101, "End of Days - Ichigaya", now=1, others=["???"]),
                         ("End of Days - Ichigaya", 0))
        self.assertIsNone(self.feed(1, 1260108, "???", now=2, others=end))          # (Satan: the same run)
        self.t = TR.Tracker()
        self.assertEqual(self.feed(1, 1260108, "???", now=1, others=end), ("End of Days - Ichigaya", 0))
        self.assertEqual(self.feed(1, 1131301, "???", now=60, others=["???", "Masakado"]), ("???", 0))
        self.assertIsNone(self.feed(1, 1131307, "Masakado", now=90, others=["???"]))   # (its last room: the same run)
        self.t = TR.Tracker()
        self.assertEqual(self.feed(1, 1131307, "Masakado", now=1, others=["???"]), ("???", 0))
        self.assertIsNone(self.feed(1, 700101, "Nakano Forest", now=3, others=["???"]))   # (a field stays one)
        self.t = TR.Tracker()
        self.assertEqual(self.feed(1, 1131301, "???", now=1), ("???", 0))     # (its map not known yet: as before)

    def test_the_other_rooms_on_a_map(self):
        from imagine_overlay import zones as Z
        names = Z.Names(os.path.join(self.folder, "none.json"))
        names.names = {1260101: "End of Days - Ichigaya", 1260104: "End of Days - Ichigaya", 1260108: "???",
                       1260109: "???", 1131301: "???", 1260201: "Elsewhere"}
        self.assertEqual(names.others(1260108), ["End of Days - Ichigaya", "???"])
        self.assertEqual(names.others(1131301), [])
        self.assertEqual(names.others(None), [])
        self.assertTrue(Z.hidden_name("???") and Z.hidden_name("? ?"))
        self.assertFalse(Z.hidden_name("") or Z.hidden_name(None) or Z.hidden_name("Masakado"))

    def test_hidden(self):
        self.assertIsNone(self.feed(1, MALICE, now=1, hidden={"dark babel"}))
        self.assertIsNone(self.feed(1, 1060301, now=2, hidden={"dark babel"}))
        self.assertIsNone(self.feed(1, CELU, "Celu Tower (Bronze)", now=3, hidden={"celu tower (bronze)"}))


class Layout(unittest.TestCase):
    def test_wrap(self):
        measure = lambda s: 7 * len(s)
        self.assertEqual(PO.wrap("Take the left door then go", measure, 70), ["Take the", "left door", "then go"])
        self.assertTrue(all(measure(ln) <= 35 for ln in PO.wrap("Supercalifragilistic", measure, 35)))
        self.assertEqual(PO.wrap("", measure, 70), [""])

    def test_map_scale(self):
        self.assertEqual(PO.map_scale(300, 200, 364), 1)
        self.assertEqual(PO.map_scale(1000, 500, 364), 3)
        self.assertEqual(PO.map_scale(400, 900, 364), 4)          # (by its height: 260 at most)


def drawn_lines(p):
    """The texts a Panel lays out: rows, text lines (words in colours joined), links."""
    p.size()
    out = []
    for i in p.drawn:
        if i[0] == "text":
            out.append(i[3])
        elif i[0] == "runs":
            out.append("".join(t for _, t, _ in i[3]))
        elif i[0] in ("row", "link"):
            out.append(i[4])
    return out


def runs_of(p, text):
    """{words: colour} of the text line `text` drawn in colours."""
    p.size()
    for i in p.drawn:
        if i[0] == "runs" and "".join(t for _, t, _ in i[3]) == text:
            return {t: c for _, t, c in i[3]}
    raise AssertionError(f"{text!r} not drawn in colours")


def stand_in(cls, root, settings, char=None):
    """A Panel kind made without its window: what it draws, and its clicks."""
    p = cls.__new__(cls)
    p.app = types.SimpleNamespace(root=root, settings=settings, save_settings=lambda: None,
                                  zone_names=types.SimpleNamespace(of=lambda pid, zone: "Virtual Battle"))
    char = {} if char is None else char
    p.overlay = types.SimpleNamespace(unlocked=False, panel_is=lambda kind: False, settings=lambda: char,
                                      client=types.SimpleNamespace(label=lambda: "Hero", pid=7),
                                      gears=[])
    p.overlay.toggle_panel = lambda kind, spot: p.overlay.gears.append(kind)
    p.spot = lambda name: name
    p.fonts, p.zones, p.hover, p.visible, p.hits, p.tagged = {}, {}, None, False, [], []
    p.folded, p.drawn, p.row_zones, p.tab, p.tips = False, [], {}, None, {}
    p.scroll = p.scroll_max = p.full_h = 0
    p.scroll_drag = p.drag = None
    p.redraw = lambda: None
    p.hide = lambda: setattr(p, "hidden", True)
    return p


class Popup(BabelData):
    def setUp(self):
        super().setUp()
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.saved = []
        p = stand_in(PO.GuidePopup, self.root, {"dungeon_guide": True, "guide_hidden": []})
        p.app.save_settings = lambda: self.saved.append(1)
        p.what, p.key, p.floor, p.mode, p.place, p.mech, p.opened, p.look_at, p.maps = (
            None, None, 0, None, None, None, {}, 0.0, {})
        p.zone = p.opened_in = None
        p.routes, p.thumbs, p.dcm = [], {}, None
        p.app.item_icon = lambda number, size: None
        self.p = p

    def opened(self, what, floor=0):
        """The guide opened, then unfolded (it comes folded: the four arrows open it)."""
        self.p.open(what, floor)
        self.p.pressed("large")

    def lines(self):
        return drawn_lines(self.p)

    def test_comes_folded_and_pulsing(self):
        p = self.p
        p.open({"own": None, "room": "Celu Tower (Bronze)"})
        self.assertTrue(p.folded)
        self.assertEqual(p.size(), (p.folded_width, 0))
        self.assertEqual([n for n, _ in p.head_buttons()], ["large"])
        start = p.pulse_until - PN.PULSE_FOR
        self.assertLessEqual(abs(start - time.monotonic()), 5)
        self.assertAlmostEqual(p.pulse_share(now=start), 0.0)                  # (it begins dark)
        self.assertAlmostEqual(p.pulse_share(now=start + PN.PULSE_EVERY / 2), 1.0)   # (half a pulse: all gold)
        self.assertAlmostEqual(p.pulse_share(now=start + PN.PULSE_EVERY), 0.0)
        self.assertEqual(p.pulse_share(now=p.pulse_until + 1), 0.0)            # (30 seconds: it stops)
        p.pressed("large")
        self.assertEqual((p.folded, p.pulse_until), (False, 0.0))             # (opened: it stops)
        self.assertIn("Boss: Hathor", self.lines())
        p.open({"own": None, "room": "Celu Tower (Bronze)"})                 # (another floor of it: stays open)
        self.assertFalse(p.folded)
        p.pressed("fold")
        self.assertEqual(p.pulse_share(), 0.0)                                # (folded by you: no pulse)
        p.close_guide()
        p.open({"own": None, "room": "Celu Tower (Bronze)"})                 # (a new run: folded, pulsing)
        self.assertTrue(p.folded)
        self.assertAlmostEqual(p.pulse_share(now=p.pulse_until - PN.PULSE_FOR + PN.PULSE_EVERY / 2), 1.0)

    def test_its_pulse_drawn(self):
        from imagine_overlay import theme as T
        p = self.p
        p.canvas = T.ReusingCanvas(self.root)
        p.open({"own": None, "room": "Celu Tower (Bronze)"})
        p.pulse_share = lambda now=None: 1.0
        p.render(p.canvas)
        fills = {p.canvas.itemcget(i, "fill") for i in p.canvas.find_all() if p.canvas.type(i) == "text"}
        self.assertIn(PN.PULSE, fills)
        self.assertEqual(PN.mix("#000000", "#ffffff", 0.5), "#808080")
        self.assertEqual(PN.mix("black", "#ffffff", 0.75), "#ffffff")         # (a colour by name: no fade)

    def color_of(self, text):
        return next(i[4] for i in self.p.drawn if i[0] == "text" and i[3] == text)

    def test_babels_dungeon(self):
        p = self.p
        self.assertFalse(p.has_content())
        self.opened({"own": None, "room": "Celu Tower (Bronze)"})
        self.assertEqual(p.key, "celu tower (bronze)")
        lines = self.lines()
        for line in ("Open the doors", "Take the Key Cards", "Where", "First platform", "Needs", "A free slot",
                     "Warning", "The cards run out.", "Boss: Hathor", "Weak: Spread +20%, Death +100%",
                     "Resists: Fire −50%", "Null: Expel", "Reflects: Blunt", "Enemies"):
            self.assertIn(line, lines)
        steps = [i[4] for i in p.drawn if i[0] == "step"]
        self.assertEqual(steps, ["1", "2"])                         # (numbered, as BABEL lays them out)
        from imagine_overlay.overlays.floating import COLORS
        self.assertEqual([self.color_of(x) for x in ("Weak: Spread +20%, Death +100%", "Resists: Fire −50%",
                                                     "Null: Expel", "Reflects: Blunt", "The cards run out.")],
                         [COLORS["weak"], COLORS["resist"], COLORS["null"], COLORS["absorb"], COLORS["null"]])
        self.assertNotIn("Gem", " ".join(lines))                    # (drops: in their own tab)
        p.pressed("row:boss:0")
        self.assertNotIn("Null: Expel", self.lines())
        p.pressed("row:mech:0")
        self.assertNotIn("Take the Key Cards", self.lines())
        self.assertEqual(p.head_text(), "DUNGEON  ·  Celu Tower (Bronze)")

    def test_the_drops_tab(self):
        p = self.p
        self.opened({"own": None, "room": "Celu Tower (Bronze)"})
        self.assertEqual(p.tabs(), [("guide", "Guide"), ("drops", "Drops")])
        p.pressed("tab:drops")
        self.assertEqual(p.shown_tab(), "drops")
        lines = self.lines()
        for title in ("Boss drops · Hathor", "Enemy drops · 1 item", "End chest · 2 items"):   # (wrap: one space)
            self.assertIn(title, lines)
        icons = [i for i in p.drawn if i[0] == "icon"]
        self.assertEqual([i[5] for i in icons], ["10%", "1%", "5%", "100%", "2.5%"])
        self.assertEqual([tip[0] for tip in p.tips.values()], ["Feather", "DCM: Hathor", "Leaf", "Gem", "Item 9"])   # (no Macca)
        self.assertIsNotNone(icons[1][4])                            # (every DCM: the DCM picture)
        self.assertLessEqual(icons[1][4].width(), p.icon_size() - 4)    # (made smaller to fit its box)
        self.assertIsNone(icons[0][4])                               # (no game folder here)
        p.hover = next(k for k, tip in p.tips.items() if tip[0] == "Gem")
        self.assertEqual(p.note(), ("Gem", "100% chance  (up to 2)", ""))
        p.pressed(p.hover)                                          # (a picture: nothing to click)
        self.assertEqual(p.shown_tab(), "drops")
        p.pressed("tab:guide")
        self.assertIn("Boss: Hathor", self.lines())

    def test_your_guide_its_floors_fold_and_close(self):
        p = self.p
        self.opened(guide(), 0)                                          # (the maker's Show the pop-up: a guide alone)
        self.assertIn("Left door", self.lines())
        self.assertEqual([n for n, _ in p.head_buttons()], ["fold", "next", "prev"])   # (no ×)
        p.pressed("next")
        self.assertEqual(p.floor, 1)
        self.assertIn("No information is available for this dungeon yet.", self.lines())
        p.pressed("prev")
        p.pressed("prev")
        self.assertEqual(p.floor, 2)                                  # (round the floors)
        self.assertIn("Weak: Fire", self.lines())
        p.pressed("fold")
        self.assertEqual(p.size(), (p.folded_width, 0))
        self.assertEqual([n for n, _ in p.head_buttons()], ["large"])
        p.pressed("large")
        self.assertEqual(p.tabs(), [("guide", "Guide")])             # (no drops known: no Drops tab)

    def test_pictures_of_demons_and_items_from_the_game(self):
        p = self.p
        made = []
        def game_picture(name, size):
            made.append((name, size))
            return tk.PhotoImage(master=self.root, width=size, height=size)
        p.app.game_picture = game_picture
        self.opened({"own": None, "room": "Celu Tower (Bronze)"})
        p.size()
        rows = {i[1]: i[8] for i in p.drawn if i[0] == "row"}
        self.assertIsNotNone(rows["boss:0"])                          # (Hathor's picture beside its name)
        self.assertIn(("icon_D9_hathor", p.icon_size() - 6), made)
        p.pressed("tab:drops")
        p.size()
        self.assertIn("icon_I_feather", [n for n, _ in made])         # (no icon by its ID: by its name)

    def test_routes(self):
        from imagine_overlay.guides import routes as RT
        folder = os.path.join(self.folder, "routes")
        os.makedirs(folder)
        image = tk.PhotoImage(master=self.root, width=900, height=300)
        image.put("#335566", to=(0, 0, 900, 300))
        image.write(os.path.join(folder, "celu_01.png"), format="png")
        path = os.path.join(self.folder, "routes.json")
        import json
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"dungeons": [{"dungeon": "Celu Tower (Bronze)", "pictures": [
                {"file": "celu_01.png", "caption": "The way up", "by": "Someone's guide"},
                {"file": "../x.png", "caption": "bad"}, {"file": "gone.png", "caption": "missing"}]}]}, f)
        for name, value in (("ROUTES_PATH", path), ("FOLDER", folder), ("_cache", {})):
            patch = mock.patch.object(RT, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        p = self.p
        self.opened({"own": None, "room": "Celu Tower (Bronze)"})
        self.assertEqual([r["caption"] for r in p.routes], ["The way up"])      # (only plain files that are there)
        self.assertEqual(p.tabs(), [("guide", "Guide"), ("routes", "Players’ Routes"), ("drops", "Drops")])
        p.pressed("tab:routes")
        lines = self.lines()
        self.assertIn("From Someone's guide", lines)
        self.assertIn("1. The way up", lines)
        thumbs = [i for i in p.drawn if i[0] == "image"]
        self.assertLessEqual(thumbs[0][3].width(), p.width - 2 * PO.PAD)          # (made smaller to fit)
        self.assertIn("pic:0", p.row_zones)
        from imagine_overlay.guides import viewer as VW
        opened = []
        with mock.patch.object(VW, "Viewer", lambda overlay, pictures, i: opened.append((pictures, i))):
            p.pressed("pic:0")
        self.assertEqual(opened, [(p.routes, 0)])
        self.assertEqual(VW.fit_scale(2000, 1000, 900, 800), 3)
        self.assertEqual(VW.fit_scale(400, 300, 900, 800), 1)

    def test_scrolls_when_past_the_games_bottom(self):
        p = self.p
        self.opened({"own": None, "room": "Celu Tower (Bronze)"})
        p.size()
        whole = p.full_h
        p.room = lambda: 120
        w, h = p.size()
        self.assertEqual((h, p.scroll_max), (120, whole - 120))
        self.assertIn("scrollbar", p.row_zones)
        self.assertEqual(list(p.row_zones)[-1], "body")                   # (the wheel works anywhere over it)
        first = next(i for i in p.drawn if i[0] == "row")
        y0 = p.row_zones["row:mech:0"][1]
        p.wheel(-120)                                                     # (a turn down)
        self.assertEqual(p.scroll, 40)
        p.size()
        self.assertEqual(p.row_zones["row:mech:0"][1], max(0, y0 - 40))   # (moved up with what's scrolled)
        self.assertEqual(next(i for i in p.drawn if i[0] == "shift"), ("shift", -40))
        p.wheel(-120 * 50)
        self.assertEqual(p.scroll, p.scroll_max)                          # (no further than the end)
        p.wheel(120 * 50)
        self.assertEqual(p.scroll, 0)
        p.size()
        self.assertTrue(first)
        p.zones = {k: (x0, y0 + PO.HEAD_H, x1, y1 + PO.HEAD_H) for k, (x0, y0, x1, y1) in p.row_zones.items()}
        bar = p.row_zones["scrollbar"]
        top, bottom = p.scroll_thumb(h)
        p.press(types.SimpleNamespace(x=bar[0] + 2, y=PO.HEAD_H + bottom + 5))   # (below the thumb: a page)
        self.assertEqual(p.scroll, min(p.scroll_max, h - 20))
        p.press(types.SimpleNamespace(x=bar[0] + 2, y=PO.HEAD_H + p.scroll_thumb(h)[0] + 2))   # (the thumb, dragged)
        p._drag_move(types.SimpleNamespace(y=PO.HEAD_H + 1000))
        self.assertEqual(p.scroll, p.scroll_max)
        p._drag_end(None)
        self.assertIsNone(p.scroll_drag)
        p.room = lambda: 5000                                             # (it fits: no bar)
        p.size()
        self.assertEqual(p.scroll_max, 0)
        self.assertNotIn("scrollbar", p.row_zones)

    def test_goes_away_when_you_leave(self):
        p = self.p
        p.app.guide_tracker, p.app.guides = TR.Tracker(), {}
        where = [CELU]
        p.app.zone_names = types.SimpleNamespace(of=lambda pid, zone: "Celu Tower (Bronze)" if zone == CELU else "Shinjuku")
        p.overlay.client.reads = types.SimpleNamespace(zone=lambda: where[0])
        p.overlay.client.mem = None
        p.look()
        self.assertEqual(p.mode, "open")
        where[0] = CELU + 1                                         # (another room of it: stays)
        p.look_at = 0.0
        p.look()
        self.assertEqual(p.mode, "open")
        for _ in range(3):                                          # (run after run, seconds apart)
            where[0] = 10101                                        # (out, in a town)
            p.look_at = 0.0
            p.look()
            self.assertIsNone(p.mode)
            where[0] = CELU
            p.look_at = 0.0
            p.look()
            self.assertEqual(p.mode, "open")
        where[0] = 10101
        p.look_at = 0.0
        p.look()
        self.assertIsNone(p.mode)
        self.opened(guide(), 0)                                          # (the maker's preview, in town: stays...)
        p.look_at = 0.0
        p.look()
        self.assertEqual(p.mode, "open")
        where[0] = 10102                                            # (... until you move)
        p.look_at = 0.0
        p.look()
        self.assertIsNone(p.mode)

    def test_dont_show_again(self):
        p = self.p
        self.opened({"own": None, "room": "Celu Tower (Bronze)"})
        p.pressed("never")
        self.assertEqual(p.app.settings["guide_hidden"], ["celu tower (bronze)"])
        self.assertEqual((p.has_content(), self.saved), (False, [1]))

    def test_the_map_and_its_marks(self):
        p = self.p
        image = tk.PhotoImage(master=self.root, width=900, height=200)
        image.put("#336699", to=(0, 0, 900, 200))
        from imagine_overlay.guides import maker as MK
        m = MK.image_to_map(self.root, image)
        m["marks"] = [[100, 50], [800, 190]]
        self.opened(guide(floors=[dict(D.new_floor("Hall"), map=m)]), 0)
        p.size()
        pictures = [item for item in p.drawn if item[0] == "image"]
        marks = [item for item in p.drawn if item[0] == "mark"]
        self.assertEqual(pictures[0][3].width(), 300)                 # (thinned by 3 to fit)
        self.assertEqual([n for *_, n in marks], ["1", "2"])

    def test_drawn_whole(self):
        from imagine_overlay import theme as T
        p = self.p
        p.canvas = T.ReusingCanvas(self.root)
        self.opened({"own": None, "room": "Celu Tower (Bronze)"})
        w, h = p.render(p.canvas)
        self.assertGreater(h, PO.HEAD_H)
        for zone in ("gear", "never", "fold", "row:boss:0", "row:mech:0", "tab:guide", "tab:drops"):
            self.assertIn(zone, p.zones)
        self.assertNotIn("close", p.zones)
        p.pressed("tab:drops")
        p.render(p.canvas)
        self.assertIn("icon:0", p.zones)

    def test_looks_where_you_are(self):
        p = self.p
        p.app.guide_tracker, p.app.guides = TR.Tracker(), {}
        p.app.zone_names = types.SimpleNamespace(of=lambda pid, zone: "Celu Tower (Bronze)")
        p.overlay.client.reads = types.SimpleNamespace(zone=lambda: CELU)
        p.look()
        self.assertEqual((p.name(), p.mode), ("Celu Tower (Bronze)", "open"))
        p.app.settings["dungeon_guide"] = False
        self.assertFalse(p.enabled())

    def test_satans_room_is_end_of_days(self):
        """Satan's room, named "???" like Mound of Masakado's, shows End of Days - Ichigaya's guide."""
        from imagine_overlay import zones as Z
        p = self.p
        p.app.guide_tracker, p.app.guides = TR.Tracker(), {}
        names = Z.Names(os.path.join(self.folder, "none.json"))
        names.names = {1260101: "End of Days - Ichigaya", 1260108: "???"}
        p.app.zone_names = names
        p.overlay.client.reads = types.SimpleNamespace(zone=lambda: 1260108)
        p.overlay.client.mem = None
        p.look()
        self.assertEqual((p.name(), p.mode), ("End of Days - Ichigaya", "open"))

    def test_the_difficulty_from_what_the_game_said(self):
        """The room table says "Celu Tower"; the chat's 'You have entered' line has "(Bronze)",
        kept per map for when that line has scrolled away."""
        from imagine_overlay import zones as Z
        p = self.p
        p.app.guide_tracker, p.app.guides = TR.Tracker(), {}
        p.app.dungeon_rooms = Z.Rooms(os.path.join(self.folder, "rooms.json"))
        p.app.zone_names = types.SimpleNamespace(of=lambda pid, zone: "Celu Tower")
        p.overlay.client.reads = types.SimpleNamespace(zone=lambda: CELU)
        p.overlay.client.mem = None
        with mock.patch.object(Z.Entered, "read", return_value="Celu Tower (Bronze)"):
            p.look()
        self.assertEqual((p.name(), p.mode), ("Celu Tower (Bronze)", "open"))
        self.assertEqual(Z.Rooms(os.path.join(self.folder, "rooms.json")).get(CELU), "Celu Tower (Bronze)")
        with mock.patch.object(Z.Entered, "read", return_value="Shinjuku"):       # (scrolled away)
            self.assertEqual(p.full_name(CELU, "Celu Tower"), "Celu Tower (Bronze)")

    def test_full_name(self):
        from imagine_overlay import zones as Z
        self.assertEqual(Z.full_name(CELU, "Celu Tower", "Celu Tower (Bronze)"), "Celu Tower (Bronze)")
        self.assertEqual(Z.full_name(CELU, "Celu Tower", "Nakano"), "Celu Tower")
        self.assertEqual(Z.full_name(CELU, "Celu Tower", None), "Celu Tower")
        self.assertEqual(Z.full_name(10101, "Shinjuku", "Shinjuku (Night)"), "Shinjuku")   # (not a dungeon)


class FakeGame:
    """Memory with a progress object: two quests in progress (Training at step 2 with 3 kills, and
    Elsewhere), in the room 10102."""
    import struct as _s
    PROG, HEAD, A, B = 0x3000000, 0x4000000, 0x4100000, 0x4200000

    def __init__(self, vtable=None, size=2):
        from imagine_overlay import quests as Q
        s = self._s
        prog = bytearray(Q.ZONE_AT + 4)
        s.pack_into("<I", prog, 0, vtable or Q.PROGRESS)
        s.pack_into("<Ii", prog, Q.ACTIVE_AT, self.HEAD, size)
        s.pack_into("<I", prog, Q.ZONE_AT, 10102)
        head = s.pack("<II", 0, self.A)
        a = bytearray(40)
        s.pack_into("<III", a, 0, self.B, 0, 0)
        s.pack_into("<H", a, 12, 2)
        s.pack_into("<5i", a, 20, 0, 0, 0, 0, 0)
        b = bytearray(40)
        s.pack_into("<H", b, 12, 1)
        b[18] = 1
        s.pack_into("<5i", b, 20, 3, 0, 0, 0, 0)
        self.blocks = {self.PROG: bytes(prog), self.HEAD: head, self.A: bytes(a), self.B: bytes(b)}

    def read(self, address, n):
        for base, data in self.blocks.items():
            if base <= address < base + len(data):
                return data[address - base:address - base + n]
        return None


class QuestReading(unittest.TestCase):
    def test_the_quests_and_the_room(self):
        from imagine_overlay import quests as Q
        g = FakeGame()
        s = Q.read_state(g.read, g.PROG)
        self.assertEqual(s.zone, 10102)
        self.assertEqual(s.quests, [Q.Quest(1, 1, [3, 0, 0, 0, 0]), Q.Quest(2, 0, [0, 0, 0, 0, 0])])
        self.assertIsNone(Q.read_state(FakeGame(vtable=0x1234).read, g.PROG))       # (logged out: search again)
        self.assertIsNone(Q.read_state(FakeGame(size=3).read, g.PROG).quests)        # (can't be read whole)

    def test_finding_the_progress_object(self):
        import struct
        from imagine_overlay import quests as Q
        g = FakeGame()
        region = bytearray(64)
        struct.pack_into("<III", region, 16, Q.RECORD, 0, 0x100)
        struct.pack_into("<I", region, 16 + 24, g.PROG)
        struct.pack_into("<III", region, 48, Q.RECORD, 0, 0)          # (not the own character's: no flag)
        proc = types.SimpleNamespace(regions=lambda: [(0x5000000, len(region))],
                                     read=lambda a, n: bytes(region[a - 0x5000000:a - 0x5000000 + n])
                                     if 0x5000000 <= a < 0x5000000 + len(region) else g.read(a, n))
        self.assertEqual(Q.find_progress(proc), g.PROG)

    def test_the_reader_searches_once_then_reads(self):
        from imagine_overlay import quests as Q
        g = FakeGame()
        r = Q.Reader(7, process=types.SimpleNamespace(read=g.read, close=lambda: None))
        with mock.patch.object(Q, "find_progress", lambda proc: g.PROG), \
                mock.patch.object(Q.threading, "Thread", lambda target, **k: types.SimpleNamespace(start=target)):
            self.assertIsNone(r.state())                              # (the search: in the background)
            self.assertEqual(len(r.state().quests), 2)


class QuestTracker(BabelData):
    def setUp(self):
        super().setUp()
        from imagine_overlay import quest_panel as QP, quests as Q
        self.QP, self.Q = QP, Q
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.char = {"quest_tracker": True, "quests_hidden": []}
        p = stand_in(QP.QuestPanel, self.root, {}, self.char)
        p.reader, p.read_at, p.opened, p.closed, p.show_all, p.show_hidden = None, 0.0, set(), set(), False, False
        p.faces = {}
        p.state = Q.State(10102, [Q.Quest(1, 1, [3, 0, 0, 0, 0]), Q.Quest(2, 0, [0] * 5), Q.Quest(999, 0, [0] * 5)])
        self.p = p

    def lines(self):
        return drawn_lines(self.p)

    def test_starts_folded(self):
        q = self.QP.QuestPanel.__new__(self.QP.QuestPanel)
        with mock.patch.object(PN.Panel, "__init__", lambda panel, overlay: setattr(panel, "folded", False)):
            self.QP.QuestPanel.__init__(q, None)
        self.assertTrue(q.folded)                                     # (no pulse: only the guide pulses)

    def test_here_first_and_open(self):
        p = self.p
        rows = [(i[4], i[6], i[7]) for i in (p.size() and p.drawn) if i[0] == "row"]
        self.assertEqual(rows, [("Training", True, "here"), ("Elsewhere", False, ""), ("Quest 999", False, "")])
        lines = self.lines()
        self.assertIn("Defeat 5 × Slime  3/5", lines)
        self.assertIn("Talk to Snakeman in Virtual Battle (here)", lines)
        self.assertIn("Next: Talk to Kano in Home III (18, 19)", lines)              # (closed: what's next)
        self.assertTrue(any(i[0] == "bar" and i[4:6] == (3, 5) for i in p.drawn))
        self.assertEqual(p.head_text(), "QUESTS  ·  Virtual Battle  ·  3")

    def test_open_close_and_hide(self):
        p = self.p
        p.pressed("row:1")
        self.assertNotIn("Talk to Snakeman in Virtual Battle (here)", self.lines())  # (closed by a click)
        self.assertIn("Defeat 5 × Slime  3/5", self.lines())                        # (its one line: the kills)
        p.pressed("row:2")
        self.assertIn("Talk to Kano in Home III (18, 19)", self.lines())
        p.pressed("hide:2")
        self.assertEqual(self.char["quests_hidden"], [2])
        self.assertIn("Hidden (1)", self.lines())
        p.pressed("row:hidden")
        p.pressed("unhide:2")
        self.assertEqual(self.char["quests_hidden"], [])

    def test_the_answers_and_turning_it_off(self):
        p = self.p
        p.state = self.Q.State(10102, [self.Q.Quest(1, 0, [0] * 5)])
        self.assertIn("Answer: I do. › Yes", self.lines())
        self.assertNotIn("close", [n for n, _ in p.head_buttons()])     # (no ×: turned off in its ⚙)
        p.pressed("close")
        self.assertTrue(p.enabled())
        p.pressed("gear")
        self.assertEqual(p.overlay.gears, ["quests"])
        from imagine_overlay.buffs import overlay as BO
        self.assertEqual(BO.SWITCHES["quests"], [("quest_tracker", "Show the Quest Tracker")])
        self.assertEqual([k for k, *_ in BO.SWITCHES["guide"]], ["dungeon_guide"])
        self.assertIn("dungeon_guide", BO.GLOBAL_SWITCHES)                # (for every character)
        self.char["quest_tracker"] = False
        self.assertFalse(p.enabled())

    def test_drawn_whole(self):
        from imagine_overlay import theme as T
        p = self.p
        p.canvas = T.ReusingCanvas(self.root)
        w, h = p.render(p.canvas)
        self.assertEqual(w, p.width)
        for zone in ("row:1", "row:2", "hide:1", "gear", "fold"):
            self.assertIn(zone, p.zones)
        self.assertNotIn("close", p.zones)

    def test_its_width_and_text_size(self):
        from imagine_overlay import theme as T
        p = self.p
        p.canvas = T.ReusingCanvas(self.root)
        _, small = p.render(p.canvas)
        self.char["quest_width"], self.char["quest_text"] = 420, 12
        w, big = p.render(p.canvas)
        self.assertEqual(w, 420)
        self.assertGreater(big, small)
        self.char["quest_width"] = "x"
        self.assertEqual(p.width, 300)                                   # (unreadable: the default)

    def test_items_in_colour_and_faces(self):
        p = self.p
        os.makedirs(os.path.join(self.folder, "npc-pictures"))
        face = tk.PhotoImage(master=self.root, width=32, height=32)
        face.put("#aa5500", to=(0, 0, 32, 32))
        face.write(os.path.join(self.folder, "npc-pictures", "N101.png"), format="png")
        p.state = self.Q.State(10102, [self.Q.Quest(3, 0, [1, 0, 0, 0, 0])])
        lines = self.lines()
        QP = self.QP
        self.assertEqual(runs_of(p, "Collect 3 × VB Training Card  1/3")["3 × VB Training Card"], QP.FARM)
        self.assertEqual(runs_of(p, "Bring: Trade Ticket B")["Trade Ticket B"], QP.BRING)
        self.assertNotIn("Bring: Be level 10 or higher", lines)        # (not an item)
        self.assertEqual(runs_of(p, "Hands over 3 × VB Training Card")["3 × VB Training Card"], QP.FARM)
        faces = [i for i in p.drawn if i[0] == "image"]
        self.assertEqual(faces[0][3].width(), 16)                     # (Snakeman's face, half size beside a line)
        from imagine_overlay import megaten as MT
        self.assertIsNone(MT.face_file(102))                          # (a name that isn't a plain file name)
        self.assertIsNone(MT.face_file(5))
        p.closed.add(3)
        self.assertEqual(runs_of(p, "Collect 3 × VB Training Card  1/3")["3 × VB Training Card"], QP.FARM)


class Maker(unittest.TestCase):
    """The guide maker, in a window that's never shown."""

    def setUp(self):
        from imagine_overlay.guides import maker as MK, page as PG
        self.MK = MK
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

        class Hidden(tk.Toplevel):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self.withdraw()
        for patch in (mock.patch.object(MK.tk, "Toplevel", Hidden), mock.patch.object(D, "USER_DIR", self.folder),
                      mock.patch.object(D, "SHIPPED_DIR", self.folder)):
            patch.start()
            self.addCleanup(patch.stop)
        self.saved = []
        self.app = types.SimpleNamespace(root=self.root, settings={"dungeon_guide": True, "guide_hidden": []},
                                         save_settings=lambda: None, current=None, clients={},
                                         _client_of=lambda name: None, guide_files={},
                                         _section=lambda parent, title, sub=None: A.App._section(None, parent, title, sub))
        self.app.reload_guides = lambda: self.app.__dict__.update(guide_files=D.load_all())
        from imagine_overlay import theme as T
        T.setup(self.root)
        self.page = PG.GuidesPage(self.app, self.root)

    def test_make_a_guide(self):
        mk = self.MK.GuideMaker(self.page, None, None)
        mk.v_dungeon.set("Shibuya Quartz")
        mk.v_level.set("30+")
        mk.v_route_on.set(True)
        mk.route.insert("1.0", "A) Go left\nB) Pull the lever\n   twice")
        mk.show_steps()
        self.assertIn("Read as 2 steps", mk.steps_note.cget("text"))
        mk.v_loot_on.set(True)
        mk.loot.insert("1.0", "Gem; Ore x2")
        mk.add_floor()
        mk.v_boss_on.set(True)
        mk.show_parts()                                             # (a boss block comes with the tick)
        mk.bosses[0].v_name.set("Big One")
        mk.bosses[0].v_weak["Fire"].set(True)
        mk.save()
        files = D.load_all()
        g = files["shibuya quartz"][0]
        self.assertEqual(g["level"], "30+")
        self.assertEqual(g["floors"][0]["route"], ["Go left", "Pull the lever twice"])
        self.assertEqual(g["floors"][0]["loot"], ["Gem", "Ore x2"])
        self.assertEqual(g["floors"][1]["bosses"], [{"name": "Big One", "weak": ["Fire"], "watch": ""}])
        self.assertIsNone(self.page.maker)
        self.assertTrue(self.page.tree.exists("shibuya quartz"))

    def test_unticked_parts_arent_kept_and_a_dungeon_is_needed(self):
        g = guide()
        mk = self.MK.GuideMaker(self.page, g, "yours")
        mk.v_route_on.set(False)
        mk.v_dungeon.set("")
        mk.save()
        self.assertIn("dungeon", mk.status.cget("text"))
        mk.v_dungeon.set("Dark Babel")
        mk.save()
        self.assertEqual(D.load_all()["dark babel"][0]["floors"][0]["route"], [])

    def test_a_big_map_is_kept_smaller_and_marks_follow_the_preview(self):
        mk = self.MK.GuideMaker(self.page, None, None)
        image = tk.PhotoImage(master=self.root, width=2400, height=1200)
        image.put("#225588", to=(0, 0, 2400, 1200))
        mk.set_map(image)
        m = mk.guide["floors"][0]["map"]
        self.assertEqual((m["w"], m["h"]), (800, 400))              # (thinned by 3: 1000 at most)
        self.assertTrue(base64.b64decode(m["png"]).startswith(b"\x89PNG"))
        k = mk.preview_scale()
        mk.put_mark(types.SimpleNamespace(x=10, y=20))
        self.assertEqual(m["marks"], [[10 * k, 20 * k]])
        mk.take_mark(None)
        self.assertEqual(m["marks"], [])
        mk.close()


class Settings(unittest.TestCase):
    def test_defaults_and_cleaning(self):
        self.assertTrue(A.GLOBAL_DEFAULTS["dungeon_guide"])
        self.assertEqual(A.CHARACTER_DEFAULTS["guide_position"], [])
        self.assertEqual(A._clean("guide_hidden", ["dark babel", 3, "", "dark babel"]), ["dark babel"])
        self.assertIn(("guides", "Dungeon Guide"), A.App.TOOL_TABS)
        self.assertTrue(A.CHARACTER_DEFAULTS["quest_tracker"])
        self.assertEqual(A._clean("quests_hidden", [5, 5, "x", -1, 70000, 6]), [5, 6])


if __name__ == "__main__":
    unittest.main()
