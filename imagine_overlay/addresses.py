"""The game's parts (its player, its list of characters, its clock, ...) stay where they are while it
runs, but the bundle's reader looks each of them up anew for every read, which is most of what a read
costs. Here, for the readers the overlays use, a part's address is kept for KEEP_FOR seconds (watched
2026-12-28: the target's read 2.0 → 0.2 ms, your effects' 6.5 → 0.9 ms).

Before each use it is looked at whether the same kind of part is still there (its first four bytes);
if not, it is looked up again. Only parts the game keeps all the time (LASTING): what comes and goes (a
dialogue, say) is looked up every time. The readers of the automations and of their safety checks
(safety.py) don't use this.

The list of all parts is walked for every other look-up (365 small reads, 2 ms), twice to see whether you
talk to an NPC: it is walked once for all look-ups within SHARE_FOR seconds.
"""
import time

KEEP_FOR = 4.0
SHARE_FOR = 0.005        # no longer than one look for a conversation took before: nothing older is ever used
# the bundle's reads.py: the clock, the camera, the characters, the player, the ways, the tables; the party (world.py)
LASTING = frozenset({102, 253, 254, 256, 257, 258, 259})


def keep(reads, mem):
    """Make `reads` (its subsystem()) keep the addresses of the LASTING parts, and walk the list of all
    parts once for the look-ups of a moment. Returns `reads`."""
    forget_walk = share_walk(reads)
    look_up, kept = reads.subsystem, {}

    def subsystem(number, *args, **kw):
        if number not in LASTING:
            return look_up(number, *args, **kw)
        key, now = (number, args, tuple(kw.items())), time.monotonic()
        address, kind, when = kept.get(key, (0, None, 0.0))
        if address and now - when < KEEP_FOR:
            try:
                if mem.u32(address) == kind:
                    return address
            except Exception:
                pass                         # (not there any more)
        forget_walk()                        # (kept for seconds: only from a walk of its own)
        address = look_up(number, *args, **kw)
        try:
            kept[key] = (address, mem.u32(address), now) if address else (0, None, 0.0)
        except Exception:
            kept.pop(key, None)
        return address

    reads.subsystem = subsystem
    return reads


def share_walk(reads):
    """The list of all parts, as `reads` walks it ([(address, number, state)]), kept for SHARE_FOR
    seconds. Returns what forgets it: the next look-up walks anew. (A reader without that walk, another
    version of the bundle's, stays as it is.)"""
    walk = getattr(reads, "_subsystem_walk", None)
    if not callable(walk):
        return lambda: None
    nothing = (None, 0.0)
    last = [nothing]                             # (one entry, replaced whole: safe from any thread)

    def shared(*args, **kw):
        if args or kw:
            return walk(*args, **kw)
        found, when = last[0]
        if found is None or not 0 <= time.monotonic() - when < SHARE_FOR:
            when = time.monotonic()              # (from before the walk: its own time counts too)
            found = walk()                       # (one that fails raises, and isn't kept)
            last[0] = (found, when)
        return list(found)

    def forget():
        last[0] = nothing

    reads._subsystem_walk = shared
    return forget
