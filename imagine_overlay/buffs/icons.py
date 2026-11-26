r"""The game's own status icons, for the buff overlay, the picker and the app window.

The client keeps them as files: BinaryData\Client\CIconData_Status.bin lists every status icon
(a u32 count, then 40-byte records: u32 icon number, name[36]), and Interface\tga or
Interface\tga2 hold each icon as a 17x17 TGA image with transparency. A status effect's record
names its icon number (buffs.Status.icon). Tk can't read TGA, so the images are decoded here
and handed to Tk as PNG data.

Each buff group in the picker gets the icon of the buff that best stands for it.
"""
import logging
import os
import struct
import tkinter as tk
import zlib

log = logging.getLogger("icons")

ICON_TABLE = os.path.join("BinaryData", "Client", "CIconData_Status.bin")
IMAGE_FOLDERS = (os.path.join("Interface", "tga"), os.path.join("Interface", "tga2"))

# The buff whose icon stands for each group in the picker (by name, from the game's own table).
GROUP_ICON_BUFF = {
    "Experience": "Experience Up", "Expertise": "Expertise Up", "Movement speed": "Movement Speed Up",
    "Damage dealt": "Killshot", "Damage taken": "Defense Etarna α",
    "HP / MP": "Max HP Up", "Stats": "Strength Up", "Kaja buffs": "Tarukaja",
    "Regeneration and skill costs": "HP Regeneracy", "Special buffs": "Command of the Tyrant",
    "Imbuements and incense": "Fire Imbuement", "Ailments and debuffs": "Poison",
    "Barriers": "Tetrakarn", "Resistances": "Null Slash", "Demon and partner": "Friendship Up",
    "Digitalize": "Digitalization Points UP", "Permits and cards": "Newbie Items Permit",
    "Memberships and mounts": "Mounting", "Food and fortune": "Beef Bowl", "Stealth": "Stealth",
    "Cameos and disguises": "Demon Disguise", "Event chances": "Element Chance (Fire)",
    "Limit Break": "Limit Break Chance Up", "Critical": "Critical Rate Up",
    "Event boosts": "Men's Knuckle: November Issue", "Other": "Blessing",
}


