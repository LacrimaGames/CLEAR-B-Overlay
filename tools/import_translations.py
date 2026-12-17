"""Turn the translators' CSV (English, Spanish, Portuguese, ...) into the app's language files,
assets/lang/es.json and pt.json ({English text: its translation}; i18n.py). It also reads the same file downloaded back from Crowdin.

    py -3.14 tools/import_translations.py texts/app_texts_translate.csv

A translation is left out (and listed) when its {...} parts aren't the same as the English text's:
the app fills those in, so each must be there exactly as in English (anywhere in the sentence).
Empty cells and copies of the English are left out too: the app shows the English for those.
"""
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from imagine_overlay import i18n  # noqa: E402

COLUMNS = {"Spanish": "es", "Portuguese": "pt",
           "Portuguese (Brazil)": "pt", "Portuguese (Portugal)": "pt"}    # (older files had them apart)
FIELD = i18n.FIELD


def main(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows or "English" not in rows[0]:
        raise SystemExit(f"{path}: no English column")
    os.makedirs(i18n.FOLDER, exist_ok=True)
    problems, done = [], set()
    for column, code in COLUMNS.items():
        if column not in rows[0] or code in done:
            continue                             # (not in this file; or Portuguese, read already)
        done.add(code)
        table = {}
        for n, row in enumerate(rows, start=2):
            english, text = row.get("English") or "", (row.get(column) or "").strip()
            if not english or not text or text == english.strip():
                continue
            if sorted(FIELD.findall(english)) != sorted(FIELD.findall(text)):
                problems.append(f"line {n}, {column}: its {{...}} parts differ from the English: {english[:60]!r}")
                continue
            if english.endswith(" ") and not text.endswith(" "):
                text += " "                      # (a text joined to the next keeps its space)
            if english.startswith(" ") and not text.startswith(" "):
                text = " " + text
            table[english] = text
        out = i18n.path_of(code)
        if not table:
            print(f"{column}: nothing translated yet (no file written)")
            continue
        with open(out, "w", encoding="utf-8") as f:
            json.dump(table, f, ensure_ascii=False, indent=0, sort_keys=True)
        print(f"{column}: {len(table)} of {len(rows)} texts translated -> {os.path.relpath(out, ROOT)}")
    write_keep(rows)
    if problems:
        print(f"\n{len(problems)} left out (fix them in the CSV and run this again):")
        for p in problems:
            print("  " + p)


def write_keep(rows):
    """assets/lang/keep.json: every text the app has (without parts filled in), so that one with no
    translation shows as it is, whole (i18n.load_keep): the names left out of the translators'
    CSV (the glossary), and the texts not translated yet."""
    every = os.path.join(ROOT, "texts", "app_texts.csv")
    shipped = os.path.join(ROOT, "assets", "lang", i18n.KEEP + ".json")
    if os.path.isfile(every):
        with open(every, encoding="utf-8-sig", newline="") as f:
            texts = {r.get("text") or "" for r in csv.DictReader(f)}
    else:                                # (a copy of the repo: the full list stays outside it, in texts/)
        try:
            with open(shipped, encoding="utf-8") as f:
                texts = {t for t in json.load(f) if isinstance(t, str)}
        except (OSError, ValueError):
            texts = set()
        print("(no texts/app_texts.csv: keep.json made from the one the app has, and the CSV)")
    texts |= {r.get("English") or "" for r in rows}
    keep = sorted(t for t in texts if i18n.WORDS.search(t) and not i18n.FIELD.search(t))
    with open(i18n.path_of(i18n.KEEP), "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False, indent=0)
    print(f"{len(keep)} texts of the app (shown as they are without a translation) -> "
          f"{os.path.relpath(i18n.path_of(i18n.KEEP), ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
