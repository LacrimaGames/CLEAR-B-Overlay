"""The game's Analyze window (another player's gear): its grid, the players' pieces in memory, whose
the window shows (never a guess), and the Item Lookup's label and list for it. The label on your
own bag, boxes and Tank is off until turned on."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import struct
import sys
import tkinter as tk
from tkinter import ttk
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from imagine_overlay import analyze as AZ, item_lookup as IL, theme as T  # noqa: E402


class Mem:
    """Memory made of blocks {address: bytes}."""

    def __init__(self, blocks):
        self.blocks = blocks

    def read(self, address, size, *rest):
        for at, raw in self.blocks.items():
            if at <= address < at + len(raw):
                return raw[address - at:address - at + size]
        raise OSError(address)

    def u32(self, address):
        return struct.unpack("<I", self.read(address, 4))[0]


def holder_with(pieces, at=0x1000, head=0x2000):
    """Blocks of a holder whose tree holds `pieces` [(slot, item, S2 from, S3 from[, tarot, soul stone])]
    (a chain to the right)."""
    blocks = {}
    nodes = [head + 0x100 * (i + 1) for i in range(len(pieces))]
    holder = bytearray(AZ.GEAR_AT + 8)
    struct.pack_into("<I", holder, 0, AZ.HOLDER_CLASS)
    struct.pack_into("<2I", holder, AZ.GEAR_AT, head, len(pieces))
    blocks[at] = bytes(holder)
    blocks[head] = struct.pack("<3I", nodes[0] if nodes else head, nodes[0] if nodes else head, head)
    for i, (slot, item, s2, s3, *ench) in enumerate(pieces):
        raw = bytearray(AZ.NODE_READ)
        right = nodes[i + 1] if i + 1 < len(nodes) else 0
        struct.pack_into("<3I", raw, 0, 0, head, right)
        struct.pack_into("<3I", raw, AZ.KEY_AT, slot, slot, item)
        struct.pack_into("<2i", raw, AZ.STATS_AT, s2, s3)
        struct.pack_into("<2H", raw, AZ.ENCHANT_AT, *(list(ench) + [0, 0])[:2])
        blocks[nodes[i]] = bytes(raw)
    return blocks


class ThePieces(unittest.TestCase):
    def test_a_holders_pieces(self):
        mem = Mem(holder_with([(3, 48032, 48038, 23995, 536, 3112), (9, 22628, -1, -1)]))
        self.assertEqual(AZ.read_gear(mem, 0x1000), {3: (48032, 48038, 23995, 536, 3112), 9: (22628, -1, -1, 0, 0)})
        self.assertTrue(AZ.fused(AZ.read_gear(mem, 0x1000)))
        self.assertEqual(AZ.fused({9: (22628, -1, -1), 3: (48032, 48032, -1)}), frozenset())   # (its own: not SI'd)

    def test_not_a_tree_of_pieces(self):
        blocks = holder_with([(3, 48032, -1, -1)])
        node = 0x2100
        raw = bytearray(blocks[node])
        struct.pack_into("<I", raw, AZ.KEY_AT + 4, 4)                 # (the slot twice: not the same)
        blocks[node] = bytes(raw)
        self.assertIsNone(AZ.read_gear(Mem(blocks), 0x1000))
        self.assertEqual(AZ.read_gear(Mem(holder_with([])), 0x1000), {})

    def test_the_grid_and_its_slots(self):
        self.assertEqual(sorted(AZ.CELL_SLOTS), list(range(15)))
        self.assertEqual((AZ.CELL_SLOTS[3], AZ.CELL_SLOTS[9]), (9, 11))   # (Pure Drop +2, Halo Disk +3: seen)
        self.assertEqual((AZ.CELL_SLOTS[7], AZ.CELL_SLOTS[8]), (7, 2))    # (by the marks)
        cells = [0x10000 + 0x400 * i for i in range(15)]
        blocks = {c + AZ.CELL_INDEX_AT: struct.pack("<I", 14 - i) for i, c in enumerate(cells)}
        hidden = set()
        reads = types.SimpleNamespace(children=lambda c: {1: [2], 2: [3], 3: cells}.get(c, []),
                                      shown=lambda c: c not in hidden)
        client = types.SimpleNamespace(reads=reads, mem=Mem(blocks))
        win = AZ.AnalyzeWindow(client)
        win._is = lambda c, cls: c in cells and cls == AZ.CELL_CLASS
        self.assertEqual(win.grid(1), [(c, 14 - i) for i, c in enumerate(cells)])
        hidden.add(cells[0])                                         # (the VA Costume tab)
        self.assertIsNone(win.grid(1))


class WhoseItIs(unittest.TestCase):
    """Whose pieces the window shows: the one list whose SI'd slots are the window's marked cells; of
    lists alike, the same player as before or the one just analysed; else it can't tell."""

    def setUp(self):
        self.now = [100.0]
        import imagine_overlay.analyze as mod
        self.orig = mod.time.monotonic
        mod.time.monotonic = lambda: self.now[0]
        self.addCleanup(setattr, mod.time, "monotonic", self.orig)
        self.a = AZ.Analyzed(types.SimpleNamespace(pid=1, label=lambda: "Hero", mem=None))
        self.a.holders = ["A", "B", "C"]
        self.a.searched_at = 1.0
        self.a._start = lambda: None                                  # (no search started in the tests)
        self.lists = {"A": {3: (48032, 48038, -1), 9: (22628, -1, -1)},       # (SI'd: slot 3)
                      "B": {3: (37304, 37000, -1), 9: (22628, 22577, -1)},    # (SI'd: 3 and 9)
                      "C": {3: (48032, -1, -1)}}                             # (not analysed)
        self.a._look = lambda: {h: g for h, g in self.lists.items() if g}

    def test_by_the_marks(self):
        self.assertEqual(AZ.fused(self.lists["B"]), {3, 9})
        self.assertEqual(self.a.gear(("Data",), frozenset({3})), (AZ.FOUND, self.lists["A"]))
        self.assertEqual(self.a.gear(("A-20",), frozenset({3, 9})), (AZ.FOUND, self.lists["B"]))
        self.assertEqual(self.a.gear(("Data",), frozenset({3})), (AZ.FOUND, self.lists["A"]))

    def test_no_marks_or_none_alike(self):
        self.assertEqual(self.a.gear(("x",), frozenset()), (AZ.SEARCHING, None))   # (a moment to fill in)
        self.now[0] += 2
        self.assertEqual(self.a.gear(("x",), frozenset()), (AZ.UNSURE, None))     # (nothing SI'd: can't tell)
        self.assertEqual(self.a.gear(("y",), frozenset({4})), (AZ.SEARCHING, None))
        self.now[0] += 2
        self.assertEqual(self.a.gear(("y",), frozenset({4})), (AZ.UNSURE, None))

    def test_two_alike(self):
        self.lists["C"] = {3: (11111, 22222, -1)}                     # (SI'd: slot 3, as A)
        self.a.seen = self.a._look()
        self.assertEqual(self.a.gear(("x",), frozenset({3})), (AZ.SEARCHING, None))
        self.now[0] += 2
        self.assertEqual(self.a.gear(("x",), frozenset({3})), (AZ.UNSURE, None))
        self.lists["C"] = {3: (11111, 22222, 33333)}                  # (C analysed now: its SIs filled in)
        self.assertEqual(self.a.gear(("Someone",), frozenset({3})), (AZ.FOUND, self.lists["C"]))
        self.assertEqual(self.a.gear(("Data",), frozenset({3}))[0], AZ.SEARCHING)
        self.a.pairs[("Data",)] = "A"                                  # (found for this header before)
        self.a.key = None
        self.assertEqual(self.a.gear(("Data",), frozenset({3})), (AZ.FOUND, self.lists["A"]))


