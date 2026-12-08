"""The death recap (like WoW's): when your character dies, what hit it in its last seconds.

Reading only, about five times a second per client (App._recap_tick):

- your HP (your entity record: world.MAX_HP_AT, then HP);
- every enemy's current action (enemy_casts.read_action): a skill landing (phase LANDING) aimed
  at you is noted with who used it, the skill's name and its element (enemy_casts.SkillBook);
- an HP loss is put down to the last skill that landed on you at most LAND_WINDOW seconds
  before (several hits of one skill count as one line); one with nothing landed before it is
  "Damage" from an unseen source (an attack that isn't a skill, damage over time, a fall); an
  HP gain is a heal (the game doesn't say whose).

When HP reaches 0 (from above 0), a Recap of the last WINDOW seconds is made: the overlay
(overlays/recap.py) shows it until you are revived or SHOW_FOR seconds have passed. Only your
own character's: nobody else's numbers, nothing saved, nothing sent.
"""
import logging
import struct
import time
from collections import deque
from dataclasses import dataclass, field

from . import enemy_casts as EC, world

log = logging.getLogger("recap")

WINDOW = 15.0               # seconds of hits and heals kept (and shown)
LAND_WINDOW = EC.DAMAGE_WINDOW   # an HP loss this soon after a skill landed on you is put down to it
MERGE_HEALS = 1.0           # heals this close together are one line
SHOW_FOR = 60.0             # seconds a recap shows at most (it goes at once when you're revived)
MOST_LINES = 8              # lines shown (the latest)
RECORDS_PER_LOOK = 6        # new enemies' records looked up in one look (the rest: the next)
IGNORED = {"Fly"}           # (as the callouts: Abaddon's flies)
ME_EVERY = 3.0              # seconds between looks for your own entity number (each read of the
                            # game's lists costs about 2 ms: a look reads only the enemies' list)


@dataclass
class Line:
    at: float               # time.monotonic() of its first hit (or heal)
    kind: str               # "hit" or "heal"
    amount: int
    hp: int                 # your HP after it
    who: str = ""           # the enemy whose skill it was ("" not known)
    what: str = ""          # the skill's name
    element: str = ""
    key: tuple = ()         # (enemy, skill, when it landed): one skill's hits as one line
    eid: int | None = None  # the enemy's entity number


@dataclass
class Recap:
    at: float
    lines: list             # [Line], the oldest first
    max_hp: int | None
    distance: float | None = None     # your distance to what killed you, when known

    @property
    def killer(self):
        """(who, what) of the last hit, or ("", "")."""
        hit = next((l for l in reversed(self.lines) if l.kind == "hit"), None)
        return (hit.who, hit.what) if hit else ("", "")

    def title(self):
        who, what = self.killer
        if what:
            return f"You died to {what}"
        return f"You died to {who}" if who else "You died"


@dataclass
class _Enemy:
    name: str
    record: int | None = None
    landed: tuple | None = None     # (skill, clock) of the landing seen last


