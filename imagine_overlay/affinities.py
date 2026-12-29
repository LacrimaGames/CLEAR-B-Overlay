"""Enemy affinities: what an enemy reflects, drains, nulls and is weak to, from the game's own
demon data (read once, read-only).

Every demon type (enemies are demon types too; their variants, such as "Nightmare ...", are types
of their own) has a 1152-byte record in the client's devil table (reads.DEVIL_DATA). In it:

  +0x3B0  23 x int16  resistance in percent: the damage taken is 100 - it (-100: 200% damage)
  +0x3DE  23 x int16  a special affinity: strength * 10 + kind, kind 1 null, 2 reflect, 3 drain
                      (1002: reflects 100%; 251: nulls 25%; 0: none)

The slots, checked against the game's affinity tables of Jack Frost, Harpy and Shiisaa:
"""
import logging
import struct
import time

log = logging.getLogger("affinities")

RESIST_AT, SPECIAL_AT, SLOTS = 0x3B0, 0x3DE, 23
RETRY = 30.0          # seconds before a failed read is tried again
SLOT_NAMES = {0: "Slash", 1: "Thrust", 2: "Blunt", 3: "Handgun", 4: "Penetrate", 5: "Spread",
              6: "Fire", 7: "Ice", 8: "Electric", 10: "Force", 11: "Expel", 12: "Death",
              15: "Mystic", 16: "Nerve", 17: "Mind", 18: "Words of Power"}
# Short codes for the target frame (the game's own, with HGUN for Handgun), and a colour for each.
SHORT = {0: "SLSH", 1: "THRU", 2: "BLNT", 3: "HGUN", 4: "PENE", 5: "SPRD", 6: "FIRE", 7: "ICE",
         8: "ELEC", 10: "FRCE", 11: "XPEL", 12: "DETH", 15: "MYST", 16: "NERV", 17: "MIND", 18: "WRDS"}
SLOT_COLORS = {6: "#ff8a3d", 7: "#7fd4ff", 8: "#ffe14d", 10: "#8be07a", 11: "#fff6c8", 12: "#c58cff",
               15: "#ff8ad8", 16: "#e0c060", 17: "#b0a0ff", 18: "#d0d0d0"}     # physical: grey
PHYSICAL_COLOR = "#c8cdd2"
# slots 9, 13, 14 and 19-22 aren't named yet (Almighty, Curative, Support, Special, Suicide are
# among them): they are left out.
NULL, REFLECT, DRAIN = 1, 2, 3
KIND_NAMES = {NULL: "null", REFLECT: "reflect", DRAIN: "drain"}


class Affinity:
    __slots__ = ("slot", "name", "short", "color", "resist", "kind", "strength")

    def __init__(self, slot, resist, code):
        self.slot, self.name, self.resist = slot, SLOT_NAMES[slot], resist
        self.short, self.color = SHORT[slot], SLOT_COLORS.get(slot, PHYSICAL_COLOR)
        self.kind, self.strength = (code % 10, code // 10) if code > 0 else (0, 0)

    @property
    def damage(self):
        """Damage taken in percent (before null, reflect and drain)."""
        return 100 - self.resist

    def __repr__(self):
        special = f" {KIND_NAMES.get(self.kind, self.kind)} {self.strength}%" if self.kind else ""
        return f"{self.name} {self.damage}%{special}"


SPAN = SPECIAL_AT + 2 * SLOTS - RESIST_AT      # the bytes of a record parse() needs, from RESIST_AT


def parse(record, base=0):
    """[Affinity] of the named slots, from a devil record's bytes (`record` starting at offset
    `base` of the record: 0 for a whole record, RESIST_AT for just the affinity part)."""
    resist = struct.unpack_from(f"<{SLOTS}h", record, RESIST_AT - base)
    special = struct.unpack_from(f"<{SLOTS}h", record, SPECIAL_AT - base)
    return [Affinity(i, resist[i], special[i]) for i in sorted(SLOT_NAMES)]


def summary(affinities, weak_most=2):
    """(reflected and drained [Affinity], the strongest weaknesses [Affinity]): what the target
    frame shows. A weakness is damage taken over 100% that isn't nulled, reflected or drained."""
    turned = [a for a in affinities if a.kind in (REFLECT, DRAIN)]
    weak = sorted((a for a in affinities if a.resist < 0 and a.kind == 0), key=lambda a: (a.resist, a.slot))
    return turned, weak[:weak_most]


class Table:
    """Affinities by demon type. Each client's devil table is indexed once (where each type's
    record is: the addresses differ from client to client), and a type's affinities are read
    the first time it is targeted, then kept (they are the same in every client)."""

    def __init__(self):
        self.by_type = {}          # demon type -> [Affinity] (or None: no such type)
        self.slots = {}            # demon type -> [(resistance, special affinity)] of every slot (or None)
        self.failed = {}           # demon type -> when reading it last failed

    def _index(self, reads):
        from .bundle import reads as RD
        found = {}
        for view, off in reads._table(RD.DEVIL_DATA, RD.DEVIL_RECORD):
            dtype = struct.unpack_from("<I", bytes(view.data[off:off + 4]))[0]
            found.setdefault(dtype, view.address + off)
        log.info("devil table indexed: %s demon types", len(found))
        return found

    def address(self, client, demon_type):
        """Where `demon_type`'s record is in `client`, or None: no such type."""
        if getattr(client, "devil_index", None) is None:
            client.devil_index = self._index(client.reads)
        return client.devil_index.get(demon_type)

    def of(self, client, demon_type):
        """The affinities of `demon_type`, read through `client` (which keeps its own index,
        so a client that closes takes its addresses with it)."""
        if demon_type in self.by_type:
            return self.by_type[demon_type]
        if time.monotonic() - self.failed.get(demon_type, -RETRY) < RETRY:
            return None
        try:
            address = self.address(client, demon_type)
            self.by_type[demon_type] = None if address is None else \
                parse(client.reads.m.read(address + RESIST_AT, SPAN), base=RESIST_AT)
        except Exception as e:
            self.failed[demon_type] = time.monotonic()
            log.warning("affinities of demon type %s can't be read (%s); trying again in %.0fs",
                        demon_type, e, RETRY)
            return None
        return self.by_type[demon_type]

    def numbers(self, client, demon_type):
        """[(resistance, special affinity)] of `demon_type` for all SLOTS, the unnamed ones too (elements.py),
        or None: no such type."""
        if demon_type not in self.slots:
            address = self.address(client, demon_type)
            raw = None if address is None else client.reads.m.read(address + RESIST_AT, SPAN)
            self.slots[demon_type] = None if raw is None else list(zip(
                struct.unpack_from(f"<{SLOTS}h", raw), struct.unpack_from(f"<{SLOTS}h", raw, SPECIAL_AT - RESIST_AT)))
        return self.slots[demon_type]