class TheLabel(unittest.TestCase):
    def setUp(self):
        IL.data()
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        T.setup(self.root)

    def label(self, own=False):
        root = self.root
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        hs.app = types.SimpleNamespace(settings={"lookup_point_own": own})
        hs.pointed = types.SimpleNamespace(at=lambda point: "own" if point == (1, 1) else None)
        hs.stall_cells = []
        hs.analyze_cells = [((10, 10, 32, 32), 48032, None, (0, 0, 232, 305), (48038, 23995, 536, 3112), "analyze", 3),
                            ((50, 10, 32, 32), 22188, None, (0, 0, 232, 305), (-1, -1, 0, 0), "analyze", 8),
                            ((90, 10, 32, 32), 32139, None, (0, 0, 232, 305), (32127, 32275, 232, 0), "analyze", 1)]
        hs.analyze_gear = {3: (48032, 48038, 23995, 536, 3112), 8: (22188, -1, -1, 0, 0), 1: (32139, 32127, 32275, 232, 0)}
        hs.body = tk.Frame(root)
        return hs

    def test_your_own_items_only_when_set(self):
        self.assertIsNone(self.label().at((1, 1)))
        self.assertEqual(self.label(own=True).at((1, 1)), "own")
        self.assertEqual(self.label().at((1, 1), own=True), "own")   # (Ctrl+O: whatever is set)
        from imagine_overlay import app as A
        self.assertIs(A.GLOBAL_DEFAULTS["lookup_point_own"], False)

    def test_on_the_analyze_window(self):
        hs = self.label()
        spot = hs.at((20, 20))
        self.assertEqual((spot.item, spot.source), (48032, "analyze"))
        what = hs.what(spot)
        self.assertEqual(what[0], "si")
        self.assertEqual(what[1].where, hs.WORN_BY)
        self.assertEqual(hs._target(what, spot), ("analyzed", 48032))
        hs.spot = spot
        hs._draw(what, 9, target=hs._target(what, spot))
        texts = _texts(hs.body)
        self.assertIn("Show ALL their pieces in the app", texts)
        self.assertIn("from Jinshi's Uniform (Another)", texts)
        self.assertIn("Tarot", texts)                                  # (its tarot and soul stone, with effects)
        self.assertIn("Spades'", texts)
        self.assertIn("+10% Close-range damage", texts)
        self.assertIn("of The Hell Guardian", texts)
        self.assertIn("for Top", texts)
        plain = hs.at((60, 20))                                        # (not SI'd: its own slots, the button too)
        self.assertEqual(hs.what(plain)[0], "piece")
        self.assertEqual(hs._target(hs.what(plain), plain), ("analyzed", 22188))
        hs._draw(hs.what(plain), 9, target=hs._target(hs.what(plain), plain))
        self.assertNotIn("Tarot", _texts(hs.body))
        unknown = hs.at((100, 20))                                     # (not in the sheets: what is known)
        what = hs.what(unknown)
        self.assertEqual((what[0], what[1].name, what[1].kind), ("si", "Steamgal Mask II", "Face · not in the sheets"))
        hs._draw(what, 9, target=hs._target(what, unknown))
        texts = _texts(hs.body)
        self.assertIn("(this item’s slot data is not available in the spreadsheets)", texts)      # (its S1)
        self.assertIn("Gomory's", texts)
        self.assertIn("Intelligence + 5", texts)
        pieces = hs.analyzed_pieces()
        self.assertEqual([p.number for p in pieces], [32139, 48032, 22188])
        self.assertEqual((pieces[2].where, pieces[2].slot_name), ("", "Ring"))   # (its gear slot, named once)
        self.assertEqual(pieces[2].fused_slots(), [])
        self.assertEqual((pieces[1].tarot, pieces[1].soul), (536, 3112))

    def test_when_it_cant_tell(self):
        hs = self.label()
        hs.analyze_cells = [((10, 10, 32, 32), -1, None, (0, 0, 232, 305), None, AZ.UNSURE)]
        spot = hs.at((20, 20))
        self.assertEqual(hs.what(spot), ("unsure", AZ.UNSURE))
        self.assertIsNone(hs._target(hs.what(spot), spot))
        hs._draw(hs.what(spot), 9)
        self.assertIn("Can't tell whose gear this is", _texts(hs.body))
        hs.analyze_cells = [((10, 10, 32, 32), -1, None, (0, 0, 232, 305), None, AZ.SEARCHING)]
        hs._draw(hs.what(hs.at((20, 20))), 9)
        self.assertIn("Reading their gear...", _texts(hs.body))

    def test_all_their_pieces_in_the_app(self):
        from imagine_overlay import app as A
        app = types.SimpleNamespace(root=self.root, settings=dict(A.GLOBAL_DEFAULTS), save_settings=lambda: None,
                                    current="Hero", char_settings=lambda n=None: dict(A.CHARACTER_DEFAULTS),
                                    settings_changed=lambda: None)
        app._section = lambda parent, title, sub=None: A.App._section(app, parent, title, sub)
        page = IL.LookupPage(app, self.root)
        self.assertIn("lookup_point_own", page.ticks)
        self.assertFalse(page.ticks["lookup_point_own"][1].get())
        page.show_analyzed(types.SimpleNamespace(hover_slots=self.label()), 22188)
        texts = _texts(page.view.details)
        self.assertIn("Their gear", texts)
        self.assertIn("3 found", texts)
        self.assertEqual(texts.count("the one you pointed at"), 1)
        self.assertLess(texts.index("Ring of Amala - Satan +3"), texts.index("Black Lacquered Navy Blue Gusoku"))
        self.assertIn("Steamgal Mask II", texts)
        page.show_analyzed(types.SimpleNamespace(), None)
        self.assertTrue(any("Analyze window" in t for t in _texts(page.view.details)))

    def test_where_it_opens(self):
        import inspect
        from imagine_overlay import app as A
        self.assertTrue(callable(getattr(A.App, "open_analyzed", None)))
        self.assertIn("open_analyzed", inspect.getsource(A.App._hotkey))


