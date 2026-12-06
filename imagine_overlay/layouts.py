"""How the dashboard's banner arranges the character's picture and its demon's recording
(Settings, Dashboard, Demon layout).

"Beside you" is the plain one: the picture, and the recording (made smaller until no higher than
DEMON_H) in front of its right side. The others need the picture or the recording
changed first: scaled, darker, tinted, see-through, turned, with a soft glow behind. prepare()
does that (art.py, in a thread: a few seconds for a recording) and place() says where each part
goes on a banner of a given width.
"""
import math
from dataclasses import dataclass

from . import art

BANNER_H = 250
PORTRAIT_H = 246                    # rows of the picture shown, as dashboard.PORTRAIT_H
DEMON_H = 190                       # "Beside you": the recording halved, thirded... until no higher
CLOSE_ROWS = 175                    # Close-up: the picture's rows kept (head to about the waist)


@dataclass(frozen=True)
class Layout:
    key: str
    name: str
    demon_h: int = 0                # the recording scaled to this high ...
    demon_w: int = 0                # ... and no wider than this (0: "Beside you", not scaled)
    player: str = "full"            # "full", "small" (a little smaller), "close" (head to waist, larger)
    mirror: bool = False            # the demon turned the other way
    dark: float = 1.0               # its colours times this
    tint: float = 0.0               # moved this much toward the theme's second accent
    fade: float = 1.0               # its alpha times this
    glow: str = ""                  # "accent" or "accent2": a soft halo behind it in that colour
    glow_radius: int = 10
    glow_strength: float = 0.45
    top_cut: int = 0                # rows of the scaled recording above the banner, left out


LAYOUTS = {
    "beside": Layout("beside", "Beside you"),
    "guardian": Layout("guardian", "Guardian", demon_h=250, demon_w=220, player="small", dark=0.8,
                       glow="accent2", glow_radius=10, glow_strength=0.45),
    "close_up": Layout("close_up", "Close-up", demon_h=312, demon_w=260, player="close", dark=0.85,
                       glow="accent", glow_radius=12, glow_strength=0.45),
    "right": Layout("right", "On the right side", demon_h=184, demon_w=130, glow="accent2",
                    glow_radius=9, glow_strength=0.5),
    "back": Layout("back", "Back to back", demon_h=220, demon_w=220, mirror=True),
    "spirit": Layout("spirit", "Spirit", demon_h=445, demon_w=320, tint=0.25, fade=0.55, glow="accent",
                     glow_radius=16, glow_strength=0.35, top_cut=10),
}
DEFAULT_LAYOUT = "beside"
SMALL = 0.84                        # "small": the picture this much of its size


def names():
    return [lay.name for lay in LAYOUTS.values()]


def key_of(name):
    return next((k for k, lay in LAYOUTS.items() if lay.name == name), DEFAULT_LAYOUT)


def of(key):
    return LAYOUTS.get(key, LAYOUTS[DEFAULT_LAYOUT])


def player_image(layout, picture):
    """The character's picture (w, h, RGBA) as `layout` shows it, or None to show it as it is."""
    w, h, _ = picture
    if layout.player == "small":
        part = art.crop(picture, 0, 0, w, PORTRAIT_H)
        return art.smooth(part, round(part[0] * SMALL), round(part[1] * SMALL))
    if layout.player == "close":
        part = art.crop(picture, 0, 0, w, CLOSE_ROWS)
        k = (BANNER_H - 2) / part[1]
        return art.smooth(part, round(part[0] * k), round(part[1] * k))
    return None


def demon_scale(layout, fw, fh):
    return min(layout.demon_h / fh, layout.demon_w / fw)


