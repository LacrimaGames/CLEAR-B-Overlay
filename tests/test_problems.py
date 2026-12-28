"""When a feature stops (problems.py): every stop says what went wrong and how to fix it, once per
run, in a popup over the game."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import ast
import pathlib
import types
import unittest
from unittest import mock

from imagine_overlay import problems as P, safety as S

ROOT = pathlib.Path(__file__).resolve().parent.parent / "imagine_overlay"
FILES = {"safety.py": None, "mixer/core.py": "mixing", "teleport/core.py": "teleport", "repair/bot.py": "repair",
         "equip.py": "gear", "repair/kits.py": "kits", "ui_fixer.py": "fixer", "tank_store.py": "store"}
BY_CLASS = {"EquipInput": "gear", "equip_input": "gear", "EquipGame": "gear", "FixerInput": "fixer",
            "FixerReader": "fixer", "fixer_input": "fixer", "TeleportInput": "teleport", "teleport_input": "teleport",
            "TeleportGame": "teleport", "MixInput": "mixing", "mix_input": "mixing", "mix_control": "mixing",
            "MixGame": "mixing", "TankGame": "store", "SafeInput": "repair", "SafeGame": "repair"}


KINDS_OF_STOP = ("Stop", "UserMoved", "NoRoom", "NoThread")


def _named(part):
    """A part of an f-string: a text constant of safety.py's by its value (HANDOVER_TEXT), else "1"."""
    name = getattr(getattr(part, "value", None), "id", None)
    value = getattr(S, name, None) if name else None
    return value if isinstance(value, str) else "1"


def stops():
    """(feature, where, a sample of the message) of every Stop the features raise with a text."""
    out = []
    for name, feature in FILES.items():
        path = ROOT / name
        tree = ast.parse(path.read_text(encoding="utf-8"))

        def walk(node, top):
            for child in ast.iter_child_nodes(node):
                here = child.name if isinstance(child, (ast.FunctionDef, ast.ClassDef)) and not top else top
                if isinstance(child, ast.Raise) and isinstance(child.exc, ast.Call) and child.exc.args:
                    fn = child.exc.func
                    kind = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                    arg = child.exc.args[0]
                    if kind in KINDS_OF_STOP and isinstance(arg, (ast.Constant, ast.JoinedStr)):
                        text = str(arg.value) if isinstance(arg, ast.Constant) else "".join(
                            str(v.value) if isinstance(v, ast.Constant) else _named(v) for v in arg.values)
                        out.append((feature or BY_CLASS.get(here, "gear"), f"{name}:{child.lineno}", text))
                walk(child, here)
        walk(tree, "")
    return out


