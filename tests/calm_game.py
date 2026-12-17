"""For tests whose fake games know nothing of the windows around them: no vendor, trade or Bazaar
window open, no conversation, and the game's window in front. (The checks themselves are tested
in test_safety_gaps.py.)"""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
from unittest import mock

from imagine_overlay import safety as S

_patches = []


def setUpModule():
    for target, value in (("_no_handover", lambda *a, **k: None),
                          ("game_in_front", lambda g: True)):
        _patches.append(mock.patch.object(S, target, value))
    _patches.append(mock.patch.object(S.EquipInput, "_in_front", lambda self: True))
    for p in _patches:
        p.start()


def tearDownModule():
    while _patches:
        _patches.pop().stop()
