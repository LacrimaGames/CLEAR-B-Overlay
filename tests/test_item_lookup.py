"""The Item Lookup: its data (the DataTickets sheet), the slots S1/S2/S3, the stats in words, the
search, the tool that makes the data, and where it shows (Tools tab, over the game, on hover)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import tkinter as tk
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from imagine_overlay import item_lookup as IL, theme as T



def search_for(view, text, slot=None):
    """A search typed into `view` and run at once (as the player would, without the typing pause)."""
    view.slot = slot
    view.text.set(text)
    if view.typing is not None:
        view.frame.after_cancel(view.typing)
        view.typing = None
    view.pick_slot(slot)


def item_at(hs, spot):
    """The Item a HoverSlots shows for a Spot (an upgrade's base item, an SI'd piece's own), or None."""
    what = hs.what(spot)
    if what and what[0] in ("si", "piece"):
        return what[1].item
    return what[1] if what and what[0] in ("item", "base") else None

class Words(unittest.TestCase):
    def test_flat_percent_and_last(self):
        self.assertEqual(IL.stat("PDEF(0) +11"), "Phys. Defense +11")
        self.assertEqual(IL.stat("RATE_CLSR(1) +15"), "Close-range Damage +15%")
        self.assertEqual(IL.stat("RATE_CLSR(2) +15"), "Close-range Damage +15% (applied last)")
        self.assertEqual(IL.stat("COOLDOWN_TIME(1) -5"), "Cooldown Time -5%")

    def test_the_codes_named_by_hand(self):
        self.assertEqual(IL.stat("LB_DAMAGE(0) +20"), "Limit Break Damage +20%")        # (flat, but a percentage)
        self.assertEqual(IL.stat("FINAL_CRIT_CHANCE(0) +5"), "Final Crit +5%")
        self.assertEqual(IL.stat("SUMMON_SPEED(0) +50"), "Summoning Speed +50")
        self.assertEqual(IL.stat("MOVE2(1) +10"), "Movement Speed +10%")
        self.assertEqual(IL.stat("RATE_MAG(1) +10"), "Magnetite Gain +10%")
        self.assertEqual(IL.stat("RES_FIRE(0) +20"), "Fire Resistance +20")

    def test_unknown_stays_as_it_is(self):
        self.assertEqual(IL.stat("NEW_THING(0) +3"), "NEW_THING +3")
        self.assertEqual(IL.stat("Something else"), "Something else")

    def test_every_code_in_the_data_has_a_name(self):
        d = IL.data()
        import json
        with open(IL.PATH, encoding="utf-8") as f:
            raw = json.load(f)
        codes = {IL.STAT.match(s).group(1) for v in raw["items"].values() for s in v["s2"] if IL.STAT.match(s)}
        self.assertTrue(codes)
        self.assertEqual(sorted(c for c in codes if c not in IL.WORDS), [])
        self.assertIsNotNone(d)

    def test_headings(self):
        for line in ("Partner's", "To all Party members", "While Digitalized", "When using Fire Skills,",
                     "Against CHAOS enemies,"):
            self.assertTrue(IL.is_heading(line), line)
        for line in ("TA Chance +50%", "Partner's Final Crit +20%", "Spell Incantation -10%"):
            self.assertFalse(IL.is_heading(line), line)


class TheData(unittest.TestCase):
    def setUp(self):
        self.d = IL.data()

    def test_it_is_there(self):
        self.assertGreater(len(self.d.items), 5000)
        self.assertGreater(len(self.d.tickets), 1000)
        self.assertTrue(all(i.name for i in self.d.items.values()))
        self.assertTrue(self.d.source.get("sheet", "").startswith("https://docs.google.com/spreadsheets/"))

    def test_the_slots_as_in_the_sheets(self):
        hat = self.d.items[33314]                     # (the DataTickets sheet's own example: a bridal hat)
        s1, s2, s3 = (hat.slots[k] for k in IL.SLOTS)
        self.assertEqual(s1[0], ("line", "Set: Bridal Hat (Crimson), Bridal Avatar (Crimson), Bridal Shoes (Crimson)"))
        self.assertIn(("head", "While Digitalized,"), s1)
        self.assertIn(("line", "Partner's Limit Break Power +150%"), s1)
        self.assertEqual(sorted(t for _, t in s2), ["Close-range Damage +15%", "Cooldown Time -5%",
                                                    "Long-range Damage +15%", "Magic Damage +15%"])
        self.assertIn(("line", "Partner's Limit Break Power +30%"), s3)
        self.assertEqual(dict(hat.src), {"S1": "snow+game", "S2": "snow", "S3": "snow"})
        self.assertEqual((hat.name, hat.kind), ("Bridal Hat (Crimson)", "Head · M/F"))
        self.assertTrue(hat.places and hat.places[0][0].startswith("EoD"))

    def test_the_snowsheet_fills_what_the_game_files_miss(self):
        gusoku = self.d.items[48032]
        self.assertIn(("line", "Limit Break Cap +5000"), gusoku.slots["S1"])
        self.assertIn(("line", "Final Crit +25%"), gusoku.slots["S1"])
        self.assertIn(("line", "Close-range Damage Taken -13%"), gusoku.slots["S2"])
        shoes = self.d.items[26474]                   # (only the SnowSheet has the upgrades)
        self.assertEqual(shoes.name, "White Shoes + 1")
        self.assertIn(("line", "Limit Break Cap +1500"), shoes.slots["S1"])
        crown = self.d.items[33320]                   # (an English name for a Japanese one)
        self.assertEqual((crown.name, crown.other), ("Demonic Crown of Judgment", "裁きの魔冠"))

    def test_search_in_one_slot(self):
        found = self.d.search("limit break power +150", "S1")
        self.assertTrue(found)
        self.assertTrue(all("Limit Break Power +150%" in line for _, line in found))
        self.assertIn(33314, [i.number for i, _ in self.d.search("limit break power +30", "S3", most=10 ** 6)])
        self.assertNotIn(33314, [i.number for i, _ in self.d.search("limit break power +30", "S2", most=10 ** 6)])

    def test_search_a_name_or_a_number(self):
        found = self.d.search("Blessed Suit")
        self.assertTrue(found and found[0][0].name == "Blessed Suit" and found[0][1] == "")
        self.assertEqual(self.d.search("6109")[0][0].number, 6109)
        self.assertEqual(self.d.search("Blessed Suit", "S2"), [])          # (one slot: its lines only)
        self.assertEqual(self.d.search("   "), [])

    def test_at_most_and_the_count(self):
        self.assertEqual(len(self.d.search("defense")), IL.MOST)
        self.assertGreater(self.d.count("defense"), IL.MOST)

    def test_where_it_drops_and_one_stat_by_two_names(self):
        found = self.d.search("Abaddon")
        self.assertTrue(found and all(line.startswith("Drops: ") or line == "" for _, line in found))
        self.assertIn(48032, [i.number for i, _ in self.d.search("dark babel door - 666", most=10 ** 6)])   # (its plate)
        power = {i.number for i, _ in self.d.search("Limit Break Power", "S2", most=10 ** 6)}
        damage = {i.number for i, _ in self.d.search("Limit Break Damage", "S2", most=10 ** 6)}
        self.assertEqual(power, damage)

    def test_pointing_at_a_ticket_or_an_upgrade(self):
        self.assertEqual(self.d.pointed(48032), ("item", self.d.items[48032]))
        self.assertEqual(self.d.pointed(27725), ("ticket", 27725))         # (Kuroe Visor DT)
        sets = IL.set_bonuses(27769)                                      # (the Gusoku's own ticket)
        self.assertTrue(sets and any("Limit Break Cap +5000" == t for _, t in sets[0][1]))
        d = IL.Data({"items": {"1": {"n": "Plain Ring", "s2": ["STR(0) +1"]}}},
                    {"1": "Plain Ring", "2": "Plain Ring +3", "3": "Other Ring +1"})
        kind, base, name = d.pointed(2)
        self.assertEqual((kind, base.number, name), ("base", 1, "Plain Ring +3"))
        self.assertIsNone(d.pointed(3))
        self.assertIsNone(d.pointed(4))

    def test_the_games_english_name_where_the_sheet_has_none(self):
        item = IL.Item(1, {"n": "アビスローブ・アサルト"}, "Abyss Robe (Assault)")
        self.assertEqual((item.name, item.other), ("Abyss Robe (Assault)", "アビスローブ・アサルト"))
        item = IL.Item(2, {"n": "Blessed Suit"}, "Something Else")
        self.assertEqual((item.name, item.other), ("Blessed Suit", "Something Else"))   # (as the game names it)


class TheTool(unittest.TestCase):
    CSV = ("Ticket ID,Ticket Name,Item ID,Quantity,Item ID,Quantity\n"
           "End of example. Ticket data starts here:,,,,,\n"
           ",,,,,\n"
           "657,[Voucher (Test)],6109,1,3640,2\n"
           ",,[Blessed Suit],,[Novio Ring],\n"
           ",Test Set (M),,\"Set equipment items:\n[Blessed Suit]\n[Novio Ring]\nLuck +3\",,\n"
           ",,,PDEF(0) +11,,MP_MAX(0) +10\n"
           ",,,,,Spell Incantation -10%\n"
           ",,4132,1,,\n"
           ",,[Blessed Tiara],,,\n"
           ",Test Set (F),,,,\n"
           ",,,PDEF(0) +3,,\n"
           ",,,,,\n")

    def test_parse(self):
        import update_item_lookup as U
        items, tickets = U.parse(self.CSV)
        self.assertEqual(set(items), {"6109", "3640", "4132"})
        self.assertEqual(items["6109"]["s1"], ["Set equipment items:", "[Blessed Suit]", "[Novio Ring]", "Luck +3"])
        self.assertEqual(items["6109"]["s2"], ["PDEF(0) +11"])
        self.assertEqual(items["3640"]["s3"], ["Spell Incantation -10%"])
        self.assertEqual(items["4132"]["t"], [657])
        self.assertEqual(tickets["657"]["n"], "Voucher (Test)")
        self.assertEqual(tickets["657"]["c"], [["Test Set (M)", [[6109, 1], [3640, 2]]], ["Test Set (F)", [[4132, 1]]]])

    def test_the_build_ships_it(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "tools", "build_exe.py"), encoding="utf-8") as f:
            self.assertIn("assets/items", f.read())


