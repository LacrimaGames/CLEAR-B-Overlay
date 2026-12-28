"""The game's clock: the time of day in the game, the Moon's phase, and the server's time.

The client keeps its time of day and the Moon's phase at two fixed places (the ones its compass
window shows as "1/8 MOON 12:41"); they are only read. A minute there lasts two seconds here, so a day
is 48 minutes. The Moon has 16 phases, a new one at midnight and at noon there (every 24 minutes here):
New Moon (0), 1/8 to 7/8, Full Moon (8), 7/8 to 1/8, and New Moon again after 6 hours 24 minutes.

The server's own clock isn't sent to the client. Its day changes "4:00 AM [GMT + 9]", as the game's
quests say, so the server's time shown is the PC's clock put into GMT+9.
"""
import logging
import math
import struct
import time

from .tank import GameWindow

log = logging.getLogger("clock")

MINUTES_AT = 0x192D7E8       # float: minutes into the game's day
PHASE_AT = 0x192D7F0         # int: the Moon's phase, 0 to 15
DAY = 1440                   # minutes in the game's day
SECONDS = 2.0                # seconds a game minute lasts
PHASES, NEW, FULL = 16, 0, 8
PHASE = 720                  # game minutes a phase lasts: from midnight or noon to the next
SERVER_OFFSET = 9 * 3600     # GMT+9
READ_EVERY = 0.5             # seconds between reads

COMPASS_CLASS, COMPASS = 0x1748454, 0xE      # the compass window's class, and its usual control number


def phase_name(phase):
    """"New Moon", "3/8 Moon", "Half Moon", "Full Moon"."""
    if phase == NEW:
        return "New Moon"
    if phase == FULL:
        return "Full Moon"
    return f"{short_phase(phase)} Moon"


def short_phase(phase):
    """"New", "3/8", "Half", "Full"."""
    eighths = phase if phase <= FULL else PHASES - phase
    return {0: "New", 4: "Half", 8: "Full"}.get(eighths, f"{eighths}/8")


def seconds_until(minutes, phase, wanted):
    """Seconds until the Moon's phase `wanted` begins (0: it is that phase now)."""
    phases = (wanted - phase) % PHASES
    return 0.0 if phases == 0 else (phases * PHASE - minutes % PHASE) * SECONDS


def lit(phase):
    """How much of the Moon is lit, 0 to 1: as the phase's name says ("3/8")."""
    return (phase if phase <= FULL else PHASES - phase) / 8


def server_time(now=None):
    """"05:49": the time in GMT+9."""
    return time.strftime("%H:%M", time.gmtime((time.time() if now is None else now) + SERVER_OFFSET))


def span(seconds):
    """"6:46 h", "22 min" (rounded up: "1 min" until it is there), "now"."""
    if seconds <= 0:
        return "now"
    minutes = math.ceil(seconds / 60)
    return f"{minutes // 60}:{minutes % 60:02d} h" if minutes >= 60 else f"{minutes} min"


class Now:
    """The game's time at one look: `minutes` into its day and the Moon's `phase`."""

    def __init__(self, minutes, phase, at=None):
        self.minutes, self.phase = minutes, phase
        self.at = time.time() if at is None else at

    def game_time(self):
        m = int(self.minutes)
        return f"{m // 60:02d}:{m % 60:02d}"

    def server_time(self):
        return server_time(self.at)

    def until(self, wanted):
        return span(seconds_until(self.minutes, self.phase, wanted))

    def when(self, wanted):
        """"18:35": the PC's time when phase `wanted` begins ("now" while it is on)."""
        left = seconds_until(self.minutes, self.phase, wanted)
        # (to the nearest minute: the game's clock moves in steps, the time mustn't flicker)
        return time.strftime("%H:%M", time.localtime(self.at + left + 30)) if left > 0 else "now"


def read(mem):
    """The game's time now (Now), or None if what is there can't be a time (logged out, or the
    game was updated and keeps it elsewhere)."""
    minutes = struct.unpack("<f", bytes(mem.read(MINUTES_AT, 4)))[0]
    phase = struct.unpack("<i", bytes(mem.read(PHASE_AT, 4)))[0]
    if not (math.isfinite(minutes) and 0 < minutes < DAY and 0 <= phase < PHASES):
        return None
    return Now(minutes, phase)


def expected(now=None):
    """The game's time by the PC's clock (for a preview, without a game to read): the days and the
    Moon follow each other without a break, about 19 seconds ahead of UTC's own 48 minutes."""
    now = time.time() if now is None else now
    minutes = (now + 19) / SECONDS
    return Now(minutes % DAY, int(minutes // PHASE) % PHASES, now)


class Compass(GameWindow):
    """The game's compass window (its title bar has the Moon and the time)."""

    window_class = COMPASS_CLASS

    def __init__(self, client):
        super().__init__(client)
        self.numbers = [COMPASS]         # (where it usually is: no search needed then)