class SavedPlayers(unittest.TestCase):
    """Save an analysed player's gear, list, open and remove it (the app's data folder only); the page:
    the switches over the search, Picked item on the right, no preview."""

    def setUp(self):
        import tempfile
        from imagine_overlay import storage
        self.dir = tempfile.mkdtemp()
        real = storage.DATA_DIR
        storage.DATA_DIR = self.dir
        self.addCleanup(setattr, storage, "DATA_DIR", real)
        IL.data()
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        T.setup(self.root)
        from unittest import mock
        from imagine_overlay import problems                     # (the question: a stand-in, no window shown)

        def card(app, headline, items=(), buttons=(), **k):
            return types.SimpleNamespace(headline=headline, buttons={
                text: types.SimpleNamespace(invoke=lambda d=do: d() if d else None) for text, do, _ in buttons})
        patch = mock.patch.object(problems, "card", card)
        patch.start()
        self.addCleanup(patch.stop)

    def test_save_list_and_remove(self):
        gear = {3: (48032, 48038, 23995, 536, 3112), 8: (22188, -1, -1, 0, 0)}
        self.assertEqual(AZ.saved(), [])
        self.assertTrue(AZ.save_player("  Primordial ", gear, when="2026-12-16T14:52"))
        self.assertFalse(AZ.save_player("   ", gear))
        self.assertTrue(AZ.save_player("A-20", {1: (32139, 32127, 32275, 232, 0)}, when="2026-12-16T15:00"))
        self.assertEqual([p["name"] for p in AZ.saved()], ["A-20", "Primordial"])            # (newest first)
        self.assertTrue(AZ.save_player("Primordial", {8: (22188, -1, -1, 0, 0)}, when="2026-12-16T15:10"))
        self.assertEqual([(p["name"], list(p["gear"])) for p in AZ.saved()], [("Primordial", ["8"]), ("A-20", ["1"])])
        AZ.remove_saved("A-20")
        self.assertEqual([p["name"] for p in AZ.saved()], ["Primordial"])
        self.assertTrue(os.path.exists(os.path.join(self.dir, AZ.SAVED_FILE)))

    def page(self):
        from imagine_overlay import app as A
        app = types.SimpleNamespace(root=self.root, settings=dict(A.GLOBAL_DEFAULTS), save_settings=lambda: None,
                                    current="Hero", char_settings=lambda n=None: dict(A.CHARACTER_DEFAULTS),
                                    settings_changed=lambda: None)
        app._section = lambda parent, title, sub=None: A.App._section(app, parent, title, sub)
        return IL.LookupPage(app, self.root)

    def test_the_page(self):
        page = self.page()
        game = next(iter(page.ticks.values()))[0].master.master
        self.assertIs(game.master, page.card.master)                                  # (the switches: left...)
        self.assertLess(game.master.pack_slaves().index(game), game.master.pack_slaves().index(page.card))   # (...on top)
        self.assertIsNot(page.picked.master, page.card.master)                         # (Picked item: right)
        self.assertFalse(hasattr(page, "preview"))
        from imagine_overlay import tool_previews as TP
        self.assertFalse(hasattr(TP, "LookupPreview"))

    def test_saving_from_their_gear_and_opening_it(self):
        page = self.page()
        slots = TheLabel.label(types.SimpleNamespace(root=self.root))
        slots.analyze_header = ("Primordial", "Chaos", "98")
        page.show_analyzed(types.SimpleNamespace(hover_slots=slots), None)
        entry = next(w for w in _walk(page.view.details) if isinstance(w, ttk.Entry))
        self.assertEqual(entry.get(), "Primordial")                                    # (the game's name for them)
        page.save_button.invoke()
        self.assertEqual([p["name"] for p in AZ.saved()], ["Primordial"])
        self.assertEqual(page.saved_names, ["Primordial"])
        self.assertTrue(page.saved_box.cget("values")[0].startswith("Primordial · "))
        page.saved_box.current(0)                                       # (picking alone loads nothing)
        self.assertEqual(page.saved_box.bind("<<ComboboxSelected>>"), "")
        page.load_button.invoke()
        texts = _texts(page.view.details)
        self.assertIn("Showing Primordial's gear set", texts)
        self.assertIn("Delete Saved Gear Set", texts)
        self.assertIn("Steamgal Mask II", texts)
        self.assertIn("Spades'", texts)
        page.remove_button.invoke()                                     # (it asks first)
        self.assertEqual([p["name"] for p in AZ.saved()], ["Primordial"])
        page.asked.buttons["Cancel"].invoke()
        self.assertEqual([p["name"] for p in AZ.saved()], ["Primordial"])
        page.remove_button.invoke()
        page.asked.buttons["Delete"].invoke()
        self.assertEqual(AZ.saved(), [])
        self.assertIn("Primordial's saved gear set deleted.", _texts(page.view.details))

    def test_the_name_picked_and_replacing_asks(self):
        self.assertEqual(IL.name_choices(("Demon Buster Trainee ", "Neutral", "♀", "99", "A-20", "MP", "HP", "Align.",
                                          "Sex", "Level", "G1-Trial Best Time")), ["A-20", "Demon Buster Trainee"])   # (the name first)
        page = self.page()
        slots = TheLabel.label(types.SimpleNamespace(root=self.root))
        slots.analyze_header = ("Demon Buster Trainee", "Neutral", "♀", "99", "A-20")
        page.show_analyzed(types.SimpleNamespace(hover_slots=slots), None)
        self.assertIsInstance(page.save_name, ttk.Entry)                 # (a text field: the name filled in)
        self.assertNotIsInstance(page.save_name, ttk.Combobox)
        self.assertEqual(page.save_name.get(), "A-20")
        self.assertIn("Showing A-20's gear set", _texts(page.view.details))
        page.save_button.invoke()
        self.assertEqual([p["name"] for p in AZ.saved()], ["A-20"])
        page.save_button.invoke()                                       # (the same name: it asks first)
        page.asked.buttons["Cancel"].invoke()
        self.assertEqual(len(AZ.saved()), 1)
        page.save_name.delete(0, "end")
        page.save_name.insert(0, "   ")
        page.save_button.invoke()
        self.assertEqual(len(AZ.saved()), 1)


