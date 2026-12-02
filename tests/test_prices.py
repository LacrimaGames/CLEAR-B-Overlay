"""Bazaar prices from the site's API (prices.py), with a fake download: never the real site."""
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
        self.assertIn("update", m.status()[0])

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
        self.assertTrue(text.startswith("Prices read 14 min ago"))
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
        self.assertIn("About 4,547 away, north of you", panel.map_note.cget("text"))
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


if __name__ == "__main__":
    unittest.main()