def demon_images(layout, strip, frames, accent, accent2):
    """The recording `strip` (w, h, RGBA: `frames` frames side by side) as `layout` shows it:
    {"strip", "w", "h" (a frame's size), "glow" (w, h, RGBA, at half size; or None), "glow_pad"}."""
    fw, fh = strip[0] // frames, strip[1]
    k = demon_scale(layout, fw, fh)
    rows = None
    if layout.top_cut:
        rows = (layout.top_cut, BANNER_H)
    out, nw, nh = art.scale_strip(strip, frames, k, mirror=layout.mirror, rows=rows)
    if layout.dark != 1.0:
        out = art.darker(out, layout.dark)
    if layout.tint:
        out = art.tinted(out, art.hex_rgb(accent2), layout.tint)
    if layout.fade != 1.0:
        out = art.faded(out, layout.fade)
    halo, pad = None, 0
    if layout.glow:
        color = art.hex_rgb(accent if layout.glow == "accent" else accent2)
        halo, pad = art.glow(out, frames, color, layout.glow_radius, layout.glow_strength)
    return {"strip": out, "w": nw, "h": nh, "glow": halo, "glow_pad": pad}


def beside_frames(strip, frames):
    """"Beside you": the recording's frames made smaller (halved, thirded...) until no higher than
    DEMON_H, the pixels Tk's subsample picks."""
    k = max(1, math.ceil(strip[1] / DEMON_H))
    return [art.subsampled(f, k) for f in art.frames_of(strip, frames)]


def prepare(layout, picture_png, strip_png, frames, accent, accent2):
    """Everything `layout` needs, from the files' bytes (either may be None): {"player": PNG bytes
    or None, "demon": {"frames": [PNG bytes, one a frame], "w", "h", "glow": PNG bytes or None,
    "glow_pad"} or None}. Plain work on bytes: safe in a thread. One PNG a frame: Tk takes a
    frame in a few milliseconds, where the whole strip at once held it up for seconds."""
    out = {"player": None, "demon": None}
    if picture_png:
        player = player_image(layout, art.read_png(picture_png))
        out["player"] = art.to_png(player) if player else None
    if strip_png and frames:
        strip = art.read_png(strip_png)
        if layout.demon_h:
            d = demon_images(layout, strip, frames, accent, accent2)
            pieces = art.frames_of(d["strip"], frames)
            glow, pad = (art.to_png(d["glow"]) if d["glow"] else None), d["glow_pad"]
        else:
            pieces = beside_frames(strip, frames)
            glow, pad = None, 0
        out["demon"] = {"frames": [art.to_png(p) for p in pieces], "w": pieces[0][0], "h": pieces[0][1],
                        "glow": glow, "glow_pad": pad}
    return out


def place(layout, width, px, pw, ph, dw, dh, pad=26):
    """Where things go on a banner `width` wide: {"player": (x, bottom), "demon": (x, top) or None,
    "text": x}, for a picture pw x ph drawn from `px` and a demon frame dw x dh (0 x 0: none)."""
    key = layout.key
    if key == "close_up":
        px = 8
    player = (px, BANNER_H - 2)
    text = px + pw + pad
    if not dw:
        return {"player": player, "demon": None, "text": text}
    if key == "beside":
        x = px + pw - 12
        demon = (x, BANNER_H - 2 - dh)
        text = max(text, x + dw + pad)
    elif key == "guardian":
        x = px + round(0.39 * pw)
        demon = (x, BANNER_H - 22 - dh)
        text = max(text, x + dw + 22)
    elif key == "close_up":
        x = px + round(0.34 * pw)
        demon = (x, BANNER_H + 20 - dh)
        text = max(text - 6, x + dw + 20)
    elif key == "right":
        demon = (width - 107 - dw // 2, BANNER_H - 22 - dh)
    elif key == "back":
        x = px + round(0.53 * pw)
        demon = (x, BANNER_H - 6 - dh)
        text = max(text, x + dw + 22)
    else:                                   # spirit (its top rows already cut)
        x = px + round(0.39 * pw)
        demon = (x, 0)
        text = max(text, x + dw - 30)
    return {"player": player, "demon": demon, "text": text}
