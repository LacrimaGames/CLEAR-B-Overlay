"""Wishlist (Tools, Bazaar Checker): items you're looking for, each with an optional highest price
("At most"). When one goes on sale at that price or less, a popup over the game says where, with
the stall's map (the Bazaar Checker's own).

Added in the app's Wishlist card (a search box) or from an item's prices in a price panel
(Add to wishlist). The listings come from the Bazaar Checker's copy of new-moon-bazaars.link's
prices (prices.py): while a character is in game and the wishlist has items, the copy is checked
in the background, the lighter way (Market.watched: once per round of the site's zone readings,
without the sales files). Each listing is told about once (its key kept in the settings); one
already on sale when its item is added, or its price raised, is shown in the card, not told.

It only reads the website's data: it never touches the game.
"""
import logging
import re
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

from . import popups, prices as PR, theme as T
from .bazaar import PriceCheck, link, search
from .buffs import sounds
from .gear import _known_names
from .winutil import at_game_top, stay_on_top

log = logging.getLogger("wishlist")

LIST = "wishlist"            # settings: [{"item": int, "name": str, "at_most": int or None}]
SEEN = "wishlist_seen"       # ... the listings told about already (listing_key)
POPUP = "wishlist_popup"     # ... a popup over the game for a new one
SOUND = "wishlist_sound"     # ... and a sound with it
GREEN = T.GREEN
MOST_SHOWN = 5               # items in one popup (the rest: "and N more")
TITLE_MOST = 26              # a stall's title shown up to this many characters
FOUND = 6                    # search results under the card's box
TYPING_PAUSE_MS = 250
MAP_EVERY = 1.0              # seconds between redraws of the popup's map (you on it, live)


def parse_price(text):
    """A price typed in: "800000", "800,000", "800k", "1.5m", "1,5m" -> int; "" -> None (any
    price); "800.000" too. ValueError for anything else (and for a price under 1 Macca, or a fraction of one)."""
    t = str(text).strip().lower().replace(" ", "").replace("_", "")
    if not t:
        return None
    t = re.sub(r",(?=\d{3}(?:\D|$))", "", t)       # thousands: 800,000
    if not t.endswith(("k", "m")):
        t = re.sub(r"\.(?=\d{3}(?:\.|$))", "", t)    # ... or 800.000 (as Spanish and Portuguese write it)
    t = t.replace(",", ".")                            # a decimal comma: 1,5m
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([km]?)", t)
    if not m or ("." in m.group(1) and not m.group(2)):
        raise ValueError(text)
    value = float(m.group(1)) * {"": 1, "k": 1_000, "m": 1_000_000}[m.group(2)]
    if value < 1:
        raise ValueError(text)
    return int(round(value))


def listing_key(item, l):
    """What tells one listing from another (kept, so it is told about once)."""
    return f"{item}|{l.zone_id}|{l.stall}|{int(l.cost)}|{l.quantity}|{int(l.since or 0)}"


def grouped(found):
    """[(entry, [Listing], cheapest first)] of `found` [(entry, Listing)], item by item, the best
    deal first (the cheapest against its "at most", or against itself without one)."""
    groups = {}
    for entry, l in found:
        groups.setdefault(entry.get("item"), (entry, []))[1].append(l)
    out = [(e, sorted(ls, key=lambda l: l.each)) for e, ls in groups.values()]
    return sorted(out, key=lambda g: g[1][0].each / max(1, g[0].get("at_most") or g[1][0].each))


def short(text, most=TITLE_MOST):
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def matches(entry, ip):
    """`entry`'s listings in `ip` at its price or less (every one, without a price)."""
    if ip is None:
        return []
    limit = entry.get("at_most")
    return [l for l in ip.listings if limit is None or l.each <= limit]


