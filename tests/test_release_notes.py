"""The update window's release notes: GitHub's markdown shown formatted, without its marks."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imagine_overlay import updater as U      # noqa: E402

NOTES_1_15_0 = """- **Teleport: the Ariadne skill's hotbar page** (Tools, Teleporter, *on hotbar page* beside the key): the skill hotbar has 10 pages.
- **Faster teleports**: a warp went from 6 to 8 seconds to about 2.
- **Crash recording**: `crash.log` in the app's data folder says what the app was doing.

Download `CLEAR-B-Overlay-1.15.0-windows.zip`, unzip it anywhere and run `CLEAR-B Overlay.exe`. Its SHA-256 is in the `.sha256` file."""


def shown(runs):
    return "".join(text for text, _ in runs)


def tagged(runs, tag):
    return [text for text, tags in runs if tag in tags]


class Formatting(unittest.TestCase):
    def test_the_marks_are_gone(self):
        runs = U.note_runs(NOTES_1_15_0)
        text = shown(runs)
        for mark in ("**", "`", "*on", "- **"):
            self.assertNotIn(mark, text)
        self.assertIn("•  Teleport: the Ariadne skill's hotbar page (Tools, Teleporter, on hotbar page beside", text)

    def test_bold_italic_and_code(self):
        runs = U.note_runs(NOTES_1_15_0)
        self.assertEqual(tagged(runs, "bold"), ["Teleport: the Ariadne skill's hotbar page", "Faster teleports",
                                                "Crash recording"])
        self.assertEqual(tagged(runs, "italic"), ["on hotbar page"])
        self.assertEqual(tagged(runs, "code"), ["crash.log"])

    def test_bullets_keep_their_tag_for_the_indent(self):
        runs = U.note_runs("- one **two**\n* three")
        self.assertEqual([(t, tags) for t, tags in runs if t != "\n"],
                         [("•  ", ("bullet",)), ("one ", ("bullet",)), ("two", ("bullet", "bold")),
                          ("•  ", ("bullet",)), ("three", ("bullet",))])

    def test_the_download_paragraph_is_left_out(self):
        text = shown(U.note_runs(NOTES_1_15_0))
        self.assertNotIn("Download", text)
        self.assertNotIn("SHA-256", text)
        self.assertTrue(text.endswith("says what the app was doing.\n"))

    def test_headings_and_paragraphs(self):
        runs = U.note_runs("## What's new\nSome text.\n\nMore text.")
        self.assertEqual(tagged(runs, "heading"), ["What's new"])
        self.assertEqual(shown(runs), "What's new\nSome text.\n\nMore text.\n")

    def test_plain_notes_stay_as_they_are(self):
        notes = "Fixes a crash.\nSmaller update window. 2 * 3 = 6, a_b_c"
        self.assertEqual(shown(U.note_runs(notes)), notes + "\n")

    def test_lone_stars_and_backticks_are_kept(self):
        self.assertEqual(shown(U.note_runs("5 * 3 and a ` alone")), "5 * 3 and a ` alone\n")

    def test_windows_line_ends_and_nothing(self):
        self.assertEqual(shown(U.note_runs("- a\r\n- b")), "•  a\n•  b\n")
        self.assertEqual(U.note_runs(""), [])
        self.assertEqual(U.note_runs(None), [])


class InTheWindow(unittest.TestCase):
    """app.fill_notes on a text box that is never shown."""

    def setUp(self):
        import tkinter as tk
        from imagine_overlay import app as A
        self.A = A
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.box = tk.Text(self.root)

    def test_formatted_with_tags(self):
        self.A.fill_notes(self.box, NOTES_1_15_0)
        text = self.box.get("1.0", "end-1c")
        self.assertNotIn("**", text)
        self.assertNotIn("Download", text)
        first, last = self.box.tag_ranges("bold")[:2]
        self.assertEqual(self.box.get(first, last), "Teleport: the Ariadne skill's hotbar page")
        self.assertTrue(self.box.tag_ranges("bullet"))
        self.assertEqual(int(self.box.tag_cget("bullet", "lmargin2")), 16)

    def test_no_notes(self):
        self.A.fill_notes(self.box, "")
        self.assertEqual(self.box.get("1.0", "end-1c"), "No release notes are available for this version.")


if __name__ == "__main__":
    unittest.main()
