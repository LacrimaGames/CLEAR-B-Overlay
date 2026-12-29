"""The enemies around a client's character, read once for all who look at them (reading only): the
callouts (callouts.py) and the death recap (death_recap.py), each about five times a second.

Until 1.22.0 each of the two read the whole list, and every enemy's action, for itself. Now the
one that looks second within SHARE_FOR gets what the first one read.
"""
import time
from dataclasses import dataclass

from . import enemy_casts as EC, world

IGNORED = {"Fly"}               # Abaddon's flies: never looked at
RECORDS_PER_LOOK = 6            # new enemies' entity records looked up in one look (the rest: the next)
SHARE_FOR = 0.1                 # seconds one look serves the other one who looks
EMPTY_EVERY = 1.0               # seconds between looks while there is no enemy (look(patient=True))


@dataclass
class Enemy:
    dtype: int
    name: str
    ignored: bool
    record: int | None = None
    action: tuple | None = None      # enemy_casts.read_action's, at this look (None: not known)
    at: tuple | None = None          # where it stands, in the game's coordinates (x, y)


class Nearby:
    """One client's enemies: {entity number: Enemy}."""

    def __init__(self):
        self.enemies = {}
        self.at = None               # when they were last read

    def look(self, client, now=None, patient=False):
        """The enemies now. `patient`: with none around at the last look, they're looked for once
        every EMPTY_EVERY only."""
        now = time.monotonic() if now is None else now
        if self.at is not None and 0 <= now - self.at < (EMPTY_EVERY if patient and not self.enemies else SHARE_FOR):
            return self.enemies
        reads, m = client.reads, client.mem
        found, lookups = {}, 0
        for e in reads.enemies() or ():
            eid, dtype = e["entityID"], e["type"]
            enemy = self.enemies.get(eid)
            if enemy is None or enemy.dtype != dtype:       # (a new one, or its number given to another)
                name = client.demon_name(dtype) or "An enemy"
                enemy = Enemy(dtype, name, name in IGNORED)
            found[eid] = enemy
            enemy.action = None
            enemy.at = (e["currentX"], e["currentY"]) if "currentX" in e and "currentY" in e else enemy.at
            if enemy.ignored:
                continue
            if enemy.record is None:
                if lookups >= RECORDS_PER_LOOK:
                    continue                    # (the next look: no long look when many come at once)
                lookups += 1
                enemy.record = world._record(reads, eid)
                if enemy.record is None:
                    continue
            enemy.action = EC.read_action(m, enemy.record)
            if enemy.action is None:
                enemy.record = None             # (moved: looked up again next time)
        self.enemies, self.at = found, now
        return found


def nearby(client):
    """`client`'s Nearby (made when first needed)."""
    kept = getattr(client, "_nearby", None)
    if kept is None:
        kept = client._nearby = Nearby()
    return kept
