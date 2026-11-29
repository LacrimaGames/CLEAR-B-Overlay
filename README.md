# CLEAR-B Overlay

Overlays for the *Shin Megami Tensei: IMAGINE* client on private servers: your buffs, a
rotation bar, target and party frames, a DPS meter and your gear's durability over the game,
a dashboard for each of your characters, a Repair All button, Auto mixing and a teleport hotbar. One window for all your open clients.

<img src="docs/images/app-dashboard.png" width="700" alt="The app on its Dashboard tab">

The pictures here show a character called *Hero*; the numbers come from real play.
The [guide](GUIDE.md) explains every setting in detail.

- [Dashboard](#dashboard)
- [Buffs](#buffs)
- [Overlays](#overlays): [buff list](#buff-list), [rotation bar](#rotation-bar),
  [target frame](#target-frame), [party frames](#party-frames)
- [DPS meter](#dps-meter)
- [Repair](#repair)
- [Auto mixing](#auto-mixing)
- [Teleport hotbar](#teleport-hotbar)
- [Settings and themes](#settings-and-themes)

## Dashboard

Each character at a glance, on the first tab:

- **The character**: its picture, name, level and classes. **Refresh picture** tells you what
  to open, and **Change classes** picks the character's classes again, for instance after
  switching builds.
- **Top 3 parses**: your three best fights on every dungeon and boss, with their DPS, rank,
  biggest hit, biggest hit total (one attack with its Technical Attack and Pursuit added up),
  clear time and date: first a podium of your three best across all of them (gold, silver,
  bronze), then each dungeon and boss on one row with its #1; click a row to open its #1 to #3. They stay until a better parse beats one; **Forget
  top 3** clears them.
- **Watched buffs**: the long buffs in the buff list on the left, the short ones on the rotation
  bar on the right.

## Buffs

<img src="docs/images/app-buffs.png" width="700" alt="The Buffs tab">

- **Watched buffs** lists what the overlays watch for you, and for your partner.
  - *Bar* marks a buff on the rotation bar.
  - *Reminder* marks one that stays on the list as *missing* while it is off.
  - **Choose buffs** picks them: any buff, debuff or ailment the game has, for you, your
    partner, and your party.
- Your **classes** add their buffs by themselves. Every character picks at least one class the
  first time it shows up.
- **Orange below** and **Red and blinking below**: when a buff counts as running low, and as
  nearly gone, the buff starts to blink and changes colors accordingly.
- **Sounds**: a chime when a watched buff runs low, and another when it ends (your own WAV
  files if you like). Buffs that last a minute or less never play one.

## Overlays

<img src="docs/images/app-overlays.png" width="700" alt="The Overlays tab">

The overlays are displayed over the game window while it is in front, and hide while you talk
to an NPC, have a store open or trade. Your clicks go through them to the game. Each has a ⚙ in
its header with quick settings (what it shows, its size). To move or rearrange them, tick
**Unlock this character's overlays to drag them**. For each overlay you also choose what
happens to watched buffs that are off: show them greyed out, hide them, or show only the
reminders.

### Buff list

<img src="docs/images/overlay-buff-list.png" alt="The buff list">

Your longer buffs with the game's own icons and the time left. The bar behind a buff drains as
it runs out; it turns orange when the buff runs low and red, blinking, near the end. *on* is a
buff without a timer, and *missing* (a reminder) one that is off. A debuff has a red frame
round its icon. The full duration of a buff is learned the first time it is put on while the
app runs; until then the bar is a thin grey line.

### Rotation bar

<img src="docs/images/overlay-rotation-bar.png" alt="The rotation bar">

Short buffs as big icons near the middle of the screen, with a countdown under each: the ones
you recast in a fight. A buff turns red in its last seconds and is greyed out while it is off
if needed. This is especially useful for classes that need to keep up many short term buffs
inside their rotation. Which buffs go here: the classes' rotation buffs, anything that lasts
no longer than the setting *Also buffs up to (seconds)*, and whatever you move here in Choose
buffs.

### Target frame

<img src="docs/images/overlay-target-frame.png" alt="The target frame">

Your target's name, HP and every effect on it, with the seconds left; hover an effect to see
what it does. Under the HP bar: It will always show what the target reflects (red, ↩) or
drains (purple, ♥), then its strongest weaknesses with the damage they take (green outline).

### Party frames

<img src="docs/images/overlay-party-frames.png" alt="The party frames">

Your party members and their demons, with HP, MP and the buffs you keep up on them (greyed
when they are off). **Also every debuff on them** adds every debuff they carry, framed in red
(on by default for the support classes).

## DPS meter

<img src="docs/images/app-dps.png" width="700" alt="The DPS meter tab with a dungeon run and its graph">

Your own damage and your demon's, read from the game's damage log.

> **It will never measure your party members' DPS.** That is on purpose: a meter that shows everyone's numbers breeds conflict and toxic behaviour in groups. This one is a tool for you: to measure yourself, to improve, and to compete, if you like that sort of thing, with parses you choose to share.

Fight time is counted like ACT: the clock runs while damage comes in and stops after a
few seconds without any (**Fight clock stops after**), so pauses don't pull your DPS down.

<img src="docs/images/overlay-dps-meter.png" alt="The DPS meter overlay">

- **The overlay** shows the fight's DPS, its time, your damage split into Hits, Technical
  Attack and Pursuit, your demon's damage, a DPS curve, the targets, and your best on this
  dungeon or boss.
- **Your demon's damage**: *Separate* (its own line and DPS) or *Included in mine*.
- **New fight after**: seconds without damage that end a fight. A fight also ends on a zone
  change and once no enemy you hit is left alive (both can be switched off).
- **Dungeons** are one fight from your first hit until the boss's loot boxes appear, through
  all their areas, named after the dungeon: *2:44 Mound of Masakado cleared*. The walks between pulls
  don't count towards the DPS; the run's full time is shown too.
- **Fight history**: every finished fight, with its parts, targets and its DPS second by
  second (the dashed line is the average). *#1* to *#3* marks your top 3.
- **Ranks**: like FFLogs, each parse's percentile against parses players shared, on the same
  dungeon or boss, in FFLogs' colours. **Share parse** saves a fight as a file to send in for
  the rank table, without your character's name. (WiP).

## Repair

<img src="docs/images/app-repair.png" width="700" alt="The Repair tab">

<img src="docs/images/repair-all-button.png" alt="The Repair All button">

- **Equipment durability**: an overlay line like the game's own, *Equipment Durability (75%)*.
  Its ▾ lists every item with a durability, worst first. A piece that gets low makes the line
  blink red, *Warning: Grid Top at 7 / 30*; when, you set in the Repair tab (rings early, at
  a share of their maximum, the rest at a durability left).
- **Repair All**: a button next to *Repair* in any repair window, drawn like the game's own. It
  repairs every item the window offers, one by one, checks each payment, and stops once it has
  spent **Stop once it has spent (macca)**. **Close the repair window afterwards** closes it
  when done. **Only repair pieces at or below their warning** leaves the rest.
- **Repair kits**: a failed repair point lowers an item's maximum durability, and repair kits
  restore. After Repair All, once the repair window is closed, if you hold kits, a small
  window asks whether to use them now.

  <img src="docs/images/repair-kits-popup.png" alt="The repair kits popup">

  **OK** opens the inventory and uses kits on the items that lost durability, until none is
  left, the kits run out, or the most per run is reached. Repair Kits come first; *Repair Tool
  (Hyper)* only when ticked.

## Auto mixing

<img src="docs/images/app-mixing.png" width="700" alt="The Auto mixing tab, part way through a run">

Repeats an Item Mix recipe on the character picked on the left until the ingredients run out,
at about a second a mix: it opens Item Mix with the inventory's own **Item Mix** button (or PC →
Item Mix), puts the two ingredients in, mixes, and starts again.

- **Recipes**: Orb of Swiftness, Hustle Drink and Hyper Gemstone are built in. Below the recipe:
  how many mixes your inventory allows.
- **The same item twice** (4 + 4 Orb of Rapidity): one stack is enough. It splits it evenly with
  the inventory's **Split**, into the first free slot.
- **Hustle Drink** can buy the Taurine Drinks it needs, next to the Taurine Drink vendor, in
  rounds of up to 4000 (what one Buy takes): it mixes until they run out, then buys the next
  round. Before every Buy it checks the item, the price, the amount and the total. Hyper Gemstone
  says how many Precious Eggs to buy; it never buys them.
- While it mixes, a small bar over the game shows how far it is, and the character's other
  overlays hide. **Escape** stops it after the current mix.

  <img src="docs/images/mixing-progress-bar.png" alt="The bar over the game while it mixes">

- **+ Learn a recipe** adds one from a single test mix. It shows your inventory as the game
  draws it: *1* and *2* are the slots to fill (green when they hold enough, red when not, with
  the items' own icons), *+* the free slot the new item lands in, and for the same item twice,
  *S* the slot the split stack goes to.

  | Two different items | The same item twice |
  | --- | --- |
  | <img src="docs/images/mixing-learn-different.png" width="330" alt="Learn a recipe with two different items"> | <img src="docs/images/mixing-learn-same.png" width="330" alt="Learn a recipe with the same item twice"> |

## Teleport hotbar

<img src="docs/images/overlay-teleport-hotbar.png" alt="The teleport hotbar over the game">

Your favourite Ariadne's Thread destinations as buttons over the game. A click opens the Thread's
destination list, scrolls to the place, double-clicks it and confirms, in about two seconds.
Afterwards it can ask whether your other clients **follow** you there.

- **The Thread or the skill**: it uses an Ariadne's Thread from your inventory, or, if you have
  the Ariadne skill (from Diaspora), presses the skill-bar key you put it on. With no Thread, or
  an expired one, it plays a "failed" sound and says so in the hotbar's header.
- **Your own places**: the Teleport tab lists every destination by its group (Home III,
  Dungeons, Shibuya Field...), so the three *Terminal*s don't get mixed up; add the ones you
  want, in your order. Once a character has used the hotbar, the tab shows that character's own
  list: how far you are in the story decides which places it has.
- **Pictures** of the places people go to most; the others show their initials. Hover a button
  for the place's name. Its ⚙ sets the picture size and how many per row.

<img src="docs/images/app-teleport.png" width="700" alt="The Teleport tab">

## Settings and themes

<img src="docs/images/app-settings.png" width="700" alt="The Settings tab">

- **Start minimized to tray** and **Check for updates at start**.
- **Dashboard theme**: five looks for the Dashboard, two of them after the game's own windows. The
  overlays in the game can follow it too (their warnings keep their colours).
- **Colour-blind mode**: letter tags on every buff icon (some of the game's icons differ only in
  colour) and warning colours that stay apart for every kind of colour blindness.
- **Open an issue**: a new issue on GitHub, its layout filled in.
- **Create debug dump and send it**: when something is wrong, a short walk-through records it while you
  make it happen, then saves a zip with your description on your Desktop, with no names in it.
  Report it on GitHub (a new issue opens with your description filled in; you attach the zip),
  or send it to Lacrima on Discord (*.lacrima*). Nothing is sent by the app.
- **Send suggestions or feedback**: on GitHub, or to Lacrima on Discord.

| Digitalize | Compendium |
|---|---|
| ![Digitalize](docs/images/dashboard-digitalize.png) | ![Compendium](docs/images/dashboard-compendium.png) |
| **Golden Ark Casino** | **Ruined Tokyo** |
| ![Golden Ark Casino](docs/images/dashboard-casino.png) | ![Ruined Tokyo](docs/images/dashboard-tokyo.png) |
| **Clean CLEAR-B** | |
| ![Clean CLEAR-B](docs/images/dashboard-clean.png) | |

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
- **Repair All**, **Auto mixing** and the **teleport hotbar** are the only things that act in the game: they click the game's own buttons with
  the real mouse, like you would, and stop if anything doesn't react as expected (moving
  the mouse while it works stops it too: it never clicks anything but the button it aims at). Using
  automation may be against your server's rules; check them before using it.
- **Never dropped, never sold.** It can't drag an item out of your inventory (which drops it)
  or sell anything: every action goes through `imagine_overlay/safety.py`, which only lets
  through clicks inside the repair and repair-kit windows and using repair kits, and, for Auto
  mixing, clicks in the mix window, the PC menu, the Split window and the Taurine Drink vendor's
  windows, his Buy, and in the inventory only selecting a stack and pressing Split, Close and Item Mix
  (never Drop); for the teleport hotbar, using an Ariadne's Thread (no other item), clicks in the
  Choose Destination window, and the one skill-bar key you name. The tests check that no other
  way exists.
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
| `imagine_overlay/world.py` | reads the target, the party and the character's level from the game |
| `imagine_overlay/zones.py` | zone names (read from the game) and which zones are dungeons |
| `imagine_overlay/dashboard.py`, `portrait.py` | the Dashboard tab and its themes; the character's picture |
| `imagine_overlay/affinities.py` | enemies' affinities from the game's demon data |
| `imagine_overlay/safety.py` | what the program may do in the game (never drop, never sell) |
| `imagine_overlay/debug.py`, `debug_wizard.py` | the debug log: its zip, and the window that makes it |
| `imagine_overlay/buffs/` | status table, buff list and rotation bar, presets and classes, picker, icons, sounds |
| `imagine_overlay/overlays/` | the base of the floating overlays; target and party frames |
| `imagine_overlay/dps/` | DPS meter: damage log reader, fights and dungeon runs, overlay, history and its graph, top 3 records, ranks and their table, parse files |
| `imagine_overlay/repair/` | Repair All: the bot, its button, and repair kits |
| `imagine_overlay/mixer/` | Auto mixing: the mixing itself, and its tab |
| `imagine_overlay/updater.py` | update check and install from GitHub releases |
| `imagine_overlay/tray.py`, `theme.py`, `winutil.py`, `storage.py` | shared pieces |
| `assets/` | the logo and the icon made from it |
| `tests/` | unit tests |
| `tools/` | build, icon and shortcut scripts; `build_rankings.py` makes the rank table from parse files |

Versions follow [Semantic Versioning](https://semver.org); see [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE). CLEAR-B Overlay uses IMAGINATION's bot bundle at run time from IMAGINATION's own
install (IMAGINATION is also MIT-licensed); it doesn't include or redistribute it.
