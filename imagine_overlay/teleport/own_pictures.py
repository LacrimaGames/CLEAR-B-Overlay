"""Your own pictures for the teleport hotbar's places (Teleport tab: Add image, Take screenshot).

A picture is made square (its middle) and 96 pixels (places.ICON_SIZE), and kept as a PNG in
%LOCALAPPDATA%\\CLEAR-B Overlay\\places, for all characters; it wins over the picture the app
brings. Add image takes a PNG or GIF file (what Tk can read). Take screenshot opens Windows' own
screen snip (ms-screenclip:, the Snipping Tool's): the snip lands on the clipboard, which is
looked at for a new picture until one comes or the wait runs out. Nothing is sent anywhere,
and the clipboard is left as it is.
"""
import ctypes
import ctypes.wintypes as W
import hashlib
import os
import re
import struct
import tkinter as tk

from ..buffs.icons import png
from ..storage import DATA_DIR

FOLDER = os.path.join(DATA_DIR, "places")
SIZE = 96
WAIT_FOR_SNIP = 90.0          # seconds the clipboard is watched for the screenshot
CF_DIB = 8

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.GetClipboardData.restype = W.HANDLE
_user32.GetClipboardData.argtypes = [W.UINT]
_user32.OpenClipboard.argtypes = [W.HWND]
_user32.IsClipboardFormatAvailable.argtypes = [W.UINT]
_user32.GetClipboardSequenceNumber.restype = W.DWORD
_kernel32.GlobalLock.restype = ctypes.c_void_p
_kernel32.GlobalLock.argtypes = [W.HGLOBAL]
_kernel32.GlobalUnlock.argtypes = [W.HGLOBAL]
_kernel32.GlobalSize.restype = ctypes.c_size_t
_kernel32.GlobalSize.argtypes = [W.HGLOBAL]


def path_of(place):
    """Where `place`'s own picture is kept (whether there is one or not)."""
    key = f"{place[0]} / {place[1]}"
    slug = re.sub(r"[^A-Za-z0-9]+", "_", key).strip("_")[:40]
    return os.path.join(FOLDER, f"{slug}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:8]}.png")


def existing(place):
    path = path_of(place)
    return path if os.path.isfile(path) else None


def shrink(root, image, size):
    """A square Tk image made `size` pixels square, each pixel the average of those it covers."""
    n = image.width()
    if n <= size:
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


def square(root, image, size=SIZE):
    """`image`'s middle square, `size` pixels square."""
    w, h = image.width(), image.height()
    side = min(w, h)
    if side <= 0:
        raise ValueError("an empty picture")
    x0, y0 = (w - side) // 2, (h - side) // 2
    k = max(1, side // (2 * size))          # Tk thins it first (fast), then it is averaged
    crop = tk.PhotoImage(master=root)
    crop.tk.call(crop, "copy", image, "-from", x0, y0, x0 + side, y0 + side, "-subsample", k, k)
    if crop.width() != crop.height():         # (thinning can leave a pixel more one way)
        n = min(crop.width(), crop.height())
        even = tk.PhotoImage(master=root)
        even.tk.call(even, "copy", crop, "-from", 0, 0, n, n)
        crop = even
    if crop.width() < size:                   # a small picture: made bigger, pixel by pixel
        bigger = tk.PhotoImage(master=root)
        bigger.tk.call(bigger, "copy", crop, "-zoom", -(-size // crop.width()))
        crop = bigger
    return shrink(root, crop, size)


def save(root, place, image):
    """Keep `image` as `place`'s own picture."""
    os.makedirs(FOLDER, exist_ok=True)
    picture = square(root, image)
    picture.write(path_of(place), format="png")
    return path_of(place)


def forget(place):
    """Back to the app's own picture (or none)."""
    try:
        os.remove(path_of(place))
        return True
    except FileNotFoundError:
        return False


def from_file(root, path):
    """A PNG or GIF file as a Tk image (tk.TclError for anything else)."""
    return tk.PhotoImage(master=root, file=path)


# ---------------------------------------------------------------- the screenshot

def start_snip():
    """Windows' screen snip: the user draws a box; the snip goes to the clipboard."""
    os.startfile("ms-screenclip:")


def clipboard_number():
    """Changes whenever anything is put on the clipboard."""
    return _user32.GetClipboardSequenceNumber()


def clipboard_picture(root):
    """The picture on the clipboard as a Tk image, or None."""
    if not _user32.IsClipboardFormatAvailable(CF_DIB) or not _user32.OpenClipboard(None):
        return None
    try:
        handle = _user32.GetClipboardData(CF_DIB)
        if not handle:
            return None
        at = _kernel32.GlobalLock(handle)
        if not at:
            return None
        try:
            data = ctypes.string_at(at, _kernel32.GlobalSize(handle))
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        _user32.CloseClipboard()
    return from_dib(root, data)


def from_dib(root, data):
    """A device-independent bitmap (the clipboard's CF_DIB: 24 or 32 bits) as a Tk image, or None."""
    if len(data) < 40:
        return None
    header, w, h, _, bits, compression = struct.unpack_from("<IiiHHI", data, 0)
    if bits not in (24, 32) or compression not in (0, 3) or w <= 0 or h == 0:
        return None
    start = header + (12 if compression == 3 and header == 40 else 0)      # (colour masks)
    up, h = h > 0, abs(h)
    stride = (w * bits + 31) // 32 * 4
    step = bits // 8
    if start + stride * h > len(data):
        return None
    rgba = bytearray(w * h * 4)
    for y in range(h):
        src = start + (h - 1 - y if up else y) * stride
        row = data[src:src + w * step]
        out = y * w * 4
        rgba[out:out + w * 4:4] = row[2::step]
        rgba[out + 1:out + w * 4:4] = row[1::step]
        rgba[out + 2:out + w * 4:4] = row[0::step]
        rgba[out + 3:out + w * 4:4] = b"\xff" * w
    return tk.PhotoImage(master=root, data=png(w, h, bytes(rgba)), format="png")