class TheSnowSheet(unittest.TestCase):
    def test_pieces(self):
        import snowsheet as S
        self.assertEqual(S.piece("Earring"), "Earring")
        self.assertEqual(S.piece("2-Hand / Slash"), "Weapon")
        self.assertEqual(S.piece("Comp"), "COMP")
        self.assertEqual(S.piece("", "Force Boots (Black)"), "Shoes")
        self.assertEqual(S.piece("", "スプラッタブーツ"), "Shoes")
        self.assertEqual(S.piece("", "Novio Ring+1"), "Ring")
        self.assertEqual(S.piece("", "Sacred Fire Earrings"), "Earring")
        self.assertEqual(S.piece("", "Nekomata's Tail"), "")               # (not known: only under Any)
        self.assertEqual(S.piece("", "Bridal Hat Coat"), "")               # (two pieces: not a guess)
        self.assertEqual(set(S.PIECES), set(IL.PIECES))

    def test_its_words(self):
        import snowsheet as S
        self.assertEqual(S.words("Damage: +8%"), ["Close-range Damage +8%", "Long-range Damage +8%", "Magic Damage +8%"])
        self.assertEqual(S.words("Partner's CLS-R, LNG-R, Spell: +10"),
                         ["Partner's Close-range Attack +10", "Partner's Long-range Attack +10", "Partner's Spell Attack +10"])
        self.assertEqual(S.words("LB Cap: +5000"), ["Limit Break Cap +5000"])
        self.assertEqual(S.words("Cooldown: -30%"), ["Cooldown Time -30%"])
        self.assertEqual(S.words("Set Bonus:"), ["Set Bonus:"])

    def row(self, **kw):
        base = {"tab": "Dark Babel", "plate": "Abyss Tower - Alice", "dt": ["Test DT", "Drops as items."],
                "dt_id": 900, "sub": [], "sub_id": None, "names": ["Test Coat"], "id": None, "type": "Top",
                "mf": "M/F", "s1": [], "s2": [], "s3": []}
        base.update(kw)
        return base

    def test_merge_its_slots_win(self):
        import snowsheet as S
        items = {"10": {"n": "Test Coat", "s1": ["Set equipment items:", "[Test Coat]", "Luck +1"],
                        "s2": ["PDEF(0) +5", "RATE_CLSR(1) +3"], "s3": ["Old effect +1"], "t": [900]}}
        tickets = {"900": {"n": "Test DT", "c": [["", [[10, 1]]]]}}
        rows = [self.row(s1=["Set Bonus:", "LB Cap: +500"], s2=["Damage: +5%"])]
        out, matched = S.merge(items, tickets, rows, {"10": "Test Coat"})
        coat = out["10"]
        self.assertEqual(matched[0]["how"], "name")
        self.assertEqual(coat["s1"], ["Set equipment items:", "[Test Coat]", "Set Bonus:", "Limit Break Cap +500"])
        self.assertEqual(coat["s2"], ["PDEF(0) +5", "Close-range Damage +5%", "Long-range Damage +5%", "Magic Damage +5%"])
        self.assertEqual(coat["s3"], ["Old effect +1"])                   # (the SnowSheet has none: kept)
        self.assertEqual(coat["src"], {"s1": "snow+game", "s2": "snow+game"})
        self.assertEqual(coat["from"], [["Dark Babel · Abyss Tower - Alice · Test DT", ["Drops as items."]]])
        self.assertEqual(items["10"]["s3"], ["Old effect +1"])            # (the input left as it was)

    def test_matching(self):
        import snowsheet as S
        items = {"10": {"n": "テストコート", "s1": [], "s2": [], "s3": [], "t": [900]},
                 "11": {"n": "Test Boots", "s1": [], "s2": [], "s3": [], "t": [900]}}
        tickets = {"900": {"n": "Test DT", "c": [["", [[10, 1], [11, 1]]]]}}
        game = {"10": "テストコート", "11": "Test Boots", "12": "Something", "13": "Test Hat +2", "14": "Wrong"}
        rows = [self.row(names=["Test Coat"]),                       # (the one item left in its ticket)
                self.row(names=["Test Boot"], type="Shoes"),          # (a near spelling)
                self.row(names=["Test Hat +2"], dt=[], dt_id=None),   # (its name)
                self.row(names=["Wrong"], id=12, dt=[], dt_id=None),  # (Item ID and name: two items)
                self.row(names=["Nothing Like It"], dt=[], dt_id=None)]
        hows = [(x["how"], x["ids"]) for x in S.match(rows, items, tickets, game)]
        self.assertEqual(hows, [("ticket-left", [10]), ("ticket-near", [11]), ("name", [13]),
                                ("conflict", []), ("unmatched", [])])

    def test_a_plate_heading_in_any_column_and_two_ids(self):
        import snowsheet as S
        cells = {(1, 1): "Data Ticket Name", (4, 1): "Item"}
        for c in range(1, 10):
            cells[(c, 2)] = "Dark Babel Door - 666: Abaddon"        # (merged across the row)
        cells.update({(2, 3): "Test DT\nItem ID: 900", (4, 3): "Test Ring\nItem ID: 22174, 22175",
                      (5, 3): "Ring", (7, 3): "Luck: +3"})
        orig = S.sheets
        S.sheets = lambda path: [("Dark Babel", cells)]
        try:
            rows = S.rows("x")
        finally:
            S.sheets = orig
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["plate"], rows[0]["id"], rows[0]["more_ids"]),
                         ("Dark Babel Door - 666: Abaddon", 22174, [22175]))

    def test_the_kept_rows_are_there(self):
        import json
        with open(os.path.join(os.path.dirname(__file__), "..", "tools", "snowsheet_rows.json"), encoding="utf-8") as f:
            kept = json.load(f)
        self.assertGreater(len(kept["rows"]), 2000)
        self.assertTrue(kept["taken"])


