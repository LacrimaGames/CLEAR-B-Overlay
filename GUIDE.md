# CLEAR-B Overlay guide

What every part of CLEAR-B Overlay does, and what each setting means. If you only read one part,
read [The words](#the-words): You, Partner, Party, Target, Where and Remind come up everywhere.

- [Getting started](#getting-started)
- [The words](#the-words)
- [The app window](#the-app-window)
  - [Dashboard tab](#dashboard-tab)
  - [Buffs tab](#buffs-tab)
  - [Choose buffs](#choose-buffs)
  - [Overlays tab](#overlays-tab)
  - [DPS meter tab](#dps-meter-tab)
  - [Repair tab](#repair-tab)
  - [Auto mixing tab](#auto-mixing-tab)
  - [Teleport tab](#teleport-tab)
  - [Settings tab](#settings-tab)
- [In the game](#in-the-game)
- [Questions](#questions)

## Getting started

1. Install [IMAGINATION](https://github.com/tcadamson/IMAGINATION) and start it once. CLEAR-B
   Overlay reads the game through it (through the bot bundle IMAGINATION downloads when it
   starts). Without it, CLEAR-B Overlay doesn't start, and says so.
2. Start `CLEAR-B Overlay.exe` and log in to the game. Your characters appear on the left of the
   app window, each with its own settings.
3. Every character needs its **classes**: the first time it shows up (or the first time after
   an update, if it has none yet), the app asks for them, and won't go on until at least one
   is ticked. Tick the ones you play and click **Apply**: the buffs those classes care about
   are watched for you. You can change this any time with **Change classes** on the Dashboard.
4. Play. The overlays show over the game window while it's in front, and hide while you talk
   to an NPC, have a store open or trade, like the game's own HUD.

## The words

| Word | What it means |
|---|---|
| **You** | Buffs on your own character. Shown in the buff list (and on the rotation bar). |
| **Partner** | Buffs on your summoned demon. Shown in the buff list under *Partner*. |
| **Party** | Buffs you keep up on your party members (and their demons). Shown in the party frames. Mostly for supports such as Enhancement and Support Bullet. |
| **Target** | Effects on whatever you have targeted, usually an enemy's debuffs. The target frame shows every effect on the target anyway; the ones you watch here come first, outlined, and can stay visible greyed out while they're off. |
| **Watched** | A buff you ticked under You, Partner, Party or Target. Only watched buffs show on the overlays (the target frame shows everything). |
| **Where** | Where a watched buff of yours or your partner shows: on the **rotation bar** (big icons near the middle) or in the **list** (by the edge of the screen). *auto* means: rotation buffs and buffs lasting 60 seconds or less go on the bar, everything else in the list. |
| **Remind** | Keep showing this buff, greyed out, while it's off, so you notice it's missing. Matters where an overlay is set to *Only reminders*. |
| **Show greyed out / Hide / Only reminders** | What an overlay does with watched buffs that are off: **Show greyed out** shows all of them, greyed; **Hide** shows only buffs that are on; **Only reminders** shows just the ones ticked under *Remind*. |
| **Rotation buffs** | Short buffs that are part of a rotation (Momentum, Steel Focus, High Noon, ...). They always go on the rotation bar unless you set *Where* to *list*. |
| **"any version"** | One entry for a buff the game has several of: *Momentum (any element)* counts any element's Momentum, *Ironclad (any version)* any of the game's Ironclads. *Kajas (all 4)* counts only when all four -kajas are on. Effects the game has several times under the same name (Panic, Poison, Charm, ...) are one entry too, counting any of them. |
| **Debuff** | An effect that harms who has it: ailments, enemy-only debuffs, "... Down" effects. Debuffs have a red frame on the overlays. |
| **no bar yet** | The game only says how long a buff has *left*, not how long it lasts. The app learns a buff's full length the first time it sees it put on or refreshed; until then the buff has no draining bar. Learned lengths are shared by all your characters. |

## The app window

On the left: your characters (a green dot means logged in), then the **Guide** (this page),
the version and **Check now**, which looks for an update right away. The app's own settings
are in the [Settings tab](#settings-tab).

**Activate easter egg** (on), under your characters: a falling metal pipe whenever your
character or your demon dies. Untick it for silence.

**Deleting a character**: point at it on the left and click the **✕** on its right (or right-click
it, *Delete*). After asking, this forgets everything kept about that character: its settings,
its picture, its fights and its top 3 parses. Your other characters are not touched. Not while
it is logged in; log out of it first. Logging in as it again starts it with new settings.

Minimizing the window sends it to the tray. Closing the window (or double-clicking its title-bar
icon, which Windows treats as closing) quits the app.

### Dashboard tab

The character at a glance: a banner with its picture, name, level and classes; its **top 3
parses** on each dungeon and boss (with their ranks, see the DPS meter tab); and its **watched
buffs**, split into those on the rotation bar and the long ones in the buff list.

- **Dashboard theme** (in the Settings tab): how the dashboard looks:
  *Digitalize* (the game's DIGITALIZE SYSTEM window), *Compendium* (the Demonic Compendium's
  metal and green), *Golden Ark Casino* (obsidian and gold), *Ruined Tokyo* (night city) or
  *Clean CLEAR-B* (the app's own look). The app's small windows follow it too: the buff and
  class pickers, the overlays' quick settings, Learn a recipe, the mixing bar, the repair-kit and
  follow questions, and the update, feedback and debug-dump windows. (Windows' own yes/no boxes
  keep Windows' look.)
- **The picture** comes from the game: open **Status** (the Information window) and click its
  **VA Costume** tab, and a moment later the app copies the character from it, with its dark
  backdrop taken out, and keeps it. It does this every time you open that window on the VA
  Costume tab; turn the character with the mouse first if you like. The app never clicks or
  types anything for this; it only copies what the game window shows.
- **Top 3 parses**: first a podium: your three best parses, each from a different dungeon or
  boss, with the game's gold, silver and bronze boxes. Then every dungeon and boss, one row
  each: its #1, with #2 and #3 in short under its name. Click a row to open it to all three
  (click again to close it). **Sort** switches the list between best DPS, name and the
  latest parse. A new parse that beats one of a dungeon's three takes its place (the slowest
  drops out); one that doesn't is ignored. **Forget top 3** clears them all. Each parse shows:
  - **DPS**: by the fight clock (how hard you hit while fighting), with its rank; the top 3
    are ordered by it.
  - **Biggest hit**: the biggest single hit in it.
  - **Biggest hit total**: the biggest attack with its extras added up: the hit and its
    Technical Attack and Pursuit (*–* for fights from before version 1.6.1).
  - **Clear time**: how long it took by the clock: a dungeon from your first hit to the boss
    boxes, walks included; a boss fight from your first hit to your last.
- **Change classes** (next to the class names): pick this character's classes again, for
  instance after switching builds. Buffs the old classes added go, the new classes' buffs
  come, buffs you picked by hand stay.
- **Refresh picture** tells you what to open, and marks the next picture as wanted. It waits a
  minute; if the window wasn't opened by then, the banner says so (a picture is still taken
  whenever you open it later).
- **The level** is read from the game while the character is logged in, and kept for when it
  isn't.

### Buffs tab

**Buff overlay**

- **Show my buffs** / **Show my partner's buffs**: the *You* and *Partner* parts of the buff list.
- **Orange below (minutes)**: a buff turns orange when it has less time left than this (default 5).
- **Red and blinking below (seconds)**: and red and blinking under this (default 60).

**Sounds**

- **Play sounds for watched buffs**: *Running low* plays once when a watched buff turns red;
  *Ended* plays once when a watched buff runs out. Buffs on the rotation bar, and any buff
  lasting a minute or less, play no sounds (short buffs come and go all the time).
- **▶** plays the sound, **Choose...** picks your own `.wav`, **Default** goes back to the app's chime.

**Watched buffs**

The list of what this character watches. Next to a buff:
*bar* (it shows on the rotation bar), *reminder* (Remind is ticked), *no bar yet* (its length
isn't learned yet), *ticked off* (watched, but switched off in the overlay's quick settings).
The live time left is on the overlay in the game, not here.

- **Choose buffs**: every buff in the game, to watch by hand (next section).

### Choose buffs

Every status effect of the game, grouped by what it does. *Active and selected* at the top lists
what your open clients have on right now and what this character already watches. *Enemy only*
holds effects only enemies get (Arcane Burn, the hexes and Guard Crushed, Curse of Four Wounds,
Lifebreak, ...): they can only be watched on your target, so their other columns show "–".
Type in the box to search.

Click a column in a buff's row:

| Column | Click to ... |
|---|---|
| **YOU** | watch it on yourself |
| **PARTNER** | watch it on your demon |
| **PARTY** | watch it on party members (party frames) |
| **TARGET** | watch it on your target (target frame) |
| **FULL DURATION** | (shows the learned length, or *not learned yet*) |
| **WHERE** | switch between *auto*, *bar* and *list* (see [The words](#the-words)) |
| **REMIND** | keep it showing, greyed out, while it's off |

### Overlays tab

Which overlays show, and what each does with watched buffs that are off. Each overlay's switch
also hides it while unlocked for dragging.

- **Buff list**: your and your partner's longer buffs. *My buffs that are off* and *Partner's
  that are off* (Show greyed out / Hide / Only reminders). *A line above the buffs that are just
  "on"* (on; also in the list's ⚙): the buffs without a timer, which only say *on*, come last,
  below a thin line. *My switch skills that are on (as icons)* (on; also in the list's ⚙): the
  switch skills you have switched on (Radiant Hands, Lord of Armor, bullet modes...) as a strip
  of their icons at the end of your buffs. A switch isn't a buff, so the app finds them in the
  client's skills, once per client in the background (a few seconds after logging in).
- **Rotation bar**: *Buffs that are off*; *Also buffs up to (seconds)*: besides the rotation
  buffs, buffs lasting this long or less go on the bar (default 60).
- **Target frame**: **Its reflects, drains and weaknesses** (on): chips under the HP bar, from
  the game's own demon data. First, always all of them: what the target reflects (red, ↩) and
  drains (purple, ♥): don't hit it with that. Then, where there is room, its strongest one or
  two weaknesses with the damage they take (green outline). The codes: SLSH Slash, THRU Thrust,
  BLNT Blunt, HGUN Handgun, PENE Penetrate, SPRD Spread, FIRE, ICE, ELEC Electric, FRCE Force,
  XPEL Expel, DETH Death, MYST Mystic, NERV Nerve, MIND Mind, WRDS Words of Power. *Effects that
  are off*: what to do with watched target effects that aren't on (*Hide* for new characters).
- **Party frames**: **Show party** (on for Enhancement and Support Bullet, off otherwise),
  **With their demons**, **Also every debuff on them** (every debuff on a member, red, so you
  see what to cleanse; on for Enhancement and Support Bullet), *Buffs that are off*.
- **Equipment durability** (on): one line, like the game's own, *Equipment Durability (75%)*:
  all your gear's durability together. Its **▾** opens every item with a durability, worst
  first, as *name  current / maximum* (the game rounds down: 29.8 shows as 29); a click into
  the game closes it. Once a piece reaches its warning (the Repair tab), the line blinks red:
  *Warning: Grid Top at 7 / 30*, and pieces at or below their warning are red in the list.
  The durability is read from the game as you play; item names are looked up once in the
  background (a minute at most) and kept, so a new item shows as *Item 12345* until then.
- **Buffs that are off**: the short version of [The words](#the-words).
- **Mouse**: clicks go through the overlays to the game, so they never get in your way. Their
  ⚙ and quick settings take clicks. **Unlock this character's overlays to drag them** lets you
  move them; a click into the game locks them again.
- **Two monitors**: **Show the overlays on every client while one is in front** (off; for all
  characters). Usually a client's overlays show only while its game window is in front. With
  this on, every client's overlays show while any of your game clients is in front, for a
  client on each monitor. They don't show while another program is in front, on a minimized
  client, or on a client whose game window is mostly covered by another window (Discord, a
  browser, the other game: a quarter of it or more). Overlays are drawn above every window, so
  if the game windows overlap a little, one client's overlays can still cover the other's
  game: that can look odd or get in the way. Turning it on asks first.

### DPS meter tab

The DPS meter counts **your own damage and your demon's**, read from the game's damage log.
**It will never measure your party members' DPS.** That is on purpose: a meter that shows everyone's numbers breeds conflict and toxic behaviour in groups. This one is a tool for you: to measure yourself, to improve, and to compete, if you like that sort of thing, with parses you choose to share.

DPS is your damage over the **fight clock**, counted like FFXIV's ACT: the clock runs while
damage comes in, stops after a few seconds without any, and goes on with the next hit. So
pauses and walks don't pull your DPS down.

- **Show the DPS meter**: off until you switch it on.
- **Your demon's damage**:
  - *Separate*: your DPS is yours alone; the demon has its own line with its own DPS, and its
    own green line in the graph. If only your demon has done damage, the big number shows its
    DPS, marked *demon*.
  - *Included in mine*: your DPS covers both; the demon is a green part of your bar.
- **Fight clock stops after (s)**: this many seconds without damage stop the clock (default 5).
- **New fight after (s)**: this many seconds without damage end the fight; the next hit starts a new one (default 30).
- **End the fight on a zone change** / **once its enemies are dead**: end it early. The fight
  ends once no enemy you hit in it is left alive nearby (and you've stopped hitting for 2
  seconds), so a boss's adds dying don't cut the boss fight up, and a lone boss's death ends it.
- **Dungeons: one fight until the boss boxes** (on by default): inside a dungeon the whole run
  is one fight, from your first hit until the boss's loot boxes appear, through all the
  dungeon's areas; it ends when you leave the dungeon. Its DPS is over the fight clock, so
  the walks between pulls don't count. The
  meter's header shows the run's time by the clock (like the game's dungeon timer) and the
  dungeon, e.g. *2:48 Shibuya (!) cleared*; the line under it shows the time in combat. In a
  boss rush (Unknown dungeons) the next room's first hit goes on with the run, without the
  wait. The history lists it under the dungeon's name (*Shibuya Quartz (!)*) with the run's
  time, and its top 3 are per dungeon. The program reads the dungeon names from
  the game once and keeps them in `zone_names.json`.
- **Fights in the overlay's list**: how many recent fights the meter's ⚙ lets you show again.
- **Hide it after a fight** / **after (seconds)**: hide the meter a while after a fight ends.
- **Top 3**: your three best parses on each dungeon (a whole run) and each boss (the enemy that
  took the most damage in a fight), with or without your demon as the settings say, are on the Dashboard; in
  the history, *#1* to *#3* next to a rank marks them. They stay, even when you clear the fight
  history, until a better parse beats one. **Forget top 3** (on the Dashboard) clears them.
- **Ranks**: once the program comes with a table of shared parses, each parse gets a rank like
  on FFLogs: the share of the shared parses on the same dungeon or boss it beats, in FFLogs'
  colours (grey under 25, green, blue from 50, purple from 75, orange from 95, pink 99, gold
  100). *Rough* means the table has fewer than 10 parses there. Ranks are worked out whenever
  they're shown, so when an update brings a newer table, all your parses are ranked anew. The
  meter shows the current fight's rank at its foot, next to your best on it.
- **Share parse**: pick a fight in the history and click it to save it as a `.clearb-parse` file
  on your Desktop, to send for the rank table. It holds the fight's numbers, the dungeon or
  boss, your classes and the date; not your character's name.
- **Fight history**: every finished fight, kept across restarts. Click one to see its parts
  (Hits, Technical Attack, Pursuit, Demon), its targets and its graph: the DPS over the fight
  (your demon's in green when it is separate), the fight's average as a dashed line, and the
  DPS at any moment when you hover over it. Fights from before version 1.4 have no graph.
  **Clear** empties it.

On the meter: the big number is your DPS, then the fight clock (blue while the fight runs;
for a dungeon run, the run's time and the dungeon), total,
hits and biggest hit; one bar for your damage split by colour (blue Hits, red Technical
Attack, orange Pursuit); a DPS curve; the enemies you hit; your best on the main target and
this session's DPS.

### Repair tab

**Repair All** puts a button next to *Repair* in any repair window. It repairs every item the
window offers, one by one, and checks each payment.

- **Stop once it has spent (macca)**: no new repair starts once this much is spent.
- **Close the repair window afterwards** (on for new characters).
- **Only repair pieces at or below their warning** (off): Repair All repairs just the pieces
  the durability overlay warns about, and leaves the rest.

**Equipment durability.** When a piece warns, in the durability overlay and for *Only repair
pieces at or below their warning*, by its maximum durability:

- **Maximum up to 15: warn at durability** (6): rings and the like, with little durability.
- **Maximum 16 to 25**, **26 to 39**, **40 and more: warn at durability** (8 each).

Each is the durability left at which a piece warns (up to 15 for the first, as no piece in it
has more).

**Repair kits.** A repair can fail on single durability points, and every failed point lowers
the item's *maximum* durability. Repair kits win it back (never past the item's original
maximum). Using a kit lists only the items that lost some, so an empty list means nothing was
lost and no kit is spent.

- **Ask to use repair kits after Repair All** (on for new characters): once the repairs are
  done and the repair window is closed (by Repair All, or by you), if you hold kits, a small
  window asks *Use repair kits now?*, and the mouse pointer moves to it (just above its
  buttons, without clicking). **OK** opens the inventory (kits only work from there)
  and uses kits on the first item the list shows, one after the other, until the list is empty,
  the kits run out, or the most per run is reached. **Cancel** uses none.
- **Also use Hyper repair tools, once the Repair Kits run out**: Repair Kits (a random amount)
  always come first; *Repair Tool (Hyper)* and *(Hyper, Non-Trade)* (always 5 points) are only
  used when this is ticked.
- **Most kits per run**: the most kits one run may use (default 20).

Repair All clicks the game's buttons like you would; automation may be against your server's
rules, so check them first.

**Keep the mouse still while it works** (the status next to the button says *hands off*). It
moves the pointer onto each button and only clicks once the game itself shows that button
under the pointer, so if you move the mouse, nothing is clicked by mistake: it puts the
pointer back a couple of times, and if it still can't, it stops (*Stopped: the mouse moved*).
Just start it again; items already repaired stay repaired, and a confirm popup it left open
you can answer yourself. The same goes for repair kits.

**Never dropped, never sold.** CLEAR-B Overlay never drags an item out of your inventory (that
drops it) and never sells anything. This is built in, not a setting: it can only click inside
the repair window, the kit window and their confirm popups, and the only items it ever uses are
repair kits. Auto mixing is held the same way (see the [Auto mixing tab](#auto-mixing-tab)). Anything else is refused before it reaches the game.

### Auto mixing tab

Repeats an Item Mix recipe on the character picked on the left until the ingredients run out, at
about a second a mix: it opens Item Mix with the inventory's **Item Mix** button (or, if that
can't be used, PC → Item Mix), puts the two ingredients in, mixes, closes the window right after
the result and starts again. Like Repair All it uses IMAGINATION's bot bundle.

- **Recipe**: *Orb of Swiftness* (4 + 4 Orb of Rapidity), *Hustle Drink*
  (7 Orb of Swiftness + 20 Taurine Drink) or *Hyper Gemstone* (7 Orb of Swiftness + 3 Precious
  Egg, in inventory slots 1 and 2), and any you learned. Below it: how many mixes your inventory
  allows; for Hyper Gemstone, how many Precious Eggs to buy (they cost MF: it never buys them).
- **+ Learn a recipe**: put the two items in inventory slots 1 and 2, enter how many of each one
  mix takes and press OK. It opens Item Mix by itself, does ONE test mix, finds the new item and
  adds the recipe (named after it, with the amounts the mix really used). For a recipe that
  takes the same item twice, tick *Both are the same item*: one stack in slot 1 is enough. The
  window shows your inventory as the game draws it, updated every second: *1* and *2* mark the
  slots to fill, with the items' own icons, green when they hold enough and red when not; *+*
  the free slot the new item lands in; and with the same item twice, *S* the free slot the split
  stack goes to. A line under it says what's right or missing. The items this server added
  itself (numbered 120000 and up, such as Hyper Gemstone) show without an icon. **Forget it**
  removes a learned one.
- **The same item twice** (Orb of Swiftness, or a learned recipe like it): one stack is enough.
  It splits it evenly with the inventory's **Split** (the new stack goes to the first free slot),
  so both last the same number of mixes, and splits again when they run low.
- **Mixes**: how many, 0 for until something runs out.
- **Buy the Taurine Drinks it needs first** (Hustle Drink only, on): stand next to the Taurine
  Drink vendor. It buys them in rounds of up to 4000 (what one Buy takes), mixes until they run
  out, then buys the next round. Before every Buy it checks that the window shows Taurine Drink, at most 100 macca
  each, and the amount and total; after it, that the drinks arrived and no more macca was spent.
  Otherwise it stops.
- **Start** / **Stop**. While it mixes, the character's other overlays hide, a small bar over
  the game shows how far it is, and
  **Escape** (pressed anywhere) stops it after the current mix. It ends by itself when an
  ingredient runs out, and stops when something unexpected shows up, saying why in the log. If
  the game is slow once (*timed out waiting for ...*), it closes the mix window and tries that
  mix once more before it gives up; never while a Split, vendor or amount window is open.
  Quitting the app while it mixes asks first.

Hands off while it mixes: it moves the pointer like Repair All does. It never runs while Repair
All runs, nor the other way round. Its clicks can only land in the mix window, the PC menu, the
Split window and the Taurine Drink vendor's windows (the amount window only while it shows
Taurine Drink), and
the only talk it has is the vendor's *Buy*. It never drags an item. In your inventory window it
only selects a stack of the recipe's item and presses **Split**, **Close** and **Item Mix**, and
only while the buttons there are exactly *Use, Collate, Split, Drop, Details, Close* and
*Material Tank, Valuables, Maps, Status, Item Mix*: **Drop**, right next
to Split, is never pressed. Mixing uses up the ingredients, and automation may be against your server's
rules, so check them first.

### Teleport tab

The teleport hotbar: buttons over the game for the Ariadne's Thread destinations you use most. A
click on one opens the Thread's *Choose Destination* list, scrolls to the place with the mouse
wheel, double-clicks it and answers the game's *You are warping to ... Is this okay?* with
**Yes**, but only when that question names the place picked. Settings are per character.

- **Show the teleport hotbar** (on): it shows once it has places. Its ⚙ (in the game) sets the
  picture size and how many per row, and unlocks it to drag.
- **I have the Ariadne skill (from Diaspora)**: then it opens the list with the skill instead of
  an item. Put the skill on your skill bar and pick its key (**It's on the skill-bar key**: 1 to 0
  or F1 to F12). That key is the only one it ever presses.
- Without the skill it uses an **Ariadne's Thread from your inventory** (any version that opens
  the destination list). With none, or if it doesn't open the list (an expired one), it plays a
  low "failed" sound and says why in the hotbar's header and here. It never uses another item.
- **Places on the hotbar**: the list on the left is grouped as in the game (Home III, Shinjuku
  Babel, Dungeons, Other Dungeons, the fields...): a place is known by its group, so Home III's
  Terminal and Arcadia's are different buttons. **Add** (or double-click), **Remove**, **Up** and
  **Down**; at most 20. Places marked ● have a picture; the others show their initials.
- **After a warp, ask whether my other clients follow** (on, for all characters): a small window
  over the game asks whether your other logged-in characters should warp to the same place. Yes
  warps them one after another, each with its own Thread or skill, then gives your game back
  the focus. No, Escape, or 15 seconds without an answer: they stay.
- Which destinations a character has depends on how far along the story it is. Until a
  character has warped with the hotbar once, the left list shows every destination; after
  that, its own. A place it doesn't have fails with *isn't in this character's destination
  list*.

Hands off for the second it takes: it moves the pointer like Repair All does, and the
character's other overlays hide meanwhile. It never warps while Repair All or Auto mixing runs.
Before clicking, it checks the rows the window shows against the list (headings and places sit
at different indents), and stops if they don't match; it clicks only inside the Choose
Destination window.

### Settings tab

The app's own settings, the same for every character:

- **Start minimized to tray**: the app starts with only its tray icon showing.
- **Check for updates at start**: looks for a newer release on GitHub and asks before installing it.
  Either way, the app also looks quietly every hour (and at start when this is off): when a newer
  version is out, the **Check now** button under the version number pulses and reads *Update
  ready*; click it to see what's new and install it. A version you chose to skip doesn't pulse.
- **Dashboard theme**: see [Dashboard tab](#dashboard-tab).
- **Overlays in the game follow this theme** (on): the overlays take the theme's background,
  borders, headings and text colours, and its font for headings. Warnings look the same in every
  theme: running low (orange), critical and missing (red), HP and MP bars, debuffs, the durability
  warning. Off, the overlays have their own blue-grey look.
- **Open an issue** (with the GitHub mark): opens a new issue on the project's GitHub page, its
  layout filled in (what went wrong, the version, Windows). Needs a GitHub account; issues are public.
- **Create debug dump and send it**: for when something is wrong or missing. A window walks
  you through it:
  1. Pick the character the problem happens on and click **Start logging**: the app now
     records in detail what it sees and does.
  2. Make the problem happen in the game, then come back and click **Done logging**: the
     detailed logging stops.
  3. Describe the problem in a few words and click **Save debug log**: a zip lands on your
     Desktop with your description, the logs, your settings and what the app sees in each open
     game client right now. Then send it in either way:
     - **Report on GitHub** (needs a GitHub account): opens a new issue on the project's GitHub
       page with your description filled in, and shows the zip. Drag the zip into the issue,
       check it, and submit. Issues are public: anyone can read them.
     - Or send the zip to Lacrima on Discord (username *.lacrima*).

  Nothing is sent anywhere by the app; you send it. The zip holds no names: your characters
  are *Character 1*, *Character 2*..., party members *Party member 1*..., the same in every
  file. Entity numbers, macca amounts and your Windows user name are taken out too. If a name
  can't be taken out, the zip isn't saved. Closing the window before the end stops the logging
  too, and so does the app closing or stopping with an error (it offers to save a zip then). Left running, it stops by
  itself after 30 minutes and goes on to step 3. The log files never grow past about 6 MB in
  all: the oldest part is dropped.
- **Send suggestions or feedback**: a small window asks whether you have GitHub. **Report on
  GitHub** opens a new issue on the project's GitHub page with its layout filled in (public).
  **Contact Lacrima directly on Discord** opens Lacrima's profile in the Discord app (or on
  discord.com without it), to message. **Cancel** or the window's ✕ closes it.

## In the game

- **Buff list** (by the right edge): watched buffs with time left and a bar that drains. Orange
  when low, red and blinking near the end, *missing* when off (as your settings say).
- **Rotation bar** (near the bottom middle): big icons with seconds left; the frame glows red in
  the last 3 seconds; greyed while off.
- **Target frame** (top middle): name, HP, what it reflects or drains and what it's weak to, and
  every effect on the target. Hover an effect for
  its name, what it does and its time left; a small number on an icon is its stacks.
- **Party frames** (left): each member's HP, MP, the buffs you keep up on them and, if you
  want, every debuff on them. Hover an icon for what it is.
- **DPS meter** (right): see [DPS meter tab](#dps-meter-tab).

Every overlay has a **⚙** in its header, on the right: its quick settings. *Unlock to drag*, switch it on or off,
its sizes (width, icons, text). The buff list's ⚙ also lists your watched buffs to switch off
for now (*ticked off*) and their **Remind** boxes, and the party frames' ⚙ your party buffs.
**Drag a buff by its ≡** to change its place: the overlays show buffs in this order (the buff
list, with the buffs that are just "on" still last; the rotation bar; the party frames). You and
your partner each have your own order. The DPS meter's has *End fight*, *Reset* and its last
fights. A click anywhere else closes the quick settings.

## Questions

**Nothing shows over the game.** The overlays show while the game window is in front. Check
that your character is logged in (it has a green dot in the app).

**"CLEAR-B Overlay can't start: ... run IMAGINATION once".** Install IMAGINATION, start it once
(it downloads what CLEAR-B Overlay reads the game with; you can close it again), then start
CLEAR-B Overlay again.

**A buff has no bar.** Its length isn't learned yet: put it on (or refresh it) once while the app runs.

**The DPS meter stays at "Waiting for damage."** It starts with your first hit after it was
switched on.

**The app closed when I double-clicked its title-bar icon.** That's Windows' shortcut for
closing a window; closing CLEAR-B Overlay's window quits it.

**Colour-blind mode** (Overlays tab, off, for all characters). Some of the game's icons differ
only in colour (Tetrakarn's green shield, Makarakarn's blue one). In this mode every buff icon on
the overlays gets a small letter tag from its name (*Te*, *Mar*), different from the other icons
on the same overlay, and the colours that mean something change to ones that stay apart for
every kind of colour blindness: running out orange instead of red, critical yellow, debuffs
purple, HP blue turning orange when low. Blinking stays. Works with every theme.

**A buff's name and what it does.** Point at any buff or effect on an overlay (the buff list, the
rotation bar, the target and party frames, your switch skills): a tooltip shows its name, what
it does and how long it has left. Off in the Overlays tab: *Show what a buff does when pointing
at it* (for all characters).

**The teleport hotbar says *Failed: ...*.** *no Ariadne's Thread in the inventory*: put one in
your inventory (the main one, not Valuables), or tick the Ariadne skill in the Teleport tab.
*didn't open the destination list*: the Thread has expired, or the skill isn't on the key you
picked. *isn't in this character's destination list*: this character hasn't unlocked that place.

**Auto mixing stopped with *timed out waiting for ...*.** The game didn't show what it waited
for in time, twice in a row (it tries once more by itself). Check nothing covers the game
window and you didn't move the mouse, close any window it left open, and Start again: the
mixes already done stay done.

**Something doesn't show, or doesn't work.** In the Settings tab, click **Create debug dump and send it**
and follow its three steps (see [Settings tab](#settings-tab)), then report it on GitHub, or
send the zip from your Desktop to Lacrima on Discord (*.lacrima*).

**Where are my settings?** In `%LOCALAPPDATA%\CLEAR-B Overlay` (settings, learned durations,
DPS history, the log). Nothing about you is sent anywhere; the only network access is the
update check on GitHub.
