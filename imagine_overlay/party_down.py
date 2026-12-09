"""A party member died (Overlays, Party frames, "When a party member dies"): for healers and
supports, seen at once even in a busy fight. Their party frame pulses red with DOWN until they
are revived, a banner over the game says who (the callouts' own banner), and a ping plays once
per death. Optionally for their demons too, and only while you're in a dungeon.

Read from what the party frames read (world.party: each member's HP, their demon's); a member
is down while their HP is 0 (with a known maximum). When the party frames are off, the party is
read for this alone, once a second. It only reads: nothing is clicked, reviving stays yours.
"""
import logging
import time

from . import callouts as CO, zones as Z
from .buffs import sounds

log = logging.getLogger("party_down")

BANNER_SHOW = 8.0           # seconds the banner shows
PULSE_EVERY = 0.5           # the frame's pulse: bright, then dim, this long each
READ_EVERY = 1.0            # seconds between reads of the party while the party frames are off
KEYS = ("down_pulse", "down_banner", "down_sound", "down_demons", "down_dungeon_only")


def is_down(unit):
    """Whether this party member (or demon) is dead: HP 0, with a maximum known."""
    return bool(unit is not None and unit.max_hp and unit.hp is not None and unit.hp <= 0)


def pulse_on(now=None):
    """The pulse's bright half."""
    now = time.monotonic() if now is None else now
    return int(now / PULSE_EVERY) % 2 == 0


class PartyDown:
    """One client's watch on its party (BuffOverlay.party_down)."""

    def __init__(self, overlay):
        self.overlay = overlay
        self.down = set()           # entity numbers of those down now
        self.read_at = -1e9

    def settings(self):
        return self.overlay.settings()

    def wanted(self):
        s = self.settings()
        return any(s.get(k, True) for k in ("down_pulse", "down_banner", "down_sound"))

    def tick(self):
        """With the party frames off: read the party for this alone (once a second)."""
        party = self.overlay.party
        if party.enabled() or not self.wanted():
            return
        now = time.monotonic()
        if now - self.read_at < READ_EVERY:
            return
        self.read_at = now
        try:
            from . import world
            self.feed(world.party(self.overlay.client))
        except Exception as e:
            log.debug("%s: party not read: %s", self.overlay.client.label(), e)

    def _units(self, members):
        demons = self.settings().get("down_demons", False)
        for m in members:
            yield m
            if demons and m.demon is not None:
                yield m.demon

    def feed(self, members, now=None):
        """The party as just read: those newly down are told about. [(unit)] newly down."""
        now = time.monotonic() if now is None else now
        down = {u.eid: u for u in self._units(members) if is_down(u)}
        new = [u for eid, u in down.items() if eid not in self.down]
        self.down = set(down)
        if not new or not self.wanted():
            return []
        s = self.settings()
        if s.get("down_dungeon_only", False) and not self._in_dungeon():
            return []
        for u in new:
            log.info("%s: %s is down", self.overlay.client.label(), u.name)
            if s.get("down_banner", True):
                banner = getattr(self.overlay, "callouts", None)
                if banner is not None:
                    banner.add(CO.Alert({"color": "red", "always": True}, f"{u.name or 'A party member'} is down",
                                        "Party member died · revive them", now, None, now + BANNER_SHOW,
                                        key=("down", u.eid)))
        if s.get("down_sound", True) and self.overlay.sounds_allowed():
            sounds.play("down")
        return new

    def _in_dungeon(self):
        try:
            return (Z.area(int(self.overlay.client.reads.zone())) or 0) >= Z.DUNGEON_FROM
        except Exception:
            return False

    def pulsing(self, unit):
        """Whether `unit`'s frame is drawn pulsing now."""
        return unit is not None and unit.eid in self.down and self.settings().get("down_pulse", True)
