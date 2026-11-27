"""Ranks for parses, like FFLogs': how many of the reference parses on the same encounter a parse
beats, as a percentile with a colour.

The reference parses come with the program (ranking_table.py, made by tools/build_rankings.py
from parse files that players shared). A parse keeps its raw numbers, and its rank is worked out
whenever it is shown, so a newer table ranks every parse anew.

A table entry per encounter (and tier, once known) holds the reference DPS for each way of
counting: "act_all", "act_you", "wow_all", "wow_you" (ACT or WoW time; with the demon's damage
or yours alone), sorted.
"""
import bisect

from . import ranking_table
from .history import fight_dps
from .records import encounter

# FFLogs' colours, from the lowest percentile each starts at
COLORS = [(100, "#e5cc80"), (99, "#e268a8"), (95, "#ff8000"), (75, "#a335ee"), (50, "#0070ff"),
          (25, "#1eff00"), (0, "#9d9d9d")]
FEW = 10                  # fewer reference parses than this: the rank is rough


def key(mode, demon):
    return f"{mode}_{'all' if demon else 'you'}"


def table():
    return ranking_table.TABLE


def references(enc, mode, demon, data=None):
    """The sorted reference DPS on `enc`, counted the given way ([] if none)."""
    data = data if data is not None else table()
    entry = data.get("encounters", {}).get(enc) or {}
    values = entry.get(key(mode, demon)) or []
    return values if all(type(v) in (int, float) for v in values) else []


def percentile(value, refs):
    """0-100: the share of `refs` (sorted) below `value`, ties counted half; 100 for the best."""
    if not refs:
        return None
    below = bisect.bisect_left(refs, value)
    equal = bisect.bisect_right(refs, value) - below
    if below + equal == len(refs) and value >= refs[-1]:
        return 100
    return int(100 * (below + equal / 2) / len(refs))


def color(pct):
    for start, c in COLORS:
        if pct >= start:
            return c
    return COLORS[-1][1]


def rank(entry, mode, demon, data=None):
    """(percentile, colour, number of reference parses) of a kept parse, or None if its
    encounter isn't in the table."""
    refs = references(encounter(entry), mode, demon, data)
    pct = percentile(fight_dps(entry, mode, demon), refs)
    return None if pct is None else (pct, color(pct), len(refs))


def label(r):
    """"87", or "87 (rough)" against few reference parses; "" without a rank."""
    if r is None:
        return ""
    pct, _, n = r
    return f"{pct} (rough)" if n < FEW else str(pct)
