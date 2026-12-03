"""Bazaar prices from new-moon-bazaars.link's API (its owner agreed to the app using it).

One file has every item's current listings and sales figures: GET API_URL (about 340 KB, 45 KB
gzipped). The rules its owner documented, followed here:

- a User-Agent naming the app and its version (Cloudflare refuses urllib's own), gzip asked for;
- downloaded only when it changed: its ETag sent back as If-None-Match, an unchanged file is an
  empty 304;
- one copy for every item, refreshed only while a price panel is open (wanted()): each zone is
  read from the game every 15 minutes, so the next check is 30 s after the earliest zone is due,
  plus up to 30 s at random (next_check); after errors the waits grow from 1 to 15 minutes;
- a 410 means this API version was retired: no more checks, and the panels say to update;
- how old the data is comes from each zone's "read", not from when it was downloaded (the site
  warns after 40 minutes).

The copy (and its ETag) is kept in the app's data folder, so a restart can get a quick 304.

This module reads only the website's file: it never touches the game.
"""
import gzip
import json
import logging
import os
import random
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime

from . import __version__, tls
from .storage import DATA_DIR, atomic_write

log = logging.getLogger("prices")
API_URL = "https://new-moon-bazaars.link/api/v1/latest.json"
PATH = os.path.join(DATA_DIR, "bazaar_prices.json")
ZONE_EVERY = 900            # seconds between a zone's readings
STALE_AFTER = 40 * 60       # the data is old after this long (the site's own warning)
FIRST_BACKOFF, MOST_BACKOFF = 60, 900
# The listing's fields with the stall's title and its owner's name (the guard test that keeps the
# app off the game's trading lets this module, which never touches the game, name these two)
TITLE_FIELD, BY_FIELD = "shop", "seller"


def fetch(etag=None, timeout=15):
    """(data, ETag) from the API, or (None, etag) if it hasn't changed. Other errors (a 410
    included) are raised."""
    headers = {"User-Agent": f"CLEAR-B-Overlay/{__version__}", "Accept-Encoding": "gzip"}
    if etag:
        headers["If-None-Match"] = etag
    try:
        with urllib.request.urlopen(urllib.request.Request(API_URL, headers=headers), timeout=timeout,
                                    context=tls.context()) as answer:
            body = answer.read()
            if answer.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return json.loads(body), answer.headers.get("ETag")
    except urllib.error.HTTPError as error:
        if error.code == 304:
            return None, etag
        raise


def read_time(text):
    """A zone's "read" (ISO 8601 with its offset) as a Unix time, or None."""
    try:
        return datetime.fromisoformat(text).timestamp()
    except (TypeError, ValueError):
        return None


def next_check(zones, now=None):
    """When to check next (Unix time), from the copy's `zones` (the API guide's next_check)."""
    now = time.time() if now is None else now
    due = []
    for zone in zones.values():
        at = read_time(zone.get("read"))
        if at is not None:
            at += 30
            due.append(now + ((at - now) % ZONE_EVERY or ZONE_EVERY))
    return max(min(due, default=now + ZONE_EVERY), now + 60) + random.uniform(0, 30)


