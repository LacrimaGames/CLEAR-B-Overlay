"""Make the app icon from the logo: the flat grey background becomes see-through, the rest is
cropped to a square and scaled to the sizes Windows uses.

    py -3.14 tools/make_icon.py

reads assets/clear-b-logo.png and writes
    assets/clear-b.ico      every size in one file (exe, window, taskbar, tray)
    assets/clear-b.png      256 x 256, for Tk's window icon

No extra packages: Tk reads the PNG, the scaling is done here, and the .ico holds a PNG
for 256 px and plain bitmaps for the smaller sizes (the tray's loader wants those).
"""
import os
import struct
import sys
import tkinter as tk
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from imagine_overlay.buffs.icons import png  # noqa: E402

SOURCE = os.path.join(ROOT, "assets", "clear-b-logo.png")
SIZES = (256, 128, 64, 48, 40, 32, 24, 20, 16)
REACH = 40          # how far from the background's grey the flood may go (the logo's dark glow)
SOFT = 28           # over this distance from the grey, a pixel goes from see-through to solid


def load(path):
    root = tk.Tk()
    root.withdraw()
    image = tk.PhotoImage(file=path)
    w, h = image.width(), image.height()
    rows = [[image.get(x, y) for x in range(w)] for y in range(h)]
    root.destroy()
    return w, h, rows


def cut_out(w, h, rows):
    """RGBA rows: pixels reached from the edge without crossing the logo fade out by how close
    they are to the background's grey (each edge's own grey: the right edge is darker)."""
    def far(c, bg):
        return max(abs(a - b) for a, b in zip(c, bg))

    bg = rows[0][0]
    alpha = [[255] * w for _ in range(h)]
    seen = [[False] * w for _ in range(h)]
    todo = deque()
    for x in range(w):
        todo += [(x, 0), (x, h - 1)]
    for y in range(h):
        todo += [(0, y), (w - 1, y)]
    while todo:
        x, y = todo.popleft()
        if not (0 <= x < w and 0 <= y < h) or seen[y][x]:
            continue
        c = rows[y][x]
        d = min(far(c, bg), far(c, (24, 24, 24)))
        if d > REACH:
            continue
        seen[y][x] = True
        alpha[y][x] = max(0, min(255, round(255 * (d - 3) / SOFT)))
        todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    out = []
    for y in range(h):
        line = []
        for x in range(w):
            r, g, b = rows[y][x]
            a = alpha[y][x]
            if 0 < a < 255:          # take the grey back out of half see-through pixels
                k = a / 255
                r, g, b = (max(0, min(255, round(bg[i] + ((r, g, b)[i] - bg[i]) / k))) for i in range(3))
            line.append((r, g, b, a))
        out.append(line)
    return out


def square(rgba):
    """Cropped to what isn't see-through, centred on a square."""
    h, w = len(rgba), len(rgba[0])
    ys = [y for y in range(h) if any(p[3] for p in rgba[y])]
    xs = [x for x in range(w) if any(rgba[y][x][3] for y in range(h))]
    top, bottom, left, right = ys[0], ys[-1] + 1, xs[0], xs[-1] + 1
    side = max(bottom - top, right - left)
    out = [[(0, 0, 0, 0)] * side for _ in range(side)]
    oy, ox = (side - (bottom - top)) // 2, (side - (right - left)) // 2
    for y in range(top, bottom):
        for x in range(left, right):
            out[y - top + oy][x - left + ox] = rgba[y][x]
    return out


def scaled(rgba, size):
    """Area average, weighted by alpha, so edges don't go dark."""
    n = len(rgba)
    out = bytearray()
    for ty in range(size):
        y0, y1 = ty * n / size, (ty + 1) * n / size
        for tx in range(size):
            x0, x1 = tx * n / size, (tx + 1) * n / size
            acc = [0.0, 0.0, 0.0, 0.0]
            area = 0.0
            for y in range(int(y0), min(n, int(y1) + 1)):
                wy = min(y + 1, y1) - max(y, y0)
                if wy <= 0:
                    continue
                for x in range(int(x0), min(n, int(x1) + 1)):
                    wx = min(x + 1, x1) - max(x, x0)
                    if wx <= 0:
                        continue
                    r, g, b, a = rgba[y][x]
                    wgt = wx * wy
                    acc[0] += r * a * wgt
                    acc[1] += g * a * wgt
                    acc[2] += b * a * wgt
                    acc[3] += a * wgt
                    area += wgt
            a = acc[3] / area if area else 0
            if acc[3]:
                out += bytes((round(acc[0] / acc[3]), round(acc[1] / acc[3]), round(acc[2] / acc[3]), round(a)))
            else:
                out += b"\0\0\0\0"
    return bytes(out)


def bitmap(size, rgba):
    """An icon image as a 32-bit DIB: bottom row first, BGRA, then an all-clear AND mask."""
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    rows = []
    for y in range(size - 1, -1, -1):
        row = bytearray()
        for x in range(size):
            r, g, b, a = rgba[(y * size + x) * 4:(y * size + x) * 4 + 4]
            row += bytes((b, g, r, a))
        rows.append(bytes(row))
    mask = b"\0" * (((size + 31) // 32) * 4 * size)
    return header + b"".join(rows) + mask


def ico(images):
    """An .ico of [(size, image bytes)] (PNG or a DIB from bitmap())."""
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, data = b"", b""
    for size, blob in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset + len(data))
        data += blob
    return head + entries + data


def main():
    w, h, rows = load(SOURCE)
    square_rgba = square(cut_out(w, h, rows))
    pixels = {size: scaled(square_rgba, size) for size in SIZES}
    images = [(size, png(size, size, pixels[size]) if size >= 256 else bitmap(size, pixels[size]))
              for size in SIZES]
    with open(os.path.join(ROOT, "assets", "clear-b.ico"), "wb") as f:
        f.write(ico(images))
    with open(os.path.join(ROOT, "assets", "clear-b.png"), "wb") as f:
        f.write(png(256, 256, pixels[256]))
    print("wrote assets/clear-b.ico and assets/clear-b.png from a", len(square_rgba), "px square")


if __name__ == "__main__":
    main()