class WhereItShows(unittest.TestCase):
    def test_quick_settings(self):
        from imagine_overlay import app as A
        from imagine_overlay.buffs import overlay as OV
        self.assertEqual(OV.TITLES["lookup"], "Item Lookup")
        self.assertEqual([k for k, *_ in OV.SIZES["lookup"]], ["lookup_width", "lookup_text", "lookup_rows"])
        for key, *_ in OV.SIZES["lookup"]:
            self.assertIn(key, A.CHARACTER_DEFAULTS)
        for key, _ in OV.SWITCHES["lookup"]:
            self.assertIn(key, OV.GLOBAL_SWITCHES)            # (for every character: the app's settings)
            self.assertIs(A.GLOBAL_DEFAULTS[key], key != "lookup_point_own")   # (your own items: off first)
        self.assertEqual(OV.OFF_FIRST, {"lookup_point_own"})
        self.assertNotIn("lookup", OV.BUFF_KINDS)              # (no Choose buffs: it shows no buffs)
        self.assertIn("lookup", OV.HINTS)

    def test_tab_hotkey_and_tour(self):
        from imagine_overlay import app as A, hotkeys as HK, whatsnew as WN
        self.assertIn(("lookup", "Item Lookup"), A.App.TOOL_TABS)
        keys = {a: k for a, _, k in HK.ACTIONS}
        self.assertEqual(keys["lookup"][2], "Ctrl+I")
        self.assertEqual(keys["lookup_open"][2], "Ctrl+O")
        self.assertEqual(sum(1 for k in keys.values() if k and k[:2] == keys["lookup_open"][:2]), 1)
        self.assertTrue(callable(getattr(A.App, "open_ticket", None)))
        self.assertEqual(sum(1 for k in keys.values() if k and k[:2] == keys["lookup"][:2]), 1)   # (taken by nothing else)
        self.assertNotIn("lookup", HK.OFFERED_BEFORE)          # (offered once to settings from before)
        spots = [s for st in WN.STEPS if st[0] == "1.22.0" for s in st[2]]
        self.assertIn("lookup", spots)
        self.assertIn("lookup_game", spots)
        self.assertIn("lookup_si", spots)
        self.assertTrue(callable(getattr(A.App, "open_fused", None)))
        import inspect
        self.assertIn("pointed_target()", inspect.getsource(A.App._hotkey))     # (Ctrl+O: a ticket or an SI'd item)
        for spot in spots:
            self.assertIn(spot, WN.SPOTS)