class Placement(unittest.TestCase):
    """Where the label goes: under the stall's price panel (lined up with its outer edge), or the
    stall's other side when there's no room under it; the Analyze window's left; else the right."""

    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        T.setup(self.root)

    def run_refresh(self, source, panel=None, window=(500, 100, 300, 400), game=(0, 0, 1600, 900)):
        from unittest import mock
        top = tk.Toplevel(self.root)
        top.withdraw()
        tk.Frame(top, width=300, height=200).pack()
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        hs.top, hs.shown, hs.columns, hs.held = top, None, None, None
        hs.app = types.SimpleNamespace(char_settings=lambda n=None: {})
        hs.client = types.SimpleNamespace(name=None, hwnd=1, stall_prices=panel, hover_price=None)
        hs.spot = types.SimpleNamespace(item=1, window=window, rect=window, source=source)
        hs.what = lambda spot: ("item", types.SimpleNamespace(number=1))
        hs._target = lambda what, spot: None
        hs._layout = lambda *a, **k: None
        hs._clicks = lambda on: None
        put = []
        hs.put = lambda width, x, y: put.append((width, x, y))
        with mock.patch("imagine_overlay.hover_prices.on_screen", lambda client, r: r), \
                mock.patch("imagine_overlay.winutil.client_origin_and_size", lambda hwnd: game):
            hs.refresh()
        top.destroy()
        return put[-1]

    def panel(self, x, y, w, h):
        top = types.SimpleNamespace(winfo_x=lambda: x, winfo_y=lambda: y, winfo_width=lambda: w, winfo_height=lambda: h)
        return types.SimpleNamespace(visible=True, top=top)

    def test_under_the_stall_price_panel(self):
        width, x, y = self.run_refresh("stall", self.panel(234, 100, 260, 120))           # (on the stall's left)
        self.assertEqual((x + width, y), (234 + 260, 224))                              # (right edges lined up)
        width, x, y = self.run_refresh("stall", self.panel(806, 100, 260, 120))           # (on its right)
        self.assertEqual((x, y), (806, 224))
        width, x, y = self.run_refresh("stall", self.panel(234, 100, 260, 700))           # (no room under it)
        self.assertEqual((x, y), (500 + 300 + 4, 100))                                  # (the stall's other side)
        width, x, y = self.run_refresh("stall")                                          # (no price panel)
        self.assertEqual((x, y), (804, 100))

    def test_the_analyze_window_on_its_left(self):
        width, x, y = self.run_refresh("analyze")
        self.assertEqual((x + width + 4, y), (500, 100))
        width, x, y = self.run_refresh("analyze", window=(20, 100, 232, 305))           # (no room on the left)
        self.assertEqual(x, 20 + 232 + 4)


