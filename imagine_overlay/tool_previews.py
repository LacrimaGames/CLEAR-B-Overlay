"""The Tools pages' previews: each tool at work, like the Overlays tab's previews.

The tools' own panels and overlays in them are the real ones, filled with made-up data: the price
check, the stall prices, the price on hover, the tank search and its Store in Material Tank
list, the gear sets bar, the run overlay and its summary, the callout banner, the Dungeon Guide,
the quest tracker and the Fusion Helper. Prices are the Bazaar Checker's copy (no extra download:
nothing here asks for new prices). The game's own windows around them (the Bazaar Post, a stall,
the bag, the Material Tank, the equipment, the Item Depository List) are simple stand-ins drawn
here, with the game's item icons from your game folder.

A preview plays in a loop while its page shows, and stops when it doesn't. It reads nothing from
the game, saves no setting, and takes no clicks or keys: everything in it ignores the mouse and
the keyboard (BLOCK), so nothing in a preview can change anything.
"""
import copy
import logging
import re
import time
import tkinter as tk
import types

from . import previews as PV, theme as T

log = logging.getLogger("tool previews")

W, H = 520, 340                  # a preview's size
EVERY_MS = 60                    # frames while it plays
HIDDEN_MS = 500                  # how often a hidden one looks whether it shows again
BLOCK = "ClearbPreview"          # the bind tag that keeps clicks and keys out of a preview
GAME = {"bg": "#0e1826", "edge": "#56789c", "title": "#1b3150", "slot": "#152335", "slot_edge": "#35506d",
        "text": "#e8eef6", "faint": "#8aa0b8", "lit": "#f0c040", "ok": "#5fd08a", "ground": "#18222c"}