class EveryStopExplained(unittest.TestCase):
    def test_every_stop_has_what_and_how_to_fix_it(self):
        found = stops()
        self.assertGreater(len(found), 80)
        vague = [(where, text) for feature, where, text in found if P.explain(feature, text).kind == "other"]
        self.assertEqual(vague, [], "stops with no text of their own: add them to problems.RULES")
        for feature, where, text in found:
            e = P.explain(feature, text)
            self.assertTrue(e.what and e.fix, where)
            self.assertNotIn("{", e.fix, where)

    def test_every_refusal_says_a_safety_check_stopped_it(self):
        # (the features pass on the text, not the Forbidden: its words alone must say so)
        global KINDS_OF_STOP
        real, KINDS_OF_STOP = KINDS_OF_STOP, ("Forbidden",)
        try:
            found = [(f, w, t) for f, w, t in stops() if not t.startswith("1 ")]   # (texts from a constant)
        finally:
            KINDS_OF_STOP = real
        self.assertGreater(len(found), 40)
        vague = [(where, text) for feature, where, text in found if P.explain(feature, text).kind == "other"]
        self.assertEqual(vague, [], "refusals that read as an unexpected error: add them to problems.SAFETY_TEXT")

    def test_stops_after_clicks_dont_say_nothing_was_clicked(self):
        for feature, text in (("mixing", "the Split window shows a stack of 5, not the one of 20: not splitting"),
                              ("mixing", "the total was 900 instead of 1000. Purchase cancelled"),
                              ("teleport", "the buttons were not Cancel and Warp, so the warp was cancelled")):
            self.assertNotEqual(P.explain(feature, text).kind, "safety", text)

    def test_the_teleporters_own_reasons(self):
        cases = {"Configure the hotkey for your Ariadne skill under Tools → Teleporter": "hotkey has not been configured",
                 "no Ariadne's Thread in the inventory": "no Ariadne's Thread",
                 "the Ariadne’s Thread did not open the destination list. It may have expired": "may have expired",
                 "pressing F2 did not open the destination list. Check that the Ariadne skill is on this key": "Pressing F2",
                 "the pointer isn't over the destination list: not scrolling": "pointer was not over"}
        for text, said in cases.items():
            self.assertIn(said, P.explain("teleport", text).what, text)

    def test_the_gear_swappers_and_fixers_own_reasons(self):
        self.assertIn("not opened in time", P.explain("gear", "the Item Depository was not opened").what)
        self.assertIn("which depository boxes", P.explain("gear", "can't tell which boxes the game has").what)
        self.assertIn("conversation", P.explain("gear", "a conversation with an NPC is still open. The item is in "
                                                   "your inventory").what)
        e = P.explain("fixer", "A depository window’s title bar is obscured. Move the depository windows apart, "
                               "then try again.")
        self.assertIn("title bar", e.what)
        self.assertIn("select Fix Names and Colours again", e.fix)

    def test_the_covered_title_bar(self):
        e = P.explain("gear", "not taken out: a window's title bar is covered: move the depository's windows apart")
        self.assertIn("title bar", e.what)
        self.assertEqual(e.fix, "Move the box or your inventory slightly so the box’s title bar is visible, "
                                "then select the set again.")

    def test_names_from_the_message(self):
        self.assertEqual(P.explain("gear", "box Gear didn't open: open it yourself").what, "Box Gear did not open.")
        self.assertIn("1,000,000", P.explain("repair", "reached the cap of 1,000,000 macca after 3 items").what)

    def test_kinds(self):
        self.assertEqual(P.explain("repair", "you moved the mouse during the drag").kind, "mouse")
        self.assertEqual(P.explain("mixing", "the game did not respond in time (waiting for the mix window)").kind, "slow")
        self.assertEqual(P.explain("teleport", "the game was loading").kind, "loading")
        refused = S.Forbidden("clicks on the inventory window are not allowed")
        self.assertEqual(P.explain("mixing", str(refused), refused).kind, "safety")
        self.assertEqual(P.explain("store", "something odd").kind, "other")

    def test_refused_before_it_started(self):
        self.assertEqual(P.explain("teleport", "Wait for the gear swap to finish").fix,
                         "Wait for the current operation to finish, then select the destination again.")


