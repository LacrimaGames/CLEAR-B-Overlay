"""Supplies running low (Overlays, Bag and supplies): items you never want to run out of (repair
kits, revival items, MAG...), each with how many you want to carry. While one is under that, a
badge over the game lists what's short ("Repair Kit 3 / 10"), a chime plays when one gets low,
and entering a dungeon with too few shows a banner for a few seconds (the callouts' own).

Counted in your bag (Reads.inventory: {slot: (item, count)}), every READ_EVERY seconds. Per
character: "supplies" [{"item", "name", "want"}]. It only reads.
"""
import logging
import time
import tkinter as tk
from tkinter import ttk

from . import callouts as CO, plugins as PG, theme as T, world, zones as Z
from .bazaar import search
from .buffs import sounds
from .gear import _known_names
from .overlays.floating import COLORS, Floating

log = logging.getLogger("supplies")

READ_EVERY = 2.0             # seconds between counts of the bag
BANNER_SHOW = 6.0            # seconds the banner shows on entering a dungeon
PAD = 8
ROW = 22
FOUND = 6                    # search results under the card's box
DEFAULT_WANT = 5


def counts(held):
    """{item: count in the bag} from Reads.inventory()'s {slot: (item, count)}."""
    out = {}
    for item, count in (held or {}).values():
        out[item] = out.get(item, 0) + count
    return out


def short_of(supplies, have):
    """[(entry, count)] of the supplies under what's wanted, in the list's order."""
    return [(e, have.get(e.get("item"), 0)) for e in supplies or ()
            if e.get("want") and have.get(e.get("item"), 0) < e["want"]]


class SupplyBadge(Floating):
    """The badge over the game while something is short (beside the bag space badge)."""

    title = "CLEAR-B Overlay: supplies"
    position_key = "supplies_position"
    anchor = (1.0, 1.0)          # bottom right
    default = (-20, -215)
    kind = "supplies"
    header = False
    first_line = 24

    def __init__(self, overlay):
        super().__init__(overlay)
        self.have = None            # {item: count}, the last count
        self.read_at = -1e9
        self.short = []             # [(entry, count)] short now
        self.zone_area = None       # the area last seen (a dungeon's entry is from outside them)

    def enabled(self):
        s = self.settings()
        return bool(s.get("supplies_badge", True) and s.get("supplies"))

    def has_content(self):
        return bool(self.short)

    def read(self):
        """Count the bag (every READ_EVERY s); a chime when one gets low; the banner on entering a
        dungeon with some short."""
        now = time.monotonic()
        if now - self.read_at < READ_EVERY:
            return
        self.read_at = now
        s = self.settings()
        supplies = s.get("supplies") or []
        if not supplies:
            self.short = []
            return
        reads = self.overlay.client.reads
        try:
            have = counts(world.bag(self.overlay.client))
        except Exception:
            return
        before = {e.get("item") for e, _ in self.short} if self.have is not None else None
        self.have = have
        self.short = short_of(supplies, have)
        now_short = {e.get("item") for e, _ in self.short}
        if before is not None and now_short - before and s.get("supplies_sound", True) \
                and self.overlay.sounds_allowed():
            sounds.play("low")
        try:
            area = Z.area(int(reads.zone()))
        except Exception:
            area = None
        if area is not None:
            entered = (area >= Z.DUNGEON_FROM) and (self.zone_area is not None and self.zone_area < Z.DUNGEON_FROM)
            self.zone_area = area
            if entered and self.short and s.get("supplies_banner", True):
                self._banner(now)

    def _banner(self, now):
        banner = getattr(self.overlay, "callouts", None)
        if banner is None:
            return
        line = " · ".join(f"{e.get('name')} {n} / {e['want']}" for e, n in self.short[:4])
        banner.add(CO.Alert({"color": "amber", "always": True}, "Low on supplies", line, now, None,
                            now + BANNER_SHOW, key=("supplies",)))
        log.info("%s: entered a dungeon short of %s", self.overlay.client.label(), line)

    def watching(self):
        """Whether the bag is counted: supplies listed, and the badge, the banner or the chime on
        (each works without the others)."""
        s = self.settings()
        return bool(s.get("supplies")) and any(s.get(k, True) for k in ("supplies_badge", "supplies_banner",
                                                                        "supplies_sound"))

    def show(self):
        if self.watching() and PG.kind_on(self.app, self.kind):
            self.read()
        super().show()

    def _fonts(self):
        size = self.settings().get("supplies_text", 9)
        return self.font(size + 1, True), self.font(size), self.font(size, True)

    def size(self):
        head, f, b = self._fonts()
        widest = max((f.measure(e.get("name") or "") + b.measure(f"{n} / {e['want']}") for e, n in self.short),
                     default=100)
        return max(180, 30 + widest + 24 + PAD * 2), self.first_line + ROW * len(self.short) + 4

    def paint(self, c, w, h):
        head, f, b = self._fonts()
        c.create_rectangle(0, 0, w - 1, h - 1, fill=COLORS["bg"], outline=COLORS["low"], width=2)
        self.text(c, PAD, self.first_line / 2 + 1, "Supplies running low", COLORS["low"], head, anchor="w")
        y = self.first_line + ROW / 2
        for e, n in self.short:
            image = None
            item_icon = getattr(self.app, "item_icon", None)
            if item_icon is not None:
                try:
                    image = item_icon(e.get("item"), 16)
                except Exception:
                    image = None
            if image is not None:
                c.create_image(PAD, y, image=image, anchor="w")
            self.text(c, PAD + 22, y, e.get("name") or str(e.get("item")), COLORS["text"], f, anchor="w")
            red = n <= e["want"] // 3
            self.text(c, w - PAD - 4, y, f"{n} / {e['want']}", COLORS["blink"] if red else COLORS["low"], b,
                      anchor="e")
            y += ROW


