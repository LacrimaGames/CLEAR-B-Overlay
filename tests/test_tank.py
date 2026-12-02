"""The Material Tank search (tank.py): its tree, pages and search, on a fake client's memory."""
import struct
import unittest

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