class Wishlist:
    def __init__(self, app):
        self.app = app
        self.data_seen = None            # the copy of the prices last looked through
        self.alert = None                # the popup, while it shows
        self.cards = []                  # what shows the list (the app's Wishlist card): .refresh()

    # ------------------------------------------------------------ the list

    @property
    def entries(self):
        return self.app.settings.setdefault(LIST, [])

    def entry(self, item):
        return next((e for e in self.entries if e.get("item") == item), None)

    def add(self, item, name, at_most=None):
        if self.entry(item) is None:
            self.entries.append({"item": int(item), "name": str(name), "at_most": at_most})
            log.info("wishlist: %s (%s) added, at most %s", name, item, at_most)
            self._baseline(item)
            self._saved()

    def remove(self, item):
        entry = self.entry(item)
        if entry is not None:
            self.entries.remove(entry)
            log.info("wishlist: %s (%s) removed", entry.get("name"), item)
            self._saved()

    def set_limit(self, item, at_most):
        entry = self.entry(item)
        if entry is not None and entry.get("at_most") != at_most:
            entry["at_most"] = at_most
            self._baseline(item)
            self._saved()

    def _market(self):
        return PR.shared(self.app)

    def _baseline(self, item):
        """The item's listings on sale now at its price: shown in the card, not told about (it
        is "fresh" until there is a copy of the prices to take them from)."""
        entry = self.entry(item)
        market = getattr(self.app, "market", None)
        if market is None or not market.ready():
            entry["fresh"] = True
            return
        entry.pop("fresh", None)
        seen = set(self.app.settings.get(SEEN) or ())
        seen.update(listing_key(item, l) for l in matches(entry, market.item(item)))
        self.app.settings[SEEN] = sorted(seen)

    def _saved(self):
        self.app.save_settings()
        self.changed()

    def changed(self):
        for card in list(self.cards):
            try:
                card.refresh()
            except Exception:
                log.exception("the wishlist card failed")

    # ------------------------------------------------------------ looking for new listings

    def in_game(self):
        """A logged-in character with a slot (its client), or None."""
        app = self.app
        for client in list(getattr(app, "clients", {}).values()):
            if client.name and app.allowed(client.name):
                return client
        return None

    def tick(self):
        """Once a second (the app's loop): while a character is in game and the list has items,
        the prices checked when a round of readings is due; new listings told about."""
        if self.alert is not None:
            self.alert.tick()
        if not self.entries:
            return
        settings = self.app.settings
        if not settings.get(POPUP, True) and not settings.get(SOUND, True):
            return                        # (nothing would tell you: the site isn't asked for it)
        client = self.in_game()
        if client is None:
            return
        market = self._market()
        market.watched()
        data = market.data
        if data is None or data is self.data_seen or not market.round_at:
            return                        # (round_at: not before a check this run, not the copy kept on disk)
        self.data_seen = data
        found = self.new_listings(market)
        self.changed()
        if found:
            log.info("wishlist: %s new listing(s): %s", len(found),
                     ", ".join(f"{e['name']} {l.each:,.0f}" for e, l in found[:MOST_SHOWN]))
            self.tell(found, client)

    def new_listings(self, market):
        """[(entry, Listing)] on sale at their price that weren't told about (now they are). The
        kept keys are only those still on sale, so the list stays small."""
        seen = set(self.app.settings.get(SEEN) or ())
        now_on, found = set(), []
        for entry in self.entries:
            item = entry.get("item")
            ip = market.item(item)
            fresh = entry.pop("fresh", False)
            for l in matches(entry, ip):
                key = listing_key(item, l)
                now_on.add(key)
                if key not in seen and not fresh:
                    found.append((entry, l))
        if found or now_on != seen:
            self.app.settings[SEEN] = sorted(now_on)
            self.app.save_settings()
        found.sort(key=lambda p: p[1].each / max(1, p[0].get("at_most") or p[1].each))   # best deals first
        return found

    def tell(self, found, client):
        settings = self.app.settings
        if settings.get(SOUND, True):
            sounds.play("wish")
        hidden = getattr(self.app, "overlays_hidden", lambda: False)()
        if settings.get(POPUP, True) and not hidden:
            shown = self.alert.found if self.alert is not None else []
            keys = {listing_key(e["item"], l) for e, l in found}
            found = found + [(e, l) for e, l in shown if listing_key(e["item"], l) not in keys]
            self.close()
            try:
                self.alert = Alert(self, found, client)
            except Exception:
                log.exception("the wishlist popup failed")
                self.alert = None

    def close(self):
        alert, self.alert = self.alert, None
        if alert is not None:
            alert.destroy()

    # ------------------------------------------------------------ in a price panel

    def panel_row(self, panel, parent, item, name):
        """Add to wishlist (or: on it, with its price) under an item's name in a price panel."""
        row = tk.Frame(parent, bg=T.CARD)
        row.pack(fill="x", pady=(0, 6))
        self._fill_row(panel, row, item, name)
        return row

    def _fill_row(self, panel, row, item, name):
        for w in row.winfo_children():
            w.destroy()
        entry = self.entry(item)
        again = lambda: self._fill_row(panel, row, item, name)
        if entry is None:
            ttk.Button(row, text="☆  Add to Wishlist", style="Small.TButton",
                       command=lambda: (self.add(item, name), row.after_idle(again))).pack(side="left")
            T.label(row, "Shows a popup when it is listed", fg=T.FAINT, font=T.FONT_SMALL).pack(
                side="left", padx=(8, 0))
            return
        ttk.Button(row, text="★  On Your Wishlist", style="Accent.TButton",
                   command=lambda: (self.remove(item), row.after_idle(again))).pack(side="left")
        T.label(row, "at most", fg=T.MUTED, font=T.FONT_SMALL).pack(side="left", padx=(10, 4))
        field = self._price_field(row, item)
        field.pack(side="left")
        take = getattr(panel, "_take_focus", None)
        if take is not None:                   # (an overlay: the keyboard is the game's until clicked)
            field.bind("<Button-1>", lambda e: take(field))
            give = getattr(panel, "_give_back", None)
            if give is not None:
                field.bind("<Escape>", lambda e: give(field))

    def _price_field(self, parent, item, width=11):
        """The item's "at most" box: saved on Enter or when it loses the keyboard (empty: any
        price); a wrong one goes back to what it was."""
        entry = self.entry(item)
        field = ttk.Entry(parent, width=width, justify="right")
        field.insert(0, f"{entry['at_most']:,}" if entry and entry.get("at_most") else "")

        def save(_=None):
            e = self.entry(item)
            if e is None:
                return
            try:
                value = parse_price(field.get())
            except ValueError:
                value = e.get("at_most")
                T.show_wrong(field)                     # (not taken: it went back)
            field.delete(0, "end")
            field.insert(0, f"{value:,}" if value else "")
            self.set_limit(item, value)
        field.bind("<Return>", save)
        field.bind("<FocusOut>", save)
        field.save = save
        return field


