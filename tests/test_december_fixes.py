"""Fixes of 2026-12-29: every room of a route into a dungeon counts for it, a refused teleport hotkey is
said at the favourite, each overlay shows as soon as its own data is there, the log isn't flooded, a
Presser made of what you had isn't loot, and Store in Tank logs where its time goes."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import logging
import time
import tkinter as tk
import types
import unittest
from tkinter import ttk
from unittest import mock

from imagine_overlay import app as A, callouts as CO, hotkeys as HK, megaten as MT, runs as R, tank_store as TS
from imagine_overlay import world, zones as Z
from imagine_overlay.buffs import overlay as OV
from imagine_overlay.guides import tracker as TR

ICHIGAYA, SHIBUYA = "Home II Ichigaya Ruins Route", "Home II Shibuya Underground Route"
FIRST, HUB, BOSS, REST = 1100301, 1100001, 1100002, 80105


class Rooms(unittest.TestCase):
    """Home II: its first room is named after the way in, the hub and the boss room only "Home II"."""

    def setUp(self):
        self.names = Z.Names(path="no such file")
        self.names.names = {FIRST: ICHIGAYA, 1100201: SHIBUYA, HUB: "Home II", BOSS: "Home II", REST: "Home II",
                            500101: "Suginami Tunnels (Love)", 70101: "Home III"}

    def room(self, zone, pid=1):
        return self.names.room(pid, zone)

    def test_the_way_in_is_remembered(self):
        self.assertEqual(self.room(HUB), "Home II")                       # (started in there: not known)
        self.assertEqual([self.room(z) for z in (FIRST, HUB, REST, HUB, BOSS)],
                         [ICHIGAYA, ICHIGAYA, "Home II", ICHIGAYA, ICHIGAYA])
        self.assertEqual(self.room(HUB, pid=2), "Home II")                # (each client its own)
        self.room(1100201)
        self.assertEqual(self.room(BOSS), SHIBUYA)                        # (the other way, the next time)
        self.room(70101)
        self.assertEqual(self.room(BOSS), SHIBUYA)                        # (a town in between)
        self.room(500101)
        self.assertEqual(self.room(BOSS), "Home II")                      # (another dungeon in between)

    def rules_on(self, zone, where=ICHIGAYA):
        rules = [CO.clean_rule({"when": "spawn", "what": "Oni", "where": where})]
        return [r["on"] for r in CO.for_here(rules, zone, self.names, 1)]

    def test_a_callout_for_the_route_works_in_every_room(self):
        self.room(FIRST)
        for zone in (FIRST, HUB, BOSS):
            self.assertEqual(self.rules_on(zone), [True], zone)
            self.assertEqual(self.rules_on(zone, SHIBUYA), [False], zone)
            self.assertEqual(self.rules_on(zone, "Home II"), [True], zone)
        self.assertEqual(self.rules_on(500101), [False])

    def test_with_the_way_not_known_it_counts(self):
        self.assertEqual(self.rules_on(HUB), [True])                      # (better one too many than none)
        self.assertEqual(self.rules_on(REST), [False])                    # (the rest room is no dungeon)

    def test_the_guide_knows_the_dungeon_in_every_room(self):
        self.assertEqual(MT.place(ICHIGAYA)["name"], "Home II")
        self.assertTrue(MT.mechanics(ICHIGAYA) is not None or MT.mechanics("Home II") is None)
        keys = set()
        for zone in (FIRST, HUB, BOSS):
            key, what, _ = TR.lookup({}, zone, self.room(zone))
            keys.add(key)
            self.assertEqual(what["room"], ICHIGAYA)
        self.assertEqual(keys, {"home ii"})                               # (one run: it opens once)

    def test_other_names_are_left_alone(self):
        self.assertIsNone(Z.route_of("Home III Service Entrance"))
        self.assertIsNone(Z.shared_room("Home III"))
        self.assertIsNone(MT.place("Home II Something Else"))


class RefusedHotkeys(unittest.TestCase):
    def app(self, refused=("teleport1",), on=True):
        return types.SimpleNamespace(settings={"hotkeys_on": on, "hotkeys": HK.defaults()},
                                     hotkeys_refused=list(refused))

    def test_which_hotkey_a_favourite_has(self):
        find = A.App.favourite_hotkey
        with mock.patch.object(A.PG, "hotkey_on", lambda app, a: True):
            self.assertEqual(find(self.app(), 0), ("Ctrl+F1", True))
            self.assertEqual(find(self.app(), 1), ("Ctrl+F2", False))
            self.assertIsNone(find(self.app(), 12))                       # (the 13th has none)
            self.assertIsNone(find(self.app(on=False), 0))

    def test_the_list_says_so(self):
        from imagine_overlay import theme as T
        from imagine_overlay.teleport import page as P
        root = tk.Tk()
        root.withdraw()
        T.setup(root)
        self.addCleanup(root.destroy)
        a, b, c = [P.P.key(p) for p in P.P.places(P.P.KNOWN)][:3]
        s = {"teleport_places": [a, b, c], "teleport_list": []}
        hotkeys = {0: ("Ctrl+F1", True), 1: ("Ctrl+F2", False)}
        tab = P.TeleportPage.__new__(P.TeleportPage)
        tab.app = types.SimpleNamespace(current="Hero", char_settings=lambda n: s, favourite_hotkey=hotkeys.get)
        tab.pictures = types.SimpleNamespace(get=lambda place, size: None)
        tab.chosen, tab.preview_soon, tab.dragging = P.ChosenList(root), lambda ms=0: None, None
        tab.fill_chosen(s)
        rows = {k: (tab.chosen.item(k, "text"), tuple(tab.chosen.item(k, "tags") or ())) for k in (a, b, c)}
        self.assertIn("Ctrl+F1 is used by another program", rows[a][0])
        self.assertEqual(rows[a][1], ("taken",))
        self.assertTrue(rows[b][0].endswith("Ctrl+F2"))
        self.assertEqual((rows[b][1], "\n" in rows[c][0]), ((), False))
        hotkeys[0] = ("Ctrl+F1", False)                                   # (free again)
        tab.hotkeys_changed()
        self.assertNotIn("another program", tab.chosen.item(a, "text"))
        self.assertFalse(tab.chosen.item(a, "tags"))

    def test_the_log_has_each_refusal_once(self):
        hk = HK.Hotkeys()
        with mock.patch.object(HK.user32, "RegisterHotKey", lambda *a: 0), self.assertLogs("hotkeys") as said:
            for _ in range(3):
                self.assertEqual(hk.apply({"mute": [2, 0x4D, "Ctrl+M"]}), ["mute"])
            hk.stop()
        self.assertEqual(len(said.records), 1)


class SoonerAfterTheStart(unittest.TestCase):
    def overlay(self, reads, table=True, saved=True, names=False):
        return types.SimpleNamespace(booted=False, boot_reads=set(reads),
                                     client=types.SimpleNamespace(_table={1: "x"} if table else None),
                                     app=types.SimpleNamespace(table={1: "x"} if saved else {}),
                                     durability=types.SimpleNamespace(waiting=names))

    def waiting(self, *a, **k):
        return set(OV.BuffOverlay._not_ready(self.overlay(*a, **k)))

    def test_each_overlay_with_its_own_data(self):
        self.assertEqual(self.waiting(("buffs", "target", "party", "gear")), set())
        self.assertEqual(self.waiting(("buffs",)), {"target", "party", "durability"})
        self.assertEqual(self.waiting(("buffs", "target", "party", "gear"), names=True), {"durability"})

    def test_a_saved_copy_of_the_names_will_do_meanwhile(self):
        self.assertEqual(self.waiting(("buffs", "target", "party", "gear"), table=False), set())
        self.assertEqual(self.waiting(("buffs", "target", "party", "gear"), table=False, saved=False),
                         {"list", "bar"})

    def test_all_of_them_once_loaded(self):
        o = self.overlay(())
        o.booted = True
        self.assertEqual(set(OV.BuffOverlay._not_ready(o)), set())

    def test_the_status_table_is_found_where_it_was(self):
        read, client = [], types.SimpleNamespace(
            _table=None, _table_retry=0.0, _table_search=False, _table_found=None, _table_kept=False,
            table_error=None, mem="mem", pid=7, label=lambda: "Hero",
            app=types.SimpleNamespace(remember_table=lambda t: None, table={}))
        with mock.patch.object(A.finds, "get", lambda pid, what: [0x1000, 500]), \
                mock.patch.object(A.B, "read_status_table", lambda m, where: read.append(where) or {1: "x"}):
            self.assertEqual(A.Client.status_table(client), {1: "x"})
        self.assertEqual(read, [(0x1000, 500)])


class TheLog(unittest.TestCase):
    def record(self, line, *args, level=logging.DEBUG):
        return logging.LogRecord("world", level, "x.py", 1, line, args, None)

    def test_the_same_line_once_a_minute(self):
        f = A.Repeats()
        with mock.patch.object(A.time, "monotonic") as now:
            now.return_value = 1000.0
            self.assertTrue(f.filter(self.record("no party list: %s", "x")))
            for _ in range(9):
                self.assertFalse(f.filter(self.record("no party list: %s", "x")))
            self.assertTrue(f.filter(self.record("no party list: %s", "y")))       # (another one)
            self.assertTrue(f.filter(self.record("no party list: %s", "x", level=logging.INFO)))
            now.return_value += A.Repeats.EVERY
            again = self.record("no party list: %s", "x")
            self.assertTrue(f.filter(again))
            self.assertIn("9 more", again.getMessage())

    def test_every_line_while_a_debug_log_is_made(self):
        f = A.Repeats()
        f.all = True
        self.assertTrue(all(f.filter(self.record("same")) for _ in range(5)))

    def test_no_party_is_no_error(self):
        client = types.SimpleNamespace(reads=types.SimpleNamespace(subsystem=lambda n: None), mem=None)
        with self.assertNoLogs("world", logging.DEBUG):
            self.assertEqual(world.party(client), [])


class Pressers(unittest.TestCase):
    NAMES = {27375: "MAG Presser α", 9001: "Apple Presser", 5332: "Valuable Card"}

    def run_with(self, before, after):
        run = R.Run("Hero", "Home II", before, None)
        run.feed(after, None, name_of=self.NAMES.get)
        return run.items

    def test_made_of_your_magnetite(self):
        # (measured: 48,000 to 49,400 Magnetite fewer between two reads, and a Presser more)
        self.assertEqual(self.run_with({800: 49500, 27375: 5}, {800: 233, 27375: 6}), {})
        self.assertEqual(self.run_with({800: 49500}, {800: 700, 27375: 1, 5332: 2}), {5332: 2})   # (the rest counts)

    def test_a_dropped_one_counts(self):
        self.assertEqual(self.run_with({800: 20000}, {800: 20900, 27375: 1}), {27375: 1})
        self.assertEqual(self.run_with({800: 20000}, {800: 9200, 27375: 1}), {27375: 1})     # (a round of buffs)

    def test_made_of_apples(self):
        self.assertEqual(self.run_with({74: 1900}, {74: 900, 9001: 1}), {})
        self.assertEqual(self.run_with({74: 1900}, {74: 1895, 9001: 1}), {9001: 1})


class LessWork(unittest.TestCase):
    """The game's addresses are kept for a moment, and what looks the same isn't drawn again."""

    def reads(self):
        looked = []
        words = {0x1000: 7, 0x2000: 7, 0x3000: 9}
        where = {256: 0x1000, 53: 0x3000, 102: None}
        reads = types.SimpleNamespace(subsystem=lambda n, ending=True: looked.append(n) or where[n])
        from imagine_overlay import addresses
        return addresses.keep(reads, types.SimpleNamespace(u32=words.__getitem__)), looked, words, where, addresses

    def test_a_part_is_looked_up_once_in_a_while(self):
        reads, looked, _, _, module = self.reads()
        with mock.patch.object(module.time, "monotonic") as now:
            now.return_value = 100.0
            self.assertEqual([reads.subsystem(256) for _ in range(5)], [0x1000] * 5)
            self.assertEqual(looked, [256])
            now.return_value += module.KEEP_FOR
            reads.subsystem(256)
            self.assertEqual(looked, [256, 256])

    def test_one_that_is_gone_is_looked_up_again(self):
        reads, looked, words, where, _ = self.reads()
        reads.subsystem(256)
        words[0x1000], where[256] = 0, 0x2000                 # (something else there now)
        self.assertEqual(reads.subsystem(256), 0x2000)
        del words[0x2000]                                     # (not even readable)
        where[256] = 0x3000
        self.assertEqual(reads.subsystem(256), 0x3000)

    def test_what_comes_and_goes_is_looked_up_every_time(self):
        reads, looked, _, where, _ = self.reads()
        self.assertEqual([reads.subsystem(53), reads.subsystem(53, True)], [0x3000, 0x3000])
        self.assertEqual([reads.subsystem(102), reads.subsystem(102)], [None, None])     # (no party: not kept)
        self.assertEqual(looked, [53, 53, 102, 102])

    def canvas(self):
        from imagine_overlay import theme as T
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        return T.ReusingCanvas(root)

    def draw(self, c, text="a", y=5, down=20, points=(0, 0, 9, 9)):
        c.delete("all")
        a = c.create_text(5, y, text=text, fill="#ffffff")
        b = c.create_line(list(points), fill="#ff0000")
        if down:
            c.move("all", 0, down)
        head = c.create_text(1, 1, text="head", fill="#ffffff")
        c.finish()
        return [c.coords(i) for i in (a, b, head)], c.itemcget(a, "text")

    def test_the_same_again_takes_no_call(self):
        c = self.canvas()
        first = self.draw(c)
        self.assertEqual(first, ([[5.0, 25.0], [0.0, 20.0, 9.0, 29.0], [1.0, 1.0]], "a"))
        with mock.patch.object(tk.Canvas, "itemconfigure", side_effect=AssertionError), \
                mock.patch.object(tk.Canvas, "coords", side_effect=AssertionError), \
                mock.patch.object(tk.Canvas, "move", side_effect=AssertionError):
            c.delete("all")
            c.create_text(5, 5, text="a", fill="#ffffff")
            c.create_line([0, 0, 9, 9], fill="#ff0000")
            c.move("all", 0, 20)
            c.create_text(1, 1, text="head", fill="#ffffff")
            c.finish()
        self.assertEqual(self.draw(c), first)

    def test_changes_show(self):
        c = self.canvas()
        self.draw(c)
        self.assertEqual(self.draw(c, "b", 7), ([[5.0, 27.0], [0.0, 20.0, 9.0, 29.0], [1.0, 1.0]], "b"))
        self.assertEqual(self.draw(c, "b", 7, down=0), ([[5.0, 7.0], [0.0, 0.0, 9.0, 9.0], [1.0, 1.0]], "b"))
        self.assertEqual(self.draw(c, "b", 7, down=30, points=(1, 1, 2, 2))[0],
                         [[5.0, 37.0], [1.0, 31.0, 2.0, 32.0], [1.0, 1.0]])

    def test_an_item_changed_from_outside_is_drawn_anew(self):
        c = self.canvas()
        first = self.draw(c)
        for change in (lambda: c.itemconfigure(c.find_all()[0], text="other"), lambda: c.move("all", 3, 3),
                       lambda: c.coords(c.find_all()[1], 5, 5, 6, 6), lambda: c.itemconfigure("all", fill="#00ff00")):
            change()
            self.assertEqual(self.draw(c), first)
            self.assertEqual(c.itemcget(c.find_all()[1], "fill"), "#ff0000")

    def test_hidden_ones_come_back(self):
        c = self.canvas()
        first = self.draw(c)
        c.delete("all")
        c.finish()
        self.assertEqual({c.itemcget(i, "state") for i in c.find_all()}, {"hidden"})
        self.assertEqual(self.draw(c), first)
        self.assertEqual({c.itemcget(i, "state") for i in c.find_all()}, {"normal"})


class TextsThatFit(unittest.TestCase):
    """A text that gets less room than it needs wraps; a row of buttons goes on below."""

    LONG = "Show a warning banner when you enter a dungeon without enough supplies"

    def setUp(self):
        from imagine_overlay import theme as T
        self.T, self.root = T, tk.Tk()
        self.addCleanup(self.root.destroy)
        T.setup(self.root)
        self.root.geometry("900x300")
        self.box = tk.Frame(self.root)
        self.box.pack(fill="x")

    def settle(self, width):
        self.root.geometry(f"{width}x300")
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)

    def test_long_texts_wrap_and_go_back(self):
        texts = [ttk.Checkbutton(self.box, text=self.LONG, style="Card.TCheckbutton"), self.T.label(self.box, self.LONG),
                 ttk.Button(self.box, text=self.LONG, style="Small.TButton")]
        for w in texts:
            w.pack(anchor="w")
        self.settle(900)
        one_line = [w.winfo_height() for w in texts]
        for width in (260, 200, 300):
            self.settle(width)
            for w, h in zip(texts, one_line):
                self.assertLessEqual(w.winfo_reqwidth(), w.winfo_width() + 2, (width, w.winfo_class()))
                self.assertGreater(w.winfo_height(), h)
                self.assertGreaterEqual(w.winfo_height(), w.winfo_reqheight())
        self.settle(900)
        self.assertEqual([w.winfo_height() for w in texts], one_line)

    def test_a_row_goes_on_below(self):
        made = [ttk.Button(self.box, text=t) for t in ("Load Saved Gear Set", "Show My Current Gear", "Delete")]
        self.T.flow(self.box, made)
        self.settle(900)
        self.assertEqual(len({w.winfo_rooty() for w in made}), 1)
        self.settle(230)
        self.assertGreater(len({w.winfo_rooty() for w in made}), 1)
        self.assertTrue(all(w.winfo_width() >= w.winfo_reqwidth() for w in made))
        self.settle(900)
        self.assertEqual(len({w.winfo_rooty() for w in made}), 1)


class StoreTimes(unittest.TestCase):
    def test_the_slowest_part_first(self):
        t = TS.Times()
        t.began = time.monotonic() - 10
        for part, seconds in (("bag read", 1.0), ("double click", 6.0), ("cast ends", 0.001)):
            t.add(part, seconds)
        line = t.line(4)
        self.assertTrue(line.startswith("4 stacks in 10.0 s, 2.50 s each: double click 1.50, bag read 0.25"), line)
        self.assertNotIn("cast ends", line)


if __name__ == "__main__":
    unittest.main()
