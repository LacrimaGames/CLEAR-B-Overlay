"""How your target reacts to each of your skills, and of your demon's (Skill Colours: overlays/
skill_range.py): it is weak to it, resists, nulls, absorbs or reflects it. Read only.

A skill's element is the byte at +0x08 of its record (reach.py): the target's affinity slot (affinities.py)
+ 2, so 8 is Fire and 11 Almighty. 13 and 14 are Expel and Death; 15, 16 and 21 heal, support or are
passive and have no affinity. 1 (WEAPON) takes the element of what you attack with, in this order:

  an effect on you that changes it (IMBUED: a bullet skill, an imbuement, ...),
  the ammunition you have equipped, unless it has none of its own,
  the weapon you have equipped.

The element of an item is the byte at +0x08 of its data in the item table (bazaar.py), numbered the same;
+0x2B tells a weapon (0x0D) from ammunition (0x0E). All of it read 2026-12-29 on two clients.

Only attacks are looked at (ATTACKS): a talk skill, a guard or a dodge has an element number too.
"""
import logging
import math
import struct

from . import equip as E, reach as R

log = logging.getLogger("reach")

WEAK, RESIST, NULL, ABSORB, REFLECT = KINDS = ("weak", "resist", "null", "absorb", "reflect")
SPECIAL = {1: NULL, 2: REFLECT, 3: ABSORB}   # affinities.py: NULL, REFLECT, DRAIN
MOSTLY = 50            # percent: a special affinity below this seldom happens, and the resistance counts
LEAST = 10             # percent: a resistance or weakness below this isn't worth a colour

WEAPON = 1             # an element number: that of your weapon
SLOT_OF = 2            # an element number - this: the affinity slot
NAMED = frozenset({*range(0, 13), 15, 16, 17, 18})       # the slots that are affinities (9: Almighty)
ATTACKS = frozenset({0, 1, 2, 3, 4})         # a skill's action: attack, incantation, rush, shot, rapid
TALK = frozenset({8, 9, 10})                 # ... greet, threaten, taunt, ...
ON_ENEMIES = frozenset({0, R.ENEMY})         # who it is used on: nobody (it hits what is around you), an enemy
FIRE, ICE, ELECTRIC, ALMIGHTY, FORCE, EXPEL, DEATH, MYSTIC, NERVE, MIND = 8, 9, 10, 11, 12, 13, 14, 17, 18, 19
# {status effect: the element it gives your weapon}
IMBUED = {
    7037: ICE, 7040: ELECTRIC, 7041: FORCE, 7060: FIRE,                 # Freezing, Thunderous, Sonic, Flame Bullet
    7055: FIRE, 7056: ICE, 7057: ELECTRIC, 7058: FORCE,                 # Flame, Freezing, Thunder, Sonic Weapon
    7071: FIRE, 7072: ICE, 7073: ELECTRIC, 7074: FORCE, 7075: ALMIGHTY, # Ethereal Greatsword
    4005: FIRE, 4006: ICE, 4007: ELECTRIC, 4008: FORCE,                 # Element Chance
    571: FIRE, 572: ICE, 573: ELECTRIC, 574: FORCE, 575: EXPEL, 576: DEATH, 577: ALMIGHTY,      # imbuements
    589: MYSTIC, 590: MIND, 591: NERVE,
}
ITEM_ELEMENT, ITEM_KIND = 0x08, 0x2B         # in an item's data
WEAPON_KIND, AMMO_KIND = 0x0D, 0x0E
EFFECTS_EVERY = 0.5                          # seconds between looks at the effects on you (1 ms)
WORN_EVERY = 2.0                             # ... at what you have equipped (1.5 ms)