# ---------------------------------------------------------------- the popup

class Alert:
    """Over the game: the new listings, best deals first; each one's stall on the map (the price
    check's own, borrowed) and on the website."""

    _show_map = PriceCheck._show_map
    _zone_map = PriceCheck._zone_map
    _draw_map = PriceCheck._draw_map
    _me = PriceCheck._me

    def __init__(self, wishlist, found, client):
        self.wishlist, self.found, self.client = wishlist, list(found), client
        app = wishlist.app
        self.app, self.market = app, wishlist._market()
        self.map_of, self.geometry, self.map_at = None, None, 0.0
        win = self.win = tk.Toplevel(app.root)
        win.title("CLEAR-B Overlay: wishlist")
        win.configure(bg=T.CARD)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        T.dark_title_bar(win)
        tk.Frame(win, bg=GREEN, height=4).pack(fill="x")
        inner = tk.Frame(win, bg=T.CARD, padx=16, pady=12)
        inner.pack(fill="both")
        head = tk.Frame(inner, bg=T.CARD)
        head.pack(fill="x")
        T.label(head, "Wishlist item on sale", fg=GREEN, font=T.FONT_TITLE).pack(side="left")
        who = client.label() if client is not None and hasattr(client, "label") else ""
        if who:
            T.label(head, who, fg=T.MUTED).pack(side="right", padx=(16, 0))
        groups = grouped(self.found)
        one = len(self.found) == 1
        for entry, listings in groups[:MOST_SHOWN]:
            self._listing(inner, entry, listings, links=not one)
        if len(groups) > MOST_SHOWN:
            more = len(groups) - MOST_SHOWN
            T.label(inner, (f"... and {more} more items: Tools, Bazaar Checker, Wishlist." if more != 1 else
                            f"... and {more} more item: Tools, Bazaar Checker, Wishlist."),
                    fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w", pady=(8, 0))
        T.label(inner, ("The site refreshes each zone about every 15 minutes, so a listing may already have sold "
                        "by the time you view it."),
                fg=T.FAINT, font=T.FONT_SMALL).pack(anchor="w", pady=(8, 0))
        self.details = tk.Frame(inner, bg=T.CARD)       # the map, when asked for
        foot = self.foot = tk.Frame(inner, bg=T.CARD)
        foot.pack(fill="x", pady=(14, 0))
        self.map_button = None
        if one:
            entry, l = self.found[0]
            if l.position is not None:
                self.map_button = ttk.Button(foot, text="Show Stall on Map", style="Accent.TButton",
                                             command=lambda: self._toggle_map(l))
                self.map_button.pack(side="left")
            ttk.Button(foot, text="Open on Website ↗", style="Small.TButton",
                       command=lambda: self._website(entry)).pack(side="left", padx=(8, 0))
        ttk.Button(foot, text="OK", style="Accent.TButton" if not one else "Small.TButton",
                   command=self.wishlist.close).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", self.wishlist.close)
        win.bind("<Escape>", lambda e: self.wishlist.close())
        self._place()
        popups.dress(win, app)
        stay_on_top(win, focus=False)    # (the game keeps the keyboard: mid-fight)

    def _listing(self, parent, entry, listings, links):
        """An item's new listings: the cheapest one (where, its map), and how many more."""
        l = listings[0]
        box = tk.Frame(parent, bg=T.CARD)
        box.pack(fill="x", pady=(10, 0))
        top = tk.Frame(box, bg=T.CARD)
        top.pack(fill="x")
        T.label(top, entry.get("name") or str(entry.get("item")), font=T.FONT_HEAD).pack(side="left")
        T.label(top, f"{l.each:,.0f}", fg=GREEN, font=T.FONT_HEAD).pack(side="right")
        parts = []
        if entry.get("at_most"):
            parts.append(f"Your limit {entry['at_most']:,}")
        ip = self.market.item(entry.get("item"))
        usual = ip.usual() if ip is not None else None
        if usual and usual[0]:
            parts.append(f"usual {usual[0]:,.0f}")
        if l.quantity > 1:
            parts.append(f"a stack of {l.quantity:,} ({l.cost:,.0f})")
        if l.modified:
            parts.append("modified")
        if parts:
            T.label(box, " · ".join(parts), fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        where = tk.Frame(box, bg=T.CARD)
        where.pack(fill="x", pady=(2, 0))
        T.label(where, l.zone + (f" · stall {l.stall}" if l.stall else ""), font=T.FONT_BOLD).pack(side="left")
        if l.title:
            T.label(where, short(l.title), fg=T.MUTED, font=T.FONT_SMALL).pack(side="left", padx=(8, 0))
        if links:
            site = T.label(where, "Website ↗", fg=T.ACCENT_HI, font=T.FONT_SMALL, cursor="hand2")
            site.pack(side="right", padx=(8, 0))
            site.bind("<Button-1>", lambda e: self._website(entry))
            if l.position is not None:
                pin = T.label(where, "Map", fg=T.ACCENT_HI, font=T.FONT_SMALL, cursor="hand2")
                pin.pack(side="right")
                pin.bind("<Button-1>", lambda e: self._toggle_map(l))
        if len(listings) > 1:
            rest = listings[1:]
            low, high = rest[0].each, rest[-1].each
            span = f"{low:,.0f}" if low == high else f"{low:,.0f} to {high:,.0f}"
            T.label(box, (f"and {len(rest)} more new listings: {span}" if len(rest) != 1 else
                          f"and {len(rest)} more new listing: {span}"),
                    fg=T.MUTED, font=T.FONT_SMALL).pack(anchor="w", pady=(2, 0))

    def _website(self, entry):
        url = link(entry.get("item"), entry.get("name") or "")
        try:
            webbrowser.open(url)
        except Exception as e:
            log.warning("can't open the browser for %s: %s", url, e)

    def _toggle_map(self, listing):
        if self.map_of is listing:
            self._leave_map()
            return
        self.details.pack(fill="x", pady=(12, 0), before=self.foot)
        self._show_map(listing)
        kids = self.details.winfo_children()
        if kids:
            kids[0].destroy()                  # (the panel's "← Back": the button closes it here)
        if self.map_button is not None:
            self.map_button.configure(text="Hide Map")
        self.map_at = time.monotonic()

    def _leave_map(self):
        self.map_of = None
        for w in self.details.winfo_children():
            w.destroy()
        self.details.pack_forget()
        if self.map_button is not None:
            self.map_button.configure(text="Show Stall on Map")

    def _place(self):
        win = self.win
        at_game_top(win, self.client)

    def tick(self):
        """You on the open map, live."""
        if self.map_of is not None and time.monotonic() - self.map_at >= MAP_EVERY:
            self.map_at = time.monotonic()
            try:
                self._draw_map()
            except Exception:
                log.debug("the wishlist map failed", exc_info=True)

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


# ---------------------------------------------------------------- the app's card

class WishlistCard:
    """Tools, Bazaar Checker, on the right: the search box, the list, the two switches."""

    def __init__(self, app, parent):
        self.app, self.wishlist = app, app.wishlist
        body = app._section(parent, "Wishlist",
                            "Track wanted items and get an in-game notification when one is listed at or below "
                            "your target price. Listings are checked whenever new price data arrives (about "
                            "every 15 minutes) while a character is logged in. This feature only reads game and "
                            "bazaar data.")
        body.columnconfigure(0, weight=1)
        self.body = body
        add = tk.Frame(body, bg=T.CARD)
        add.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        T.label(add, "ADD AN ITEM", fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w")
        self.text = tk.StringVar()
        self.field = tk.Entry(add, textvariable=self.text, bg=T.CARD_HI, fg=T.TEXT, insertbackground=T.TEXT,
                              relief="flat", font=T.FONT, highlightthickness=1, highlightbackground=T.BORDER,
                              highlightcolor=T.ACCENT)
        self.field.pack(fill="x", pady=(4, 0), ipady=3)
        self.field.bind("<Return>", lambda e: self._add_first())
        self.field.bind("<Escape>", lambda e: self.text.set(""))
        self.typing = None
        self.text.trace_add("write", lambda *_: self._typed())
        self.found_box = tk.Frame(add, bg=T.CARD_HI, highlightthickness=1, highlightbackground=T.BORDER)
        self.found = []
        self.rows_frame = tk.Frame(body, bg=T.CARD)
        self.rows_frame.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(14, 0))
        self.rows_frame.columnconfigure(0, weight=1)
        self.rows, self.row_items = {}, None
        T.paragraph(body, "Leave “At Most” blank to be notified about every listing, regardless of price (values "
                          "such as 800k or 1.5m are also supported). You receive one notification per listing; "
                          "another notification appears only when a new listing is posted.").grid(
            row=4, column=0, columnspan=4, sticky="ew", pady=(10, 0))
        opts = tk.Frame(body, bg=T.CARD)
        opts.grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        for key, text in ((POPUP, "Show an in-game popup when an item is listed"),
                          (SOUND, "Play a sound with the popup")):
            var = tk.BooleanVar(value=app.settings.get(key, True))
            setattr(self, f"v_{key}", var)
            ttk.Checkbutton(opts, text=text, style="Card.TCheckbutton", variable=var,
                            command=lambda k=key, v=var: self._toggle(k, v)).pack(anchor="w", pady=(0, 2))
        self.status = T.label(body, "", fg=T.MUTED, font=T.FONT_SMALL, anchor="w", justify="left")
        self.status.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        self.wishlist.cards.append(self)
        self.refresh()

    def _toggle(self, key, var):
        self.app.settings[key] = bool(var.get())
        self.app.save_settings()

    # ------------------------------------------------------------ the search

    def _keep(self):
        client = self.wishlist.in_game()
        panel = getattr(client, "prices", None) if client is not None else None
        return getattr(panel, "keep", None) or (lambda item: True)

    def _typed(self):
        if self.typing is not None:
            self.body.after_cancel(self.typing)
        self.typing = self.body.after(TYPING_PAUSE_MS, self._show_found)

    def _show_found(self):
        self.typing = None
        for w in self.found_box.winfo_children():
            w.destroy()
        text = self.text.get()
        self.found = search(_known_names(), text, FOUND, self._keep()) if text.strip() else []
        if not text.strip():
            self.found_box.pack_forget()
            return
        self.found_box.pack(fill="x")
        if not self.found:
            T.label(self.found_box, "No matching item can be listed in a bazaar.", bg=T.CARD_HI, fg=T.MUTED,
                    font=T.FONT_SMALL).pack(anchor="w", padx=8, pady=4)
            return
        market = getattr(self.app, "market", None)
        for i, (item, name) in enumerate(self.found):
            bg = T.ACCENT_SOFT if i == 0 else T.CARD_HI
            row = tk.Frame(self.found_box, bg=bg, cursor="hand2")
            row.pack(fill="x")
            T.label(row, name, bg=bg).pack(side="left", padx=8, pady=3)
            on = self.wishlist.entry(item) is not None
            add = T.label(row, "on your list" if on else "+ Add", bg=bg, fg=T.MUTED if on else T.ACCENT_HI,
                          font=T.FONT_SMALL if on else T.FONT_BOLD)
            add.pack(side="right", padx=8)
            ip = market.item(item) if market is not None and market.ready() else None
            usual = ip.usual() if ip is not None else None
            if usual and usual[0]:
                T.label(row, f"usual {PR.macca(usual[0])}", bg=bg, fg=T.MUTED, font=T.FONT_SMALL).pack(side="right")
            if not on:
                for w in (row, *row.winfo_children()):
                    w.bind("<Button-1>", lambda e, it=item, nm=name: self._add(it, nm))

    def _add_first(self):
        if self.typing is not None:
            self.body.after_cancel(self.typing)
            self._show_found()
        for item, name in self.found:
            if self.wishlist.entry(item) is None:
                self._add(item, name)
                break
        return "break"

    def _add(self, item, name):
        self.wishlist.add(item, name)
        self.text.set("")
        if self.typing is not None:
            self.body.after_cancel(self.typing)
        self._show_found()

    # ------------------------------------------------------------ the list

    def refresh(self):
        entries = self.wishlist.entries
        items = [e.get("item") for e in entries]
        if items != self.row_items:            # (rebuilt only when the list changes: a box being typed in stays)
            self.row_items = items
            for w in self.rows_frame.winfo_children():
                w.destroy()
            self.rows = {}
            if not entries:
                T.label(self.rows_frame, "Your wishlist is empty. Add an item above.",
                        fg=T.MUTED).grid(row=0, column=0, sticky="w")
            else:
                for c, h in enumerate(("ON YOUR LIST", "AT MOST", "USUAL", "ON SALE NOW", "")):
                    T.label(self.rows_frame, h, fg=T.FAINT, font=T.FONT_LABEL).grid(
                        row=0, column=c, sticky="w", padx=(0 if c == 0 else 10, 0))
            for r, entry in enumerate(entries, start=1):
                item = entry.get("item")
                T.label(self.rows_frame, entry.get("name") or str(item), font=T.FONT_BOLD).grid(
                    row=r, column=0, sticky="w", pady=4)
                field = self.wishlist._price_field(self.rows_frame, item)
                field.grid(row=r, column=1, sticky="w", padx=(10, 0))
                usual = T.label(self.rows_frame, "", fg=T.MUTED)
                usual.grid(row=r, column=2, sticky="w", padx=(10, 0))
                now = T.label(self.rows_frame, "", fg=T.MUTED, font=T.FONT_SMALL)
                now.grid(row=r, column=3, sticky="w", padx=(10, 0))
                bin_ = T.label(self.rows_frame, "✕", fg=T.FAINT, font=("Segoe UI Symbol", 10), cursor="hand2")
                bin_.grid(row=r, column=4, sticky="e", padx=(10, 0))
                bin_.bind("<Button-1>", lambda e, it=item: self.wishlist.remove(it))
                bin_.bind("<Enter>", lambda e, b=bin_: b.configure(fg=T.RED))
                bin_.bind("<Leave>", lambda e, b=bin_: b.configure(fg=T.FAINT))
                self.rows[item] = (usual, now)
        market = getattr(self.app, "market", None)
        ready = market is not None and market.ready()
        for entry in entries:
            usual_label, now_label = self.rows[entry.get("item")]
            ip = market.item(entry.get("item")) if ready else None
            usual = ip.usual() if ip is not None else None
            usual_label.configure(text=PR.macca(usual[0]) if usual and usual[0] else "—")
            if not ready:
                text, fg = "no prices yet", T.MUTED
            else:
                found = matches(entry, ip)
                cheapest = ip.cheapest() if ip is not None else None
                if found:
                    text, fg = f"● {len(found)} from {PR.macca(min(l.each for l in found))}", GREEN
                elif cheapest is not None:
                    text, fg = f"none at your price · cheapest {PR.macca(cheapest.each)}", T.MUTED
                else:
                    text, fg = "no listings", T.MUTED
            now_label.configure(text=text, fg=fg)
        self.status.configure(text=self._status(market, entries))

    def _status(self, market, entries):
        if not entries:
            return ""
        if market is not None and market.error:
            return f"Could not load prices: {market.error}."
        if market is not None and market.retired:
            return ("The bazaar site has changed its price data. Update CLEAR-B Overlay to continue using price "
                    "checks.")
        settings = self.wishlist.app.settings
        if not settings.get(POPUP, True) and not settings.get(SOUND, True):
            return "Not checking: the popup and the sound below are both off."
        if self.wishlist.in_game() is None:
            return "Not checking. Log in with a character to start."
        return "Checking for new listings while a character is logged in."
