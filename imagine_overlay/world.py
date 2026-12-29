"""Others in the game world: the current target, and the party.

Read-only, from the client's memory, through IMAGINATION's reader (some of these are its
internal readers, so a bundle update can change them; every reader here fails softly).

- Every entity the client knows (players, demons, enemies) has a record (Reads.entity_records):
  its name as text at +8, max HP at +0x88, HP at +0x8C, and its status effects
  (Reads._effects), with seconds left, the same as the character's own.
- The party is a list of 0x50-byte entries at the party subsystem (102) + 0x9C: entity ID,
  name (a std::string at +8), HP and MP (u16 pairs at +0x22 and +0x26), the member's demon's
  entity ID and type (+0x38, +0x3C) and its HP (+0x40). A member far away has no entity record:
  then only the party entry is known.
"""
import logging
import struct
import time
from dataclasses import dataclass, field

log = logging.getLogger("world")

NAME_AT, MAX_HP_AT, HP_AT, LEVEL_AT = 0x08, 0x88, 0x8C, 0x84
# your character's XP in this level and the XP the level takes (u64 each; found 2026-12-08 on two
# characters, level 96 and 97: the second is the game's own table's figure for the level)
XP_AT, XP_NEXT_AT = 0xA0, 0xA8
PARTY_SUBSYSTEM, PARTY_LIST_AT, MEMBER_SIZE, MOST_MEMBERS = 102, 0x9C, 0x50, 8


@dataclass
class Unit:
    """A target or party member (or a member's demon)."""
    eid: int
    name: str
    hp: int | None = None
    max_hp: int | None = None
    mp: int | None = None
    max_mp: int | None = None
    effects: dict | None = None      # {status ID: stacks}; None when it is out of reach
    left: dict = field(default_factory=dict)    # {status ID: seconds left}
    demon: "Unit | None" = None
    demon_type: int | None = None    # an enemy's demon type (for its affinities)
    record: int | None = None        # its entity record's address (enemy_casts reads its action there)

    @property
    def hp_fraction(self):
        return max(0.0, min(1.0, self.hp / self.max_hp)) if self.hp is not None and self.max_hp else None


def _ints(d):
    return {int(k): v for k, v in d.items()}


def _record(reads, eid):
    try:
        base = reads.entity_records(eid)[0]
        return base or None
    except Exception:
        return None


def entity(client, eid, name=None):
    """The Unit of entity `eid` from its record, or None when the client doesn't have it."""
    reads, m = client.reads, client.mem
    base = _record(reads, eid)
    if base is None:
        return None
    try:
        raw = m.read(base, HP_AT + 4)
        max_hp, hp = struct.unpack_from("<ii", raw, MAX_HP_AT)
        if name is None:
            name = raw[NAME_AT:NAME_AT + 32].split(b"\0", 1)[0].decode("cp932", "replace")
        effects, left = reads._effects(base)
        return Unit(eid, name, hp if 0 <= hp else None, max_hp if max_hp > 0 else None,
                    effects=_ints(effects), left=_ints(left), record=base)
    except Exception as e:
        log.debug("entity %s: %s", eid, e)
        return None


def level(client):
    """The character's level (a byte at +0x84 of its record; a demon's record has its level
    there too), or None if it can't be read."""
    try:
        base = _record(client.reads, client.reads.me())
        if base is None:
            return None
        lv = client.mem.read(base + LEVEL_AT, 1)[0]
        return lv if 1 <= lv <= 255 else None
    except Exception:
        return None


def xp(client):
    """(level, XP in this level, XP the level takes) of your character, or None."""
    try:
        base = _record(client.reads, client.reads.me())
        if base is None:
            return None
        raw = client.mem.read(base + LEVEL_AT, 1) + client.mem.read(base + XP_AT, 16)
        level = raw[0]
        have, need = struct.unpack_from("<QQ", raw, 1)
        if not 1 <= level <= 255 or need <= 0 or have > need:
            return None
        return level, have, need
    except Exception:
        return None


BAG_SHARED = 1.0            # seconds a read of the bag serves every overlay that wants one


def bag(client, now=None):
    """client.reads.inventory(), read once for all that want it within BAG_SHARED seconds (the bag
    space badge, the supplies badge, the run log). Don't change what it returns: it is shared."""
    now = time.monotonic() if now is None else now
    kept = getattr(client, "bag_read", None)
    if kept is not None and kept[2] is client.reads and 0 <= now - kept[0] < BAG_SHARED:
        return kept[1]
    held = client.reads.inventory()
    try:
        client.bag_read = (now, held, client.reads)
    except AttributeError:
        pass
    return held


def target(client):
    """The Unit the character has targeted, or None. An enemy is named after its demon."""
    try:
        eid = client.reads.target()
    except Exception:
        return None
    if eid is None or eid < 0:
        return None
    # An enemy's name and type, looked up among the enemies once per target (the list is long
    # in a crowd, and the target is read several times a second).
    known = getattr(client, "target_kind", None)
    if known and known[0] == eid:
        _, name, dtype = known
    else:
        name = dtype = None
        try:
            enemy = next((e for e in client.reads.enemies() if e["entityID"] == eid), None)
            if enemy:
                dtype = enemy["type"]
                name = client.demon_name(dtype)
                client.target_kind = (eid, name, dtype)     # found: no need to look again
        except Exception:
            pass
    unit = entity(client, eid, name)
    if unit is not None:
        unit.demon_type = dtype
    return unit


def _text(m, at):
    """A 32-bit MSVC std::string at `at`."""
    size, capacity = struct.unpack("<II", m.read(at + 16, 8))
    if not 0 <= size <= 64:
        return ""
    raw = m.read(at, size) if capacity < 16 else m.read(struct.unpack("<I", m.read(at, 4))[0], size)
    return raw.decode("cp932", "replace")


def party(client):
    """The other party members as Units (with their demons), in party order; [] if none."""
    reads, m = client.reads, client.mem
    try:
        at = reads.subsystem(PARTY_SUBSYSTEM)
        if not at:                    # (no party: the game has no party list at all)
            return []
        begin, end = struct.unpack("<II", m.read(at + PARTY_LIST_AT, 8))
    except Exception as e:
        log.debug("no party list: %s", e)
        return []
    count, rest = divmod(end - begin, MEMBER_SIZE)
    if rest or not 0 < count <= MOST_MEMBERS:
        return []
    members = []
    for i in range(count):
        try:
            raw = m.read(begin + i * MEMBER_SIZE, MEMBER_SIZE)
            eid = struct.unpack_from("<I", raw, 0)[0]
            name = _text(m, begin + i * MEMBER_SIZE + 8)
            a, b, c, d = struct.unpack_from("<4H", raw, 0x22)
            demon_eid, demon_type = struct.unpack_from("<II", raw, 0x38)
            da, db = struct.unpack_from("<2H", raw, 0x40)
        except Exception as e:
            log.debug("party entry %s: %s", i, e)
            continue
        unit = entity(client, eid, name) or Unit(eid, name)
        if unit.hp is None:           # out of reach: the party entry's numbers
            unit.hp, unit.max_hp = min(a, b), max(a, b)
        unit.mp, unit.max_mp = min(c, d), max(c, d)
        if demon_eid and demon_type:
            demon_name = client.demon_name(demon_type)
            demon = entity(client, demon_eid, demon_name) or Unit(demon_eid, demon_name)
            if demon.hp is None:
                demon.hp, demon.max_hp = min(da, db), max(da, db)
            unit.demon = demon
        members.append(unit)
    return members
