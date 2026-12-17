"""Fetch the community spreadsheet "DataTickets" (every ticket and voucher, the items they give and
each item's three slots, extracted from the game files) and keep what the Item Lookup uses in
assets/items/item_lookup.json:

  items     {item number: {"n": name, "s1": [the set cell's lines], "s2": [the basic stats, as the
            sheet's codes: "PDEF(0) +11", or in words], "s3": [the characteristics' lines],
            "t": [ticket numbers], and from the SnowSheet: "src" {slot: "snow" or "snow+game"},
            "from" [[where it drops, [notes]]], "en" (an English name), "type", "mf"},
            "p": the piece (snowsheet.PIECES: its type, else what its name says)}
  tickets   {ticket number: {"n": name, "c": [[choice name, [[item, quantity], ...]], ...],
            "en": its English name from the SnowSheet}}
  source    where and when it was taken

An item's slots: S1 its set (its pieces and the set bonus), S2 its basic stats, S3 its special
effects, each in its own cell of the sheet. Item numbers are the game's own.

Then the community's "SnowSheet: New Moon Gear Reference" is merged in (tools/snowsheet.py): it
is the more up to date, so its slots win. It's an .xlsx saved by hand (--snow); its rows are
kept in tools/snowsheet_rows.json, used when --snow isn't given.

Run before a release:  py -3.14 tools/update_item_lookup.py  [--from <the sheet saved as CSV>]
                       [--snow <the SnowSheet saved as .xlsx>]
"""
import argparse
import csv
import datetime
import io
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from imagine_overlay import tls  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import snowsheet  # noqa: E402

SHEET_ID = "1ic7JVOXpDF3FSA32QqLVjIOFxuXZRUiOZbRRgxVGkmU"
GID = "506555926"
URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={GID}"
PAGE = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid={GID}"
OUT = os.path.join(ROOT, "assets", "items", "item_lookup.json")
SNOW_ROWS = os.path.join(ROOT, "tools", "snowsheet_rows.json")
SNOW_NAME = "SnowSheet: New Moon Gear Reference (by Darkpawra)"


def cell(row, j):
    return row[j].strip() if j < len(row) else ""


def lines(text):
    return [s.strip() for s in text.split("\n") if s.strip()]


def is_items_row(row):
    """A choice's first row: item numbers in the even columns from 2 on (never their [names])."""
    cols = range(2, len(row), 2)
    return any(cell(row, j).isdigit() for j in cols) and not any(cell(row, j).startswith("[") for j in cols)


def parse(text):
    """The sheet's CSV -> (items, tickets). After the example at its top, each choice is five rows:
    the item numbers and quantities (the ticket's number and name on its first choice), the
    items' [names], the choice's name (column 1) with each item's S1 beside it, each item's S2,
    each item's S3 (an item's slots in the column right of its number)."""
    rows = list(csv.reader(io.StringIO(text)))
    start = next(i for i, r in enumerate(rows) if r and r[0].startswith("End of example")) + 1
    items, tickets, current, i = {}, {}, None, start
    while i < len(rows):
        row = rows[i]
        if not is_items_row(row):
            i += 1
            continue
        if cell(row, 0).isdigit():
            current = cell(row, 0)
            tickets[current] = {"n": cell(row, 1).strip("[]").strip(), "c": []}
        if current is None:
            i += 1
            continue
        block = rows[i:i + 5] + [[]] * 5
        names, choice, s2, s3 = block[1], block[2], block[3], block[4]
        given = []
        for j in range(2, len(row), 2):
            if not cell(row, j).isdigit():
                continue
            number = cell(row, j)
            quantity = int(cell(row, j + 1)) if cell(row, j + 1).isdigit() else 1
            given.append([int(number), quantity])
            item = items.setdefault(number, {"n": cell(names, j).strip("[]").strip() or f"Item {number}",
                                             "s1": [], "s2": [], "s3": [], "t": []})
            for key, source in (("s1", cell(choice, j + 1)), ("s2", cell(s2, j + 1)), ("s3", cell(s3, j + 1))):
                if not item[key]:
                    item[key] = lines(source)
            if int(current) not in item["t"]:
                item["t"].append(int(current))
        tickets[current]["c"].append([cell(choice, 1), given])
        i += 5
    return items, tickets


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--from", dest="path", help="the sheet saved as CSV (else it is downloaded)")
    ap.add_argument("--snow", help="the SnowSheet saved as .xlsx (else its rows kept from last time)")
    ap.add_argument("--no-snow", action="store_true",
                    help="without the SnowSheet (its slots, names and drop places left out of the data)")
    args = ap.parse_args()
    if not args.snow and not args.no_snow and not os.path.exists(SNOW_ROWS):
        raise SystemExit(f"{os.path.relpath(SNOW_ROWS, ROOT)} is missing: give the SnowSheet with --snow "
                         "<file.xlsx> (or --no-snow to make the data without it)")
    if args.path:
        with open(args.path, encoding="utf-8") as f:
            text = f.read()
    else:
        with urllib.request.urlopen(URL, timeout=60, context=tls.context()) as r:
            text = r.read().decode("utf-8")
    items, tickets = parse(text)
    source = {"sheet": PAGE, "taken": datetime.date.today().isoformat()}
    if args.snow:
        rows = {"taken": datetime.date.fromtimestamp(os.path.getmtime(args.snow)).isoformat(),
                "rows": snowsheet.rows(args.snow)}
        with open(SNOW_ROWS, "w", encoding="utf-8", newline="\n") as f:
            json.dump(rows, f, ensure_ascii=False, indent=0)
    elif os.path.exists(SNOW_ROWS) and not args.no_snow:
        with open(SNOW_ROWS, encoding="utf-8") as f:
            rows = json.load(f)
    else:
        rows = None
    if rows:
        from imagine_overlay import item_lookup
        from imagine_overlay.gear import _known_names
        items, matched = snowsheet.merge(items, tickets, rows["rows"], _known_names(), item_lookup.stat)
        for number, en in snowsheet.ticket_names(rows["rows"], tickets).items():
            tickets[number]["en"] = en
        source.update(snow=SNOW_NAME, snow_taken=rows["taken"])
        hows = {}
        for x in matched:
            hows[x["how"]] = hows.get(x["how"], 0) + 1
        print("SnowSheet rows:", ", ".join(f"{n} {k}" for k, n in sorted(hows.items(), key=lambda kv: -kv[1])))
    try:
        from imagine_overlay.gear import _known_names
        game_names = _known_names()
    except Exception:
        game_names = {}
    for number, item in items.items():
        p = snowsheet.piece(item.get("type"), item.get("n"), item.get("en"), game_names.get(number))
        if p:
            item["p"] = p
    data = {"source": source, "items": items, "tickets": tickets}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(items)} items, {len(tickets)} tickets -> {OUT} ({os.path.getsize(OUT) // 1024} KB)")


if __name__ == "__main__":
    main()
