"""Bazaar prices from new-moon-bazaars.link's API (its owner agreed to the app using it).

One file has every item's current listings and sales figures: GET API_URL (about 340 KB, 45 KB
gzipped). The rules its owner documented, followed here:

- a User-Agent naming the app and its version (Cloudflare refuses urllib's own), gzip asked for;
- downloaded only when it changed: its ETag sent back as If-None-Match, an unchanged file is an
  empty 304;
- one copy for every item, refreshed while a price panel is open (wanted()): each zone is
  read from the game every 15 minutes, so the next check is 30 s after the earliest zone is due,
  plus up to 30 s at random (next_check); after errors the waits grow from 1 to 15 minutes;
- the wishlist's checks in the background (watched(): only while a character is in game and the
  wishlist has items) are lighter: once per round of the zones' readings, 30 s after the last
  zone of the round is due (next_round), and without the sales files;
- a 410 means this API version was retired: no more checks, and the panels say to update;
- how old the data is comes from each zone's "read", not from when it was downloaded (the site
  warns after 40 minutes).

The copy (and its ETag) is kept in the app's data folder, so a restart can get a quick 304.

The API's sales figures have a median only from 5 sales. For fewer, the site's own files of each
zone's sales in the last 7 days (SALES_URL, the files its pages show "recent sales" from, about
440 KB for all three zones) are read too, right after a check of the API: only those of the zones
read again since their file was last had (the zones are read at different times, so usually one
per check), the same way (its ETag sent back: an unchanged file is an empty 304).
Only the unmodified sales count (as the API's median), each one's price per item: from 2 of
them an item gets a 7-day median (ItemPrices.recent_median). They're kept in their own file
beside the copy (bazaar_sales.json), item by item.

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
SALES_URL = "https://new-moon-bazaars.link/data/sales-{zone}.json"    # a zone's sales, the last 7 days
PATH = os.path.join(DATA_DIR, "bazaar_prices.json")
SALES_FILE = "bazaar_sales.json"     # (beside PATH)
RECENT = 7 * 86400                   # the sales files' span; older kept sales don't count
RECENT_MEDIAN_FROM = 2               # unmodified sales in that span for a 7-day median
SALES_SETTLE = 120                   # seconds after a zone's reading its sales file counts as written
NO_EFFECT = (0, 0xFFFFFFFF)          # a sale's basicEffect / specialEffect when it has none
ZONE_EVERY = 900            # seconds between a zone's readings
STALE_AFTER = 40 * 60       # the data is old after this long (the site's own warning)
FIRST_BACKOFF, MOST_BACKOFF = 60, 900
# The listing's fields with the stall's title and its owner's name (the guard test that keeps the
# app off the game's trading lets this module, which never touches the game, name these two)
TITLE_FIELD, BY_FIELD = "shop", "seller"


def fetch(etag=None, timeout=15):
    """(data, ETag) from the API, or (None, etag) if it hasn't changed. Other errors (a 410
    included) are raised."""
    return _get(API_URL, etag, timeout)


def fetch_sales(zone, etag=None, timeout=15):
    """(data, ETag) of zone `zone`'s sales in the last 7 days, or (None, etag) if unchanged."""
    return _get(SALES_URL.format(zone=int(zone)), etag, timeout)


def _get(url, etag, timeout):
    headers = {"User-Agent": f"CLEAR-B-Overlay/{__version__}", "Accept-Encoding": "gzip"}
    if etag:
        headers["If-None-Match"] = etag
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout,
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


