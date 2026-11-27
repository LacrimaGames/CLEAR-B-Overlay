# CLEAR-B Overlay

Overlays for the *Shin Megami Tensei: IMAGINE* client on private servers.

- **Buff overlay**: the buffs you choose, for your character and your partner, with the
  game's own icons, their time left, and a bar that drains as they run out. A buff turns
  orange when it runs low, red and blinking near the end, and shows as *missing* when it isn't
  on at all. Optional sounds (your own WAV files too) when a buff runs low or ends.
- **Rotation bar**: short buffs as big icons with a countdown near the middle of the screen,
  glowing in their last seconds and greyed while off.
- **Target frame**: the target's name, HP and every effect on it, like an MMO's target frame;
  hover an effect to see what it does. It also shows what the target reflects or drains and
  its strongest weaknesses, from the game's own demon data.
- **Party frames**: your party members and their demons, with HP, MP and the buffs you keep up
  on them.
- **DPS meter**: your own and your demon's damage from the game's damage log, with fights,
  parts (Technical Attack, Pursuit, demon), a DPS curve, damage per target and best DPS
  (counted the WoW or the ACT way). Every fight is kept, with its graph, in the app's DPS tab.
- **Class presets**: pick your classes once per character, and their buffs are watched for
  you (and your demon, where the class is about it).
- **Repair All**: a button in the repair window that repairs every item the window offers,
  one by one, checking each payment; afterwards it offers to use repair kits to win back
  maximum durability.
- **Debug report**: one click saves a zip (logs, settings, what the app sees) to send in when
  something is wrong; nothing is sent by itself.
- One window for all your open clients, with separate settings per character, a tray icon,
  and an update check against this repository's releases.

New to it? The [guide](GUIDE.md) explains every setting: what You, Partner, Party and Target
mean, what Where and Remind do, and more.

## Requirements

- Windows 10 or 11.
- [IMAGINATION](https://github.com/tcadamson/IMAGINATION), installed and started once: CLEAR-B
  Overlay reads the game through IMAGINATION's bot bundle, and only loads the exact bundle
  IMAGINATION itself installed (checked by its SHA-256). It works with the game client version
  that IMAGINATION supports.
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

- **It only reads the game.** The overlays are separate always-on-top windows. Everything they
  show (buffs, target, party, the damage log) is read from the game's memory with read-only
  access. Nothing is written to the game, injected into it, or sent to its server.
- **The mouse.** Clicks go through the overlays to the game. Their gears and quick settings take
  the game's focus while the cursor is on them, so the game doesn't also see those clicks, and
  give it back when the cursor leaves.
- **Repair All** is the one thing that acts in the game: it clicks the game's own buttons with
  the real mouse, like you would, and stops if anything doesn't react as expected. Using
  automation may be against your server's rules; check them before using it.
- **Never dropped, never sold.** It can't drag an item out of your inventory (which drops it)
  or sell anything: every action goes through `imagine_overlay/safety.py`, which only lets
  through clicks inside the repair and repair-kit windows and using repair kits, and the tests
  check that no other way exists.
- **Nothing about you leaves your PC.** The only network access is the update check, which asks
  GitHub for this repository's latest release (and, if you agree, downloads it, checking its
  SHA-256). Settings, learned durations, the DPS history and the log stay in
  `%LOCALAPPDATA%\CLEAR-B Overlay`.

## Development

```
py -3.14 -m unittest discover -s tests -v      run the tests
py -3.14 tools/build_exe.py                    build dist/CLEAR-B Overlay/ and the release zip
```

Code layout:

| Path | What |
|---|---|
| `run.pyw` | starts the app |
| `imagine_overlay/app.py` | the window and its tabs, the clients, settings |
| `imagine_overlay/bundle.py` | loads and checks IMAGINATION's bundle |
| `imagine_overlay/world.py` | reads the target and the party from the game |
| `imagine_overlay/affinities.py` | enemies' affinities from the game's demon data |
| `imagine_overlay/safety.py` | what the program may do in the game (never drop, never sell) |
| `imagine_overlay/debug.py` | the debug report |
| `imagine_overlay/buffs/` | status table, buff list and rotation bar, presets and classes, picker, icons, sounds |
| `imagine_overlay/overlays/` | the base of the floating overlays; target and party frames |
| `imagine_overlay/dps/` | DPS meter: damage log reader, fights, overlay, history and its graph |
| `imagine_overlay/repair/` | Repair All: the bot, its button, and repair kits |
| `imagine_overlay/updater.py` | update check and install from GitHub releases |
| `imagine_overlay/tray.py`, `theme.py`, `winutil.py`, `storage.py` | shared pieces |
| `assets/` | the logo and the icon made from it |
| `tests/` | unit tests |
| `tools/` | build, icon and shortcut scripts |

Versions follow [Semantic Versioning](https://semver.org); see [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE). CLEAR-B Overlay uses IMAGINATION's bot bundle at run time from IMAGINATION's own
install (IMAGINATION is also MIT-licensed); it doesn't include or redistribute it.
