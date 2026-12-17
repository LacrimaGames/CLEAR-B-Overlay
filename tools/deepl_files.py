"""The app's texts as Word files for DeepL's free document translation, and its translations back.

    py -3.14 tools/deepl_files.py make
        texts/app_texts_translate.csv -> texts/deepl/CLEAR-B texts, part 1.docx and part 2.docx
    py -3.14 tools/deepl_files.py read <DeepL's translated .docx> <language> [--replace]
        its translations -> that language's column in texts/app_texts_translate.csv
        (language: es or pt); then tools/import_translations.py makes the app's files.
        Only empty cells are filled: a translation already there (fixed by hand, say) stays,
        unless --replace. A file that reads as the other language (or as English) is refused.

A free DeepL account translates 3 files a month, each up to 100,000 characters, so the texts are
in two parts under that: part 1 what players see most, part 2 the rest (the reasons a tool
stopped, mostly). Each text is one row of a table, in order: DeepL keeps a table's rows, and a
translated file that DeepL locks against editing can still be read here.

The parts the app fills in ({name}, {count}) are written {1}, {2}... (shorter, and left alone by
DeepL) and put back on reading; a row whose {n} parts don't match is left out and listed, and so
is one where DeepL translated a game or app name that stays as it is (its Context's "Keep in
English"): the app shows its English then.
"""
import csv
import json
import os
import re
import sys
import zipfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, "texts", "app_texts_translate.csv")
FOLDER = os.path.join(ROOT, "texts", "deepl")
MAP = os.path.join(FOLDER, "parts.json")
NAME = "CLEAR-B texts, part {n}.docx"
MOST = 97_000                    # characters a part (DeepL free: 100,000 a file)
COLUMNS = {"es": "Spanish", "pt": "Portuguese", "pt-BR": "Portuguese"}      # (pt-BR: DeepL's name)
FIELD = re.compile(r"\{[^{}]+\}")
SHORT = re.compile(r"\{(\d+)\}")
# Texts used only here go to part 2: why a tool stopped, and other rarely seen messages
LATER = ("safety.py", "mixer/core.py", "teleport/core.py", "repair/bot.py", "restock/", "pointer.py",
         "debug_wizard.py")
# Not shown in a window: log lines (they stay English), an icon's drawing, internal sort keys
NOT_SHOWN = re.compile(r"%[sdr]|%\.\d+f|%\(\w+\)s|^M[\d.]+[ ,]|[\x00-\x08\x0b\x0c\x0e-\x1f]")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def shorten(text):
    """(the text with {1}, {2}... for its fields, [the fields])."""
    fields = []

    def one(m):
        fields.append(m.group(0))
        return "{%d}" % len(fields)
    return FIELD.sub(one, text).strip(), fields


def places(row):
    return re.findall(r"([\w/]+\.py):\d+", (row.get("Context") or "").split("Used in: ")[-1])


def later(row):
    found = places(row)
    return bool(found) and all(any(f.startswith(p) or f.endswith("/" + p) or f == p for p in LATER) for f in found)


# ------------------------------------------------------------------ making the files

def _cell(text, shade=False):
    paras = []
    for line in text.split("\n"):
        paras.append(f'<w:p><w:r><w:t xml:space="preserve">{escape(line)}</w:t></w:r></w:p>')
    fill = '<w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="EEEEEE"/></w:tcPr>' if shade else ""
    return f"<w:tc>{fill}{''.join(paras)}</w:tc>"


