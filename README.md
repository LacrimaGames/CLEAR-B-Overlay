# CLEAR-B Overlay

Overlays for the *Shin Megami Tensei: IMAGINE* client on private servers: your buffs, a
rotation bar, a target frame that shows what your target is casting, party frames and your
gear's durability over the game; a Dungeon Guide with maps that follows you, the number of enemies left
in your room, a Quest Tracker, Digitalize Info, callouts for dangerous casts and a focus target, a death recap; a dashboard for each of your
characters, with its demon; a Repair All button, Auto mixing, a teleport window, bazaar prices with a
wishlist, a Run Log, a Fusion Helper and an Item Lookup. One window for all your open clients.

<img src="docs/images/app-dashboard.png" width="700" alt="The app on its Dashboard tab">

The pictures here show a character called *Hero*, with made-up numbers.
The [guide](GUIDE.md) explains every setting in detail.

- [Dashboard](#dashboard)
- [Buffs](#buffs)
- [Hotkeys](#hotkeys)
- [Overlays](#overlays): [buff list](#buff-list), [rotation bar](#rotation-bar),
  [target frame](#target-frame), [target marker](#target-marker), [party frames](#party-frames),
  [death recap and bag space](#death-recap-and-bag-space)
- [Repair](#repair)
- [Auto mixing](#auto-mixing)
- [Teleport Window](#teleport-window)
- [Material Tank and Gear Swapper](#material-tank-and-gear-swapper)
- [Bazaar](#bazaar): [Bazaar Checker](#bazaar), prices on hover, Wishlist
- [Run Log, Fusion Helper and Item Lookup](#run-log-fusion-helper-and-item-lookup)
- [Dungeon Guide and Quest Tracker](#dungeon-guide-and-quest-tracker)
- [Digitalize Info](#digitalize-info)
- [Callouts and focus target](#callouts-and-focus-target)
- [UI Fixer](#ui-fixer)
- [Help in the app](#help-in-the-app)
- [Settings and themes](#settings-and-themes)
- [Plugins](#plugins)
- [Languages](#languages)

## Dashboard

Each character at a glance, on the first tab:

- **The character**: its picture, name, level and classes. **Refresh Picture** lets you pose
  first: turn your character in the game's Information window, then press **Take Picture**
  under it. **Change Classes** picks the character's classes again, for instance after
  switching builds.
- **Its demon**, moving: **Record Demon** records your summoned demon from its Information
  window (8 seconds, the smoothest loop kept) and plays it on the banner. **Demon layout**
  (Settings) arranges the two: *Beside you*, *Guardian*, *Close-up*, *On the right side*,
  *Back to back* or *Spirit*.
- **Tracked buffs**: the long buffs in the buff list on the left, the short ones on the rotation
  bar on the right.

## Buffs

<img src="docs/images/app-buffs.png" width="700" alt="The Buffs tab inside the Overlays tab">

The Buffs tab inside the Overlays tab (after General).

- **Tracked buffs** lists what the overlays watch for you, and for your partner.
  - *Bar* marks a buff on the rotation bar (*bar + list* on both).
  - *Reminder* marks one that stays on the list as *missing* while it is off.
  - **Choose Buffs** picks them: any buff, debuff or ailment the game has, for you, your
    partner, your party and your target. *Where* puts a buff on the rotation bar, in the list,
    or on both.
- Your **classes** add their buffs by themselves. With Combat Overlays on (Plugins), every
  character picks at least one class the first time it shows up.
- **Countdown sounds**: give a buff a sound of its own (the ♪ by it) and its last 5 seconds count
  down: once at 5, twice at 4, ... five times at 1.
- **Sounds**: a chime when a watched buff runs low, and another when it ends (your own WAV
  files if you like). Buffs that last a minute or less never play one. **System sounds** instead
  of the app's chimes, if you like.
- **All overlays off** (Overlays, General, or the tray icon), with or without the sounds.

## Hotkeys

The Hotkeys tab. They are off at first: tick **Enable hotkeys for CLEAR-B** there, and they work
while the game is in front. Each can be changed:

| Key | What it does |
|---|---|
| Ctrl+H | hide / show all overlays |
| Ctrl+M | mute / unmute the app's sounds |
| Ctrl+U | unlock / lock the overlays |
| Ctrl+K | restore durability with Repair Kits |
| Ctrl+F | HP Focus on / off |
| Ctrl+T | focus target: your target / clear it |
| Ctrl+R | start / stop a farming run (Run Log) |
| Ctrl+J | show / hide the Fusion Helper over the game |
| Ctrl+I | show / hide the Item Lookup over the game |
| Ctrl+O | open the item you hover over in the app's Item Lookup |
| Ctrl+F1 to F12 | teleport to your favourite 1 to 12 |
| (none at first) | show / hide the app's window; equip gear set 1 to 8 |

A plugin that is off has no hotkeys.

## Overlays

<img src="docs/images/app-overlays.png" width="700" alt="The Overlays tab, Buff List, with its live preview">

The overlays are displayed over the game window while it is in front, and hide while you talk
to an NPC, have a store open or trade. Your clicks go through them to the game. Each has a ⚙
with quick settings (what it shows, its size). To move or rearrange them, tick **Unlock this
character's overlays to drag them** (General).

The Overlays tab has a tab for each overlay, with its settings and a **live preview** of it:
made-up buffs in every state (running, running low, about to end, off), drawn exactly as the
overlay draws them in the game, changing as you change a setting. For each overlay you also
choose **what happens to inactive buffs**: Dimmed, Hide, or Reminders (only the ones ticked
*Remind*).

### Buff List

<img src="docs/images/overlay-buff-list.png" alt="The buff list">

Your longer buffs with the game's own icons and the time left. The bar behind a buff drains as
it runs out; it turns orange when the buff runs low and red, blinking, near the end: **Show a warning at or below** (5 minutes) and **Blink at or below** (60 seconds), each with a colour picker
for its colour, on every overlay. Buffs without a timer come last, under **TOGGLE BUFFS**, and
*missing* (a reminder) is one that is off. **Show toggle buffs** adds your switch
skills that are on (Radiant Hands, Lord of Armor, bullet modes...) as icons at the end. A
debuff has a red frame round its icon. The full duration of a buff is learned the first time
it is put on while the app runs; until then the bar is a thin grey line.

### Rotation Bar

<img src="docs/images/overlay-rotation-bar.png" alt="The rotation bar">

Short buffs as big icons near the middle of the screen, with a countdown under each: the ones
you recast in a fight. A buff turns red in its last seconds and is greyed out while it is off
if needed. This is especially useful for classes that need to keep up many short term buffs
inside their rotation. Which buffs go here: the classes' rotation buffs, anything that lasts
no longer than the setting *Treat buffs lasting up to this many seconds as rotation buffs*, and whatever you
move here in Choose buffs (*Where*: bar, list, or both).

**Skill cooldowns**: pick skills (Rotation Bar tab, **Add Skills…**) and they show in a row of
their own with the time until they're ready again, read straight from the game, so your cooldown
reduction is already counted.

### Target Frame

<img src="docs/images/overlay-target-frame.png" alt="The target frame">

Your target's name, HP and every effect on it, with the seconds left; hover an effect to see
what it does. With it: what the target reflects (red, ↩) or drains (purple, ♥), then its
strongest weaknesses with the damage they take (green outline). Three **styles**: **Slim bar**
(the default: name, affinities and HP % on one line over a wide HP bar), **Cast on top**, and
**Minimal** (a red edge while a cast is aimed at you). **Show buff and debuff names** lists the effects
one per line.

**Show your distance to the target**: *↔ 38* by its HP percent, green within a range you set and
red past it (the focus target's too).

**Show enemy cast bars**: *▶ Bufudyne (Ice ×150) → you* over a bar that fills until the
skill lands, with about how much it did to you before and the seconds left. The cast is looked
at about 30 times a second, so even a short one shows from its start.

<img src="docs/images/overlay-target-cast.png" alt="The target frame with an enemy casting Ice Breath at you">

### Target Marker

<img src="docs/images/overlay-target-marker.png" alt="The Target Marker's three styles on a demon in a crowd">

Marks your target in-game so you can see it in a crowd or behind damage numbers. Choose one of three styles: a
**ring** at its feet with an arrow over its head, **corners** around it, or a **nameplate** with its distance and HP.
When your target is out of view, an arrow at the edge of the game window points to it. You can also choose a colour and
a size. The marker appears on enemies only and does not block your clicks. With Skill Range or Skill Colours, skills
can also appear under your target. This is a separate plugin.

### Skill Range

Marks skills that cannot reach your target. A dark red cover shows how much closer you need to be. It works on the
game's skill bar and on the skills you track on the Rotation Bar. Your demon's skills are measured from your demon. The
app uses the same rule as the game: it includes the size of the demon and the range that Extended Scope adds. It also
takes your running speed into account. Rolling Guard is not marked, because it dashes to your target. You can turn off
each part. This is a separate plugin.

### Skill Colours

Colours your skills by how your target reacts to them: green for weak, yellow for resist, blue for null or absorb, and
red for reflect. Skills without a colour do normal damage. The colours appear on the game's skill bar, on your demon's
skills, on the Rotation Bar, and on the skills under your target. Choose one of three styles and your own colours. This
is a separate plugin.

### Party Frames

<img src="docs/images/overlay-party-frames.png" alt="The party frames">

Your party members and their demons, with the buffs you keep up on them (greyed when they are
off). **Merge the SMT party window into the overlay** (on by default): no window of its own, but a
strip under each member's row in the game's own party list, with their buffs and, beside them,
their demon's name, HP and buffs. You click names there to target your party, as always (with a
skill queued, too): the app clicks nothing. Untick it for the party frames' own window with HP
and MP bars. **Highlight debuffs on party members** adds every debuff they carry, in a row of
its own (on by default for the support classes). **Enable HP Focus** puts each member's HP in
big numbers over their row in the game's list.

### Game Clock

The time in the game, the Moon and the server's time on the game's own compass: as a card under
it with how long until the next Full Moon and New Moon, as a strip under it, or in its title bar.

### Death Recap and bag space

- **Death Recap**: when you die, a box over the game says what hit you in your last 5
  seconds: who and which skill (with its element), the damage, your HP after each hit, heals in
  green, and how far you were from what killed you. Only your own deaths.
- **Bag Space**: a small badge, *Bag 41 / 50  9 free*, orange with a chime when a few slots are
  left, red and blinking when the bag is full.
- **Supplies running low**: pick the items you never want to run out of (repair kits, revival
  items...) and how many to carry; a badge lists what's short, and entering a dungeon with too
  few shows a banner.
- **A party member died**: their party frame pulses red with *DOWN*, a banner says who, and a
  ping plays once per death. For healers and supports. It requires the Party Overlay.

## Repair

<img src="docs/images/app-repair.png" width="700" alt="Tools, Repair">

<img src="docs/images/repair-all-button.png" alt="The Repair All button">

- **Equipment Durability** (**Enable the Equipment Durability overlay**, Tools, Repair): an overlay line
  like the game's own, *Equipment Durability (75%)*. Its + lists every item with a durability,
  worst first, and **Restore durability with Repair Kits** uses your kits right away. A piece
  that gets low makes the line blink red, *Warning: Grid Top at 7 / 30*; when, you set in the
  Repair tool, by the piece's maximum (up to 15, 16-25, 26-40, 41+).
- **Repair All**: a button next to *Repair* in any repair window, drawn like the game's own. It
  repairs every item the window offers, one by one, checks each payment, and stops once it has
  spent **Spending limit per run** (Macca). **Close the repair window when finished** closes it
  when done. **Repair only items that have reached their durability warning threshold** leaves the rest.
- **Repair Kits**: a failed repair point lowers an item's maximum durability, and repair kits
  restore. After Repair All, once the repair window is closed, if you hold kits, a small
  window asks whether to use them now.

  <img src="docs/images/repair-kits-popup.png" alt="The repair kits popup">

  **OK** opens the inventory and uses kits on the items that lost durability, until none is
  left, the kits run out, or the most per run is reached. Repair Kits come first; *Repair Tool
  (Hyper)* only when ticked. The durability list's **Restore durability with Repair Kits** starts
  the same run whenever you like.

## Auto mixing

<img src="docs/images/app-mixing.png" width="700" alt="Tools, Auto Mixing, part way through a run">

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

- **+ Learn a Recipe** adds one from a single test mix. It shows your inventory as the game
  draws it: *1* and *2* are the slots to fill (green when they hold enough, red when not, with
  the items' own icons), *+* the free slot the new item lands in, and for the same item twice,
  *S* the slot the split stack goes to.

  | Two different items | The same item twice |
  | --- | --- |
  | <img src="docs/images/mixing-learn-different.png" width="330" alt="Learn a recipe with two different items"> | <img src="docs/images/mixing-learn-same.png" width="330" alt="Learn a recipe with the same item twice"> |

## Teleport Window

<img src="docs/images/overlay-teleport-window.png" width="700" alt="The teleport window over the game">

Every Ariadne's Thread destination in one large window. It opens as soon as you use your Thread or
the Ariadne skill; a click on a place finds it in the game's list, double-clicks it and confirms, in
about two seconds.

- **Three styles**: the game's groups with big pictures, everything at once, or your favourites
  first. With a search box, and a size to fit your game window.
- **Favourites**: the **★** on a place keeps it; Ctrl+F1 to F12 warp to the first twelve without
  opening anything yourself. For those, the app uses an Ariadne's Thread from your inventory, or, if
  you have the Ariadne skill (from Diaspora), presses the key you put it on: click **Set Key** and
  press it (remapped keys work). With no Thread, or an expired one, it plays a "failed" sound and a
  popup says so.
- **Your own list**: once a character has warped with the app, it shows that character's own
  destinations: how far you are in the story decides which places it has.
- **Pictures** of the places people go to most; the others show their initials. Give any favourite
  your own: **Add Image** (a PNG or GIF) or **Screenshot** (Windows' screen snip opens: draw a
  box around what you want).

<img src="docs/images/app-teleport.png" width="700" alt="Tools, Teleporter">

## Material Tank and Gear Swapper

- **Material Tank Lookup**: a search box on the game's Material Tank tells on which page an
  item is, and how many you have. **Store in Tank**: a button under your inventory stores the
  stacks you tick in the Material Tank.
- **Gear Swapper**: save what you wear as a set, and put a set on with one click (in the app, or
  on the gear sets bar over the game, each set with its own icon): from your bag, and from your
  depository boxes; missing pieces are skipped and named.

## Bazaar

- **Bazaar Checker**: beside your Bazaar Post, a Buying tab to look up any item and a Selling tab
  with your bazaar and inventory (and beside the Item Depository, with your boxes), each item
  with its median price; Check shows its sales and every listing on sale now, from
  new-moon-bazaars.link, and Map shows where a stall is on the game's own map, with you on it.

  | <img src="docs/images/bazaar-checker-listings.png" width="330" alt="An item's prices and what's on sale now"> | <img src="docs/images/bazaar-checker-map.png" width="330" alt="A stall on the map of Home III, with you on it"> |
  |:---:|:---:|
  | An item's prices, and what's on sale now | Where a stall is, and the way there |
- **Prices on hover**: beside another player's bazaar stall, the prices of the listing
  you hover over (what this stall asks, the median, the cheapest in another stall and where, with
  **Find Cheapest Stall** to see that stall on the map). In your bag, the depository or
  the Material Tank, a small label beside the window: the median of the item you hover over and
  what your stack is worth.
- **Wishlist**: items you're looking for, each with the most you'd pay. When one goes on sale at
  that price or less, a popup over the game says where, with the stall on the map.

## Run Log, Fusion Helper and Item Lookup

- **Run Log**: what each dungeon run or farming session brings in: the Macca, every drop at its
  usual bazaar price, the XP and the total per hour, in a small overlay while it runs, a summary
  when it ends, and a log with this week's totals. If you enter the same dungeon several times in one run, it
  also shows how many times you entered and how long each entry took on average.
- **Fusion Helper** (Tools): search a demon for every pair that fuses into it, your own
  pairs in green (from your COMP), or see what your demons make together; in the app, and over
  the game with Ctrl+J (once hotkeys are on). The rules come from MegaTen Player Tools (BABEL).
- **Item Lookup**: every item a ticket or voucher gives and the gear the dungeons drop, with its
  three slots (S1 the set and its bonus, S2 the stats, S3 the effects) and where it drops; search a
  stat in one slot or all, in the app, over the game with Ctrl+I (once hotkeys are on), or hover over
  an item or a ticket in a bazaar stall, another player's Analyze window or (once turned on) your
  bag and boxes, with the SIs, tarot and soul stone it has; save an analysed player's gear. From
  the community spreadsheets *SnowSheet: New Moon Gear Reference* (by Darkpawra) and
  *DataTickets*.

## Dungeon Guide and Quest Tracker

- **Dungeon Guide**: opens in-game when you enter a dungeon and closes when you leave it. At first, only its header
  shows: select the four arrows in it to open the large guide, or the small screen to open the small guide, or choose
  in the settings how it opens. It shows a map of the
  floor with your position and the enemies that are still alive. In 85 dungeons, it also shows the locations of
  the current step on the map, and a list of steps that follows you automatically. The small guide
  shows only your room and the current step. The other tabs
  list each boss and enemy with its affinities, the drops with their chances, route pictures that players made,
  and your own notes. Create your own guide under Tools, Dungeon Guide, floor by floor, and share it with Import
  and Export.
- **Enemy Tracker**: helps you find enemies that the game does not show on low graphics settings: how many are still
  alive in your dungeon room, which wave it is, and which door opens when the room is clear. A small map shows where they are, and an arrow points to the last ones. Allies who fight
  on your side are not counted.
- **Quest Tracker**: your quests in progress over the game, those with something to do where
  you are first. Click one for its current step: your kill counts, who to talk to and where,
  the answers to pick.

They only read where you are, which enemies are near you, and which quests you have. They never click anything.

## Digitalize Info

Hover over a demon in the game's DIGITALIZE SYSTEM window: a panel under it shows the demon's
family, alignment and level, your level in its family, whether you can digitalize with it or
what's missing, and how long it would last, with your assists, your gear's Digitalize Duration
(read from what you wear) and your Beef Bowl.

## Callouts and focus target

- **Callouts** (Tools), like Cactbot in FFXIV: a sound and a big banner over the game when an
  enemy begins a dangerous cast, when an enemy you wait for appears, or while you stand too close
  to one. A cast's banner counts down to when it lands and says how far you are from the caster.
  It comes with Inside Abaddon's (Sol Niger, Black Sun, Alciel, Belphegor, Baphomet, Beelzebub
  and Mot appearing, Too close to Abaddon...), for there only; add your own from the casts it has
  seen, for one dungeon or anywhere.
- **Focus Target**: **Ctrl+T** (once hotkeys are on) keeps your target in a frame of its own, with
  its HP, effects and cast bar, while you target something else.

Both only read the game.

## UI Fixer

A client crash can reset your Item Depository boxes' names and window colors. Tools, UI Fixer
keeps each box's name and R, G, B color; **Fix Names and Colours** puts them back (open the Item
Depository List first): each box is opened, its Settings window too, the name and color are
changed where they differ, and saved. **Read From Game** fills the names in from the list.

## Help in the app

- **Every tool has a preview**: each tool's page has a preview of it, like the overlays'
  (the Item Lookup's shows what you pick instead).
- **This is new:** after an update, the app walks you through what's new, pulsing each new setting
  where it is. It waits until a new character has picked its class.
- **When a feature stops, it says why**: the Gear Swapper, Repair All, the repair kits, Auto mixing,
  the Teleporter, Store in Tank and the UI Fixer show a popup over the game with what went wrong in
  plain words and the one thing to do about it (*Drag that box (or your inventory) a little so the
  box's title bar is free*). Settings, When a feature stops, turns them off.

## Settings and themes

<img src="docs/images/app-settings.png" width="700" alt="The Settings tab">

- **Start minimized to the system tray** and **Check for updates at startup**. Either way the app also looks
  quietly every hour: when a newer version is out, **Check for Updates** (under the version number)
  pulses and reads *Update Ready*.
- **Dashboard theme**: nine looks for the Dashboard, most of them after the game's own places. The
  app's small windows (pickers, quick settings, questions, Learn a recipe...) follow it, and the
  overlays in the game can too (their warnings keep their colours).
- **Enable colour-blind mode**: letter tags on every buff icon (some of the game's icons differ only in
  colour) and warning colours that stay apart for every kind of colour blindness.
- **Report a Bug**: a new issue on GitHub, its layout filled in.
- **Create Debug Report**: when something is wrong, a short walk-through records it while you
  make it happen, then saves a zip with your description on your Desktop, with no names in it.
  Report it on GitHub (a new issue opens with your description filled in; you attach the zip),
  or send it to Lacrima on Discord (*.lacrima*). Nothing is sent by the app.
- **Send Feedback**: on GitHub, or to Lacrima on Discord.

| Digitalize | Compendium |
|---|---|
| ![Digitalize](docs/images/dashboard-digitalize.png) | ![Compendium](docs/images/dashboard-compendium.png) |
| **Golden Ark Casino** | **Ruined Tokyo** |
| ![Golden Ark Casino](docs/images/dashboard-casino.png) | ![Ruined Tokyo](docs/images/dashboard-tokyo.png) |
| **Clean CLEAR-B** | |
| ![Clean CLEAR-B](docs/images/dashboard-clean.png) | |

Also *Club Horai*, *Church of the Messiah*, *Gaian Temple* and *Protopia* (no pictures here yet).

## Plugins

Use only what you need: the Plugins tab turns each group of features on or off (Combat Overlays,
Target Marker, Skill Range, Skill Colours, Enemy Tracker, Bag and Supplies, Combat Alerts, Death Recap, Game Clock, Bazaar Checker, Gear Maintainer, Item Lookup, Dungeon Guide, Quest Tracker, Run
Log, Teleporter, Auto Mixing, Material Tank, Fusion Helper, Digitalize Info). One that's off has
no tab, no hotkeys and reads nothing from the game; its settings are kept for when you turn it on
again. The Dashboard, Settings, Hotkeys, item protection, languages and updates are always on.

- Your ticks wait for **Apply Now**, which restarts the app; **Undo All** drops them.
- The first start asks once, with what you already use ticked.
- A plugin you turn on shows a short guide (after a new character has picked its class);
  **Show Guide** on its card shows it again.

## Languages

The app's windows and overlays in English, Spanish or Portuguese (Settings, Language). The app
offers to restart in the new language, or uses it the next time it starts.

Game names stay as the game shows them, and so do the names of the app's tabs and tools
(Dashboard, Overlays, Tools, Hotkeys, Plugins, Auto Mixing...). The Settings tab becomes
*Configuración* / *Configurações* and Language *Idioma*: to switch back to English, open
Configuración › Idioma (Configurações › Idioma).

Translations are welcome: ask Lacrima on Discord (*.lacrima*) for the CSV with every text to
translate; `tools/import_translations.py` turns the filled-in CSV into the app's language files.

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

Settings, learned buff durations, what enemy skills did to you, and the log are kept in
`%LOCALAPPDATA%\CLEAR-B Overlay` (moved there from `IMAGINE Overlay` by the first start after the rename).

## How it works, and what it does to your game

- **It only reads the game.** The overlays are separate always-on-top windows. Everything they
  show (buffs, target and what it's casting, party, durability, the callouts) is read from the game's memory
  with read-only access, and skill names from the game's own data files. Nothing is written to the game, injected into it, or sent to its server.
- **The mouse.** Clicks go through the overlays to the game. Their gears and quick settings take
  the game's focus while the cursor is on them, so the game doesn't also see those clicks, and
  give it back when the cursor leaves.
- **Repair All**, **Auto mixing**, the **Teleporter**, the **Gear Swapper**, **Store in Tank** and the
  **UI Fixer** are the only things that act in the game: they click the game's own buttons with
  the real mouse, like you would, and stop if anything doesn't react as expected (moving
  the mouse while it works stops it too: it never clicks anything but the button it aims at). Using
  automation may be against your server's rules; check them before using it.
- **Never dropped, never sold.** It can't drag an item out of your inventory (which drops it)
  or sell anything: every action goes through `imagine_overlay/safety.py`, which only lets
  through clicks inside the repair and repair-kit windows and using repair kits (also when you
  start them from the durability list), and, for Auto
  mixing, clicks in the mix window, the PC menu, the Split window and the Taurine Drink vendor's
  windows, his Buy, and in the inventory only selecting a stack and pressing Split and Item Mix
  (never Drop); for the Teleporter, using an Ariadne's Thread (no other item), clicks and
  mouse-wheel turns in the Choose Destination window, Yes in the game's warp question only when it
  names the place picked, and the one key you set for the Ariadne skill; for the UI Fixer, a box's
  Settings button, its Settings window's name box, color sliders, Save and Close (never Reset or
  Take Out), and keys only into that name box while it has the text cursor; for the Gear Swapper,
  double-clicking a bag slot that holds a piece of the set, and in the Item Depository a box's
  row, the list's Open button, a box's or the list's ×, double-clicking a box's piece, and
  pressing on a box's piece and letting go on a bag slot (never pressing inside the inventory);
  for Store in Tank, double-clicking a bag stack the Material Tank takes (never a repair kit or an
  Ariadne's Thread). The tests check that no other way exists.
- **If the game ever asks to discard an item while the app is doing something**, on any
  client, everything the app does in the games stops at once: no click, key or wheel turn of the app's goes out, the mouse pointer
  moves off the question, an alarm plays and a red window says *Discard confirmation window
  detected. To protect your items, every function has been stopped.* The app never answers the
  question; answer it in the game, then press OK in that window. Every action checks for the
  question right before it reaches the game (`safety.py`), and the app also looks about four
  times a second while a feature runs and for 5 seconds after its last action. A question you
  open yourself while the app is idle is left to you. The red window and the alarm can be turned
  off (Settings, Item protection); the stop itself can't.
- **Two active characters.** Only two characters may be logged in at once: three clients or
  characters at the same time is against the community guidelines and may lead to bans. So the app
  keeps up to four characters, and you choose which two are active; the others are locked (no
  overlays or features, settings unchanged) until you swap them in. A third game client brings a
  warning ([guide](GUIDE.md#character-slots)).
- **Nothing about you leaves your PC.** The only network access is the update check, which asks
  GitHub for this repository's latest release (and, if you agree, downloads it, checking its
  SHA-256); while a price panel shows or your wishlist has items, the bazaar prices from
  new-moon-bazaars.link (only when they changed); and once a week, the tarot and soul stone names
  from new-moon-bazaars.link. Settings, learned durations, what enemy skills did to you, your own teleport
  pictures, and the log stay in `%LOCALAPPDATA%\CLEAR-B Overlay`.

## Development

```
py -3.14 -m unittest discover -s tests -v      run the tests
py -3.14 tools/build_exe.py                    build dist/CLEAR-B Overlay/ and the release zip
```

The tests open their windows on a desktop of their own (nothing shows on the screen), play no
sound and use a temporary data folder (`tests/quiet.py`); set `CLEARB_TESTS_ON_SCREEN=1` to see
the windows while debugging one.

Code layout:

| Path | What |
|---|---|
| `run.pyw` | starts the app |
| `imagine_overlay/app.py` | the window and its tabs, the clients, settings |
| `imagine_overlay/bundle.py` | loads and checks IMAGINATION's bundle |
| `imagine_overlay/world.py` | reads the target, the party and the character's level from the game |
| `imagine_overlay/memscan.py` | looking through the game's memory (read-only), shared by every search |
| `imagine_overlay/enemy_casts.py` | what the target is casting: the game's skill file, cast times and damage learned |
| `imagine_overlay/dashboard.py`, `portrait.py` | the Dashboard tab and its themes; the character's picture |
| `imagine_overlay/affinities.py` | enemies' affinities from the game's demon data |
| `imagine_overlay/safety.py` | what the program may do in the game (never drop, never sell) |
| `imagine_overlay/debug.py`, `debug_wizard.py` | the debug log: its zip, and the window that makes it |
| `imagine_overlay/buffs/` | status table, buff list and rotation bar, presets and classes, picker, icons, sounds |
| `imagine_overlay/overlays/` | the base of the floating overlays; target and party frames; the Target Marker (`marker.py`); Skill Range and Skill Colours (`skill_range.py`); Enemy Tracker (`enemies_left.py`) |
| `imagine_overlay/reach.py` | which of your skills reach your target: the game's own rule, and what is on its skill bar |
| `imagine_overlay/rooms.py` | the enemies in your dungeon room, its waves, and what opens its door |
| `imagine_overlay/guides/` | the Dungeon Guide: its window, BABEL's maps and steps, and your own guides |
| `imagine_overlay/repair/` | Repair All: the bot, its button, and repair kits |
| `imagine_overlay/mixer/` | Auto mixing: the mixing itself, and its tab |
| `imagine_overlay/teleport/` | the Teleporter: the destinations and their pictures, the warp, the window and its tab |
| `imagine_overlay/game_clock.py`, `overlays/clock.py` | the time in the game, the Moon and the server's time, on the game's compass |
| `imagine_overlay/plugins.py`, `plugins_page.py` | the plugins, their guides, and the Plugins tab |
| `imagine_overlay/item_lookup.py`, `analyze.py` | the Item Lookup, and reading another player's Analyze window |
| `imagine_overlay/i18n.py`, `assets/lang/` | languages: the translation at display time, and the language files |
| `imagine_overlay/problems.py` | the popups that say why a feature stopped |
| `imagine_overlay/popups.py` | the small windows in the Dashboard theme's colours |
| `imagine_overlay/updater.py` | update check and install from GitHub releases |
| `imagine_overlay/tray.py`, `theme.py`, `winutil.py`, `storage.py` | shared pieces |
| `assets/` | the logo and the icon made from it |
| `tests/` | unit tests |
| `tools/` | build, icon and shortcut scripts; `make_place_icons.py` makes the places' pictures; `import_translations.py` and `deepl_files.py` for the language files |

Versions follow [Semantic Versioning](https://semver.org); see [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE). CLEAR-B Overlay uses IMAGINATION's bot bundle at run time from IMAGINATION's own
install (IMAGINATION is also MIT-licensed); it doesn't include or redistribute it.

The Dungeon Guide's dungeon data (maps, steps, mechanics, enemies, affinities, drops), the rooms and waves of
Enemy Tracker, and the Quest Tracker's quest steps
(and the Item Lookup's tarot and soul stone effects)
come from [BABEL (MegaTen Player Tools)](https://github.com/carlosrijo/megaten-player-tools) by Rubito,
used with their permission under the MIT licence ([assets/megaten/LICENSE.txt](assets/megaten/LICENSE.txt));
the quest reading is ported from it too. The maps of the floors that BABEL does not have are made from the
game's own map files ([tools/make_floor_maps.py](tools/make_floor_maps.py)).

The Item Lookup's items come from the community spreadsheets *SnowSheet: New Moon Gear Reference*
by Darkpawra and *DataTickets*. Bazaar prices and the tarot and soul stone names come from
[new-moon-bazaars.link](https://new-moon-bazaars.link).
