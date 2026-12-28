"""Bazaar prices from the site's API (prices.py), with a fake download: never the real site."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import io
import os
import tempfile
import time
import unittest
import urllib.error

from imagine_overlay import prices as P

NOW = 1_800_000_000.0


def iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def data(read_ago=(300, 600, 840)):
    zones = {str(50101 + i): {"name": n, "read": iso(NOW - a)}
             for i, (n, a) in enumerate(zip(("Shinjuku Babel", "Community Area", "Home III"), read_ago))}
    return {"zones": zones, "items": {
        "10041": {"sales": {"count": 8, "modified": 1, "last7Days": 2, "median": 200000, "low": 75000.5, "high": 400000},
                  "listings": [
                      {"cost": 500000, "quantity": 2, "modified": False, "zone": 50101, "stall": 20101,
                       "shop": "Cheap stuff", "seller": "Hero", "stallPosition": [803, 7547],
                       "since": iso(NOW - 3 * 86400), "atLeast": True, "unknownField": 1},
                      {"cost": 150000, "quantity": 1, "modified": True, "zone": 50102, "stall": 7},
                      {"cost": 210000, "quantity": 0, "modified": False, "zone": 50103, "stall": 9}]},
        "20000": {"sales": {"count": 3, "modified": 0, "last7Days": 0}},
        "30000": {"listings": [{"cost": 1, "quantity": 1, "modified": False, "zone": 50101, "stall": 31,
                                "stallPosition": [-2000, 0]}]}}}


class Reading(unittest.TestCase):
    def test_an_items_prices(self):
        ip = P.item_prices(data(), 10041)
        self.assertEqual((ip.sales.median, ip.sales.low, ip.sales.count, ip.sales.last7), (200000, 75000.5, 8, 2))
        self.assertEqual([l.each for l in ip.listings], [210000, 250000, 150000])   # per item; modified last
        self.assertEqual(ip.cheapest().each, 210000)                # unmodified first: a stack of 0 is its cost
        self.assertEqual(ip.listings[1].zone, "Shinjuku Babel")
        self.assertTrue(ip.listings[1].at_least)
        self.assertEqual((ip.listings[1].title, ip.listings[1].by), ("Cheap stuff", "Hero"))
        self.assertEqual((ip.listings[0].title, ip.listings[0].by), ("", ""))   # (an empty title, or none)

    def test_few_sales_no_median_and_unknown_items(self):
        ip = P.item_prices(data(), 20000)
        self.assertIsNone(ip.sales.median)
        self.assertIsNone(ip.cheapest())
        self.assertIsNone(P.item_prices(data(), 99999))

    def test_short_prices(self):
        self.assertEqual([P.macca(v) for v in (950, 12500, 3_000_000, 3_250_000, None)],
                         ["950", "12.5k", "3M", "3.2M", "—"])


class When(unittest.TestCase):
    def test_next_check_after_the_earliest_zone_due(self):
        at = P.next_check(data()["zones"], NOW)
        self.assertTrue(NOW + 90 <= at <= NOW + 90 + 30)          # (Home III, read 840 s ago: due in 60 s, +30 s)

    def test_never_sooner_than_a_minute(self):
        at = P.next_check(data((899, 899, 899))["zones"], NOW)
        self.assertGreaterEqual(at, NOW + 60)

    def test_the_countdown_is_to_the_earliest_due(self):
        self.assertAlmostEqual(P.next_due(data()["zones"], NOW), NOW + 60)
        self.assertAlmostEqual(P.next_due(data((2000, 2000, 2000))["zones"], NOW), NOW + 700)   # (a missed turn)


class Checking(unittest.TestCase):
    def market(self, answers):
        path = os.path.join(tempfile.mkdtemp(), "prices.json")
        calls = []

        def fetch(etag):
            calls.append(etag)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        m = P.Market(path=path, fetch=fetch)
        return m, calls, path

    def run_check(self, m):
        m.wanted()
        for _ in range(100):
            if not m.checking:
                return
            time.sleep(0.01)

    def test_downloaded_then_unchanged(self):
        m, calls, path = self.market([(data(), '"abc"'), (None, '"abc"')])
        self.run_check(m)
        self.assertTrue(m.ready())
        self.assertTrue(os.path.exists(path))                       # kept for the next start
        m.next_at = 0
        self.run_check(m)
        self.assertEqual(calls, [None, '"abc"'])                    # the ETag sent back as it came
        self.assertTrue(m.ready())

    def test_not_checked_again_before_its_time(self):
        m, calls, _ = self.market([(data(), "e")])
        self.run_check(m)
        self.run_check(m)
        self.assertEqual(len(calls), 1)

    def test_retired(self):
        m, calls, _ = self.market([urllib.error.HTTPError(P.API_URL, 410, "Gone", {}, io.BytesIO())])
        self.run_check(m)
        self.assertTrue(m.retired)
        self.run_check(m)
        self.assertEqual(len(calls), 1)                             # no more checks
        self.assertIn("Update", m.status()[0])

    def test_errors_wait_longer(self):
        m, _, _ = self.market([OSError("offline"), OSError("offline")])
        self.run_check(m)
        first = m.next_at - time.time()
        m.next_at = 0
        self.run_check(m)
        self.assertAlmostEqual(first, 60, delta=2)
        self.assertAlmostEqual(m.next_at - time.time(), 120, delta=2)
        self.assertIn("offline", m.status()[0])

    def test_stalls_seen_once_stay_on_the_map(self):
        later = data()
        later["items"]["30000"]["listings"][0]["stall"] = 32             # stall 31 empty now, 32 busy
        later["items"]["30000"]["listings"][0]["stallPosition"] = [500, 500]
        m, _, path = self.market([(data(), "a"), (later, "b")])
        self.run_check(m)
        m.next_at = 0
        self.run_check(m)
        self.assertEqual(set(m.stalls(50101)), {20101, 32})                # busy now
        self.assertEqual(set(m.known_stalls(50101)), {20101, 31, 32})       # and seen before
        again = P.Market(path=path, fetch=lambda etag: (None, etag))      # kept for the next start
        self.assertEqual(again.known_stalls(50101)[31], (-2000.0, 0.0))

    def test_how_old_the_data_is(self):
        m, _, _ = self.market([])
        m.data = data((300, 600, 840))
        text, old = m.status(NOW)
        self.assertTrue(text.startswith("Prices updated 14 min ago"))
        self.assertFalse(old)
        m.data = data((300, 600, 3000))
        self.assertTrue(m.status(NOW)[1])                           # over 40 minutes: old



class Panel(unittest.TestCase):
    def test_the_list_shows_prices_and_check_shows_the_details(self):
        import tkinter as tk
        import types
        from imagine_overlay import bazaar as BZ, theme as T
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        market = P.Market(path=os.path.join(tempfile.mkdtemp(), "p.json"), fetch=lambda etag: (None, etag))
        market.data = data()
        market.next_at = time.time() + 999                          # (no check in the test)
        app = types.SimpleNamespace(root=root, settings={}, market=market, save_settings=lambda: None)
        panel = BZ.PriceCheck(app, types.SimpleNamespace(mem=None, pid=None, label=lambda: "Hero"))
        panel.top = root
        panel.icon = lambda item, size=20: None
        panel.icon_ready = lambda item: True
        body = tk.Frame(root, bg=T.CARD)
        body.pack()
        panel.build(body)
        self.assertEqual(panel.price_text(10041)[0], "≈ 200k")
        self.assertEqual(panel.price_text(20000)[0], "few sales")
        self.assertEqual(panel.price_text(99999)[0], "no sales")
        panel.found.show([("item", 10041, "Test item", None)])
        texts = [panel.found.canvas.itemcget(i, "text") for i in panel.found.canvas.find_all()
                 if panel.found.canvas.type(i) == "text"]
        self.assertIn("≈ 200k", texts)
        panel._open(10041, "Test item")
        root.update()
        shown = [w.cget("text") for w in panel.details.winfo_children() + [
            k for f in panel.details.winfo_children() for k in f.winfo_children()] if isinstance(w, tk.Label)]
        self.assertIn("Median 200k each", shown)
        self.assertIn("210k", shown)                              # the cheapest, first
        self.assertTrue(any("modified" in t for t in shown))
        self.assertTrue(any(t.startswith("Cheap stuff, by Hero · Shinjuku Babel · stall 20101") for t in shown))
        panel._back()
        self.assertIsNone(panel.detail)
        self.assertTrue(panel.tabs.winfo_manager())
        self.assertTrue(panel.wanted())                           # the Bazaar Post's: open at first
        panel._open(10041, "Test item")
        panel.toggle()                                            # its ×: down to the price tag
        self.assertFalse(panel.wanted())
        panel.toggle()                                            # the tag: back as it was
        self.assertTrue(panel.wanted())
        self.assertEqual(panel.detail, (10041, "Test item"))

    def test_a_stalls_map_with_you_on_it(self):
        import tkinter as tk
        import types
        from imagine_overlay import bazaar as BZ, theme as T
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        market = P.Market(path=os.path.join(tempfile.mkdtemp(), "p.json"), fetch=lambda etag: (None, etag))
        market.data = data()
        where = {"zone": 50101, "at": {"x": 803.0, "y": 3000.0}}
        reads = types.SimpleNamespace(zone=lambda: where["zone"], me=lambda: 1, position=lambda eid: where["at"])
        app = types.SimpleNamespace(root=root, settings={}, market=market, save_settings=lambda: None)
        panel = BZ.PriceCheck(app, types.SimpleNamespace(mem=None, pid=None, label=lambda: "Hero", reads=reads))
        panel.top, panel.icon, panel.icon_ready = root, (lambda item, size=20: None), (lambda item: True)
        body = tk.Frame(root, bg=T.CARD)
        body.pack()
        panel.build(body)
        self.assertEqual(P.stalls(market.data, 50101), {20101: (803.0, 7547.0), 31: (-2000.0, 0.0)})
        listing = next(l for l in market.item(10041).listings if l.position)
        panel._open(10041, "Test item")
        panel._show_map(listing)
        kinds = [panel.map_canvas.type(i) for i in panel.map_canvas.find_all()]
        self.assertEqual(kinds.count("oval"), 1 + 2 + 1)            # the other stall, the marked one, you
        self.assertIn("Approximately 4,547 away, north from you", panel.map_note.cget("text"))
        drawn = panel.map_canvas.find_all()
        panel._draw_map()                                          # (nothing changed: not drawn again)
        self.assertEqual(panel.map_canvas.find_all(), drawn)
        where["at"] = {"x": 803.0, "y": 3100.0}                     # you walk north
        panel._draw_map()
        self.assertIn("polygon", [panel.map_canvas.type(i) for i in panel.map_canvas.find_all()])   # an arrow
        where["zone"] = 20101
        panel._draw_map()
        self.assertIn("not in this zone", panel.map_note.cget("text"))
        self.assertIn("image", [panel.map_canvas.type(i) for i in panel.map_canvas.find_all()])   # the game's map
        panel._leave_map()
        self.assertIsNone(panel.map_of)

    def test_every_zone_map_has_its_picture_and_lines_up(self):
        from imagine_overlay import bazaar as BZ
        from imagine_overlay.storage import asset
        for zone, (x0, y0, f) in BZ.ZONE_MAPS.items():
            self.assertTrue(os.path.exists(asset(os.path.join("maps", f"{zone}.png"))), zone)
        x0, y0, f = BZ.ZONE_MAPS[50101]
        # where you stood (measured on the game's map): within a few pixels of the game's own marker
        for (x, y), (px, py) in (((-985, -2771), (160.8, 178.7)), ((772, 7518), (185.4, 22.9)),
                                 ((-8809, 4897), (44.7, 65.6))):
            self.assertAlmostEqual(x0 + x * f, px, delta=3)
            self.assertAlmostEqual(y0 - y * f, py, delta=3)


def sale(item, cost, ago=86400, stack=1, **changes):
    s = {"after": iso(NOW - ago - 900), "before": iso(NOW - ago), "market": 20408, "owner": "Someone",
         "cost": cost, "type": item, "stackSize": stack, "tarot": 0, "soul": 0, "modSlots": [0, 0, 0, 0, 0],
         "rentalExpiration": 0, "basicEffect": 4294967295, "specialEffect": 4294967295, "fuseBonuses": [0, 0, 0]}
    s.update(changes)
    return s


class RecentSales(unittest.TestCase):
    """The site's sales files of the last 7 days: a 7-day median from 2 unmodified sales."""

    def test_only_unmodified_sales_each_per_item(self):
        prices = P.sale_prices({"zone": 50101, "sales": [
            sale(20000, 1000), sale(20000, 3000, stack=3), sale(20000, 9999, modSlots=[1, 0, 0, 0, 0]),
            sale(20000, 9999, tarot=4), sale(20000, 9999, basicEffect=32670), sale(20000, 9999, fuseBonuses=[0, 2, 0]),
            sale(30000, 50, basicEffect=0), {"broken": True}]})
        self.assertEqual(sorted(p for p, _ in prices["20000"]), [1000.0, 1000.0])
        self.assertEqual([p for p, _ in prices["30000"]], [50.0])

    def test_the_median(self):
        self.assertEqual(P.median([3, 1, 2]), 2.0)
        self.assertEqual(P.median([4, 1]), 2.5)
        self.assertIsNone(P.median([]))

    def test_from_two_sales_and_only_the_last_7_days(self):
        m = P.Market(path=os.path.join(tempfile.mkdtemp(), "p.json"), fetch=lambda etag: (None, etag))
        m.data = data()
        m.sold = {"50101": P.sale_prices({"sales": [sale(20000, 1000), sale(20000, 3000, ago=3 * 86400),
                                                    sale(20000, 90000, ago=9 * 86400), sale(10041, 5)]})}
        m._index_sold()
        ip = P.item_prices(m.data, 20000, m.recent(20000, now=NOW))
        self.assertEqual(sorted(ip.recent), [1000.0, 3000.0])              # (9 days ago: too old)
        self.assertEqual(ip.recent_median(), 2000.0)
        self.assertEqual(ip.usual(), (2000.0, "7-day median"))
        one = P.item_prices(m.data, 20000, [1000.0])
        self.assertIsNone(one.recent_median())                              # (one sale: not enough)
        self.assertEqual(one.usual(), (None, None))
        full = P.item_prices(m.data, 10041, [5.0, 5.0])
        self.assertEqual(full.usual(), (200000.0, "median"))                # (the full median first)
        only_recent = P.item_prices(m.data, 77777, [10.0, 30.0])
        self.assertEqual(only_recent.usual(), (20.0, "7-day median"))

    def test_fetched_with_the_etag_kept_on_failure(self):
        folder = tempfile.mkdtemp()
        calls = []
        answers = {"50101": [({"sales": [sale(20000, 1000), sale(20000, 3000)]}, '"s1"'), (None, '"s1"')],
                   "50102": [OSError("down"), ({"sales": [sale(20000, 2000)]}, '"s2"')],
                   "50103": [(None, None), (None, None)]}

        def fetch_sales(zone, etag):
            calls.append((str(zone), etag))
            answer = answers[str(zone)].pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        copies = [data(), data(read_ago=(30, 600, 840))]            # (Shinjuku Babel read again)
        m = P.Market(path=os.path.join(folder, "p.json"), fetch=lambda etag: (copies.pop(0), '"a"'),
                     fetch_sales=fetch_sales)
        m._check()
        self.assertEqual(sorted(p for p, _ in m.sold_index["20000"]), [1000.0, 3000.0])
        m._check()
        self.assertIn(("50101", '"s1"'), calls)                             # (its ETag sent back)
        self.assertEqual(sorted(p for p, _ in m.sold_index["20000"]), [1000.0, 2000.0, 3000.0])
        again = P.Market(path=os.path.join(folder, "p.json"), fetch=lambda etag: (None, etag))
        self.assertEqual(len(again.sold_index["20000"]), 3)                 # (kept for the next start)
        self.assertEqual(again.sold_etags["50101"], '"s1"')

    def test_only_zones_read_again_are_asked(self):
        folder = tempfile.mkdtemp()
        calls, answers = [], {}

        def fetch_sales(zone, etag):
            calls.append(str(zone))
            return answers.get(str(zone), ({"sales": [sale(20000, 1000)]}, '"s"'))
        m = P.Market(path=os.path.join(folder, "p.json"), fetch=lambda etag: (None, etag), fetch_sales=fetch_sales)
        m.data = data()
        m._check_sales(now=NOW)
        self.assertEqual(sorted(calls), ["50101", "50102", "50103"])      # (no copy yet: all three)
        calls.clear()
        m._check_sales(now=NOW + 60)
        self.assertEqual(calls, [])                                        # (none read again)
        m.data = data(read_ago=(30, 600, 840))                             # (Shinjuku Babel read again)
        answers["50101"] = (None, '"s"')                                   # (its file not written yet)
        m._check_sales(now=NOW)
        self.assertEqual(calls, ["50101"])
        m._check_sales(now=NOW + 60)                                       # (still too soon to tell)
        self.assertEqual(calls, ["50101", "50101"])
        m._check_sales(now=NOW + 300)                                      # (unchanged after all: done)
        m._check_sales(now=NOW + 400)
        self.assertEqual(calls, ["50101", "50101", "50101"])
        again = P.Market(path=os.path.join(folder, "p.json"), fetch=lambda etag: (None, etag))
        self.assertEqual(again.sold_reads, m.sold_reads)                   # (kept for the next start)

    def test_a_stand_in_fetch_never_reaches_the_site(self):
        m = P.Market(path=os.path.join(tempfile.mkdtemp(), "p.json"), fetch=lambda etag: (None, etag))
        self.assertIsNone(m._fetch_sales)


if __name__ == "__main__":
    unittest.main()