class Widgets(unittest.TestCase):
    def setUp(self):
        IL.data()                                       # (read now: no thread to wait for)
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        T.setup(self.root)

    def test_the_view(self):
        view = IL.LookupView(self.root, compact=True, rows=5)
        search_for(view, "Limit Break Power +150", "S1")
        self.assertTrue(view.found)
        self.assertEqual(view.tree.selection(), ("0",))
        self.assertIn("in S1", view.count.cget("text"))
        view.show_item(33314)
        view.show_ticket(view.data.items[33314].tickets[0])
        search_for(view, "", None)
        self.assertEqual(view.found, [])

    def test_the_panel_sizes_and_place(self):
        from imagine_overlay import app as A
        char = dict(A.CHARACTER_DEFAULTS)
        app = types.SimpleNamespace(root=self.root, settings={}, char_settings=lambda n=None: char,
                                    save_settings=lambda: None)
        panel = IL.LookupPanel(app, types.SimpleNamespace(name="Hero", hwnd=0, buffs=None))
        self.assertEqual(panel.sizes(), (440, 9, 6))
        char.update(lookup_width=520, lookup_text=11, lookup_rows=8)
        self.assertEqual(panel.sizes(), (520, 11, 8))
        self.assertFalse(panel.wanted())
        panel.toggle()
        self.assertTrue(panel.wanted())
        panel.toggle()
        self.assertFalse(panel.wanted())

    def test_pointing_only_at_what_it_knows(self):
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        self.assertIsNone(item_at(hs, None))
        self.assertIsNone(hs.what(types.SimpleNamespace(item=999999999)))
        self.assertEqual(item_at(hs, types.SimpleNamespace(item=6109)).name, "Blessed Suit")
        self.assertEqual(hs.what(types.SimpleNamespace(item=27725)), ("ticket", 27725))

    def test_pointing_in_a_stall(self):
        from imagine_overlay import hover_prices as HP
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        hs.pointed = types.SimpleNamespace(at=lambda point: None)
        hs.stall_cells = [((10, 10, 100, 40), 48032, None, (0, 0, 300, 400))]
        spot = hs.at((20, 20))
        self.assertIsInstance(spot, HP.Spot)
        self.assertEqual((spot.item, spot.window), (48032, (0, 0, 300, 400)))
        self.assertIsNone(hs.at((500, 500)))

    def test_a_ticket_in_full_in_the_app(self):
        self.assertEqual(IL.choice_name("男/黒漆鎧アバターセット", 0), "♂ Male")
        self.assertEqual(IL.choice_name("女/Test Set", 1), "♀ Female · Test Set")
        self.assertEqual(IL.choice_name("", 2), "Choice 3")
        parent = tk.Frame(self.root)
        holder = IL.draw_ticket_full(parent, 27769, IL.fonts(9), from_game=True)
        texts = []

        def walk(w):
            for k in w.winfo_children():
                try:
                    texts.append(k.cget("text"))
                except tk.TclError:
                    pass
                walk(k)
        walk(holder)
        self.assertIn("Black Lacquered Armor Set DT", texts)
        self.assertIn("Opened from the game: every piece and its stats", texts)
        self.assertIn("♂ Male  ·  2 pieces", texts)
        self.assertIn("Limit Break Cap +5000", texts)                   # (the set bonus, once)
        self.assertEqual(texts.count("Limit Break Cap +5000"), 1)
        self.assertIn("Close-range Damage Taken -13%", texts)           # (the Gusoku's stats)
        self.assertIn("Close-range Damage Taken -7%", texts)            # (the Armguards')

    def test_the_label_holds_a_ticket_on_the_way_to_its_button(self):
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        hs.top, hs.visible, hs.held, hs.other, hs.spot, hs.label_at = None, True, 27769, None, None, None
        spots = {"ticket": types.SimpleNamespace(item=27769), "item": types.SimpleNamespace(item=48032)}
        now = [100.0]
        hs.point = (5, 5)
        hs.at = lambda point: spots.get(hs.on)
        hs._pointer_on_label = lambda: hs.on in ("label", "button")
        hs._pointer_on_button = lambda: hs.on == "button"
        hs._cursor = lambda: hs.point
        import imagine_overlay.hover_prices as HP
        orig_pointer = HP.pointer_on
        HP.pointer_on = lambda client: (0, 0)
        import time as real_time
        orig = real_time.monotonic
        real_time.monotonic = lambda: now[0]
        hs.client = None

        def hold():
            hs.held, hs.other, hs.label_at = 27769, None, None
        try:
            hs.on = "item"                                               # (crossing another item)
            self.assertTrue(hs.wanted())
            now[0] += 0.2
            self.assertTrue(hs.wanted())
            self.assertEqual(hs.held, 27769)
            hs.on = "label"                                              # (reached the label, moving)
            for _ in range(5):
                now[0] += 0.5
                hs.point = (hs.point[0] + 3, 5)
                self.assertTrue(hs.wanted())
            self.assertEqual(hs.held, 27769)
            now[0] += 1.1                                                # (resting on it, off the button)
            self.assertTrue(hs.wanted())                                 # (the short wait off any item)
            now[0] += 0.4
            self.assertFalse(hs.wanted())
            self.assertIsNone(hs.held)
            hold()
            hs.on = "button"                                             # (on its button: stays)
            now[0] += 30
            self.assertTrue(hs.wanted())
            self.assertEqual(hs.held, 27769)
            hs.on = None                                                 # (off everything)
            self.assertTrue(hs.wanted())
            now[0] += 0.35
            self.assertFalse(hs.wanted())
            self.assertIsNone(hs.held)
            hold()                                                       # (resting on another item)
            hs.on = "item"
            self.assertTrue(hs.wanted())
            now[0] += 0.3
            self.assertTrue(hs.wanted())
            self.assertIsNone(hs.held)
            self.assertEqual(hs.spot.item, 48032)
        finally:
            real_time.monotonic = orig
            HP.pointer_on = orig_pointer

    def test_a_label_too_tall_for_the_game_window(self):
        top = tk.Toplevel(self.root)
        top.withdraw()
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        hs.top = top
        hs.body = tk.Frame(top, bg=T.CARD)
        hs.body.pack()
        fused = IL.data().fused(48032, 48038, 23995)
        for what in (("si", fused), ("ticket", 27769), ("item", IL.data().items[48032])):
            hs._layout(what, 9, 5000)                                    # (room enough: one column)
            self.assertIsNone(hs.columns)
            top.update_idletasks()
            tall = top.winfo_reqheight()
            hs._layout(what, 9, int(tall * 0.8))                          # (two columns fit)
            self.assertIsNotNone(hs.columns)
            top.update_idletasks()
            self.assertLessEqual(top.winfo_reqheight(), int(tall * 0.8))
            self.assertFalse(any("more line" in t for t in _texts(hs.body)))
            hs._layout(what, 9, 260)                                      # (still too tall: lines left out)
            top.update_idletasks()
            self.assertLessEqual(top.winfo_reqheight(), 260)
            notes = [t for t in _texts(hs.body) if "more line" in t]
            self.assertTrue(notes)
            self.assertTrue(all(("Ctrl+O shows all" if what[0] != "item" else "Tools, Item Lookup") in t for t in notes))
        texts = _texts(hs.body)
        self.assertNotIn("Show All SI’d Items in the App", texts)        # (an item: no button)

    def test_the_data_read_on_a_thread(self):
        kept, loading = list(IL._DATA), list(IL._LOADING)
        IL._DATA.clear()
        IL._LOADING.clear()
        try:
            self.assertFalse(IL.ready())
            view = IL.LookupView(self.root, rows=5)
            self.assertIsNone(view.data)
            self.assertEqual(view.count.cget("text"), "Loading items…")
            view.text.set("Gusoku")
            hs = IL.HoverSlots.__new__(IL.HoverSlots)
            self.assertIsNone(hs.what(types.SimpleNamespace(item=48032)))     # (not yet: nothing shown)
            IL._LOADING[0].join(30)
            self.assertTrue(IL.ready())
            for _ in range(50):
                self.root.update()
                if view.data is not None:
                    break
                __import__("time").sleep(0.05)
            self.assertIsNotNone(view.data)
            self.assertTrue(view.found)                                       # (the search typed meanwhile)
        finally:
            IL._DATA[:] = kept
            IL._LOADING[:] = loading

    def test_fonts_made_once_per_size(self):
        self.assertIs(IL.fonts(9), IL.fonts(9))
        self.assertIsNot(IL.fonts(9), IL.fonts(10))

    def test_the_piece_filter(self):
        d = IL.data()
        rings = d.search("Limit Break Cap", "S1", most=10 ** 6, piece="Ring")
        self.assertTrue(rings and all(item.piece == "Ring" for item, _ in rings))
        every = d.search("Limit Break Cap", "S1", most=10 ** 6)
        self.assertLess(len(rings), len(every))
        found, total = d.search_counted("", piece="Earring")           # (a piece, no text: all of it)
        self.assertGreater(total, 100)
        self.assertTrue(all(line == "" and item.piece == "Earring" for item, line in found))
        self.assertEqual(d.items[48032].piece, "Top")
        view = IL.LookupView(self.root, rows=5)
        search_for(view, "Limit Break Damage", "S2")
        everything = len(view.found)
        view.pick_piece("Earring")
        self.assertTrue(0 < len(view.found) < everything)
        self.assertIn("in S2 · Earring", view.count.cget("text"))
        self.assertEqual(view.piece_labels["Earring"].cget("bg"), T.ACCENT_SOFT)
        panel = IL.LookupView(self.root, compact=True, rows=5)
        self.assertEqual(panel.piece_box.get(), "Any")
        panel.pick_piece("Ring")
        self.assertEqual(panel.piece_box.get(), "Ring")
        self.assertTrue(panel.found and all(i.piece == "Ring" for i, _ in panel.found))

    def test_one_pass_search_and_count(self):
        d = IL.data()
        found, total = d.search_counted("ring")
        self.assertEqual(len(found), IL.MOST)
        self.assertGreater(total, IL.MOST)
        self.assertEqual(total, d.count("ring"))
        self.assertEqual(d.search_counted(""), ([], 0))

    def test_drawing_the_label(self):
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        hs.body = tk.Frame(self.root)
        for what in (("item", IL.data().items[48032]), ("ticket", 27725), ("ticket", 657),
                     ("base", IL.data().items[6109], "Blessed Suit +1")):
            hs._draw(what, 9)
            self.assertTrue(hs.body.winfo_children())

    def test_drawing_an_sid_piece_and_all_of_them(self):
        d = IL.data()
        gusoku, ring = d.fused(48032, 48038, 23995, "Bag", True), d.fused(22226, 22148, 22226, "Gear")
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        hs.body = tk.Frame(self.root)
        hs._draw(("si", gusoku), 9)
        texts = _texts(hs.body)
        self.assertIn("from Jinshi's Uniform (Another)", texts)
        self.assertIn("from Magician's Robe (Black)", texts)
        self.assertIn("its own", texts)                                       # (S1)
        self.assertIn("SI’d: S2 and S3 inherited from other items", texts)
        self.assertIn("Close-range Damage +21%", texts)                       # (the Uniform's S2)
        self.assertIn("Limit Break Cap +5000", texts)                         # (its own S1)
        self.assertNotIn("Cooldown Time -30%", texts)                         # (its own S2: replaced)
        self.assertIn("Show All SI’d Items in the App", texts)
        parent = tk.Frame(self.root)
        IL.draw_fused_list(parent, [ring, gusoku], IL.fonts(9), who="Hero", note="1 box not opened",
                           pointed=gusoku.key)
        texts = _texts(parent)
        self.assertIn("SI'd items · Hero", texts)
        self.assertIn("2 found", texts)
        self.assertIn("1 box not opened", texts)
        self.assertEqual(texts.count("the one you hovered over"), 1)
        self.assertLess(texts.index("Black Lacquered Navy Blue Gusoku"), texts.index(ring.name))   # (first)
        self.assertTrue(any("Bag · worn" in t for t in texts))
        self.assertTrue(any("Gear" in t.split("   ") for t in texts))         # (the box it is in)

    def test_the_page_lists_a_characters_sid_items(self):
        from imagine_overlay import app as A
        char = dict(A.CHARACTER_DEFAULTS, depository_boxes=["Gear", "Rings"])
        app = types.SimpleNamespace(root=self.root, settings=dict(A.GLOBAL_DEFAULTS), save_settings=lambda: None,
                                    current="Hero", char_settings=lambda n=None: char, settings_changed=lambda: None)
        app._section = lambda parent, title, sub=None: A.App._section(app, parent, title, sub)
        from imagine_overlay import equip as E
        bag = {0: E.Piece(0, 48032, 7, worn=True, special=23995, stats=48038), 1: E.Piece(1, 48038, 8),
               2: E.Piece(2, 799, 9, count=5)}
        post = types.SimpleNamespace(boxes_state=lambda full=False, si=False: (
            [[(3, 22226, 1, 0, 32767, 22148, 22226)], [(0, 37304, 1, 0, 0, 37252, 37238)]], [True, False]))
        client = types.SimpleNamespace(name="Hero", label=lambda: "Hero", shared_pointed=types.SimpleNamespace(
            bag=lambda: bag), prices=types.SimpleNamespace(post=post))
        app._client_of = lambda name: client if name == "Hero" else None
        pieces, note = IL.read_fused(app, client, char["depository_boxes"])
        self.assertEqual([(p.number, p.where, p.worn) for p in pieces], [(48032, "Bag", True), (22226, "Gear", False)])
        self.assertIn("1 box not yet opened during this game session", note)        # (Rings: not loaded)
        page = IL.LookupPage(app, self.root)
        page.show_fused()                                                     # (its button: Hero's)
        texts = _texts(page.view.details)
        self.assertIn("SI'd items · Hero", texts)
        self.assertIn("2 found", texts)
        self.assertIn("from Ring License (Partner)", texts)
        page.show_fused(client, pieces[1])
        self.assertEqual(_texts(page.view.details).count("the one you hovered over"), 1)
        app.current = "Someone"
        page.show_fused()
        self.assertTrue(any("is not logged in" in t for t in _texts(page.view.details)))
        self.assertEqual(page.si_button.cget("text"), "Show My Current Gear")
        app.current = "Hero"
        page.si_button.invoke()                                               # (what Hero wears)
        texts = _texts(page.view.details)
        self.assertIn("Showing Hero's gear set", texts)
        self.assertIn("Currently equipped · Hero", texts)
        self.assertIn("1 found", texts)
        self.assertIn("Black Lacquered Navy Blue Gusoku", texts)
        self.assertNotIn("Ring License (Partner)", texts)                      # (in the bag, not worn)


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