def next_round(zones, now=None):
    """When the wishlist checks next (Unix time): 30 s after every zone has been read again (the
    last of their next readings), plus up to 30 s at random; at least a minute away."""
    now = time.time() if now is None else now
    due = []
    for zone in zones.values():
        at = read_time(zone.get("read"))
        if at is not None:
            due.append(at + ZONE_EVERY * max(1, -(-(now - at) // ZONE_EVERY)))    # (its next turn)
    return max(max(due, default=now + ZONE_EVERY) + 30, now + 60) + random.uniform(0, 30)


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


def usable(data):
    """Whether the site's prices have the shape read here: {"items": {...}, "zones": {zone: {...}}}.
    Any other is never kept (nor its ETag, so it is fetched whole again next time)."""
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        return False
    zones = data.get("zones")
    return zones is None or (isinstance(zones, dict) and all(isinstance(z, dict) for z in zones.values()))


def median(values):
    values = sorted(values)
    if not values:
        return None
    half = len(values) // 2
    return float(values[half]) if len(values) % 2 else (values[half - 1] + values[half]) / 2


def plain_sale(sale):
    """Whether a sale (a sales file's) is of an unmodified item: no mod slots, tarot, soul, fusion
    bonus or effect on it."""
    try:
        return not (any(sale.get("modSlots") or ()) or sale.get("tarot") or sale.get("soul")
                    or any(sale.get("fuseBonuses") or ()) or sale.get("rentalExpiration")
                    or sale.get("basicEffect", 0xFFFFFFFF) not in NO_EFFECT
                    or sale.get("specialEffect", 0xFFFFFFFF) not in NO_EFFECT)
    except TypeError:
        return False


def sale_prices(data):
    """{item (str): [[price per item, Unix time sold by], ...]} of the unmodified sales in a zone's
    sales file."""
    out = {}
    for s in (data.get("sales") or ()) if isinstance(data, dict) else ():
        if not isinstance(s, dict) or not plain_sale(s):
            continue
        try:
            item, cost = int(s["type"]), float(s["cost"])
        except (KeyError, TypeError, ValueError):
            continue
        at = read_time(s.get("before")) or read_time(s.get("after"))
        if at is None:
            continue
        stack = int(s.get("stackSize") or 0)
        out.setdefault(str(item), []).append([cost / stack if stack > 1 else cost, at])
    return out


@dataclass
class ItemPrices:
    sales: Sales = None
    listings: tuple = ()     # (Listing), cheapest per item first
    recent: tuple = ()       # prices per item of its unmodified sales in the last 7 days

    def recent_median(self):
        """The median of its sales in the last 7 days, from RECENT_MEDIAN_FROM of them, or None."""
        return median(self.recent) if len(self.recent) >= RECENT_MEDIAN_FROM else None

    def usual(self):
        """(price, "median" or "7-day median") of its usual price, or (None, None)."""
        if self.sales is not None and self.sales.median:
            return float(self.sales.median), "median"
        recent = self.recent_median()
        return (recent, "7-day median") if recent else (None, None)

    def cheapest(self):
        return cheapest_of(self.listings)


def cheapest_of(listings):
    """The cheapest listing per item, unmodified ones first (a modified one isn't comparable)."""
    plain = [l for l in listings if not l.modified]
    return min(plain or listings, key=lambda l: l.each, default=None)


def shared(app):
    """The app's one copy of the prices (app.market), made the first time one is needed: every
    panel, the prices on hover, the Wishlist and the Run Log share it and its schedule (the site
    owner's rule: the same file never fetched twice)."""
    if getattr(app, "market", None) is None:
        app.market = Market()
    return app.market


def item_prices(data, item, recent=()):
    """ItemPrices of item number `item` in the API's `data` (with `recent`: its prices of the last
    7 days' sales), or None if nothing is known of it."""
    entry = (data.get("items") or {}).get(str(item))
    if not isinstance(entry, dict):
        return ItemPrices(None, (), tuple(recent)) if recent else None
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
    return ItemPrices(sales, tuple(listings), tuple(recent))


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

    def __init__(self, path=PATH, fetch=fetch, fetch_sales=None):
        self.path, self._fetch = path, fetch
        # (the sales files: the real ones with the real API; none with a stand-in fetch, unless given)
        self._fetch_sales = fetch_sales if fetch_sales is not None else (
            globals()["fetch_sales"] if fetch is globals()["fetch"] else None)
        self.sales_path = os.path.join(os.path.dirname(path), SALES_FILE)
        self.sold, self.sold_etags = {}, {}       # zone (str) -> {item: [[each, at]]}, its file's ETag
        self.sold_reads = {}                      # zone (str) -> the zone's "read" its sales file is up to
        self.sold_index = {}                      # item (str) -> [[each, at]] of every zone
        self.data, self.etag = None, None
        self.next_at = 0.0          # Unix time of the next check
        self.round_at = 0.0         # ... of the wishlist's next one (watched)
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
            if isinstance(kept, dict) and usable(kept.get("data")):
                self.data, self.etag = kept["data"], kept.get("etag")
            if isinstance(kept, dict) and isinstance(kept.get("stalls"), dict):
                self.seen = {str(z): {str(s): list(p) for s, p in v.items()
                                      if isinstance(p, list) and len(p) == 2}
                             for z, v in kept["stalls"].items() if isinstance(v, dict)}
        except (OSError, ValueError):
            pass
        if self.data is not None:
            self._remember(self.data)
        try:
            with open(self.sales_path, encoding="utf-8") as f:
                kept = json.load(f)
            if isinstance(kept, dict) and isinstance(kept.get("zones"), dict):
                self.sold = {str(z): v for z, v in kept["zones"].items() if isinstance(v, dict)}
                self.sold_etags = {str(z): e for z, e in (kept.get("etags") or {}).items() if isinstance(e, str)}
                self.sold_reads = {str(z): r for z, r in (kept.get("reads") or {}).items() if isinstance(r, str)}
        except (OSError, ValueError):
            pass
        self._index_sold()

    def _index_sold(self):
        index = {}
        for zone in self.sold.values():
            for item, sold in zone.items():
                index.setdefault(item, []).extend(s for s in sold if isinstance(s, list) and len(s) == 2)
        self.sold_index = index                   # (swapped in whole: the panels read it)

    def _check_sales(self, now=None):
        """The sales file of each zone read again since its file was last had (its "read" in the
        copy), if it changed (its ETag): a zone not read again can't have new sales, so it isn't
        asked. A file still unchanged right after a reading (SALES_SETTLE: the site may not have
        written it yet) is asked again at the next check. A failure keeps the copy had."""
        if self._fetch_sales is None:
            return
        now = time.time() if now is None else now
        changed = False
        sold, etags, reads = dict(self.sold), dict(self.sold_etags), dict(self.sold_reads)
        for zone, info in list(self.zones().items()):
            read = (info or {}).get("read") if isinstance(info, dict) else None
            if not str(zone).isdigit() or (read and str(zone) in sold and reads.get(str(zone)) == read):
                continue
            try:
                data, etag = self._fetch_sales(zone, etags.get(str(zone)))
            except Exception as e:
                log.info("bazaar sales of zone %s can't be fetched (%s)", zone, tls.explained(e))
                continue
            if data is not None:
                sold[str(zone)], etags[str(zone)] = sale_prices(data), etag
                changed = True
            elif str(zone) not in sold or (read_time(read) or now) > now - SALES_SETTLE:
                continue                     # (unchanged, but maybe not written yet: asked again)
            if read and reads.get(str(zone)) != read:
                reads[str(zone)] = read
                changed = True
        if changed:
            self.sold, self.sold_etags, self.sold_reads = sold, etags, reads
            self._index_sold()
            try:
                atomic_write(self.sales_path, json.dumps({"etags": etags, "reads": reads, "zones": sold}))
            except Exception as e:
                log.debug("bazaar sales not saved: %s", e)
            log.info("bazaar sales: %s items sold in the last 7 days", len(self.sold_index))

    def recent(self, item, now=None):
        """Prices per item of `item`'s unmodified sales in the last 7 days."""
        now = time.time() if now is None else now
        return [each for each, at in self.sold_index.get(str(item), ()) if now - at < RECENT]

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

    def watched(self):
        """The wishlist waits for new listings (no price panel needs to show): a lighter check
        than wanted()'s, once per round of the zones' readings and without the sales files."""
        with self.lock:
            if self.retired or self.checking or time.time() < max(self.next_at, self.round_at):
                return
            self.checking = True
        threading.Thread(target=self._check, args=(False,), daemon=True, name="bazaar prices").start()

    def _check(self, sales=True):
        try:
            data, etag = self._fetch(self.etag)
            if data is not None and not usable(data):
                raise ValueError("the site sent the prices in a shape this version can't read")
            with self.lock:
                if data is not None:
                    self.data, self.etag = data, etag
                    self._remember(data)
                self.error, self.backoff = None, FIRST_BACKOFF
                self.next_at = next_check(self.zones())
                self.round_at = next_round(self.zones())
            if data is not None:
                self._save()
                log.info("bazaar prices: %s items%s", len(data.get("items") or {}), "" if sales else " (wishlist)")
            if sales:
                self._check_sales()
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
        return item_prices(self.data, item, self.recent(item)) if self.data is not None else None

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
            return ("The bazaar site has changed its price data format. Update CLEAR-B Overlay to restore price "
                    "checks."), True
        if self.data is None:
            return ("Can't get the prices: " + self.error, True) if self.error else ("Getting the prices…", False)
        old = self.oldest(now)
        due = next_due(self.zones(), now)
        text = f"Prices read {ago(old)} ago" if old is not None else "Prices"
        if due is not None:
            left = due - now
            text += f" · next update in {int(left // 60)}:{int(left % 60):02d}" if left > 0 else " · update pending"
        stale = old is not None and old > STALE_AFTER
        if stale and self.error:          # (offline, say: the fetch failed, not the site)
            text += f" (old: can't get new prices: {self.error})"
        elif stale:
            text += " (old: the site may not be reading the game)"
        return text, stale