class OnePopupPerRun(unittest.TestCase):
    COVERED = "not taken out: a window's title bar is covered: move the depository's windows apart"

    def shown(self, feature, messages, headline=""):
        problems = P.Problems(types.SimpleNamespace())
        drawn = []
        with mock.patch.object(problems, "_draw", lambda *a, **k: drawn.append(a)):
            problems.show(feature, types.SimpleNamespace(label=lambda: "Hero"), messages, headline)
        return drawn

    def test_the_same_reason_once_with_its_items_named_together(self):
        drawn = self.shown("gear", [("Steel Helm", self.COVERED), ("Iron Gauntlets", self.COVERED), self.COVERED],
                           "Farm set: 2 of 4 pieces on")
        self.assertEqual(len(drawn), 1)
        feature, _, who, items, more, headline = drawn[0]
        self.assertEqual((feature, who, len(items), more, headline),
                         ("gear", "Hero", 1, 1 - P.MOST_SHOWN, "Farm set: 2 of 4 pieces on"))
        self.assertEqual(items[0][1], "Steel Helm, Iron Gauntlets")
        self.assertEqual(self.shown("repair", ["timed out"])[0][5], P.HEADLINES["repair"])

    def test_the_card_reads_plainly(self):
        """A headline, each item by name with one sentence, one "What to do" box (each fix once);
        never the code's own words (those stay in the log)."""
        problems = P.Problems(types.SimpleNamespace(settings={}))
        cards = []
        with mock.patch.object(P, "card", lambda *a, **k: cards.append((a, k))):
            problems.show("gear", types.SimpleNamespace(label=lambda: "Hero"),
                          [("Steel Helm", self.COVERED), ("Iron Gauntlets", "it was not moved into your inventory"),
                           ("Gold Ring", self.COVERED)], "Farm set: 1 of 4 pieces on")
        (app, headline, sub, items, todo), k = cards[0]
        self.assertEqual((headline, sub), ("Farm set: 1 of 4 pieces on", "Gear Swapper · Hero"))
        self.assertEqual([name for name, _ in items], ["Steel Helm, Gold Ring", "Iron Gauntlets"])
        self.assertEqual(len(todo), 2)
        shown = " ".join([headline, sub, *(t for _, t in items), *todo])
        self.assertNotIn("not taken out", shown)
        self.assertNotIn("WHAT WENT WRONG", shown)
        self.assertEqual([b[0] for b in k["buttons"]], ["OK"])
        self.assertEqual(k["check"][0], P.DONT_SHOW)

    def test_dont_show_these_turns_them_off(self):
        saved = []
        app = types.SimpleNamespace(settings={"problem_popups": True},
                                    save_settings=lambda: saved.append(dict(app.settings)),
                                    v_problem_popups=mock.Mock())
        problems = P.Problems(app)
        drawn = []
        with mock.patch.object(problems, "_draw", lambda *a, **k: drawn.append(a)):
            problems.show("store", None, ["the game did not respond in time (waiting for the tank)"])
            self.assertEqual(problems.dont_show(True), P.TURNED_OFF)     # (ticked in the popup)
            problems.show("store", None, ["the game did not respond in time (waiting for the tank)"])
        self.assertEqual(len(drawn), 1)
        self.assertEqual(saved, [{"problem_popups": False}])
        app.v_problem_popups.set.assert_called_with(False)                 # (Settings' tick too)
        self.assertEqual(problems.dont_show(False), "")
        self.assertTrue(app.settings["problem_popups"])
        self.assertIn(P.SETTING_SECTION, P.TURNED_OFF)

    def test_none_for_the_discard_guard_or_nothing(self):
        self.assertEqual(self.shown("gear", [S.LOSS_MESSAGE]), [])
        self.assertEqual(self.shown("gear", []), [])

    def test_the_gear_swap_names_its_pieces_and_leaves_out_what_you_cancelled(self):
        from imagine_overlay import equip as E, equip_page as EP
        page = EP.GearPage.__new__(EP.GearPage)
        seen = []
        page.app = types.SimpleNamespace(problems=types.SimpleNamespace(show=lambda *a, **k: seen.append(a)))
        piece = types.SimpleNamespace(status=E.BOX, item=1234)
        page._problems("gear", None, "Farm set", [(piece, "cancelled")])
        self.assertEqual(seen, [])
        with mock.patch.object(EP, "item_name", lambda item: "Steel Helm"):
            page._problems("gear", None, "Farm set", [(piece, "it was not moved into your inventory"), (piece, None),
                                                      (piece, None)])
        self.assertEqual(seen[0][2], [("Steel Helm", "it was not moved into your inventory")])
        self.assertEqual(seen[0][3], "Farm set: 2 of 3 items equipped")
        page._problems("gear", None, "Farm set", [(piece, "it was not moved into your inventory")])
        self.assertEqual(seen[1][3], "Farm set was not equipped")

    def test_mixing_tells_a_stop_from_the_normal_end(self):
        from imagine_overlay.mixer import core
        self.assertIsInstance(core.Stopped("the inventory is full"), str)
        self.assertEqual(core.Stopped("x"), "x")