class SIdItems(unittest.TestCase):
    """An SI'd piece (other pieces of its kind fused into it): which piece its S2 and S3 come from,
    read from its record (S2's at +56, S3's at +60; -1: its own)."""

    def setUp(self):
        self.d = IL.data()

    def test_its_slots_as_they_are(self):
        f = self.d.fused(48032, 48038, 23995)
        self.assertEqual(f.fused_slots(), ["S2", "S3"])
        self.assertEqual(f.slots["S1"][0], None)
        self.assertEqual(f.slots["S1"][2], self.d.items[48032].slots["S1"])
        self.assertEqual(f.slots["S2"][:2], (48038, "Jinshi's Uniform (Another)"))
        self.assertEqual(f.slots["S2"][2], self.d.items[48038].slots["S2"])
        self.assertEqual(f.slots["S3"][2], self.d.items[23995].slots["S3"])
        self.assertEqual(f.key, (48032, None, 48038, 23995, 0, 0))

    def test_only_one_slot_fused(self):
        f = self.d.fused(22226, 22148, 22226)                # (S3 its own number: kept)
        self.assertEqual(f.fused_slots(), ["S2"])
        self.assertEqual(f.slots["S3"][2], self.d.items[22226].slots["S3"])

    def test_not_sid(self):
        for stats, special in ((-1, -1), (0, 0), (48032, -1), (-1, 48032)):
            self.assertIsNone(self.d.fused(48032, stats, special))
        self.assertIsNone(self.d.fused(999999999, 48038, -1))           # (an item no one names)
        self.assertIsNone(self.d.fused(27725, 48038, -1))               # (a ticket)

    def test_a_source_it_doesnt_know(self):
        f = self.d.fused(48032, 999999999, -1)
        self.assertEqual(f.slots["S2"], (999999999, "Item 999999999", None))

    def test_pointed_at(self):
        self.assertEqual(self.d.pointed(48032, (48038, 23995))[0], "si")
        self.assertEqual(self.d.pointed(48032, (-1, -1))[0], "item")
        self.assertEqual(self.d.pointed(48032)[0], "item")
        self.assertEqual(self.d.pointed(27725, (5, 6)), ("ticket", 27725))
        hs = IL.HoverSlots.__new__(IL.HoverSlots)
        spot = types.SimpleNamespace(item=48032, si=(48038, 23995))
        self.assertEqual(hs.what(spot)[0], "si")
        self.assertEqual(item_at(hs, spot).number, 48032)
        hs.visible, hs.held, hs.held_what = True, 48032, hs.what(spot)
        hs.find = lambda: None
        hs.at = lambda point: None
        hs.client = None
        import imagine_overlay.hover_prices as HP
        orig = HP.pointer_on
        HP.pointer_on = lambda client: None
        try:
            self.assertEqual(hs.pointed_target()[0], "si")              # (the one the label holds)
            self.assertNotEqual(hs.pointed_target()[0], "ticket")
        finally:
            HP.pointer_on = orig

    def test_read_from_the_bag_and_the_boxes(self):
        import struct
        from imagine_overlay import bazaar as BZ, equip as E
        self.assertEqual((E.STATS_AT, E.SPECIAL_AT), (BZ.SI_STATS_AT, BZ.SI_SPECIAL_AT))
        raw = bytearray(struct.pack("<5I", 3, 0, 3, 48032, 77)) + bytearray(E.SPECIAL_AT + 4 - 20)
        struct.pack_into("<H", raw, E.RECORD_COUNT, 1)
        struct.pack_into("<2i", raw, E.STATS_AT, 48038, 23995)

        class Mem:
            def read(self, address, size, *rest):
                return bytes(raw[address - 1000:address - 1000 + size])

        mem = Mem()

        class Reads:
            def inventory(self):
                mem.read(1008, 20)
                return {3: (48032, 1)}
        piece = E.read_bag(Reads(), mem)[3]
        self.assertEqual((piece.stats, piece.special), (48038, 23995))
        # a box's tree: its head (nil flag), the root node with its record at RECORD_AT
        node = bytearray(BZ.RECORD_AT + BZ.SI_SPECIAL_AT + 4)
        struct.pack_into("<4I", node, BZ.RECORD_AT, 2, 0, 2, 22226)
        struct.pack_into("<H", node, BZ.RECORD_AT + BZ.COUNT_AT, 1)
        struct.pack_into("<2i", node, BZ.RECORD_AT + BZ.SI_STATS_AT, 22148, 22226)
        head = bytearray(max(BZ.RD.ITEM_NIL + 1, 8))
        head[BZ.RD.ITEM_NIL] = 1
        struct.pack_into("<I", head, 4, 5000)
        blocks = {100: bytes(head), 5000: bytes(node)}

        class TreeMem:
            def read(self, address, size, *rest):
                for at, b in blocks.items():
                    if at <= address < at + len(b):
                        return b[address - at:address - at + size]
                return bytes(size)
        self.assertEqual(BZ.walk_items(TreeMem(), 100, 1, 50), [(2, 22226, 1)])
        self.assertEqual(BZ.walk_items(TreeMem(), 100, 1, 50, si=True), [(2, 22226, 1, 22148, 22226)])


if __name__ == "__main__":
    unittest.main()
