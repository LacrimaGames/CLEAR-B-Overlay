"""Searches and redraws that wait: the depository's repeat search, the stall map's redraws."""
import time
import types
import unittest

from imagine_overlay import bazaar as BZ


class RepeatSearch(unittest.TestCase):
    def test_the_wait_doubles_and_resets_once_boxes_are_found(self):
        post = BZ.BazaarPost(types.SimpleNamespace(mem=None, pid=None, label=lambda: "Hero"))
        looked = []
        post._look = lambda: looked.append(1) or setattr(post, "looking", False)
        waits = []
        for _ in range(5):
            post.looked_at = 0.0                  # (as if long enough ago)
            post.look_again()
            time.sleep(0.02)
            waits.append(post.look_every)
        self.assertEqual(waits, [120.0, 240.0, 480.0, 600.0, 600.0])
        post.looked_at = time.monotonic()
        post.look_again()                         # (not yet: within the wait)
        self.assertEqual(len(looked), 5)
        post.holders = [1]
        real = BZ.read_boxes
        BZ.read_boxes = lambda mem, holder, full=False: [[(0, 1, 1)]] + [[]] * 9
        self.addCleanup(setattr, BZ, "read_boxes", real)
        post.client.mem = object()
        post.boxes()
        self.assertEqual(post.look_every, BZ.LOOK_AGAIN)


if __name__ == "__main__":
    unittest.main()