def next_due(zones, now=None):
    """When the earliest zone's next reading is due (Unix time), without the added delays: for a
    countdown like the site's. None without zones."""
    now = time.time() if now is None else now
    due = []
    for zone in zones.values():
        at = read_time(zone.get("read"))
        if at is not None:
            due.append(at + ZONE_EVERY * max(1, -(-(now - at) // ZONE_EVERY)))    # (its next turn)
    return min(due) if due else None


@dataclass
class Listing:
    cost: float             # the whole stack's price
    quantity: int           # the stack's size (it can be 0)
    modified: bool
    title: str              # the stall's title ("" when it has none, or not read)
    by: str                 # whose stall it is ("" when not read)
    zone: str               # the zone's name
    stall: int
    since: float = None     # Unix time a reading first saw it (None: not known)
    at_least: bool = False  # it may have been on sale before `since`
    zone_id: int = 0
    position: tuple = None  # (x, y) of the stall in the zone (the game's own, y upward), or None

    @property
    def each(self):
        """The price per item (the stack's, for a stack of 0 or 1)."""
        return self.cost / self.quantity if self.quantity > 1 else self.cost


@dataclass
class Sales:
    count: int
    modified: int
    last7: int
    median: float = None    # these three: all time, per item, without modified items; None with
    low: float = None       # fewer than 5 of those sold
    high: float = None


@dataclass
class ItemPrices:
    sales: Sales = None
    listings: tuple = ()     # (Listing), cheapest per item first

    def cheapest(self):
        """The cheapest listing per item, unmodified ones first (a modified one isn't comparable)."""
        plain = [l for l in self.listings if not l.modified]
        return min(plain or self.listings, key=lambda l: l.each, default=None)


def item_prices(data, item):
    """ItemPrices of item number `item` in the API's `data`, or None if it has neither sales nor
    listings."""
    entry = (data.get("items") or {}).get(str(item))
    if not isinstance(entry, dict):
        return None
    zones = data.get("zones") or {}
    sales = None
    s = entry.get("sales")
    if isinstance(s, dict):
        sales = Sales(int(s.get("count") or 0), int(s.get("modified") or 0), int(s.get("last7Days") or 0),
                      s.get("median"), s.get("low"), s.get("high"))
    listings = []
    for l in entry.get("listings") or ():
        if not isinstance(l, dict):
            continue
        zone = l.get("zone")
        listings.append(Listing(
            float(l.get("cost") or 0), int(l.get("quantity") or 0), bool(l.get("modified")),
            str(l.get(TITLE_FIELD) or ""), str(l.get(BY_FIELD) or ""),
            str((zones.get(str(zone)) or {}).get("name") or f"Zone {zone}"), int(l.get("stall") or 0),
            read_time(l.get("since")), bool(l.get("atLeast")), int(zone or 0), _position(l.get("stallPosition"))))
    listings.sort(key=lambda l: (l.modified, l.each))
    return ItemPrices(sales, tuple(listings))


def _position(value):
    if isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(v, (int, float)) for v in value):
        return float(value[0]), float(value[1])
    return None


def stalls(data, zone_id):
    """{stall: (x, y)} of every stall in zone `zone_id` with a listing that says where it is: the
    zone's layout, as far as the stalls show it."""
    out = {}
    for entry in (data.get("items") or {}).values():
        for l in (entry.get("listings") or ()) if isinstance(entry, dict) else ():
            if isinstance(l, dict) and l.get("zone") == zone_id:
                at = _position(l.get("stallPosition"))
                if at is not None:
                    out[int(l.get("stall") or 0)] = at
    return out


COMPASS = ("east", "north-east", "north", "north-west", "west", "south-west", "south", "south-east")


def bearing(dx, dy):
    """The compass direction of (dx, dy) (y upward: north)."""
    import math
    return COMPASS[round(math.atan2(dy, dx) / (math.pi / 4)) % 8]


def macca(value):
    """A price, short: 950, 12.5k, 3.2M."""
    if value is None:
        return "—"
    value = float(value)
    for size, mark in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if value >= size:
            text = f"{value / size:.1f}".rstrip("0").rstrip(".")
            return text + mark
    return f"{value:,.0f}"


def ago(seconds):
    """How long ago, short: "4 min", "2 h", "3 d"."""
    seconds = max(0, int(seconds))
    if seconds < 3600:
        return f"{max(1, seconds // 60)} min"
    if seconds < 86400:
        return f"{seconds // 3600} h"
    return f"{seconds // 86400} d"


class Market:
    """The app's one copy of the prices: wanted() while a price panel shows starts a check when
    one is due (in the background)."""

    def __init__(self, path=PATH, fetch=fetch):
        self.path, self._fetch = path, fetch
        self.data, self.etag = None, None
        self.next_at = 0.0          # Unix time of the next check
        self.backoff = FIRST_BACKOFF
        self.checking = False
        self.retired = False        # a 410: this API version is gone
        self.error = None           # the last check's error, for the panels
        # every stall ever seen with a listing, {zone (str): {stall (str): [x, y]}}: the API only
        # says where stalls with something on sale are, so the maps fill in as the prices update
        self.seen = {}
        self.lock = threading.Lock()
        self._load()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                kept = json.load(f)
            if isinstance(kept, dict) and isinstance(kept.get("data"), dict):
                self.data, self.etag = kept["data"], kept.get("etag")
            if isinstance(kept, dict) and isinstance(kept.get("stalls"), dict):
                self.seen = {str(z): {str(s): list(p) for s, p in v.items()
                                      if isinstance(p, list) and len(p) == 2}
                             for z, v in kept["stalls"].items() if isinstance(v, dict)}
        except (OSError, ValueError):
            pass
        if self.data is not None:
            self._remember(self.data)

    def _remember(self, data):
        # (a new dict, swapped in whole: the panels read self.seen while a check runs beside them)
        seen = {zone: dict(known) for zone, known in self.seen.items()}
        for zone in (data.get("zones") or {}):
            if str(zone).isdigit():
                known = seen.setdefault(str(zone), {})
                for stall, (x, y) in stalls(data, int(zone)).items():
                    known[str(stall)] = [x, y]
        self.seen = seen

    def _save(self):
        try:
            atomic_write(self.path, json.dumps({"etag": self.etag, "data": self.data, "stalls": self.seen},
                                               ensure_ascii=False))
        except Exception as e:
            log.debug("bazaar prices not saved: %s", e)

    def wanted(self):
        """A price panel shows: check now if a check is due (or there's no copy yet)."""
        with self.lock:
            # (at start next_at is 0: a kept copy is checked at once, which its ETag makes a quick 304)
            if self.retired or self.checking or time.time() < self.next_at:
                return
            self.checking = True
        threading.Thread(target=self._check, daemon=True, name="bazaar prices").start()

    def _check(self):
        try:
            data, etag = self._fetch(self.etag)
            with self.lock:
                if data is not None:
                    self.data, self.etag = data, etag
                    self._remember(data)
                self.error, self.backoff = None, FIRST_BACKOFF
                self.next_at = next_check(self.zones())
            if data is not None:
                self._save()
                log.info("bazaar prices: %s items", len(data.get("items") or {}))
        except urllib.error.HTTPError as e:
            with self.lock:
                if e.code == 410:
                    self.retired = True
                    log.warning("bazaar prices: the site's API v1 was retired (410): update CLEAR-B Overlay")
                else:
                    self._failed(f"the site answered {e.code}")
        except Exception as e:
            with self.lock:
                self._failed(tls.explained(e))
        finally:
            self.checking = False

    def _failed(self, why):
        self.error = why
        self.next_at = time.time() + self.backoff
        log.info("bazaar prices can't be fetched (%s): again in %s s", why, self.backoff)
        self.backoff = min(self.backoff * 2, MOST_BACKOFF)

    def zones(self):
        return (self.data or {}).get("zones") or {}

    def item(self, item):
        """ItemPrices of `item`, or None (no copy yet, or nothing known of it)."""
        return item_prices(self.data, item) if self.data is not None else None

    def stalls(self, zone_id):
        """{stall: (x, y)} of the stalls in zone `zone_id` with something on sale now."""
        return stalls(self.data, zone_id) if self.data is not None else {}

    def known_stalls(self, zone_id):
        """{stall: (x, y)} of every stall in zone `zone_id` seen with a listing, now or before."""
        return {int(s): (float(p[0]), float(p[1])) for s, p in self.seen.get(str(zone_id), {}).items()}

    def ready(self):
        return self.data is not None

    def oldest(self, now=None):
        """Seconds since the zone read longest ago was read, or None."""
        now = time.time() if now is None else now
        reads = [read_time(z.get("read")) for z in self.zones().values()]
        reads = [r for r in reads if r is not None]
        return now - min(reads) if reads else None

    def status(self, now=None):
        """One line on the data: how old it is, when the next update is due, or why there's none."""
        now = time.time() if now is None else now
        if self.retired:
            return "The site's price data has moved on: update CLEAR-B Overlay to see prices again.", True
        if self.data is None:
            return ("Can't get the prices: " + self.error, True) if self.error else ("Getting the prices…", False)
        old = self.oldest(now)
        due = next_due(self.zones(), now)
        text = f"Prices read {ago(old)} ago" if old is not None else "Prices"
        if due is not None:
            left = due - now
            text += f" · next update in {int(left // 60)}:{int(left % 60):02d}" if left > 0 else " · update pending"
        stale = old is not None and old > STALE_AFTER
        if stale:
            text += " (old: the site may not be reading the game)"
        return text, stale
