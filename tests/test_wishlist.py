import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import os
import sys
import time
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from imagine_overlay import prices as PR, wishlist as WL


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))


def listing(cost, stall, quantity=1, since=None):
    return {"cost": cost, "quantity": quantity, "modified": False, "zone": 1, "stall": stall,
            "since": iso(since or time.time() - 600), "stallPosition": [10, 20]}


def data(*listings, item=100):
    return {"zones": {"1": {"name": "Home III", "read": iso(time.time() - 60)}},
            "items": {str(item): {"sales": {"count": 9, "median": 1000}, "listings": list(listings)}}}


class Market:
    """The prices' stand-in: a copy that changes when told to."""

    def __init__(self, d=None):
        self.data, self.round_at, self.error, self.retired = d, 1.0, None, False
        self.watches = 0

    def watched(self):
        self.watches += 1

    def ready(self):
        return self.data is not None

    def item(self, item):
        return PR.item_prices(self.data, item) if self.data is not None else None


def app(market=None, in_game=True):
    a = types.SimpleNamespace(settings={}, saved=0, market=market, overlays_hidden=lambda: False)
    a.save_settings = lambda: setattr(a, "saved", a.saved + 1)
    a.clients = {1: types.SimpleNamespace(name="Hero", label=lambda: "Hero", hwnd=0)} if in_game else {}
    a.allowed = lambda name: True
    return a


class Told(WL.Wishlist):
    """The wishlist, its popups and sounds counted instead of shown."""

    def __init__(self, a):
        super().__init__(a)
        self.told, self.sounds = [], 0

    def tell(self, found, client):
        self.told.append(found)


class Prices(unittest.TestCase):
    def test_a_price_typed_in(self):
        for text, value in (("800000", 800000), ("800,000", 800000), (" 800k ", 800000), ("1.5m", 1500000),
                            ("2M", 2000000), ("", None), ("  ", None)):
            self.assertEqual(WL.parse_price(text), value, text)
        for text in ("abc", "-5", "0", "1.2.3", "5x", "0.4", "1.5", "1,5", "12."):
            with self.assertRaises(ValueError, msg=text):
                WL.parse_price(text)


class LighterChecks(unittest.TestCase):
    def test_once_per_round_after_the_last_zone(self):
        now = 1_000_000.0
        zones = {"a": {"read": iso(now - 600)}, "b": {"read": iso(now - 240)}, "c": {"read": iso(now - 60)}}
        at = PR.next_round(zones, now)
        last = now - 60 + PR.ZONE_EVERY               # (zone c's next reading: the round's last)
        self.assertTrue(last + 30 <= at <= last + 60, at - now)
        self.assertGreater(at, PR.next_check(zones, now))       # (the panels' check: after the first zone)

    def test_at_least_a_minute_away(self):
        now = 1_000_000.0
        self.assertGreaterEqual(PR.next_round({}, now), now + 60)

    def test_no_sales_files_in_the_background(self):
        fetched, sales = [], []
        import tempfile
        folder = tempfile.mkdtemp()
        m = PR.Market(path=os.path.join(folder, "p.json"), fetch=lambda etag: (fetched.append(1) or data(), "e"),
                      fetch_sales=lambda zone, etag: (sales.append(zone) or {}, "s"))
        m._check(False)                       # (what watched() runs in the background)
        self.assertEqual((len(fetched), sales), (1, []))
        self.assertGreater(m.round_at, time.time())
        m.watched()                           # not due yet: nothing fetched
        time.sleep(0.05)
        self.assertEqual(len(fetched), 1)
        m._check()                            # a price panel's check: the sales files too
        self.assertEqual(sales, ["1"])


