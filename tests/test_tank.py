"""The Material Tank search (tank.py): its tree, pages and search, on a fake client's memory."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import struct
import types
import unittest
from unittest import mock

from imagine_overlay import app as A, tank as TK


class FakeMemory:
    def __init__(self):
        self.bytes = {}

    def put(self, at, words):
        for i, w in enumerate(words):
            self.bytes[at + 4 * i] = w

    def read(self, at, size):
        return struct.pack(f"<{size // 4}I", *(self.bytes.get(at + 4 * i, 0) for i in range(size // 4)))


def tree(items):
    """A fake tank: a balanced tree of nodes (item, amount, most) under a head; (memory, head)."""
    mem, head = FakeMemory(), 0x1000
    items = sorted(items)
    addr = {item: 0x2000 + 0x40 * i for i, (item, _, _) in enumerate(items)}

    def build(lo, hi, parent):
        if lo > hi:
            return head
        mid = (lo + hi) // 2
        item, count, most = items[mid]
        at = addr[item]
        left, right = build(lo, mid - 1, at), build(mid + 1, hi, at)
        mem.put(at, [left, parent, right, item, mid, item, count, most])
        return at

    root = build(0, len(items) - 1, head)
    mem.put(head, [addr[items[0][0]], root, addr[items[-1][0]], 0x1C, 0xE, 0, 0, 0])
    return mem, head


ITEMS = [(38172, 1200, 50000), (38002, 45, 50000), (21983, 300, 50000)] + \
        [(40000 + i, i, 500) for i in range(20)]


class Tree(unittest.TestCase):
    def test_walk_reads_every_entry(self):
        mem, head = tree(ITEMS)
        self.assertEqual(sorted(TK.walk(mem, head)), sorted(ITEMS))

    def test_climb_finds_the_head_from_any_node(self):
        mem, head = tree(ITEMS)
        self.assertEqual(TK.climb(mem, 0x2000 + 0x40 * 7), head)
        self.assertEqual(TK.climb(mem, 0x2000), head)

    def test_a_tank_with_a_few_kinds_of_materials(self):
        mem, head = tree(ITEMS[:3])                  # a newer character's: still the tank
        self.assertEqual(sorted(TK.walk(mem, head)), sorted(ITEMS[:3]))

    def test_an_entry_holding_more_than_its_most(self):
        mem, head = tree(ITEMS[:2] + [(21983, 600, 500)])
        self.assertEqual(len(TK.walk(mem, head)), 3)

    def test_not_a_tank(self):
        mem, head = tree(ITEMS)
        mem.put(0x2000 + 12, [1, 0, 2])              # a node that isn't an entry
        self.assertIsNone(TK.walk(mem, head))


class SearchBoxPlace(unittest.TestCase):
    def test_above_beside_never_over_the_rows(self):
        self.assertEqual(TK.tank_search_spot(500, 300, 472, 472, 80, 1920), (500, 216))   # room above
        self.assertEqual(TK.tank_search_spot(500, 30, 472, 472, 80, 1920), (24, 30))     # none: left
        self.assertEqual(TK.tank_search_spot(10, 30, 472, 472, 80, 1920), (486, 30))     # none left: right


class Disassembling(unittest.TestCase):
    def test_no_search_box_on_the_tank_the_disassembly_opens(self):
        import types
        search = TK.TankSearch.__new__(TK.TankSearch)
        search.tank = types.SimpleNamespace(window=lambda: "tank")
        search.disassembly = types.SimpleNamespace(window=lambda: None)
        self.assertEqual(search.find(), "tank")
        search.disassembly = types.SimpleNamespace(window=lambda: "disassembly")
        self.assertIsNone(search.find())


class WindowSearch(unittest.TestCase):
    """A game window the game hasn't made yet (never opened): all controls (0.2-0.4 s on a real
    client) aren't searched again every few seconds; new controls are still looked at, so the
    window is found soon after the game makes it."""

    CLS = 0x1234567

    def setUp(self):
        import types
        from imagine_overlay import safety as S
        self.controls = {1: "bar", 2: "inventory", 5: "chat"}
        self.shown = set()
        self.listings = 0
        reads = types.SimpleNamespace(find_control=lambda n: self.controls.get(n),
                                      shown=lambda c: c in self.shown)
        client = types.SimpleNamespace(reads=reads)
        w = TK.GameWindow(client)
        w.window_class = self.CLS
        w._describe = lambda c: f"{c} (class {self.CLS:#x})" if c.startswith("tank") else f"{c} (class 0x1)"
        self.w = w
        client.gui = types.SimpleNamespace(describe=w._describe)
        listing = TK.listing_of(client)                        # (at once here, not in a thread)

        def at_once():
            began = TK.time.monotonic()
            listing.controls, listing.at, listing.busy = listing.read(reads, client.gui), began, False
        listing._start = self.start = at_once
        self.listing = listing
        real = S.controls

        def counted(g):
            self.listings += 1
            return iter(sorted(self.controls.items()))
        S.controls = counted
        self.addCleanup(setattr, S, "controls", real)
        self.clock = [1000.0]
        real_now = TK.time.monotonic
        TK.time.monotonic = lambda: self.clock[0]
        self.addCleanup(setattr, TK.time, "monotonic", real_now)

    def tick(self, seconds):
        self.clock[0] += seconds
        return self.w.window()

    def test_not_searched_through_every_few_seconds(self):
        self.assertIsNone(self.w.window())
        self.assertEqual(self.listings, 1)
        for _ in range(9):                                     # 27 s
            self.assertIsNone(self.tick(TK.LOOK_AGAIN))
        self.assertEqual(self.listings, 1)
        self.tick(TK.NOT_FOUND_AGAIN)
        self.assertEqual(self.listings, 2)

    def test_a_window_made_later_is_found_within_seconds(self):
        self.assertIsNone(self.w.window())
        self.controls[6] = "tank window"                       # opened: the game makes it
        self.shown.add("tank window")
        self.assertIsNone(self.tick(1))                        # (looked at again after LOOK_AGAIN)
        self.assertEqual(self.tick(TK.LOOK_AGAIN), "tank window")
        self.assertEqual(self.listings, 1)

    def test_a_window_made_under_an_old_number_is_found_by_the_next_search(self):
        self.assertIsNone(self.w.window())
        self.controls[3] = "tank window"                       # (a number freed earlier)
        self.shown.add("tank window")
        self.assertEqual(self.tick(TK.NOT_FOUND_AGAIN), "tank window")

    def test_the_search_runs_beside_the_overlays(self):
        """The listing isn't waited for: the looks go on, and use it once it's there."""
        waiting = []
        self.listing._start = lambda: waiting.append(1)
        self.controls[3] = "tank window"
        self.shown.add("tank window")
        self.assertIsNone(self.w.window())
        self.assertIsNone(self.tick(0.1))
        self.assertEqual((waiting, self.listings), ([1], 0))   # (asked for once, nothing listed here)
        self.start()
        self.assertEqual(self.tick(0.1), "tank window")

    def test_a_known_window_shows_while_a_search_runs(self):
        self.controls[3] = "tank window"
        self.w.window()
        self.listing._start = lambda: None
        self.assertIsNone(self.tick(TK.SEARCH_ALL_AGAIN))
        self.shown.add("tank window")
        self.assertEqual(self.tick(0.1), "tank window")

    def test_one_search_serves_every_window(self):
        other = TK.GameWindow(self.w.client)
        other.window_class = 0x1
        self.w.window()
        other.window()
        self.assertEqual(self.listings, 1)
        self.assertEqual(other.numbers, [1, 2, 5])

    def test_a_search_that_fails_is_tried_again(self):
        listing = TK.Listing(types.SimpleNamespace(pid=0, label=lambda: "?"))
        listing.busy = True
        with mock.patch.object(TK.Listing, "read", side_effect=OSError):
            listing._run(5.0)
        self.assertEqual((listing.controls, listing.at, listing.busy), ([], 5.0, False))

    def test_nothing_listed_yet_is_tried_again_soon(self):
        self.controls.clear()                                  # (the game still loading)
        self.assertIsNone(self.w.window())
        self.controls[6] = "tank window"
        self.shown.add("tank window")
        self.assertEqual(self.tick(TK.LOOK_AGAIN), "tank window")


class Pages(unittest.TestCase):
    def test_by_item_number_ten_to_a_page(self):
        names = {38172: "Yagiya's Report", 38002: "White String", 21983: "Frenzied Program"}
        entries = TK.pages([(i, c, m) for i, c, m in ITEMS], names.get)
        self.assertEqual([(e.name, e.page) for e in entries[:3]],
                         [("Frenzied Program", 1), ("White String", 1), ("Yagiya's Report", 1)])
        self.assertEqual(entries[10].page, 2)
        self.assertEqual(entries[-1].page, 3)
        self.assertEqual(entries[5].name, "Item 40002")              # no name known

    def test_search_any_case_every_word(self):
        entries = TK.pages([(1, 5, 10), (2, 0, 10), (3, 1, 10)],
                           {1: "Yagiya Seal (Quartz Branch)", 2: "Yagiya's Report", 3: "White String"}.get)
        self.assertEqual([e.item for e in TK.search(entries, "yagiya")], [1, 2])
        self.assertEqual([e.item for e in TK.search(entries, "SEAL yagiya")], [1])
        self.assertEqual(TK.search(entries, "  "), [])

    def test_names_learned_from_the_window(self):
        t = TK.Tank(None, names=type("N", (), {"get": lambda self, item: None})())
        entries = TK.pages([(i, 0, 10) for i in range(1, 13)], t.name_of)
        t.learn(entries, 2, ["Eleven", "Twelve"])
        self.assertEqual([e.name for e in entries[10:]], ["Eleven", "Twelve"])
        self.assertEqual(t.name_of(11), "Eleven")

    def test_on_at_first(self):
        self.assertTrue(A.GLOBAL_DEFAULTS["tank_search"])


if __name__ == "__main__":
    unittest.main()
