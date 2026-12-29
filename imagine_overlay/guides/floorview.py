"""The Dungeon Guide's window for a dungeon nobody wrote steps for: the map of the floor you are on, with you and
the enemies still alive, in the same two sizes as a StepView (stepview.py). On the right of the large one are
the guide's other tabs: the text guide with the bosses and enemies, the players' routes and the drops.

Which floor you are on is the map file the game's zone table names for the room (zones.Names.file). A few
rooms have no map file in the game: there the map is empty.
"""
from .. import i18n as L, megaten as MT
from ..overlays.floating import COLORS
from ..overlays.panel import wrap
from . import mapview as MV, steps as ST
from .stepview import SMALL, StepView

LONG = 4.0                   # a floor this many times longer than wide is shown in part, around you
PART = 3.0                   # ... as much of its length as this many times its width


def around(box, me):
    """The part of a map to show: `box`, or of a very long one (Logic Space's ten rooms in a row) what is around
    you. It moves on in steps, so a picture of it can be kept."""
    x0, y0, x1, y1 = box
    w, h = max(1.0, x1 - x0), max(1.0, y1 - y0)
    if me is None or max(w, h) < LONG * min(w, h):
        return box

    def part(low, high, wide, at):
        size, step = PART * wide, wide
        start = low + step * round((at - size / 2 - low) / step)
        start = max(low, min(high - size, start))
        return start, start + size
    if w > h:
        a, b = part(x0, x1, h, me[0])
        return a, y0, b, y1
    a, b = part(y0, y1, w, me[1])
    return x0, a, x1, b


class FloorView(StepView):
    has_steps = False
    follower = None
    hint_text = "The map follows you automatically."

    def __init__(self, popup, name, file):
        self.popup, self.app = popup, popup.app
        self.name, self.opened_on = name, file
        self.bring = self.wait = False
        self.floors, self.back = [], None
        self.kept = self.marks_kept = None
        self.at, self.map_marks = {}, []

    @property
    def here(self):
        return getattr(self.popup.overlay.client, "_here", None)

    def shown_map(self):
        return getattr(self.here, "file", None) or self.opened_on, True

    def look(self):
        """Nothing to follow: shown_map() is always the floor you are on."""

    def head_text(self):
        name = self.popup.name()
        if self.popup.view == SMALL and not self.popup.folded:
            return name
        return f"{L.tr('DUNGEON GUIDE')}  ·  {name}"

    def _lay_floors(self, x, y, wide, font, zones):
        return y + 2

    def legend(self):
        return [(COLORS["blink"], False, "Enemy"), (MV.YOU, False, "You"), (MV.DOOR, True, "Door")]

    def credit(self):
        """What of it is BABEL's."""
        guide = bool(self.popup.place or self.popup.mech)
        if self.shown_map()[0] in MT.guide_maps():
            return "Guide and map: BABEL by Rubito" if guide else "Map: BABEL by Rubito"
        return "Guide: BABEL by Rubito" if guide else ""

    def box(self, outline, me):
        return around(outline.box, me)

    def no_map(self, c, x, y, w, h, font):
        c.create_text(x + w / 2, y + h / 2, text="No map is available for this floor.", fill=COLORS["faint"], font=font,
                      width=w - 20, justify="center")

    def places(self):
        return ()

    def marks(self, view, outline, font, labels):
        return []

    def _small_lines(self, w):
        from ..overlays.enemies_left import sentence
        p, state = self.popup, self.state
        bold, normal = p.font(p.text_size(), True), p.font(p.text_size())
        if state is None:
            return [("There are no enemies near you.", "faint", normal)]
        out = []
        if state.kind == "fight":
            left = L.tr(f"{state.left} of {state.of} left")
            if state.waves is not None and state.waves > 1:
                left = L.tr(f"Wave {state.wave} of {state.waves}") + "  ·  " + left
            out.append((left, "low" if state.optional else "blink", bold))
        text, color = sentence(state)
        return out + ([(ln, color, normal) for ln in wrap(L.tr(text), normal.measure, w)] if text else [])

    def clicked(self, name):
        return False


def has_map(file):
    return bool(file) and ST.outline(file) is not None
