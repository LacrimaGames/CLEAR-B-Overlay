"""Build the rank table (imagine_overlay/dps/ranking_table.py) from shared parse files.

    py -3.14 tools/build_rankings.py <folder with .clearb-parse files> [--since YYYY-MM-DD]

Every .clearb-parse file in the folder (and its subfolders) is read. Files that were changed
after they were saved, or whose damage per second doesn't add up to their total, are skipped,
and so is the same parse sent twice. --since leaves out parses from before that day (after a
patch changed how much damage everyone does). The next release ships the new table, and every
player's parses are ranked against it from then on.
"""
import argparse
import datetime
import glob
import json
import os
import pprint
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from imagine_overlay.dps import share                       # noqa: E402
from imagine_overlay.dps.history import fight_dps            # noqa: E402
from imagine_overlay.dps.ranking import key                  # noqa: E402

OUT = os.path.join(ROOT, "imagine_overlay", "dps", "ranking_table.py")
HEADER = ("# The reference parses the ranks are worked out against. Made by tools/build_rankings.py from\n"
          "# shared parse files; don't edit by hand.\n")


def read(folder, since=None):
    """The usable parses in `folder`, and what was skipped and why."""
    parses, skipped, seen = [], [], set()
    for path in sorted(glob.glob(os.path.join(folder, "**", "*" + share.SUFFIX), recursive=True)):
        name = os.path.relpath(path, folder)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            skipped.append((name, f"unreadable ({e})"))
            continue
        if not share.valid(data):
            skipped.append((name, "changed after it was saved, or not a parse file"))
        elif not share.plausible(data):
            skipped.append((name, "its damage per second doesn't add up to its total"))
        elif since and data["when"] < since:
            skipped.append((name, "older than --since"))
        elif data["check"] in seen:
            skipped.append((name, "the same parse again"))
        else:
            seen.add(data["check"])
            parses.append(data)
    return parses, skipped


def table(parses, made):
    encounters = {}
    for p in parses:
        enc = p["encounter"] if not p.get("tier") else f"{p['encounter']} [{p['tier']}]"
        entry = encounters.setdefault(enc, {key(m, d): [] for m in ("act", "wow") for d in (True, False)})
        for m in ("act", "wow"):
            for d in (True, False):
                entry[key(m, d)].append(round(fight_dps(p, m, d)))
    for entry in encounters.values():
        for values in entry.values():
            values.sort()
    return {"made": made, "parses": len(parses), "encounters": dict(sorted(encounters.items()))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("folder")
    ap.add_argument("--since", help="leave out parses from before this day (YYYY-MM-DD)")
    args = ap.parse_args()
    since = datetime.datetime.strptime(args.since, "%Y-%m-%d").timestamp() if args.since else None
    parses, skipped = read(args.folder, since)
    for name, why in skipped:
        print(f"skipped {name}: {why}")
    data = table(parses, datetime.date.today().isoformat())
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER + "TABLE = " + pprint.pformat(data, width=100, sort_dicts=False) + "\n")
    print(f"\n{len(parses)} parses on {len(data['encounters'])} encounters -> {OUT}")
    for enc, entry in data["encounters"].items():
        wow = entry["wow_all"]
        print(f"  {enc}: {len(wow)} parses, WoW DPS {wow[0]:,} .. {wow[-1]:,} (median {wow[len(wow) // 2]:,})")


if __name__ == "__main__":
    main()
