"""When a feature stops (problems.py): every stop says what went wrong and how to fix it, once per
run, in a popup over the game."""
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
                    if kind in ("Stop", "UserMoved", "NoRoom") and isinstance(arg, (ast.Constant, ast.JoinedStr)):
                        text = str(arg.value) if isinstance(arg, ast.Constant) else "".join(
                            str(v.value) if isinstance(v, ast.Constant) else "1" for v in arg.values)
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

    def test_the_covered_title_bar(self):
        e = P.explain("gear", "not taken out: a window's title bar is covered: move the depository's windows apart")
        self.assertIn("title bar", e.what)
        self.assertEqual(e.fix, "Drag that box (or your inventory) a little so the box's title bar is free, "
                                "then click the set again.")

    def test_names_from_the_message(self):
        self.assertEqual(P.explain("gear", "box Gear didn't open: open it yourself").what, "Box Gear didn't open.")
        self.assertIn("1,000,000", P.explain("repair", "reached the cap of 1,000,000 macca after 3 items").what)

    def test_kinds(self):
        self.assertEqual(P.explain("repair", "you moved the mouse during the drag").kind, "mouse")
        self.assertEqual(P.explain("mixing", "timed out waiting for the mix window").kind, "slow")
        self.assertEqual(P.explain("teleport", "the game was loading").kind, "loading")
        refused = S.Forbidden("clicks on the inventory window are not allowed")
        self.assertEqual(P.explain("mixing", str(refused), refused).kind, "safety")
        self.assertEqual(P.explain("store", "something odd").kind, "other")

    def test_refused_before_it_started(self):
        self.assertEqual(P.explain("teleport", "Wait for the gear swap to finish").fix,
                         "Wait for it to finish, then click the place again.")


class OnePopupPerRun(unittest.TestCase):
    def shown(self, feature, messages, detail=""):
        problems = P.Problems(types.SimpleNamespace())
        drawn = []
        with mock.patch.object(problems, "_draw", lambda *a: drawn.append(a)):
            problems.show(feature, types.SimpleNamespace(label=lambda: "Hero"), messages, detail)
        return drawn

    def test_the_same_reason_once(self):
        covered = "not taken out: a window's title bar is covered: move the depository's windows apart"
        drawn = self.shown("gear", [covered] * 5, "Set: 5 of 5 pieces not put on.")
        self.assertEqual(len(drawn), 1)
        feature, _, who, items, more, detail, first = drawn[0]
        self.assertEqual((feature, who, len(items), more), ("gear", "Hero", 1, 1 - P.MOST_SHOWN))
        self.assertEqual(detail, "Set: 5 of 5 pieces not put on.")

    def test_the_setting_and_the_note_till_dont_show_again(self):
        saved = []
        app = types.SimpleNamespace(settings={"problem_popups": True, "problem_popups_told": False},
                                    save_settings=lambda: saved.append(dict(app.settings)))
        problems = P.Problems(app)
        drawn = []
        with mock.patch.object(problems, "_draw", lambda *a: drawn.append(a)):
            problems.show("store", None, ["timed out waiting for the tank"])
            problems.show("store", None, ["timed out waiting for the tank"])
            problems.dont_tell_again(True)                          # ("Don't show again" ticked)
            problems.show("store", None, ["timed out waiting for the tank"])
            app.settings["problem_popups"] = False                  # (Settings: turned off)
            problems.show("store", None, ["timed out waiting for the tank"])
        self.assertEqual([a[-1] for a in drawn], [True, True, False])   # (the note: till ticked)
        self.assertEqual(len(saved), 1)
        self.assertTrue(saved[0]["problem_popups_told"])
        self.assertIn(P.SETTING_SECTION, P.TOLD_TEXT)

    def test_none_for_the_discard_guard_or_nothing(self):
        self.assertEqual(self.shown("gear", [S.LOSS_MESSAGE]), [])
        self.assertEqual(self.shown("gear", []), [])

    def test_the_gear_swap_leaves_out_what_you_cancelled(self):
        from imagine_overlay import equip as E, equip_page as EP
        page = EP.GearPage.__new__(EP.GearPage)
        seen = []
        page.app = types.SimpleNamespace(problems=types.SimpleNamespace(show=lambda *a: seen.append(a)))
        piece = types.SimpleNamespace(status=E.BOX)
        page._problems("gear", None, "Set", [(piece, "cancelled")])
        self.assertEqual(seen, [])
        page._problems("gear", None, "Set", [(piece, "it didn't come into the bag"), (piece, None)])
        self.assertEqual(seen[0][2], ["it didn't come into the bag"])
        self.assertEqual(seen[0][3], "Set: 1 of 2 pieces not put on.")

    def test_mixing_tells_a_stop_from_the_normal_end(self):
        from imagine_overlay.mixer import core
        self.assertIsInstance(core.Stopped("the inventory is full"), str)
        self.assertEqual(core.Stopped("x"), "x")


if __name__ == "__main__":
    unittest.main()