def reaction(resist, special):
    """How a demon with this resistance (percent) and special affinity (affinities.py) reacts, or None: it
    takes normal damage."""
    kind, strength = (special % 10, special // 10) if special > 0 else (0, 0)
    if kind in SPECIAL and strength >= MOSTLY:
        return SPECIAL[kind]
    if resist >= 100:
        return NULL
    return RESIST if resist >= LEAST else WEAK if resist <= -LEAST else None


def is_attack(reach):
    """Whether a skill hits enemies: only those have a colour."""
    return reach is not None and reach.action in ATTACKS and reach.who in ON_ENEMIES


def at_enemies(reach):
    """Whether a skill is one for the rows at the target: an attack, or another skill used on an enemy from
    a distance (Dekaja); not a talk skill."""
    return is_attack(reach) or (reach is not None and reach.who == R.ENEMY and reach.range > 0 and reach.action not in TALK)


class Weapon:
    """The element of what one client's character attacks with."""

    def __init__(self, client):
        self.client = client
        self.own = None                      # (Memory, Reads): equip.read_bag needs its own
        self.items = {}                      # {item: (its element, its kind)}
        self.effects, self.effects_at = (), -math.inf
        self.worn, self.worn_at = None, -math.inf        # the element of the ammunition or weapon

    def element(self, now):
        """The element number, or None: not known (nothing equipped)."""
        if now - self.effects_at >= EFFECTS_EVERY:
            self.effects_at = now
            self.effects = tuple(int(n) for n in self.client.game.character_effects().get("effects", {}))
        for n in IMBUED:                     # (in its order: a skill's before an item's)
            if n in self.effects:
                return IMBUED[n]
        if now - self.worn_at >= WORN_EVERY:
            self.worn_at = now
            self.worn = self._worn()
        return self.worn

    def _worn(self):
        found = {}
        for piece in self._bag().values():
            if piece.worn:
                element, kind = self.item(piece.item)
                if element:
                    found[kind] = element
        return found.get(AMMO_KIND) or found.get(WEAPON_KIND)

    def _bag(self):
        if self.own is None:
            from . import addresses as ADDR
            from .bundle import memory as M, reads as RD
            mem = M.Memory(self.client.pid)
            self.own = (mem, ADDR.keep(RD.Reads(mem), mem))
        return E.read_bag(self.own[1], self.own[0])

    def item(self, item):
        """(its element, its kind) from the item table; (0, 0) for one that isn't in it."""
        if item not in self.items:
            from .bundle import reads as RD
            m = self.client.mem
            head = m.u32(m.u32(RD.ITEM_DATA) + RD.ITEM_MAP)
            node, found = m.u32(head + 4), (0, 0)
            for _ in range(64):
                if not node or node == head:
                    break
                left, _, right, key, record = struct.unpack("<5I", m.read(node, 20))
                if key == item:
                    raw = m.read(record, ITEM_KIND + 1)
                    if struct.unpack_from("<I", raw)[0] == item:
                        found = raw[ITEM_ELEMENT], raw[ITEM_KIND]
                    break
                node = left if item < key else right
            self.items[item] = found
        return self.items[item]


class Reactions:
    """How the target of one client reacts to the skills of its character and its demon."""

    def __init__(self, overlay, reach):
        self.overlay, self.reach = overlay, reach        # (reach: the client's SkillReach)
        self.weapon = Weapon(overlay.client)

    def _numbers(self, now):
        target = self.reach.target(now)
        if target is None:
            return None
        return self.overlay.app.affinities.numbers(self.overlay.client, target.dtype)

    def _to(self, reach, numbers, element):
        slot = element - SLOT_OF if element else -1
        return reaction(*numbers[slot]) if slot in NAMED else None

    def of(self, skills, now):
        """{skill: one of KINDS} for those of `skills` that don't do normal damage to your target."""
        numbers = self._numbers(now) if skills else None
        if numbers is None:
            return {}
        self.reach.look_at_table(now)
        out = {}
        for n in skills:
            reach = self.reach.reach(n)
            if is_attack(reach):
                element = self.weapon.element(now) if reach.element == WEAPON else reach.element
                kind = self._to(reach, numbers, element)
                if kind:
                    out[n] = kind
        return out

    def of_demon(self, now):
        """{place on the skill bar: one of KINDS} for your demon's skills. (Its weapon-based ones have no
        colour: what it attacks with isn't known.)"""
        numbers = self._numbers(now)
        if numbers is None:
            return {}
        kinds = {place: self._to(skill.reach, numbers, skill.reach.element)
                 for place, skill in self.reach.skills_of_demon(now).items()
                 if is_attack(skill.reach) and skill.reach.element != WEAPON}
        return {place: kind for place, kind in kinds.items() if kind}
