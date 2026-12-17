"""Searches and redraws that wait: the depository's repeat search, the stall map's redraws."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import time
import types
import unittest

from imagine_overlay import bazaar as BZ


class RepeatSearch(unittest.TestCase):
    def test_the_wait_doubles_while_yours_isnt_found_and_stops_once_it_is(self):
        post = BZ.BazaarPost(types.SimpleNamespace(mem=None, pid=None, label=lambda: "Hero"))
        looked = []
        post._start = lambda: looked.append(1)
        post.look_again()
        self.assertEqual(len(looked), 1)                    # the first search: at once
        post.holders, post.look_alikes = [1], {1}           # only the game's look-alike found
        waits = []
        for _ in range(8):
            post.looked_at = time.monotonic() - post.look_every     # (as if long enough ago)
            post.look_again()
            waits.append(post.look_every)
        self.assertEqual(waits, [20.0, 40.0, 80.0, 160.0, 320.0, 600.0, 600.0, 600.0])
        post.looked_at = time.monotonic()
        post.look_again()                                   # (not yet: within the wait)
        self.assertEqual(len(looked), 9)
        post.holders = [1, 2]                               # yours found
        post.looked_at = 0.0
        post.look_again()
        self.assertEqual(len(looked), 9)                    # no more searches


if __name__ == "__main__":
    unittest.main()
