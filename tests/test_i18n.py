"""Languages (i18n.py): texts translated where they're shown, templates with the parts the app fills
in, English where there's no translation; the restart onto the Settings tab; the CSV import."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import csv
import json
import os
import subprocess
import sys
import tempfile
import tkinter as tk
import tkinter.messagebox as mb
import unittest
from unittest import mock

from imagine_overlay import i18n as L, plugins as PG, problems as P

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GERMAN = {
    "Language": "Sprache",
    "Repair All": "Alles reparieren",
    "{name} is currently logged in. Log out of {name} before deleting this character.":
        "{name} ist gerade eingeloggt. Logge {name} aus, bevor du den Charakter löschst.",
    "Stored {done} stacks": "{done} Stapel eingelagert",
    "{what}: not found in the spreadsheets.": "Nicht in den Tabellen: {what}.",
    "Restart the app now in {L.NAMES[code]}?\n\nOtherwise the new language applies the next time the app starts.":
        "Die App jetzt auf {L.NAMES[code]} neu starten?\n\nSonst gilt die neue Sprache beim nächsten Start.",
}


class KeptWhole(unittest.TestCase):
    """A text the app has, without a translation, is shown as it is: never taken for a shorter
    text with a part filled in."""

    def tearDown(self):
        L.use(L.DEFAULT, {})

    def test_a_name_isnt_taken_for_a_text_with_a_part(self):
        L.use("es", {"Item {number}": "Objeto {number}", "Quest {q.id}": "Misión {q.id}"},
              keep=["Item Lookup", "Quest Tracker"])
        self.assertEqual(L.tr("Item Lookup"), "Item Lookup")
        self.assertEqual(L.tr("Quest Tracker"), "Quest Tracker")
        self.assertEqual(L.tr("Item 1234"), "Objeto 1234")         # (still filled in)

    def test_a_kept_text_with_a_translation_is_translated(self):
        L.use("es", {"Settings": "Configuración"}, keep=["Settings"])
        self.assertEqual(L.tr("Settings"), "Configuración")

    def test_the_keep_file_is_read_with_the_language(self):
        folder = tempfile.mkdtemp()
        real = L.FOLDER
        L.FOLDER = folder
        try:
            with open(os.path.join(folder, "es.json"), "w", encoding="utf-8") as f:
                json.dump({"Open {x}": "Abrir {x}"}, f)
            with open(os.path.join(folder, "keep.json"), "w", encoding="utf-8") as f:
                json.dump(["Open the item you are hovering over", "Settings"], f)
            L.use("es")
            self.assertEqual(L.tr("Open the item you are hovering over"), "Open the item you are hovering over")
            self.assertEqual(L.tr("Open Settings"), "Abrir Settings")       # (an app text of its own)
            self.assertEqual(L.tr("Open 3"), "Abrir 3")                     # (a number)
            # one word of its own never takes over a longer text, or a name the player typed
            self.assertEqual(L.tr("Open the game first"), "Open the game first")
            self.assertEqual(L.tr("Open run"), "Open run")
        finally:
            L.FOLDER = real


class Translating(unittest.TestCase):
    def setUp(self):
        L.use("pt", GERMAN)

    def tearDown(self):
        L.use(L.DEFAULT, {})

    def test_a_text_and_one_without_a_translation(self):
        self.assertEqual(L.tr("Language"), "Sprache")
        self.assertEqual(L.tr("Not translated yet"), "Not translated yet")
        self.assertEqual(L.tr("12:05"), "12:05")
        self.assertEqual(L.tr(None), None)

    def test_the_parts_the_app_fills_in_go_where_the_translation_puts_them(self):
        self.assertEqual(L.tr("Hero is currently logged in. Log out of Hero before deleting this character."),
                         "Hero ist gerade eingeloggt. Logge Hero aus, bevor du den Charakter löschst.")
        self.assertEqual(L.tr("Stored 12 stacks"), "12 Stapel eingelagert")
        self.assertEqual(L.tr("Ring of Hope: not found in the spreadsheets."), "Nicht in den Tabellen: Ring of Hope.")

    def test_a_part_that_has_a_translation_of_its_own(self):
        self.assertEqual(L.tr("Repair All: not found in the spreadsheets."),
                         "Nicht in den Tabellen: Alles reparieren.")

    def test_texts_a_line_each(self):
        self.assertEqual(L.tr("Language\nRepair All\n12"), "Sprache\nAlles reparieren\n12")

    def test_english_changes_nothing(self):
        L.use(L.DEFAULT, GERMAN)
        self.assertEqual(L.tr("Language"), "Language")

    def test_the_error_popups_still_read_the_english(self):
        L.use("pt", dict(GERMAN, **{"Another operation is already running ({other}).": "Läuft schon: {other}."}))
        e = P.explain("teleport", "Wait for the gear swap to finish")
        self.assertIn("Another operation is already running", e.what)     # (translated when it's shown)


class OnTheScreen(unittest.TestCase):
    def setUp(self):
        L.use("pt", GERMAN)
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()
        L.use(L.DEFAULT, {})

    def test_widgets_canvas_and_titles(self):
        label = tk.Label(self.root, text="Language")
        self.assertEqual(label.cget("text"), "Sprache")
        label.configure(text="Repair All")
        self.assertEqual(label.cget("text"), "Alles reparieren")
        c = tk.Canvas(self.root)
        item = c.create_text(5, 5, text="Stored 3 stacks")
        self.assertEqual(c.itemcget(item, "text"), "3 Stapel eingelagert")
        top = tk.Toplevel(self.root)
        top.withdraw()
        top.title("Language")
        self.assertEqual(top.title(), "Sprache")

    def test_a_message_box(self):
        seen = []
        with mock.patch.object(mb, "Message") as box:
            box.return_value.show.side_effect = lambda: seen.append(box.call_args) or "ok"
            mb.showinfo("Language", "Restart the app now in Deutsch?\n\nOtherwise the new language applies the "
                                    "next time the app starts.")
        options = seen[0].kwargs
        self.assertEqual(options["title"], "Sprache")
        self.assertTrue(options["message"].startswith("Die App jetzt auf Deutsch neu starten?"))


class Choosing(unittest.TestCase):
    def test_the_languages(self):
        self.assertEqual([c for c, _ in L.LANGS], ["en", "es", "pt"])
        self.assertEqual(L.NAMES["pt"], "Português")
        self.assertIn(("en", "English"), L.available())

    def test_an_older_choice(self):
        self.assertEqual(L.normal("pt-BR"), "pt")              # (a try-out had Portugal's and Brazil's apart)
        self.assertEqual(L.normal("de"), L.DEFAULT)            # (German isn't offered any more)
        L.use("pt-BR", {})
        self.assertEqual(L.current(), "pt")
        L.use(L.DEFAULT, {})

    def test_restarting_onto_the_settings_tab(self):
        cmd = PG.restart_command(pid=9, tab="settings")
        self.assertEqual(cmd[-5:], [PG.AFTER, "9", PG.SHOW, PG.TAB, "settings"])
        self.assertEqual(PG.waited_for(cmd[2:]), (9, "settings"))
        self.assertEqual(PG.restart_command(pid=9, tab="plugins")[-3:], [PG.AFTER, "9", PG.SHOW])

    def test_an_unknown_language_is_english(self):
        L.use("xx", {})
        self.assertEqual(L.current(), L.DEFAULT)


class TheImport(unittest.TestCase):
    def test_the_csv_becomes_the_language_files(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "t.csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Key", "English", "Spanish", "Portuguese", "Context"])
            w.writerow(["a", "Language", "Idioma", "Idioma", "app.py:1"])
            w.writerow(["b", "Stored {done} stacks", "{done} pilas guardadas", "Pilhas armazenadas", "x"])
            w.writerow(["c", "Shinjuku Babel", "Shinjuku Babel", "", "glossary"])
            w.writerow(["d", "Kept with a space ", "Guardado", "", "x"])
        out = os.path.join(folder, "lang")
        code = ("import sys; sys.path.insert(0, r'%s'); from imagine_overlay import i18n; i18n.FOLDER = r'%s'; "
                "sys.argv = ['x', r'%s']; import runpy; runpy.run_path(r'%s', run_name='__main__')"
                % (ROOT, out, path, os.path.join(ROOT, "tools", "import_translations.py")))
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(out, "es.json"), encoding="utf-8") as f:
            es = json.load(f)
        with open(os.path.join(out, "pt.json"), encoding="utf-8") as f:
            pt = json.load(f)
        self.assertEqual(es, {"Language": "Idioma", "Stored {done} stacks": "{done} pilas guardadas",
                              "Kept with a space ": "Guardado "})
        self.assertEqual(pt, {"Language": "Idioma"})          # (its {done} was missing: left out, listed)
        self.assertIn("parts differ", r.stdout)
        self.assertEqual(sorted(os.listdir(out)), ["es.json", "keep.json", "pt.json"])

    def test_a_language_with_nothing_gets_no_file(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "t.csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["English", "Spanish", "Portuguese (Portugal)", "Portuguese (Brazil)"])
            w.writerow(["Language", "Idioma", "", ""])
        out = os.path.join(folder, "lang")
        code = ("import sys; sys.path.insert(0, r'%s'); from imagine_overlay import i18n; i18n.FOLDER = r'%s'; "
                "sys.argv = ['x', r'%s']; import runpy; runpy.run_path(r'%s', run_name='__main__')"
                % (ROOT, out, path, os.path.join(ROOT, "tools", "import_translations.py")))
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(os.listdir(out)), ["es.json", "keep.json"])
        with open(os.path.join(out, "keep.json"), encoding="utf-8") as f:
            keep = json.load(f)
        self.assertIn("Language", keep)                       # (the CSV's texts)
        self.assertIn("Item Lookup", keep)                    # (and the app's names, left out of it)

    def test_keep_without_the_full_text_list(self):
        """A copy of the repo has no texts/app_texts.csv: keep.json comes from the one the app has."""
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "t.csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["English", "Spanish", "Portuguese"])
            w.writerow(["A brand new text", "Un texto nuevo", ""])
        out = os.path.join(folder, "lang")
        code = ("import os, sys; sys.path.insert(0, r'%s'); real = os.path.isfile; "
                "os.path.isfile = lambda p: False if p.endswith('app_texts.csv') else real(p); "
                "from imagine_overlay import i18n; i18n.FOLDER = r'%s'; "
                "sys.argv = ['x', r'%s']; import runpy; runpy.run_path(r'%s', run_name='__main__')"
                % (ROOT, out, path, os.path.join(ROOT, "tools", "import_translations.py")))
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("made from the one the app has", r.stdout)
        with open(os.path.join(out, "keep.json"), encoding="utf-8") as f:
            keep = json.load(f)
        self.assertIn("A brand new text", keep)               # (the CSV's texts)
        self.assertIn("Item Lookup", keep)                    # (and the app's, from its keep.json)

    def test_an_older_file_with_brazils_column(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "t.csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["English", "Spanish", "Portuguese (Portugal)", "Portuguese (Brazil)"])
            w.writerow(["Language", "", "", "Idioma"])
        out = os.path.join(folder, "lang")
        code = ("import sys; sys.path.insert(0, r'%s'); from imagine_overlay import i18n; i18n.FOLDER = r'%s'; "
                "sys.argv = ['x', r'%s']; import runpy; runpy.run_path(r'%s', run_name='__main__')"
                % (ROOT, out, path, os.path.join(ROOT, "tools", "import_translations.py")))
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(out, "pt.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"Language": "Idioma"})


def deepl_tool():
    import importlib.util
    spec = importlib.util.spec_from_file_location("deepl_files", os.path.join(ROOT, "tools", "deepl_files.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DeeplFiles(unittest.TestCase):
    """tools/deepl_files.py read: the right language, the CSV written safely, hand fixes kept."""

    ES = ["Abre el inventario y selecciona los objetos que quieres guardar.", "No hay una ventana del juego.",
          "Los ajustes se guardan y el juego también.", "Pulsa la tecla y espera a que termine."] * 4
    PT = ["Abra o inventário e selecione os itens que você quer guardar.", "Não há uma janela do jogo.",
          "As configurações são salvas e o jogo também.", "Pressione a tecla e espere até terminar."] * 4

    def setUp(self):
        self.d = deepl_tool()
        folder = tempfile.mkdtemp()
        self.d.CSV = os.path.join(folder, "t.csv")
        self.d.MAP = os.path.join(folder, "parts.json")
        self.english = [f"English text number {i}, with the words the app shows." for i in range(len(self.ES))]
        with open(self.d.CSV, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Key", "English", "Spanish", "Portuguese", "Context"])
            for i, e in enumerate(self.english):
                w.writerow([str(i), e, "Fixed by hand" if i == 0 else "", "", ""])
        with open(self.d.MAP, "w", encoding="utf-8") as f:
            json.dump({"1": [{"text": e, "english": e, "fields": []} for e in self.english]}, f)

    def column(self, name):
        with open(self.d.CSV, encoding="utf-8-sig", newline="") as f:
            return [r[name] for r in csv.DictReader(f)]

    def test_the_language_is_told_apart(self):
        self.assertEqual(self.d.language_of(self.ES), "es")
        self.assertEqual(self.d.language_of(self.PT), "pt")
        self.assertEqual(self.d.language_of(self.english * 2), "en")

    def test_the_wrong_language_is_refused(self):
        self.d.read_docx = lambda path: list(self.PT)
        with self.assertRaises(SystemExit) as caught:
            self.d.read("x.docx", "es")
        self.assertIn("reads as pt", str(caught.exception))
        self.assertEqual(self.column("Spanish")[1], "")                  # (nothing written)

    def test_a_hand_fix_stays_unless_replaced(self):
        self.d.read_docx = lambda path: list(self.ES)
        with mock.patch("builtins.print"):
            self.d.read("x.docx", "es")
        got = self.column("Spanish")
        self.assertEqual(got[0], "Fixed by hand")
        self.assertEqual(got[1], self.ES[1])
        self.assertFalse(os.path.exists(self.d.CSV + ".new"))             # (written whole, then swapped in)
        with mock.patch("builtins.print"):
            self.d.read("x.docx", "es", replace=True)
        self.assertEqual(self.column("Spanish")[0], self.ES[0])


if __name__ == "__main__":
    unittest.main()
