"""Make the teleport hotbar's area icons (assets/places/*.png, 96 x 96) from full-size pictures.

    py -3.14 tools/make_place_icons.py <folder with the full-size .png pictures>

Each picture is cropped to its middle square and shrunk by averaging (Tk reads the PNG; no other
library is needed). Only the pictures named in imagine_overlay/teleport/places.py are made.
"""
import os
import sys
import tkinter as tk

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from imagine_overlay.buffs.icons import png  # noqa: E402
from imagine_overlay.teleport.places import ICON_FILES, ICON_SIZE  # noqa: E402

OUT = os.path.join(HERE, "assets", "places")


def shrink(root, path, size=ICON_SIZE):
    """RGBA bytes of the picture at `path`: its middle square, `size` x `size`."""
    image = tk.PhotoImage(master=root, file=path)
    w, h = image.width(), image.height()
    side = min(w, h)
    square = tk.PhotoImage(master=root)
    square.tk.call(square, "copy", image, "-from", (w - side) // 2, (h - side) // 2,
                   (w - side) // 2 + side, (h - side) // 2 + side)
    step = max(1, side // (size * 4))             # Tk's subsample first (fast), then averaging
    small = square.subsample(step) if step > 1 else square
    n = small.width()
    rows = [row.split() for row in small.tk.splitlist(small.tk.call(small, "data"))]
    px = [[(int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)) for c in row] for row in rows]
    out = bytearray()
    for y in range(size):
        y0, y1 = y * n // size, max(y * n // size + 1, (y + 1) * n // size)
        for x in range(size):
            x0, x1 = x * n // size, max(x * n // size + 1, (x + 1) * n // size)
            cells = [px[j][i] for j in range(y0, y1) for i in range(x0, x1)]
            out += bytes(sum(c[k] for c in cells) // len(cells) for k in range(3)) + b"\xff"
    return bytes(out)


def main(folder):
    root = tk.Tk()
    root.withdraw()
    os.makedirs(OUT, exist_ok=True)
    made = 0
    for name in sorted(set(ICON_FILES.values())):
        src = os.path.join(folder, name)
        if not os.path.isfile(src):
            print("missing:", name)
            continue
        with open(os.path.join(OUT, name.lower()), "wb") as f:
            f.write(png(ICON_SIZE, ICON_SIZE, shrink(root, src)))
        made += 1
        print("made", name.lower())
    root.destroy()
    print(made, "icons in", OUT)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "place-pictures"))
