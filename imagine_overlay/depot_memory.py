"""Remembering what's in the depository boxes, for the Gear Swapper.

The game only has a box's items once the player opened that box in this game session (one box at
a time); before that the box reads empty, like one that really is. It marks each box it has
(bazaar.loaded_boxes). What a loaded box holds is kept per character (the setting
"depository_seen": per box None, or {"at": when it was read, "items": [[slot, item, count, tarot,
soul stone], ...]}), and stands in for the boxes not loaded yet: so a set whose pieces are in
boxes isn't greyed out after the game starts again, and says where they were last seen.

It is only ever used to show where pieces are and to plan. Taking a piece out uses the box as the
game shows it once it is open: equip.run finds the piece's slot again there, and the safety
checks the item in it before dragging.
"""
import time

BOXES = 10
SLOTS = 50
REFRESH = 600.0                 # seconds: a loaded box's "last seen" time is saved again at most this often


def clean(value):
    """The setting as saved, with anything malformed dropped (a box: None)."""
    out = []
    for box in (value if isinstance(value, list) else [])[:BOXES]:
        try:
            at = float(box["at"])
            items = [[int(v) for v in it] for it in box["items"]
                     if isinstance(it, list) and len(it) == 5 and all(type(v) is int for v in it)
                     and 0 <= it[0] < SLOTS and it[1] > 0]
        except (TypeError, KeyError, ValueError):
            out.append(None)
            continue
        out.append({"at": at, "items": items})
    return out


def merge(live, loaded, kept, now=None):
    """(boxes, seen, kept, changed) of the depository:
    boxes   [[(slot, item, count, tarot, soul)] per box]: a loaded box's items as the game has them
            now (`live`, from bazaar.read_boxes(full=True); None: not found yet), else what was
            last seen in it ([] if never);
    seen    per box: when what `boxes` shows for it was last read, for a box not loaded (None:
            loaded, or never seen);
    kept    the setting, with the loaded boxes as they are now;
    changed whether `kept` changed (to save it).
    `loaded`: bazaar.loaded_boxes (None: unknown; then only empty boxes are filled in from what was
    kept, and nothing is kept: an empty box can't be told from one not loaded)."""
    now = time.time() if now is None else now
    kept = (clean(kept) + [None] * BOXES)[:BOXES]
    boxes, seen, changed = [], [], False
    for i in range(BOXES):
        here = live[i] if live is not None and i < len(live) else None
        if here is not None and loaded is not None and i < len(loaded) and loaded[i]:
            items = [list(it) for it in here]
            old = kept[i]
            if old is None or old["items"] != items or now - old["at"] >= REFRESH:
                kept[i] = {"at": now, "items": items}
                changed = True
            boxes.append([tuple(it) for it in here])
            seen.append(None)
        elif here and loaded is None:                    # (unknown: what the game has)
            boxes.append([tuple(it) for it in here])
            seen.append(None)
        elif kept[i] is not None:
            boxes.append([tuple(it) for it in kept[i]["items"]])
            seen.append(kept[i]["at"])
        else:
            boxes.append([])
            seen.append(None)
    return boxes, seen, kept, changed


def age(at, now=None):
    """How long ago `at` was, in words: "just now", "5 minutes ago", "3 hours ago", "2 days ago"."""
    seconds = max(0.0, (time.time() if now is None else now) - at)
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = int(seconds // size)
            return (f"{n} {unit}s ago" if n != 1 else
                    f"{n} {unit} ago")
    return "just now"
