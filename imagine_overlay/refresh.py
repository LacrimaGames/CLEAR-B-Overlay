"""How often the overlays follow the game: the Refresh speed setting (Overlays, General).

Three stops, for all characters. Every one keeps the slow-PC brake (app.next_poll: an update that
takes long makes the next wait twice as long), so a slow PC follows the game less often rather
than stutter.

  poll_ms      the overlays follow the game (where the game's windows are, what shows)
  read_every   seconds between reads of your buffs, target, party and durability; the four are
               read one a poll, not all at once (BuffOverlay.tick), so no single update is long
  talk_every   seconds between looks at whether you talk to an NPC or trade (the overlays hide)
  cast_ms      the target's cast (one small read), about this often; a new target every
               second time (App._cast_tick)
  marker_ms    the Target Marker is moved to where the target is (App._marker_tick): with every
               picture of the game, or on Slow about every second one
"""

SPEEDS = {
    "slow": {"poll_ms": 150, "read_every": 0.75, "talk_every": 0.3, "cast_ms": 50, "marker_ms": 33},
    "normal": {"poll_ms": 100, "read_every": 0.5, "talk_every": 0.15, "cast_ms": 33, "marker_ms": 15},
    "fast": {"poll_ms": 50, "read_every": 0.25, "talk_every": 0.075, "cast_ms": 16, "marker_ms": 15},
}
NAMES = ("slow", "normal", "fast")
LABELS = {"slow": "Slow", "normal": "Normal", "fast": "Fast"}
NOTES = {"slow": "Lowest CPU usage. Overlays may update slightly later than the game.",
         "normal": "Standard update rate and CPU usage. Recommended for most PCs.",
         "fast": "Overlays update roughly twice as often, providing smoother cast bars and faster hiding during "
                 "conversations. Uses about twice as much CPU as Normal mode."}
DEFAULT = "normal"

CURRENT = dict(SPEEDS[DEFAULT], name=DEFAULT)


def apply(name):
    """Use speed `name` from now on (an unknown one: Normal)."""
    name = name if name in SPEEDS else DEFAULT
    CURRENT.update(SPEEDS[name], name=name)
    return name


def get(key):
    return CURRENT[key]
