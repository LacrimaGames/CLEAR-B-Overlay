"""The price check beside the Bazaar Post (bazaar.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import struct
import types
import unittest

from imagine_overlay import app as A, bazaar as BZ
from imagine_overlay.bundle import reads as RD

NAMES = {"26468": "White Shoes", "26474": "White Shoes + 1", "27813": "White Shoes Voucher",
         "27729": "Pursuit Idemu (Demon) DT", "100": "Black Shoes White"}


class FakeMemory:
    def __init__(self):
        self.bytes = {}

    def put(self, at, data):
        for i, b in enumerate(data):
            self.bytes[at + i] = b

    def words(self, at, *words):
        self.put(at, struct.pack(f"<{len(words)}I", *words))

    def read(self, at, size):
        return bytes(self.bytes.get(at + i, 0) for i in range(size))

    def ptr(self, at):
        return struct.unpack("<I", self.read(at, 4))[0]


class Placing(unittest.TestCase):
    def test_on_the_left_where_tooltips_dont_go(self):
        self.assertEqual(BZ.beside(100, 677, 190, 1920), 100 + 677 - BZ.WIDTH - 4)
        self.assertEqual(BZ.beside(100, 24, 190, 1920), 100 + 24 + 190 + 4)     # no room on the left


class Links(unittest.TestCase):
    def test_the_items_page_on_the_tracker(self):
        self.assertEqual(BZ.link(27729, "Pursuit Idemu (Demon) DT"),
                         "https://new-moon-bazaars.link/?q=Pursuit+Idemu+%28Demon%29+DT&item=27729")


class Search(unittest.TestCase):
    def test_starting_with_it_first_then_shortest(self):
        self.assertEqual([i for i, _ in BZ.search(NAMES, "white shoes")], [26468, 26474, 27813, 100])
        self.assertEqual(BZ.search(NAMES, "IDEMU demon"), [(27729, "Pursuit Idemu (Demon) DT")])
        self.assertEqual(BZ.search(NAMES, " "), [])
        self.assertEqual(len(BZ.search(NAMES, "shoes", most=2)), 2)

    def test_only_what_can_be_sold(self):
        self.assertEqual([i for i, _ in BZ.search(NAMES, "shoes", keep=lambda i: i != 26474)], [26468, 100, 27813])


class Flags(unittest.TestCase):
    def test_traded_and_sold_in_a_bazaar(self):
        self.assertTrue(BZ.listable(0x7FF))
        self.assertTrue(BZ.listable(0x3))
        self.assertFalse(BZ.listable(0x39))        # Macca: traded, not sold
        self.assertFalse(BZ.listable(0x2))
        self.assertTrue(BZ.listable(None))         # not known: listed

    def test_read_from_the_item_table(self):
        mem, head = FakeMemory(), 0x1000
        mem.words(RD.ITEM_DATA, 0x500)
        mem.words(0x500 + RD.ITEM_MAP, head)
        mem.words(head, 0, 0x2000, 0)                       # head: its parent is the root
        mem.words(0x2000, 0x2100, head, 0x2200, 500, 0x9000)        # root: item 500
        mem.words(0x2100, head, 0x2000, head, 100, 0x9100)          # left: item 100
        mem.words(0x2200, head, 0x2000, head, 900, 0x9200)          # right: item 900
        for record, flags in ((0x9000, 0x3F), (0x9100, 0x39), (0x9200, 0x7FF)):
            mem.put(record + BZ.FLAGS_AT, struct.pack("<H", flags))
        flags = BZ.ItemFlags(mem)
        self.assertEqual((flags(500), flags(100), flags(900), flags(42)), (0x3F, 0x39, 0x7FF, None))


class Post(unittest.TestCase):
    def post(self, items):
        """A fake bazaar holder with `items` [(slot, item, count)]; (memory, holder)."""
        mem, holder, head = FakeMemory(), 0x4008, 0x5000
        mem.words(holder - 8, BZ.SLOTS, 0, head, len(items))
        mem.put(holder + 8, BZ.TAIL)
        nodes = [0x6000 + 0x100 * i for i in range(len(items))]
        mem.words(head, nodes[0] if nodes else head, nodes[0] if nodes else head, head)
        for i, (n, (slot, item, count)) in enumerate(zip(nodes, items)):
            right = nodes[i + 1] if i + 1 < len(nodes) else head
            mem.words(n, head, nodes[i - 1] if i else head, right)
            mem.words(n + BZ.RECORD_AT, slot, 0x19F674, slot, item)
            mem.put(n + BZ.RECORD_AT + BZ.COUNT_AT, struct.pack("<H", count))
        mem.put(head + RD.ITEM_NIL, b"\x01")             # (the tree's head says so)
        return mem, holder

    def test_the_bazaars_items_by_slot(self):
        mem, holder = self.post([(8, 27729, 1), (2, 26468, 3)])
        self.assertEqual(BZ.walk_post(mem, holder), [(2, 26468, 3), (8, 27729, 1)])

    def test_an_empty_bazaar(self):
        mem, holder = self.post([])
        self.assertEqual(BZ.walk_post(mem, holder), [])

    def test_the_word_before_its_head_isnt_always_0(self):
        mem, holder = self.post([(8, 27729, 1)])
        mem.words(holder - 4, 0x2200FDB0)                  # (as seen on a client)
        self.assertEqual(BZ.walk_post(mem, holder), [(8, 27729, 1)])

    def test_not_a_bazaar(self):
        mem, holder = self.post([(8, 27729, 1)])
        mem.put(holder + 8, struct.pack("<If", 15, 0.0))
        self.assertIsNone(BZ.walk_post(mem, holder))


class Depository(unittest.TestCase):
    def test_the_boxes_before_the_bazaar(self):
        mem, holder = Post.post(self, [(8, 27729, 1)])
        at = holder - BZ.BOXES_BEFORE_POST
        for i in range(BZ.BOXES):                       # box i: a tree holding i items (none in box 0)
            head = 0x10000 + 0x1000 * i
            mem.words(at + BZ.BOX_ENTRY * i, head, i, 1 if i == 9 else 0)     # (the flag isn't always 0)
            mem.put(head + RD.ITEM_NIL, b"\x01")
            nodes = [head + 0x100 * (k + 1) for k in range(i)]
            mem.words(head, nodes[0] if nodes else head, nodes[0] if nodes else head, head)
            for k, n in enumerate(nodes):
                mem.words(n, head, nodes[k - 1] if k else head, nodes[k + 1] if k + 1 < len(nodes) else head)
                mem.words(n + BZ.RECORD_AT, k, 0, k, 100 + k)
                mem.put(n + BZ.RECORD_AT + BZ.COUNT_AT, struct.pack("<H", 2))
        boxes = BZ.read_boxes(mem, holder)
        self.assertEqual(len(boxes), BZ.BOXES)
        self.assertEqual(boxes[0], [])
        self.assertEqual(boxes[3], [(0, 100, 2), (1, 101, 2), (2, 102, 2)])
        mem.words(at + BZ.BOX_ENTRY * 4, 0)                 # a box without its tree: not the depository
        self.assertIsNone(BZ.read_boxes(mem, holder))

    def test_its_selling_tab(self):
        d = BZ.DepositoryCheck.__new__(BZ.DepositoryCheck)
        d.carried, d.boxes = [(1, "A", 1)], None
        self.assertEqual([t for t, _, _ in d.sections()], ["In your depository", "In your inventory"])
        d.boxes = [("DCMs", [(2, "B", 1)]), ("Farming", [])]
        self.assertEqual([t for t, _, _ in d.sections()], ["DCMs", "In your inventory"])   # empty boxes left out
        self.assertTrue(A.GLOBAL_DEFAULTS["depository_price_check"])


class DepositoryButton(unittest.TestCase):
    def panel(self):
        """A depository price check whose game window is open, with nothing drawn."""
        d = BZ.DepositoryCheck.__new__(BZ.DepositoryCheck)
        BZ.GamePanel.__init__(d, types.SimpleNamespace(settings={}, overlays_hidden=lambda: False),
                              types.SimpleNamespace(hwnd=1, name="Hero", label=lambda: "Hero", buffs=None))
        d.opened, d.reads, d.shown_up = False, 0, 0
        d.button = types.SimpleNamespace(draw=lambda: None, hide=lambda: None)
        d.find = lambda: 1234
        d.read = lambda: setattr(d, "reads", d.reads + 1)
        d.decorate = lambda: None
        d._build = lambda: setattr(d, "top", types.SimpleNamespace(deiconify=lambda: None, withdraw=lambda: None))
        d.refresh = lambda: setattr(d, "shown_up", d.shown_up + 1)
        d._ours_in_front = lambda: True
        return d

    def tick(self, d):
        d.checked_at = 0.0
        d.tick()

    def test_nothing_until_the_button_is_clicked(self):
        d = self.panel()
        self.tick(d)
        self.assertEqual((d.reads, d.shown_up, d.visible), (0, 0, False))
        d.toggle()
        self.tick(d)
        self.assertEqual((d.reads, d.shown_up, d.visible), (1, 1, True))
        d.toggle()                                       # clicked again: closed
        self.tick(d)
        self.assertEqual((d.reads, d.visible), (1, False))

    def test_closing_the_depository_closes_it(self):
        d = self.panel()
        d.toggle()
        self.tick(d)
        d.find = lambda: None
        self.tick(d)
        self.assertFalse(d.opened)


class Windows(unittest.TestCase):
    def test_a_window_titled_only_once_open(self):
        """The depository's class serves several windows; a closed one has no title: one closed
        when the app looked must still be found once it opens."""
        state = {"open": False}
        controls = {10: "inventory", 11: "depository"}
        reads = types.SimpleNamespace(
            find_control=lambda n: controls.get(n),
            shown=lambda c: c == "inventory" or state["open"],
            children=lambda c: [c + ":title"])
        gui = types.SimpleNamespace(describe=lambda c: f"x (class {BZ.DEPOT_CLASS:#x})")
        w = BZ.DepotWindow(types.SimpleNamespace(reads=reads, gui=gui))
        from imagine_overlay import tank as TK
        listing = TK.listing_of(w.client)                # (at once here, not in a thread)

        def at_once():
            listing.controls, listing.at, listing.busy = listing.read(reads, gui), TK.time.monotonic(), False
        listing._start = at_once
        titles = {"inventory:title": "Inventory", "depository:title": "Item Depository"}
        w.text_of = lambda k: titles[k] if (k != "depository:title" or state["open"]) else ""
        import imagine_overlay.safety as S
        real = S.controls
        S.controls = lambda g: iter(controls.items())
        self.addCleanup(setattr, S, "controls", real)
        self.assertIsNone(w.window())                   # closed: untitled
        state["open"] = True
        self.assertEqual(w.window(), "depository")      # open: found, without a new search

    def test_a_renamed_box_window(self):
        """A box window's title is its box's name: "Item Depository" only until renamed."""
        reads = types.SimpleNamespace(find_control=lambda n: "box", shown=lambda c: True,
                                      children=lambda c: [c + ":title"])
        w = BZ.DepotWindow(types.SimpleNamespace(reads=reads), lambda: ["DCMs", "Farming"])
        w._describe = lambda c: f"x (class {BZ.DEPOT_CLASS:#x})"
        w.text_of = lambda k: "Farming"
        self.assertTrue(w.is_it("box"))
        w.text_of = lambda k: "Inventory"
        self.assertFalse(w.is_it("box"))

    def test_conversations_dont_hide_the_panels(self):
        d = DepositoryButton.panel(self)
        d.client.buffs = types.SimpleNamespace(talking=True, focused=None)   # (talking to the depository's NPC)
        d.toggle()
        d.checked_at = 0.0
        d.tick()
        self.assertTrue(d.visible)


class Focus(unittest.TestCase):
    def test_the_button_having_the_focus_keeps_the_panel(self):
        """The cursor on the panel's button makes the button's window active: the panel must not
        take that for "the game isn't in front" and hide (it flickered)."""
        from imagine_overlay import tank as TK
        self.addCleanup(setattr, TK, "app_in_front", TK.app_in_front)
        TK.app_in_front = lambda: True                # (the button's window: ours, and active)
        d = BZ.GamePanel(types.SimpleNamespace(), types.SimpleNamespace(buffs=types.SimpleNamespace(focused=None)))
        self.assertFalse(d._ours_in_front())
        d.client.buffs.focused = ("button window", 1234)
        self.assertTrue(d._ours_in_front())


class DepositoryPlace(unittest.TestCase):
    def test_right_of_the_list_left_of_a_box(self):
        import imagine_overlay.bazaar as mod
        real = mod.client_origin_and_size
        mod.client_origin_and_size = lambda hwnd: (0, 0, 1920, 1080)
        self.addCleanup(setattr, mod, "client_origin_and_size", real)
        d = BZ.DepositoryCheck.__new__(BZ.DepositoryCheck)
        d.client = types.SimpleNamespace(hwnd=1)
        placed = []
        d.put = lambda width, x, y, at_least=0: placed.append(x)
        d.box_list = types.SimpleNamespace(rect=lambda w: (878, 290, 312, 493))
        d.depot = types.SimpleNamespace(rect=lambda w: (600, 400, 370, 327))
        d.win = 1
        d.anchor = d.box_list
        d._place()
        d.anchor = d.depot
        d._place()
        self.assertEqual(placed, [878 + 312 + 4, 600 - BZ.WIDTH - 4])


class ListingSearch(unittest.TestCase):
    SECTIONS = [("DCMs", [(1, "DCM: Anzu", 1), (2, "DCM: Ishtar", 1)], ""),
                ("Farming", [(3, "White Shoes", 2)], ""),
                ("In your inventory", [(4, "White Shoes Voucher", 1)], "Nothing")]

    def test_all_without_a_search(self):
        rows = BZ.listing_rows(self.SECTIONS)
        self.assertEqual([r[1] for r in rows if r[0] == "title"], ["DCMs", "Farming", "In your inventory"])

    def test_found_under_where_they_are(self):
        rows = BZ.listing_rows(self.SECTIONS, "white SHOES")
        self.assertEqual(rows, [("title", "Farming"), ("item", 3, "White Shoes", 2),
                                ("title", "In your inventory"), ("item", 4, "White Shoes Voucher", 1)])

    def test_nothing_found(self):
        self.assertEqual(BZ.listing_rows(self.SECTIONS, "macca"), [("note", "None of your items has that name")])
        looking = [("In your depository", None, "")]
        self.assertEqual(BZ.listing_rows(looking, "dcm"), [("note", "None of your items has that name")])


class Inventory(unittest.TestCase):
    def test_stacks_added_up_only_what_can_be_sold(self):
        inventory = {0: (799, 5000), 1: (26468, 1), 2: (27729, 3), 3: (27729, 2), 4: (0, 0)}
        self.assertEqual(BZ.carried(inventory, lambda i: NAMES.get(str(i)), keep=lambda i: i != 799),
                         [(27729, "Pursuit Idemu (Demon) DT", 5), (26468, "White Shoes", 1)])

    def test_on_at_first(self):
        self.assertTrue(A.GLOBAL_DEFAULTS["bazaar_price_check"])


if __name__ == "__main__":
    unittest.main()
