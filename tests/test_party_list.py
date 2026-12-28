"""The party frames beside the game's own party list (party_list.py, overlays/frames.py)."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import struct
import types
import unittest

from imagine_overlay import party_list as PL


class FakeClient:
    """A client whose game shows a party list with the given rows: [(name, (x, y, w, h))]."""

    def __init__(self, rows, shown=True):
        self.objs, self.mem_bytes = {}, {}
        self.list_obj = self._obj(PL.LIST_CLASS, (0, 100, 162, 37 * len(rows)), shown)
        kids = []
        for i, (name, rect) in enumerate(rows):
            row = self._obj(PL.ROW_CLASS, rect)
            label = self._obj(PL.NAME_CLASS, (rect[0] + 40, rect[1] + 3, 96, 12))
            picture = self._obj(PL.DEMON_CLASS, (rect[0], rect[1] + 2, 37, 37))
            button = self._obj(PL.DEMON_CLASS, (rect[0] + 148, rect[1] + 3, 12, 12))   # a small button
            self.children[row] = [label, picture, button]
            kids.append(row)
            a, text = 0x5000 + i * 0x100, 0x9000 + i * 0x100
            self.mem_bytes[label + PL.NAME_LABEL_AT] = struct.pack("<I", a)
            self.mem_bytes[a + PL.NAME_TEXT_AT] = struct.pack("<I", text)
            self.mem_bytes[text] = struct.pack("<I", len(name)) + name.encode("utf-16-le")
        self.children[self.list_obj] = kids
        self.reads = types.SimpleNamespace(
            find_control=lambda n: self.list_obj if n == 7 else None,
            children=lambda o: self.children.get(o, []),
            shown=lambda o: self.objs[o][2])
        self.gui = types.SimpleNamespace(describe=lambda o: f"{o:#x} (class {self.objs[o][0]:#x}) at",
                                         geometry=lambda o: (self.objs[o][1], None))
        self.mem = types.SimpleNamespace(read=self._read)

    children = None

    def _obj(self, cls, rect, shown=True):
        if self.children is None:
            self.children = {}
        o = 0x1000 + 0x10 * len(self.objs)
        self.objs[o] = (cls, rect, shown)
        return o

    def _read(self, at, size):
        for start, data in self.mem_bytes.items():
            if start <= at < start + len(data):
                return data[at - start:at - start + size]
        raise OSError("unreadable")


def party_list(client):
    pl = PL.PartyList(client)
    PL.S.controls = lambda g: iter([(7, client.list_obj)])
    return pl


class ReadingTheGamesPartyList(unittest.TestCase):
    def setUp(self):
        real = PL.S.controls
        self.addCleanup(setattr, PL.S, "controls", real)

    def test_rows_top_to_bottom_with_their_names_and_demon_pictures(self):
        c = FakeClient([("Friend", (0, 137, 162, 37)), ("Ally", (0, 100, 162, 37))])
        rows = party_list(c).rows()
        self.assertEqual([r.name for r in rows], ["Ally", "Friend"])
        self.assertEqual(rows[0].rect, (0, 100, 162, 37))
        self.assertEqual(rows[0].demon, (0, 102, 37, 37))       # the picture, not the 12x12 button

    def test_a_hidden_list_has_no_rows(self):
        c = FakeClient([("Ally", (0, 100, 162, 37))], shown=False)
        self.assertEqual(party_list(c).rows(), [])

    def test_its_number_is_kept_and_a_missing_list_isnt_searched_every_time(self):
        c = FakeClient([("Ally", (0, 100, 162, 37))])
        pl = party_list(c)
        pl.rows()
        self.assertEqual(pl.number, 7)
        searched = []
        PL.S.controls = lambda g: searched.append(1) or iter(())
        c.reads.find_control = lambda n: None                 # gone (a re-login)
        self.assertEqual(pl.rows(), [])
        self.assertEqual(pl.rows(), [])
        self.assertLessEqual(len(searched), 1)

    def test_a_name_that_cant_be_read_skips_the_row(self):
        c = FakeClient([("Ally", (0, 100, 162, 37)), ("Friend", (0, 137, 162, 37))])
        label = c.children[c.children[c.list_obj][0]][0]
        del c.mem_bytes[label + PL.NAME_LABEL_AT]
        self.assertEqual([r.name for r in party_list(c).rows()], ["Friend"])


class TheStripBesideIt(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from imagine_overlay import theme as T
        from imagine_overlay.overlays import frames as F
        from imagine_overlay.world import Unit
        self.F, self.Unit = F, Unit
        self.root = tk.Tk()
        self.root.withdraw()
        T.setup(self.root)
        self.addCleanup(self.root.destroy)
        self.s = {"party_enabled": True, "party_beside": True, "party_demons": True, "party_debuffs": False,
                  "buff_watch_party": [], "off_party": "none", "buff_show_off": [], "party_position": [],
                  "party_width": 200, "party_icon": 20, "party_text": 9}
        app = types.SimpleNamespace(root=self.root, is_debuff=lambda sid: False, status_table=lambda: {},
                                    icon_for=lambda *a, **k: "")
        client = types.SimpleNamespace(hwnd=1, label=lambda: "Hero")
        overlay = types.SimpleNamespace(app=app, client=client, settings=lambda: self.s, unlocked=False,
                                        watch_focus=lambda w: None)
        self.pf = F.PartyFrames(overlay)
        self.addCleanup(self.pf.close)

    def test_beside_the_list_it_has_no_header_and_follows_the_rows(self):
        pf, Unit = self.pf, self.Unit
        members = [Unit(1, "Ally", effects={}, demon=Unit(2, "Pixie", hp=5, max_hp=10, effects={})),
                   Unit(3, "Friend", effects=None)]
        pf.members = members
        pf.rows = [(PL.Row("Ally", (-2, 112, 162, 37)), members[0]), (PL.Row("Friend", (-2, 149, 162, 37)), members[1])]
        self.assertFalse(pf.header)
        self.assertTrue(pf.has_content())
        w, h = pf.size()
        self.assertEqual(h, 74)                       # exactly the two rows
        from imagine_overlay import winutil
        orig = winutil.client_origin_and_size
        winutil.client_origin_and_size = lambda hwnd: (500, 300, 1280, 960)
        try:
            self.assertEqual(pf._xy(w, h), (500 - 2, 300 + 112))      # the game list's corner
        finally:
            winutil.client_origin_and_size = orig

    def test_rows_that_touch_get_their_strips_beside_them(self):
        pf, Unit = self.pf, self.Unit
        a, b = Unit(1, "Ally", effects={}), Unit(3, "Friend", effects={})
        pf.rows = [(PL.Row("Ally", (0, 100, 162, 37)), a), (PL.Row("Friend", (0, 137, 162, 37)), b)]
        places, width = pf._places()
        self.assertEqual([(x, y, h) for _, _, x, y, h in places], [(162 + self.F.STRIP_GAP, 0, 37),
                                                                   (162 + self.F.STRIP_GAP, 37, 37)])

    def test_a_strip_goes_under_its_row_where_there_is_room(self):
        pf, Unit = self.pf, self.Unit
        a, b = Unit(1, "Ally", effects={}), Unit(3, "Friend", effects={})
        pf.rows = [(PL.Row("Ally", (0, 100, 162, 37)), a), (PL.Row("Friend", (0, 200, 162, 37)), b)]
        places, width = pf._places()
        sh = pf._strip_h()
        gap = self.F.STRIP_GAP
        self.assertEqual([(x, y, h) for _, _, x, y, h in places], [(0, 37 + gap, sh), (0, 137 + gap, sh)])
        self.assertGreaterEqual(width, self.F.MIN_BOX)
        pf.rows = pf.rows[:1]                         # one member: always under
        self.assertEqual(pf._places()[0][0][3], 37 + gap)

    def test_focus_on_hp_covers_each_game_row_but_its_demon_picture(self):
        import tkinter as tk
        pf, Unit = self.pf, self.Unit
        ally, friend = Unit(1, "Ally", hp=3226, max_hp=3226, effects={}), Unit(3, "Friend", hp=None, effects=None)
        pf.rows = [(PL.Row("Ally", (10, 100, 162, 37), (10, 102, 37, 37)), ally),
                   (PL.Row("Friend", (10, 200, 162, 37)), friend)]
        self.assertEqual(pf.hp_text(ally), "3,226")
        self.assertEqual(pf.hp_text(friend), "?")
        covers = []
        pf._big_hp = lambda c, row, m, left, top: covers.append((row.name, left, top))
        c = tk.Canvas(self.root)
        self.s["party_focus_hp"] = False
        pf._paint_beside(c, 300, 200)
        self.assertEqual(covers, [])
        self.s["party_focus_hp"] = True
        pf._paint_beside(c, 300, 200)
        self.assertEqual(covers, [("Ally", 10, 100), ("Friend", 10, 100)])
        del pf._big_hp
        pf._paint_beside(c, 300, 200)                 # the real drawing runs

    def test_focus_on_hp_is_off_by_default(self):
        from imagine_overlay import app as A
        self.assertFalse(A.CHARACTER_DEFAULTS["party_focus_hp"])

    def test_debuffs_get_a_row_of_their_own(self):
        pf, Unit = self.pf, self.Unit
        self.s.update(buff_watch_party=[11], party_debuffs=True)
        pf.app.is_debuff = lambda sid: sid >= 900
        ally = Unit(1, "Ally", effects={11: 1, 901: 1, 902: 1}, left={11: 100, 901: 20})
        self.assertEqual([sid for sid, *_ in pf._shown(ally)], [11])
        self.assertEqual([sid for sid, *_ in pf._debuffs(ally)], [901, 902])
        pf.rows = [(PL.Row("Ally", (0, 100, 162, 37)), ally)]
        places, _ = pf._places()
        self.assertEqual(places[0][4], 2 * pf._strip_h())          # under its row: two lines
        self.s["party_debuffs"] = False
        self.assertEqual(pf._debuffs(ally), [])
        self.assertEqual(pf._places()[0][0][4], pf._strip_h())

    def test_nothing_to_show_still_as_wide_as_the_game_rows(self):
        import tkinter as tk
        pf, Unit = self.pf, self.Unit
        far, idle = Unit(1, "Ally", effects=None), Unit(3, "Friend", effects={})
        pf.rows = [(PL.Row("Ally", (0, 100, 162, 37)), far), (PL.Row("Friend", (0, 200, 162, 37)), idle)]
        places, width = pf._places()
        self.assertGreaterEqual(width, 162)                    # HP Focus covers the whole row
        c = tk.Canvas(self.root)
        pf._paint_beside(c, width, 300)
        texts = [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]
        self.assertIn("out of range", texts)
        self.assertIn("no party buffs selected", texts)

    def test_it_is_on_by_default(self):
        from imagine_overlay import app as A
        self.assertTrue(A.CHARACTER_DEFAULTS["party_beside"])

    def test_the_game_rows_are_matched_by_name(self):
        pf, Unit = self.pf, self.Unit
        pf.game_list.rows = lambda: [PL.Row("Stranger", (0, 100, 162, 37)), PL.Row("Ally", (0, 137, 162, 37))]
        ally = Unit(1, "Ally", effects={})
        self.addCleanup(setattr, self.F.world, "party", self.F.world.party)
        self.F.world.party = lambda client: [ally]
        pf.read()
        self.assertEqual([(r.name, m.name) for r, m in pf.rows], [("Ally", "Ally")])

    def test_its_own_window_as_before_when_not_beside(self):
        self.s["party_beside"] = False
        self.pf.members = [self.Unit(1, "Ally", effects={})]
        self.assertTrue(self.pf.header)
        self.assertTrue(self.pf.has_content())

    def test_it_isnt_dragged_beside_the_list(self):
        self.pf.overlay.unlocked = True
        self.pf._drag_start(types.SimpleNamespace(x_root=5, y_root=5))
        self.assertIsNone(self.pf.drag)


class WhereBoth(unittest.TestCase):
    def test_both_shows_a_buff_on_the_bar_and_in_the_list(self):
        from imagine_overlay import app as A
        from imagine_overlay.buffs.bar import in_list, on_bar
        from imagine_overlay.buffs.status import Row
        s = dict(A.CHARACTER_DEFAULTS, buff_place={"5": "both", "6": "bar", "7": "list"})
        row = lambda sid: Row(sid, "", 100.0, 3600.0, "ok")
        self.assertEqual([(on_bar(row(n), s), in_list(row(n), s)) for n in (5, 6, 7)],
                         [(True, True), (True, False), (False, True)])
        self.assertEqual(A._clean("buff_place", {"5": "both", "6": "elsewhere"}), {"5": "both"})


if __name__ == "__main__":
    unittest.main()
