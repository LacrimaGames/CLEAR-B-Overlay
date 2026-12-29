# CLEAR-B Overlay guide

What every part of CLEAR-B Overlay does, and what each setting means. If you only read one part,
read [The words](#the-words): You, Partner, Party, Target, Where and Remind come up everywhere.

- [Getting started](#getting-started)
- [The words](#the-words)
- [The app window](#the-app-window)
  - [Dashboard tab](#dashboard-tab)
  - [Overlays tab](#overlays-tab)
  - [Buffs (in the Overlays tab)](#buffs-in-the-overlays-tab)
  - [Choose buffs](#choose-buffs)
  - [Tools tab](#tools-tab): [Repair](#repair), [Auto Mixing](#auto-mixing), [Teleporter](#teleporter),
    [Gear Swapper](#gear-swapper), [Bazaar Checker](#bazaar-checker),
    [Material Tank Lookup](#material-tank-lookup), [Dungeon Guide](#dungeon-guide),
    [Quest Tracker](#quest-tracker), [Callouts](#callouts), [UI Fixer](#ui-fixer), [Run Log](#run-log),
    [Fusion Helper](#fusion-helper), [Item Lookup](#item-lookup)
  - [Hotkeys tab](#hotkeys-tab)
  - [Settings tab](#settings-tab)
  - [Digitalize Info](#digitalize-info)
  - [Plugins tab](#plugins-tab)
- [In the game](#in-the-game)
  - [When a feature stops](#when-a-feature-stops)
  - [If the game ever asks to discard an item](#if-the-game-ever-asks-to-discard-an-item)
- [Questions](#questions)

## Getting started

1. Install [IMAGINATION](https://github.com/tcadamson/IMAGINATION) and start it once. CLEAR-B
   Overlay reads the game through it (through the bot bundle IMAGINATION downloads when it
   starts). Without it, CLEAR-B Overlay doesn't start, and says so.
2. Start `CLEAR-B Overlay.exe`. The first time, it asks which **plugins** to use (see
   [Plugins tab](#plugins-tab)): tick what you'd like, **Start with Selected Plugins**. Then log in to the game. Your characters appear on the left of the
   app window, each with its own settings. The app keeps up to four characters, **two of them
   active** (see [Character slots](#character-slots)).
3. With **Combat Overlays** on (Plugins), every character needs its **classes**: the first time
   it shows up (or the first time after an update, if it has none yet), the app asks for them,
   and won't go on until at least one is ticked. Tick the ones you play and click **Apply**: the buffs those classes care about
   are watched for you. You can change this any time with **Change Classes** on the Dashboard.
   For a character that doesn't fight much, pick **Synther / SIer / Crafter / Other**: it adds
   no buffs, and you choose your own with **Choose Buffs**.
4. Play. The overlays show over the game window while it's in front, and hide while you talk
   to an NPC, have a store open or trade, like the game's own HUD.

**Linux**: the game runs through Wine (or Proton), and so can CLEAR-B Overlay, in the same Wine
prefix as the game. It is made on Windows. Through Wine it switches on **Wine mode** by itself
(Overlays, General, **Linux (Wine)**): the overlays always let your clicks through to the game,
and their ⚙ take clicks while they're unlocked (the General tab, or the unlock hotkey); the app
never moves the focus between the game and its own windows, so click a panel to type in it and
click the game to go back. System sounds aren't there (the app's chimes play). The debug report
says which Wine runs it, and whether Wine mode is on. In Wine mode the overlays are put back on
top of the game every second (a window manager can drop a dragged one behind it). If the game
minimizes when you drag an overlay (a fullscreen game does on some desktops, GNOME for one), use
**Arrange Overlays…** (Overlays, General, Move overlays) instead: nothing is clicked over the game. On
**Hyprland**, if they still fall behind the game, window rules may help (not tested yet; check the
titles with `hyprctl clients`, they start with *CLEAR-B Overlay*):
`windowrulev2 = float, title:^(CLEAR-B Overlay.*)$`, `windowrulev2 = pin, title:^(CLEAR-B Overlay.*)$`
and `windowrulev2 = nofocus, title:^(CLEAR-B Overlay.*)$` (newer Hyprland versions write window
rules differently: see its wiki).

## The words

| Word | What it means |
|---|---|
| **You** | Buffs on your own character. Shown in the buff list (and on the rotation bar). |
| **Partner** | Buffs on your summoned demon. Shown in the buff list under *Partner*. |
| **Party** | Buffs you keep up on your party members (and their demons). Shown in the party frames. Mostly for supports such as Enhancement and Support Bullet. |
| **Target** | Effects on whatever you have targeted, usually an enemy's debuffs. The target frame shows every effect on the target anyway; the ones you watch here come first, outlined, and can stay visible greyed out while they're off. |
| **Watched** | A buff you ticked under You, Partner, Party or Target. Only watched buffs show on the overlays (the target frame shows everything). |
| **Where** | Where a watched buff of yours or your partner shows: on the **rotation bar** (big icons near the middle), in the **list** (by the edge of the screen), or on **both**. *auto* means: rotation buffs and buffs lasting 60 seconds or less go on the bar, everything else in the list. |
| **Remind** | Keep showing this buff, greyed out, while it's off, so you notice it's missing. Matters where an overlay is set to *Reminders*. |
| **Dimmed / Hide / Reminders** | What an overlay does with watched buffs that are off (inactive): **Dimmed** shows all of them, greyed; **Hide** shows only buffs that are on; **Reminders** shows just the ones ticked under *Remind*. |
| **Rotation buffs** | Short buffs that are part of a rotation (Momentum, Steel Focus, High Noon, ...). They always go on the rotation bar unless you set *Where* to *list*. |
| **"any version"** | One entry for a buff the game has several of: *Momentum (any element)* counts any element's Momentum, *Ironclad (any version)* any of the game's Ironclads. *Kajas (all 4)* counts only when all four -kajas are on. Effects the game has several times under the same name (Panic, Poison, Charm, ...) are one entry too, counting any of them. |
| **Debuff** | An effect that harms who has it: ailments, enemy-only debuffs, "... Down" effects. Debuffs have a red frame on the overlays. |
| **duration not learned yet** | The game only says how long a buff has *left*, not how long it lasts. The app learns a buff's full length the first time it sees it put on or refreshed; until then the buff has no draining bar. Learned lengths are shared by all your characters. |

## The app window

On the left: your characters (a green dot means logged in); at the bottom **Found issues? Have
suggestions?**, the **Guide** (this page), the version and **Check for Updates**, which looks for an update right away. Along the top: **Dashboard**, **Overlays**,
**Tools** (one tab per tool: see [Tools tab](#tools-tab)),
**Hotkeys**, **Settings** and **Plugins**. The app's own settings are in the [Settings tab](#settings-tab);
which tools and overlays it has, in the [Plugins tab](#plugins-tab).

**Deleting a character**: hover over it on the left and click the **✕** on its right (or right-click
it, *Delete*). After asking, this forgets everything kept about that character: its settings,
its picture, and what enemy skills did to it. Your other characters are not touched. Not while
it is logged in; log out of it first. Logging in as it again starts it with new settings.

### Character slots

Only two characters may be logged in at the same time: having three clients or characters open
at once is against the community guidelines and may lead to bans. So the app keeps **up to four**
characters, and **two of them are active**: only those get overlays and the other features.

- The first two characters you log in with are active; the third and fourth are registered
  **locked** (*locked* under their name on the left).
- A locked character gets **no overlays and no other features** (no Repair All, no Auto mixing, no
  teleporter, no price checks, no gear sets), and its settings can't be changed: its page
  says so instead. To use it, make it active: on its page, **Make ... active, lock ...** (in
  place of one of the two), or right-click it on the left. Right-click an active character for
  **Lock**. This works any time: a character locked while it is logged in loses its overlays at
  once, and one made active gets them at once.
- A fifth character that logs in gets nothing, and isn't added on the left. A window says why
  and lists your four characters: **Delete** one (it must be logged out) and the new character
  takes its place, or click **Don't register** to leave it without the app. The window comes once
  per start of the app.
- **Three game clients open** at once: a warning about the two-player rule, once per start.
- Had more than four characters registered? At start a window lists them all with a **Delete**
  button each; delete characters until four are left (**Later** asks again at the next start).
  Updating from a version with two slots, the two you played last are your active two.

Minimizing the window sends it to the tray. Closing the window (or double-clicking its title-bar
icon, which Windows treats as closing) quits the app.

### Dashboard tab

The character at a glance: a banner with its picture, its demon, name, level and classes,
and its **watched buffs**, split into those on the rotation bar and the long ones in the buff
list.

- **Dashboard theme** (in the Settings tab): how the dashboard looks:
  *Digitalize* (the game's DIGITALIZE SYSTEM window), *Compendium* (the Demonic Compendium's
  metal and green), *Golden Ark Casino* (obsidian and gold), *Ruined Tokyo* (night city),
  *Club Horai* (magenta and pink, hearts), *Church of the Messiah* (blue-grey stone, cyan light),
  *Gaian Temple* (stone pillars, candles on a red floor), *Protopia* (green halls under a steel
  roof) or *Clean CLEAR-B* (the app's own look). The app's small windows follow it too: the buff
  and class pickers, the overlays' quick settings, Learn a recipe, the mixing bar, the
  repair-kit question, and the update, feedback and debug-dump windows. (Windows' own yes/no
  boxes keep Windows' look.)
- **The picture** comes from the game: open **Status** (the Information window) and click its
  **VA Costume** tab. The character's first picture is taken by itself a moment later: the app
  copies the character from that window, with its dark backdrop taken out, and keeps it. After
  that, a new picture is taken only when you ask for one (**Refresh Picture**, below), so a pose
  you made stays. The app never clicks or types anything for this; it only copies what the game
  window shows.
- **Change Classes** (next to the class names): pick this character's classes again, for
  instance after switching builds. Buffs the old classes added go, the new classes' buffs
  come, buffs you picked by hand stay.
- **Refresh Picture**: a new picture, posed. It tells you what to open, and while it waits, a
  **Take Picture** button sits under the game's Information window (in the overlays' look).
  Open Status on the VA Costume tab, turn your character with the mouse as you'd like to be
  shown, and press **Take Picture**. The button says *Taking picture…* while it copies, or
  *Pick the VA Costume tab first* if another tab was showing, and goes once the picture is
  taken. It waits 5 minutes; if no picture was taken by then, the banner says so.
- **Record Demon**: your demon on the banner, moving. Summon it, open its Information window
  (in the Demon List, right-click it, or View Information) on the **Status** tab, and keep it
  open: a moment later the app records it for 8 seconds, 30 frames a second, keeps the smoothest
  loop in it (no jump where it starts over) and plays it on the banner. The line under your
  classes names it: *name · Lv · family*, from the summoned demon. It waits 2 minutes for the
  window. Reading only, like the picture.
- **Demon layout** (Settings tab, next to Dashboard theme): how the banner arranges your picture
  and the demon:
  - *Beside you*: the demon in front of your picture's right side (as it always was).
  - *Guardian*: you a little smaller in front, the demon tall behind you, darker, with a soft
    glow in the theme's colour.
  - *Close-up*: you from head to waist, larger; the demon looming behind your shoulder.
  - *On the right side*: the demon at the banner's other end (between the Gaian Temple's
    pillars), with a soft glow.
  - *Back to back*: both full height, the demon turned the other way, half behind you.
  - *Spirit*: the demon large and see-through behind you and your name, in the theme's colour.

  A layout other than *Beside you* is made from the recording first (about a second, the
  first time it shows); until then the banner shows *Beside you*.
- **The level** is read from the game while the character is logged in, and kept for when it
  isn't.

### Overlays tab

Which overlays show, and what each does with watched buffs that are off. Each overlay's switch
also hides it while unlocked for dragging.

The tab has its own tabs: **General** first (the mouse, colour-blind mode, tooltips and
Digitalize Info, two monitors; the tab it opens on), **Buffs** (what you watch, sounds:
[below](#buffs-in-the-overlays-tab)), then **Buff List**, **Rotation Bar**, **Skill Range**, **Skill Colours**, **Target Frame**,
**Target Marker**, **Party Frames**, **Enemy Tracker**, **Game Clock**, **Bag and Supplies** and **Death Recap**, each with that overlay's settings and a **Preview** of it. Each overlay's settings end with **Inactive buffs**:
Dimmed, Hide or Reminders (see [The words](#the-words)). While an **Enable ...** tick is off
(the buff list, rotation bar, skill cooldowns, target and party frames, and on the Repair and
Teleporter tools, the death recap), the options under it are greyed out. A preview is the overlay as the game would show it with the
settings next to it, drawn the same way, with made-up buffs. Every preview has an example of
each state: a buff running, one running low (orange), one about to end (red, blinking), one that
is off and a reminder, one that is off and not a reminder (so *that are off* shows what each
choice does), and one without a timer. It uses the shown character's watched buffs, with
examples added where it watches fewer; nothing is saved. Also a target with effects, affinities
and a cast, two party members with demons, a bag
filling up, supplies running low and a death. It changes as you change a setting, its timers
run, and hovering over an icon shows its tooltip.

- **Buff List**: your and your partner's longer buffs. **Show my buffs** (your own
  buffs); **Show my partner’s buffs** (the *Partner* part of the list).
  **Show a warning at or below** (5 minutes) and **Blink at or below** (60 seconds): when a buff
  counts as running low (orange) and as about to end (red, blinking), on every overlay, for
  long buffs (short buffs and debuffs have their own: Rotation Bar). The
  square in front of each opens a colour picker for that colour; **Reset Colours** goes back
  to orange and red (the colours are for all characters, the times per character). *My inactive buffs* and *Partner’s inactive buffs*. The buffs without a timer, which
  only say *on*, come last, under a **TOGGLE BUFFS** heading. **Show toggle buffs** (on; also in the list's ⚙): the
  switch skills you have switched on (Radiant Hands, Lord of Armor, bullet modes...) as a strip
  of their icons at the end of your buffs. A switch isn't a buff, so the app finds them in the
  client's skills, once per client in the background (a few seconds after logging in).
- **Rotation Bar**: **Enable the Rotation Bar**; *Treat buffs lasting up to this many seconds as rotation buffs*:
  besides the rotation buffs, buffs lasting this long or less go on the bar (default 60).
  **Short buffs and debuffs (all overlays)**: **Show a warning at or below** (10 seconds) and **Blink at or below** (3 seconds), with a colour each and **Reset Colours**, like the Buff List's,
  for every buff lasting up to the seconds above and for every debuff, wherever it shows (the
  bar, the target and party frames, the buff list); longer buffs go by the Buff List's. A long
  buff you put here by hand (Where) turns orange while it runs low, like in the list. *My inactive buffs*.
- **Rotation Bar: Skill cooldowns**: skills you pick show in a row of their own on the rotation
  bar, with the time until they can be used again, as the game itself counts it (your cooldown
  reduction and intelligence are in it). Ready: a green frame and *ready*; cooling down: a dark
  sweep over what is left and the seconds, orange in the last 3. **Enable skill cooldowns on the
  rotation bar** (on); **Add Skills…** opens your active skills (Gambler's Ruin, Desperado,
  Boogie-Woogie, the shots...: no passive skills or emotes; the character must be logged in),
  the ones used since you logged in first; type to search. **Also items** adds items' skills (Muscle Drink, Hustle Drink...), which have
  cooldowns too. Double-click to add, at most 12. **Remove**, **Up**, **Down**. The full cooldown, for the
  sweep, is learned the first time a skill is used while the app runs (kept in
  `cooldowns.json`).
- **Skill Range** (a tab and a plugin of its own; per character): marks skills that cannot reach your
  target. A dark red cover shows how much closer you need to be.
  - **Mark my skills on the game's skill bar** (on): on the page that the bar shows. The marks move and hide with the
    skill bar, and every click goes through them.
  - **Mark my demon's skills on the game's skill bar** (on): these are the first eight slots of the upper row. They are
    measured from where your demon stands, with your demon's size. Healing and passive skills, and skills without a
    range, are not marked.
  - **Mark tracked skills on the Rotation Bar** (on; also in its ⚙): the same mark on your skill cooldowns.
    A skill that is cooling down keeps its seconds and gets a red frame.
  - **Take my running speed into account** (on): a skill fires about half a second after you press its key. While you
    run, the mark shows whether the skill will reach your target at that moment. This makes the marks more accurate,
    but not perfect, because the time from the key to the shot varies. While you stand still, nothing changes.
  - A skill is only marked while an enemy is your target, and only if it is used on an enemy from a distance: heals,
    guards, and skills used on yourself never are. Skills that hit the area around you, such as Desperado, are not
    marked either. Nor is Rolling Guard: it dashes to your target, so it also works from beyond its range.
  - The app uses the game's own rule. A skill's range counts ten times in the units of the Target Frame's distance,
    plus 100 for you and the size of the demon (100 to 150 for most). Boogie-Woogie, with a range of 55, therefore
    reaches about 750 to 800. Extended Scope adds 25 to the range of Shot and Rapid skills while it is on. The
    server decides in the end, so a skill can still fail at the very edge.
- **Skill Colours** (a tab and a plugin of its own; per character): colours your skills by how your target reacts to
  them: green for weak, yellow for resist, blue for null or absorb, and red for reflect. Skills without a colour do
  normal damage.
  - **Colour my skills on the game's skill bar**, **Colour my demon's skills on the game's skill bar**, **Colour
    tracked skills on the Rotation Bar** (also in its ⚙), and **Colour the skills under your target**: where the
    colours appear (all on). With Skill Range, a skill that is too far shows its distance and its colour together.
  - **Style**: *Frame with word* (the default), *Corner symbol*, or *Coloured icon*. The preview shows the
    selected style. **Colours (all characters)**: your own colour for each reaction. **Reset Colour** brings the
    original back.
  - Only attacks get a colour, and only while an enemy is your target. Skills that use your weapon take the affinity
    of your bullet skill or imbuement while it is on, then of your ammunition, then of your weapon.
  - The app reads the affinities from the game's own demon data. It does not include temporary effects on the target,
    such as Tetrakarn or Makarakarn. If a demon nulls, absorbs, or reflects an affinity only sometimes, the skill gets
    that colour when it happens at least half of the time.
- **Target Frame**: **Enable the Target Overlay**. **Style**: **Slim bar** (the default: the name
  with what it reflects and is weak to and its HP percent on one line, a wide HP bar with the
  numbers, the cast as a line over a thin bar), **Cast on top** (the cast first, over a thicker
  bar, then the name and HP) or **Minimal** (a coloured edge on the left, red while a cast is
  aimed at you; a thin HP bar without numbers, small effect icons). The cast line says the skill,
  its element and modifier, *→ you* when it's aimed at you, about what it did to you before, and
  the seconds until it lands (once its time is learned). The cast is looked at about 30 times a
  second, and a new target shows at once. **Show buff and debuff names** (off): each effect on its own line, with its name and time
  left, instead of a grid of icons. Its time turns orange while it runs low and red, blinking,
  near the end (debuffs and short buffs by the Rotation Bar tab's limits, longer ones by the Buff
  list tab's). **Show debuffs** (on): untick it to leave every debuff off the target frame,
  watched ones too; its other effects still show.
- **Target Frame**: **Show enemy cast bars** (on): a bar under the HP while the target uses a skill:
  its name, element and damage modifier (*×405*), filling until it lands. Red and *→ you* when
  it's aimed at you, blue otherwise. The game's data names enemy skills in Japanese: the
  well-known spells (Agi, Bufu, Zio, Zan, Hama, Mudo, Megido, the breaths...) show in English
  with their element; the others keep the game's name, and their element isn't guessed. How long
  a skill takes to land isn't in the data: the first time it's seen, the bar has no fill; after
  that it fills over the time it took. The same goes for its damage: when a cast aimed at you
  lands, the HP you lose is noted for that character and skill, and later casts show about how
  much it did (*~3,210*). Both are kept in `enemy_casts.json`.
- **Target Frame**: **Enable the Focus Target** (on): **Ctrl+T** (Hotkeys tab) keeps your target in a
  frame of its own, headed *FOCUS*: its name, HP, effects and cast bar, in the target frame's
  style, while you target something else. Ctrl+T again on the same enemy, or the frame's ×,
  clears it. Out of the client's reach it greys out (*out of range*) and goes after 30 seconds;
  it goes 2 seconds after the enemy dies. Its ⚙ has its own width, icon and text sizes; drag it
  with the overlays unlocked. It only shows the enemy: it can't target it in the game.
- **Target Frame**: **Show your distance to the target** (on; also in its ⚙): *↔ 38* left of its HP
  percent, in the units of the game's world. A skill's range counts ten times in them (see Skill Range).
  **Show distance in red beyond this value (0 = never)** (0): give a range, a heal's say, and the number turns green within
  it and red past it; at 0 it stays grey. The focus target shows it too.
- **Target Marker** (a tab and a plugin of its own; per character): **Enable the Target Marker** (on; also in the
  target frame's ⚙) marks your target in the game itself, on the demon. **Style**: *Ring and arrow* (a
  ring at its feet, an arrow with its name and HP percent over its head; the default), *Corners* (a frame
  around all of it, as large as it looks) or *Nameplate* (its name, distance, and HP in numbers over its
  head). The preview shows the selected style. **Marker colour** (for all your characters; **Reset Colour**
  brings the blue back) and **Size in percent** (60 to 200). **Show an arrow when your target is out
  of view** (on): an arrow at the edge of the game window, on the side your target is on, with its name, HP
  and distance; at the bottom when it is behind you.
  - **Skills under your target** (while Skill Range or Skill Colours is on): **Show skills under your target** (on)
    shows skills at its feet, with their distance and their colour. **Skills to show**: *Player skill
    effectiveness* (up to eight skills from the game's skill bar that you use on enemies), *Demon skill
    effectiveness* (your demon's skills), or *Both* (two rows; the default). **Skill size in percent** (60 to 200).
  - It is on enemies only: not on players, NPCs or your demon, and it goes as soon as the target dies.
    It is drawn over everything the game draws, so damage numbers cannot hide it, and neither can a
    wall between you and the demon; the other overlays stay on top of it. It takes no clicks: they
    all go to the game. It hides while the overlays are unlocked for dragging.
  - It follows the demon about 60 times a second (30 with Refresh speed *Slow*). While you turn the camera
    fast it can trail by a picture or two. How tall each kind of demon is, it learns in the first seconds
    you target one. The distance turns green or red by the target frame's range, if you set one.
  - The app cannot hide the damage numbers themselves: the game has no setting for them, and the app never
    changes the game.
- **Enemy Tracker** (a tab and a plugin of its own; per character): shows how many enemies are still alive in your dungeon
  room and where they are, even if the game does not show them on low graphics settings.
  - **Show how many enemies are left** (on): a small box with the number of enemies left, how many there were, the
    wave (*wave 2 of 4*), and what happens next: how many waves are still to come, and which door opens when the
    room is clear. Enemies that no door needs are marked *optional*.
  - **Show a small map of the room with the remaining enemies** (on): red dots are enemies, orange dots are optional
    enemies, purple dots are allies, and the white arrow is you. **Width** (160 to 500). The Room Map is hidden
    while the small Dungeon Guide is open, because the guide shows the same map.
  - **Show an arrow to the nearest enemy when it is out of view** (on): an arrow at the edge of the game window, with
    the name and distance of the enemy. **Show at this many enemies or fewer** sets when it appears.
  - The box counts every enemy that the game client reports, not only those on your screen, so your graphics
    settings make no difference. The rooms, waves and doors of 85 dungeons come from BABEL by Rubito. In other
    dungeons, the app learns how many waves a room has from your own runs, and says *More enemies may come.*
    until it knows.
  - Allies are not counted. The game lists Susano-o with the enemies when he fights on your side in Mound of
    Masakado, but the box and the arrow leave him out.
- **Target Frame**: **Show Reflect, Drain, and Weakness effects** (on): chips under the HP bar, from
  the game's own demon data. First, always all of them: what the target reflects (red, ↩) and
  drains (purple, ♥): don't hit it with that. Then, where there is room, its strongest one or
  two weaknesses with the damage they take (green outline). The codes: SLSH Slash, THRU Thrust,
  BLNT Blunt, HGUN Handgun, PENE Penetrate, SPRD Spread, FIRE, ICE, ELEC Electric, FRCE Force,
  XPEL Expel, DETH Death, MYST Mystic, NERV Nerve, MIND Mind, WRDS Words of Power. *Inactive buffs and debuffs on enemies*: what to do with watched target effects that aren't on (*Hide*
  for new characters).
- **Party Frames**: **Enable the Party Overlay** (on for Enhancement and Support Bullet, off
  otherwise), **Show party members’ demons**, **Highlight debuffs on party members in red** (every
  debuff on a member, in a row of its own under their buffs, so you see what to cleanse; on for
  Enhancement and Support Bullet),
  **Merge the SMT party window into the overlay** (on), **Enable HP Focus** (off), *Inactive party buffs*.
  - **Merge the SMT party window into the overlay**: no names or bars of its own. Instead, under each member's
    row in the game's own party list, a box with the buffs you watch on them and, beside it, a
    box with their demon's name, HP and buffs. A buff's time turns orange while it runs low and
    red, blinking, near the end, as on your own buffs. Click a name (or the demon's small picture) in the game's list
    to target them, also with a skill queued: the game does that, the app clicks nothing. The
    strips follow the game's list and hide while that list is closed; they can't be dragged.
    A member's debuffs get a second line under their buffs. Where the game's rows leave no room
    under them, the strips go beside the rows instead, with smaller icons, the debuffs after the
    buffs. A strip under a row is as wide as the row; with nothing to show it says so (*too far
    away*, *no party buffs selected*). Untick it for the party frames' own window.
  - **Enable HP Focus** (off; with the merged party window): each member's HP in big numbers over
    their row in the game's party list (all but the demon's picture), red at 30 % or less, with
    a thin HP bar under it. Clicks still go through to the game's row.
  - **When a party member dies** (for healers and supports): **Flash their party frame red until
    they are revived** (on): a red edge round them, bright then dim, with *DOWN* over their HP.
    **Display an in-game banner announcing that a party member is down** (on): *Friend is down* in red at the top of the game for 8
    seconds (the callouts' banner; it shows even with the callouts off). **Play a sound once per death** (on):
    a ping. **Also trigger for their demons** (off) and **Only in dungeons**
    (off). A member is down while their HP is 0. These alerts belong to the Party Overlay: while **Enable the
    Party Overlay** is off, there is no banner and no sound. Reviving stays your job: nothing is clicked.
- **Equipment Durability** (on; switched on and off on Tools, Repair, **Enable the Equipment Durability overlay**): one line, like the game's own, *Equipment Durability (75%)*:
  all your gear's durability together. Its **+** opens every item with a durability, worst
  first (**–** folds it again), as *name  current / maximum* (the game rounds down: 29.8 shows as 29); a click into
  the game closes it. Once a piece reaches its warning (Tools, Repair), the line blinks red:
  *Warning: Grid Top at 7 / 30*, and pieces at or below their warning are red in the list.
  What goes in the Ammo slot (bullets, attack books) has no durability and is left out; what of
  it expires (a cursed bullet, say) is listed under a line at the bottom, with the days left.
  **Restore durability with Repair Kits**, under the list, uses your repair kits right away
  (the same run as after Repair All, with Tools, Repair's settings): the list closes, the
  inventory opens, and the durability line says how it goes. Keep the mouse still meanwhile.
  The durability is read from the game as you play; item names are looked up once in the
  background (a minute at most) and kept, so a new item shows as *Item 12345* until then.
- **Move overlays**: clicks go through the overlays to the game, so they never get in your way. Their
  ⚙ and quick settings take clicks. **Unlock this character's overlays to drag them** lets you
  move them; a click into the game locks them again. **Arrange Overlays…** moves them in a window
  of the app's own instead: each overlay as it looks unlocked, at its size and place, on a
  stand-in for the game window (on Windows, a picture of it). Drag them, then **Save** (**Reset Positions** puts them back where they start). Nothing is clicked over the game, so a fullscreen
  game that minimizes when something else is clicked (on Linux) stays as it is. Overlays tied to
  the game's own windows (the party beside the game's party list) aren't in it.
- **In-game overlays** (for all characters): **Show in-game overlays** (on) turns every overlay over the
  game on or off at once; the app's icon in the notification area has the same switch (right-click
  it: *Hide Overlays* / *Show in-game overlays*). **Play sounds even while all overlays are
  hidden** (on): untick it for silence too while they are off. **Refresh speed** (Normal): how
  often the overlays follow the game, a slider with three stops. *Slow* is lightest on
  the PC; *Fast* follows the game about twice as often as Normal (smoother cast bars, the
  overlays hide quicker when you talk to an NPC) for about twice the CPU. Whatever the speed, a
  slow PC still slows the overlays down by itself rather than stutter.
- **Game Clock** (a tab of its own; per character): **Enable the clock on the compass** (on) shows the
  time in the game, the Moon and the server's time on the game's compass window. **Style**: *Card
  under the compass* (all of it, with how long until the next Full Moon and New Moon; the default),
  *Strip under the compass* (the Moon, when the next Full Moon begins by your PC's clock, and the
  server's time) or *In the compass title bar* (in place of the game's own *1/8 MOON 12:41*; the small
  button at its end stays free). The preview shows the selected style. **Text size** is for the card
  and the strip: up to 9 they are as wide as the compass, larger text makes them wider. The clock
  follows the compass when you move it, hides with it, and lets your clicks through. A day in the game
  lasts 48 minutes; the Moon changes every 24, and is full every 6 hours 24 minutes. The server's time
  is GMT+9, the time zone the game's quests give for the daily reset (4:00 AM), worked out from your
  PC's clock.
- **Death Recap** (a tab of its own; per character): **Show the Death Recap when your character
  dies** (on): when you die, a red box over the game (top middle, under the target frame) says what hit
  you in your last 5 seconds. **Width** and **Text size** set how large it is; the preview shows a made-up death
  (smaller there when it's too wide for the card).
  - It is titled *You died to Sol Niger*: one line per hit, how long
    before the death (*−1.6s*), who and which skill with its element (*Belphegor · Mabufudyne
    Ice*), the damage and your HP after it; heals in green (the game doesn't say whose). Several
    hits of one skill are one line; damage with no skill seen landing on you just before (an
    attack, damage over time) is *Damage (unknown source)*. Under them, how far you were from
    what killed you. It goes when you're revived, after a minute, or with its ×. Only your own
    deaths: nobody else's numbers, nothing saved.
- **Bag Space** (**Bag and Supplies**, a tab of its own; per character): **Show available inventory space** (on), a
  small badge (bottom right), *Bag 41 / 50  9 free*. Orange at **this many free slots or fewer** (5), with
  one chime (**Play a chime when inventory space is low**, on; it plays with the badge off too), red and blinking once the
  bag is full; **Text size** sets how large it is. Your bag's size is read while the inventory window is open (50
  until then). The preview shows the badge in all three states, and the supplies' badge.
- **Supplies** (on the same tab; per character): items you never want to run out of. Type a part of a name and
  click **+ Add** (Enter adds the first), then set **Warn under** for each (5 at first; ✕ takes
  one off). **In your bag** shows how many the logged-in character carries: green when enough,
  orange under it, red at a third or less. **Show an in-game badge when a supply item is running low** (on): an
  orange *Supplies running low* badge (bottom right, above the bag badge at first) listing each short
  item with its icon and *3 / 10*. **Show a warning banner when you enter a dungeon without enough supplies** (on): an
  amber *Low on supplies* banner for 6 seconds (the callouts' banner; it shows even with the
  callouts off). **Play a chime when a supply item is running low** (on). Counted in your bag every 2 seconds.
- **Multiple monitors**: **Show overlays for all clients whenever any game window is in the foreground** (off; for all
  characters). Usually a client's overlays show only while its game window is in front. With
  this on, every client's overlays show while any of your game clients is in front, for a
  client on each monitor. They don't show while another program is in front, on a minimized
  client, or on a client whose game window is mostly covered by another window (Discord, a
  browser, the other game: a quarter of it or more). Overlays are drawn above every window, so
  if the game windows overlap a little, one client's overlays can still cover the other's
  game: that can look odd or get in the way. Turning it on asks first.

### Buffs (in the Overlays tab)

The Buffs tab inside the Overlays tab (after General): what this character watches, the sounds, and what
*inactive* means.

**Sounds**

- **Play sounds for tracked buffs**: *Running low* plays once when a watched buff turns red;
  *Ended* plays once when a watched buff runs out. Buffs on the rotation bar, and any buff
  lasting a minute or less, play no sounds (short buffs come and go all the time).
- **▶** plays the sound, **Choose...** picks your own `.wav`, **Default** goes back to the app's chime.
- **Mute all of the app's sounds** (off; for all characters; also the mute hotkey).
- **Use system sounds instead of the app's chimes** (off; for all characters): pick one of
  Windows' own sounds for *Running low* and for *Ended* (the list is what Windows' Sound settings
  have on your PC: Asterisk, Exclamation, Notification, Calendar Reminder...; ▶ plays it). A sound
  file you chose above still wins. On Linux (through Wine) there are no system sounds to pick:
  the app's chimes play.
- **Short buffs are quiet**: a buff on the rotation bar, or one lasting a minute or less, plays no
  *Running low* or *Ended* chime (they come and go too often). Give one a sound of its own with
  its **♪** (below) to hear its last seconds.
- **A sound of its own** (the **♪** by a buff in *Tracked buffs*): the buff counts down its last 5
  seconds with it: once at 5 seconds left, twice at 4 (500 ms apart), three times at 3 (333 ms),
  four times at 2 (250 ms) and five times at 1 (200 ms). Pick *the chime* or *a sound file*; *Play Sound* tries it, *Turn Off Countdown* takes it away. The ♪ is lit for a buff that has one. This plays
  whether or not *Play sounds for tracked buffs* is ticked.

**Tracked buffs**

The list of what this character watches. Next to a buff:
*bar* (it shows on the rotation bar; *bar + list* on both), *reminder* (Remind is ticked), *duration not learned yet* (its length
isn't learned yet), *hidden* (watched, but switched off in the overlay's quick settings).
The live time left is on the overlay in the game, not here.

- **Choose Buffs**: every buff in the game, to watch by hand (next section).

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
| **WHERE** | switch between *auto*, *bar*, *list* and *both* (see [The words](#the-words)) |
| **REMIND** | keep it showing, greyed out, while it's off |

### Tools tab

A row of tools, each with its own page: **Repair**, **Auto Mixing**, **Teleporter**, **Gear
Swapper**, **Bazaar Checker**, **Material Tank Lookup**, **Dungeon Guide**, **Quest Tracker**,
**Callouts**, **UI Fixer**, **Run Log**, **Fusion Helper** and **Item Lookup**. The row goes on a second line when the window is
too narrow. The Tools tab opens on the one you used last.

Each tool's page (but Item Lookup's, whose right half is its Selected item) has its settings on the left and a **Preview** on the right: the tool at work, played
in a loop while the page shows, like the Overlays tab's previews. The tools' own panels and overlays in
it are the real ones with made-up items (the prices in them are the Bazaar Checker's copy); the game's
windows around them (the Bazaar Post, a stall, your bag, the Material Tank, the equipment, the Item
Depository List) are simple stand-ins, with the game's item icons from your game folder. A preview
reads nothing from the game, saves nothing, and takes no clicks or keys. (The previews of the
Quest Tracker and the Dungeon Guide are still pictures. The Dungeon Guide's shows the guide the way it opens:
large, small or as its header only.)

### Repair

**Repair All** puts a button next to *Repair* in any repair window. It repairs every item the
window offers, one by one, and checks each payment.

- **Enable the Repair All button** (on): untick it and no Repair All button shows in repair windows.
- **Spending limit per run** (Macca): no new repair starts once this much is spent.
- **Close the repair window when finished** (on for new characters).
- **Repair only items that have reached their durability warning threshold** (off): Repair All repairs just the pieces
  the durability overlay warns about, and leaves the rest.

**Equipment Durability** (right under Repair All). **Enable the Equipment Durability overlay** (on):
the durability line over the game (only here: its ⚙ has its sizes). **Durability warnings**: when a piece
warns, in the durability overlay and for *Repair only items that have reached their durability warning threshold*, by its
maximum durability:

- **[6] for a maximum durability of 1–15**: rings and the like, with little durability.
- **[8] for a maximum durability of 16–25**, **26–40** and **41 or more**.

Each is the durability left at which a piece warns (up to 15 for the first, as no piece in it
has more).

**Repair Kits.** A repair can fail on single durability points, and every failed point lowers
the item's *maximum* durability. Repair Kits win it back (never past the item's original
maximum). Using a kit lists only the items that lost some, so an empty list means nothing was
lost and no kit is spent.

- **Ask to use Repair Kits after Repair All** (on for new characters): once the repairs are
  done and the repair window is closed (by Repair All, or by you), if you hold kits, a small
  window asks *Use Repair Kits now?*, and the mouse pointer moves to it (just above its
  buttons, without clicking). **OK** opens the inventory (kits only work from there)
  and uses kits on the first item the list shows, one after the other, until the list is empty,
  the kits run out, or the most per run is reached. **Cancel** uses none.
- **Use Hyper Repair Tools when all other kits have run out**: Repair Kits (a random amount)
  always come first, then *Repair Tools* (*Repair Tool (Non-Trade)* first); *Repair Tool (Hyper)*
  and *(Hyper, Non-Trade)* (always 5 points) are only used when this is ticked.
- **Most kits per run**: the most kits one run may use (default 20).

Repair All clicks the game's buttons like you would; automation may be against your server's
rules, so check them first.

**Keep the mouse still while it works** (the status next to the button says *hands off*). It
moves the pointer onto each button and only clicks once the game itself shows that button
under the pointer, so if you move the mouse, nothing is clicked by mistake: it puts the
pointer back a couple of times, and if it still can't, it stops (*Stopped: the mouse moved*).
Just start it again; items already repaired stay repaired, and a confirm popup it left open
you can answer yourself. The same goes for repair kits.

**Stopped: the pointer is held**: the pointer doesn't stay where the app puts it, because something
on the PC keeps moving it back: a drawing tablet or pen, a controller-to-mouse program
(DS4Windows, reWASD, Steam Input), remote play (Parsec, Moonlight, Steam Remote Play), mouse
sharing between PCs, or a program that locks the cursor. Then Repair All, the repair kits and
the Gear Swapper can't click anything, and stop at once saying so (with such programs that are
running). Close it, or switch a tablet to mouse mode, and start again. The debug report's
*Mouse* section lists them too.

**Never dropped, never sold.** CLEAR-B Overlay never drags an item out of your inventory (that
drops it) and never sells anything. This is built in, not a setting: Repair All can only click inside
the repair window, the kit window and their confirm popups, and the only items it uses are
repair kits. Each other automation (Auto Mixing, the Teleporter, the Gear Swapper, Store in Tank,
the UI Fixer) has its own limits, in its section. Anything else is refused before it reaches the game.

### Auto Mixing

Repeats an Item Mix recipe on the character picked on the left until the ingredients run out, at
about a second a mix: it opens Item Mix with the inventory's **Item Mix** button (or, if that
can't be used, PC → Item Mix), puts the two ingredients in, mixes, closes the window right after
the result and starts again. Like Repair All it uses IMAGINATION's bot bundle.

- **Recipe**: *Orb of Swiftness* (4 + 4 Orb of Rapidity), *Hustle Drink*
  (7 Orb of Swiftness + 20 Taurine Drink) or *Hyper Gemstone* (7 Orb of Swiftness + 3 Precious
  Egg, in inventory slots 1 and 2), and any you learned. Below it: how many mixes your inventory
  allows; for Hyper Gemstone, how many Precious Eggs to buy (they cost MF: it never buys them).
- **+ Learn a Recipe**: put the two items in inventory slots 1 and 2, enter how many of each one
  mix takes and press OK. It opens Item Mix by itself, does ONE test mix, finds the new item and
  adds the recipe (named after it, with the amounts the mix really used). For a recipe that
  takes the same item twice, tick *Both are the same item*: one stack in slot 1 is enough. The
  window shows your inventory as the game draws it, updated every second: *1* and *2* mark the
  slots to fill, with the items' own icons, green when they hold enough and red when not; *+*
  the free slot the new item lands in; and with the same item twice, *S* the free slot the split
  stack goes to. A line under it says what's right or missing. The items this server added
  itself (numbered 120000 and up, such as Hyper Gemstone) show without an icon. **Delete Recipe**
  removes a learned one.
- **The same item twice** (Orb of Swiftness, or a learned recipe like it): one stack is enough.
  It splits it evenly with the inventory's **Split** (the new stack goes to the first free slot),
  so both last the same number of mixes, and splits again when they run low.
- **Mixes**: how many, 0 for until something runs out.
- **Buy the required Taurine Drinks first. Stand next to the Taurine Drink vendor.** (Hustle
  Drink only, on). It buys them in rounds of up to 4000 (what one Buy takes), mixes until they run
  out, then buys the next round. Before every Buy it checks that the window shows Taurine Drink, at most 100 macca
  each, and the amount and total; after it, that the drinks arrived and no more macca was spent.
  Otherwise it stops.
- **Start** / **Stop**. While it mixes, the character's other overlays hide, a small bar over
  the game shows how far it is, and
  **Escape** (pressed anywhere) stops it after the current mix. It ends by itself when an
  ingredient runs out, and stops when something unexpected shows up, saying why in the log. If
  the game is slow once (*the game did not respond in time*), it closes the mix window and tries that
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

### Teleporter

Every Ariadne's Thread destination in one large window over the game. It opens as soon as the
game's *Choose Destination* list does: use your Ariadne's Thread or the Ariadne skill yourself, then
click a place in the window. The app scrolls the game's list to the place with the mouse wheel,
double-clicks it and answers the game's *You are warping to ... Is this okay?* with **Yes**, but only
when that question names the place picked. Settings are per character.

- **Enable the teleport window** (on). It closes with the game's list; its **×** closes only the window,
  so you can pick in the game's list.
- **Window style**: *Groups with large pictures* (the game's groups on the left, the picked one's
  places beside them), *All destinations at once* (all of them in one list) or *Favourites first* (your
  favourites big, the groups as tiles below: a click opens one). The preview under it shows your
  own destinations; the window's ⚙ has the styles too.
- **Window size**: 60 to 150 %, but never larger than the game window.
- The **★** on a place keeps it in your favourites (at most 20); hover over a place for its ☆. The
  **search box** finds places by any part of their name or group; Escape empties it. While the
  overlays are unlocked, drag the window anywhere.
- **Hotkeys**: Ctrl+F1 to Ctrl+F12 (Hotkeys tab) warp to your first 12 favourites. They open the
  game's list themselves, as set under *Ariadne skill and hotkeys*:
- **I have the Ariadne skill (from Diaspora)**: then it opens the list with the skill instead of
  an item. Put the skill on your skill bar, click **Set Key** and press the key it is on, as you
  mapped it in the game: any key (=, Num 1, F13...) but Enter, Tab, and Shift, Ctrl, Alt or the
  Windows key alone (Escape cancels). A key combination (Shift+4) can't be used: give the skill a
  key of its own. That key is the only one it ever presses.
- **Hotbar page** (beside the key): the page of your skill hotbar (1 to 10, as shown between
  its ▲ and ▼) the Ariadne skill is on. Before pressing the key, the app turns the hotbar to that
  page with ▲ or ▼ if another one shows, and back to that one after the warp. Those two arrows
  are all it clicks on the hotbar; if it can't read the page, it stops before pressing the key.
  **Don't switch** (the default): the key is pressed on whatever page shows.
- Without the skill it uses an **Ariadne's Thread from your inventory** (any version that opens
  the destination list). With none, or if it doesn't open the list (an expired one), it plays a
  low "failed" sound and says why in a popup over the game and here. It never uses another item.
- **Favourites**: the list on the left is grouped as in the game (Home III, Shinjuku
  Babel, Dungeons, Other Dungeons, the fields...): a place is known by its group, so Home III's
  Terminal and Arcadia's are different places. **Add** (or double-click), **Remove**, **Up** and
  **Down**, or drag one to where you want it; at most 20. Their order is the hotkeys' order. Places
  without a picture show their initials in the window.
- **Picture** (for the place picked on the right): **Add Image** takes a PNG or GIF file;
  **Screenshot** opens Windows' screen snip (as Windows key + Shift + S does): draw a box around
  what you want, and that becomes the picture. Either way its middle square is used, made 96
  pixels, and kept in `%LOCALAPPDATA%\CLEAR-B Overlay\places` for all characters, over the
  app's own picture. **Default** goes back to the app's picture (or the initials).
- **F10** works as the Ariadne skill's key too. It is Windows' menu key, which puts a window in
  "menu mode" that swallows the next click; the app ends that mode right after pressing it.
- **Picking the place**: a double click on it, which picks it and asks in one go. On some PCs
  Windows doesn't take that double click ("Windows took no input"); the warp then stops, and from
  then on the app picks the place with one click and presses **Warp**, which takes a moment
  longer. Click the place again.
- Which destinations a character has depends on how far along the story it is. Until a
  character has warped with the app once, the left list shows every destination; after
  that, its own. A place it doesn't have fails with *is not in this character’s destination list*.

Hands off for the second it takes: it moves the pointer like Repair All does, and the
character's other overlays hide meanwhile. It never warps while Repair All or Auto mixing runs.
Before clicking, it checks the rows the window shows against the list (headings and places sit
at different indents), and stops if they don't match; it clicks only inside the Choose
Destination window.

### Gear Swapper

Your gear, saved as sets per character, put on with one click.

- **Save Current Gear**: type a name, and the set is what you're wearing now (all 15 gear slots:
  head, the two licenses, body, arms, underwear, feet, COMP, ring, the four accessories, weapon,
  ammo). Each piece is the exact one you wear (a +3 isn't taken for a +0); if it's gone, the same
  item will do. **Rename** (the set's name becomes a field: Enter keeps the new name, Escape the
  old one) and **Delete**.
- A set shows where each piece is now: **worn**, **in your inventory**, **box: ...** (a depository box),
  **in your bazaar**, or **not found**. The game only has a box's items once you've opened that box
  since logging in; the app remembers what it last saw in each box (per character), so after a
  restart a set still knows where its pieces were last seen.
- **Setup** (on the gear sets bar, until your boxes have been seen once): open the Item Depository
  (its NPC or the Remote Item Depository skill), and it opens each box once and closes it again
  with the list's **Close**, then closes the depository with **Close All**. A box window over the
  list is moved off it first. Do not move the mouse while it runs. While the app is still finding
  your depository in the game, opening your inventory (the game's **ITEM** button) speeds it up.
- **Equip Set**: what's worn stays; a piece in your bag is double-clicked (the game puts it on and
  takes off what was in that slot; both stay in your bag). With pieces in depository boxes, in
  this order: it asks you to open the item depository (its NPC or the Remote Item Depository
  skill) and waits for its list;
  opens each piece's box (a click on its row); drags the piece onto the bag slot of what you
  wear in that slot (the two swap places), or double-clicks it out if nothing is worn there;
  closes the depository (**Close All**); once the conversation is over, opens the inventory; and puts
  everything on. A piece in your bazaar or not found is skipped, and the rest is put on; at the
  end it says what was equipped and what wasn't, and why. Hands off while it runs. If a box's
  window or the Item Depository List overlaps the inventory (or the list), it is moved first, by
  its title bar, to the nearest free place; the inventory itself is never moved.
- **Your PC's double clicks**: with pieces in boxes, a piece already in your bag is put on first,
  while the depository is still closed. If the game doesn't take that double click (seen on some
  PCs, where Windows' clicks don't reach it as a double click), nothing is taken out of a box: a
  swap takes off what you wear in that slot, and it would be left empty. The app remembers it,
  and says what to check (Windows' double-click speed, programs that work the mouse).
- **Show the gear sets bar in-game** (on this tab, for the picked character): switches the
  bar on or off, as its own ⚙ does; once it's off, this is where it comes back.
- **What you wear** is checked against the game's own mark on worn pieces (the **E** in your
  inventory): a piece marked worn counts as worn and is never double-clicked (that would take it
  off), and a worn-gear read that disagrees with the marks (an old one, from before you re-entered
  the game) is looked for again.
- **Safety**: it only ever double-clicks pieces of the set in your bag or in a box, clicks a box's
  row in the Item Depository List and the list's **Open**, **Close** and **Close All** (never
  **Rent**, **Extend** or **Search**; the list's × only if Close All left it open), and moves a
  piece from a box onto the bag. It never presses on the
  inventory window to move anything out of it (the game's drop), and never stores anything by
  dragging from the inventory (only a swap started on the box puts the worn piece there): the game must show the pointer over the box's slot before the button is pressed, and
  its pointer position inside the bag slot before it is let go (else it goes back to the box).

### Bazaar Checker

- **Bazaar Post**: **Show a price check beside the Bazaar Post** (on; for all
  characters). While
  your Bazaar Post (Comm, Bazaar Post) is open, a panel sits beside it with two tabs.
  **Buying**: a search box for any item (Enter checks the first match). **Selling**: the items in
  your bazaar and those in your inventory, each with its icon and count, with a search box of its
  own: type a part of a name to see where you have it (which box, the bazaar, the inventory). Only items that can be
  traded and put in a bazaar are listed. Each item shows its price: *≈ 200k*, the median of
  its sales, or *from 250k*, the cheapest on sale when there's no median. An item sold fewer
  than 5 times in all has no median; from 2 unmodified sales in the last 7 days it gets a
  *7-day median* instead (read from the site's recent sales; two sales can be far apart, so it's
  a rough guide). **Check** shows its
  prices in the panel: the median and the middle half of the sales (all sales since
  2026-10-11, modified items left out), how many sold and how many in the last 7 days, and
  what's on sale now, cheapest per item first (the cheapest unmodified one in green): the price
  each, the stack, the stall's title and whose it is, the zone and stall, how long it's been
  there. **Open on website** opens the
  item on new-moon-bazaars.link (its owner agreed to the app using its data), and **← Back**
  goes back to the list. A listing's **Map** shows where its stall is, on the game's own map of
  the zone (Shinjuku Babel, Community Area and Home III; a zone added later shows on a plain
  background): every stall of that zone seen with something on sale (they're remembered, so the
  map fills in as the prices update; grey dots, brighter for those with something on sale now),
  that one marked in green, and, while you're in that zone, you in pink, live: an arrow the way you last
  walked, a dashed line to the stall, and how far it is and which way (*About 3,700 away,
  south-west of you*). Under it, how old the prices are (the site reads each zone of the game
  every 15 minutes) and when the next update is due; the line turns pink when they're over 40
  minutes old. The prices are fetched while a price panel is open (and for the Wishlist, see
  below), one file for every item, and only when the site has new readings. The panel opens on
  the tab you used last. The panel sits on the left of the window (the game's item tooltips open to the
  right), on the right only if there's no room. It also shows while you set up your bazaar. A
  bazaar that isn't set up yet is read too. Its **×** folds it into a small price-tag button on
  the Bazaar Post's title bar; a click on the tag opens it again just as you left it (the same
  tab, item or map).
- **Item Depository**: **Show a price check beside the Item Depository** (on). A small price-tag
  button sits on the Item Depository List's title bar (or on a box's window while only that is
  open); click it for the same panel, on the right of the list (the box windows' tooltips open to
  the right, and they usually sit on its left). Click the button again to close it; it also
  closes with the depository. It works while you talk to the depository's NPC too. Nothing is
  read until you click it. Its **Selling** tab lists each of your boxes that holds something
  that can go in a bazaar, by the name it has in the Item Depository List (until the app has
  seen the list, they're Box 1 to Box 10), then your inventory. Amounts update on their own;
  only an item coming or going redraws the list.
- **Another player's stall**: **Show prices when hovering over items in other players’ stalls** (on). While you look at another player's bazaar stall in the game, a panel sits
  on its left (where its map opens too): hover over a listing and it shows what this stall asks
  (green: more than 10 % under the usual price, red: more than 10 % over it), the bazaar median,
  the cheapest in another stall (and in which zone and stall; this stall's own listings never
  count), how many sold and how old the prices are, with a link to the item on
  new-moon-bazaars.link. With fewer than 5 sold in all there is no median: the 7-day median
  shows instead (2 or more unmodified sales in the last 7 days), else *no data*. **Find Cheapest Stall** (there only while another stall asks less; else the panel says *No other stall has a lower price*) opens the item's prices in the panel, with the map of the cheapest other
  stall (Bazaar Checker's own: every listing has its **Map**; **← Back** returns to the stall's
  prices). The stall's price is read off the listing; the listing's name gives the item (items
  sharing a name with another get *no data*).
- **Show prices when hovering over items in your inventory, depository, and Material Tank** (on): hover
  over an item in your inventory, the depository (its boxes and its own Inventory window) or the
  Material Tank, and a small label beside that window's top right (clear of the game's own
  tooltip) says its median price (or the cheapest on sale) and what your stack is worth (*Your
  12: ≈ 6,000,000*). Items the site knows nothing of get no label. A box's items show once the
  app has found your depository in the game's memory (see the next point), and once it knows
  the box's name (from the Item Depository List: two boxes of the same name can't be told
  apart).
- **The first time after the game starts**, the app needs 20 seconds or more to find your
  bazaar's and depository's items in the game's memory (in the background; the lists say
  "Looking for them" meanwhile). It remembers where while that game runs, so CLEAR-B starting
  again (after an update, say) doesn't search again. Like the overlays' quick settings, the
  panels take the keyboard while the cursor is on them, and the overlays stay. Once you click
  into a search box (here and on the Material Tank), it keeps the keyboard even with the cursor
  elsewhere, until you click somewhere else (the game, say) or press Escape. They only read;
  they never click the game.
- **Wishlist** (on the right of the Bazaar Checker page): items you're looking for. Type a part
  of a name under **Add an item** and click **+ Add** (Enter adds the first match), or click
  **☆  Add to Wishlist** under an item's name in any price panel (Check in the Bazaar Post's or
  depository's panel, or Find stall with best price); there it turns into **★  On Your Wishlist**
  with its price box, and a click on the star takes it off the list. Each item has an **At
  most** price: a listing at that price each or less counts (empty: any listing counts; *800k*
  and *1.5m* work too). The list shows each item's usual price and what's on sale now (green:
  how many at your price, from the cheapest; else the cheapest on sale). When a new listing at
  your price comes up, a popup over the game says which item, its price, your limit and the
  usual price, and where (zone, stall, the stall's title), best deals first; several new
  listings of one item show as one, the cheapest with how many more. **Show Stall on Map** (or
  **Map**) shows the stall on the Bazaar Checker's map, with you on it while you're in that
  zone; **Open on website** opens the item on new-moon-bazaars.link. Each listing is told about
  once. Those already on sale when you add an item, or raise its price, aren't: the list shows
  them. **Show an in-game popup when an item is listed** and **Play a sound with the popup** (both
  on) turn those off; the popup doesn't show while all overlays are hidden. The prices are
  checked in the background only while a character is in game and the list has items, once per
  round of the site's readings (about every 15 minutes, after its last zone is read), so a popup
  can come up to about 15 minutes after the listing went up and it may be gone already. It only
  reads.

### Material Tank Lookup

**Enable the Material Tank search box** (on; for all characters). While
the game's Material Tank is open, a search box sits on top of it. Click into it and type a part
of a name (several words: all of them must be in the name): it lists what matches, with the
page it's on, how many you have and the most the tank holds; the page you're on is green. The
top right says which page the tank shows. Escape clears it and gives the keyboard back to the
game. The first time after a login, the app needs a few seconds to find the tank's contents in
the game's memory. It only reads: it never clicks the tank or turns its pages.

**Enable the Store in Tank button** (on; for all characters). While your inventory
is open, a button sits under it, in the overlays' look: *Store in Tank (5)*, the number being
the stacks in your bag the Material Tank takes. A click opens a list of them, one line per item
with how many you hold (and in how many stacks). Tick what to store (**Select All**, **Deselect All**), then **Store**: it double-clicks each ticked stack, which stores the whole stack in the
tank (the tank needn't be open), and waits until the stack has left your bag before the next one.
The next stack goes as soon as the store cast is over (about 0.75 s a stack); a double click the
game didn't take is given once more. A stack still there once its cast is over (the tank holds
the most of it, or the cast was interrupted) is skipped at once, with the other stacks of that
item; how it went shows next to the button. What you untick stays unticked next time (per
character).

Hands off while it stores: it moves the mouse like Repair All, and Escape stops it after the
stack under way. Only your bag is looked at, never the inventory's other tabs. It only ever
double-clicks an item the Material Tank takes: the app knows the tank's whole list (it lists
every kind it holds, also the ones you have none of) and learns a new kind when you open the
tank. It checks the bag slot right before each double click, so a healing item, a repair kit or
an Ariadne's Thread is never used. It never runs while Repair All, Auto Mixing, a warp or a gear
swap runs. Automation may be against your server's rules, so check them first.

### Dungeon Guide

The Dungeon Guide opens in-game when you enter a dungeon and closes when you leave it. The dungeons' maps,
steps, enemies, affinities and drops, and the quests' steps, come from BABEL (MegaTen Player Tools) by
Rubito, with their permission (MIT licence). They are taken from the public server's scripts, not NewMoon's
live server, so some details may differ in the game. They are in English in every language of the app.

- **Automatically show the Dungeon Guide when entering a dungeon** (on; for all characters).
- **Open the guide as** (for all characters): *Header only* (the default: folded to its header, which pulses for a
  few seconds), *Small guide*, or *Large guide*.
- **The guide has a map of the floor you are on**, with your position and the enemies that are still alive. In 85
  dungeons, it has steps as well. It comes in two sizes. Three symbols in its header switch between them:
  the four arrows open the large guide, the small screen opens the small guide, and **–** shows only the header. The
  symbol of what is shown now is left out. Selecting the header itself does nothing: that click goes to the game.
  The guide has one position for all sizes: its top left corner stays where it is, and moving one size moves all of
  them. If a size does not fit into the game window there, it moves only as far as needed. The large and the small
  guide each keep their own width.
  - **The large guide** has the map of the floor on the left: its walls and doors (orange), you (the white arrow),
    the enemies that are still alive (red, or orange for optional enemies), an ally who fights on your side
    (purple), the groups you have cleared (a green ✓), and the locations of the step shown (orange, with their names). Groups of other steps have the number of their
    step, or a + for optional steps. Hover over a location to see what it is. Select a floor above the map to look
    at another map. Under the map is the current wave: how many enemies are left, and how many there were.
  - On the right is the **Steps** tab. A green ✓ means that a step is done, and the current step is highlighted in
    orange with its text, its waves, and what you need for it. **More Details** opens the rest. The steps follow
    you automatically, by the floor you are on, the enemies you defeat, and where you walk. Select a step to see its
    locations on the map. **Return to My Step** goes back to yours, and so does walking to another floor.
  - **Route 1 of 3**: some dungeons have several routes, for example with different bosses. The guide selects the
    one you entered. Select this line to see all of them, and select another one to see its steps.
  - The other tabs are **Enemies** (each boss and enemy with its affinities), **Drops**, **Players’ Routes** and
    **Your Notes** (your own guide, if you made one).
  - **The small guide** shows only the room you are in, the current step, the wave, and how many enemies are left.
    Between rooms, it shows the map of the whole floor and the text of the step.
  - On a floor that the steps do not cover, the map shows that floor as **This Floor**.
- **In the other dungeons, the map has no steps.** Next to it, or alone on the few floors that have no map in the
  game's files, there are up to three tabs. In a dungeon without any guide, the map opens as soon as enemies are
  near you.
  - **Guide**: the mechanics (each outcome a line, with its numbered steps, where they are, what they need, and
    what breaks it); each boss and enemy with its picture and its affinities in colour (weak green, as extra
    damage: *Elec +100%*; resists yellow, *Fire −50%*; null orange; reflects and absorbs red); then your own
    route, map, bosses and loot.
  - **Players’ Routes**: route pictures that players made for the dungeon, each with its caption and who made it.
    Select one to open it in a large size. ‹ › and the arrow keys go to the others. ×, Escape, or selecting the
    picture closes it.
  - **Drops**: the pictures of the items that drop, with the chance under each (from the boss, the enemies, the
    end chest, and the other chests). Hover over one to see its name.
- Select a line to open or close it. ‹ › go through the floors of your
  own guide. Its ⚙ has the width of each size, the text size, and the settings above. The guide opens every time
  you enter a dungeon and closes when you leave it. With two clients in the same dungeon, it opens on the one that
  entered first. **Don’t Show for This Dungeon Again** (at its end) stops it for that dungeon, and **Show All
  Again** on this page brings those dungeons back. The guide only reads where you are and which enemies are near you. It never clicks anything in
  the game.
- **Your guides**: your own route, map, boss notes and loot for a dungeon, floor by floor, shown
  in the Dungeon Guide with BABEL's data. **New Guide** and **Edit** (or a double click) open the
  guide maker: the dungeon (from the list, or typed), its level and party, then its floors in
  order. **The Floor I’m On** reads which room your character is in, so the guide knows the
  floor when you're there. Each floor has four parts, each behind its tick:
  - *There's a route to follow*: paste the steps (1. / 1) / A) / a. / Step 1: / - ...); a line
    without a number joins the step above, and the preview shows how it was read.
  - *This floor has a map*: **Add Image** (PNG or GIF), **Screenshot** (Windows' snip) or **Paste** (a
    picture you copied); click on the picture to put step 1, 2, ... on it.
  - *This floor has a boss*: its name, what it's weak to, what to watch out for; **+ Add Boss**
    for more.
  - *This floor has a loot table*: the entries divided by *;*.

  **Save** keeps it; **Preview Guide** shows it over the game now, as it will look. **Import**
  and **Export** move a guide as one file (to send to someone, or to take in theirs); **Delete**
  removes one of yours.

### Quest Tracker

**Show the Quest Tracker for this character** (on): your quests in
progress over the game, read from the game every few seconds (reading only), the ones with
something to do in the room you're in first, marked *here*. Click a quest for its current step:
the goals with your kill counts, who to talk to and where (with their face), the answers to
pick. Items to farm or collect are gold, items to bring with you violet. *Hide This Quest*
moves it to **Hidden** at the top; **Show All Again** here brings every hidden quest back. It
starts folded to its header (**+** opens it, **–** folds it again); its ⚙ has its width, text
size and the switch to turn it off. Taller than the game window, it scrolls (the mouse wheel,
or the bar on its right).

### Callouts

Like Cactbot in FFXIV: a sound and a big banner over the game (top middle at first; drag it with
the overlays unlocked, its ⚙ has the text size) for a dangerous cast, an enemy appearing, or
standing too close to one. For all characters. A few times a second the app reads the enemies
around you, what each one is casting, and, for some, where they are (reading only). Abaddon's
flies are left out. Where none of your callouts is for the place you're in, it doesn't: it only
looks once a second whether you're somewhere else now.

- **Enable callouts**, and **Play callout sounds even when the app is muted**: Mute (Ctrl+M)
  is for the buff sounds; this one is for the callouts.
- The list: **When** (*A cast begins*, *An enemy appears*, *You're close to*), **What**, **Sound**,
  **Banner** colour. It comes with Inside Abaddon's, from recorded runs, and for there only (a
  normal Baphomet elsewhere isn't called out):
  - casts: **Sol Niger** (713, Alciel: everyone within 120 to 1 HP; 4.4 seconds; damage,
    knockback and dodging don't stop it), **Black Sun** (8158, Alciel: damage around her, a
    small chance to kill outright; knockback stops it), **Mamudoon** (5039, Baphomet),
    **Evil Judgement** (390, Beelzebub), **Piercing Megidolaon** (1136, Alciel);
  - appearing: **Alciel**, **Belphegor**, **Baphomet**, **Beelzebub** (Beelzebub (Fly) too)
    and **Mot**;
  - **Too close to Abaddon**: within 120 of it. Its 侵蝕の大口 takes half a second and, this
    close, has taken a full HP bar; from further away it hasn't.

  New ones that come with an update are added once; one you remove stays removed.
- **Selected callout**: **When**; **What**: a skill's number (see *Seen Lately*) or its name as
  the cast bar shows it, or an enemy's name (whole words: *Mot* is Mot and Lazy Mot, not
  Mothman); **Cast by**: only that enemy's casts (empty: anyone's); **Only in**: one dungeon from
  the list, a zone's name typed in, or *Anywhere* (**Where I Am Now** fills in the place your
  character is in; one on for *Anywhere* has the enemies read everywhere); **Range**: for a cast, the
  banner says whether you're in it; for *You're close to*, how close counts (the game's units, as
  in its tooltips: Sol Niger's 120); **Banner text**, **Second line**, **Sound** (or **Custom sound**, a WAV), **Banner colour**, **Enable this callout**. **Save**; **New Callout**, **Remove**, **Test** (its
  sound and its banner over the game, wherever you are).
- **Seen Lately**: the casts the enemies around you began, with their numbers and how often, while
  this page is open or a callout is for the place you're in; pick one and **Make a Callout**.

A cast's banner shows the moment the cast begins (or, if that was missed, when it lands): its
name, who casts it and the note, a bar counting down to when it lands (the time is learned, and
the known ones are there from the start), and your distance to the caster: *IN RANGE: 85 away*
(red) within the callout's range, *you: 387 away – safe* (green) outside it. An enemy appearing
is called out once (again after you change zone). *You're close to*: once when you come within
range, then a slim banner with your distance while you stay. Two clients seeing the same thing
call it out once.

### UI Fixer

Your Item Depository boxes' names and window colors, put back after a client crash reset them
(for the character shown).

- **Box 1** to **Box 10**: Box 1 is the top row of the Item Depository List. Each has a name and
  an R, G, B color (0 to 255; the square shows it). A box without a name is skipped; empty R, G,
  B leave its color as it is.
- **Read From Game** (the Item Depository List open): the boxes' names from the list. With a
  box's Settings window open too, that box's color.
- **Fix Names and Colours** (the Item Depository List open): each box with a name here is opened,
  then its **Settings** window; the name (Ctrl+A, then typed) and the color (a click on each
  slider) are changed where they differ, and **Save** is pressed. Hands off the mouse meanwhile
  (moving it pauses the clicks; while it types, it stops that box). **Stop** ends it after the
  current step. It never clicks Reset or Take Out and never touches an item. A color within 1 of
  yours counts as right: the game's sliders have 181 steps for 256 values.

### Run Log

What a dungeon run or a farming session brings in, for the character shown.

- A run starts when you enter a dungeon and ends once you've been out of the dungeons for as long
  as **End the run [120] seconds after leaving the dungeon** says (10 to 900; a death or a short trip out is
  still the same run; also in the run overlay's ⚙), or when you go straight into another dungeon. **Start Farming Run** (or the run hotkey, **Ctrl+R**) starts one by hand,
  outside the dungeons too; the same button (*Stop Run*) or key ends it.
- **Track runs** (on). **Show the Run Log overlay while a run is active** (on): a small
  overlay, top right at first (drag it with the overlays unlocked; its ⚙ has its width and text
  size): the time, *≈ 16.3M / hour* (the loot and the Macca together), the Macca gained, the
  loot's worth and how many items, the XP gained (*+6.2 %* of a level) with about when you'll
  level (left out when that's over 100 hours away), the last three drops with their worth, and
  **Finish run now**, which ends the run there and shows its summary.
- **Entries**: if you enter the dungeon again before the run ends, for example for a short boss fight, it stays one
  run. The run then also shows how many times you entered and how long each entry took on average, for example
  *20 entries, 38 s each*. This appears on the overlay, in the summary, and under Recent runs. The entry that is
  still going on is not part of the average. Runs that you start by hand do not count entries.
- **A summary when a run ends** (on): over the game, the time, Macca, loot, per hour and XP,
  then every drop with its price each and in all, the most valuable first. **Open Run Log**
  goes here.
- Counted from your bag every 2 seconds: what came in counts as loot, what went out doesn't (a
  potion used doesn't lower it). Macca counts Macca Notes at 50,000; Magnetite isn't counted (it
  comes and goes with your demons). The prices are each item's
  usual one (the median, else the 7-day median) from the Bazaar Checker's copy of the prices; no
  extra downloads. Items without a price count as nothing.
- **Last 7 days**: runs, time, Macca, loot and your best hour. **Recent runs**: the last 15, a click
  on one shows what dropped. The last 200 runs are kept in `runs.json`.

### Fusion Helper

**Fusion Helper**: search a demon and see every pair that fuses into it.

- Type a part of its name and pick it (Enter takes the first). Its race, level and how many
  fusions make it; then, if two of your demons make it at their levels now, those pairs
  (**With your demons**); its special fusions (and the plugin one needs); then every pair at the
  demons' base levels: green when you have both, amber when you have one (✔ marks yours). A
  click on a demon's name shows its own fusions.
- **Only pairs I can make now** (off) and **Only demons up to my level** (on: no demon above your level).
- **What Can I Fuse?**: your COMP's demons, and what each two of them make at their levels now,
  highest first. A demon with a Mitama fused into it can't be fused again (the game won't take
  it); it says so.
- **Over the game** (once hotkeys are on): **Ctrl+J** (Hotkeys tab: *Show or hide the Fusion Helper*)
  opens the same search on the game window's left, and closes it again (or its ×). Click into
  its box to type; Escape gives the keyboard back to the game.
- Your demons are the ones in your COMP, read from the game. The rules are BABEL's (MegaTen
  Player Tools, by Rubito: its Fusion Planner's data, from the comp_hack server's rules), so
  IMAGINE may differ here and there; tri-fusions aren't in it. It only reads: the fusing is
  yours, at the Cathedral of Shadows.

### Item Lookup

Every item a ticket or voucher gives and the gear the dungeons drop, with its three **slots** and
where it drops, from two community spreadsheets: the *SnowSheet: New Moon Gear Reference* (by
Darkpawra; the more up to date, so its slots come first) and *DataTickets* (extracted from the game
files: every ticket's choices, and the slots the SnowSheet leaves out, such as defense). Beside each
slot: *SnowSheet*, *game files*, or both.

- **S1 · Set**: the set's pieces, then the set bonus. **S2 · Stats**: the basic stats, in words
  (*Phys. Defense +11*, *Close-range Damage +15%*; *(applied last)* is a percentage applied after
  everything else). **S3 · Effects**: the special effects. A line such as *Partner's* or *While
  Digitalized*, in grey, says who or when for the lines under it.
- **Piece** (under the slots; over the game a drop-down): **Any**, or one of Head, Face, Top,
  Bottom, Gloves, Shoes, Back, Neck, Earring, Ring, Talisman, Extra, COMP, Weapon (every weapon kind)
  and Epitaph. A piece and nothing typed lists all of it. An item's piece is its SnowSheet type, else
  what its name says (*Boots*: Shoes); about a quarter of the items have neither, and show only
  under Any.
- Pick **All**, **S1**, **S2** or **S3**, and type a name, an item number, a line (*Limit Break
  Damage*; *Limit Break Power* finds the same) or, in All, a place (*Abyss Tower - Alice*): the
  items list with the line that matched (the first 300). Enter takes the first. A picked item shows
  its kind (*Top · M/F*), its three slots, **Drops from** and the tickets it comes from; a click on a
  ticket shows its choices, and a click on one of its items shows that item.
- **Over the game** (once hotkeys are on): **Ctrl+I** (Hotkeys tab: *Show or hide Item Lookup*) opens
  the same search on the game window, and closes it again (or its ×). Click into its box to type;
  Escape gives the keyboard back to the game. Its ⚙: **Width**, **Text** and **Results shown**;
  with the overlays unlocked, drag it by its title.
- **On hover**: hover over an item in another player's bazaar stall or the game's Analyze
  window, and a label beside the window shows its slots and where it drops (under the price label,
  when that shows too). In your own bag, boxes and Material Tank it shows once you tick *Also show item
  details in your inventory, boxes, and Material Tank* (In-game panel on the page; in
  the label's quick settings *Also show item details in your inventory, boxes, and Material Tank*; off at first); Ctrl+O on your own items works either way. On a ticket: its choices and each set's bonus (S1), and **Show All Gear in the App**: the app comes to the front on Tools, Item Lookup with that ticket,
  its choices as tabs (*♂ Male · 2 pieces*), the set bonus once and every piece with its stats
  (**Ctrl+O** while hovering over a ticket does the same). On a ticket (and an SI'd piece) the label
  stays a moment when the pointer leaves it, so the pointer can reach the button across other items:
  it goes a third of a second off any item, another item takes its place once the pointer rests on
  it a quarter of a second, and on the label it stays while the pointer is on its button or moving
  (resting a second elsewhere on it, it goes). A label taller than the game window shows in two
  columns (S1 on the left, S2 and S3 on the right; a ticket's choices left, its set bonus right),
  and if that is still too tall, its last lines are left out and it says how many. In the app, a ticket clicked anywhere shows the same. On an upgrade
  neither sheet has (*Novio Ring+1*): its base item's slots, marked so (the upgrade may be stronger).
  Nothing shows for what neither sheet knows (ammo, consumables).
- **SI'd items**: a piece other pieces of its kind were fused into (SI) shows its slots as they
  are: S1 its own, and S2 and S3 each with the piece it came from (*from Magician's Robe (Black)*,
  in purple), read from the piece itself in the game (your bag, what you wear and the depository's
  boxes; not another player's stall). Its label has **Show All SI’d Items in the App** (or
  **Ctrl+O** while hovering over it): every SI'd piece of the character (the one hovered over in the
  game), two to a row, with where it is (*Bag · worn*, a box's name) and each slot's source; the one you
  hovered over first, framed. A box counts once you've opened it since logging in (the game loads a
  box's items then); the list says how many aren't.
- **Another player's gear**: in the game's Analyze window (*Analyze > Human*, the Equipment tab),
  hover over a piece for its label: its slots, S2 and S3 each with the piece it came from when SI'd
  (*Worn by the player you analyse*). **Show All Set Pieces in the App** (or **Ctrl+O** while
  hovering over it) lists every piece they wear on Tools, Item Lookup, the one hovered over first. The
  game keeps the gear of everyone near you without saying whose the window shows, so the app finds
  the player by their SI'd pieces (the window's purple +); the first time it reads for a few
  seconds (*Reading gear…*). A player with no SI'd piece, or with SI'd pieces in the same
  slots as another player you analysed, gets *Could not identify this player*: never another
  player's pieces (a player analysed just now is looked for again at once, *Reading gear…*). The label goes on the window's left, clear of the game's own tooltip. On their list,
  **Save as** keeps what they wear in the app's data folder: their name is filled in (the
  window's second text; its first is their title), to change at will.
  Over Selected item: pick a saved one in **Saved gear sets…** and press **Load Saved Gear Set**
  (picking alone loads nothing); it shows as it was then, with **Delete Saved Gear Set**. Saving
  under a name already saved, and deleting, ask first. **Show My Current Gear** (on the right) shows
  every piece you wear, the same way. A gear set shows under a big *Showing Name's gear set*.
- **Tarot and soul stone**: a piece's tarot (**T**) and soul stone (**SS**, with the slot it's for)
  show under its slots with their effects, in the game's own words (*If Player is LAW:* heads the
  lines it's for), in the label (your bag and boxes, the Analyze window) and in the app's lists.
  Their effects come from MegaTen Player Tools' enchant table (BABEL, by Rubito; MIT licence). A
  bazaar stall's pieces have none: the app reads a stall by the names it shows.
- **In a bazaar stall** with its price panel on, the label goes right under the panel (lined up
  with its outer edge), or on the stall's other side when the panel's map leaves no room under it.
  An item whose name others share shows when they all have the same slots. The label says a stall's
  pieces show as the sheets have them: an SI, tarot or soul stone on one can't be read there.
- **Pieces the sheets don't have** (*Steamgal Mask II*): when worn, SI'd, or with a tarot or soul stone,
  the label shows what is known (*Face · not in the sheets*; S2 and S3 from the pieces they came
  from); in the Analyze window every piece shows.
- **In-game panel**, at the top of the page, has the switches (for every character); Selected item
  is the page's right half. Item names the sheets have
  only in Japanese show with an English name where the game or the SnowSheet has one. It only reads.

### Hotkeys tab

For all characters. **Enable hotkeys for CLEAR-B** (off), then each key, with
**Set** (press the combination; Escape cancels) and **None**. At first: **Ctrl+H** hide / show
all overlays, **Ctrl+M** mute / unmute the app's sounds, **Ctrl+U** unlock / lock the overlays,
**Ctrl+K** restore durability with Repair Kits, **Ctrl+F** HP Focus on / off, **Ctrl+T** focus
target (your target; again to clear it; given once to settings from before, unless taken), **Ctrl+F1** to
**Ctrl+F12** teleport to your favourite 1 to 12, **Ctrl+R** start / stop a farming run (Run Log),
**Ctrl+J** show / hide the Fusion Helper over the game, **Ctrl+I** show / hide the Item Lookup over the
game, **Ctrl+O** open what you hover over in the app, a ticket (every piece), an SI'd item (all of them) or an analysed player's piece (all they wear) (all given once to settings from before, unless taken); *show / hide the app's window* has none until you
set one (keys you hadn't changed from the old Shift+ ones become these). They work only while
a game window is in front, so other programs (a chat, a browser) keep every key, and act on
the character whose game is in front. The game doesn't get a key the app uses; a letter or
digit alone can't be a hotkey. A combination another program already uses can't be set (the
card says so).

### Settings tab

The app's own settings, the same for every character:

- **Language**: English, Español or Português, for the app's windows and overlays. The
  app asks to restart in the new language (or it applies at the next start). Game names (items,
  demons, skills, places) stay as the game shows them, and a text not translated yet stays in
  English.
- **Start minimized to the system tray**: the app starts with only its tray icon showing.
- **Show What’s New**: plays the newest update's *This is new:* tour again (see below).
- **Check for updates at startup**: looks for a newer release on GitHub and asks before installing it.
  Either way, the app also looks quietly every hour (and at start when this is off): when a newer
  version is out, the **Check for Updates** button under the version number pulses and reads *Update Ready*; click it to see what's new and install it. A version you chose to skip doesn't pulse.
- **Dashboard theme** and **Demon layout**: see [Dashboard tab](#dashboard-tab).
- **Apply this theme to the in-game overlays** (on): the overlays take the theme's background,
  borders, headings and text colours, and its font for headings. Warnings look the same in every
  theme: running low (orange), critical and missing (red), HP and MP bars, debuffs, the durability
  warning. Off, the overlays have their own blue-grey look.
- **Report a Bug** (with the GitHub mark): opens a new issue on the project's GitHub page, its
  layout filled in (what went wrong, the version, Windows). Needs a GitHub account; issues are public.
- **Create Debug Report**: for when something is wrong or missing. A window walks
  you through it:
  1. Pick the character the problem happens on and click **Start Logging**: the app now
     records in detail what it sees and does.
  2. Make the problem happen in the game, then come back and click **Done Logging**: the
     detailed logging stops.
  3. Describe the problem in a few words and click **Save Debug Log**: a zip lands on your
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
- **Crash recording** (always on): if the app crashes, or hangs for a minute, `crash.log` in
  `%LOCALAPPDATA%\CLEAR-B Overlay` says what it was doing. If the app didn't close normally last
  time, the next start offers to save a debug report. A game client that crashes is noted in the
  log with its exit code, and a debug report is offered once. The debug report includes the
  crash logs, with names taken out like the rest. Nothing is sent.
- **Send Feedback**: a small window asks whether you have GitHub. **Report on
  GitHub** opens a new issue on the project's GitHub page with its layout filled in (public).
  **Contact Lacrima directly on Discord** opens Lacrima's profile in the Discord app (or on
  discord.com without it), to message. **Cancel** or the window's ✕ closes it.

### Digitalize Info

**Digitalize Info** (Overlays tab, General, Tooltips; **Show Digitalize info when hovering over a demon**, on,
for all characters): hover over a demon in the game's DIGITALIZE SYSTEM window, and a panel right
under that window, as wide as it (in place of the game's tooltip), shows:

- on the left, the demon: its family, alignment (LAW, NEUTRAL or CHAOS) and level;
- on the right, the Digitalize mode (*Artisan*, or *Novice* for a demon that isn't Mitama-fused,
  which levels up to 5), your level in its family, whether you can digitalize with it or what's
  still missing (*Needs Raptor Lv 5 (you: 4)*), and how long it would last, with what adds to
  it: the minutes your learned assists add, your gear's Digitalize Duration, and your Beef Bowl
  (+100%, with when it runs out) or *Beef Bowl: off*.

The time adds the percentages first, as the game does: with gear +15% and the Beef Bowl, the
base time and assists are taken 2.15 times. Your gear's Digitalize Duration is read from what
you wear: characteristics, appearance bonuses, sets (when all their pieces are on), tarots and
soul stones, from MegaTen Player Tools' gear data; a broken piece counts only its appearance. So
a swap with the Gear Swapper counts right away. Bonuses that need something more (*needs Class 9
...*) are shown, faint, but not counted. The
demons' requirements come from MegaTen Player Tools (BABEL, by Rubito). Reading only: it never
clicks anything.

### Plugins tab

The app's features come in plugins, and the app runs only those that are on. A plugin that's off
has no tab (its tools leave the Tools tab, its own tabs the Overlays tab), no windows over the
game, no hotkeys, and reads nothing from the game. **Its settings are kept**: your buffs,
rotations, demon pictures, saved places, gear sets and the rest stay in your settings, untouched,
and are all back when you turn it on again. Nothing is downloaded: every plugin is part of the app.

- **Combat Overlays**: the buff list, the rotation bar, and the target, focus and party frames
  (Overlays: Buffs, Buff List, Rotation Bar, Target Frame, Party Frames; Ctrl+T, Ctrl+F).
  The class picker for a new character comes with it.
- **Target Marker**: the mark on your target in the game, and the arrow to a target out of view (Overlays, Target
  Marker). If you had Combat Overlays on when it came, it is on.
- **Skill Range**: the marks on skills that cannot reach your target (Overlays, Skill Range). If you had Combat
  Overlays on when it came, it is on. The marks on the Rotation Bar need Combat Overlays as well.
- **Skill Colours**: the colours that show how your target reacts to your skills (Overlays, Skill Colours). If you had
  Combat Overlays on when it came, it is on. The colours on the Rotation Bar need Combat Overlays as well, and those
  at the target need Target Marker.
- **Enemy Tracker**: the number of enemies left in your dungeon room, the Room Map, and the arrow (Overlays, Enemy
  Tracker). It also includes enemies that the game does not show on low graphics settings.
- **Bag and Supplies**: the bag space badge, and the supplies' badge, chime and banner (Overlays, Bag
  and supplies). If you had Combat Overlays on when it became a plugin of its own, it's on.
- **Game Clock**: the time in the game, the Moon and the server's time on the game's compass (Overlays,
  Game Clock). If you had Combat Overlays on when it came, it's on.
- **Combat Alerts**: callouts (Tools, Callouts). *When a party member dies* belongs to the Party Overlay, so it
  is part of Combat Overlays (Overlays, Party Frames).
- **Death Recap**: what hit you in your last seconds, when you die (Overlays, Death Recap). If you had
  Combat Alerts on when it became a plugin of its own, it's on.
- **Bazaar Checker**: the Bazaar Checker tool, prices on hover, the Wishlist.
- **Gear Maintainer**: Repair All and repair kits, the durability overlay, the Gear Swapper and its bar, the
  UI Fixer (their hotkeys too).
- **Item Lookup**: Tools, Item Lookup, its panel over the game (Ctrl+I) and its labels (Ctrl+O).
- **Dungeon Guide**, **Quest Tracker** and **Run Log** (Ctrl+R): one plugin each.
- **Teleporter**, **Auto Mixing**, **Material Tank** (its search box and Store in Tank), **Fusion
  Helper** (Ctrl+J) and **Digitalize Info**.

Always there: the Dashboard, Settings, Hotkeys (the app's own: hide the overlays, mute, unlock,
the window), the item protection, languages and updates. Finding your depository boxes stays too, whatever is
off: the Gear Swapper and the Item Lookup use it, and it only looks when one of them asks.

**Turn On** / **Turn Off** on a plugin's card; the changes wait in a bar at the bottom: **Undo All**, or **Apply Now**: the app will restart once the selection has been confirmed (the game
isn't touched, your overlays come back). Not while a Repair All, Auto Mixing, a warp, Store in Tank, the Gear Swapper or
the UI Fixer is at work: it says so. **Show Guide** goes through a plugin's short guide again.

**The first start** (after the update that brought plugins, or of a new install) asks once, before
the window opens. If you used the app before, what you use is ticked, with why (*12 saved places*,
*on now*); **Keep Everything On** keeps it all. A new install starts with Combat Overlays, Target Marker, Skill Range, Skill Colours,
Bag and Supplies, Game Clock and Bazaar Checker ticked. **Guides**: a plugin you turn on that you haven't used shows a short guide once the
window opens (after the *This is new:* tour, if there is one, and after a new character has picked
its class): it opens each place and frames it.
Several at once go one plugin after the other: **Skip** that plugin's, or **Skip All**.

## In the game

The overlays show while that character's game window is in front (and never over another
program you go on to, a browser say, even while unlocked or while you were typing in one of
their search boxes). While a character's overlays are unlocked, a banner at the top of its game
window says **Preview active. Move overlays to your desired position**; a click into the game
locks them again.

**Greyed out**: an action that can't be used yet is greyed out (or dimmed, on the overlays), and
hovering over it says what to do, rather than failing after the click. On the overlays the reason
shows in the header, and a click shows it too. For example: a gear set whose pieces are in boxes
the app hasn't seen yet (open the Item Depository once), a set that is already equipped, Save as
New Set while nothing is worn, a warp without the Ariadne skill's key, Restore durability
without repair kits or with nothing to repair, Auto Mixing's Start without enough for one mix,
Add Skills… while logged out, HP Focus without the merged party window, and every action while
another one runs (Repair All or the kits, Auto Mixing, a warp, a gear swap: one at a time). The
Bazaar Checker's Check links are greyed while there are no prices (the line at the bottom says why).

- **Buff List** (by the right edge): watched buffs with time left and a bar that drains. Orange
  when low, red and blinking near the end, *missing* when off (as your settings say).
- **Rotation Bar** (near the bottom middle): big icons with seconds left; the frame glows red in
  the last 3 seconds; greyed while off.
- On both, a small number on a buff's icon is its stacks (Grit, the Kajas...), from 2 up. *Kajas
  (all 4)* shows the lowest of the four.
- **Target Frame** (top middle): name, HP, what it reflects or drains and what it's weak to, what
  it's casting (a bar that fills until it lands), and every effect on the target. Hover an effect for
  its name, what it does and its time left; a small number on an icon is its stacks.
- **Target Marker** (on your target in the game): see [Overlays tab](#overlays-tab), Target Marker.
- **Enemy Tracker** and the **Room Map** (top left, in a dungeon while enemies are near you): see
  [Overlays tab](#overlays-tab), Enemy Tracker.
- **Focus Target** (right of the target frame, once you press Ctrl+T on a target): the same for
  the enemy you keep an eye on; see [Overlays tab](#overlays-tab), Target Frame.
- **Callouts** (top middle, when one comes): see [Callouts](#callouts).
- **Death Recap** (top middle, when you die) and the **bag space** badge (bottom right): see
  [Overlays tab](#overlays-tab), Death Recap, and Bag and Supplies.
- **Prices** by another player's stall, and by an item you hover over in your bag, a box or the
  Material Tank: see [Bazaar Checker](#bazaar-checker).
- **Party Frames** (left): each member's HP, MP, the buffs you keep up on them and, if you
  want, every debuff on them; or, with **Merge the SMT party window into the overlay** (on by default),
  those buffs and the demons as strips under the game's own party list rows. Hover an icon for what it is.
- **Teleport Window** (while the game's destination list is open): see [Teleporter](#teleporter).
- **Game Clock** (on the game's compass): see [Overlays tab](#overlays-tab), Game Clock.
- **Dungeon Guide** (top middle, when you enter a dungeon; the small guide is left of the target frame) and
  **Quest Tracker** (folded to its header at first): see [Dungeon Guide](#dungeon-guide).
- **Digitalize Info** (right under the game's DIGITALIZE SYSTEM window, while you hover over a
  demon in it): see [Overlays tab](#overlays-tab), General, Tooltips.
- **Gear sets bar** (bottom middle, once you have a set): one icon per gear set, its
  name under it; click one to put that set on (as **Equip Set** does, see
  [Gear Swapper](#gear-swapper)). Its header names the set under the pointer; a strip under the
  icons says how a run or the Setup goes (step by step, what it waits for, how to cancel) and
  then what it did. Its **⚙**: **Save as New Set** (what you wear now, as a new set), and
  for the picked set (with the ⚙ open, click a set on the bar to pick it) its name, its icon
  (sword, demon, XP, digitalize, defense, luck, healing, star), **Overwrite** (the set becomes
  what you wear now) and **Delete Set** (click it twice). The bar shows your first 8 sets; the
  Hotkeys tab has **Equip gear set 1** to **8** (no keys at first). While a set is being put
  on, the other sets are dimmed and take no clicks; click the same set again to cancel it.

Every overlay has a **⚙** on the right (in its header, or at the end of its first line): its quick
settings. *Unlock to drag*, switch it on or off (the durability overlay: on Tools, Repair only),
its sizes (width, icons, text). The buff list's ⚙ also lists your watched buffs to switch off
for now (*hidden*) and their **Remind** boxes, and the party frames' ⚙ your party buffs.
**Drag a buff by its ≡** to change its place: the overlays show buffs in this order (the buff
list, with the buffs that are just "on" still last; the rotation bar; the party frames). You and
your partner each have your own order. The teleport window's sets its
style and size; the gear sets bar's sets its icon size. A click anywhere else closes the quick settings.

**This is new:** the first time the app starts after an update, a card goes through what the update
added: it opens the tab each one is on, scrolls to it and pulses a glowing frame around it, with a few
words on what it does. **Next** goes to the next one (the last says **Done**); **Skip** stops, and it
shows again at the next start; **Don't show this again for this update's changes** stops it for good.
Going through to the end counts as seen too. A new install doesn't get it. If the app starts in the
tray, it waits until you open the window, and it waits until a new character has picked its class.

### When a feature stops

When the Gear Swapper, Depository Setup, Repair All, the repair kits, Auto Mixing (and adding a
recipe), the Teleporter, Store in Tank or the UI Fixer stops before it's done, it says so in its
usual place (under its button, its page, the gear sets bar) and in an orange popup over that
game window: **what went wrong**, in plain words, and **how to fix it** (*"Move the box or your
inventory slightly so the box’s title bar is visible, then select the set again."*), with the
app's own technical line under it, small, for a Debug report. One popup per run: pieces that
failed for the same reason show it once. It stays above the game until you press OK (or Enter,
or Escape). No popup when you stopped it yourself (Stop, Escape, the same set clicked again) or
when a run simply ended (out of ingredients). To check the app for the reason instead, turn
them off in **Settings, When a feature stops** (*Show an in-game warning when an automation fails, explaining
the cause and how to resolve it*; on at first): the popups say so too, until you tick their **Don't show
again**.

### If the game ever asks to discard an item

The app never drops an item: it never presses Drop and never lets go of an item outside a
window. As one more safety net, it watches every game client for the game's own question
*"... has been selected for disposal. Are you sure you want to discard this?"* while it's doing
something: right before every click or key it sends, and about four times a second while one of
its features runs and for 5 seconds after its last action. The moment it sees one:

- everything the app does in the games stops at once: a repair, Auto Mixing, a warp, a gear swap,
  Store in Tank, the UI Fixer. No click, key or wheel turn of the app's goes out any more;
- the mouse pointer moves off the question, to the top-left corner of that game window (only
  once no mouse button is held: a drag lets go first);
- an alarm plays (even while the app is muted), and a red window says *Discard confirmation
  window detected. To protect your items, every function has been stopped.*

The app never answers the question itself: answer it in the game (**No** keeps the item). Then
press **OK** in the red window to use the app's features again; OK does nothing while the
question is still open. Until then the features' buttons are greyed out and their hotkeys do
nothing. The overlays that only read the game (buffs, target frame, guides...) go on as usual.
If you open the question yourself (the Drop button) while the app is idle, nothing happens:
it's yours. Only should you start a feature while it is open does the app stop (its clicks
could land on it).

**Settings, Item protection** turns the red window and the alarm off. Everything still stops the
same way and the pointer still moves away; each feature says why in its own place, and the
features work again by themselves once the question is gone (no OK to press). The guard is there
to prevent accidents while using CLEAR-B's automations, however small they are: only turn it off
at your own discretion.

## Questions

**Nothing shows over the game.** The overlays show while the game window is in front. Check
that your character is logged in (it has a green dot in the app).

**"CLEAR-B Overlay can't start: ... run IMAGINATION once".** Install IMAGINATION, start it once
(it downloads what CLEAR-B Overlay reads the game with; you can close it again), then start
CLEAR-B Overlay again.

**A buff has no bar.** Its length isn't learned yet: put it on (or refresh it) once while the app runs.

**The target frame shows a skill in Japanese, or without its element.** The game's data names
enemy skills in Japanese; only the well-known spell families are put into English, and an
element is shown only where the name makes it certain.

**The cast bar has no fill.** That skill hasn't been seen landing yet: the next time it's cast,
the bar fills over the time it took.

**The app closed when I double-clicked its title-bar icon.** That's Windows' shortcut for
closing a window; closing CLEAR-B Overlay's window quits it.

**Enable colour-blind mode** (Overlays tab, off, for all characters). Some of the game's icons differ
only in colour (Tetrakarn's green shield, Makarakarn's blue one). In this mode every buff icon on
the overlays gets a small letter tag from its name (*Te*, *Mar*), different from the other icons
on the same overlay, and the colours that mean something change to ones that stay apart for
every kind of colour blindness: running out orange instead of red, critical yellow, debuffs
purple, HP blue turning orange when low. Blinking stays. Works with every theme.

**A buff's name and what it does.** Hover over any buff or effect on an overlay (the buff list, the
rotation bar, the target and party frames, your switch skills): a tooltip shows its name, what
it does and how long it has left. Off in the Overlays tab: *Show buff descriptions when hovering over a buff* (for all characters).

**A warp fails.** *no Ariadne's Thread in the inventory*: put one in
your inventory (the main one, not Valuables), or tick the Ariadne skill in Tools, Teleporter.
*did not open the destination list*: the Thread has expired, or the skill isn't on the key you
picked. *is not in this character’s destination list*: this character hasn't unlocked that place.

**Auto mixing stopped with *the game did not respond in time*.** The game didn't show what it waited
for in time, twice in a row (it tries once more by itself). Check nothing covers the game
window and you didn't move the mouse, close any window it left open, and Start again: the
mixes already done stay done.

**Something doesn't show, or doesn't work.** In the Settings tab, click **Create debug report**
and follow its three steps (see [Settings tab](#settings-tab)), then report it on GitHub, or
send the zip from your Desktop to Lacrima on Discord (*.lacrima*).

**Where are my settings?** In `%LOCALAPPDATA%\CLEAR-B Overlay` (settings, learned durations,
what enemy skills did to you, the log). Nothing about you is sent anywhere; the only network access is the
update check on GitHub; while a price panel shows (or while you're in game with items on your
Wishlist), the bazaar prices from new-moon-bazaars.link; and once a week the tarot and soul stone
names from new-moon-bazaars.link.
