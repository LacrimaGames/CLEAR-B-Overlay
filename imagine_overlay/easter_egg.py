"""The easter egg ("Activate easter egg", under the characters on the left; on): a falling metal
pipe whenever your character or your demon dies.

A death is seen by reading HP (world.hp_of, reading only): the character's or its summoned
demon's HP was above 0 at the last look and is 0 now. It plays once per death and is ready again
after a revive. While nothing can be read (a loading screen, the demon unsummoned) nothing counts.

The sound is an MP3, played by Windows itself (MCI: no extra library).
"""
import ctypes
import logging
import time

from . import world
from .storage import asset

log = logging.getLogger("easter_egg")

SOUND = asset("metal-pipe.mp3")
PARTNER_EVERY = 5.0          # seconds between looks at which entity the summoned demon is
ALIAS = "clearb_pipe"


class Deaths:
    """One client's character and demon: whether either died since the last look."""

    def __init__(self):
        self.hp = {}                  # {entity: HP at the last look}
        self.partner = None           # the summoned demon's entity
        self.partner_at = 0.0

    def _partner(self, client):
        now = time.monotonic()
        if now - self.partner_at >= PARTNER_EVERY:
            self.partner_at = now
            try:
                p = client.reads.partner()
                self.partner = p.get("demonEntity") if isinstance(p, dict) else None
            except Exception:
                self.partner = None
        return self.partner

    def died(self, client):
        """True once for each death of the character or its demon (since the last look)."""
        try:
            me = client.reads.me()
        except Exception:
            return False
        died = False
        for eid in (me, self._partner(client)):
            if not eid:
                continue
            hp = world.hp_of(client, eid)
            if hp is None:                  # can't be read now: not a death, and no change
                continue
            before = self.hp.get(eid)
            if before is not None and before > 0 and hp <= 0:
                died = True
            self.hp[eid] = hp
        return died


class Pipe:
    """The sound, opened once and played from the start each time."""

    def __init__(self, path=SOUND):
        self.path = path
        self.opened = False
        self.mci = getattr(ctypes, "windll", None) and ctypes.windll.winmm.mciSendStringW

    def _send(self, command):
        if not self.mci:
            return 1
        return self.mci(command, None, 0, None)

    def play(self):
        try:
            if not self.opened:
                if self._send(f'open "{self.path}" type mpegvideo alias {ALIAS}') != 0:
                    log.warning("can't open the easter egg's sound")
                    return
                self.opened = True
            self._send(f"play {ALIAS} from 0")
        except Exception as e:
            log.debug("easter egg sound failed: %s", e)

    def close(self):
        if self.opened:
            self._send(f"close {ALIAS}")
            self.opened = False
