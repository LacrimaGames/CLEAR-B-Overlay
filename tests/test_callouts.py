"""Callouts (callouts.py), the focus target (overlays/focus.py) and the focus hotkey."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import types
import unittest
from unittest import mock

from imagine_overlay import callouts as CO, enemy_casts as EC, hotkeys as HK
from imagine_overlay.overlays import focus as FO


class FakeReads:
    def __init__(self, enemies, zone=1060901, where=None):          # (Inside Abaddon)
        self.list, self.zone_id = enemies, zone
        self.where = where or {}            # entity number: (x, z); 0 is you
        self.position_reads = 0

    def zone(self):
        return self.zone_id

    def enemies(self):
        return [{"entityID": eid, "type": t} for eid, t in self.list]

    def me(self):
        return 0

    def position(self, eid):
        self.position_reads += 1
        x, y = self.where.get(eid, (None, None))
        return None if x is None else {"x": x, "y": y, "z": 10.0}      # (z: the height)


def client(enemies, names, pid=1):
    return types.SimpleNamespace(pid=pid, name="Hero", reads=FakeReads(enemies), mem=None,
                                 demon_name=lambda t: names[t])


class Book:
    def get(self, number):
        return EC.Skill(number, {713: "ソルニゲル", 66: "Hell Fire"}.get(number, f"Skill {number}"), None, None)


class Rules(unittest.TestCase):
    def test_the_abaddon_callouts_come_first(self):
        rules = CO.default_rules()
        self.assertEqual([r["what"] for r in rules], ["713", "Belphegor", "Mot", "Baphomet", "Beelzebub", "Alciel", "8158", "5039", "390", "1136", "Abaddon"])
        by = {r["what"]: r["by"] for r in rules if r["when"] == "cast"}
        self.assertEqual(by, {"713": "Alciel", "8158": "Alciel", "5039": "Baphomet", "390": "Beelzebub",
                              "1136": "Alciel"})
        near = rules[-1]
        self.assertEqual((near["when"], near["range"]), ("near", 120))

    def test_newer_built_in_ones_are_given_once(self):
        old = CO.default_rules()[:3]
        old[2]["on"] = False                                     # (your own changes stay)
        rules, given = CO.give_new(old, list(CO.GIVEN_BEFORE))
        self.assertEqual([r["what"] for r in rules], ["713", "Belphegor", "Mot", "Baphomet", "Beelzebub", "Alciel", "8158", "5039", "390", "1136", "Abaddon"])
        self.assertFalse(rules[2]["on"])
        rules = [r for r in rules if r["what"] != "Baphomet"]    # taken out: stays out
        self.assertNotIn("Baphomet", [r["what"] for r in CO.give_new(rules, given)[0]])
        fresh, _ = CO.give_new(CO.default_rules(), list(CO.GIVEN_BEFORE))
        self.assertEqual(len(fresh), len(CO.BUILT_IN))           # a new install: none twice

    def test_beelzebub_is_the_fly_lord_too(self):
        self.assertTrue(CO.name_matches({"what": "Beelzebub"}, "Beelzebub (Fly)"))

    def test_clean_drops_the_malformed(self):
        rules = CO.clean([{"when": "cast", "what": " 66 ", "color": "pink", "sound": "boom"},
                          {"when": "never", "what": "x"}, {"when": "spawn", "what": ""}, "junk"])
        self.assertEqual(len(rules), 1)
        self.assertEqual((rules[0]["what"], rules[0]["color"], rules[0]["sound"]), ("66", "red", "alarm"))
        self.assertEqual(CO.clean("junk"), CO.default_rules())

    def test_names_are_whole_words(self):
        mot = {"what": "Mot"}
        self.assertTrue(CO.name_matches(mot, "Mot"))
        self.assertTrue(CO.name_matches(mot, "Lazy Mot"))
        self.assertFalse(CO.name_matches(mot, "Mothman"))

    def test_skills_by_number_or_name(self):
        self.assertTrue(CO.skill_matches({"what": "713"}, 713, "ソルニゲル"))
        self.assertFalse(CO.skill_matches({"what": "713"}, 66, "Hell Fire"))
        self.assertTrue(CO.skill_matches({"what": "hell fire"}, 66, "Hell Fire"))

    def test_cast_by_one_enemy_only(self):
        rule = {"what": "5039", "by": "Baphomet"}
        self.assertTrue(CO.skill_matches(rule, 5039, "Mamudoon", "Baphomet"))
        self.assertFalse(CO.skill_matches(rule, 5039, "Mamudoon", "Pazuzu"))
        self.assertTrue(CO.skill_matches({"what": "5039", "by": ""}, 5039, "Mamudoon", "Pazuzu"))

    def test_the_distance_on_the_banner(self):
        a = CO.Alert(CO.default_rules()[0], "Sol Niger", "", 0.0, 4.4, 5.0)
        self.assertIsNone(a.distance_text(1))
        a.dist[1] = 85.0
        self.assertEqual(a.distance_text(1), ("IN RANGE · 85 away", CO.DANGER))
        a.dist[1] = 387.4
        self.assertEqual(a.distance_text(1), ("YOU · 387 away · SAFE", CO.SAFE))
        b = CO.Alert(CO.default_rules()[6], "Black Sun", "", 0.0, 4.4, 5.0, dist={1: 300.0})
        self.assertEqual(b.distance_text(1)[0], "you: 300 away")      # (no range known: no verdict)

    def test_clean_ranges(self):
        r = CO.clean_rule({"when": "near", "what": "Abaddon", "range": "abc"})
        self.assertEqual(r["range"], 120)                            # (a "too close" one needs one)
        self.assertEqual(CO.clean_rule({"when": "spawn", "what": "Mot", "range": 50})["range"], 0)
        self.assertEqual(CO.clean_rule({"when": "cast", "what": "1", "range": "99999"})["range"], CO.MOST_RANGE)


class Watching(unittest.TestCase):
    def setUp(self):
        self.actions = {}
        self.records = mock.patch.object(CO.world, "_record", lambda reads, eid: eid * 10)
        self.reads = mock.patch.object(CO.EC, "read_action", lambda m, rec: self.actions.get(rec // 10))
        self.records.start()
        self.reads.start()
        self.addCleanup(self.records.stop)
        self.addCleanup(self.reads.stop)
        self.learned = EC.Learned.__new__(EC.Learned)
        self.learned.cast_ms, self.learned.damage, self.learned.dirty = {}, {}, False
        self.learned.saw_cast = lambda number, ms: self.learned.cast_ms.__setitem__(number, ms)

    def look(self, c, callouts=None, now=0.0):
        return (callouts or self.callouts).look([c], CO.default_rules(), Book(), self.learned, now)

    def test_an_appear_callout_once_per_enemy(self):
        self.callouts = CO.Callouts()
        c = client([(5, 100), (6, 101), (7, 102)], {100: "Belphegor", 101: "Mothman", 102: "Fly"})
        first = self.look(c)
        self.assertEqual([a.title for a in first], ["Belphegor appeared"])
        self.assertEqual(self.look(c, now=10.0), [])           # still there: not again

    def test_a_cast_callout_when_it_begins_with_its_countdown(self):
        self.callouts = CO.Callouts()
        c = client([(5, 100)], {100: "Alciel"})
        self.actions[5] = (0, 0, 0, 0)
        self.assertEqual([a.title for a in self.look(c)], ["Alciel appeared"])
        self.actions[5] = (2, 713, 1000, 9)
        alerts = self.look(c, now=1.0)
        self.assertEqual([a.title for a in alerts], ["Sol Niger"])
        self.assertEqual(alerts[0].expected, 4.4)                # as seen in Abaddon, until learned
        self.assertIn("Alciel casts it", alerts[0].line)
        self.assertEqual(self.look(c, now=1.2), [])              # the same cast: once
        self.actions[5] = (5, 713, 5000, 9)
        self.assertEqual(self.look(c, now=5.0), [])
        self.assertEqual(self.learned.cast_ms[713], 4000)        # learned from the game's clock
        self.assertEqual([(s.caster, s.number) for s in self.callouts.seen_lately()], [("Alciel", 713)])

    def test_flies_are_never_looked_at(self):
        self.callouts = CO.Callouts()
        c = client([(7, 102)], {102: "Fly"})
        self.actions[7] = (2, 713, 1000, 9)
        self.assertEqual(self.look(c), [])
        self.assertEqual(self.callouts.seen_lately(), [])

    def test_too_close_comes_once_and_stays_while_you_are(self):
        self.callouts = CO.Callouts()
        c = client([(5, 100), (6, 101)], {100: "Abaddon", 101: "Pazuzu"})
        c.reads.where = {0: (0.0, 0.0), 5: (300.0, 0.0), 6: (10.0, 0.0)}
        self.assertEqual([a for a in self.look(c) if a.kind == "near"], [])      # 300 away: fine
        c.reads.where[5] = (90.0, 0.0)
        first = [a for a in self.look(c, now=1.0) if a.kind == "near"]
        self.assertEqual([a.title for a in first], ["You are too close to Abaddon."])
        self.assertEqual(first[0].distance_text(1)[0], "IN RANGE · 90 away")
        c.reads.where[5] = (60.0, 0.0)
        self.assertEqual([a for a in self.look(c, now=1.2) if a.kind == "near"], [])   # (still the same one)
        self.assertEqual(first[0].dist[1], 60.0)
        self.assertGreater(first[0].until, 1.2)
        c.reads.where[5] = (500.0, 0.0)
        self.look(c, now=1.4)
        self.assertLess(first[0].until, 1.4 + CO.NEAR_HOLD + 0.01)        # (goes away soon)

    def test_no_positions_read_without_a_too_close_enemy(self):
        self.callouts = CO.Callouts()
        c = client([(6, 101)], {101: "Pazuzu"})
        self.look(c)
        self.assertEqual(c.reads.position_reads, 0)

    def test_a_cast_callout_says_how_far_you_are(self):
        self.callouts = CO.Callouts()
        c = client([(5, 100)], {100: "Alciel"})
        c.reads.where = {0: (0.0, 0.0), 5: (0.0, 200.0)}
        self.actions[5] = (2, 713, 1000, 9)
        alert = [a for a in self.look(c) if a.kind == "cast"][0]
        self.assertEqual(alert.distance_text(1), ("YOU · 200 away · SAFE", CO.SAFE))
        c.reads.where[0] = (0.0, 150.0)
        self.look(c, now=0.5)
        self.assertEqual(alert.distance_text(1)[0], "IN RANGE · 50 away")

    def test_many_new_enemies_are_looked_up_a_few_at_a_time(self):
        self.callouts = CO.Callouts()
        looked = []
        with mock.patch.object(CO.world, "_record", lambda reads, eid: looked.append(eid) or eid * 10):
            c = client([(i, 100) for i in range(1, 21)], {100: "Pazuzu"})
            self.look(c)
            self.assertEqual(len(looked), CO.RECORDS_PER_LOOK)
            self.look(c, now=0.2)
            self.assertEqual(len(looked), 2 * CO.RECORDS_PER_LOOK)

    def test_the_demon_list_is_read_in_the_background_first(self):
        self.callouts = CO.Callouts()
        c = client([(5, 100)], {100: "Belphegor"})
        c._demons = None                                   # (the app's client, before its list is read)
        started = []
        with mock.patch.object(CO.threading, "Thread",
                               lambda **k: types.SimpleNamespace(start=lambda: started.append(k["args"]))):
            self.assertEqual(self.look(c), [])             # not yet: no look
            self.assertEqual(len(started), 1)
            self.look(c, now=0.2)
            self.assertEqual(len(started), 1)              # (once)
        c._demons = {"100": {"name": "Belphegor"}}
        self.assertEqual([a.title for a in self.look(c, now=0.4)], ["Belphegor appeared"])

    def test_two_clients_call_it_out_once(self):
        self.callouts = CO.Callouts()
        names = {100: "Belphegor"}
        a, b = client([(5, 100)], names, pid=1), client([(5, 100)], names, pid=2)
        alerts = self.callouts.look([a, b], CO.default_rules(), Book(), self.learned, 0.0)
        self.assertEqual(len(alerts), 1)


class OnlyIn(unittest.TestCase):
    """A callout for one dungeon or zone: elsewhere it doesn't come, and with none for where you are
    the enemies aren't read at all."""

    NAMES = {1060901: "Inside Abaddon", 1160101: "Obscure Space", 1060301: "Floor of Malice",
             500101: "Suginami Tunnels (Love)", 70101: "Home III"}

    def setUp(self):
        self.asked = []
        self.names = types.SimpleNamespace(of=lambda pid, zone: self.asked.append(zone) or self.NAMES.get(zone))
        self.reads = 0
        for target, new in (("_record", lambda reads, eid: eid * 10),):
            p = mock.patch.object(CO.world, target, new)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(CO.EC, "read_action", lambda m, rec: (0, 0, 0, 0))
        p.start()
        self.addCleanup(p.stop)

    def client(self, zone):
        c = client([(5, 100)], {100: "Baphomet"})
        c.reads.zone_id = zone
        real = c.reads.enemies

        def enemies():
            self.reads += 1
            return real()
        c.reads.enemies = enemies
        return c

    def look(self, callouts, c, rules=None, now=0.0, **kw):
        return [a.title for a in callouts.look([c], rules or CO.default_rules(), Book(), None, now,
                                               names=self.names, **kw)]

    def test_every_built_in_one_is_for_abaddon(self):
        self.assertEqual({r["where"] for r in CO.default_rules()}, {"Inside Abaddon"})

    def test_a_normal_baphomet_isnt_called_out(self):
        self.assertEqual(self.look(CO.Callouts(), self.client(1160101)), [])
        self.assertEqual(self.reads, 0)                          # (nothing read: no callout is for there)
        self.assertEqual(self.look(CO.Callouts(), self.client(1060901)), ["Baphomet appeared"])

    def test_going_in_is_noticed_within_a_second(self):
        callouts, c = CO.Callouts(), self.client(70101)
        self.assertEqual(self.look(callouts, c), [])
        c.reads.zone_id = 1060901
        self.assertEqual(self.look(callouts, c, now=0.4), [])
        self.assertEqual(self.look(callouts, c, now=CO.PLACE_EVERY), ["Baphomet appeared"])
        c.reads.zone_id, before = 70101, self.reads
        self.look(callouts, c, now=5.0)                          # (and out again)
        self.assertEqual(self.reads, before)

    def test_one_for_anywhere_comes_anywhere(self):
        rules = [CO.clean_rule({"when": "spawn", "what": "Baphomet"})]
        self.assertEqual(rules[0]["where"], "")
        self.assertEqual(self.look(CO.Callouts(), self.client(70101), rules), ["Baphomet appeared"])
        self.assertEqual(self.asked, [])

    def test_seen_lately_open_reads_everywhere(self):
        self.assertEqual(self.look(CO.Callouts(), self.client(1160101), all_casts=True), [])
        self.assertEqual(self.reads, 1)

    def test_a_dungeon_whose_name_isnt_known_yet_counts(self):
        self.NAMES = {}
        self.assertEqual(self.look(CO.Callouts(), self.client(1060901)), ["Baphomet appeared"])
        self.assertEqual(self.look(CO.Callouts(), self.client(70101)), [])       # (not a dungeon at all)

    def test_places(self):
        from imagine_overlay import zones as ZN
        self.assertEqual(ZN.own_place(1060901, "Inside Abaddon"), "Inside Abaddon")
        self.assertEqual(ZN.own_place(1060301, "Floor of Malice"), "Dark Babel")
        self.assertEqual(ZN.own_place(500101, "Suginami Tunnels (Love)"), "Suginami Tunnels")
        self.assertEqual(ZN.own_place(70101, "Home III"), "Home III")
        self.assertIsNone(ZN.own_place(70101, None))
        self.assertTrue(ZN.in_place(500101, "Suginami Tunnels (Love)", "suginami tunnels"))
        self.assertTrue(ZN.in_place(1160101, "Obscure Space", "Obscure Space"))
        self.assertFalse(ZN.in_place(1060901, "Inside Abaddon", "Dark Babel"))
        self.assertFalse(ZN.in_place(1060301, "Floor of Malice", "Inside Abaddon"))
        self.assertFalse(ZN.in_place(70101, "Home III", "Home II"))

    def test_saved_ones_are_placed_once_and_keep_your_changes(self):
        saved = [{k: v for k, v in r.items() if k != "where"} for r in CO.default_rules()]
        saved[3].update(on=False, label="GOAT", sound="low")                  # (Baphomet, changed)
        saved.append({"when": "spawn", "what": "Pazuzu"})                     # (your own)
        saved.append({"when": "cast", "what": "5039", "by": "Pazuzu"})        # (not Baphomet's)
        rules = CO.place_built_in(CO.clean(saved))
        self.assertEqual([r["where"] for r in rules], ["Inside Abaddon"] * 11 + ["", ""])
        self.assertEqual((rules[3]["on"], rules[3]["label"], rules[3]["sound"]), (False, "GOAT", "low"))

    def test_settings_place_them_once(self):
        import json
        from imagine_overlay import app as A
        old = [{k: v for k, v in r.items() if k != "where"} for r in CO.default_rules()]
        os.makedirs(os.path.dirname(A.SETTINGS_PATH), exist_ok=True)

        def load(**saved):
            with open(A.SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump({"characters": {}, **saved}, f)
            self.addCleanup(lambda: os.path.exists(A.SETTINGS_PATH) and os.remove(A.SETTINGS_PATH))
            return A.load_settings()
        s = load(callouts=old, callouts_given=[k for k, _ in CO.BUILT_IN])
        self.assertTrue(s["callouts_placed"])
        self.assertEqual({r["where"] for r in s["callouts"]}, {"Inside Abaddon"})
        s["callouts"][3]["where"] = ""                                        # (set to Anywhere since)
        again = load(callouts=s["callouts"], callouts_given=s["callouts_given"], callouts_placed=True)
        self.assertEqual(again["callouts"][3]["where"], "")


class SharedScan(unittest.TestCase):
    """The callouts and the death recap look at one reading of the enemies (enemies.py)."""

    def setUp(self):
        from imagine_overlay import enemies as EN
        self.EN = EN
        self.actions = []
        for target, name, new in ((EN.world, "_record", lambda reads, eid: eid * 10),
                                  (EN.EC, "read_action", lambda m, rec: self.actions.append(rec) or (0, 0, 0, 0))):
            p = mock.patch.object(target, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.listed = 0
        self.c = client([(5, 100), (7, 102)], {100: "Alciel", 101: "Mot", 102: "Fly"})
        real = self.c.reads.enemies

        def enemies():
            self.listed += 1
            return real()
        self.c.reads.enemies = enemies

    def test_read_once_for_both(self):
        near = self.EN.nearby(self.c)
        self.assertIs(self.EN.nearby(self.c), near)
        first = near.look(self.c, 1.0)
        self.assertIs(near.look(self.c, 1.0, patient=True), first)
        self.assertEqual((self.listed, self.actions), (1, [50]))        # (and the flies' actions never)
        near.look(self.c, 1.2)
        self.assertEqual(self.listed, 2)

    def test_with_no_enemies_once_a_second(self):
        near = self.EN.nearby(self.c)
        self.c.reads.list = []
        for i in range(5):
            near.look(self.c, i * 0.2, patient=True)
        self.assertEqual(self.listed, 1)
        self.c.reads.list = [(5, 100)]
        self.assertEqual(list(near.look(self.c, 1.0, patient=True)), [5])
        near.look(self.c, 1.2, patient=True)                            # (one is there: at the full pace)
        self.assertEqual(self.listed, 3)

    def test_the_callouts_dont_wait_for_it(self):
        near = self.EN.nearby(self.c)
        self.c.reads.list = []
        near.look(self.c, 0.0, patient=True)
        near.look(self.c, 0.2)
        self.assertEqual(self.listed, 2)

    def test_a_number_given_to_another_enemy(self):
        near = self.EN.nearby(self.c)
        near.look(self.c, 0.0)
        self.c.reads.list = [(5, 101)]
        self.assertEqual(near.look(self.c, 0.2)[5].name, "Mot")


class FocusHotkey(unittest.TestCase):
    def test_ctrl_t_is_given_once_to_settings_from_before(self):
        keys, offered = HK.offer_new({"mute": [2, 0x4D, "Ctrl+M"]}, list(HK.OFFERED_BEFORE))
        self.assertEqual(keys["focus"], [2, 0x54, "Ctrl+T"])
        self.assertIn("focus", offered)
        keys.pop("focus")                                          # cleared by the user: stays cleared
        self.assertNotIn("focus", HK.offer_new(keys, offered)[0])

    def test_not_over_a_combination_in_use(self):
        keys, _ = HK.offer_new({"kits": [2, 0x54, "Ctrl+T"]}, list(HK.OFFERED_BEFORE))
        self.assertNotIn("focus", keys)


class Focus(unittest.TestCase):
    def frame(self, target=9):
        f = FO.FocusFrame.__new__(FO.FocusFrame)
        f.unit = f.cast = f.watch = None
        f.eid = f.name = f.demon_type = f.far_since = f.dead_since = None
        f.settings = lambda: {"focus_enabled": True}
        f.show = lambda *a, **k: None
        f.overlay = types.SimpleNamespace(client=types.SimpleNamespace(reads=types.SimpleNamespace(
            target=lambda: target)))
        return f

    def test_toggle_sets_and_clears(self):
        f = self.frame()
        unit = FO.world.Unit(9, "Alciel", 50, 100)
        with mock.patch.object(FO.world, "target", lambda c: unit):
            self.assertEqual(f.toggle(), "Alciel")
            self.assertEqual(f.eid, 9)
            self.assertIsNone(f.toggle())                          # the same target again: cleared
            self.assertIsNone(f.eid)

    def test_greys_out_far_away_then_lets_go(self):
        f = self.frame()
        f.set_to(FO.world.Unit(9, "Alciel", 50, 100))
        with mock.patch.object(FO.world, "entity", lambda c, eid, name: None), \
                mock.patch.object(FO.time, "monotonic", side_effect=[100.0, 100.0 + FO.GONE_AFTER + 1]):
            f.read()
            self.assertEqual((f.eid, f.far_since), (9, 100.0))
            f.read()
        self.assertIsNone(f.eid)

    def test_lets_go_when_it_dies(self):
        f = self.frame()
        f.set_to(FO.world.Unit(9, "Alciel", 50, 100))
        dead = FO.world.Unit(9, "Alciel", 0, 100)
        with mock.patch.object(FO.world, "entity", lambda c, eid, name: dead), \
                mock.patch.object(FO.time, "monotonic", side_effect=[10.0, 10.0 + FO.DEAD_AFTER + 1]):
            f.read()
            self.assertEqual(f.eid, 9)
            f.read()
        self.assertIsNone(f.eid)


class GroundDistance(unittest.TestCase):
    def test_x_and_y_are_the_ground_z_the_height(self):
        from imagine_overlay import callouts as C
        self.assertEqual(C.ground_distance({"x": 0, "y": 0, "z": 10}, {"x": 3, "y": 4, "z": 410}), 5.0)
        self.assertEqual(C.ground_distance({"x": 0, "y": 0, "z": 10}, {"x": 0, "y": 0, "z": 410}), 0.0)
        self.assertIsNone(C.ground_distance(None, {"x": 0, "y": 0, "z": 0}))


if __name__ == "__main__":
    unittest.main()
