"""The places' pictures (places.icon_path: the app's, or your own), made as small as they are shown."""
import os
import tkinter as tk

from . import places as P


def scaled(root, path, size):
    """The picture at `path` (ICON_SIZE square) as a Tk image `size` pixels square, averaged down."""
    image = tk.PhotoImage(master=root, file=path)
    n = image.width()
    if size >= n:
        return image
    rows = [row.split() for row in image.tk.splitlist(image.tk.call(image, "data"))]
    px = [[(int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)) for c in row] for row in rows]
    lines = []
    for y in range(size):
        y0, y1 = y * n // size, max(y * n // size + 1, (y + 1) * n // size)
        line = []
        for x in range(size):
            x0, x1 = x * n // size, max(x * n // size + 1, (x + 1) * n // size)
            cells = [px[j][i] for j in range(y0, y1) for i in range(x0, x1)]
            line.append("#%02x%02x%02x" % tuple(sum(c[k] for c in cells) // len(cells) for k in range(3)))
        lines.append("{" + " ".join(line) + "}")
    small = tk.PhotoImage(master=root, width=size, height=size)
    small.put(" ".join(lines))
    return small


class Pictures:
    """The places' pictures, by size, made once."""

    def __init__(self, root):
        self.root, self.images, self.size = root, {}, None

    def get(self, place, size):
        if size != self.size:                 # a new size: the old pictures go
            self.images, self.size = {}, size
        path = P.icon_path(place)
        try:
            changed = os.path.getmtime(path) if path else None     # (a new own picture shows at once)
        except OSError:
            changed = None
        key = (tuple(place), size, path, changed)
        if key not in self.images:
            try:
                self.images[key] = scaled(self.root, path, size) if path else None
            except tk.TclError:
                self.images[key] = None
        return self.images[key]
