# Changelog

Versions follow [Semantic Versioning](https://semver.org). Before 1.0.0 the program isn't
publicly released yet, and anything may still change.

## 0.7.1

- Clicks on the buff overlay no longer reach the game. The game reads the mouse directly
  while it is the active window, so while the cursor is on the overlay (or its gear and quick
  panel) the overlay becomes the active window, and the game gets its focus back when the
  cursor leaves.

## 0.7.0

- The overlay takes mouse clicks instead of letting them through to the game (where a click
  moves the character).
- No empty "Partner" section when partner buffs are off or none are watched.
- Only one copy runs; starting a second one shows the first.
- Version number, update check against GitHub releases (asks before updating; verifies the
  download's checksum).
- Code moved into the `imagine_overlay` package; tests in `tests/`; README and changelog.
- A Windows build (`IMAGINE Overlay.exe`).
- MIT license.

## 0.6.0

- Tray icon; minimizing sends the window there; option to start minimized to tray.
- Buff groups in a fixed order, starting with "Active and selected".
- Explanation of how buff durations are learned; "no bar yet" marker.
- Review fixes: settings written safely, number fields can't crash the app, no handle leak
  on failed client setup, loading screens no longer trigger false alerts or wrong durations,
  long buff names shortened, clean quit, local sound files only, damaged icons skipped.

## 0.5.0

- The game's own buff icons in the overlay, quick panel, picker and app.
- An icon for each buff group in the picker.
- The sound settings explain when each sound plays; your own WAV files per character.

## 0.4.0

- Quick settings on the overlay (gear button): unlock to drag, partner buffs, tick buffs
  on and off.
- The app's own alert chimes, with a test button.
- Errors in window callbacks are logged; one failing overlay no longer stops the others.

## 0.3.0

- Separate settings per character.
- Dark, purple-accented app window with a character sidebar.

## 0.2.0

- Buff overlay: watched buffs with time left, draining bars (learned durations), warnings,
  missing buffs, sounds; buff picker.

## 0.1.0

- Repair All button in the repair window.
