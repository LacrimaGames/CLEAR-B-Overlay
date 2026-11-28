"""GitHub's mark (the Octocat in a circle), drawn into a small Tk image for the "Open an issue"
button: Tk shows no SVG and the app has no image library, so its outline (GitHub's 16 x 16
"mark-github" octicon) is filled here, smoothed by drawing it four times larger.

GitHub lets its mark be used to link to GitHub, which is what the button does.
"""
import math
import re
import tkinter as tk

PATH = ("M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49"
        "-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 "
        "1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59"
        ".82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 "
        "1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 "
        "3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8"
        "c0-4.42-3.58-8-8-8z")
TOKEN = re.compile(r"[MmCcLlHhVvSsAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")
STEPS = 8                  # straight pieces per curve


def _cubic(p0, p1, p2, p3):
    out = []
    for i in range(1, STEPS + 1):
        t = i / STEPS
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                    u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def _arc(p0, rx, ry, phi, large, sweep, p1):
    """An SVG arc as points (the endpoint form turned into centre and angles)."""
    if rx == 0 or ry == 0:
        return [p1]
    phi = math.radians(phi)
    cos, sin = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = cos * dx + sin * dy, -sin * dx + cos * dy
    rx, ry = abs(rx), abs(ry)
    scale = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if scale > 1:
        rx, ry = rx * math.sqrt(scale), ry * math.sqrt(scale)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    k = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        k = -k
    cx1, cy1 = k * rx * y1 / ry, -k * ry * x1 / rx
    cx = cos * cx1 - sin * cy1 + (p0[0] + p1[0]) / 2
    cy = sin * cx1 + cos * cy1 + (p0[1] + p1[1]) / 2
    a0 = math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx)
    a1 = math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx)
    d = a1 - a0
    if sweep and d < 0:
        d += 2 * math.pi
    elif not sweep and d > 0:
        d -= 2 * math.pi
    n = max(4, int(abs(d) / (math.pi / 16)))
    out = []
    for i in range(1, n + 1):
        a = a0 + d * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cos * x - sin * y + cx, sin * x + cos * y + cy))
    return out


def outline(path=PATH):
    """The path's points (one closed outline)."""
    tokens = TOKEN.findall(path)
    pts, cur, start, last_ctrl, cmd, i = [], (0.0, 0.0), (0.0, 0.0), None, None, 0

    def num():
        nonlocal i
        i += 1
        return float(tokens[i - 1])

    def flag():
        # arc flags may be written together with what follows ("0016" is 0, 0, 16)
        nonlocal i
        t = tokens[i]
        if len(t) > 1 and t[0] in "01" and not t.startswith(("0.", "1.")):
            tokens[i] = t[1:]
            return int(t[0])
        i += 1
        return int(float(t))

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                cur = start
                continue
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = cur if rel else (0.0, 0.0)
        if c == "M":
            cur = start = (ox + num(), oy + num())
            pts.append(cur)
            cmd = "l" if rel else "L"
            last_ctrl = None
        elif c == "L":
            cur = (ox + num(), oy + num())
            pts.append(cur)
            last_ctrl = None
        elif c == "H":
            cur = ((ox if rel else 0) + num(), cur[1])
            pts.append(cur)
        elif c == "V":
            cur = (cur[0], (oy if rel else 0) + num())
            pts.append(cur)
        elif c in "CS":
            if c == "C":
                c1 = (ox + num(), oy + num())
            else:
                c1 = (2 * cur[0] - last_ctrl[0], 2 * cur[1] - last_ctrl[1]) if last_ctrl else cur
            c2 = (ox + num(), oy + num())
            end = (ox + num(), oy + num())
            pts += _cubic(cur, c1, c2, end)
            last_ctrl, cur = c2, end
        elif c == "A":
            rx, ry, phi = num(), num(), num()
            large, sweep = flag(), flag()
            end = (ox + num(), oy + num())
            pts += _arc(cur, rx, ry, phi, large, sweep, end)
            cur, last_ctrl = end, None
    return pts


def coverage(size, path=PATH, sub=4, box=16.0):
    """[[0..1]] how much of each pixel the mark covers, at `size` x `size` pixels."""
    pts = outline(path)
    edges = list(zip(pts, pts[1:] + pts[:1]))
    n = size * sub
    f = n / box
    cover = [[0] * size for _ in range(size)]
    for row in range(n):
        y = (row + 0.5) / f
        xs = sorted(x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                    for (x0, y0), (x1, y1) in edges if (y0 <= y < y1) or (y1 <= y < y0))
        for a, b in zip(xs[::2], xs[1::2]):          # even-odd spans
            for col in range(max(0, math.ceil(a * f - 0.5)), min(n, math.floor(b * f - 0.5) + 1)):
                cover[row // sub][col // sub] += 1
    return [[c / (sub * sub) for c in r] for r in cover]


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def image(master, size=16, color="#ffffff", background="#000000"):
    """The mark as a Tk image, in `color` on `background` (its edges blended into it; where it
    covers next to nothing, see-through)."""
    img = tk.PhotoImage(master=master, width=size, height=size)
    fg, bg = _hex(color), _hex(background)
    for y, row in enumerate(coverage(size)):
        for x, a in enumerate(row):
            if a < 0.12:
                img.transparency_set(x, y, True)
                continue
            r, g, b = (round(bg[k] + (fg[k] - bg[k]) * a) for k in range(3))
            img.put(f"#{r:02x}{g:02x}{b:02x}", (x, y))
    return img