def write_docx(path, texts):
    rows = "".join(f"<w:tr>{_cell(t)}</w:tr>" for t in texts)
    body = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document xmlns:w="{W}"><w:body>'
            f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>'
            + "".join(f'<w:{s} w:val="single" w:sz="4" w:color="BBBBBB"/>'
                      for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
            + f'</w:tblBorders></w:tblPr><w:tblGrid><w:gridCol w:w="9000"/></w:tblGrid>{rows}</w:tbl>'
            f'<w:p/></w:body></w:document>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
                   'officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                   'relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", body)


def make():
    with open(CSV, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("English") and not NOT_SHOWN.search(r["English"])]
    first = [r for r in rows if not later(r)]
    second = [r for r in rows if later(r)]
    # (part 1 kept under the limit: what doesn't fit goes on to part 2)
    size, keep = 0, []
    for r in first:
        n = len(shorten(r["English"])[0])
        if size + n <= MOST:
            keep.append(r)
            size += n
        else:
            second.append(r)
    parts = {}
    os.makedirs(FOLDER, exist_ok=True)
    for n, part in ((1, keep), (2, second)):
        entries = []
        for r in part:
            text, fields = shorten(r["English"])
            entries.append({"key": r.get("Key", ""), "english": r["English"], "text": text, "fields": fields})
        parts[str(n)] = entries
        write_docx(os.path.join(FOLDER, NAME.format(n=n)), [e["text"] for e in entries])
        print(f"part {n}: {len(entries)} texts, {sum(len(e['text']) for e in entries):,} characters "
              f"-> texts/deepl/{NAME.format(n=n)}")
    with open(MAP, "w", encoding="utf-8") as f:
        json.dump(parts, f, ensure_ascii=False, indent=0)
    left = len(rows) - sum(len(p) for p in parts.values())
    assert left == 0, left


# ------------------------------------------------------------------ reading DeepL's file

def read_docx(path):
    """[the text of each table row] (a cell's paragraphs joined with line breaks)."""
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    ns = {"w": W}
    out = []
    for tr in root.iter(f"{{{W}}}tr"):
        lines = []
        for p in tr.iter(f"{{{W}}}p"):
            bits = []
            for el in p.iter():
                if el.tag == f"{{{W}}}t":
                    bits.append(el.text or "")
                elif el.tag in (f"{{{W}}}br", f"{{{W}}}cr"):
                    bits.append("\n")
                elif el.tag == f"{{{W}}}tab":
                    bits.append("\t")
            lines.append("".join(bits))
        out.append("\n".join(lines).strip())
    del ns
    return out


# DeepL's free version puts a row of its own first ("Subscribe to DeepL Pro to edit this document")
BANNER = re.compile(r"DeepL\.com/pro|DeepL Pro", re.I)
GAP = -2.0                     # (skipping a row in either list)
BAND = 80                      # rows DeepL may have left out or added before a row, at most
NEAR_GAP = 3                   # a weak match this close to a skipped row isn't trusted


def _likeness(src, got):
    """How surely `got` is DeepL's translation of `src` (higher: surer)."""
    import math
    score = 0.0
    a, b = sorted(SHORT.findall(src)), sorted(SHORT.findall(got))
    score += (2.0 if a else 0.5) if a == b else -4.0
    words = [w for w in re.findall(r"[A-Za-z][\w'’-]{2,}", SHORT.sub(" ", src)) if not w.islower()]
    score += min(3, sum(1 for w in set(words) if w in got)) * 1.0
    if re.findall(r"\d+", SHORT.sub(" ", src)) == re.findall(r"\d+", SHORT.sub(" ", got)):
        score += 0.3
    else:
        score -= 1.0
    score += 0.5 if src.count("\n") == got.count("\n") else -1.5
    score -= 2.0 * abs(math.log((len(got) + 8) / (len(src) + 8)))
    return score


def align(src, got):
    """([(i, j)] rows of `src` and `got` that are the same text, [i of src rows left out or unsure]):
    DeepL sometimes leaves a row out (or adds one), so they're matched by what they say."""
    n, m = len(src), len(got)
    best = {(0, 0): (0.0, None)}
    for i in range(n + 1):
        for j in range(max(0, i - BAND), min(m, i + BAND) + 1):
            if (i, j) == (0, 0):
                continue
            options = []
            if i and j and (i - 1, j - 1) in best:
                options.append((best[i - 1, j - 1][0] + _likeness(src[i - 1], got[j - 1]), (i - 1, j - 1)))
            if i and (i - 1, j) in best:
                options.append((best[i - 1, j][0] + GAP, (i - 1, j)))
            if j and (i, j - 1) in best:
                options.append((best[i, j - 1][0] + GAP, (i, j - 1)))
            if options:
                best[i, j] = max(options)
    pairs, skipped, at = [], [], (n, m)
    if at not in best:
        raise SystemExit("the rows can't be matched: too different from the part")
    while at != (0, 0):
        prev = best[at][1]
        if prev == (at[0] - 1, at[1] - 1):
            pairs.append(prev)
        elif prev[0] == at[0] - 1:
            skipped.append(prev[0])
        else:
            skipped.append(None)            # (a row DeepL added)
        at = prev
    pairs.reverse()
    gaps = [k for k, (i, j) in enumerate(pairs)
            if k and (i - pairs[k - 1][0] != 1 or j - pairs[k - 1][1] != 1)]
    weak = set()
    for g in gaps:
        for k in range(max(0, g - NEAR_GAP), min(len(pairs), g + NEAR_GAP)):
            i, j = pairs[k]
            if _likeness(src[i], got[j]) < 1.5:
                weak.add(k)
    unsure = sorted([i for i in skipped if i is not None] + [pairs[k][0] for k in weak])
    return [p for k, p in enumerate(pairs) if k not in weak], unsure


def kept_names(row):
    """The names a row's translation must keep as they are (its Context's "Keep in English: ...")."""
    m = re.search(r"Keep in English: ([^\n]+)", row.get("Context") or "")
    return [w.strip() for w in m.group(1).split(";") if w.strip()] if m else []


# Short words only one of the two languages uses (counted whole, in lower case): which one a file is in
MARKS = {"es": ("el", "los", "las", "del", "una", "y", "que", "pero", "también", "puedes", "está"),
         "pt": ("o", "os", "as", "do", "da", "uma", "e", "não", "mas", "também", "você", "está")}
WORD = re.compile(r"[a-záéíóúãõâêôçñü]+")


def language_of(texts):
    """"es", "pt" or "en" for a list of texts, by the words only one of them uses (None: can't tell)."""
    counts = {"es": 0, "pt": 0, "en": 0}
    for t in texts:
        for w in WORD.findall(t.lower()):
            for lang, marks in MARKS.items():
                if w in marks and not (w in MARKS["es"] and w in MARKS["pt"]):
                    counts[lang] += 1
            if w in ("the", "and", "you", "your", "with", "this"):
                counts["en"] += 1
    best = max(counts, key=counts.get)
    return best if counts[best] >= 20 and counts[best] > 2 * sorted(counts.values())[-2] else None


def write_csv(header, rows):
    """The CSV written whole to a new file first, then swapped in: a crash never leaves half of it."""
    new = CSV + ".new"
    with open(new, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)
    os.replace(new, CSV)


def read(path, lang, replace=False):
    if lang not in COLUMNS:
        raise SystemExit(f"language: one of {', '.join(COLUMNS)}")
    with open(MAP, encoding="utf-8") as f:
        parts = json.load(f)
    got = [t for t in read_docx(path) if not BANNER.search(t)]
    part = min(parts, key=lambda n: abs(len(parts[n]) - len(got)))
    entries = parts[part]
    if abs(len(entries) - len(got)) > max(20, len(entries) // 20):
        raise SystemExit(f"{path}: {len(got)} rows, but the parts have "
                         + " and ".join(f"{len(e)} (part {n})" for n, e in parts.items())
                         + ": not one of DeepL's translations of them?")
    seems = language_of(got)
    if seems is not None and seems != lang.split("-")[0]:
        raise SystemExit(f"{path} reads as {'English' if seems == 'en' else seems}, not {lang}: "
                         "the wrong file, or the wrong language?")
    pairs, unsure = align([e["text"] for e in entries], got)
    with open(CSV, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header, rows = reader.fieldnames, list(reader)
    keep = {r["English"]: kept_names(r) for r in rows}
    translated, problems, renamed = {}, [], []
    if unsure:
        problems.append(f"{len(unsure)} not matched with certainty (DeepL left out or added rows near them), "
                        f"so kept in English: " + "; ".join(repr(entries[i]["english"][:40]) for i in unsure))
    for i, j in pairs:
        e, text = entries[i], got[j]
        wanted = sorted(SHORT.findall(e["text"]))
        if sorted(SHORT.findall(text)) != wanted:
            problems.append(f"its {{n}} parts differ: {e['english'][:70]!r} -> {text[:70]!r}")
            continue
        back = SHORT.sub(lambda m: e["fields"][int(m.group(1)) - 1], text)
        gone = [w for w in keep.get(e["english"], ()) if w not in back]
        if gone:
            renamed.append((e["english"], gone))
            continue                             # (a game or app name translated: the English shows)
        if back.strip() and back.strip() != e["english"].strip():
            translated[e["english"]] = back
    column = COLUMNS[lang]
    if column not in header:
        raise SystemExit(f"{CSV}: no {column} column")
    filled = kept = 0
    for r in rows:
        if r["English"] in translated:
            if (r.get(column) or "").strip() and not replace:
                kept += 1                        # (already translated, maybe fixed by hand: stays)
                continue
            r[column] = translated[r["English"]]
            filled += 1
    write_csv(header, rows)
    print(f"part {part}, {column}: {filled} of {len(entries)} texts filled in texts/app_texts_translate.csv")
    if kept:
        print(f"{kept} already translated, kept as they were (--replace to take DeepL's instead)")
    if renamed:
        names = {}
        for _, gone in renamed:
            for w in gone:
                names[w] = names.get(w, 0) + 1
        print(f"{len(renamed)} kept in English: DeepL translated a name that stays as the game shows it "
              f"(most often: {', '.join(f'{w} ({n})' for w, n in sorted(names.items(), key=lambda kv: -kv[1])[:8])})")
    if problems:
        print(f"\n{len(problems)} left out (DeepL changed a {{n}} part):")
        for p in problems:
            print("  " + p)
    print("\nNext: py -3.14 tools/import_translations.py texts/app_texts_translate.csv")


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "make":
        make()
    elif len(sys.argv) in (4, 5) and sys.argv[1] == "read" and sys.argv[4:] in ([], ["--replace"]):
        read(sys.argv[2], sys.argv[3], replace=sys.argv[4:] == ["--replace"])
    else:
        raise SystemExit(__doc__)
