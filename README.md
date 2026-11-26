# CLEAR-B Overlay

Overlays for the *Shin Megami Tensei: IMAGINE* client on private servers.

- **Buff overlay**: the buffs you choose, for your character and your partner, with the
  game's own icons, their time left, and a bar that drains as they run out. A buff turns
  orange when it runs low, red and blinking near the end, and shows as *missing* when it isn't
  on at all. Optional sounds (your own WAV files too) when a buff runs low or ends.
- **Rotation bar**: short buffs as big icons with a countdown near the middle of the screen,
  glowing in their last seconds and greyed while off.
- **Target frame**: the target's name, HP and every effect on it, like an MMO's target frame;
  hover an effect to see what it does.
- **Party frames**: your party members and their demons, with HP, MP and the buffs you keep up
  on them.
- **DPS meter**: your own and your demon's damage from the game's damage log, with fights,
  parts (Technical Attack, Pursuit, demon), a DPS curve, damage per target and best DPS.
- **Class presets**: pick your classes once per character, and their buffs are watched for
  you (and your demon, where the class is about it).
- **Repair All**: a button in the repair window that repairs every item the window offers,
  one by one, checking each payment.
- One window for all your open clients, with separate settings per character, a tray icon,
  and an update check against this repository's releases.

## Requirements

- Windows 10 or 11.
- [IMAGINATION](https://github.com/tcadamson/IMAGINATION), installed and started once: IMAGINE
  Overlay reads the game through IMAGINATION's bot bundle, and only loads the exact bundle
  IMAGINATION itself installed (checked by its SHA-256).
- To run from source: Python 3.14 (the version IMAGINATION's bundle is built for).

## Install

**The program**: download `CLEAR-B-Overlay-<version>-windows.zip` from
[Releases](https://github.com/LacrimaGames/CLEAR-B-Overlay/releases), unzip it anywhere, and
start `CLEAR-B Overlay.exe`. It checks for new releases at start and asks before updating.

**From source**:

```
py -3.14 run.pyw
py -3.14 tools/make_shortcut.py --desktop     (a desktop shortcut without a console window)
```

Settings, learned buff durations, the DPS history and the log are kept in
`%LOCALAPPDATA%\CLEAR-B Overlay` (moved there from `IMAGINE Overlay` by the first start after the rename).

## How it works, and what it does to your game

The overlays are separate always-on-top windows, placed over the game by reading the game's
memory (read only). Nothing in the game is changed. The buff overlays only read. The mouse goes
through the overlays to the game; their gears and quick settings take the game's focus while
the cursor is on them, so the game doesn't see those clicks. Repair All
clicks the game's own buttons with the real mouse, exactly like you would, and stops if
anything doesn't react as expected.

Using automation may be against your server's rules. Check them before using Repair All.

## Development

```
py -3.14 -m unittest discover -s tests -v      run the tests
py -3.14 tools/build_exe.py                    build dist/CLEAR-B Overlay/ and the release zip
```

Code layout:

| Path | What |
|---|---|
| `run.pyw` | starts the app |
| `imagine_overlay/app.py` | the window, the clients, settings |
| `imagine_overlay/bundle.py` | loads and checks IMAGINATION's bundle |
| `imagine_overlay/buffs/` | status table, buff overlay, picker, icons, sounds |
| `imagine_overlay/repair/` | Repair All: the bot and its button |
| `imagine_overlay/updater.py` | update check and install from GitHub releases |
| `imagine_overlay/tray.py`, `theme.py`, `winutil.py`, `storage.py` | shared pieces |
| `tests/` | unit tests |
| `tools/` | shortcut and build scripts |

Versions follow [Semantic Versioning](https://semver.org); see [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE). CLEAR-B Overlay uses IMAGINATION's bot bundle at run time from IMAGINATION's own
install (IMAGINATION is also MIT-licensed); it doesn't include or redistribute it.