def read_tga(path):
    """(width, height, RGBA bytes top row first) of an uncompressed or RLE true-colour TGA."""
    with open(path, "rb") as f:
        data = f.read()
    id_len, cmap_type, kind = data[0], data[1], data[2]
    cmap_len, cmap_bits = struct.unpack_from("<H", data, 5)[0], data[7]
    w, h, bpp, desc = struct.unpack_from("<HHBB", data, 12)
    if kind not in (2, 10) or bpp not in (24, 32):
        raise ValueError(f"unsupported TGA (type {kind}, {bpp} bpp)")
    if not (0 < w <= 256 and 0 < h <= 256):
        raise ValueError(f"unexpected icon size {w}x{h}")
    pos = 18 + id_len + (cmap_len * ((cmap_bits + 7) // 8) if cmap_type else 0)
    px = bpp // 8
    out = bytearray()

    def pixel(at):
        b, g, r = data[at], data[at + 1], data[at + 2]
        a = data[at + 3] if px == 4 and desc & 0x0F else 255
        return bytes((r, g, b, a))

    if kind == 2:
        for i in range(w * h):
            out += pixel(pos + i * px)
    else:
        while len(out) < w * h * 4:
            header = data[pos]
            pos += 1
            count = (header & 0x7F) + 1
            if header & 0x80:                 # one pixel, repeated
                out += pixel(pos) * count
                pos += px
            else:                             # count raw pixels
                for i in range(count):
                    out += pixel(pos + i * px)
                pos += count * px
    rows = [bytes(out[y * w * 4:(y + 1) * w * 4]) for y in range(h)]
    if not desc & 0x20:                       # stored bottom row first
        rows.reverse()
    return w, h, b"".join(rows)


def png(w, h, rgba):
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    raw = b"".join(b"\0" + rgba[y * w * 4:(y + 1) * w * 4] for y in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class Icons:
    """Status icons as Tk images, by icon number. Load once the game folder is known."""

    def __init__(self, root):
        self.root = root
        self.files = {}          # icon number -> TGA path
        self.images = {}         # icon number -> tk.PhotoImage (None if it can't be read)
        self.game_dir = None
        self.blank = tk.PhotoImage(master=root, width=17, height=17)   # keeps rows aligned

    def load(self, game_dir):
        """Read the icon table of the client installed in `game_dir`."""
        if self.game_dir == game_dir:
            return
        try:
            with open(os.path.join(game_dir, ICON_TABLE), "rb") as f:
                data = f.read()
            count = struct.unpack_from("<I", data, 0)[0]
            size = (len(data) - 4) // count if count else 0
            if size < 8:
                raise ValueError("unexpected icon table layout")
            available = {}
            for folder in IMAGE_FOLDERS:
                full = os.path.join(game_dir, folder)
                if os.path.isdir(full):
                    for name in os.listdir(full):
                        available.setdefault(os.path.splitext(name)[0].lower(), os.path.join(full, name))
            files = {}
            for i in range(count):
                at = 4 + i * size
                number = struct.unpack_from("<I", data, at)[0]
                name = data[at + 4:at + size].split(b"\0", 1)[0].decode("ascii", "replace").lower()
                if name in available:
                    files[number] = available[name]
            self.files, self.images, self.game_dir = files, {}, game_dir
            log.info("status icons: %s of %s have images", len(files), count)
        except (OSError, ValueError, struct.error) as e:
            log.warning("can't read the status icons in %s: %s", game_dir, e)

    def get(self, number):
        """The icon image for `number`, or a blank of the same size."""
        if number not in self.images:
            image = None
            path = self.files.get(number)
            if path:
                try:
                    image = tk.PhotoImage(master=self.root, data=png(*read_tga(path)), format="png")
                except (OSError, ValueError, IndexError, struct.error, tk.TclError) as e:   # a damaged file
                    log.debug("can't read icon %s (%s): %s", number, path, e)
            self.images[number] = image
        return self.images[number] or self.blank

    def dot(self, color):
        """A round dot the size of an icon, e.g. for the picker's "Active now" group."""
        key = f"dot:{color}"
        if key not in self.images:
            r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
            rgba = bytearray()
            for y in range(17):
                for x in range(17):
                    d = ((x - 8) ** 2 + (y - 8) ** 2) ** 0.5
                    a = max(0.0, min(1.0, 4.5 - d))       # a soft-edged dot of radius ~4
                    rgba += bytes((r, g, b, round(a * 255)))
            self.images[key] = tk.PhotoImage(master=self.root, data=png(17, 17, bytes(rgba)), format="png")
        return self.images[key]

    def for_status(self, status, size=17):
        """`status`'s icon, `size` pixels square (17 is the game's own size)."""
        image = self.get(status.icon) if status else self.blank
        return image if size == image.width() else self.sized(image, size)

    def sized(self, image, size, grey=False):
        """`image` scaled to `size` pixels square (nearest pixel, so it stays crisp), and
        optionally in dark grey; made once and kept."""
        key = (str(image), size, grey)
        if key not in self.images:
            w, h = image.width(), image.height()
            out = tk.PhotoImage(master=self.root, width=size, height=size)
            for y in range(size):
                sy = y * h // size
                line, clear = [], []
                for x in range(size):
                    sx = x * w // size
                    r, g, b = image.get(sx, sy)
                    if grey:
                        r = g = b = int((r * 0.3 + g * 0.59 + b * 0.11) * 0.45)
                    line.append(f"#{r:02x}{g:02x}{b:02x}")
                    if image.transparency_get(sx, sy):
                        clear.append(x)
                out.put("{" + " ".join(line) + "}", to=(0, y))
                for x in clear:
                    out.transparency_set(x, y, True)
            self.images[key] = out
        return self.images[key]

    def for_group(self, group, table):
        """The icon of the buff that stands for `group`; else the group's most common icon."""
        wanted = GROUP_ICON_BUFF.get(group)
        if wanted:
            for status in table.values():
                if status.name == wanted and status.icon in self.files:
                    return self.get(status.icon)
        counts = {}
        for status in table.values():
            if status.group == group and status.icon in self.files:
                counts[status.icon] = counts.get(status.icon, 0) + 1
        return self.get(max(counts, key=counts.get)) if counts else self.blank
