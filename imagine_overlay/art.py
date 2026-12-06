"""Pictures as plain RGBA bytes, changed without an image library: for the dashboard's layouts of
the character's picture and its demon's recording (layouts.py).

An image is (width, height, RGBA bytes). Scaling picks the nearest pixel (bilinear for small
pictures: smooth()); colour changes run on each channel at once (bytes.translate), so a
recording of a hundred frames takes a second or so, not minutes.
"""
import operator
import struct
import zlib
from array import array

from .buffs.icons import png


def read_png(data):
    """(w, h, RGBA bytes) of a PNG (8-bit RGBA or RGB, not interlaced: as the overlay writes them)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, w = 8, [], None
    while pos < len(data):
        n, tag = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if tag == b"IHDR":
            w, h, depth, kind, _c, _f, interlace = struct.unpack(">IIBBBBB", body)
            if depth != 8 or kind not in (2, 6) or interlace:
                raise ValueError("an unsupported PNG")
            bpp = 4 if kind == 6 else 3
        elif tag == b"IDAT":
            idat.append(body)
        elif tag == b"IEND":
            break
        pos += 12 + n
    if w is None:
        raise ValueError("no PNG header")
    raw = zlib.decompress(b"".join(idat))
    stride = w * bpp
    out = bytearray(stride * h)
    prev = bytearray(stride)
    for y in range(h):
        kind = raw[y * (stride + 1)]
        row = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        if kind == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 255
        elif kind == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 255
        elif kind == 3:
            for i in range(stride):
                row[i] = (row[i] + ((row[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif kind == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b, c = prev[i], (prev[i - bpp] if i >= bpp else 0)
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out[y * stride:(y + 1) * stride] = row
        prev = row
    if bpp == 3:
        rgba = bytearray(w * h * 4)
        for c in range(3):
            rgba[c::4] = out[c::3]
        rgba[3::4] = b"\xff" * (w * h)
        out = rgba
    return w, h, bytes(out)


def to_png(image):
    w, h, rgba = image
    return png(w, h, rgba)


def crop(image, x, y, cw, ch):
    """The part at x, y (cw x ch) of `image`, cut to what the image has."""
    w, h, rgba = image
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(w, x + cw), min(h, y + ch)
    if x1 <= x0 or y1 <= y0:
        return 0, 0, b""
    return x1 - x0, y1 - y0, b"".join(rgba[(r * w + x0) * 4:(r * w + x1) * 4] for r in range(y0, y1))


def scale_strip(image, frames, k, mirror=False, rows=None):
    """`image`, `frames` frames side by side, each scaled by `k` (nearest pixel) and turned
    left-right if `mirror`; `rows`: (first, count) of the scaled rows kept (all if None).
    Returns (the strip, a frame's width, its height)."""
    w, h, rgba = image
    fw = w // frames
    nw, nh = max(1, round(fw * k)), max(1, round(h * k))
    xs = [min(fw - 1, int((x + 0.5) / k)) for x in range(nw)]
    if mirror:
        xs.reverse()
    pick = operator.itemgetter(*[i * fw + x for i in range(frames) for x in xs])
    src = array("I")
    src.frombytes(rgba)
    first, count = rows if rows else (0, nh)
    count = max(0, min(count, nh - first))
    out, cache = [], {}
    for ty in range(first, first + count):
        sy = min(h - 1, int((ty + 0.5) / k))
        if sy not in cache:
            got = pick(src[sy * w:(sy + 1) * w])
            cache = {sy: array("I", got if isinstance(got, tuple) else (got,)).tobytes()}
        out.append(cache[sy])
    return (nw * frames, count, b"".join(out)), nw, count


def frames_of(image, frames):
    """The strip `image` (`frames` frames side by side) as a list of frame images."""
    w, h, _ = image
    fw = w // frames
    return [crop(image, i * fw, 0, fw, h) for i in range(frames)]


def subsampled(image, k):
    """Every k-th pixel of every k-th row, from the first: as Tk's "copy -subsample k k" picks
    them (ceil(w / k) x ceil(h / k))."""
    w, h, rgba = image
    if k <= 1:
        return image
    nw, nh = -(-w // k), -(-h // k)
    src = array("I")
    src.frombytes(rgba)
    rows = [src[y * w:(y + 1) * w:k].tobytes() for y in range(0, h, k)]
    return nw, nh, b"".join(rows)


def smooth(image, nw, nh):
    """`image` scaled to nw x nh, bilinear (with its colours weighted by how solid they are)."""
    w, h, rgba = image
    out = bytearray(nw * nh * 4)
    sx, sy = w / nw, h / nh
    for ty in range(nh):
        fy = max(0.0, min(h - 1.0, (ty + 0.5) * sy - 0.5))
        y0 = int(fy)
        y1, wy = min(h - 1, y0 + 1), fy - y0
        for tx in range(nw):
            fx = max(0.0, min(w - 1.0, (tx + 0.5) * sx - 0.5))
            x0 = int(fx)
            x1, wx = min(w - 1, x0 + 1), fx - x0
            acc = [0.0, 0.0, 0.0, 0.0]
            for (xx, yy, wt) in ((x0, y0, (1 - wx) * (1 - wy)), (x1, y0, wx * (1 - wy)),
                                 (x0, y1, (1 - wx) * wy), (x1, y1, wx * wy)):
                i = (yy * w + xx) * 4
                a = rgba[i + 3] * wt
                acc[0] += rgba[i] * a
                acc[1] += rgba[i + 1] * a
                acc[2] += rgba[i + 2] * a
                acc[3] += a
            o = (ty * nw + tx) * 4
            if acc[3] > 0:
                out[o] = min(255, round(acc[0] / acc[3]))
                out[o + 1] = min(255, round(acc[1] / acc[3]))
                out[o + 2] = min(255, round(acc[2] / acc[3]))
                out[o + 3] = min(255, round(acc[3]))
    return nw, nh, bytes(out)


def _table(f):
    return bytes(max(0, min(255, round(f(v)))) for v in range(256))


def _channels(image, tables):
    """`image` with channel c (0 R, 1 G, 2 B, 3 A) put through tables[c] (None: kept)."""
    w, h, rgba = image
    out = bytearray(rgba)
    for c, table in enumerate(tables):
        if table is not None:
            out[c::4] = bytes(out[c::4]).translate(table)
    return w, h, bytes(out)


def darker(image, k):
    t = _table(lambda v: v * k)
    return _channels(image, (t, t, t, None))


def tinted(image, rgb, k):
    """`image`'s colours moved toward `rgb` by k (0..1)."""
    return _channels(image, tuple(_table(lambda v, c=c: v * (1 - k) + c * k) for c in rgb) + (None,))


def faded(image, k):
    """`image` more see-through: its alpha times k."""
    return _channels(image, (None, None, None, _table(lambda v: v * k)))


def _blur_line(values, n, r):
    """A box blur (radius r) of a line of n values."""
    out, acc = [0.0] * n, 0.0
    width = 2 * r + 1
    for i in range(-r, r + 1):
        acc += values[i] if 0 <= i < n else 0
    for i in range(n):
        out[i] = acc / width
        a, b = i + r + 1, i - r
        acc += (values[a] if a < n else 0) - (values[b] if b >= 0 else 0)
    return out


def glow(image, frames, rgb, radius, strength, step=2, samples=10):
    """A soft halo in `rgb` around what the strip `image` (`frames` frames) shows, the same for
    every frame (its frames' shapes put together): (the halo, pad) at 1/step of the size, `pad`
    being how far (in full pixels) it reaches past the frame on each side."""
    w, h, rgba = image
    fw = w // frames
    r = max(1, round(radius / step))
    pad = 3 * r                               # (three blurs reach 3r: room for all of it)
    gw, gh = fw // step + 2 * pad, h // step + 2 * pad
    field = [0.0] * (gw * gh)
    picked = sorted({round(i * (frames - 1) / max(1, samples - 1)) for i in range(min(samples, frames))})
    alpha = rgba[3::4]
    for i in picked:
        for y in range(0, h - step + 1, step):
            row = alpha[y * w + i * fw:y * w + (i + 1) * fw:step]
            base = (y // step + pad) * gw + pad
            for x, a in enumerate(row[:gw - 2 * pad]):
                if a:
                    field[base + x] += a
    field = [v / len(picked) for v in field]
    for _ in range(3):                        # three box blurs: about a Gaussian
        for y in range(gh):
            field[y * gw:(y + 1) * gw] = _blur_line(field[y * gw:(y + 1) * gw], gw, r)
        for x in range(gw):
            col = _blur_line(field[x::gw], gh, r)
            for y in range(gh):
                field[y * gw + x] = col[y]
    out = bytearray(gw * gh * 4)
    out[0::4] = bytes([rgb[0]]) * (gw * gh)
    out[1::4] = bytes([rgb[1]]) * (gw * gh)
    out[2::4] = bytes([rgb[2]]) * (gw * gh)
    out[3::4] = bytes(min(255, int(v * strength)) for v in field)
    return (gw, gh, bytes(out)), pad * step


def hex_rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))
