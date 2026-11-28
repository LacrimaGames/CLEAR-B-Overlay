"""The top 3 parses per dungeon or boss, per character, kept for good (dps_records.json).

A parse is a fight's summary from the history (history.summary). Its encounter is the dungeon
for a dungeon run ("Shibuya Quartz (!)") and the enemy that took the most damage otherwise.
Which parses are the best depends on whether the demon's damage counts, so for every encounter
the parses in the top 3 either way are kept, and the top 3 shown follow the settings. Clearing the fight history leaves them; only a better
parse pushes one out. The first time, they are filled from the fight history.
"""
import json
import logging
import os

from .. import zones
from ..storage import DATA_DIR, atomic_write
from .history import fight_dps

log = logging.getLogger("dps.records")
PATH = os.path.join(DATA_DIR, "dps_records.json")
TOP = 3
COUNTINGS = (True, False)            # with the demon's damage, and without


def encounter(entry):
    """What a parse is ranked within: the dungeon of a run (by the name it stands for: a run
    named after a room counts for its dungeon), else its main target."""
    if entry.get("run") is True and isinstance(entry.get("place"), str) and entry["place"].strip("? "):
        return zones.canonical(entry["place"])
    return entry.get("target") or ""


def _same(a, b):
    return a.get("when") == b.get("when") and a.get("total") == b.get("total")


class Records:
    def __init__(self, path=PATH, history=None):
        self.path = path
        self.version = 0
        self.data = {}            # {character: {encounter: [parse, ...]}}
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                self.data = {str(name): {str(enc): [p for p in parses if isinstance(p, dict)
                                                    and type(p.get("total")) in (int, float)
                                                    and type(p.get("seconds")) in (int, float)]
                                         for enc, parses in encs.items() if isinstance(parses, list)}
                             for name, encs in saved.items() if isinstance(encs, dict)}
        except FileNotFoundError:
            if history is not None:          # the first time: from the fights kept so far
                for name, fights in history.data.items():
                    for entry in reversed(fights):
                        self.add(name, entry, save=False)
                self._save()
        except (OSError, ValueError) as e:
            log.warning("dps_records.json unreadable (%s); starting new records", e)

    def add(self, name, entry, save=True):
        """Keep `entry` if it is among the best on its encounter, any way DPS is counted.
        Returns True if it was kept."""
        enc = encounter(entry)
        if not name or not enc or not entry.get("total"):
            return False
        kept = self.data.setdefault(name, {})
        for key in [k for k in kept if k != enc and zones.canonical(k) == enc]:
            kept.setdefault(enc, []).extend(kept.pop(key))       # kept under another name of it
        parses = kept.setdefault(enc, [])
        if any(_same(p, entry) for p in parses):
            return False
        parses.append(entry)
        keep = []
        for demon in COUNTINGS:
            for p in sorted(parses, key=lambda p: -fight_dps(p, demon))[:TOP]:
                if not any(p is k for k in keep):
                    keep.append(p)
        parses[:] = sorted(keep, key=lambda p: p.get("when", 0))
        kept = any(p is entry for p in parses)
        if save and kept:
            self._save()
        return kept

    def top(self, name, enc, demon):
        """The best parses (at most 3) on `enc`, best first, counted the given way."""
        parses = [p for key, ps in self.data.get(name, {}).items() if zones.canonical(key) == enc for p in ps]
        return sorted(parses, key=lambda p: -fight_dps(p, demon))[:TOP]

    def encounters(self, name):
        return list(dict.fromkeys(zones.canonical(k) for k in self.data.get(name, {})))

    def place_of(self, name, entry, demon):
        """1, 2 or 3 if `entry` is in its encounter's top 3 (counted the given way), else None."""
        for i, p in enumerate(self.top(name, encounter(entry), demon)):
            if _same(p, entry):
                return i + 1
        return None

    def forget(self, name):
        """Forget `name`'s top parses. Saved only if it had any: a file that couldn't be read
        at start-up (self.data empty) is never overwritten by this."""
        if self.data.pop(name, None) is not None:
            self._save()

    def _save(self):
        self.version += 1
        try:
            atomic_write(self.path, json.dumps(self.data, ensure_ascii=False))
        except OSError as e:
            log.warning("can't save the DPS records: %s", e)
