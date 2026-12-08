"""Buttons drawn inside an overlay's own window (the ⚙, and the durability list's ▾).

Windows lets the mouse through a whole window or not at all, so a locked overlay, which must let
clicks through to the game, can't simply have a button in it. Instead the window lets the mouse
through everywhere until the cursor is over one of its buttons: then (looked at every 30 ms,
App.watch_clicks) it takes clicks, and becomes the active window so that the game doesn't see
the click either. Off the buttons again, the mouse goes through and the game gets its focus back.

One window per overlay: the buttons can't fall behind it, hide under it or flicker.
"""
from ..winutil import overlay_shown, overlay_style, wine_mode

BUTTON = 18          # a button's size, in pixels


class Spot:
    """Where a button is on screen, for placing its quick panel next to it (place_by reads it
    like a window)."""

    def __init__(self, top, x, y):
        self.top, self.x, self.y = top, x, y

    def winfo_rootx(self):
        return self.top.winfo_rootx() + self.x

    def winfo_rooty(self):
        return self.top.winfo_rooty() + self.y


def inside(window, x, y):
    """Whether screen point (x, y) is on `window` (shown)."""
    try:
        left, top = window.winfo_rootx(), window.winfo_rooty()
        return overlay_shown(window) and left <= x < left + window.winfo_width() and \
            top <= y < top + window.winfo_height()
    except Exception:          # closed meanwhile
        return False


class HasButtons:
    """For an overlay window (self.top, self.canvas) that draws buttons into itself.

    Fill in: owner() (the client's BuffOverlay: focus, panels, unlocked), pressed(name) (a
    button was clicked) and redraw() (draw again, e.g. for the hover colour). paint_* code
    records each button in self.zones while drawing it.

    CLICKS_IN_WINE: in Wine mode too, the window takes clicks while the cursor is on one of its
    buttons (without moving the focus): bars made of buttons (the gear sets bar, the teleport
    hotbar), useless otherwise while locked. Other overlays let every click through there."""

    CLICKS_IN_WINE = False

    def init_buttons(self):
        self.zones = {}            # {name: (x0, y0, x1, y1)} in the window, as last drawn
        self.hover = None          # the button the cursor is on
        self.click_through = None  # the window's mouse style, as last set

    def zone_here(self, x, y):
        """The button at window point (x, y), or None."""
        return next((n for n, (x0, y0, x1, y1) in self.zones.items() if x0 <= x < x1 and y0 <= y < y1), None)

    def zone_at(self, x, y):
        """The button at screen point (x, y), or None."""
        if not self.visible or not self.zones:
            return None
        try:
            return self.zone_here(x - self.top.winfo_rootx(), y - self.top.winfo_rooty())
        except Exception:
            return None

    def spot(self, name):
        x0, y0, _, _ = self.zones[name]
        return Spot(self.top, x0, y0)

    def mouse_style(self):
        """Let the mouse through, unless unlocked (to drag) or on a button (in Wine mode: unless
        unlocked, the buttons taking clicks then; or, CLICKS_IN_WINE, on a button too)."""
        through = not self.owner().unlocked and (self.hover is None or (wine_mode() and not self.CLICKS_IN_WINE))
        if self.click_through != through:
            self.click_through = through
            overlay_style(self.top, click_through=through)

    def pointer_at(self, x, y):
        """Every 30 ms: the cursor is at screen (x, y)."""
        hover = self.zone_at(x, y)
        if hover == self.hover:
            return
        self.hover = hover
        if self.visible:
            self.mouse_style()
            owner = self.owner()
            if hover is not None and not wine_mode():
                owner.take_focus(self.top)       # the game mustn't see the click
            else:
                self.top.after(150, owner.give_back_focus)
            self.redraw()

    def press(self, e):
        """A click on the window: a button's, or (unlocked) the start of a drag."""
        name = self.zone_here(e.x, e.y)
        if name is not None:
            self.drag = None
            self.pressed(name)
            return True
        return False

    def lose_hover(self):
        self.hover = None

    def button_colors(self, name, panel_kind):
        """(lit) for a button: hovered, or its quick panel open."""
        return self.hover == name or self.owner().panel_is(panel_kind)
