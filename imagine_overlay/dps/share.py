"""Parse files: a fight or dungeon run from the history, saved to share for the rank table.

A parse file (".clearb-parse", JSON) holds what ranking needs and nothing personal: no
character name. The encounter, the damage (yours and your demon's), the times (ACT's and WoW's
combat time, a run's clock time), hits, the biggest hit, the parts, the damage per second, the
classes picked for the character, the date and the program's version. tools/build_rankings.py
reads these files into the rank table. Its "check" (a SHA-256 of the rest) shows a file was
changed after it was saved; it doesn't stop anyone from making one up.
"""
import hashlib
import json
import os
import re
import time

from .. import __version__
from .records import encounter

FORMAT = "clear-b-parse"
VERSION = 1
SUFFIX = ".clearb-parse"
FIELDS = ("when", "seconds", "elapsed", "you", "total", "hits", "max", "max_part", "parts", "curve",
          "run", "run_seconds")


def _check(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def make(entry, classes=(), tier=None):
    """The parse file's content for a kept fight (a history entry)."""
    body = {k: entry.get(k) for k in FIELDS if k in entry}
    body.update(format=FORMAT, version=VERSION, app=__version__, encounter=encounter(entry),
                tier=tier, classes=list(classes))
    return dict(body, check=_check(body))


def valid(data):
    """Whether `data` is an unchanged parse file with the numbers ranking needs."""
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("encounter"), str):
        return False
    body = {k: v for k, v in data.items() if k != "check"}
    if data.get("check") != _check(body):
        return False
    numbers = ("when", "seconds", "you", "total")
    return all(type(data.get(k)) in (int, float) and data[k] >= 0 for k in numbers) and data["total"] > 0


def plausible(data):
    """Its damage per second adds up to its total (as the program saves it), give or take."""
    curve = data.get("curve")
    if not isinstance(curve, dict) or not curve:
        return True               # older fights have no curve
    summed = sum(v for values in curve.values() if isinstance(values, list) for v in values
                 if type(v) in (int, float))
    return summed <= data["total"] * 1.001 + 1


def file_name(data):
    enc = re.sub(r'[\\/:*?"<>|]+', "", data["encounter"]).strip() or "parse"
    return f"{enc} {time.strftime('%Y-%m-%d %H-%M', time.localtime(data['when']))}{SUFFIX}"


def save(entry, folder, classes=(), tier=None):
    """Write the parse file into `folder`; return its path."""
    data = make(entry, classes, tier)
    path = os.path.join(folder, file_name(data))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return path