class Smaller(unittest.TestCase):
    def test_a_stall_name_items_share(self):
        d = IL.data()
        self.assertIsNotNone(d.number_for("Blessed Suit"))                             # (all with the same slots)
        self.assertIsNone(d.number_for("Not an item at all"))

    def test_a_worn_piece_the_sheets_dont_have(self):
        d = IL.data()
        self.assertIsNone(d.pointed(32139, (-1, -1, 0, 0)))                            # (not worn, nothing on it)
        what = d.pointed(32139, (-1, -1, 32767, 32767, True))
        self.assertEqual((what[0], what[1].name), ("piece", "Steamgal Mask II"))
        self.assertEqual(d.pointed(48032, (-1, -1, 32767, 32767, True))[0], "item")    # (known, nothing on it)

    def test_a_piece_no_one_names_still_counted(self):
        pieces = IL.pieces_of({3: (48032, -1, -1, 0, 0), 4: (999999999, -1, -1, 0, 0)})
        self.assertEqual([p.name for p in pieces], ["Black Lacquered Navy Blue Gusoku", "Item 999999999"])

    def test_the_names_download_waits_after_a_failure(self):
        from imagine_overlay import enchants as EN
        from unittest import mock
        started = []
        with mock.patch.object(EN.threading, "Thread", lambda **k: types.SimpleNamespace(start=lambda: started.append(1))), \
                mock.patch.object(EN.os.path, "getmtime", side_effect=OSError), \
                mock.patch.dict(EN._state, {"names": {}, "loading": False, "failed_at": EN.time.time()}):
            EN.names()
            self.assertEqual(started, [])                                              # (failed just now: waits)
            EN._state["failed_at"] = EN.time.time() - EN.RETRY - 1
            EN.names()
            self.assertEqual(started, [1])

    def test_a_quick_search_and_none_found(self):
        a = AZ.Analyzed(types.SimpleNamespace(pid=1, label=lambda: "Hero", mem=None))
        starts = []
        a._start = lambda: starts.append(1)
        a.holders, a.searched_at = ["A"], AZ.time.monotonic()
        a._look = lambda: {"A": {3: (1, 2, -1, 0, 0)}}
        a.gear(("x",), frozenset({4}))                                                 # (marks no list has)
        self.assertEqual(starts, [1])                                                  # (searched again at once)
        a.gear(("x",), frozenset({4}))
        self.assertEqual(starts, [1])                                                  # (once for that window)
        b = AZ.Analyzed(types.SimpleNamespace(pid=1, label=lambda: "Hero", mem=None))
        b._start = lambda: None
        b.searched_at = AZ.time.monotonic() - 10
        b.changed_at = 0
        b.key = (("x",), frozenset({4}))
        self.assertEqual(b.gear(("x",), frozenset({4})), (AZ.MISSING, None))


def _walk(widget):
    for k in widget.winfo_children():
        yield k
        yield from _walk(k)


def _texts(widget):
    out = []

    def walk(w):
        for k in w.winfo_children():
            try:
                out.append(k.cget("text"))
            except tk.TclError:
                pass
            walk(k)
    walk(widget)
    return out


if __name__ == "__main__":
    unittest.main()
