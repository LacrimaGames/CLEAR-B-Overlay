"""Edge cases: odd input, damaged files and the boundaries of the app's arithmetic. Run from
the project folder:

    py -3.14 -m unittest discover -s tests -v

None of these need the game running, and none write outside a temporary folder.
"""
import json
import os
import struct
import sys
import tempfile
import time
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import gear as GR, updater                     # noqa: E402
from imagine_overlay.buffs import status as B                       # noqa: E402


def app_module():
    """The app module, or None without IMAGINATION's bundle (it loads it)."""
    try:
        from imagine_overlay import app
        return app
    except Exception:
        return None


A = app_module()


class TempDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path


# ---------------------------------------------------------------- settings.json

@unittest.skipIf(A is None, "IMAGINATION's bundle isn't installed")
class DamagedSettings(TempDir):
    def load(self, saved):
        path = self.write("settings.json", json.dumps(saved))
        real, A.SETTINGS_PATH = A.SETTINGS_PATH, path
        try:
            return A.load_settings()
        finally:
            A.SETTINGS_PATH = real

    def test_odd_values_in_lists_dont_crash_loading(self):
        # a hand-edited settings.json: lists and dicts where names or numbers belong
        s = self.load({"characters": {"Hero": {"classes": [["x"], {"a": 1}, "enhancement"],
                                               "classes_demon": [None, 3.5],
                                               "buff_watch_you": [[1], {"x": 2}, 7006, True, -4],
                                               "buff_place": {"7006": ["bar"], "12": "bar", "x": "list"}}}})
        c = s["characters"]["Hero"]
        self.assertEqual(c["classes"], ["enhancement"])
        self.assertEqual(c["classes_demon"], [])
        self.assertEqual(c["buff_watch_you"], [7006])                  # no lists, dicts, bools or negatives
        self.assertEqual(c["buff_place"], {"12": "bar"})

    def test_durability_warnings_stay_in_range(self):
        s = self.load({"characters": {"Hero": {"gear_warn_small": 500, "gear_warn_medium": 100000,
                                               "gear_warn_upper": 8, "gear_warn_high": 0}}})
        c = s["characters"]["Hero"]
        self.assertEqual(c["gear_warn_small"], 15)       # at most the range's maximum
        self.assertEqual(c["gear_warn_medium"], 200)     # a durability: at most the highest maximum
        self.assertEqual(c["gear_warn_upper"], 8)
        self.assertEqual(c["gear_warn_high"], A.CHARACTER_DEFAULTS["gear_warn_high"])   # 0: ignored

    def test_the_old_share_for_small_maximums_becomes_a_durability(self):
        # before 1.6.6: "gear_warn_low", a share (%) of a maximum up to 15
        s = self.load({"new_character": {"gear_warn_low": 40},
                       "characters": {"Old": {"gear_warn_low": 40}, "All": {"gear_warn_low": 100},
                                      "Tiny": {"gear_warn_low": 1}, "Twenty": {"gear_warn_low": 20},
                                      "New": {"gear_warn_low": 40, "gear_warn_small": 3}, "Fresh": {}}})
        c = s["characters"]
        self.assertEqual([c[n]["gear_warn_small"] for n in ("Old", "All", "Tiny", "Twenty", "New", "Fresh")],
                         [6, 15, 1, 3, 3, 6])          # 40 % of 15 is 6; a new value set already is kept
        self.assertEqual(s["new_character"]["gear_warn_small"], 6)
        self.assertTrue(all("gear_warn_low" not in v for v in c.values()))    # the old one is gone

    def test_wrong_shapes_give_defaults(self):
        for saved in ([], "text", 5, None, {"characters": []}, {"characters": {"Hero": "x"}},
                      {"new_character": [1, 2]}):
            s = self.load(saved)
            self.assertIsInstance(s["characters"], dict)
            for c in s["characters"].values():
                self.assertEqual(set(c), set(A.CHARACTER_DEFAULTS))

    def test_positions_must_be_two_whole_numbers(self):
        s = self.load({"characters": {"Hero": {"buff_position": [1.5, 2], "bar_position": [1, 2, 3],
                                               "teleport_position": [True, 4], "gear_position": [-30, 40]}}})
        c = s["characters"]["Hero"]
        self.assertEqual((c["buff_position"], c["bar_position"], c["teleport_position"], c["gear_position"]),
                         ([], [], [], [-30, 40]))


@unittest.skipIf(A is None, "IMAGINATION's bundle isn't installed")
class TypedNumbers(unittest.TestCase):
    def test_what_people_type(self):
        n = A.number
        self.assertEqual(n("500,000", 1), 500_000)
        self.assertEqual(n("500k", 1), 500_000)
        self.assertEqual(n("1.5m", 1), 1_500_000)
        self.assertEqual(n(" 2 000 ", 1), 2000)
        self.assertEqual(n("1'000", 1), 1000)
        for bad in ("", "k", "m", "abc", "-5", "0", "nan", "inf", "1e400", "1e13", "0.0001"):
            self.assertEqual(n(bad, 7), 7, bad)

    def test_without_units_k_is_not_a_thousand(self):
        self.assertEqual(A.number("5k", 9, units=False), 9)
        self.assertEqual(A.number("12", 9, units=False), 12)



# ---------------------------------------------------------------- updates

class UpdateSafety(TempDir):
    def zip_with(self, names):
        path = os.path.join(self.tmp, "u.zip")
        with zipfile.ZipFile(path, "w") as z:
            for n in names:
                z.writestr(n, "x")
        return path

    def test_versions(self):
        k = updater.version_key
        self.assertLess(k("1.9.0"), k("1.10.0"))
        self.assertLess(k("1.6.2-rc.1"), k("1.6.2"))
        self.assertLess(k("1.6.2-alpha"), k("1.6.2-beta"))
        self.assertLess(k("1.6.2-rc.2"), k("1.6.2-rc.10"))
        self.assertEqual(k("v1.2.3"), k("1.2.3"))
        for bad in ("", "1.2", "1.2.3.4", "v", "latest", "1.2.x"):
            self.assertIsNone(k(bad), bad)

    def test_a_path_on_another_drive_is_refused(self):
        with self.assertRaises(updater.UpdateError):
            updater._extract(self.zip_with(["ok.txt", "Z:/evil.txt"]), os.path.join(self.tmp, "out"))

    def test_a_path_leaving_the_folder_is_refused(self):
        with self.assertRaises(updater.UpdateError):
            updater._extract(self.zip_with(["../evil.txt"]), os.path.join(self.tmp, "out"))

    def test_only_github(self):
        for url in ("http://github.com/x", "https://evil.com/x", "https://github.com.evil.com/x",
                    "file:///C:/x", "https://api.github.com@evil.com/x"):
            with self.assertRaises(updater.UpdateError, msg=url):
                updater._check_url(url)
        updater._check_url("https://api.github.com/repos/x")

    def test_release_pages_only(self):
        self.assertEqual(updater.safe_page("javascript:alert(1)"), updater.RELEASES_PAGE)
        self.assertEqual(updater.safe_page(None), updater.RELEASES_PAGE)
        self.assertEqual(updater.safe_page(f"https://github.com/{updater.REPO}/releases/tag/v1.0.0"),
                         f"https://github.com/{updater.REPO}/releases/tag/v1.0.0")


# ---------------------------------------------------------------- gear durability

