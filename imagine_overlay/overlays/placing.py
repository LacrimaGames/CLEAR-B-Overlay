"""Where an overlay sits on the game window, and the [dx, dy] saved for it.

Every overlay's place is saved relative to the game window's inside (its client area), so it
follows the game window when that moves or changes size:

- the buff list: dx from the left edge, or (negative) from the right edge; dy from the top;
- the others: from an anchor, a point given as fractions of the game window and of the overlay
  ((0.5, 1.0): the bottom centre of both).

A minimized window sits at (-32000, -32000) with no size, so a place worked out against it is
32000 pixels off: never saved (a fullscreen game minimizes as soon as anything else is clicked,
on Linux through Wine), and such a saved place is dropped for the overlay's usual one.
"""
MOST = 8000          # a saved dx or dy beyond this was worked out against a minimized window


def usable(game):
    """Whether game window (x, y, width, height) is one to place against: shown, not minimized."""
    x, y, w, h = game
    return w > 0 and h > 0 and x > -30000 and y > -30000


def sane(offset):
    """`offset` ([dx, dy]) if it is a place on or by the game window, else None."""
    if not offset or len(offset) != 2:
        return None
    dx, dy = offset
    if not all(type(v) in (int, float) for v in (dx, dy)) or abs(dx) > MOST or abs(dy) > MOST:
        return None
    return int(dx), int(dy)


def list_xy(offset, cw):
    """The buff list's (x, y) on a game window `cw` wide, from its [dx, dy]."""
    dx, dy = offset
    return (cw + dx if dx < 0 else dx), dy


def list_offset(x, y, w, cw):
    """The buff list's [dx, dy] for (x, y): from the right edge if it is in the right half."""
    dx = x - cw if x + w / 2 > cw / 2 else x
    return [round(dx), round(y)]


def anchored_xy(anchor, offset, w, h, cw, ch):
    """A `w` x `h` overlay's (x, y) on a `cw` x `ch` game window, from its anchor and [dx, dy]."""
    (ax, ay), (dx, dy) = anchor, offset
    return int(ax * cw + dx - ax * w), int(ay * ch + dy - ay * h)


def anchored_offset(anchor, x, y, w, h, cw, ch):
    """The [dx, dy] of a `w` x `h` overlay at (x, y) on a `cw` x `ch` game window."""
    ax, ay = anchor
    return [round(x + ax * w - ax * cw), round(y + ay * h - ay * ch)]
