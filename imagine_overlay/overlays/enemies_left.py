"""Enemy Tracker (rooms.py): how many enemies of the room you are in are still alive, so a missed one is
found without running around for it. Three parts, each switched on by itself:

  RoomCount   how many are left, which wave it is, and what beating them opens
  RoomMap     a small map of the room: a dot for each enemy still alive, an arrow for you (not while the small
              Dungeon Guide is open: that is the same map)
  RoomArrow   with only a few left (room_arrow_from), an arrow at the game window's edge to the nearest one
              that is out of view

Reading only, in dungeons only. What the game knows of counts, drawn on your screen or not.
"""
import math

from .. import i18n as L, plugins as PG
from ..guides import mapart as MA, mapview as MV
from ..guides.steps import UNIT, outline
from ..world import Unit
from .floating import COLORS, Floating
from .marker import TargetMarker
from .panel import wrap

PAD = 8
WIDTH = 250                    # the count's width at text size 9
MAP_SHAPE = 0.68               # the small map's height by its width


def state_of(overlay):
    """The rooms.State of the room this client's character is in, or None."""
    return getattr(getattr(overlay.client, "_here", None), "state", None)


def guide_shows_it(overlay):
    """Whether the small Dungeon Guide is open, whose map is the one of the room you are in."""
    guide = getattr(overlay, "dungeon_guide", None)
    return (guide is not None and guide.small and not guide.folded and guide.has_content() and guide.enabled()
            and PG.kind_on(overlay.app, guide.kind))


def sentence(state):
    """(what the box says under the count, colour key)."""
    if state.kind == "clear":
        return ("The room is clear. The door is open." if state.door else "The room is clear."), "ready"
    if state.kind == "next":
        return "The next wave is coming.", "text"
    if state.kind == "maybe":
        return "More enemies may come.", "text"
    if state.optional:
        return "You can skip these enemies.", "ready"
    more = (state.waves or 0) - state.wave
    if more == 1:
        return "One more wave follows.", "text"
    if more > 1:
        return f"{more} more waves follow.", "text"
    return state.says, "text"


class RoomCount(Floating):
    title = "CLEAR-B Overlay: enemy tracker"
    position_key = "enemies_left_position"
    anchor = (0.0, 0.0)            # top left
    default = (16, 190)
    kind = "enemies_left"

    def enabled(self):
        return bool(self.settings().get("enemies_left_enabled", True))

    def state(self):
        return state_of(self.overlay)

    def has_content(self):
        return self.state() is not None

    def head_name(self):
        state = self.state()
        return state.label.upper() if state is not None else "ENEMY TRACKER"

    def _fonts(self):
        size = self.settings().get("enemies_left_text", 9)
        return self.font(size), self.font(size, True), self.font(size + 6, True), self.font(max(7, size - 1))

    def _lines(self, state, w):
        text, color = sentence(state)
        return [(ln, color) for ln in wrap(L.tr(text), self._fonts()[0].measure, w - 2 * PAD)] if text else []

    def size(self):
        normal, _, big, _ = self._fonts()
        w = round(WIDTH * self.settings().get("enemies_left_text", 9) / 9)
        state = self.state()
        if state is None:
            return w, 40
        h = 4 + len(self._lines(state, w)) * normal.metrics("linespace") + PAD
        return w, h + (0 if state.kind == "clear" else max(big.metrics("linespace"), 2 * normal.metrics("linespace")))

    def paint(self, c, w, h):
        state = self.state()
        if state is None:
            return
        normal, bold, big, _ = self._fonts()
        clear = state.kind == "clear"
        if not self.overlay.unlocked:
            c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["ready" if clear else "border"])
        y, line = 4, normal.metrics("linespace")
        if not clear:
            tall = max(big.metrics("linespace"), 2 * line)
            c.create_text(PAD, y + tall / 2, text=f"{state.left} left", anchor="w", font=big,
                          fill=COLORS["low"] if state.optional else COLORS["blink"] if state.left else COLORS["text"])
            right = [(f"{L.tr('of')} {state.of}", normal, "head")] if state.of else []
            if state.optional:
                right.append(("optional", bold, "text"))
            elif state.waves and state.waves > 1:
                right.append((f"wave {state.wave} of {state.waves}", bold, "text"))
            elif state.wave > 1:
                right.append((f"wave {state.wave}", bold, "text"))
            top = y + tall / 2 - len(right) * line / 2
            for i, (text, font, color) in enumerate(right):
                c.create_text(w - PAD, top + (i + 0.5) * line, text=text, anchor="e", fill=COLORS[color], font=font)
            y += tall
        for text, color in self._lines(state, w):
            c.create_text(PAD, y + line / 2, text=text, anchor="w", fill=COLORS[color], font=normal)
            y += line