def ease(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def block(widget):
    """Make `widget` and everything in it ignore clicks and keys (the wheel still scrolls the page)."""
    root = widget.winfo_toplevel()
    if not root.bind_class(BLOCK, "<Button>"):
        for event in ("<Button>", "<ButtonRelease>", "<Double-Button>", "<Triple-Button>", "<B1-Motion>",
                      "<Key>", "<KeyRelease>", "<Enter>", "<Leave>", "<FocusIn>"):
            root.bind_class(BLOCK, event, lambda e: "break")
    stack = [widget]
    while stack:
        w = stack.pop()
        tags = w.bindtags()
        if tags[0] != BLOCK:
            w.bindtags((BLOCK,) + tags)
            try:
                w.configure(cursor="", takefocus=0)
            except tk.TclError:
                pass
        stack.extend(w.winfo_children())


class AppView:
    """The app as a preview's panels see it: the same, except that its settings are a copy that is
    never saved."""

    def __init__(self, app):
        self._app = app
        self._settings = None
        self.chars = {}

    @property
    def settings(self):
        if self._settings is None:          # (copied when first wanted: a preview that's never shown copies nothing)
            self._settings = copy.deepcopy(getattr(self._app, "settings", {}))
        return self._settings

    def __getattr__(self, name):
        return getattr(self._app, name)

    def save_settings(self):
        pass

    def char_settings(self, name=None):
        if name not in self.chars:
            self.chars[name] = char_copy(self._app)
        return self.chars[name]


def char_copy(app):
    """A copy of the shown character's settings (never saved), the defaults filled in."""
    from . import app as A
    s = copy.deepcopy(A.CHARACTER_DEFAULTS)
    try:
        if app.current:
            s.update(copy.deepcopy(app.char_settings(app.current)))
    except Exception:
        pass
    return s


def stub_client(name="Hero"):
    """A client for the panels that reads nothing: there's no game behind it."""
    return types.SimpleNamespace(name=name, pid=None, hwnd=0, mem=None, reads=None, gui=None, buffs=None,
                                 label=lambda: name, status_table=lambda: None)


def names():
    from .gear import _known_names
    return _known_names()


def market_items(app, n):
    """[(item, name)] of items with a usual price and some on sale (the most sold first), for the
    made-up examples; [] while there are no prices."""
    m = getattr(app, "market", None)
    if m is None or not m.ready():
        return []
    known, out = names(), []
    for key, entry in ((m.data or {}).get("items") or {}).items():
        if not isinstance(entry, dict) or not str(key).isdigit():
            continue
        sales = entry.get("sales") or {}
        if not isinstance(sales, dict) or not sales.get("median") or not entry.get("listings"):
            continue
        name = known.get(str(key))
        if name and name.isascii():
            out.append((-(sales.get("count") or 0), int(key), name))
    out.sort()
    return [(item, name) for _, item, name in out[:n]]


NOT_THE_ITEM = ("(", "Tag", "Voucher", "Present", "Ticket", "Coupon", "Box", "Recipe", "Gacha", "Bag")


def items_named(words, n, skip=()):
    """[(item, name)] of the first `n` items whose name has one of `words` (by item number)."""
    out = []
    for key, name in sorted(names().items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 0):
        if not str(key).isdigit() or not name or not name.isascii() or int(key) in skip:
            continue
        if any(re.search(rf"\b{re.escape(w)}\b", name) for w in words) and not any(w in name for w in NOT_THE_ITEM):
            out.append((int(key), name))
            if len(out) >= n:
                break
    return out


def examples(app, n):
    """Items for a made-up bag or stall: priced ones if the prices are in, else well-known ones."""
    return market_items(app, n) or items_named(("Tarot Card", "Orb of", "Repair Kit", "Bead", "Magatama"), n)


# ---------------------------------------------------------------- the base

class Preview:
    """A preview card on a tool page. Fill in build() (once), reset() (at each loop's start),
    `script` [(seconds, function)] and frame(t) (every frame); `path` [(seconds, x, y)] moves a
    cursor, `clicks` [seconds] shows a click where it is then."""

    LOOP = 12.0
    FRAME_MS = 0                    # redrawn at most this often (and right after a step); 0: every frame
    LEAST_W = 320                   # never narrower, in a card with less room too
    TEXT = ""

    def __init__(self, app, parent, text=None):
        self.app = app
        self.view = AppView(app)
        body = app._section(parent, "Preview", text or self.TEXT)
        body.columnconfigure(0, weight=1)
        self.card = body.master
        self.scene = tk.Frame(body, bg=PV.SCENE, width=W, height=H)
        self.scene.grid(row=2, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.scene.grid_propagate(False)
        self.scene.pack_propagate(False)
        self.c = T.ReusingCanvas(self.scene, bg=PV.SCENE, highlightthickness=0, bd=0, width=W, height=H)
        self.c.place(x=0, y=0)
        self.images, self.layers = [], []
        self.script, self.path, self.clicks = [], [], []
        self.built = self.broken = False
        self.job, self.hidden = None, True
        self.t0, self.ran = 0.0, set()
        self.drawn_at = -1e9
        self.w = W                     # as wide as the page has room for (at most W)
        self.scene.after(400, self._tick)

    # ------------------------------------------------------------ playing

    def _tick(self):
        self.job = None
        try:
            shown = bool(self.scene.winfo_viewable())
        except tk.TclError:
            return                                      # (the app is closing)
        if not shown:
            self.hidden = True
            self.job = self.scene.after(HIDDEN_MS, self._tick)
            return
        if not self.built:
            self.built = True
            try:
                self.build()
                block(self.scene)
            except Exception:
                log.exception("the %s preview can't be built", type(self).__name__)
                self.broken = True
                self.c.create_text(W // 2, H // 2, text="This preview could not be shown.", fill=GAME["faint"],
                                   font=T.FONT)
        if self.broken:
            return
        self._fit()
        now = time.monotonic()
        if self.hidden or now - self.t0 >= self.LOOP:
            self.hidden = False
            self.t0, self.ran, self.drawn_at = now, set(), -1e9
            self._safe(self.reset, True)
        t = now - self.t0
        stepped = False
        for i, (at, fn) in enumerate(self.script):
            if at <= t and i not in self.ran:
                self.ran.add(i)
                self._safe(fn, True)
                stepped = True
        if stepped or now - self.drawn_at >= self.FRAME_MS / 1000:
            self.drawn_at = now
            self._safe(lambda: self.frame(t))
        self._safe(lambda: self._cursor(t))
        self.job = self.scene.after(EVERY_MS, self._tick)

    def _fit(self):
        """The scene as wide as its card has room for (the game's stand-ins on its right shrink)."""
        try:
            room = self.scene.master.winfo_width() - 34
        except tk.TclError:
            return
        w = max(self.LEAST_W, min(W, room)) if room > 50 else W
        if w != self.w:
            self.w = w
            self.scene.configure(width=w)
            self.c.configure(width=w)

    def _safe(self, fn, then_block=False):
        try:
            fn()
        except Exception:
            log.debug("preview %s: a step failed", type(self).__name__, exc_info=True)
        if then_block:
            try:
                block(self.scene)                       # (what a step built takes no clicks either)
            except tk.TclError:
                pass

    def build(self):
        pass

    def reset(self):
        pass

    def frame(self, t):
        pass

    # ------------------------------------------------------------ the cursor

    def at(self, t):
        """Where the cursor is at `t`, or None (no cursor)."""
        if not self.path:
            return None
        if t <= self.path[0][0]:
            return self.path[0][1:]
        for (t0, x0, y0), (t1, x1, y1) in zip(self.path, self.path[1:]):
            if t0 <= t <= t1:
                p = ease((t - t0) / (t1 - t0)) if t1 > t0 else 1.0
                return x0 + (x1 - x0) * p, y0 + (y1 - y0) * p
        return self.path[-1][1:]

    def _cursor(self, t):
        spot = self.at(t)
        for canvas, dx, dy in [(self.c, 0, 0)] + self.layers:
            canvas.delete("cursor")
            if spot is None:
                continue
            x, y = spot[0] - dx, spot[1] - dy
            clicked = [t - at for at in self.clicks if 0 <= t - at < 0.4]
            if clicked:
                r = 6 + 30 * clicked[0]
                canvas.create_oval(x - r, y - r, x + r, y + r, outline=GAME["lit"], width=2, tags="cursor")
            pts = (0, 0, 0, 17, 4, 13, 7, 20, 10, 19, 7, 12, 12, 12)
            canvas.create_polygon([v + (x if i % 2 == 0 else y) for i, v in enumerate(pts)], fill="#ffffff",
                                  outline="#000000", tags="cursor")
            canvas.tag_raise("cursor")

    # ------------------------------------------------------------ helpers

    def layer(self, x, y):
        """A canvas of its own at (x, y) of the scene, for an overlay's real drawing (the cursor shows
        on it too)."""
        c = T.ReusingCanvas(self.scene, bd=0, highlightthickness=0, bg=PV.SCENE, width=10, height=10)
        c.place(x=x, y=y)
        self.layers.append((c, x, y))
        return c

    def move_layer(self, c, x, y):
        c.place(x=x, y=y)
        self.layers = [(lc, x, y) if lc is c else (lc, lx, ly) for lc, lx, ly in self.layers]

    def panel(self, x, y, w, h=None):
        """A frame for a real panel at (x, y), `w` wide (as high as it needs, or `h`)."""
        f = tk.Frame(self.scene, bg=T.CARD, highlightthickness=1, highlightbackground=T.BORDER)
        f.place(x=x, y=y, width=w, **({"height": h} if h else {}))
        return f

    def make_overlay(self):
        """A real BuffOverlay for a made-up client, never shown: the overlays here are drawn from it
        (one for every preview)."""
        overlay = getattr(self.app, "tool_preview_overlay", None)
        if overlay is None:
            from .buffs.overlay import BuffOverlay
            s = char_copy(self.app)
            overlay = BuffOverlay(self.app, stub_client())
            overlay.settings = lambda: s
            overlay.unlocked = False
            self.app.tool_preview_overlay = overlay
        return overlay

    def icon(self, item, size=24):
        try:
            image = self.app.item_icon(item, size)
        except Exception:
            image = None
        if image is not None:                # (kept once: frames ask for the same icon again and again)
            self.__dict__.setdefault("icons", {})[id(image)] = image
        return image

    def window(self, x, y, w, h, title, tag="static"):
        """A stand-in for one of the game's windows."""
        c = self.c
        c.create_rectangle(x, y, x + w, y + h, fill=GAME["bg"], outline=GAME["edge"], tags=tag)
        c.create_rectangle(x + 1, y + 1, x + w - 1, y + 19, fill=GAME["title"], outline="", tags=tag)
        c.create_text(x + 8, y + 10, text=title, anchor="w", fill=GAME["text"], font=("Segoe UI", 8, "bold"),
                      tags=tag)
        c.create_text(x + w - 10, y + 10, text="×", fill=GAME["faint"], font=("Segoe UI", 9), tags=tag)

    def slot(self, x, y, item=None, size=34, count=None, lit=False, tag="static"):
        """A stand-in for one of the game's item cells, its icon in it."""
        c = self.c
        c.create_rectangle(x, y, x + size, y + size, fill=GAME["slot"],
                           outline=GAME["lit"] if lit else GAME["slot_edge"], width=2 if lit else 1, tags=tag)
        if item is None:
            return
        image = self.icon(item, size - 6)
        if image is not None:
            c.create_image(x + size // 2, y + size // 2, image=image, tags=tag)
        else:
            c.create_rectangle(x + 6, y + 6, x + size - 6, y + size - 6, fill="#3a5675", outline="", tags=tag)
        if count and count > 1:
            c.create_text(x + size - 3, y + size - 2, text=f"{count:,}", anchor="se", fill="#ffffff",
                          font=("Segoe UI", 7, "bold"), tags=tag)

    def caption(self, text, y=H - 12, tag="dyn"):
        self.c.create_text(self.w // 2, y, text=text, fill=GAME["faint"], font=("Segoe UI", 8, "italic"), tags=tag)

    def typing(self, var, word, start, every=0.13):
        """Script steps that type `word` into `var` from `start` on, a letter at a time."""
        return [(start + i * every, lambda v=word[:i + 1]: var.set(v)) for i in range(len(word))]


# ---------------------------------------------------------------- Gear Swapper

PILLOW_SHOT = 2059


class GearPreview(Preview):
    TEXT = "Select a set on the in-game bar, or select Equip Set here, and the app equips its items one by one."
    LOOP = 11.0
    FRAME_MS = 250
    SLOTS = (("Head", ("Helmet", "Hat", "Crown", "Mask", "Cap")), ("Body", ("Armor", "Coat", "Jacket", "Gusoku")),
             ("Arms", ("Gloves", "Gauntlet", "Armguard")), ("Legs", ("Pants", "Leggings", "Greaves")),
             ("Feet", ("Boots", "Shoes")), ("Weapon", ("Sword", "Blade", "Katana")), ("Ring", ("Ring",)),
             ("Accessory", ("Earring", "Pendant", "Necklace")))

    def build(self):
        from . import equip as E
        from .overlays.gear_sets import GearSetsBar
        taken = set()
        self.pieces = []                     # [(slot, item of set A, item of set B)]
        for slot, words in self.SLOTS:
            two = items_named(words, 2, taken)
            taken.update(i for i, _ in two)
            a = two[0][0] if two else None
            b = two[1][0] if len(two) > 1 else a
            if slot == "Weapon":
                a = PILLOW_SHOT                      # (what's worn first: a weapon players know)
            self.pieces.append((slot, a, b))
        overlay = self.make_overlay()

        class Bar(GearSetsBar):
            sets_shown = [{"name": "Main", "icon": "sword"}, {"name": "Farming", "icon": "xp"},
                          {"name": "Healer", "icon": "heal"}]
            running = shown_status = None

            def sets(self):
                return self.sets_shown

            def setup_shown(self):
                return False

            def running_here(self):
                return self.running

            def status(self):
                return self.shown_status

            def why(self, s):
                return None

        self.bar = Bar(overlay)
        self.E = E
        self.bar_c = self.layer(244, 60)
        self.window(14, 14, 214, 312, "Equipment")
        self.clicks = [2.0]
        self.script = [(2.0, self._start)] + [(2.6 + 0.45 * i, lambda i=i: self._swap(i)) for i in range(8)] + \
            [(2.6 + 0.45 * 8, self._done)]

    def _set_spot(self, i):
        x, y = self.bar.spot_of(i)
        icon = self.bar._icon()
        from .overlays.floating import HEAD_H
        return self.bar_x + x + icon // 2, 60 + y + icon // 2 + (HEAD_H if self.bar.header else 0)

    def reset(self):
        from .overlays.gear_sets import STRIP_W
        self.bar_x = max(236, self.w - STRIP_W - 10)
        self.move_layer(self.bar_c, self.bar_x, 60)
        target = self._set_spot(1)
        self.path = [(0, self.w + 40, 300), (1.0, self.w + 40, 300), (1.8, *target), (2.6, *target),
                     (3.4, self.w - 60, 290)]
        self.on = [a for _, a, _ in self.pieces]
        self.lit = None
        self.bar.running = self.bar.shown_status = None

    def _start(self):
        self.bar.running = "Farming"
        self.bar.shown_status = self.E.Status(self.E.RUNNING, "Equipping Farming", total=len(self.pieces))

    def _swap(self, i):
        self.on[i] = self.pieces[i][2]
        self.lit = i
        self.bar.shown_status = self.E.Status(self.E.RUNNING, "Equipping Farming", count=i + 1,
                                              total=len(self.pieces), right=self.pieces[i][0])

    def _done(self):
        self.lit = None
        self.bar.running = None
        self.bar.shown_status = self.E.Status(self.E.DONE, "Farming equipped", f"{len(self.pieces)} items equipped")

    def frame(self, t):
        c = self.c
        c.delete("dyn")
        c.create_text(self.bar_x, 44, text="In-game gear sets bar", anchor="w", fill=GAME["faint"],
                      font=("Segoe UI", 8), tags="dyn")
        for i, ((slot, _, _), item) in enumerate(zip(self.pieces, self.on)):
            x, y = 36 + (i % 2) * 100, 40 + (i // 2) * 70
            self.slot(x, y, item, size=40, lit=self.lit == i, tag="dyn")
            c.create_text(x + 20, y + 50, text=slot, fill=GAME["faint"], font=("Segoe UI", 7), tags="dyn")
        self.bar.render(self.bar_c)


# ---------------------------------------------------------------- Bazaar Checker

class BazaarPreview(Preview):
    TEXT = ("Beside your Bazaar Post, view your listing prices or look up any item. In another player’s stall, "
            "compare the selected listing with the rest of the bazaar. In your inventory, a depository box, or "
            "the Material Tank, hover over an item to see its price.")
    LOOP = 22.0

    def build(self):
        from . import bazaar as BZ, hover_prices as HP
        self.BZ, self.HP = BZ, HP
        self.goods = examples(self.app, 9)
        client = stub_client()
        # 1. the price check beside the Bazaar Post
        self.post_frame = self.panel(8, 8, BZ.WIDTH, H - 16)
        check = self.check = BZ.PriceCheck(self.view, client)
        check.top = self.scene
        check.keep = lambda item: True
        body = tk.Frame(self.post_frame, bg=T.CARD, padx=10, pady=8)
        body.pack(fill="both", expand=True)
        check.build(body)
        mine = self.goods[:3]
        check.posted = [(i, n, 1) for i, n in mine]
        check.carried = [(i, n, c) for (i, n), c in zip(self.goods[3:6], (12, 3, 40))]
        check.status.configure(text=check.market.status()[0])
        # 2. the stall prices beside another player's stall
        self.stall_frame = self.panel(8, 8, 250)
        stall = self.stall = HP.StallPrices(self.view, client)
        stall.top = self.scene
        stall.owner, stall.here = "Pixie", None
        body = tk.Frame(self.stall_frame, bg=T.CARD, padx=10, pady=8)
        body.pack(fill="both", expand=True)
        stall.build(body)
        # 3. the price on hover, in your bag
        self.hover_frame = self.panel(250, 70, 200)
        hover = self.hover = HP.HoverPrice(self.view, client)
        body = tk.Frame(self.hover_frame, bg=T.CARD)
        body.pack(fill="both", expand=True)
        hover.build(body)
        word = (self.goods[0][1].split() or ["Orb"])[0] if self.goods else "Orb"
        self.word = word[:6]
        self.asks = []
        market = check.market
        for item, name in self.goods[:4]:
            ip = market.item(item) if market.ready() else None
            usual = (ip.usual()[0] if ip is not None else None) or 100_000
            self.asks.append((item, name, int(round(usual * (0.85 if len(self.asks) % 2 == 0 else 1.3), -3))))
        cell = lambda i: (300, 52 + i * 62)
        self.path = [(0, 600, 320), (9.0, 600, 320), (9.8, *cell(0)), (12.4, *cell(0)), (13.0, *cell(1)),
                     (15.6, *cell(1)), (16.2, 600, 320), (17.0, 600, 320), (17.8, 92, 120), (21.6, 92, 120)]
        self.script = [(0.2, self._post), (3.0, lambda: check._pick_tab("buying"))] + \
            self.typing(check.text, self.word, 3.4) + \
            [(6.2, self._open), (9.0, self._stall), (9.8, lambda: self._point(0)), (13.0, lambda: self._point(1)),
             (16.2, lambda: self._point(None)), (17.0, self._bag), (17.8, self._hover)]

    def reset(self):
        for f in (self.stall_frame, self.hover_frame):
            f.place_forget()
        self.post_frame.place(x=8, y=8, width=self.BZ.WIDTH, height=H - 16)
        self.phase = "post"
        if self.check.detail is not None:
            self.check._back()
        self.check.text.set("")
        self.check._pick_tab("listing")

    def _post(self):
        self.check.lists.rows = None
        self.check._show_lists()

    def _open(self):
        found = self.check.found
        if self.goods:
            self.check._open(*self.goods[0])

    def _stall(self):
        self.post_frame.place_forget()
        self.stall_frame.place(x=8, y=8, width=250)
        self.phase = "stall"
        self._point(None)

    def _point(self, i):
        HP = self.HP
        if i is None or i >= len(self.asks):
            self.stall.pointed = None
        else:
            item, name, asked = self.asks[i]
            self.stall.pointed = HP.Listing((0, 0, 0, 0), name, item, asked)
        self.stall._fill()
        self.pointed = i

    def _bag(self):
        self.stall_frame.place_forget()
        self.phase = "bag"

    def _hover(self):
        if not self.goods:
            return
        item, _ = self.goods[1] if len(self.goods) > 1 else self.goods[0]
        text = self.hover.text_for(types.SimpleNamespace(item=item, count=12))
        if text is None:
            return
        self.hover.head.configure(text=text[0])
        self.hover.line.configure(text=text[1])
        self.hover_frame.place(x=214, y=58, width=230)

    def frame(self, t):
        c = self.c
        c.delete("dyn")
        if self.phase == "post":
            x0 = self.BZ.WIDTH + 16
            self.window(x0, 8, max(60, self.w - x0 - 8), H - 16, "Bazaar Post", tag="dyn")
            for i, (item, _) in enumerate(self.goods[:3] + self.goods[3:6]):
                self.slot(x0 + 12 + (i % 3) * 38, 36 + (i // 3) * 40, item, size=34, tag="dyn")
            self.caption("Your Bazaar Post with the price check beside it", y=H - 22)
        elif self.phase == "stall":
            x0, w = 266, max(80, self.w - 274)
            self.window(x0, 8, w, 280, "Bazaar (Pixie)", tag="dyn")
            for i, (item, name, asked) in enumerate(self.asks):
                y = 32 + i * 62
                lit = getattr(self, "pointed", None) == i
                c.create_rectangle(x0 + 8, y, x0 + w - 8, y + 54, fill="#1a2b42" if lit else GAME["slot"],
                                   outline=GAME["lit"] if lit else GAME["slot_edge"], tags="dyn")
                image = self.icon(item, 26)
                if image is not None:
                    c.create_image(x0 + 26, y + 20, image=image, tags="dyn")
                c.create_text(x0 + 46, y + 14, text=name[:22], anchor="w", fill=GAME["text"],
                              font=("Segoe UI", 8, "bold"), tags="dyn")
                c.create_text(x0 + w - 14, y + 40, text=f"{asked:,}", anchor="e", fill=GAME["lit"],
                              font=("Segoe UI", 8, "bold"), tags="dyn")
            self.caption("Another player’s stall (hovering over a listing)", y=H - 22)
        else:
            self.window(20, 40, 190, 230, "Inventory", tag="dyn")
            bag = self.goods[:9]
            for i in range(20):
                item = bag[i][0] if i < len(bag) else None
                self.slot(30 + (i % 4) * 42, 68 + (i // 4) * 40, item, size=36,
                          count=12 if i == 1 else None, lit=i == 1 and self.hover_frame.winfo_ismapped(), tag="dyn")
            self.caption("Your inventory (hovering over an item)", y=H - 22)


# ---------------------------------------------------------------- Material Tank Lookup

class TankPreview(Preview):
    TEXT = ("Adds a search box to the Material Tank to show which page contains an item and how many you have. "
            "Store in Tank appears below your inventory and lists eligible stacks; select the stacks you want "
            "to store.")
    LOOP = 15.0

    def build(self):
        from . import tank as TK
        from . import store_button as SB, tank_store as TS
        self.TK = TK
        from .tank_items import SHIPPED
        known = names()
        mats = [(i, known[str(i)]) for i in sorted(SHIPPED) if (known.get(str(i)) or "").isascii()
                and known.get(str(i))][:12]
        self.entries = [TK.Entry(i, n, (37 * (k + 3)) % 900 + 12, 999, 1 + k // 3) for k, (i, n) in enumerate(mats)]
        client = stub_client()
        self.search_frame = self.panel(8, 8, TK.WIDTH)
        s = self.search = TK.TankSearch(self.view, client)
        s.top = self.scene
        body = tk.Frame(self.search_frame, bg=T.CARD, padx=10, pady=8)
        body.pack(fill="both", expand=True)
        s.build(body)
        s.entries, s.page = self.entries, (2, 4)
        pick = mats[7][1] if len(mats) > 7 else (mats[-1][1] if mats else "Pearl")
        self.word = pick.split()[0][:5]
        # Store in Tank's list (its own widgets, ticked as you'd see them)
        bag = mats[:5]
        lines = []
        for k, (i, n) in enumerate(bag):
            ln = TS.Line(i, n)
            ln.slots, ln.count = [k], 10 + 7 * k
            lines.append(ln)
        self.bag = bag
        self.list_frame = self.panel(150, 40, 360)
        store = SB.StoreList.__new__(SB.StoreList)
        store.button = types.SimpleNamespace(app=self.view, off=lambda: [])
        store.lines = lines
        store.build(self.list_frame)
        self.store = store
        button = (60, 290)
        self.path = [(0, 600, 320), (7.6, 600, 320), (8.4, *button), (8.8, *button), (9.2, 600, 300),
                     (14.8, 600, 300)]
        self.clicks = [8.6]
        self.script = self.typing(s.text, self.word, 0.8, 0.18) + \
            [(5.6, lambda: s.text.set("")), (6.6, self._bag), (8.6, self._list), (11.6, self._store)] + \
            [(12.0 + 0.4 * k, lambda k=k: self._gone(k)) for k in range(len(bag))]

    def reset(self):
        self.phase, self.gone = "tank", set()
        self.list_frame.place_forget()
        self.search_frame.place(x=8, y=8, width=self.TK.WIDTH)
        self.search.text.set("")

    def _bag(self):
        self.search_frame.place_forget()
        self.phase = "bag"

    def _list(self):
        self.list_frame.place(x=146, y=40, width=min(360, self.w - 154))

    def _store(self):
        self.list_frame.place_forget()

    def _gone(self, k):
        self.gone.add(k)

    def frame(self, t):
        c = self.c
        c.delete("dyn")
        if self.phase == "tank":
            x0 = self.TK.WIDTH + 16
            w = max(60, self.w - x0 - 8)
            self.window(x0, 8, w, H - 16, "Material Tank", tag="dyn")
            for k, e in enumerate(e for e in self.entries if e.page == 2):
                y = 34 + k * 30
                image = self.icon(e.item, 20)
                if image is not None:
                    c.create_image(x0 + 14, y + 10, image=image, tags="dyn")
                c.create_text(x0 + 28, y + 4, text=e.name[:16], anchor="w", fill=GAME["text"], font=("Segoe UI", 7),
                              tags="dyn")
                c.create_text(x0 + 28, y + 16, text=f"{e.count} / {e.most}", anchor="w", fill=GAME["faint"],
                              font=("Segoe UI", 7), tags="dyn")
            c.create_text(x0 + w // 2, H - 22, text="◀   2 / 4   ▶", fill=GAME["text"], font=("Segoe UI", 8), tags="dyn")
        else:
            self.window(14, 40, 128, 236, "Inventory", tag="dyn")
            for k in range(12):
                item = self.bag[k][0] if k < len(self.bag) and k not in self.gone else None
                self.slot(24 + (k % 3) * 38, 66 + (k // 3) * 38, item, size=34,
                          count=10 + 7 * k if item else None, tag="dyn")
            lit = 8.0 <= t <= 9.0
            c.create_rectangle(16, 280, 140, 300, fill=T.ACCENT if lit else T.ACCENT_SOFT, outline="", tags="dyn")
            c.create_text(78, 290, text="Store in Tank", fill="#ffffff", font=("Segoe UI", 8, "bold"), tags="dyn")
            if self.gone:
                self.caption(f"Stored {len(self.gone)} of {len(self.bag)} stacks", y=H - 22)


# ---------------------------------------------------------------- Dungeon Guide, Quest Tracker (pictures)

class GuidePreview(Preview):
    """The guide the way it opens now ("guide_open_as": its header, the small one or the large one)."""

    TEXT = ("In-game preview of the Dungeon Guide as it opens in a dungeon, using Home II as an example. "
            "The large guide is shown smaller here than in the game.")
    LOOP, FRAME_MS, LEAST_W = 3600.0, 400, 260
    FOLDED_H = 84                                # the scene around the header alone

    def build(self):
        from .guides.popup import GuidePopup
        from .previews import Previews
        overlay = self.make_overlay()
        overlay.client._here = Previews.sample_run()
        popup = GuidePopup(overlay)
        popup.redraw = lambda: None
        popup.open({"own": None, "room": "Home II Ichigaya Ruins Route"})
        popup.pulse_until = 0.0
        popup.room = lambda: H - 40              # (no game window: the preview's size)
        popup.across = lambda: self.w - 12
        popup.text_size = lambda: 8 if popup.small or self.w >= 400 else 6
        self.popup, self.how = popup, None
        self.canvas = self.layer(6, 8)

    def reset(self):
        self.how = None

    def opens(self):
        """The way it opens; while the tour explains its maps, a guide that opens as its header is open."""
        how = self.app.settings.get("guide_open_as", "header")
        tour = getattr(self.app, "tour", None)
        return "large" if how == "header" and tour is not None and self.card in (tour.target or ()) else how

    def frame(self, t):
        p, how = self.popup, self.opens()
        if how != self.how:
            self.how = how
            p.view, p.folded = "small" if how == "small" else "large", how == "header"
            self.canvas.delete("all")
            self.scene.configure(height=self.FOLDED_H if p.folded else H)
        self.c.delete("hint")
        if p.folded:
            self.c.create_text(12, 34, text="Select the four arrows for the large guide, or the small screen "
                                            "for the small guide.", anchor="nw", fill=GAME["faint"],
                               font=T.FONT, width=self.w - 24, tags="hint")
        p.folded_width = min(380, self.w - 12)
        if p.steps is not None:
            p.steps.least_w, p.steps.list_share = min(388, self.w - 12), 0.42 if self.w >= 400 else 0.48
        p.render(self.canvas)


class QuestPreview(Preview):
    TEXT = ("In-game preview of your active quests, using sample quests. Quests with objectives in your "
            "current area appear first.")
    LOOP = 3600.0

    def build(self):
        from . import megaten as MT, quests as Q
        from .quest_panel import QuestPanel
        guides = MT.quests()
        picked = []
        for qid, guide in sorted(guides.items()):
            steps = guide.get("steps") or []
            if len(steps) >= 2 and (guide.get("title") or "").isascii():
                picked.append((qid, guide))
            if len(picked) >= 4:
                break
        overlay = self.make_overlay()
        panel = QuestPanel(overlay)
        panel.redraw = lambda: None
        panel.state = Q.State(0, [Q.Quest(qid, 1, [3, 0, 0]) for qid, _ in picked])
        panel.folded = False
        panel.room = lambda: H - 50
        if picked:
            panel.opened.add(picked[0][0])
        self.panel_ = panel
        self.canvas = self.layer(10, 8)

    def reset(self):
        self.panel_.render(self.canvas)


# ---------------------------------------------------------------- Callouts

class CalloutPreview(Preview):
    TEXT = ("In-game preview. When an enemy starts a dangerous cast, a banner appears with a countdown and a "
            "sound. A banner also appears when a tracked enemy shows up.")
    LOOP = 11.0

    def build(self):
        from . import callouts as CO
        self.CO = CO
        overlay = self.make_overlay()
        self.banner = overlay.callouts
        self.banner_c = self.layer(0, 0)
        self.script = [(1.0, self._cast), (5.6, self._clear), (6.4, self._appear), (10.0, self._clear)]

    def reset(self):
        self.banner.alerts = []
        self.cast_at = self.appear_at = None

    def _cast(self):
        now = time.monotonic()
        self.cast_at = now
        rule = {"when": "cast", "color": "red", "always": True}
        self.banner.alerts = [self.CO.Alert(rule, "Sol Niger", "by Alciel", now, 4.0, now + 4.6)]

    def _appear(self):
        now = time.monotonic()
        self.appear_at = now
        rule = {"when": "appear", "color": "amber", "always": True}
        self.banner.alerts = [self.CO.Alert(rule, "Belphegor appeared", "", now, None, now + 3.5)]

    def _clear(self):
        self.banner.alerts = []

    def frame(self, t):
        c = self.c
        c.delete("dyn")
        c.create_rectangle(0, 120, W, H, fill=GAME["ground"], outline="", tags="dyn")
        for i in range(8):
            c.create_line(0, 150 + i * 26, W, 140 + i * 30, fill="#1f2c38", tags="dyn")

        def plate(x, y, name, hp, cast=None, part=0.0):
            c.create_oval(x - 18, y + 30, x + 18, y + 40, fill="#0b1118", outline="", tags="dyn")
            c.create_rectangle(x - 10, y - 6, x + 10, y + 32, fill="#3b2a4a", outline="#6a4a8a", tags="dyn")
            c.create_text(x, y - 34, text=name, fill="#ff8a7a", font=("Segoe UI", 9, "bold"), tags="dyn")
            c.create_rectangle(x - 40, y - 24, x + 40, y - 19, fill="#2a0e0e", outline="", tags="dyn")
            c.create_rectangle(x - 40, y - 24, x - 40 + 80 * hp, y - 19, fill="#d04040", outline="", tags="dyn")
            if cast:
                c.create_rectangle(x - 40, y - 16, x + 40, y - 11, fill="#1a1a2a", outline="", tags="dyn")
                c.create_rectangle(x - 40, y - 16, x - 40 + 80 * part, y - 11, fill="#e0a030", outline="", tags="dyn")
                c.create_text(x + 46, y - 13, text=cast, anchor="w", fill="#e0a030", font=("Segoe UI", 8), tags="dyn")

        casting = 1.0 <= t <= 5.0
        plate(170, 230, "Alciel", 0.72, "Sol Niger" if casting else None, (t - 1.0) / 4.0 if casting else 0)
        if t >= 6.4:
            plate(370, 210, "Belphegor", 1.0)
        c.create_oval(250, 290, 270, 300, fill="#0b1118", outline="", tags="dyn")
        c.create_rectangle(254, 262, 266, 294, fill="#2a4a6a", outline="#5a8aba", tags="dyn")
        c.create_text(260, 254, text="Hero", fill="#9ad0ff", font=("Segoe UI", 8, "bold"), tags="dyn")
        self.banner_c.delete("all")
        if self.banner.alerts:
            w, _ = self.banner.render(self.banner_c)
            x = max(4, (self.w - w) // 2)
            self.banner_c.place(x=x, y=12)
            self.layers[0] = (self.banner_c, x, 12)
        else:
            self.banner_c.place_forget()


# ---------------------------------------------------------------- UI Fixer

class FixerPreview(Preview):
    TEXT = ("In-game preview. After a client crash resets your depository boxes, Fix Names and Colours opens "
            "each box’s settings and restores its name and colour.")
    LOOP = 15.0
    BOXES = (("Materials", "#5fd08a"), ("Gear", "#6ab0ff"), ("Demons", "#d070e0"), ("Tarot Cards", "#f0c040"),
             ("Gems", "#40d0d0"), ("Event items", "#ff8a7a"), ("Keep", "#e8eef6"), ("Spare", "#a0a0a0"))

    def build(self):
        self.script = [(1.0, self._crash)]
        at = 3.6
        self.steps = []
        for i in range(len(self.BOXES)):
            each = 1.2 if i < 3 else 0.45
            self.steps.append((at, each))
            self.script += [(at, lambda i=i: self._open(i)), (at + each * 0.85, lambda i=i: self._fixed(i))]
            at += each
        self.end = at

    def reset(self):
        row = lambda i: (130, 50 + i * 32)
        bx, by = self.w - 70, 304
        self.path = [(0, self.w + 40, 320), (2.0, self.w + 40, 320), (2.8, bx, by), (3.2, bx, by)]
        self.clicks = [3.0]
        for i, (at, each) in enumerate(self.steps):
            self.path += [(at, *row(i)), (at + each * 0.6, *row(i))]
            self.clicks.append(at + 0.05)
        self.path.append((self.end + 0.6, self.w + 40, 320))
        self.names = [n for n, _ in self.BOXES]
        self.colors = [c for _, c in self.BOXES]
        self.dialog = None
        self.note = ""

    def _crash(self):
        self.names = [f"Item Depository {i + 1}" for i in range(len(self.BOXES))]
        self.colors = ["#e8eef6"] * len(self.BOXES)
        self.note = "Reset by a client crash"

    def _open(self, i):
        self.dialog = (i, time.monotonic())
        self.note = "Restoring box names and colours (do not move the mouse)"

    def _fixed(self, i):
        self.names[i], self.colors[i] = self.BOXES[i]
        self.dialog = None
        if i == len(self.BOXES) - 1:
            self.note = "Done. All box names and colours have been restored."

    def frame(self, t):
        c = self.c
        c.delete("dyn")
        self.window(14, 14, 220, 300, "Item Depository List", tag="dyn")
        for i, (name, color) in enumerate(zip(self.names, self.colors)):
            y = 40 + i * 32
            c.create_rectangle(24, y, 224, y + 26, fill=GAME["slot"], outline=GAME["slot_edge"], tags="dyn")
            c.create_text(34, y + 13, text=name, anchor="w", fill=color, font=("Segoe UI", 8, "bold"), tags="dyn")
        lit = 2.6 <= t <= 3.3
        bx = self.w - 70
        c.create_rectangle(bx - 65, 292, bx + 65, 316, fill=T.ACCENT if lit else T.ACCENT_SOFT, outline="", tags="dyn")
        c.create_text(bx, 304, text="Fix Names and Colours", fill="#ffffff", font=("Segoe UI", 8, "bold"), tags="dyn")
        if self.dialog is not None:
            i, since = self.dialog
            name, color = self.BOXES[i]
            typed = name[:max(0, int((time.monotonic() - since) * 22))]
            x, y = 244, 70
            self.window(x, y, min(220, self.w - x - 8), 150, "Box Settings", tag="dyn")
            c.create_text(x + 12, y + 38, text="Name", anchor="w", fill=GAME["faint"], font=("Segoe UI", 8), tags="dyn")
            c.create_rectangle(x + 56, y + 28, x + 208, y + 48, fill="#0a121c", outline=GAME["slot_edge"], tags="dyn")
            c.create_text(x + 62, y + 38, text=typed, anchor="w", fill=GAME["text"], font=("Segoe UI", 8), tags="dyn")
            c.create_text(x + 12, y + 70, text="Colour", anchor="w", fill=GAME["faint"], font=("Segoe UI", 8), tags="dyn")
            c.create_rectangle(x + 56, y + 60, x + 80, y + 80, fill=color, outline=GAME["slot_edge"], tags="dyn")
            r, g, b = (int(color[k:k + 2], 16) for k in (1, 3, 5))
            c.create_text(x + 90, y + 70, text=f"R {r}   G {g}   B {b}", anchor="w", fill=GAME["text"],
                          font=("Segoe UI", 8), tags="dyn")
            c.create_rectangle(x + 150, y + 116, x + 208, y + 138, fill=GAME["title"], outline=GAME["edge"], tags="dyn")
            c.create_text(x + 179, y + 127, text="OK", fill=GAME["text"], font=("Segoe UI", 8, "bold"), tags="dyn")
        if self.note:
            c.create_text(244, 250, text=self.note, anchor="w", width=self.w - 252, fill=GAME["faint"],
                          font=("Segoe UI", 8, "italic"), tags="dyn")


# ---------------------------------------------------------------- Run Log

# The run's drops: Tarot Card: X of Cups, Epitaph Base, Tarot Card: IX of Rods
RUN_DROPS = (7546, 21488, 7559)


class RunPreview(Preview):
    TEXT = ("Tracks loot and rewards throughout a run. View the summary when the run ends or select Finish Run "
            "Now.")
    LOOP = 17.0
    FRAME_MS = 250

    def build(self):
        from . import runs as RU
        self.RU = RU
        overlay = self.make_overlay()
        self.over = RU.RunOverlay(overlay)
        self.over_c = self.layer(250, 10)
        known = names()
        self.drops = [(item, known.get(str(item)) or f"Item {item}") for item in RUN_DROPS]
        self.summary_frame = self.panel(14, 10, W - 28)
        self.script = [(1.0 + 1.3 * k, lambda k=k: self._drop(k)) for k in range(len(self.drops))] + \
            [(10.6, self._finish)]

    def reset(self):
        run = self.RU.Run("Hero", "Valuable Challenge", {}, (97, 10, 100), now=time.time() - 754)
        run.macca, run.xp = 214_500, 0.041
        run.entries, run.inside = 3, 2 * 226.0          # (two entries over, in the third)
        self.over.run = run
        self.said = None
        self.summary_frame.place_forget()
        for w in self.summary_frame.winfo_children():
            w.destroy()
        self.over_x = max(8, self.w - self.over.size()[0] - 8)
        self.move_layer(self.over_c, self.over_x, 10)
        spot = self._finish_spot()
        self.path = [(0, self.w + 40, 330), (8.8, self.w + 40, 330), (9.8, *spot), (10.8, *spot),
                     (11.2, self.w + 40, 330)]
        self.clicks = [10.5]

    def _finish_spot(self):
        self.over.render(self.over_c)
        x0, y0, x1, y1 = self.over.zones.get("finish", (0, 0, 100, 20))
        return self.over_x + (x0 + x1) // 2, 10 + (y0 + y1) // 2

    def _drop(self, k):
        run = self.over.run
        item, name = self.drops[k]
        n = 1
        run.items[item] = run.items.get(item, 0) + n
        run.drops.append((item, n))
        run.macca += 18_000 + 9_000 * k
        run.xp += 0.004
        self.said = (f"You obtained {name}" + (f" ×{n}" if n > 1 else ""), time.monotonic())

    def _finish(self):
        run = self.over.run
        record = run.record(self.over.market())
        self.over.run = None
        self.over_c.place_forget()
        inner = tk.Frame(self.summary_frame, bg=T.CARD, padx=16, pady=12)
        inner.pack(fill="both")
        self.images += self.RU.fill_summary(self.view, inner, record)
        self.summary_frame.place(x=14, y=10, width=self.w - 28)

    def frame(self, t):
        c = self.c
        c.delete("dyn")
        if self.over.run is not None:
            self.over.render(self.over_c)
            c.create_rectangle(10, 240, max(150, self.over_x - 10), 326, fill="#0b1320", outline="#24364d",
                               tags="dyn")
            c.create_text(18, 250, text="CHAT", anchor="w", fill=GAME["faint"], font=("Segoe UI", 7, "bold"), tags="dyn")
            if self.said and time.monotonic() - self.said[1] < 3:
                c.create_text(18, 270, text=self.said[0], anchor="w", width=max(130, self.over_x - 36), fill="#f0d070",
                              font=("Segoe UI", 8), tags="dyn")


# ---------------------------------------------------------------- Fusion

class FusionPreview(Preview):
    TEXT = ("Search for a demon to see every fusion pair that creates it. Green indicates that you have both "
            "demons in your COMP (sample data shown).")
    LOOP = 14.0

    def build(self):
        from . import fusion as FU
        eng = FU.engine()
        target = None
        comp = {}
        if eng is not None:
            found = eng.search("Cerberus") or eng.search("Pixie")
            target = found[0] if found else None
            pairs = eng.recipes(target)["two"] if target is not None else []
            if pairs:
                a, b = pairs[0][:2]
                comp = {0: {"type": a.id, "level": a.lvl}, 1: {"type": b.id, "level": b.lvl}}
        reads = types.SimpleNamespace(comp=lambda: comp)
        client = types.SimpleNamespace(reads=reads, name="Hero", pid=None, hwnd=0, label=lambda: "Hero")
        holder = self.holder = self.panel(8, 8, W - 16, H - 16)
        self.fv = FU.FusionView(holder, lambda: client, compact=True)
        self.fv.frame.pack(fill="both", expand=True, padx=10, pady=8)
        self.target = target
        word = target.name[:6] if target is not None else ""
        self.script = [(0.1, lambda: self.fv.text.set(""))] + self.typing(self.fv.text, word, 0.6) + \
            [(2.6, self._pick), (9.0, lambda: self.fv.show_mode("mine"))]

    def reset(self):
        self.holder.place(x=8, y=8, width=self.w - 16, height=H - 16)
        self.fv.show_mode("find")
        self.fv.target = None
        self.fv.redraw()

    def _pick(self):
        if self.target is not None:
            self.fv.show_demon(self.target)
            self.fv.text.set("")