class Listings(unittest.TestCase):
    def setUp(self):
        self.market = Market(data(listing(900, 1), listing(1500, 2)))
        self.a = app(self.market)
        self.w = Told(self.a)

    def tick(self, d=None):
        if d is not None:
            self.market.data = d
        self.w.tick()

    def test_those_on_sale_when_added_arent_told(self):
        self.w.add(100, "Thing", 1000)
        self.tick()
        self.assertEqual(self.w.told, [])
        self.assertEqual(len(self.a.settings[WL.SEEN]), 1)        # (the 900 one, at its price)

    def test_a_new_one_at_its_price_is_told_once(self):
        self.w.add(100, "Thing", 1000)
        self.tick()
        self.tick(data(listing(900, 1), listing(1500, 2), listing(950, 3), listing(1200, 4)))
        self.assertEqual([[(e["item"], l.stall) for e, l in found] for found in self.w.told], [[(100, 3)]])
        self.tick(data(listing(900, 1), listing(1500, 2), listing(950, 3)))
        self.assertEqual(len(self.w.told), 1)                     # not again

    def test_without_a_price_every_new_one_counts(self):
        self.w.add(100, "Thing")
        self.tick(data(listing(900, 1), listing(1500, 2), listing(99999, 3)))
        self.assertEqual([l.stall for _, l in self.w.told[0]], [3])

    def test_raising_the_price_shows_those_on_sale_without_telling(self):
        self.w.add(100, "Thing", 1000)
        self.tick()
        self.w.set_limit(100, 2000)
        self.tick(data(listing(900, 1), listing(1500, 2)))
        self.assertEqual(self.w.told, [])

    def test_added_before_any_prices(self):
        self.market.data = None
        self.w.add(100, "Thing")
        self.assertTrue(self.w.entry(100)["fresh"])
        self.tick(data(listing(900, 1)))                          # the first copy: only looked at
        self.assertEqual(self.w.told, [])
        self.tick(data(listing(900, 1), listing(800, 5)))
        self.assertEqual([l.stall for _, l in self.w.told[0]], [5])

    def test_only_those_still_on_sale_are_kept(self):
        self.w.add(100, "Thing")
        self.tick()
        self.tick(data(listing(1500, 2)))
        self.assertEqual(len(self.a.settings[WL.SEEN]), 1)

    def test_not_before_a_check_this_run(self):
        """The copy kept on disk is old: nothing is told from it, only from a check."""
        self.w.add(100, "Thing")
        self.market.round_at = 0.0
        self.tick(data(listing(1, 9)))
        self.assertEqual(self.w.told, [])

    def test_nothing_without_a_character_in_game(self):
        a = app(self.market, in_game=False)
        w = Told(a)
        w.add(100, "Thing")
        w.tick()
        self.assertEqual(self.market.watches, 0)

    def test_nothing_checked_with_an_empty_list(self):
        self.w.tick()
        self.assertEqual(self.market.watches, 0)

    def test_removed(self):
        self.w.add(100, "Thing")
        self.w.remove(100)
        self.assertEqual(self.a.settings[WL.LIST], [])


class Telling(unittest.TestCase):
    def wishlist(self, **settings):
        a = app(Market(data(listing(900, 1))))
        a.settings.update(settings)
        w = WL.Wishlist(a)
        played, alerts = [], []
        real_play, real_alert = WL.sounds.play, WL.Alert
        WL.sounds.play = lambda kind, *x, **k: played.append(kind)
        WL.Alert = lambda wl, found, client: alerts.append(found) or types.SimpleNamespace(found=found, destroy=lambda: None)
        self.addCleanup(setattr, WL.sounds, "play", real_play)
        self.addCleanup(setattr, WL, "Alert", real_alert)
        entry = {"item": 100, "name": "Thing", "at_most": None}
        l = a.market.item(100).listings[0]
        w.tell([(entry, l)], a.clients[1])
        return played, alerts

    def test_a_popup_and_a_sound(self):
        played, alerts = self.wishlist()
        self.assertEqual((played, len(alerts)), (["wish"], 1))

    def test_switched_off(self):
        played, alerts = self.wishlist(**{WL.POPUP: False, WL.SOUND: False})
        self.assertEqual((played, alerts), ([], []))

    def test_best_deals_first(self):
        e1 = {"item": 1, "at_most": 1000}
        e2 = {"item": 2, "at_most": None}
        L = lambda each: PR.Listing(each, 1, False, "", "", "Z", 1)
        groups = WL.grouped([(e2, L(500)), (e1, L(900)), (e1, L(500)), (e2, L(400))])
        self.assertEqual([(e["item"], [l.each for l in ls]) for e, ls in groups], [(1, [500, 900]), (2, [400, 500])])

    def test_long_stall_titles_are_cut(self):
        self.assertEqual(WL.short("short"), "short")
        self.assertEqual(len(WL.short("x" * 80)), WL.TITLE_MOST)


class InAPanel(unittest.TestCase):
    def test_add_then_on_it_with_a_price(self):
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        from imagine_overlay import theme as T
        T.setup(root)
        a = app(Market(data(listing(900, 1))))
        w = WL.Wishlist(a)
        row = w.panel_row(types.SimpleNamespace(), root, 100, "Thing")
        texts = lambda: [c.cget("text") for c in row.winfo_children()]
        self.assertIn("☆  Add to wishlist", texts())
        row.winfo_children()[0].invoke()
        root.update()
        self.assertEqual(w.entry(100)["at_most"], None)
        self.assertIn("★  On your wishlist", texts())
        field = [c for c in row.winfo_children() if c.winfo_class() == "TEntry"][0]
        field.insert(0, "1.2m")
        field.save()                                   # (Enter, or the box losing the keyboard)
        self.assertEqual(w.entry(100)["at_most"], 1_200_000)
        self.assertEqual(field.get(), "1,200,000")
        row.winfo_children()[0].invoke()               # the star again: off the list
        root.update()
        self.assertIsNone(w.entry(100))


if __name__ == "__main__":
    unittest.main()