class RoomMap(Floating):
    title = "CLEAR-B Overlay: room map"
    position_key = "room_map_position"
    anchor = (0.0, 0.0)            # under the count
    default = (16, 280)
    kind = "room_map"
    wait = False                   # draw a map at once (previews), not in the background

    def enabled(self):
        return bool(self.settings().get("room_map_enabled", True))

    def rooms(self):
        return getattr(getattr(self.overlay.client, "_here", None), "rooms", None)

    def has_content(self):
        state = state_of(self.overlay)
        if state is None or state.kind == "clear":
            return False
        return self.overlay.unlocked or not guide_shows_it(self.overlay)       # (unlocked: there to be moved)

    def size(self):
        w = self.settings().get("room_map_width", 250)
        return w, round(w * MAP_SHAPE)

    def paint(self, c, w, h):
        state, rooms = state_of(self.overlay), self.rooms()
        if state is None or rooms is None:
            return
        paint_room(self.app, c, 0, 0, w, h, state, rooms, self.font(8, True), self.wait)
        if not self.overlay.unlocked:
            c.create_rectangle(0, 0, w - 1, h - 1, outline=COLORS["border"])


def paint_room(app, c, x, y, w, h, state, rooms, font, wait=False):
    """The map of the room you are in, `w` x `h` at (x, y): its walls (where the floor's map is known), the
    enemies still alive, who fights on your side, and you."""
    c.create_rectangle(x, y, x + w - 1, y + h - 1, fill=MA.GROUND_HEX, outline="")
    box = rooms.room_box()
    if box is None:
        return
    view = MA.View(box, w, h, pad=6, most=1.2)
    file = rooms.map_file()
    if file and outline(file) is not None:
        places = rooms.guide.on[rooms.floor] if rooms.guide is not None and rooms.floor is not None else ()
        image = MA.maps(app).get(file, view, [q for p in places for q in p.at if view.shows(*q)], wait)
        if image is not None:
            c.create_image(x, y, image=image, anchor="nw")
    MV.enemies(c, view, x, y, state.foes, ring=state.left == 1)
    MV.allies(c, view, x, y, [f for f, _ in rooms.allies.values()], label="Ally", font=font)
    MV.you(c, view, x, y, rooms.me, rooms.heading, label="You", font=font)


class RoomArrow(TargetMarker):
    """The Target Marker's arrow (at the edge of the game window), to the nearest enemy left."""
    title = "CLEAR-B Overlay: arrow to the last enemies"
    kind = "room_arrow"

    def enabled(self):
        return bool(self.settings().get("room_arrow_enabled", True))

    def color(self):
        return COLORS["blink"]

    def scale(self, s):
        return s.get("enemies_left_text", 9) / 9

    def points(self, s):
        return True

    def target(self, now):
        """The nearest enemy that has to be beaten, once only a few are left; None as well for the one the
        Target Marker points to already."""
        here = getattr(self.overlay.client, "_here", None)
        state = getattr(here, "state", None)
        if state is None or state.kind != "fight" or state.left > self.settings().get("room_arrow_from", 3):
            return None
        me = here.rooms.me
        foes = [f for f, optional in state.foes if not optional]
        if me is None or not foes:
            return None
        foe = min(foes, key=lambda f: math.dist((f.x, f.y), me))
        marker = getattr(self.overlay, "marker", None)
        if getattr(marker, "visible", False) and marker.out and marker.says and marker.says[0] == foe.eid:
            return None
        self.foe = foe
        return Unit(foe.eid, foe.name, hp=foe.hp, max_hp=foe.max_hp, demon_type=0)

    def place(self, unit, now):
        """Where it stands; one out of the client's reach: where it was last seen, on your own height."""
        found = self.eye.place(unit.eid, now)
        if found is None:
            me = self.eye.place(getattr(self.overlay, "me", None) or -1, now)
            found = (self.foe.x * UNIT, -self.foe.y * UNIT, me[2] if me else 0.0)
        return found

    def measured(self, unit, place, now):
        return 170.0, 60.0

    def _mark(self, *args):
        self._put_away()                      # (in view: nothing to point to)