@dataclass
class Recorder:
    """One client's: its HP and what landed on it lately."""
    hp: int | None = None
    max_hp: int | None = None
    me: int | None = None
    record: int | None = None
    me_at: float = -1e9
    enemies: dict = field(default_factory=dict)       # entity number: _Enemy
    landed: deque = field(default_factory=lambda: deque(maxlen=32))   # (at, eid, who, Skill, clock)
    lines: deque = field(default_factory=lambda: deque(maxlen=64))
    recap: Recap | None = None      # the last death's, while it shows

    def _my_hp(self, client, now):
        reads = client.reads
        if self.record is not None and now - self.me_at < ME_EVERY:
            me = self.me
        else:
            me, self.me_at = reads.me(), now
        if me != self.me or self.record is None:
            self.me, self.hp, self.lines = me, None, deque(maxlen=64)
            self.record = world._record(reads, me) if me else None
            if self.record is None:
                return None, None
        try:
            max_hp, hp = struct.unpack("<ii", client.mem.read(self.record + world.MAX_HP_AT, 8))
        except Exception:
            self.record = None
            return None, None
        return (hp if hp >= 0 else None), (max_hp if max_hp > 0 else None)

    def _enemies(self, client, book, now):
        """Skills that landed on you since the last look, noted in self.landed."""
        reads, m = client.reads, client.mem
        here, lookups = set(), 0
        for e in reads.enemies() or ():
            eid, dtype = e["entityID"], e["type"]
            here.add(eid)
            enemy = self.enemies.get(eid)
            if enemy is None:
                enemy = self.enemies[eid] = _Enemy(client.demon_name(dtype) or "An enemy")
            if enemy.name in IGNORED:
                continue
            if enemy.record is None:
                if lookups >= RECORDS_PER_LOOK:
                    continue
                lookups += 1
                enemy.record = world._record(reads, eid)
                if enemy.record is None:
                    continue
            action = EC.read_action(m, enemy.record)
            if action is None:
                enemy.record = None
                continue
            phase, number, clock, aim = action
            if phase != EC.LANDING or not number:
                if phase != EC.LANDING:
                    enemy.landed = None
                continue
            if aim != self.me or enemy.landed == (number, clock):
                continue
            enemy.landed = (number, clock)
            skill = book.get(number) if book is not None else None
            self.landed.append((now, eid, enemy.name, skill, clock))
        for eid in list(self.enemies):
            if eid not in here:
                del self.enemies[eid]

    def note(self, now, hp, max_hp):
        """Your HP now: a hit or a heal noted; a Recap when you have just died."""
        before, self.hp = self.hp, hp
        if max_hp:
            self.max_hp = max_hp
        while self.lines and now - self.lines[0].at > WINDOW:
            self.lines.popleft()
        if hp is None or before is None or hp == before:
            if hp is not None and hp > 0 and self.recap is not None:
                self.recap = None            # (revived)
            return None
        if hp > before:
            last = self.lines[-1] if self.lines else None
            if last is not None and last.kind == "heal" and now - last.at <= MERGE_HEALS:
                last.amount += hp - before
                last.hp = hp
            else:
                self.lines.append(Line(now, "heal", hp - before, hp))
            if hp > 0:
                self.recap = None            # (revived)
            return None
        source = next((l for l in reversed(self.landed) if 0 <= now - l[0] <= LAND_WINDOW), None)
        if source is not None:
            at, eid, who, skill, clock = source
            key = (eid, skill.number if skill else None, clock)
            what = skill.name if skill else "a skill"
            element = (skill.element or "") if skill else ""
        else:
            eid, who, what, element, key = None, "", "", "", ()
        last = self.lines[-1] if self.lines else None
        if key and last is not None and last.kind == "hit" and last.key == key:
            last.amount += before - hp       # (another hit of the same skill)
            last.hp = hp
        else:
            self.lines.append(Line(now, "hit", before - hp, hp, who, what, element, key, eid))
        if hp <= 0 < before:
            self.recap = Recap(now, list(self.lines)[-MOST_LINES:], self.max_hp)
            log.info("death recap: %s (%s lines)", self.recap.title(), len(self.recap.lines))
            return self.recap
        return None

    def look(self, client, book, now=None):
        """One look (reading only): the new Recap when the character has just died, else None."""
        now = time.monotonic() if now is None else now
        hp, max_hp = self._my_hp(client, now)
        try:
            self._enemies(client, book, now)
        except Exception as e:
            log.debug("%s: recap: enemies not read: %s", getattr(client, "name", "?"), e)
        recap = self.note(now, hp, max_hp)
        if recap is not None:
            hit = next((l for l in reversed(recap.lines) if l.kind == "hit" and l.eid is not None), None)
            if hit is not None:
                try:
                    reads = client.reads
                    me, it = reads.position(reads.me()), reads.position(hit.eid)
                    if me and it:
                        recap.distance = ((me["x"] - it["x"]) ** 2 + (me["y"] - it["y"]) ** 2) ** 0.5
                except Exception:
                    pass
        if self.recap is not None and now - self.recap.at > SHOW_FOR:
            self.recap = None
        return recap