class SuppliesCard:
    """Overlays, Bag and supplies: the shown character's supplies, with a search box to add one."""

    def __init__(self, app, parent):
        self.app = app
        body = app._section(parent, "Supplies", "Track essential items and set how many you want to carry. "
                                                "Counts are based on this character’s inventory. This feature "
                                                "only reads game data.")
        body.columnconfigure(0, weight=1)
        self.body = body
        self.text = tk.StringVar()
        self.field = tk.Entry(body, textvariable=self.text, bg=T.CARD_HI, fg=T.TEXT, insertbackground=T.TEXT,
                              relief="flat", font=T.FONT, highlightthickness=1, highlightbackground=T.BORDER,
                              highlightcolor=T.ACCENT)
        self.field.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(6, 0), ipady=3)
        self.field.bind("<Return>", lambda e: self._add_first())
        self.field.bind("<Escape>", lambda e: self.text.set(""))
        self.text.trace_add("write", lambda *_: self._typed())
        self.typing = None
        T.label(body, "Add an item by entering part of its name", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=3, column=0, columnspan=4, sticky="w")
        self.found_box = tk.Frame(body, bg=T.CARD_HI, highlightthickness=1, highlightbackground=T.BORDER)
        self.found = []
        self.rows = tk.Frame(body, bg=T.CARD)
        self.rows.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(8, 0))
        opts = tk.Frame(body, bg=T.CARD)
        opts.grid(row=6, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self.vars = {}
        for key, text in (("supplies_badge", "Show an in-game badge when a supply item is running low"),
                          ("supplies_banner", ("Show a warning banner when you enter a dungeon without enough "
                                               "supplies")),
                          ("supplies_sound", "Play a chime when a supply item is running low")):
            var = tk.BooleanVar(value=True)
            ttk.Checkbutton(opts, text=text, style="Card.TCheckbutton", variable=var,
                            command=lambda k=key, v=var: self._toggle(k, v)).pack(anchor="w", pady=(0, 2))
            self.vars[key] = var
        self.refresh()

    def _settings(self):
        name = self.app.current
        return self.app.char_settings(name) if name else None

    def _toggle(self, key, var):
        s = self._settings()
        if s is not None:
            s[key] = bool(var.get())
            self.app.save_settings()

    def _typed(self):
        if self.typing is not None:
            self.body.after_cancel(self.typing)
        self.typing = self.body.after(250, self._show_found)

    def _show_found(self):
        self.typing = None
        for w in self.found_box.winfo_children():
            w.destroy()
        text = self.text.get()
        self.found = search(_known_names(), text, FOUND) if text.strip() else []
        if not self.found:
            self.found_box.grid_forget()
            return
        self.found_box.grid(row=4, column=0, columnspan=4, sticky="ew")
        for i, (item, name) in enumerate(self.found):
            bg = T.ACCENT_SOFT if i == 0 else T.CARD_HI
            row = tk.Frame(self.found_box, bg=bg, cursor="hand2")
            row.pack(fill="x")
            T.label(row, name, bg=bg).pack(side="left", padx=8, pady=3)
            T.label(row, "+ Add", bg=bg, fg=T.ACCENT_HI, font=T.FONT_BOLD).pack(side="right", padx=8)
            for w in (row, *row.winfo_children()):
                w.bind("<Button-1>", lambda e, it=item, nm=name: self._add(it, nm))

    def _add_first(self):
        if self.typing is not None:
            self.body.after_cancel(self.typing)
            self._show_found()
        if self.found:
            self._add(*self.found[0])
        return "break"

    def _add(self, item, name):
        s = self._settings()
        if s is None:
            return
        supplies = s.setdefault("supplies", [])
        if not any(e.get("item") == item for e in supplies):
            supplies.append({"item": int(item), "name": str(name), "want": DEFAULT_WANT})
            self.app.save_settings()
        self.text.set("")
        self._show_found()
        self.refresh()

    def _remove(self, item):
        s = self._settings()
        if s is None:
            return
        s["supplies"] = [e for e in s.get("supplies") or [] if e.get("item") != item]
        self.app.save_settings()
        self.refresh()

    def _want(self, item, box):
        s = self._settings()
        try:
            want = max(0, min(9999, int(box.get().strip())))
        except ValueError:                          # (not a whole number: back to what it was, framed red)
            e = next((e for e in (s or {}).get("supplies") or [] if e.get("item") == item), None)
            box.delete(0, "end")
            box.insert(0, str(e.get("want", "")) if e else "")
            T.show_wrong(box)
            return
        for e in (s or {}).get("supplies") or []:
            if e.get("item") == item and e.get("want") != want:
                e["want"] = want
                self.app.save_settings()

    def _have(self):
        """{item: count} in the shown character's bag, if it is logged in."""
        client = self.app._client_of(self.app.current) if self.app.current else None
        overlay = getattr(client, "buffs", None)
        badge = getattr(overlay, "supplies", None)
        return getattr(badge, "have", None)

    def refresh(self):
        """The list again (another character shown, one added or taken off)."""
        s = self._settings()
        for key, var in self.vars.items():
            var.set(bool((s or {}).get(key, True)))
        for w in self.rows.winfo_children():
            w.destroy()
        supplies = (s or {}).get("supplies") or []
        if not supplies:
            T.paragraph(self.rows, "No supplies yet. Add items such as Repair Kits, revival items, or MAG.").grid(
                row=0, column=0, sticky="ew")
            self.rows.columnconfigure(0, weight=1)
            return
        have = self._have()
        for col, t in enumerate(("ITEM", "IN INVENTORY", "WARN BELOW", "")):
            T.label(self.rows, t, fg=T.FAINT, font=T.FONT_LABEL).grid(row=0, column=col, sticky="w",
                                                                    padx=(0 if col == 0 else 12, 0))
        self.rows.columnconfigure(0, weight=1)
        for r, e in enumerate(supplies, start=1):
            item = e.get("item")
            T.label(self.rows, e.get("name") or str(item), font=T.FONT_BOLD).grid(row=r, column=0, sticky="w", pady=2)
            n = None if have is None else have.get(item, 0)
            color = T.MUTED if n is None else T.GREEN if n >= e.get("want", 0) else \
                T.RED if n <= e.get("want", 0) // 3 else "#e39b2d"
            T.label(self.rows, "—" if n is None else str(n), fg=color, font=T.FONT_BOLD).grid(
                row=r, column=1, sticky="w", padx=(12, 0))
            box = ttk.Spinbox(self.rows, from_=0, to=9999, width=5)
            box.set(e.get("want", DEFAULT_WANT))
            box.grid(row=r, column=2, sticky="w", padx=(12, 0))
            for event in ("<FocusOut>", "<Return>", "<<Increment>>", "<<Decrement>>"):
                box.bind(event, lambda ev, it=item, b=box: b.after_idle(lambda: self._want(it, b)))
            bin_ = T.label(self.rows, "✕", fg=T.FAINT, font=("Segoe UI Symbol", 10), cursor="hand2")
            bin_.grid(row=r, column=3, sticky="e", padx=(12, 0))
            bin_.bind("<Button-1>", lambda ev, it=item: self._remove(it))
            bin_.bind("<Enter>", lambda ev, b=bin_: b.configure(fg=T.RED))
            bin_.bind("<Leave>", lambda ev, b=bin_: b.configure(fg=T.FAINT))
