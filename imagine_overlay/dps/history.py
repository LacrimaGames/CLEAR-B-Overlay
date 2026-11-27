"""The DPS meter's history: every finished fight of every character, kept in dps_history.json.

A fight is kept as a summary (when, how long by ACT's clock and by WoW's, DPS, total and your
own share of it, hits, biggest hit, the parts and the targets) with its damage per second, yours
and your demon's (for the DPS tab's graph; fights from before 1.4.0 have none), newest first, at
most KEEP per character. The window works DPS out again from these, the way the settings say.
"""
import json
import logging
import os

from ..storage import DATA_DIR, atomic_write

log = logging.getLogger("dps.history")
PATH = os.path.join(DATA_DIR, "dps_history.json")
KEEP = 200


def summary(fight):
    return {
        "when": round(fight.wall), "seconds": round(fight.duration(), 1), "dps": round(fight.dps()),
        "elapsed": round(fight.duration(mode="wow"), 1), "you": fight.by_source.get("you", 0),
        "total": fight.total, "hits": fight.hits, "max": fight.biggest[0], "max_part": fight.biggest[1],
        "target": fight.top_target(), "parts": dict(fight.parts),
        "targets": dict(sorted(fight.targets.items(), key=lambda kv: -kv[1])[:5]),
        "curve": fight.per_second(),
        "run": fight.run is not None,        # a whole dungeon run: DPS over its time in combat,
        "run_seconds": round(fight.run_time(), 1) if fight.run is not None else None,   # its clock time
        "place": fight.place,                # and the dungeon's name
    }


def curve_lists(entry):
    """{source: [damage per second]} of a kept fight, or {} (older entries, or damaged ones)."""
    curve = entry.get("curve")
    if not isinstance(curve, dict):
        return {}
    return {src: [v if type(v) in (int, float) else 0 for v in values]
            for src, values in curve.items() if isinstance(values, list) and values}


def run_target(entry):
    """What the history shows as a kept fight's main target: a dungeon run's dungeon."""
    if entry.get("run") is True:
        place = entry.get("place") if isinstance(entry.get("place"), str) else ""
        return place or f"Dungeon run: {entry['target']}"
    return entry["target"]


def fight_dps(entry, mode, include_demon):
    """A kept fight's DPS, counted as the settings say (older entries lack "elapsed"/"you")."""
    seconds = entry.get("elapsed", entry["seconds"]) if mode == "wow" else entry["seconds"]
    damage = entry["total"] if include_demon else entry.get("you", entry["total"] - entry["parts"].get("Demon", 0))
    return damage / max(seconds, 1.0)


def _valid(entry):
    numbers = ("when", "seconds", "dps", "total", "hits", "max")
    return (isinstance(entry, dict) and all(type(entry.get(k)) in (int, float) for k in numbers)
            and isinstance(entry.get("target"), str) and isinstance(entry.get("max_part"), str)
            and all(isinstance(entry.get(k), dict) for k in ("parts", "targets")))


class History:
    def __init__(self, path=None):
        self.path = path or PATH
        self.version = 0           # changes whenever the history does (for the window to redraw)
        self.data = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                self.data = {str(name): [e for e in fights if _valid(e)][:KEEP]
                             for name, fights in saved.items() if isinstance(fights, list)}
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log.warning("dps_history.json unreadable (%s); starting a new one", e)

    def fights(self, name):
        return self.data.get(name, [])

    def add(self, name, fight):
        """Keep `fight`; returns its entry (or None if there is nothing to keep)."""
        if not name or fight.total <= 0:
            return None
        fights = self.data.setdefault(name, [])
        entry = summary(fight)
        fights.insert(0, entry)
        del fights[KEEP:]
        self._save()
        return entry

    def clear(self, name):
        self.data.pop(name, None)
        self._save()

    def _save(self):
        self.version += 1
        try:
            atomic_write(self.path, json.dumps(self.data, ensure_ascii=False))
        except OSError as e:
            log.warning("can't save the DPS history: %s", e)