class ScanDepositoryWhenAPieceMoved(unittest.TestCase):
    """A set's piece moved to another box since the app last looked: the popup says so and offers
    Scan depository (the depository setup), which then puts the set on again."""
    MOVED = ["no longer in box Gear. It may have been moved since you last opened the box",
             "not found in your inventory, depository, or bazaar",
             "Not found in your inventory or bazaar. If the item is in a depository box, open that box once. If it "
             "is still missing, open the Bazaar Post as well."]

    def test_every_note_of_the_plan_explained(self):
        from imagine_overlay import equip as E
        for note in ("listed in your bazaar. Remove it first", "no free inventory slot", *self.MOVED[1:]):
            self.assertNotEqual(P.explain("gear", note).kind, "other", note)
        self.assertIn("bazaar", P.explain("gear", "listed in your bazaar. Remove it first").what)
        self.assertIn("free slot", P.explain("gear", "no free inventory slot").what)
        self.assertTrue(E.POSTED and E.MISSING)

    def shown(self, messages, actions=None):
        problems = P.Problems(types.SimpleNamespace())
        drawn = []
        with mock.patch.object(problems, "_draw", lambda *a, **k: drawn.append((a, k))):
            problems.show("gear", None, messages, "Set: 1 of 3 pieces not put on.", actions=actions)
        return drawn

    def test_explained_with_the_scan(self):
        for text in self.MOVED:
            e = P.explain("gear", text)
            self.assertEqual((e.kind, e.action, e.fix), ("game", P.SCAN, P.SCAN_FIX), text)
            self.assertTrue(e.no_action and "{" not in e.no_action, text)
        self.assertIn("box Gear", P.explain("gear", self.MOVED[0]).what)

    def test_the_button_when_offered(self):
        scanned = []
        (args, extra), = self.shown([self.MOVED[1], "it was not moved into your inventory"], {P.SCAN: lambda: scanned.append(1)})
        label, do = extra["action"]
        self.assertEqual(label, "Scan Depository")
        self.assertEqual(args[3][0][0].fix, P.SCAN_FIX)
        do()                                                # (pressed: the scan starts)
        self.assertEqual(scanned, [1])

    def test_the_other_fix_when_not_offered(self):
        (args, extra), = self.shown([self.MOVED[1]])
        self.assertEqual(extra, {})
        self.assertNotIn("Scan Depository", args[3][0][0].fix)
        self.assertIn("another character", args[3][0][0].fix)
        self.assertEqual(self.shown(["box Gear didn't open: open it yourself"], {P.SCAN: print})[0][1], {})

    def page(self, loaded=(True, False)):
        from imagine_overlay import equip_page as EP
        page = EP.GearPage.__new__(EP.GearPage)
        page.seen = []
        page.app = types.SimpleNamespace(problems=types.SimpleNamespace(show=lambda *a, **k: page.seen.append((a, k))))
        page.running = page.running_set = page.notify = None
        page.equip_button = types.SimpleNamespace(state=lambda *a: None)
        page._read = lambda client: None
        page._say = lambda text: None
        post = types.SimpleNamespace(boxes_state=lambda: (None, list(loaded)))
        client = types.SimpleNamespace(prices=types.SimpleNamespace(post=post), label=lambda: "Hero", pid=1)
        return page, client

    def test_offered_while_a_box_isnt_loaded(self):
        from imagine_overlay import equip as E
        piece = types.SimpleNamespace(status=E.MISSING)
        s = {"name": "Set", "pieces": []}
        for loaded, offered in (((True, False), True), ((True, True), False)):
            page, client = self.page(loaded)
            page._problems("gear", client, "Set", [(piece, self.MOVED[1])], (client, s, None))
            self.assertEqual(P.SCAN in page.seen[0][1].get("actions", {}), offered, loaded)

    def test_scan_then_the_set_put_on_again(self):
        from imagine_overlay import equip_page as EP
        page, client = self.page()
        s, said = {"name": "Set", "pieces": []}, []
        equipped = []
        page.equip = lambda *a: equipped.append(a)

        def setup(c, notify):                               # (the setup started)
            page.running, page.running_set = c, EP.SETUP
        page.setup_depository = setup
        page.scan_then_equip(client, s, lambda text, failed=False: said.append(text))
        page._setup_done(client, (10, []))
        self.assertEqual([a[:2] for a in equipped], [(client, s)])
        # (a box that didn't open, or cancelled: not put on; the setup's own popup says why)
        equipped.clear()
        page.scan_then_equip(client, s)
        page._setup_done(client, (9, [(4, "it did not open")]))
        page.scan_then_equip(client, s)
        page._setup_done(client, (0, [(None, "cancelled")]))
        self.assertEqual(equipped, [])
        # (the setup didn't start: busy, or still finding the depository: nothing waits for it)
        page.setup_depository = lambda c, notify: None
        page.scan_then_equip(client, s)
        self.assertNotIn("then_equip", page.__dict__)


if __name__ == "__main__":
    unittest.main()
