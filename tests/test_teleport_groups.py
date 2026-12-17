"""Teleport groups (teleport/groups.py, hotbar.GroupBar, the Teleporter tab's list): which bar shows
which places, a group's layout and place, the settings' cleaning, and moving places within a
group. No window is shown."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import tkinter as tk
import types
import unittest

from imagine_overlay import app as A
from imagine_overlay.teleport import groups as GR, hotbar as HB, page as PG

DUNGEON1, DUNGEON2, TOWN, FIELD = "Dungeons / Babel B1", "Dungeons / Catacombs", "Home III / Terminal", "Shibuya / Field"


def settings(grouped=True):
    s = {"teleport_enabled": True, "teleport_grouped": grouped, "teleport_icon": 48, "teleport_per_row": 10,
         "teleport_places": [DUNGEON1, TOWN, DUNGEON2, FIELD], "teleport_position": [],
         "teleport_groups": [], "teleport_group_of": {}}
    d = GR.new_group(s, "Dungeons")
    t = GR.new_group(s, "Towns")
    GR.put(s, DUNGEON1, d)
    GR.put(s, DUNGEON2, d)
    GR.put(s, TOWN, t)
    return s, d, t


class Groups(unittest.TestCase):
    def test_places_by_group_in_the_places_order(self):
        s, d, t = settings()
        self.assertEqual(GR.places_in(s, d), [DUNGEON1, DUNGEON2])
        self.assertEqual(GR.places_in(s, t), [TOWN])
        self.assertEqual(GR.places_in(s, None), [FIELD])

    def test_a_deleted_group_gives_its_places_back(self):
        s, d, t = settings()
        GR.delete(s, d)
        self.assertEqual(GR.places_in(s, None), [DUNGEON1, DUNGEON2, FIELD])
        self.assertEqual([g["id"] for g in GR.groups(s)], [t])

    def test_ids_and_the_most_groups(self):
        s = {"teleport_groups": []}
        ids = [GR.new_group(s) for _ in range(GR.MOST_GROUPS)]
        self.assertEqual(len(set(ids)), GR.MOST_GROUPS)
        self.assertIsNone(GR.new_group(s))

    def test_moving_stays_in_the_group(self):
        s, d, _ = settings()
        self.assertEqual(GR.neighbour(s, DUNGEON1, 1), DUNGEON2)      # (TOWN sits between them: skipped)
        self.assertIsNone(GR.neighbour(s, DUNGEON1, -1))
        self.assertIsNone(GR.neighbour(s, FIELD, 1))

    def test_cleaning(self):
        groups = GR.clean_groups([{"id": "g1", "name": "x" * 40, "symbol": "dragon", "layout": "diagonal",
                                   "position": [1, "2"]}, {"id": "g1"}, "junk", {"name": "no id"}])
        self.assertEqual(groups, [{"id": "g1", "name": "x" * GR.MOST_NAME, "symbol": "", "picture": False,
                                   "layout": "horizontal", "position": []}])
        self.assertEqual(GR.clean_group_of({DUNGEON1: "g1", "no slash": "g1", TOWN: 5}), {DUNGEON1: "g1"})
        self.assertEqual(A._clean("teleport_groups", [{"id": "g2", "layout": "vertical"}])[0]["layout"], "vertical")

    def test_every_symbol_draws(self):
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        c = tk.Canvas(root)
        for symbol in GR.SYMBOLS:
            c.delete("all")
            GR.draw_symbol(c, symbol, 0, 0, 20, "#ffffff", hole="#000000")
            self.assertTrue(c.find_all(), symbol)


def bar(cls, s, gid=None):
    b = cls.__new__(cls)
    b.overlay = types.SimpleNamespace(settings=lambda: s)
    b.app = types.SimpleNamespace(root=None)
    b.fonts = {}
    if gid is not None:
        b.gid, b.default = gid, (0, -440)
    return b


class Bars(unittest.TestCase):
    def test_the_usual_bar_keeps_the_places_in_no_group(self):
        s, d, t = settings()
        main = bar(HB.Hotbar, s)
        self.assertEqual(main.keys(), [FIELD])
        s["teleport_grouped"] = False
        self.assertEqual(main.keys(), s["teleport_places"])               # (groups off: all of them)

    def test_a_group_bar_shows_its_places_in_a_row_or_a_column(self):
        s, d, t = settings()
        g = bar(HB.GroupBar, s, d)
        self.assertEqual(g.keys(), [DUNGEON1, DUNGEON2])
        self.assertTrue(g.enabled())
        self.assertEqual(g._grid(), (48, 2))                              # horizontal: one row
        GR.find(s, d)["layout"] = "vertical"
        self.assertEqual(g._grid(), (48, 1))                              # vertical: one column
        s["teleport_grouped"] = False
        self.assertFalse(g.enabled())

    def test_a_group_keeps_its_place_in_the_group(self):
        s, d, t = settings()
        g = bar(HB.GroupBar, s, d)
        g.keep_position([12, -400])
        self.assertEqual(GR.find(s, d)["position"], [12, -400])
        self.assertEqual(g.saved_position(), [12, -400])
        self.assertEqual(s["teleport_position"], [])                      # (the usual bar's untouched)
        self.assertEqual(g.position_key, f"teleport_group:{d}")
        self.assertEqual(g.head_name(), "DUNGEONS")


class TabList(unittest.TestCase):
    def tab(self, s):
        t = PG.TeleportPage.__new__(PG.TeleportPage)
        t.pictures = types.SimpleNamespace(get=lambda place, size: None)
        t.app = types.SimpleNamespace(current="Hero", char_settings=lambda n: s, save_settings=lambda: None)
        picked = {"iid": None}
        t.chosen = types.SimpleNamespace(picked=lambda: picked["iid"], fill=lambda rows: None,
                                         pick=lambda iid: picked.update(iid=iid))
        return t, picked

    def test_the_list_under_group_headings(self):
        s, d, t = settings()
        tab, _ = self.tab(s)
        rows = [(iid, parent) for iid, _, _, parent in tab.chosen_rows(s)]
        self.assertEqual(rows, [(PG.GROUP_ROW + d, ""), (DUNGEON1, PG.GROUP_ROW + d), (DUNGEON2, PG.GROUP_ROW + d),
                                (PG.GROUP_ROW + t, ""), (TOWN, PG.GROUP_ROW + t),
                                (PG.GROUP_ROW, ""), (FIELD, PG.GROUP_ROW)])
        s["teleport_grouped"] = False
        self.assertEqual([r[0] for r in tab.chosen_rows(s)], s["teleport_places"])

    def test_down_moves_within_the_group_and_remove_forgets_the_group(self):
        s, d, t = settings()
        tab, picked = self.tab(s)
        picked["iid"] = DUNGEON1
        tab.move(1)
        self.assertEqual(s["teleport_places"], [DUNGEON2, TOWN, DUNGEON1, FIELD])
        self.assertEqual(GR.places_in(s, d), [DUNGEON2, DUNGEON1])
        picked["iid"] = DUNGEON1
        tab.remove()
        self.assertNotIn(DUNGEON1, s["teleport_places"])
        self.assertNotIn(DUNGEON1, s["teleport_group_of"])
        self.assertEqual(picked["iid"], DUNGEON2)                          # (the one left in the group)

    def test_dragging_into_a_group_onto_its_heading_or_a_place(self):
        s, d, t = settings()
        tab, picked = self.tab(s)
        tab.status = types.SimpleNamespace(configure=lambda **k: None)
        self.assertTrue(tab.drop_place(FIELD, PG.GROUP_ROW + d))            # onto the heading: last in the group
        self.assertEqual(GR.places_in(s, d), [DUNGEON1, DUNGEON2, FIELD])
        self.assertTrue(tab.drop_place(FIELD, DUNGEON1))                    # onto a place: just before it
        self.assertEqual(GR.places_in(s, d), [FIELD, DUNGEON1, DUNGEON2])
        self.assertTrue(tab.drop_place(TOWN, DUNGEON2))                     # from another group
        self.assertEqual((GR.places_in(s, d), GR.places_in(s, t)), ([FIELD, DUNGEON1, TOWN, DUNGEON2], []))
        self.assertEqual(picked["iid"], TOWN)

    def test_dragging_out_of_every_group(self):
        s, d, _ = settings()
        tab, _ = self.tab(s)
        tab.status = types.SimpleNamespace(configure=lambda **k: None)
        self.assertTrue(tab.drop_place(DUNGEON2, PG.GROUP_ROW))             # onto "Teleport (no group)"
        self.assertEqual(GR.places_in(s, None), [FIELD, DUNGEON2])
        self.assertEqual(GR.places_in(s, d), [DUNGEON1])
        self.assertTrue(tab.drop_place(DUNGEON1, ""))                        # below the last row: no group, last
        self.assertEqual(s["teleport_places"][-1], DUNGEON1)
        self.assertIsNone(GR.group_of(s, DUNGEON1))
        self.assertFalse(tab.drop_place(DUNGEON1, DUNGEON1))                 # onto itself: nothing

    def test_dragging_with_groups_off_just_orders(self):
        s, _, _ = settings(grouped=False)
        tab, _ = self.tab(s)
        tab.status = types.SimpleNamespace(configure=lambda **k: None)
        of = dict(s["teleport_group_of"])
        self.assertTrue(tab.drop_place(FIELD, DUNGEON1))
        self.assertEqual(s["teleport_places"], [FIELD, DUNGEON1, TOWN, DUNGEON2])
        self.assertEqual(s["teleport_group_of"], of)
        self.assertFalse(tab.drop_place(FIELD, PG.GROUP_ROW))                # (no headings while off)

    def test_a_group_heading_isnt_a_place(self):
        s, d, _ = settings()
        tab, picked = self.tab(s)
        picked["iid"] = PG.GROUP_ROW + d
        self.assertIsNone(tab.picked_key())
        self.assertEqual(tab.picked_group(), d)
        picked["iid"] = TOWN
        self.assertEqual(tab.picked_group(), GR.group_of(s, TOWN))


if __name__ == "__main__":
    unittest.main()