class Durability(unittest.TestCase):
    S = {"gear_warn_small": 6, "gear_warn_medium": 8, "gear_warn_upper": 8, "gear_warn_high": 8}

    def test_bracket_edges(self):
        w = lambda most: GR.warn_at(most, self.S)
        self.assertEqual([w(1), w(10), w(15), w(16), w(25), w(26), w(39), w(40), w(200)],
                         [6, 6, 6, 8, 8, 8, 8, 8, 8])           # a durability in every range

    def test_its_switch_is_only_on_the_repair_tab(self):
        from imagine_overlay.buffs import overlay as OV
        self.assertNotIn("gear_enabled", [k for k, _ in OV.SWITCHES["gear"]])   # hidden, its ⚙ is gone too

    def test_records_that_arent_durability(self):
        rec = lambda cur, most: bytes(30) + struct.pack("<HH", cur, most)
        self.assertIsNone(GR.parse(rec(0, 0)))                # no durability
        self.assertIsNone(GR.parse(rec(5000, 201)))           # beyond any maximum
        self.assertIsNone(GR.parse(rec(31000, 30)))           # more than its maximum
        self.assertEqual(GR.parse(rec(30000, 30)), (30.0, 30))
        self.assertEqual(GR.parse(rec(0, 30)), (0.0, 30))     # broken: still listed
        # the byte after the maximum is something else, and not always 0 (it made 30 read as 542)
        self.assertEqual(GR.parse(bytes(30) + struct.pack("<HBB", 25993, 30, 2)), (25.993, 30))
        self.assertIsNone(GR.parse(bytes(30) + struct.pack("<HBB", 0, 0, 2)))

    def test_a_broken_piece_warns_first(self):
        gear = [GR.Gear(1, 1, "A", 0.0, 30), GR.Gear(2, 2, "B", 2.0, 15), GR.Gear(3, 3, "C", 30.0, 30)]
        self.assertEqual([g.name for g in GR.low(gear, self.S)], ["A", "B"])
        self.assertEqual(GR.overall([]), None)
        self.assertEqual(GR.Gear(1, 1, "A", 21.998, 30).shown, 21)

    def test_names_at_the_end_of_memory(self):
        data = bytes(16) + struct.pack("<I", 7) + b"Ring"          # cut off: no second field
        self.assertEqual(GR.find_names(data, [7]), {})
        self.assertEqual(GR.find_names(b"", [7]), {})
        self.assertEqual(GR.find_names(struct.pack("<I", 7) + b"Ring", [7]), {})   # no zeros before

    def test_names_file_damaged(self):
        d = tempfile.mkdtemp()
        try:
            path = os.path.join(d, "gear_names.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"12": "Ring", "x": "Bad", "13": 5}')
            names = GR.Names(path)
            self.assertEqual(names.names, {})                    # "x" isn't a number: start again
            with open(path, "w", encoding="utf-8") as f:
                f.write('{"12": "Ring", "13": 5}')
            self.assertEqual(GR.Names(path).names, {12: "Ring"})
        finally:
            import shutil
            shutil.rmtree(d)


class FakeMemory:
    """A client's memory: {address: bytes}."""

    def __init__(self, blocks):
        self.blocks = blocks

    def read(self, address, size):
        for base, data in self.blocks.items():
            if base <= address and address + size <= base + len(data):
                return data[address - base:address - base + size]
        raise OSError(f"unreadable: {address:#x}")


class FakeReads:
    """The bundle's inventory reader: reads each listed record's 20 bytes from +8."""

    def __init__(self, mem, records, noted):
        self.mem, self.records, self.noted, self.fail = mem, records, noted, False

    def inventory(self):
        if self.fail:
            raise OSError("loading")
        out = {}
        for address in self.records:
            self.noted.append(address)          # what _noting() would note
            slot, _, _, item = struct.unpack("<IIII", self.mem.read(address, 16))
            out[slot] = (item, 1)
        return out


def record(slot, item, cur, most):
    return struct.pack("<IIII", slot, 0, slot, item) + bytes(14) + struct.pack("<HH", cur, most) + bytes(2)


class DurabilityTracker(unittest.TestCase):
    def tracker(self, blocks, records, names=None):
        import types
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        t = GR.Tracker(GR.Names(os.path.join(d, "names.json")))
        if names:
            t.names.names.update(names)
        mem = FakeMemory(blocks)
        t.noted = []
        t.reads = FakeReads(mem, records, t.noted)
        client = types.SimpleNamespace(pid=0, mem=mem)
        return t, client

    def test_pieces_with_and_without_durability(self):
        blocks = {0x1000: record(40, 7, 21998, 30) + record(41, 8, 0, 0) + record(42, 9, 5000, 15)}
        t, client = self.tracker(blocks, [0x1000, 0x1024, 0x1048], {7: "Top", 9: "Ring"})
        gear = t.read(client)
        self.assertEqual([(g.slot, g.name, g.shown, g.most) for g in gear], [(40, "Top", 21, 30), (42, "Ring", 5, 15)])
        self.assertFalse(t.scanning)                  # every name known: no search
        self.assertTrue(t.searched)

    def test_names_from_the_bundles_item_table_need_no_search(self):
        real = GR._KNOWN[:]
        GR._KNOWN[:] = [{"7": "Grid Top"}]
        try:
            t, client = self.tracker({0x1000: record(40, 7, 21998, 30)}, [0x1000])
            self.assertEqual([g.name for g in t.read(client)], ["Grid Top"])
            self.assertFalse(t.scanning)
            self.assertTrue(t.searched)
        finally:
            GR._KNOWN[:] = real

    def test_a_record_that_isnt_one_is_skipped(self):
        bad = struct.pack("<IIII", 40, 0, 39, 7) + bytes(14) + struct.pack("<HH", 20000, 30) + bytes(2)   # two slots differ
        t, client = self.tracker({0x1000: bad + record(41, 8, 9000, 10)}, [0x1000, 0x1024], {8: "Ring"})
        self.assertEqual([g.slot for g in t.read(client)], [41])

    def test_the_field_after_the_slot_need_not_be_0(self):
        # On some clients it holds something else (0x20, 0x94ec5): the piece still counts.
        odd = struct.pack("<IIII", 40, 0x94EC5, 40, 7) + bytes(14) + struct.pack("<HH", 20000, 30) + bytes(2)
        t, client = self.tracker({0x1000: odd}, [0x1000], {7: "Top"})
        self.assertEqual([(g.slot, g.shown, g.most) for g in t.read(client)], [(40, 20, 30)])

    def test_a_record_of_another_item_is_skipped(self):
        t, client = self.tracker({0x1000: record(40, 7, 21998, 30)}, [0x1000], {7: "Top"})
        real = t.reads.inventory
        t.reads.inventory = lambda: {40: (8, 1)} if real() else {}     # the inventory says item 8 is there
        self.assertEqual(t.read(client), [])

    def test_an_unreadable_record_is_skipped(self):
        t, client = self.tracker({0x1000: record(40, 7, 21998, 30)}, [0x1000], {7: "Top"})
        inventory = t.reads.inventory
        t.reads.inventory = lambda: (inventory(), t.noted.append(0x9000))[0]   # one it can't read
        self.assertEqual([g.slot for g in t.read(client)], [40])

    def test_while_the_client_loads(self):
        t, client = self.tracker({0x1000: record(40, 7, 21998, 30)}, [0x1000], {7: "Top"})
        t.reads.fail = True
        self.assertEqual(t.read(client), [])
        t.reads.fail = False
        self.assertEqual(len(t.read(client)), 1)

    def test_records_are_not_noted_twice_across_reads(self):
        t, client = self.tracker({0x1000: record(40, 7, 21998, 30)}, [0x1000], {7: "Top"})
        for _ in range(3):
            self.assertEqual(len(t.read(client)), 1)

    def test_an_unknown_name_is_looked_for_once(self):
        t, client = self.tracker({0x1000: record(40, 7, 21998, 30)}, [0x1000])
        started = []
        t._scan = lambda pid, items: started.append(items)      # instead of searching memory
        real = GR.threading.Thread

        class Now:
            def __init__(self, target, args, **kw):
                self.target, self.args = target, args

            def start(self):
                self.target(*self.args)

        GR.threading.Thread = Now
        try:
            [g] = t.read(client)
            self.assertEqual(g.name, "Item 7")
            self.assertEqual(started, [[7]])
            t.read(client)                                      # still scanning: no second search
            self.assertEqual(started, [[7]])
        finally:
            GR.threading.Thread = real


# ---------------------------------------------------------------- saving files

class SavingFiles(TempDir):
    def test_many_threads_saving_one_file(self):
        import threading
        from imagine_overlay.storage import atomic_write
        path = os.path.join(self.tmp, "sub", "f.json")
        errors = []

        def save(n):
            for i in range(30):
                try:
                    atomic_write(path, json.dumps({"n": n, "i": i, "pad": "x" * 5000}))
                except Exception as e:
                    errors.append(e)

        threads = [threading.Thread(target=save, args=(n,)) for n in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        with open(path, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["pad"]), 5000)          # whole, from one save
        self.assertEqual([n for n in os.listdir(os.path.dirname(path)) if n.endswith(".tmp")], [])


# ---------------------------------------------------------------- buff timers

class BuffTimers(TempDir):
    def test_time_text(self):
        t = B.time_text
        self.assertEqual([t(0), t(48), t(2003), t(41640), t(273600), t(-5), t(59.9)],
                         ["0:00", "0:48", "33:23", "11h 34m", "3d 4h", "0:00", "0:59"])

    def test_damaged_durations_file(self):
        path = self.write("durations.json", '{"7006": 1800, "x": 5, "12": -1, "13": Infinity, "14": NaN, '
                                            '"15": "60", "16": true, "17": 30.5}')
        real, B.DURATIONS_PATH = B.DURATIONS_PATH, path
        try:
            self.assertEqual(B.Durations().learned, {7006: 1800.0, 17: 30.5})
        finally:
            B.DURATIONS_PATH = real

    def test_durations_file_not_a_dict(self):
        path = self.write("durations.json", "[1, 2]")
        real, B.DURATIONS_PATH = B.DURATIONS_PATH, path
        try:
            self.assertEqual(B.Durations().learned, {})
        finally:
            B.DURATIONS_PATH = real

    def test_a_row_past_its_time(self):
        r = B.Row(1, "x", -3.0, 60.0, "critical")
        self.assertEqual(r.fraction, 0.0)
        self.assertIsNone(B.Row(1, "x", 10.0, 0.0, "ok").fraction)        # no full duration yet

    def test_a_loading_screen_doesnt_end_every_buff(self):
        class D:
            def observe(self, *a):
                pass

            def full(self, sid):
                return 60.0

        t = B.Tracker(D())
        rows, _ = t.update({7006: 1}, {7006: 50.0}, [7006], {}, 300, 60)
        self.assertEqual(rows[0].state, "critical")
        for _ in range(B.EMPTY_READS_TO_BELIEVE - 1):
            rows, alerts = t.update({}, {}, [7006], {}, 300, 60)        # nothing at all: a loading screen?
            self.assertEqual((rows[0].state, alerts), ("critical", []))
        rows, alerts = t.update({}, {}, [7006], {}, 300, 60)
        self.assertEqual(rows[0].state, "missing")
        self.assertEqual([a for a, _ in alerts], ["ended"])


# ---------------------------------------------------------------- two monitors

@unittest.skipIf(A is None, "IMAGINATION's bundle isn't installed")
class OverlaysOnEveryClient(unittest.TestCase):
    def shown(self, setting, front, on_screen, any_front, covered=0.0):
        import types
        from imagine_overlay.buffs import overlay as OV
        app = types.SimpleNamespace(settings={"overlays_all_clients": setting}, game_in_front=lambda: any_front)
        me = types.SimpleNamespace(client=types.SimpleNamespace(hwnd=5), app=app)
        real = OV.in_front, OV.on_screen, OV.covered
        OV.in_front, OV.on_screen, OV.covered = (lambda h: front), (lambda h: on_screen), (lambda h, pid: covered)
        try:
            return OV.BuffOverlay.game_shown(me)
        finally:
            OV.in_front, OV.on_screen, OV.covered = real

    def test_how_much_of_a_game_is_covered(self):
        from imagine_overlay.winutil import covered_share
        game = (0, 0, 1000, 800)
        self.assertEqual(covered_share(game, []), 0.0)
        self.assertEqual(covered_share(game, [(-10, -10, 2000, 2000)]), 1.0)            # all of it
        self.assertAlmostEqual(covered_share(game, [(0, 0, 500, 800)]), 0.5)            # the left half
        self.assertEqual(covered_share(game, [(1000, 0, 1900, 800)]), 0.0)              # beside it
        self.assertEqual(covered_share(game, [(0, -1080, 1920, 0)]), 0.0)               # the other monitor
        self.assertAlmostEqual(covered_share(game, [(0, 0, 500, 800), (250, 0, 1000, 400)]), 0.75)  # overlapping
        self.assertEqual(covered_share((0, 0, 0, 0), [(0, 0, 9, 9)]), 0.0)

    def test_off_only_the_game_in_front(self):
        self.assertTrue(self.shown(False, True, True, True))
        self.assertFalse(self.shown(False, False, True, True))      # the other client is in front

    def test_on_every_client_while_one_is_in_front(self):
        self.assertTrue(self.shown(True, False, True, True, covered=0.1))
        self.assertFalse(self.shown(True, False, True, True, covered=0.9))     # Discord on top of it
        self.assertFalse(self.shown(True, False, False, True))      # this one is minimized
        self.assertFalse(self.shown(True, False, True, False))      # another program is in front

    def test_the_setting_is_off_for_everyone_at_first(self):
        self.assertIs(A.GLOBAL_DEFAULTS["overlays_all_clients"], False)


# ---------------------------------------------------------------- the status table

class StatusRecords(unittest.TestCase):
    def rec(self, sid, name):
        raw = name.encode() if isinstance(name, str) else name
        return struct.pack("<I", sid) + raw.ljust(36, bytes(1))[:36] + bytes(B.RECORD_SIZE - 40)

    def test_a_name_filling_its_whole_field_isnt_a_record(self):
        self.assertFalse(B.looks_like_records(self.rec(1, "x" * 36) + self.rec(2, "a") + self.rec(3, "b"), 3))

    def test_records_read(self):
        self.assertTrue(B.looks_like_records(self.rec(1, "Stone") + self.rec(2, "Sleep") + self.rec(9, "Bind"), 3))
        self.assertFalse(B.looks_like_records(self.rec(1, "Stone") + self.rec(1, "Stone") + self.rec(2, "Bind"), 3))


if __name__ == "__main__":
    unittest.main()


class DraggingAnOverlay(unittest.TestCase):
    """An overlay goes where it is dragged at once, and is saved where it was dropped."""

    def test_moved_at_once_and_saved_where_dropped(self):
        import types
        from imagine_overlay.overlays import floating as FL

        class Win:              # a window that, like Windows, reports a move only later
            def __init__(self):
                self.at, self.set = (100, 100), []

            def geometry(self, g):
                self.set.append(g)

            def winfo_x(self):
                return self.at[0]

            def winfo_y(self):
                return self.at[1]

            def winfo_width(self):
                return 300

            def winfo_height(self):
                return 24

        saved = []
        f = types.SimpleNamespace(top=Win(), drag=None, dragged_to=None, anchor=(0.5, 0.0),
                                  position_key="gear_position",
                                  overlay=types.SimpleNamespace(unlocked=True, client=types.SimpleNamespace(hwnd=0)))
        settings = {}
        f.settings = lambda: settings
        f.app = types.SimpleNamespace(save_settings=lambda: saved.append(1))
        f.put = FL.Floating.put
        moved = []
        real_move = FL.move_window
        FL.move_window = lambda window, x, y, on_top=True: moved.append((window, x, y, on_top))
        self.addCleanup(setattr, FL, "move_window", real_move)
        e = types.SimpleNamespace
        FL.Floating._drag_start(f, e(x_root=110, y_root=105))
        FL.Floating._drag_move(f, e(x_root=160, y_root=125))
        self.assertEqual(moved, [(f.top, 150, 120, False)])     # moved now, not when Tk is idle
        real = FL.client_origin_and_size
        FL.client_origin_and_size = lambda hwnd: (0, 0, 1000, 800)
        try:
            FL.Floating._drag_end(f, e(x_root=160, y_root=125))
        finally:
            FL.client_origin_and_size = real
        self.assertEqual(settings["gear_position"], [150 + 150 - 500, 120])   # where it was dropped
        self.assertEqual(saved, [1])


class ButtonsInsideTheOverlay(unittest.TestCase):
    """The ⚙ and ▾ are drawn in the overlay's own window, which lets the mouse through to the
    game except while the cursor is on one of them (or while unlocked)."""

    def part(self, unlocked=False):
        import types
        from imagine_overlay.overlays import buttons as BT

        class Top:
            def winfo_rootx(self):
                return 500

            def winfo_rooty(self):
                return 300

            def winfo_width(self):
                return 300

            def winfo_height(self):
                return 24

            def winfo_viewable(self):
                return True

            def after(self, ms, fn):
                calls.append(("give back", fn))

        calls, styles = [], []
        owner = types.SimpleNamespace(unlocked=unlocked, panel_is=lambda kind: False,
                                      take_focus=lambda w: calls.append("take"), give_back_focus=lambda: None)

        class Part(BT.HasButtons):
            def owner(self):
                return owner

            def redraw(self):
                calls.append("redraw")

            def pressed(self, name):
                calls.append(("pressed", name))

        p = Part()
        p.init_buttons()
        p.top, p.visible, p.drag = Top(), True, None
        p.zones = {"gear": (279, 3, 297, 21), "arrow": (2, 3, 20, 21)}
        real = BT.overlay_style
        BT.overlay_style = lambda top, click_through=False: styles.append(click_through)
        self.addCleanup(setattr, BT, "overlay_style", real)
        return p, calls, styles, owner

    def test_the_mouse_goes_through_except_on_a_button(self):
        p, calls, styles, _ = self.part()
        p.mouse_style()
        self.assertEqual(styles, [True])                   # locked, off the buttons: through to the game
        p.pointer_at(500 + 285, 300 + 10)                  # onto the ⚙
        self.assertEqual((p.hover, styles[-1]), ("gear", False))
        self.assertIn("take", calls)                       # the game doesn't see the click
        p.pointer_at(500 + 150, 300 + 10)                  # off it, still on the overlay
        self.assertEqual((p.hover, styles[-1]), (None, True))
        self.assertTrue(any(c[0] == "give back" for c in calls if isinstance(c, tuple)))

    def test_unlocked_it_takes_clicks_everywhere(self):
        p, calls, styles, _ = self.part(unlocked=True)
        p.mouse_style()
        self.assertEqual(styles, [False])

    def test_a_click_on_a_button_presses_it_and_starts_no_drag(self):
        import types
        p, calls, styles, _ = self.part(unlocked=True)
        self.assertTrue(p.press(types.SimpleNamespace(x=5, y=10)))
        self.assertIn(("pressed", "arrow"), calls)
        self.assertFalse(p.press(types.SimpleNamespace(x=150, y=10)))     # elsewhere: a drag may start

    def test_the_hover_redraws_only_on_a_change(self):
        p, calls, styles, _ = self.part()
        p.pointer_at(785, 310)
        p.pointer_at(786, 311)
        self.assertEqual(calls.count("redraw"), 1)

    def test_a_hidden_overlay_has_no_buttons(self):
        p, calls, styles, _ = self.part()
        p.visible = False
        self.assertIsNone(p.zone_at(785, 310))

    def test_its_quick_panel_is_placed_by_the_button(self):
        p, *_ = self.part()
        spot = p.spot("arrow")
        self.assertEqual((spot.winfo_rootx(), spot.winfo_rooty()), (502, 303))


class DeletingACharacter(unittest.TestCase):
    """The ✕ (or right click) by a character on the left forgets it, after asking."""

    def app(self, answer=True, logged_in=False):
        import types
        from imagine_overlay import app as A, portrait as PT
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        real_folder, real_box = PT.FOLDER, A.messagebox
        PT.FOLDER = d
        asked = []
        A.messagebox = types.SimpleNamespace(askyesno=lambda *a, **k: asked.append(a) or answer,
                                             showinfo=lambda *a, **k: asked.append(("info",) + a))
        self.addCleanup(setattr, PT, "FOLDER", real_folder)
        self.addCleanup(setattr, A, "messagebox", real_box)
        app = types.SimpleNamespace(
            settings={"characters": {"Hero": {"level": 90}, "Other": {"level": 50}}}, current="Hero",
            root=None, saved=[], views=[], clients={})
        app.save_settings = lambda: app.saved.append(1)
        app._client_of = lambda name, locked_too=False: object() if logged_in else None
        app._refresh_view = lambda: app.views.append(app.current)
        app._layout = lambda: None
        with open(PT.path_of("Hero"), "wb") as f:
            f.write(b"png")
        return app, asked, PT

    def test_everything_about_it_is_forgotten(self):
        from imagine_overlay import app as A
        app, asked, PT = self.app()
        A.App._delete_character(app, "Hero")
        self.assertEqual(list(app.settings["characters"]), ["Other"])
        self.assertFalse(os.path.exists(PT.path_of("Hero")))
        self.assertIsNone(app.current)              # the list then picks another
        self.assertEqual(len(asked), 1)             # asked first

    def test_no_keeps_everything(self):
        from imagine_overlay import app as A
        app, asked, PT = self.app(answer=False)
        A.App._delete_character(app, "Hero")
        self.assertIn("Hero", app.settings["characters"])
        self.assertTrue(os.path.exists(PT.path_of("Hero")))
        self.assertEqual(app.saved, [])

    def test_not_while_logged_in(self):
        from imagine_overlay import app as A
        app, asked, PT = self.app(logged_in=True)
        A.App._delete_character(app, "Hero")
        self.assertIn("Hero", app.settings["characters"])
        self.assertEqual(asked[0][0], "info")       # told to log out first, not asked

    def test_one_without_a_picture(self):
        from imagine_overlay import app as A
        app, asked, PT = self.app()
        A.App._delete_character(app, "Other")
        self.assertEqual(list(app.settings["characters"]), ["Hero"])
        self.assertEqual(app.current, "Hero")       # the one shown stays

    def test_nothing_of_the_others_changes(self):
        import copy
        from imagine_overlay import app as A
        app, asked, PT = self.app()
        app.settings["characters"]["Other"] = {"level": 50, "buff_watch_you": [1, 2], "gear_position": [3, 4]}
        with open(PT.path_of("Other"), "wb") as f:
            f.write(b"other png")
        before = copy.deepcopy(app.settings["characters"]["Other"])
        A.App._delete_character(app, "Hero")
        self.assertEqual(app.settings["characters"], {"Other": before})
        with open(PT.path_of("Other"), "rb") as f:
            self.assertEqual(f.read(), b"other png")

    def test_a_picture_another_name_shares_is_kept(self):
        from imagine_overlay import app as A
        app, asked, PT = self.app()
        app.settings["characters"] = {"ミロ": {}, "テスト": {}}     # both "_.png"
        app.current = None
        with open(PT.path_of("ミロ"), "wb") as f:
            f.write(b"png")
        self.assertEqual(PT.path_of("ミロ"), PT.path_of("テスト"))
        A.App._delete_character(app, "ミロ")
        self.assertTrue(os.path.exists(PT.path_of("テスト")))
        A.App._delete_character(app, "テスト")     # the last one using it: gone
        self.assertFalse(os.path.exists(PT.path_of("テスト")))


class AnonymousDebugReports(unittest.TestCase):
    """A debug zip may end up public (a GitHub issue): no name may be in it, and it must still
    read as a whole (the same alias for the same name everywhere)."""

    def anon(self, own=("Hero", "Hero★Mixer", "ミロ"), others=("Friend",)):
        from imagine_overlay import debug
        return debug.Anonymizer(own, others)

    def test_names_become_the_same_alias_everywhere(self):
        a = self.anon()
        log = "INFO    buffs.overlay: Hero: Fleetfoot Aura ended\nINFO overlay.app: Hero★Mixer: status table found"
        report = "  pid 5, character 'Hero'\n   member 'Friend' HP 10/10\n   member 'ミロ' HP 1/1"
        out = a(log) + "\n" + a(report)
        self.assertIn("Character 1: Fleetfoot Aura ended", out)
        self.assertIn("Character 2: status table found", out)        # the longer name whole, not "Character 1★Mixer"
        self.assertIn("character 'Character 1'", out)
        self.assertIn("member 'Party member 1'", out)
        self.assertIn("member 'Character 3'", out)                    # a Japanese name
        for name in ("Hero", "Mixer", "Friend", "ミロ"):
            self.assertNotIn(name, out)

    def test_names_in_json_and_in_any_case(self):
        a = self.anon()
        escaped = a(json.dumps({"characters": {"Hero★Mixer": {}, "Hero": {}}}))     # ★ written escaped
        self.assertEqual(set(json.loads(escaped)["characters"]), {"Character 1", "Character 2"})   # still valid JSON
        self.assertNotIn("hero", a("HERO hero Hero").lower())

    def test_a_name_an_alias_contains_doesnt_break_the_aliases(self):
        from imagine_overlay import debug
        a = debug.Anonymizer(["Char", "Party"])
        self.assertEqual(a("Char met Party"), "Character 1 met Character 2")

    def test_entity_numbers_and_macca_amounts(self):
        a = self.anon()
        out = a("user entity 123456, partner entity 777\nentity 123456: cannot read\n"
                "slot 4: repaired for 12,500 macca")
        self.assertEqual(out, "user entity E1, partner entity E2\nentity E1: cannot read\n"
                              "slot 4: repaired for <amount> macca")

    def test_debugging_details_stay(self):
        a = self.anon()
        line = "2026-11-28 10:52:54,818 INFO    overlay.app: status table found: 1779 statuses (31 s); 7020 Fleetfoot Aura"
        self.assertEqual(a(line), line)

    def data_dir(self, settings, logs):
        from imagine_overlay import debug
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        real = debug.DATA_DIR
        debug.DATA_DIR = d
        self.addCleanup(setattr, debug, "DATA_DIR", real)
        with open(os.path.join(d, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False)
        for name, text in logs.items():
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)
        return d

    def test_the_whole_zip_holds_no_name(self):
        from imagine_overlay import debug
        settings = {"characters": {"Hero": {"level": 90}, "テスト": {"level": 1}}, "max_macca": 5}
        logs = {"overlay.log": "2026-11-28 10:00:00,000 INFO    buffs.overlay: Hero: Doping ended\n",
                "overlay.log.1": "2026-11-27 09:00:00,000 INFO    overlay.app: Deleted: status table read now\n"
                                 "2026-11-27 09:00:01,000 INFO    repair: slot 3: repaired for 9,000 macca\n"}
        d = self.data_dir(settings, logs)
        path, about = debug.make_report(folder=d, description="Hero's buffs vanish when Deleted joins",
                                        character="Hero")
        self.assertEqual(about["character"], "Character 1")
        self.assertEqual(about["description"], "Character 1's buffs vanish when Character 3 joins")
        with zipfile.ZipFile(path) as z:
            texts = {n: z.read(n).decode("utf-8") for n in z.namelist()}
        self.assertEqual(set(texts), {"report.txt", "problem.txt", "overlay.log", "overlay.log.1", "settings.json"})
        everything = "\n".join(texts.values())
        for name in ("Hero", "テスト", "Deleted", "9,000"):     # a deleted character only in the logs too
            self.assertNotIn(name, everything)
        self.assertIn("Character 1: Doping ended", texts["overlay.log"])
        self.assertEqual(set(json.loads(texts["settings.json"])["characters"]), {"Character 1", "Character 2"})
        url = debug.issue_url(about, path)
        self.assertTrue(url.startswith("https://github.com/LacrimaGames/CLEAR-B-Overlay/issues/new?title="))
        self.assertNotIn("Hero", __import__("urllib.parse").parse.unquote(url))
        self.assertIn(os.path.basename(path), __import__("urllib.parse").parse.unquote(url))

    def test_a_name_left_saves_nothing(self):
        from imagine_overlay import debug
        d = self.data_dir({"characters": {"Hero": {}}}, {})
        real = debug.Anonymizer.__call__
        debug.Anonymizer.__call__ = lambda self, text: (self.leftover.add("Hero"), text)[1]   # as if one got through
        self.addCleanup(setattr, debug.Anonymizer, "__call__", real)
        with self.assertRaises(debug.NameLeft):
            debug.make_report(folder=d, description="x", character="Hero")
        self.assertEqual([f for f in os.listdir(d) if f.endswith(".zip")], [])

    def test_a_long_description_is_cut_in_the_link(self):
        from imagine_overlay import debug
        url = debug.issue_url({"character": "Character 1", "description": "word " * 2000}, "x.zip")
        self.assertLess(len(url), 8000)                 # browsers and GitHub take links this long


# ---------------------------------------------------------------- switch skills

class FakeTreeMemory:
    """Memory with a skill tree laid out like the client's (switches.py), and its twin."""

    def __init__(self):
        self.blocks = {}

    def put(self, at, data):
        self.blocks[at] = bytes(data)

    def read(self, at, size):
        """What the blocks hold there, zeros between them (as in a heap); an error where none is."""
        out, touched = bytearray(size), False
        for base, data in self.blocks.items():
            lo, hi = max(at, base), min(at + size, base + len(data))
            if lo < hi:
                out[lo - at:hi - at] = data[lo - base:hi - base]
                touched = True
        if not touched:
            raise OSError(f"cannot read {size} bytes at {at:#x}")
        return bytes(out)

    def close(self):
        pass


def msvc_string(mem, text, at_long):
    raw = text.encode("cp932")
    if len(raw) < 16:
        return raw.ljust(16, b"\0") + struct.pack("<II", len(raw), 15)
    mem.put(at_long, raw)
    return struct.pack("<I", at_long) + bytes(12) + struct.pack("<II", len(raw), len(raw) + 16)


def skill_tree(mem, head, skills, base, flag_value=None):
    """A tree of `skills` [(number, name, about, icon, on)]: entries linked in a chain of right
    children (a valid, if lopsided, tree), each with its data."""
    from imagine_overlay import switches as SW
    entries = [base + i * 0x40 for i in range(len(skills))]
    for i, (number, name, about, icon, on) in enumerate(skills):
        at = entries[i]
        data_at = 0x900000 + number * 0x100
        data = struct.pack("<II", number, 0) + msvc_string(mem, name, data_at + 0x80)
        data += bytes(SW.ABOUT_AT - len(data)) + msvc_string(mem, about, 0xA00000 + number * 0x400)
        data += bytes(SW.ICON_AT - len(data)) + struct.pack("<H", icon)
        mem.put(data_at, data)
        parent = entries[i - 1] if i else head
        right = entries[i + 1] if i + 1 < len(entries) else head
        flags = bytes([1, 1 if on else 0]) if flag_value is None else bytes([flag_value, 0])
        mem.put(at, struct.pack("<8I", head, parent, right, number, number, 0, data_at, 0) + flags + b"\0\0")
    mem.put(head, struct.pack("<3I", entries[0], entries[0], entries[-1]))   # left, root, right
    # the smallest entry's left is the end marker (as in the client): entries[0]'s left is head already


class SwitchSkills(unittest.TestCase):
    SKILLS = [(5001, "Agi", "Fire.", 10002, False),
              (5401, "Basic Attack", "Attack.", 1, False),
              (5485, "Radiant Hands", "A switch skill that grants \nSuper Armor.\n\n[Plus Effect]\nmore", 16273, True),
              (5538, "Lord of Armor", "A switch skill that reduces damage inflicted.", 15951, True),
              (6000, "A very long skill name here", "x", 1, False)]

    def setUp(self):
        from imagine_overlay import switches as SW
        real = SW.MIN_SKILLS
        SW.MIN_SKILLS = 1                                  # (these trees are small; the client's has 3,000-odd)
        self.addCleanup(setattr, SW, "MIN_SKILLS", real)

    def memory(self):
        mem = FakeTreeMemory()
        skill_tree(mem, 0x100000, self.SKILLS, 0x200000)
        skill_tree(mem, 0x300000, self.SKILLS, 0x400000, flag_value=232)      # the twin: other bytes
        return mem

    def regions(self, mem):
        """_regions() over the fake memory: the twin's entries come first, as they may."""
        def regions(pid):
            for base in sorted(mem.blocks, key=lambda b: b != 0x400000):
                yield None, len(mem.blocks[base]), base, mem.blocks[base]
        return regions

    def test_the_right_tree_is_found_not_its_twin(self):
        from imagine_overlay import gear as GR, switches as SW
        mem = self.memory()
        real = GR._regions
        GR._regions = self.regions(mem)
        self.addCleanup(setattr, GR, "_regions", real)
        found = SW.find_tree(0, mem)
        self.assertEqual(found, (0x100000, 5))

    def test_found_without_agi_or_lord_of_armor(self):
        """Reported (1.17.1): a Sharpshooter's skill list was never found: the search looked for
        Agi and Lord of Armor, which that character never learned. Every character has the
        basic actions."""
        from imagine_overlay import gear as GR, switches as SW
        mem = FakeTreeMemory()
        gunner = [(5401, "Basic Attack", "", 1, False), (5410, "Range Shot", "", 2, False),
                  (5416, "Basic Guard", "", 3, False), (5504, "Basic Dodge", "", 4, False)]
        skill_tree(mem, 0x100000, gunner, 0x200000)
        real = GR._regions
        GR._regions = self.regions(mem)
        self.addCleanup(setattr, GR, "_regions", real)
        self.assertEqual(SW.find_tree(0, mem), (0x100000, 4))
        mem = FakeTreeMemory()
        skill_tree(mem, 0x100000, [(5001, "Agi", "", 1, False), (5538, "Lord of Armor", "", 2, False)], 0x200000)
        GR._regions = self.regions(mem)
        self.assertIsNone(SW.find_tree(0, mem))                    # (no basic action: not this tree)

    def reader(self):
        from imagine_overlay import switches as SW
        mem = self.memory()
        s = SW.Switches(0, mem)
        s.head, s.count = 0x100000, 5
        s._walk()
        return s, mem

    def test_the_switches_that_are_on(self):
        s, mem = self.reader()
        self.assertEqual(sorted(s.on()), [5485, 5538])

    def test_name_short_description_and_icon(self):
        s, mem = self.reader()
        self.assertEqual(s.skill(5485), ("Radiant Hands", "A switch skill that grants Super Armor.", 16273))
        self.assertEqual(s.skill(6000)[0], "A very long skill name here")        # a name longer than 15
        self.assertEqual(s.skill(9999), ("Skill 9999", "", 0))                   # not in the tree

    def test_a_moved_table_shows_nothing_and_is_looked_for_again(self):
        s, mem = self.reader()
        mem.put(0x100000, struct.pack("<3I", 0, 0, 0))               # the client reloaded its skills
        started = []
        import threading
        real = threading.Thread
        class Now:
            def __init__(self, target, **kw): self.target = target
            def start(self): started.append(1)
        threading.Thread = Now
        try:
            self.assertEqual(s.on(), [])
            self.assertIsNone(s.head)
            self.assertEqual(s.on(), [])                              # not at once (it may be mid-reload) ...
            self.assertEqual(started, [])
            s.search_at = 0.0                                         # ... a few seconds later
            self.assertEqual(s.on(), [])                              # a new search starts
            self.assertEqual(started, [1])
        finally:
            threading.Thread = real

    def test_a_long_description_is_cut(self):
        from imagine_overlay import switches as SW
        text = SW.first_paragraph("word " * 200)
        self.assertLessEqual(len(text), SW.ABOUT_MOST)
        self.assertTrue(text.endswith("…"))


class SwitchSkillsLookAlikes(unittest.TestCase):
    """(2026-12-06: after a relog the remembered spot held a 4-entry tree; it was taken, lost
    again at once, and taken again, about 85 times a minute for 27 minutes, nothing shown.)"""

    def big_tree(self, mem, head, base, n=150):
        skills = [(5401, "Basic Attack", "", 1, False), (5485, "Radiant Hands", "", 2, True)]
        skills += [(7000 + i, f"Skill {i}", "", 3, False) for i in range(n - len(skills))]
        skill_tree(mem, head, skills, base)
        return skills

    def regions(self, mem):
        def regions(pid):
            for base in sorted(mem.blocks):
                yield None, len(mem.blocks[base]), base, mem.blocks[base]
        return regions

    def search(self, mem):
        from imagine_overlay import gear as GR, switches as SW
        real = GR._regions
        GR._regions = self.regions(mem)
        self.addCleanup(setattr, GR, "_regions", real)
        small = []
        return SW.find_tree(0, mem, small), small

    def remembered(self, spot):
        """finds.json, as a dict (nothing written)."""
        from imagine_overlay import finds
        kept = {"switch skills": spot}
        for name, fake in (("get", lambda pid, what, path=None: kept.get(what)),
                           ("put", lambda pid, what, value, path=None: kept.__setitem__(what, value))):
            real = getattr(finds, name)
            setattr(finds, name, fake)
            self.addCleanup(setattr, finds, name, real)
        return kept

    def test_a_tree_of_the_real_size_is_found(self):
        mem = FakeTreeMemory()
        self.big_tree(mem, 0x100000, 0x200000)
        self.assertEqual(self.search(mem)[0], (0x100000, 150))

    def test_a_small_look_alike_isnt_taken_and_is_looked_at_again_soon(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        skill_tree(mem, 0x100000, SwitchSkills.SKILLS[:4], 0x200000)
        found, small = self.search(mem)
        self.assertIsNone(found)
        self.assertEqual(small, [4])
        s = SW.Switches(0, mem)
        s.searching = True
        s._search()
        self.assertIsNone(s.head)
        self.assertLess(s.search_at, time.monotonic() + SW.SMALL_RETRY + 1)      # (not the 5 minutes)

    def test_the_small_one_is_passed_over_for_the_real_one(self):
        mem = FakeTreeMemory()
        skill_tree(mem, 0x100000, SwitchSkills.SKILLS[:4], 0x200000)            # (seen first)
        self.big_tree(mem, 0x500000, 0x600000)
        self.assertEqual(self.search(mem)[0], (0x500000, 150))

    def test_a_remembered_spot_holding_a_small_tree_isnt_taken(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        skill_tree(mem, 0x100000, SwitchSkills.SKILLS[:4], 0x200000)
        self.remembered(0x100000)
        self.assertIsNone(SW.Switches(0, mem)._kept())

    def test_a_tree_whose_root_doesnt_lead_back_isnt_taken(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        self.big_tree(mem, 0x100000, 0x200000)
        data = bytearray(mem.read(0x200000, 36))
        data[4:8] = struct.pack("<I", 0x123450)                  # the root's parent isn't the end marker
        mem.put(0x200000, data)
        self.remembered(0x100000)
        self.assertIsNone(SW.Switches(0, mem)._kept())

    def test_the_remembered_spot_is_taken_while_it_is_the_table(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        self.big_tree(mem, 0x100000, 0x200000)
        self.remembered(0x100000)
        self.assertEqual(SW.Switches(0, mem)._kept(), (0x100000, 150))

    def test_a_move_forgets_the_remembered_spot_and_logs_once_a_minute(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        self.big_tree(mem, 0x100000, 0x200000)
        kept = self.remembered(0x100000)
        s = SW.Switches(0, mem)
        s.head, s.count = s._kept()
        s._walk()
        self.assertEqual(s.on(), [5485])
        mem.put(0x100000, struct.pack("<3I", 0, 0, 0))               # the client reloaded its skills
        with self.assertLogs("switches", "DEBUG") as logged:
            self.assertEqual(s.on(), [])
            for _ in range(50):                                        # (moving again and again)
                s.head = 0x100000
                s._moved("the skill table moved")
        self.assertIsNone(kept["switch skills"])                      # (the next look is a real search)
        self.assertEqual(sum(1 for line in logged.output if line.startswith("INFO")), 1)

    def test_found_again_after_a_move(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        self.big_tree(mem, 0x100000, 0x200000)
        self.remembered(0x100000)
        s = SW.Switches(0, mem)
        s.head, s.count = s._kept()
        s._walk()
        mem.blocks.clear()
        self.big_tree(mem, 0x700000, 0x800000)                       # (the reloaded table, elsewhere)
        self.assertEqual(s.on(), [])
        _, _ = self.search(mem)                                       # (_regions over the new memory)
        s.searching = True
        s._search()
        self.assertEqual((s.head, s.count), (0x700000, 150))
        self.assertEqual(s.on(), [5485])


class Tooltips(unittest.TestCase):
    def app(self, on=True):
        import types
        from imagine_overlay.buffs.status import Status
        table = {7020: types.SimpleNamespace(name="Fleetfoot Aura", description="Faster.\nMuch.")}
        return types.SimpleNamespace(settings={"buff_tooltips": on}, status_table=lambda: table)

    def test_what_a_hit_says(self):
        from imagine_overlay.overlays import tooltip as TT
        app = self.app()
        self.assertEqual(TT.describe(app, 7020, 125.0), ("Fleetfoot Aura", "Faster. Much.", "2:05 left"))
        self.assertEqual(TT.describe(app, 7020, None)[2], "no timer")
        self.assertEqual(TT.describe(app, 1, None)[0], "Status 1")
        self.assertEqual(TT.describe(app, ("skill", "Lord of Armor", "Less damage."), None),
                         ("Lord of Armor", "Less damage.", "switch skill · on"))

    def test_the_setting_turns_them_off(self):
        from imagine_overlay.overlays import tooltip as TT
        self.assertTrue(TT.enabled(self.app(True)))
        self.assertFalse(TT.enabled(self.app(False)))
        hidden = []
        t = TT.Tooltip(self.app(False), "x")
        t.hide = lambda: hidden.append(1)
        t.follow(None, [(0, 0, 10, 10, 7020, None)])
        self.assertEqual(hidden, [1])

    def test_hits_are_found_by_position(self):
        from imagine_overlay.overlays import tooltip as TT
        hits = [(0, 0, 10, 10, 1, None), (10, 0, 20, 10, 2, None)]
        self.assertEqual(TT.hit_at(hits, 12, 5)[4], 2)
        self.assertIsNone(TT.hit_at(hits, 25, 5))


class SwitchSkillsDamaged(unittest.TestCase):
    """The switch reader must never crash or loop on memory that isn't what it expects."""

    def reader(self, skills=None):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        skill_tree(mem, 0x100000, skills or SwitchSkills.SKILLS, 0x200000)
        s = SW.Switches(0, mem)
        s.head, s.count = 0x100000, len(skills or SwitchSkills.SKILLS)
        s._walk()
        return s, mem

    def test_a_loop_in_the_tree_ends(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        skill_tree(mem, 0x100000, SwitchSkills.SKILLS, 0x200000)
        last = 0x200000 + 3 * 0x40
        data = bytearray(mem.read(last, 36))
        data[8:12] = struct.pack("<I", 0x200000)          # the last entry's right leads back to the first
        mem.put(last, data)
        self.assertEqual(SW.count_entries(mem, 0x100000), 4)    # each entry once, no endless walk
        s = SW.Switches(0, mem)
        s.head = 0x100000
        s._walk()
        self.assertEqual(len(s.entries), 4)

    def test_end_marker_of_something_that_isnt_a_tree(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        mem.put(0x500000, struct.pack("<9I", 0x500000, 0x500000, 0x500000, 7, 7, 0, 0, 0, 0))   # points at itself
        try:
            SW.end_marker(mem, 0x500000)
        except Exception as e:
            self.fail(f"end_marker raised {e!r}")

    def test_unreadable_skill_data(self):
        s, mem = self.reader()
        at = next(a for a, k in s.entries if k == 5538)
        data = bytearray(mem.read(at, 36))
        data[24:28] = struct.pack("<I", 0x7ff00000)        # its data is somewhere unreadable
        mem.put(at, data)
        s.skills.clear()
        self.assertEqual(s.skill(5538), ("Skill 5538", "", 0))   # a plain name, no crash

    def test_data_of_another_skill_is_not_believed(self):
        s, mem = self.reader()
        a5485 = next(a for a, k in s.entries if k == 5485)
        a5538 = next(a for a, k in s.entries if k == 5538)
        other = mem.read(a5485 + 24, 4)
        data = bytearray(mem.read(a5538, 36))
        data[24:28] = other                                   # 5538's entry points at 5485's data
        mem.put(a5538, data)
        s.skills.clear()
        self.assertEqual(s.skill(5538)[0], "Skill 5538")

    def test_japanese_names_and_empty_descriptions(self):
        skills = [(5001, "アギ", "", 10002, True), (5538, "Lord of Armor", "", 15951, False)]
        s, mem = self.reader(skills)
        self.assertEqual(s.skill(5001)[:2], ("アギ", ""))

    def test_a_string_with_a_bad_length_is_not_read(self):
        from imagine_overlay import switches as SW
        mem = FakeTreeMemory()
        mem.put(0x600000, b"abc".ljust(16, b"\0") + struct.pack("<II", 50_000_000, 60_000_000))
        self.assertIsNone(SW.read_string(mem, 0x600000))
        mem.put(0x600100, b"abc".ljust(16, b"\0") + struct.pack("<II", 20, 5))      # longer than its room
        self.assertIsNone(SW.read_string(mem, 0x600100))

    def test_flags_other_than_0_or_1_are_not_switches(self):
        s, mem = self.reader()
        at = next(a for a, k in s.entries if k == 5485)
        data = bytearray(mem.read(at, 36))
        data[32] = 7                                          # not a 0/1 entry: not believed
        mem.put(at, data)
        self.assertEqual(s.on(), [5538])

    def test_no_switches_until_found_and_one_search_at_a_time(self):
        from imagine_overlay import switches as SW
        import threading
        s = SW.Switches(0, FakeTreeMemory())
        started = []
        real = threading.Thread
        class Later:
            def __init__(self, target, **kw): self.target = target
            def start(self): started.append(1)
        threading.Thread = Later
        try:
            self.assertEqual(s.on(), [])
            self.assertEqual(s.on(), [])
            self.assertEqual(started, [1])                     # one search, not one per refresh
        finally:
            threading.Thread = real

    def test_not_found_waits_before_looking_again(self):
        from imagine_overlay import gear as GR, switches as SW
        s = SW.Switches(0, FakeTreeMemory())
        real = GR._regions
        GR._regions = lambda pid: iter(())
        try:
            s.searching = True
            s._search()
        finally:
            GR._regions = real
        self.assertIsNone(s.head)
        self.assertGreater(s.search_at, time.monotonic() + SW.RETRY - 5)

    def test_first_paragraph(self):
        from imagine_overlay import switches as SW
        self.assertEqual(SW.first_paragraph("A switch\nskill.\r\n\r\n[Plus]\nmore"), "A switch skill.")
        self.assertEqual(SW.first_paragraph(None), "")
        self.assertEqual(SW.first_paragraph("\n\nlater"), "")


class TooltipsEverywhere(unittest.TestCase):
    def test_every_icon_drawn_by_an_overlay_can_have_a_tooltip(self):
        import types
        from imagine_overlay.overlays import floating as F
        drawn = []
        f = types.SimpleNamespace(hits=[], app=types.SimpleNamespace(is_debuff=lambda sid: False,
                                                                     icon_for=lambda *a, **k: ""),
                                  blink_off=lambda: False, text=lambda *a, **k: None)
        c = types.SimpleNamespace(create_rectangle=lambda *a, **k: drawn.append("r"),
                                  create_image=lambda *a, **k: drawn.append("i"))
        font = types.SimpleNamespace(metrics=lambda what: 12)
        F.Floating.icon(f, c, 7020, 10, 20, 24, 30.0, True, font)
        F.Floating.icon(f, c, 7021, 40, 20, 24, None, False, font)
        self.assertEqual([h[4:] for h in f.hits], [(7020, 30.0), (7021, None)])   # off: no time left
        self.assertEqual(f.hits[0][:4], (8, 18, 36, 46))

    def test_a_skill_without_a_description(self):
        import types
        from imagine_overlay.overlays import tooltip as TT
        app = types.SimpleNamespace(settings={}, status_table=lambda: {})
        self.assertEqual(TT.describe(app, ("skill", "X", ""), None)[1], "")
        self.assertTrue(TT.enabled(app))                       # on unless switched off


class SwitchSettings(unittest.TestCase):
    def test_new_settings_have_defaults_and_survive_damage(self):
        from imagine_overlay import app as A
        self.assertTrue(A.CHARACTER_DEFAULTS["list_switches"])
        self.assertTrue(A.GLOBAL_DEFAULTS["buff_tooltips"])
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        path = os.path.join(d, "settings.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"buff_tooltips": "yes", "characters": {"Hero": {"list_switches": [1]}}}, f)
        real = A.SETTINGS_PATH
        A.SETTINGS_PATH = path
        try:
            s = A.load_settings()
        finally:
            A.SETTINGS_PATH = real
        self.assertTrue(s["buff_tooltips"])                    # a wrong type: the default
        self.assertTrue(s["characters"]["Hero"]["list_switches"])


# ---------------------------------------------------------------- the order of watched buffs

class WatchedOrder(unittest.TestCase):
    def test_move(self):
        from imagine_overlay.buffs.overlay import move
        cases = [((0, 3), ["b", "c", "a", "d"]), ((3, 0), ["d", "a", "b", "c"]), ((1, 4), ["a", "c", "d", "b"]),
                 ((2, 1), ["a", "c", "b", "d"])]
        for (index, at), want in cases:
            items = ["a", "b", "c", "d"]
            self.assertTrue(move(items, index, at))
            self.assertEqual(items, want, (index, at))
        for index, at in ((1, 1), (1, 2), (5, 0), (0, 9), (-1, 0)):       # no change, or out of range
            items = ["a", "b", "c", "d"]
            self.assertFalse(move(items, index, at))
            self.assertEqual(items, ["a", "b", "c", "d"])

    def tracker(self):
        class D:
            def observe(self, *a):
                pass

            def full(self, sid):
                return 600.0
        return B.Tracker(D())

    def test_the_buff_list_follows_the_watched_order(self):
        t = self.tracker()
        effects = {101: 1, 102: 1, 103: 1, 104: 1}
        left = {101: 500.0, 102: 20.0, 103: None, 104: 300.0}       # 103: no timer (just on)
        rows, _ = t.update(effects, left, [104, 103, 102, 101, 105], {}, 300, 60)   # 105: missing
        self.assertEqual([r.sid for r in rows], [104, 102, 101, 105, 103])   # watched order; just on last
        rows, _ = t.update(effects, left, [101, 102, 103, 104, 105], {}, 300, 60)
        self.assertEqual([r.sid for r in rows], [101, 102, 104, 105, 103])

    def test_you_and_your_partner_each_keep_your_own_order(self):
        import types
        from imagine_overlay.buffs import overlay as OV
        s = {"buff_watch_you": [101, 102], "buff_watch_partner": [102, 101], "buff_hidden_you": [],
             "buff_hidden_partner": []}
        self.assertEqual(OV.shown_watch(s, "you"), [101, 102])
        self.assertEqual(OV.shown_watch(s, "partner"), [102, 101])


# ---------------------------------------------------------------- the easter egg

class EasterEgg(unittest.TestCase):
    def client(self, hps, partner=7):
        """A client whose character (entity 1) and demon (`partner`) have the HP `hps` gives, look by look."""
        import types
        from imagine_overlay import world
        state = {"hp": {}}
        reads = types.SimpleNamespace(me=lambda: 1, partner=lambda: {"demonEntity": partner} if partner else None)
        real = world.hp_of
        world.hp_of = lambda client, eid: state["hp"].get(eid)
        self.addCleanup(setattr, world, "hp_of", real)
        return types.SimpleNamespace(reads=reads), state

    def test_a_death_plays_once_and_again_after_a_revive(self):
        from imagine_overlay import easter_egg as EE
        client, state = self.client({})
        d = EE.Deaths()
        seen = []
        for me, demon in ((500, 300), (200, 300), (0, 300), (0, 300), (450, 300), (0, 300)):
            state["hp"] = {1: me, 7: demon}
            seen.append(d.died(client))
        self.assertEqual(seen, [False, False, True, False, False, True])

    def test_the_demon_dying_counts(self):
        from imagine_overlay import easter_egg as EE
        client, state = self.client({})
        d = EE.Deaths()
        state["hp"] = {1: 500, 7: 300}
        d.died(client)
        state["hp"] = {1: 500, 7: 0}
        self.assertTrue(d.died(client))

    def test_unreadable_or_unsummoned_is_not_a_death(self):
        from imagine_overlay import easter_egg as EE
        client, state = self.client({})
        d = EE.Deaths()
        state["hp"] = {1: 500, 7: 300}
        d.died(client)
        state["hp"] = {}                                    # a loading screen: nothing can be read
        self.assertFalse(d.died(client))
        state["hp"] = {1: 500, 7: 300}
        self.assertFalse(d.died(client))
        self.assertFalse(EE.Deaths().died(client))          # the first look: nothing to compare with

    def test_no_character_logged_in(self):
        import types
        from imagine_overlay import easter_egg as EE
        def broken():
            raise OSError("no character")
        client = types.SimpleNamespace(reads=types.SimpleNamespace(me=broken))
        self.assertFalse(EE.Deaths().died(client))

    def test_the_sound_opens_once_and_plays_from_the_start(self):
        from imagine_overlay import easter_egg as EE
        sent = []
        p = EE.Pipe("x.mp3")
        p.mci = lambda command, *a: sent.append(command) or 0
        p.play()
        p.play()
        self.assertEqual(sum(c.startswith("open") for c in sent), 1)
        self.assertEqual([c for c in sent if c.startswith("play")], [f"play {EE.ALIAS} from 0"] * 2)
        p.close()
        self.assertEqual(sent[-1], f"close {EE.ALIAS}")

    def test_a_sound_that_cant_be_opened_plays_nothing(self):
        from imagine_overlay import easter_egg as EE
        sent = []
        p = EE.Pipe("missing.mp3")
        p.mci = lambda command, *a: sent.append(command) or 263       # MCI: the file can't be opened
        p.play()
        self.assertFalse(any(c.startswith("play") for c in sent))

    def test_the_setting_is_off_by_default_and_gates_the_sound(self):
        import types
        from imagine_overlay import app as A
        self.assertFalse(A.GLOBAL_DEFAULTS["easter_egg"])        # off by default
        played = []
        app = types.SimpleNamespace(settings={"easter_egg": False}, pipe=types.SimpleNamespace(play=lambda: played.append(1)))
        client = types.SimpleNamespace(deaths=types.SimpleNamespace(died=lambda c: True), label=lambda: "Hero")
        A.App.easter_egg(app, client)
        self.assertEqual(played, [])
        app.settings["easter_egg"] = True
        A.App.easter_egg(app, client)
        self.assertEqual(played, [1])

    def test_the_sound_ships_with_the_app(self):
        from imagine_overlay import easter_egg as EE
        self.assertTrue(os.path.isfile(EE.SOUND))
        with open(os.path.join(os.path.dirname(__file__), "..", "tools", "build_exe.py"), encoding="utf-8") as f:
            self.assertIn("metal-pipe.mp3", f.read())
