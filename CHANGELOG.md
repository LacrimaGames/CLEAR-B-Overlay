# Changelog

Versions follow [Semantic Versioning](https://semver.org). Before 1.0.0 the program isn't
publicly released yet, and anything may still change.

## 1.23.0

- **Dungeon Guide with maps** (Tools → **Dungeon Guide**): the guide now shows a map of the floor with your position
  and the enemies that are still alive. In 85 dungeons, a list of steps follows you automatically: it knows which
  route you entered, which rooms you have cleared, and which wave you are fighting. Select a step to see its locations
  on the map, or select another floor or route. In the header, select the four arrows for the large guide, the small
  screen for the small guide, or **–** for the header only. **Open the guide as** sets how it opens (the default is
  *Header only*). The steps and most maps come from BABEL by Rubito, used with permission. They are written for the
  public server, so some details may differ in the game. The maps of 42 more floors are made from the game's own
  files. A few rooms have no map.
- **More dungeons in the Dungeon Guide**: it now also opens on the numbered floors of Denshi Kairo, Nakano Boundless
  Domain, Logic Space, and Expert Logic Space, in both Old Tokyo Metro dungeons, on Virtual Beach, on the second floor
  of Shinjuku Docks, and in Egg Space. The floors named Satan show the guide for End of Days - Ichigaya, and the towers
  of TMG Building (False) show their own guide. In a dungeon without a guide, the map opens as soon as enemies are near
  you. The rooms that the game calls "???" are now shown as Mound of Masakado.
- **Enemy Tracker** (Overlays → **Enemy Tracker**): a new plugin that shows how many enemies are left in your dungeon
  room, which wave it is, and what opens the door, even if the game does not show the enemies on low graphics settings.
  The **Room Map** shows where they are, and an arrow points to the nearest one when it is out of view. Optional
  enemies are marked, so you know when you can move on. Allies such as Susano-o in Mound of Masakado are not counted.
- **Target Marker** (Overlays → **Target Marker**): a new plugin that marks your target in-game so you can see it in a
  crowd or behind damage numbers. Choose one of three styles (*Ring and arrow*, *Corners*, or *Nameplate*), a colour,
  and a size. When your target is out of view, an arrow at the edge of the game window points to it. With Skill Range
  or Skill Colours, skills can also appear under your target.
- **Skill Range** (Overlays → **Skill Range**): a new plugin that marks skills that cannot reach your target. A dark
  red cover shows how much closer you need to be. It works on the game's skill bar and on the Rotation Bar, also while
  you run. Your demon's skills are measured from your demon. Rolling Guard is not marked, because it dashes to your
  target.
- **Skill Colours** (Overlays → **Skill Colours**): a new plugin that colours your skills by how your target reacts to
  them: green for weak, yellow for resist, blue for null or absorb, and red for reflect. Skills without a colour do
  normal damage. Choose one of three styles and your own colours.
- **Game Clock** (Overlays → **Game Clock**): a new plugin that shows the in-game time, the moon phase, and the server
  time (GMT+9) on the game's compass. Choose one of three styles. The card also shows the time until the next Full Moon
  and New Moon.
- **Teleport Window** (Tools → **Teleporter**): your Ariadne's Thread or Ariadne skill now opens one large window with
  every destination. Select a destination to warp there. The window has a search box, favourites (★), three styles, and
  a size setting. It replaces the teleport hotbar and its groups. The destinations you had on the hotbar are
  now your favourites, and Ctrl+F1 to Ctrl+F12 still warp to the first twelve.
- **Callouts for one location** (Tools → **Callouts**): limit a callout to one dungeon or zone with **Only in**, or
  choose *Anywhere*. **Where I Am Now** fills in your current location. The built-in callouts now play only in Inside
  Abaddon, so a regular Baphomet elsewhere no longer triggers one.
- **Entries in the Run Log**: if you enter a dungeon several times during one run, the Run Log now shows how many times
  you entered and how long each entry took on average, for example *20 entries, 38 s each*.
- **New tabs and plugins**: Bag and Supplies and Death Recap now have their own tab with a preview and size settings,
  and they are separate plugins. Each new plugin is turned on if you already use the plugin that it belongs with, for
  example Combat Overlays for the Target Marker.
- **Death Recap** now shows the last 5 seconds instead of 15.
- **Digitalize Duration** is now read from the gear you wear. You no longer enter it yourself.
- **Clearer wording**: more than 700 texts now say what a button does, what happened, and what to do next. Features,
  buttons, and tabs have the same name everywhere. Some have a new name: *Fusion* is now *Fusion Helper*, *Create quick
  set* is *Save as New Set*, *Stop once it has spent* is *Spending limit per run*, *Find stall with best price* is *Find
  Cheapest Stall*, *Open an issue* is *Report a Bug*, and *Mouse* (Overlays → General) is *Move overlays*.
- **Faster start**: each overlay appears as soon as its own data is loaded. A small note names what is still loading.
- **Less work for your PC**: the app reads the game less often and only draws what has changed.
- **Fixed: overlays could freeze until a restart.** Pressing Alt+F4 with the mouse on an overlay button closed that
  overlay and stopped others. Overlays can no longer be closed this way.
- **Fixed: overlays paused for about half a second** every 30 seconds.
- **Fixed: the app used more and more memory** while an overlay was blinking.
- **Fixed: a warp could scroll the destination list row by row**, or wait until you moved the mouse. Warps now start
  immediately.
- **Fixed: a teleport hotkey used by another program** did nothing. The list of favourites now shows such a hotkey in
  orange.
- **Fixed: the Dungeon Guide opened only for your first run** if you entered the same dungeon again within five minutes.
  It now opens every time you enter.
- **Fixed: some rooms were not recognised as part of their dungeon**, for example in Home II. The Dungeon Guide and
  callouts for one location now work in every room.
- **Fixed: a party member's death was announced while the Party Overlay was turned off.** The banner and the sound now
  require **Enable the Party Overlay** (Overlays → **Party Frames**). These alerts now belong to the Combat
  Overlays plugin, and the banner is now also translated into Spanish and Portuguese.
- **Fixed: the "Low on supplies" banner** did not appear while Combat Alerts was turned off.
- **Fixed: Pressers that you make yourself** were counted as loot in the Run Log.
- **Fixed: the progress bar of Auto Mixing** did not follow the game window.
- **Fixed: windows and texts that did not fit** on small screens. The plugin window now scrolls, and long texts and rows
  of buttons continue on the next line.
- **Fixed: the window for a new version** showed only the first part of long release notes and broke lines in the middle
  of a sentence. It now shows the full notes.
- **Fixed: the icon in the system tray could be missing** if Windows was busy when the app started. The app now keeps
  trying for about a minute.

## 1.22.0

- **Languages** (Settings, Language): the app's windows and overlays in English, Español or
  Português; the app offers to restart in the new one (or uses it at the next start). Game names
  stay as the game shows them, as do the names of the app's tabs and tools (Dashboard, Overlays,
  Tools, Auto Mixing...),
  and a text not translated yet stays in English. A plural made in the code ("1 kit", "2 kits")
  is now two whole sentences, so each language can say it its own way.
- **Clearer wording** everywhere: about 570 texts rewritten in plainer English. Some settings
  have new names, with the same settings and values: *Greyed out* is now *Dimmed*, *Merge SMT
  party window with the overlay* is *Merge the SMT party window into the overlay*, *Enable enemy's
  casting bar* is *Show enemy cast bars*, *Buffs up to (seconds) are counted as rotation buffs* is
  *Treat buffs lasting up to this many seconds as rotation buffs*, *Enable "Store all Tank"
  Button* is *Enable "Store in Tank" Button*, and *Create debug dump and send it* is *Create debug
  report* ([guide](GUIDE.md) for the rest).
- **Plugins** (a new tab): the app's features in thirteen plugins (Combat overlays, Combat alerts,
  Bazaar Checker, Gear Maintainer, Item Lookup, Dungeon Guide, Quest Tracker, Run Log, Teleporter,
  Auto Mixing, Material Tank, Fusion Helper, Digitalize info) to turn on or off. One that's off has no tab, no windows over the game and no
  hotkeys, and reads nothing from the game; its settings, buffs, rotations, demon pictures and saved
  sets are kept, untouched, for when it's on again. With **Apply now**, the app will restart once
  the selection has been confirmed. The first start after updating asks once, with everything you use ticked (*Keep everything
  on* keeps it all); a new install starts with Combat overlays and Bazaar Checker. A plugin you turn on shows
  a short guide; several at once go one after the other, each skippable. **Show its guide** on a
  plugin's card shows it again; **Undo all** drops the changes waiting.
- **The tour and the guides wait for your class**: a new character picks its class first; the
  "This is new:" tour and the plugins' guides come after it. Their card stays in front of the app's
  window when you click the game and come back (it never goes over the game).
- **Item Lookup** (Tools, Item Lookup): every item a ticket or voucher gives and the gear the
  dungeons drop (over 6,000, upgrades such as *White Shoes + 1* included), with its three slots:
  **S1** the set (its pieces and the set bonus) or appearance bonus, **S2** the basic stats (in
  words: *Limit Break Damage +20%*), **S3** the special effects, and **where it drops** (*Dark Babel ·
  Abyss Tower - Alice*). From two community spreadsheets: the *SnowSheet: New Moon Gear Reference*
  (the more up to date: its slots come first) and *DataTickets* (from the game files: every
  ticket, and what the SnowSheet leaves out); each slot says which. Search a name, an item number,
  a line or a place, in one slot or all, and of one **piece** (Head, Top, Ring, Weapon...; a piece
  and nothing typed lists all of it); pick one for its slots and the tickets it comes from, and
  a ticket for what it gives. **Over the game** with **Ctrl+I** (its ⚙: width, text size, results
  shown; unlocked, it's dragged by its title; hotkeys are off at first: Hotkeys tab), and **on
  hover**, in another player's bazaar stall and the game's Analyze window (and, if you turn on
  *Also show item details in your inventory, depository boxes, and Material Tank*, off at first,
  in your bag, a box and the Material Tank): an item's slots; a ticket's choices and its set
  bonus, with **Open in app and show all gear pieces** (or **Ctrl+O** while hovering over it): the app
  comes to the front on that ticket, its choices as tabs and every piece with its stats; an upgrade
  neither sheet has, its base item's slots (marked so). A label taller than the game window shows
  in two columns; a ticket's label goes a third of a second after the pointer leaves it. Reading
  only.
- **SI'd items** (Item Lookup): hovering over an SI'd piece in your bag or a depository box shows its
  slots as they are, S2 and S3 each saying which piece they came from (*S2 · from Jinshi's Uniform
  (Another)*), read from the piece itself in the game. **Show ALL SI'd items in the app** (on that
  label, or **Ctrl+O** while hovering over it) lists every SI'd piece of the character, its bag (what
  it wears too) and the boxes opened since logging in, each slot with its source. **Show my current
  gear** (Tools, Item Lookup) shows every piece you wear the same way. Reading only.
- **Another player's gear** (Item Lookup): hover over a piece in the game's Analyze window (*Analyze >
  Human*, Equipment) and the label shows its slots, SI'd ones with the piece each came from, read
  from the game; **Show ALL their pieces in the app** (or **Ctrl+O** on it) lists every piece they
  wear. The app finds the player by their SI'd pieces (the window's purple +); with none, or the
  same ones as another player you analysed, it says it can't tell rather than show another
  player's pieces. The label goes on the window's left, clear of the game's tooltip. **Save as**
  (their name filled in, to change at will) keeps a player's gear (the app's data folder only),
  and on the page **Load saved gear set** opens the one picked in the list beside it; replacing or
  deleting one (**Delete Saved Gear Set**) asks first. A gear set shows under a big *Showing Name's
  gear set*.
  Reading only.
- **Tarot and soul stone** (Item Lookup): a piece's tarot and soul stone, each with its effects in
  the game's own words (*Spades' · +10 STR, +10% Close-range damage*; a soul stone with the slot it's
  for), in the label (your bag and boxes, the Analyze window) and in the app's lists. Their effects
  come from MegaTen Player Tools' enchant table (BABEL, by Rubito).
  An SI'd piece or one with a tarot or soul stone that the sheets don't have shows what is known
  (its S2 and S3 from the pieces they came from, its tarot and soul stone); in the Analyze window
  every piece does. In a bazaar stall the label goes right under the price panel, never on top of
  it, and says a stall's SIs, tarot and soul stone can't be read there. On the page, the switches
  over the game come first, and Picked item takes the right half.
- **Discard guard switch** (Settings, Item protection): the red window and the alarm when the game
  asks to discard an item while CLEAR-B is doing something can be turned off. Everything still
  stops at once and the pointer still moves off the question; each feature says why in its own
  place, and the app's features work again by themselves once the question is gone. It's there
  to prevent accidents while using CLEAR-B's automations: only turn it off at your own discretion.
- **Fixed: two Bazaar Checker ticks forgotten** (*Another player's stall...* and *Your bag,
  depository and Material Tank...*): turned off, they were on again after a restart.
- **Less reading in the background**: the Digitalize levels are looked for (a search of the game's
  memory) only once a demon in the Digitalize window is hovered over, not as soon as the game runs;
  the Run Log reads only your zone until you enter a dungeon or start a run (not the bag every 2
  seconds); with the party frames off, *When a party member dies* reads the party only for its
  banner or sound; while all overlays are hidden, the death recap reads nothing, and the callouts
  only if their sounds are on; after re-entering the game your depository is looked for only if
  something uses it (the Bazaar and Depository price checks, the prices or slots on hover
  in your own boxes, gear sets).
- **Safer automations**:
  - Every automation (Repair All, the repair kits, Auto Mixing, the Teleporter, the Gear Swapper,
    Store in Tank, the UI Fixer) stops before its next click when the game isn't in front, or
    when a trade or the Bazaar Post is open.
  - A drag of the Gear Swapper is always let go, also when the app closes during it.
  - Auto Mixing buys only from a vendor's Buy list, and presses Confirm by its caption.
  - Exiting while a tool is at work asks first, then stops it before the app closes.
- **Fixed**:
  - Waiting for a hotkey no longer goes on after you leave the Hotkeys tab or click the game.
  - The distance in red and the bag's orange warning can be set to 0 again.
  - A buff watched on two party members counts down for each.
  - The Digitalize panel stays inside the game window.
  - The death recap's log no longer fills with the same error.
  - Prices on hover beside a stall update when new prices arrive, even when you keep hovering over
    the same item.
  - The Run Log no longer counts as loot what you take out of the depository or the Material
    Tank, or buy, and its tables no longer flicker.
  - Picking the language you already use no longer asks to restart.
- **Clearer popups and messages**:
  - The popups now also explain the Teleporter's and the UI Fixer's stops.
  - A minimized game is no longer blamed on a graphics tablet.
  - Stale prices while you're offline say so instead of blaming the site.
  - The Wishlist says when it isn't checking (its popup and sound both off).
- **Wishlist and Run Log popups** no longer take the keyboard from the game.
- **Prices as you write them**: *800.000* and *1.200.000* are read as 800k and 1.2m (Wishlist,
  Macca settings). A value that can't be read gets a red frame for a moment instead of quietly
  going back to the old one, and a callout range that isn't a number says so.
- **Show / hide the app's window** brings the window to the front when the game covers it.
- **Auto Mixing**: Stop and Escape now also stop the Taurine Drink buying and the split, and the
  test mix of *Learn a recipe* can be stopped.
- **Tidier settings**: Overlays, General shows only the settings of plugins that are on.
- **Hotkeys of plugins that are off** aren't taken by another action without a word.
- **The tours** count only the steps they show.
- **Restarts and exiting** wait for an open Guide Editor, a debug recording or an update
  download.
- **Damage types** (Slash, Thrust...) stay in English in every language, as in the game.
- **Fewer requests to new-moon-bazaars.link**: after a price check, only the sales files of the
  zones read again since are asked for (usually one of three), not all three every time.

## 1.21.0

- **Wishlist** (Tools, Bazaar Checker, on the right): add items you're looking for, from a
  search box or with **Add to wishlist** in any price panel, each with an **At most** price (or
  none: any listing). When one goes on sale at that price or less, a popup over the game (with
  a sound) says which, its price and where, and **Show stall on map** shows the stall. Each
  listing is told about once; those already on sale when you add the item show in the list
  instead. While you're in game with items on it, the prices are checked in the background, a
  lighter way than the price panels: once per round of the site's readings, without its sales
  files.
- **Prices on another player's stall** (Tools, Bazaar Checker): on the stall's left, the prices
  of the listing you hover over: what this stall asks, the median, the cheapest in another stall (this one's own
  listings never count) and where. **Find stall with best price** shows that stall on the map.
- **Prices on hover** (Tools, Bazaar Checker): in your bag, the depository (its boxes and
  its own Inventory) or the Material Tank, a small label beside the window: the median of the
  item you hover over and what your stack is worth.
- **A 7-day median for rarely sold items** (Bazaar Checker, stall prices, prices on
  hover): an item sold fewer than 5 times in all has no median; from 2 unmodified sales in the
  last 7 days it now gets one from those (the site's recent sales, downloaded with the prices and
  only when they changed).
- **Run Log** (Tools, Run Log): what a dungeon run or a farming session brings in. While it runs,
  a small overlay shows the time, the Macca, the loot's worth (each drop at its usual bazaar
  price), the XP with about when you'll level, the total per hour and the last drops; when it
  ends, a summary lists every drop, best first; the log keeps your runs and this week's totals.
  A run starts when you enter a dungeon (or with **Start a farming run** / **Ctrl+R**).
- **Fusion Helper** (Tools, Fusion; over the game with **Ctrl+J**): search a demon for every pair
  that fuses into it, green when you have both demons in your COMP, amber when you have one; its
  special fusions and the plugins they need; or **What can I fuse?** with your COMP's demons at
  their levels. The rules are MegaTen Player Tools' (BABEL).
- **Death recap** (Overlays, General), like WoW's: when you die, what hit you in your last 15
  seconds: who and which skill (with its element), the damage, your HP after each hit, heals in
  green, and how far you were from what killed you. It goes when you're revived.
- **Bag space** (Overlays, General): a small badge, *Bag 41 / 50  9 free*: orange with a chime at
  5 free slots or fewer, red and blinking when the bag is full.
- **Supplies running low** (Overlays, General, Supplies): pick items and how many you want to
  carry; a badge over the game lists what's short (*Repair Kit 3 / 10*), a chime plays when one
  gets low, and entering a dungeon with too few shows a banner.
- **When a party member dies** (Overlays, Party frames): their frame pulses red with *DOWN* until
  they're revived, a banner says who, and a ping plays once per death. Optionally for their
  demons too, and only in dungeons.
- **Distance to your target** (Overlays, Target frame): *↔ 38* by its HP percent, green within a
  range you set, red past it. The focus target shows it too.
- **Your items are protected even more**: should the game ever ask whether to discard an item
  (its *"... has been selected for disposal. Are you sure you want to discard this?"*) while the
  app is doing something, on any client, everything the app does in the games stops at once (a repair, Auto Mixing, a warp, a
  gear swap, Store in Tank, the UI Fixer): no click, key or wheel turn of the app's goes out, the
  mouse pointer moves off the question to the top-left corner of the game window (once no button
  is held), an alarm plays, and a red window says *Discard confirmation window detected. To
  protect your items, every function has been stopped.* The app never answers it: answer it in
  the game, then press OK. Every action checks for it right before it reaches the game (well
  under a millisecond), and the app looks about four times a second while a feature runs and for
  5 seconds after its last action. A question you open yourself while the app is idle is yours:
  nothing happens.
- **What went wrong, and how to fix it**: when the Gear Swapper, Depository Setup, Repair All,
  the repair kits, Auto Mixing, adding a recipe, the Teleporter, Store in Tank or the UI Fixer
  stops, an orange popup over the game says what went wrong in plain words and the one thing to do
  about it (*"Drag that box (or your inventory) a little so the box's title bar is free"*), once
  per run. It stays above the game until OK; Settings, When a feature stops turns these off (they
  say where, until you tick Don't show again). Popups over the game (this one, the red one, the
  repair kits question, the Store in Tank list) no longer slip behind the game when you click it.
- **Error windows read plainly**: every one (a feature that stops, the item-loss guard, a sound file that
  can't be used, a report not saved, the update check, three clients open) now has a headline that says
  what came of it (*Farm set: 3 of 4 pieces on*), each piece or box that failed by name with one plain
  sentence, and a **What to do** box. The program's own wording stays in the log for Debug reports.
  **Don't show these** in the window turns them off (Settings, When a feature stops, turns them back on).
- **This is new:** after an update, the app goes through what's new: it opens each new setting, hotkey
  or tool's tab and pulses a frame around it, with a few words on it. Next, Skip, and "Don't show this
  again for this update's changes". Settings, Show what's new plays it again.
- **Previews on every tool's page**: the tool at work, played in a loop on the page's right half (the
  tools' real panels with made-up items; the game's windows as simple stand-ins), like the Overlays
  tab's previews. The tool pages are laid out to make room for it.

### Changed

- **Quest Tracker** has its own tab under Tools (it was on the Dungeon Guide's page).
- Run Log: **Wait [120] seconds before the run ends** (how long you can be out of the dungeon), and a
  **Finish run now** button on the run overlay. Magnetite isn't counted as loot; "level in ~..." is left
  out when it's over 100 hours away.
- Gear Swapper: when a piece of the set was moved to another box since the app last looked (it isn't
  where it was, or isn't found at all), the popup says so instead of "Something unexpected happened",
  and has a **Scan depository** button: it opens each box the game hasn't loaded yet once (as the gear
  sets bar's Setup does), then puts the set on again.
- The bag is read once for the bag space badge, the supplies badge and the Run Log together.
- The Gear Swapper's and Run Log's previews use about a third of the CPU they did.
- The ⚙ of the death recap, bag space, supplies and run overlays no longer has a Choose buffs button
  (they don't show buffs).
- The Tools tab's row of tools goes on a second line when the window is too narrow.
- Removed the easter egg (the **Activate easter egg** checkbox and its sound).

### Fixed

- **Gear Swapper: a box window partly under the inventory** is moved by the free part of its title
  bar: the whole bar is tried, middle first (it tried 5 fixed places, and stopped with "title bar
  is covered" when those were under the inventory). Never a press inside the inventory.
- **Callouts' distances** (*IN RANGE: 85 away*, the "too close" callouts): measured on the ground
  both ways now. They took the height for one of the ground's directions, so they counted only
  east to west.
- Run Log: switching to another character on the same client ends the run (that character's bag was
  counted as drops), and re-entering the game counts nothing for that moment. The XP shows small gains
  ("+0.04 %" instead of "+0.0 %"), and "—" for none. Runs logged before Magnetite was left out no
  longer list it.
- Store in Tank remembers the items you unticked after a restart (they were ticked again every time).
- A party member who is still dead after a loading screen isn't announced a second time.
- A party member is no longer announced as down when you start a dungeon or change zones. Only a
  member loaded near you whose HP stays at 0 for about a second counts, and nobody is announced
  in the first 5 seconds after a zone change or loading screen.
- Wishlist: **At most** understands a decimal comma ("1,5m" is 1.5 million, not 15 million) and turns
  down prices under 1 Macca. With both its popup and its sound off it no longer checks the prices.
- A price file from the site in a shape this version can't read is never kept (it was kept, with its
  ETag, until the site's file changed).
- A closing game client no longer logs a death recap error.

## 1.20.0

- **Callouts** (Tools), like Cactbot in FFXIV: a sound and a big banner over the game when an
  enemy begins a dangerous cast, when an enemy you wait for appears, or while you stand too close
  to one. It comes with Inside Abaddon's, from recorded runs: **Sol Niger** (Alciel: HP to 1
  within 120, a 4.4 second cast nothing stops), **Black Sun** (Alciel; knockback stops it),
  **Mamudoon** (Baphomet), **Evil Judgement** (Beelzebub), **Piercing Megidolaon** (Alciel), when
  **Alciel**, **Belphegor**, **Baphomet**, **Beelzebub** or **Mot** appears, and **Too close to
  Abaddon** (within 120, where its 0.5 second 侵蝕の大口 can take all your HP). A cast's banner
  counts down to when it lands and says how far you are from the caster (*IN RANGE: 85 away* in
  red, *safe* in green). Add your own: a skill by its number or name (and, if you want, only one
  enemy's), an enemy by name, a distance; **Seen lately** lists the casts the enemies around you
  began, with their numbers, to make one from. Their sounds play even while the app's sounds are
  muted (a switch of their own). Abaddon's flies are left out. Reading only.
- **Focus target**, like FFXIV's: **Ctrl+T** keeps your target in a frame of its own (its name,
  HP, effects and cast bar, in the target frame's style) while you target something else; again,
  or its ×, clears it. Greyed out while it's out of reach; it goes away when it dies. It only
  shows the enemy: it can't target it for you. Overlays tab, Target frame: **Enable focus
  target**; its ⚙ has its sizes. Ctrl+T is given to settings from before, unless it's taken.

## 1.19.0

- **UI Fixer** (Tools): a client crash can reset your Item Depository boxes' names and window
  colors. Write each box's name and R, G, B color once (or press **Read from the game** with the
  Item Depository List open), and after a reset press **Fix names and colors**: it opens each
  box, its Settings window, changes the name and color where they differ, and saves. Boxes
  without a name there are skipped. It only clicks Settings, Save and Close (never Reset or Take
  Out), types only into the name box while it has the text cursor, and never touches an item.
- Fixed: the **Dungeon Guide** showed Mound of Masakado in Satan's room of End of Days -
  Ichigaya (the game names both rooms "???"), and the real Masakado afterwards didn't show at all
  (it counted as the same run). A hidden room now goes by its map's other rooms; Masakado's last
  room gets its guide too.

## 1.18.1

- **Less CPU**: the app looked through all of the game's windows every 3 seconds for each game
  window you hadn't opened yet (the Material Tank, Disassembly, the bazaar's and the depository's),
  0.2 to 0.4 seconds a time. Now every 30 seconds, with the newest ones still checked every 3
  seconds, so a window you open is found as quickly as before. Measured: about 40% of one CPU
  core down to 25%.
- **Dashboard**: your demon plays at full speed while the Dashboard has the focus, at 10 frames a
  second (at the same speed, a little less smooth) while another window has it, on a second
  monitor say, and not at all while it can't be seen (minimized, or behind the game).
- **The loading message** is a round badge now, *CLEAR-B Starting Up...* with a ring turning
  around it, at the bottom right of the game window instead of in its middle.
- Fixed: **Store in tank** stopped with "see overlay.log" when one read of your bag came out
  wrong while the game changed it (in a fight, say). Such a read is made again now; only a bag
  that can't be read for 5 seconds stops it, with *your bag can't be read*.
- Fixed: after re-entering the game, **switch skills** could take a small look-alike of the skill
  table and lose it again, over and over (no switches shown, and the log filled up); it also
  slowed down the other searches. A table has to be the real size now, a remembered place that
  moves is forgotten, and it is logged at most once a minute.
- Fixed: **Quick equip** said *the Item Depository List's Close button isn't there* when the button
  showed a moment late, and *box ... didn't open* when the game took more than 3 seconds; it waits
  up to 1.5 and 5 seconds now.

## 1.18.0

- **Dungeon Guide** (Tools, Dungeon Guide; on at first, for all characters): when you enter a
  dungeon, a guide opens over the game with what BABEL's database knows of it (MegaTen Player
  Tools by Rubito, MIT licence): its mechanics step by step, each boss and enemy with the game's
  picture of it and its affinities in colour, the boss chest and the drops, and your own guide
  for it if you made one. Up to three tabs: **Guide**, **Routes** (route pictures players made; a
  click opens one big, ‹ › go to the others) and **Drops** (the game's pictures of what drops,
  with the chance under each). Click a line to open or close it; **–** folds it to its header (it
  pulses gold for a new dungeon while folded), ‹ › go through your guide's floors, and it goes
  away when you leave the dungeon. It shows once a run and once for both clients, and again on a
  new floor only if that floor has something of its own. *Don't show for this dungeon again*
  stops it for that dungeon (**Show them again** brings them back). Reading only: it reads which
  room your character is in.
- **Your own guides** (Tools, Dungeon Guide, **New guide** / **Edit**): a dungeon's guide floor
  by floor: a route to follow (paste the steps), a map picture (Add image, Screenshot or Paste;
  click on it to put the step numbers on it), the bosses and the loot table. **The floor I'm on**
  reads which floor you stand on. **Import** and **Export** move a guide as one file, to send or
  take in; **Show the pop-up** shows it over the game as it will look.
- **Quest tracker** (on at first, per character; its switch is on Tools, Dungeon Guide): your
  quests in progress over the game, read from the game every few seconds (reading only), the
  ones with something to do where you are first, marked *here*. Click a quest for its current
  step from BABEL's quest guide: the goals with your kill counts, who to talk to and where (with
  their face), the answers to pick; items to farm in gold, items to bring in violet. *Hide this
  quest* moves it to Hidden. It starts folded to its header (**+** opens it); its ⚙ has its width,
  text size and switch.
- **Digitalize info** (Overlays, General, Tooltips: *Show Digitalize info when hovering over a
  demon*; on): hover over a demon in the game's DIGITALIZE SYSTEM window, and a panel right under
  that window (in place of the game's tooltip) shows the demon's family, alignment and level; the
  Digitalize mode (Artisan, or Novice for a demon that isn't Mitama-fused); your level in its
  family; whether you can digitalize with it or what's still missing; and how long it would last,
  with what adds to it: your learned assists, your gear's Digitalize Duration and your Beef Bowl.
  The gear's Digitalize Duration is read from what you wear (characteristics, appearance bonuses,
  sets, tarots and soul stones; BABEL's gear data), so a swap with the Gear Swapper counts right
  away; *Your gear's Digitalize Duration* (per character) is used only when it can't be read. The
  Beef Bowl's +100% adds to the gear's percentage, as the game's timer does.
- **Four new Dashboard themes**: *Club Horai*, *Church of the Messiah*, *Gaian Temple* and
  *Protopia*.
- **Record demon** (Dashboard): summon your demon and open its Information window on the Status
  tab; the app records it for 8 seconds, 30 frames a second, keeps the smoothest loop in it (no
  jump where it starts over) and plays it on the banner, with its name, level and family.
  Reading only: it copies the game window, as for the picture.
- **Demon layout** (Settings, Dashboard, next to Theme): how the banner arranges your picture and
  the demon: *Beside you* (as before), *Guardian* (the demon tall behind you, glowing), *Close-up*
  (you from head to waist, the demon looming behind), *On the right side* (the demon at the
  banner's other end), *Back to back* (both full height, the demon turned away) or *Spirit* (the
  demon large and see-through behind you).
- **Pose for your picture**: **Refresh picture** puts a **Take picture** button under the game's
  Information window. Turn your character with the mouse on the VA Costume tab, then press it.
  A character's first picture is still taken by itself; after that, opening Status no longer
  replaces it: only the button does. Refresh picture waits 5 minutes for it.
- The durability overlay's list opens with **+** and folds with **–**, as the quest tracker and
  the Dungeon Guide do.
- **Starts in under a second** instead of about 12: the app window's help texts made it lay
  itself out some 180 times before it showed. Pages opened for the first time open faster too.
- **The first look at the game is twice as fast, without the stutters every 10 minutes**: the
  Material Tank, Disassembly, bazaar and depository windows were each looked for through all of
  the game's windows on their own; they now share one look per client.
- **The overlays stay smooth while the app searches the game in the background** (the tank, your
  quests, the Digitalize levels, the bazaar) and while a demon recording is cut out: those
  searches made every overlay wait for them, up to a second at a time.
- **The Dashboard no longer freezes** when its demon loads or the Demon layout changes (3 seconds
  before): the frames load a few at a time, and the demon shows sooner.
- Fixed: **skill cooldowns couldn't be added** for some characters (*Can't add skills since list
  not loaded*): the app found the skill table by skills not every class learns (Agi, Lord of
  Armor); now it uses Basic Attack, Basic Guard and Basic Dodge, which every character has.

## 1.17.1

- **Store in Tank skips a full item at once**: when the tank holds the most of an item, the
  character still casts the storing and the stack stays; it's skipped right after that cast
  (about 1 s) instead of after a 3 to 5 s wait. A double click that starts no cast at all is
  still given once more, then skipped.

## 1.17.0

- **Teleport groups** (Teleporter tab, *Group my places*; off at first, per character): sort your
  places into groups, each a bar of its own over the game, with a name and/or an icon in its
  header instead of TELEPORT (a castle, house, tree, skull, star or flag, or a picture of your
  own: Add image or Screenshot), and its pictures in one row or one column. Places in no group
  stay on the usual Teleport bar. Each bar is dragged on its own; they share the picture size.
  Drag a place in the tab's list onto a group (or out of every group) to move it.
- **Refresh speed** (Overlays, General, All overlays; Normal at first): a slider with three
  stops, *Slow / Stable*, *Normal* and *Fast*, for how often the overlays follow the game, read
  your buffs, target, party and durability, look at the target's cast (20, 30 or 60 times a
  second) and check whether you talk to an NPC. A slow PC still slows them down by itself.
- **The overlays hide sooner in a conversation**: the check whether you talk to an NPC or trade
  runs on its own, about 3 times as often as before even on Normal, instead of with the reads
  every half second.
- **Smoother enemy cast bars**: your buffs, target, party and durability are read one at a time,
  a moment apart, and two clients don't read in the same moment, so no long pause holds up the
  cast bar; the cast loop looks for a new target every second time and reads the cast every
  time.

## 1.16.0

- **Store in Tank** (Tools, Material Tank Lookup, *Enable "Store all Tank" Button*; on at
  first): a button under your open inventory, in the overlays' look (it follows the Dashboard
  theme with the other overlays): *Store in Tank (5)*, the number being the stacks in your bag
  the Material Tank takes. A click lists them, one line per item with how many (and in how
  many stacks), to tick: **Select all**, **Deselect all**, **Cancel**, **Store**. Store
  double-clicks each ticked stack, which stores the whole stack (the tank needn't be open), and
  waits until it has left your bag before the next. The next stack goes as soon as the store
  cast is over (about 0.75 s a stack); a double click the game didn't take is given once more,
  and a stack still there after 5 seconds (a full tank, or the cast was interrupted) is skipped.
  How it goes shows in a box beside the button that ends at the inventory's right edge. It moves
  the mouse like Repair All: hands off while it works; Escape stops it. Bag only, and what you
  untick stays unticked next time (per character).
- **Only items the Material Tank takes** are ever double-clicked: the app knows all 306 kinds the
  tank lists, and learns a new one when any character opens the tank. A healing item, a repair
  kit or an Ariadne's Thread is never touched; the app checks the bag slot right before every
  double click.
- The Material Tank search's switch is now called *Enable Search Bar for Material Tank*.

## 1.15.4

- **Stack counts on the rotation bar and the buff list**: a buff with 2 or more stacks (Grit, the
  Kajas...) shows how many as a small number on its icon's lower right corner, as on the party
  frames. *Kajas (all 4)* shows the lowest count of the four; an *any version* buff (Momentum...)
  the count of the version that is on.

## 1.15.3

- **Gear Swapper: worn gear read right after re-entering the game** (reported: nothing showed as
  worn, *Save current gear* stayed greyed out, and the swapper took worn pieces off). The game
  makes a new worn-gear list when you enter the game and leaves the old one behind; the app
  could go on reading the old one. Now it checks the list against the game's own mark on worn
  pieces (the **E** in your inventory) and looks again when they disagree.
- **A piece the game marks worn is never double-clicked** (that takes it off), and a piece
  counts as put on once the game marks it worn.
- 1.15.2's "your PC's double click isn't reaching the game" came from that old list, not from
  the PC: what it remembered is dropped.

## 1.15.2

- **Gear Swapper: no more empty slots when double clicks don't reach the game.** On some PCs,
  Windows' clicks don't reach the game as a double click (the teleporter already falls back to
  single clicks there). The swapper took pieces out of boxes, which takes off what you wear in
  that slot, and then couldn't put them on (reported: "it unequipped my gear"). Now, with pieces
  in boxes, a piece already in your bag is put on first, while the depository is still closed;
  if the game ignores that double click, nothing is taken out of a box, and the app says what to
  check (Windows' double-click speed, programs that work the mouse such as AnyDesk). It
  remembers it on that PC until a piece goes on again. After two pieces in a row that don't go
  on, the rest are left in the bag instead of being tried one by one.
- **"certificate has expired"** (prices, tarot and soul stone names) on a PC whose Windows
  certificate list is outdated: the app now ships its own up-to-date list too. If the check
  still fails, the message says to check your PC's date and time.
- **Show the gear sets bar over the game** on the Gear sets tab: the bar switched off from its
  own ⚙ can be switched on again (it couldn't).
- **Boxes whose names aren't known** (reported: "box Box 8 isn't in the Item Depository List"):
  each box's name is read from its row, and a box is opened by its place in the list, as the
  Setup does. Boxes with the same name are opened one at a time.

## 1.15.1

- **Gear Swapper: your boxes remembered.** The game only has a box's items once you've opened
  that box since logging in. The app now keeps what it last saw in each box (per character), so a
  set whose pieces are in boxes isn't greyed out after a restart, and says where they were last
  seen. Taking a piece out still checks the box as the game shows it once it's open.
- **Setup** (on the gear sets bar, until the boxes have been seen once): with the Item Depository
  open, it opens each box once and closes it again with the list's own *Close* button, then
  closes the depository with *Close All*. A box window that opens over the list is moved off it
  first, and a click on a row that didn't take is tried once more (reported: the last box was
  skipped). Hands off the mouse while it runs.
- **Close All**: equipping now closes the Item Depository with its *Close All* button. The only
  depository buttons the app ever clicks are *Open*, *Close* and *Close All*, never *Rent*,
  *Extend* or *Search*.
- **After a relog**: the loading message shows again until your overlays and your depository are
  found again. Your worn gear and your depository are found anew (the game rebuilds them), and
  never mixed up with the game's empty copy of the depository (reported: the swapper stopped
  after opening a box, or boxes had to be opened by hand again).
- **Box names** are read from each box's row (reported: "Unused" taken for a box's name).
- **Status under the gear sets bar**: what a run or the setup is doing, step by step with a
  progress bar, what it waits for, and how to cancel, wrapped and never cut short (reported: the
  text was cut off). A failed run's reasons stay until you've hovered over the bar. The bar keeps
  one width from the start.
- **Finding your depository**: the status, the loading message and Setup show the game's ITEM
  button: opening your inventory speeds up finding it.
- The item depository can be opened with its NPC or the **Remote Item Depository** skill (the
  app's messages said only its NPC).
- The debug report leaves out what's in your boxes (only whether each was seen).
- The update window shows a release's notes formatted (bold, lists, headings) instead of as raw
  markdown.

## 1.15.0

- **Teleport: the Ariadne skill's hotbar page** (Tools, Teleporter, *on hotbar page* beside the
  key): the skill hotbar has 10 pages, and the key only works on the page the skill is on. Name
  that page and the app turns the hotbar to it with its ▲ ▼ before pressing the key, then back
  to the page you were on after the warp. It only ever clicks those two arrows, and stops before
  pressing the key if it can't read the page. Off unless you pick a page.
- **Faster teleports**: a warp went from 6 to 8 seconds to about 2. The app no longer searches
  every window of the game to see whether the destination list or the warp question is open,
  and no longer waits a fixed 2 seconds before turning the hotbar back.
- **Crash recording**: `crash.log` in the app's data folder says what the app was doing if it
  crashes or hangs for a minute. If the app didn't close normally, the next start offers to save
  a debug report. A game client that crashes is noted in the log (its exit code), with a debug
  report offered once. The debug report includes the crash logs, anonymized like the rest.
  Nothing is sent.

## 1.14.2

- **Arrange overlays…** (Overlays, General, Mouse): move a character's overlays in a window of
  the app's own, each drawn as it looks, on a stand-in for the game window (on Windows, a picture
  of it). Nothing is clicked over the game: for Linux, where a fullscreen game minimizes as soon
  as an overlay is clicked to drag it.
- Overlays dragged while the game window was minimized (reported through Wine) were saved 32000
  pixels off and never showed again. Such a place isn't saved any more, and one saved before goes
  back to the overlay's usual place.
- While the game window is minimized, no overlay shows, even with the app's window in front (in
  Wine mode they did, and appeared while the app's window was being clicked).
- A greyed-out button is left alone while its reason stays the same (it was set again every half
  second).
- **The pointer held by another program** (reported: the Gear Swapper only said *Taking out …*
  and Repair All stopped, every move of the pointer landing back where the player's hand was):
  Repair All, the repair kits and the Gear Swapper now stop at once and say why (a drawing
  tablet, a controller-to-mouse program, remote play, a cursor locker), naming such programs
  that are running. The Gear Swapper no longer goes on piece by piece after that, and pieces
  that failed for the same reason share one line. The debug report has a *Mouse* section.

## 1.14.1

- **Greyed out until ready**: what can't be used yet is greyed out (dimmed on the overlays), and
  hovering over it says what to do, rather than failing after the click: a gear set whose pieces
  are in boxes the app hasn't seen yet (open the Item Depository once), one that is on already,
  saving gear while nothing is worn, the teleport hotbar without the Ariadne skill's key, the
  repair kits without kits or with nothing to repair, Auto Mixing without enough for one mix, Add
  skills while logged out, HP Focus without the merged party window, and anything while another
  of the app's runs is going (now a gear swap too). A reason too long for a bar's header shows in
  full by the cursor.
- **Unlocked overlays**: a banner at the top of the game window says "Preview active. Move
  overlays to your desired position"; they no longer stay over another program (a browser).
- The overlays and the price and tank panels hide when you go on to another program while one
  of their search boxes had the keyboard (Open on website, say).
- **Gear sets quick settings**: a name being typed is kept when the panel closes; a new set
  never gets a name another set has (after a delete), and renaming to one adds " (2)"; the last
  result clears when another set is picked; saving with nothing worn says so.

## 1.14.0

- **Tools tab**: the tabs along the top are now Dashboard, Overlays, **Tools**, Hotkeys and
  Settings. Tools holds Repair, Auto Mixing, **Teleporter**, **Gear Swapper**, **Bazaar Checker**
  and **Material Tank Lookup** (renamed from Teleport, Gear sets, Price checker and Material
  Tank); Hotkeys has a tab of its own.
- **Gear Swapper** (new): your gear saved as sets, put on with one click, from the app or the
  **gear sets bar** in the game (an icon per set; hotkeys *Equip gear set 1* to *8*). Pieces in
  your depository boxes are taken out for you: the boxes are opened and placed so nothing
  overlaps, each piece swapped onto the bag slot of what you wear, the depository closed, then
  everything put on. Click the same set again to cancel; the other sets wait meanwhile. Moving
  the mouse pauses it until the mouse is still again. It never drops or sells: it presses only
  on the box slot that shows the piece (checked by the slot the cell says it shows), lets go
  only on the right bag slot (checked by the game's own pointer position) or else back on the
  box, and a drag interrupted by anything goes straight back to the box.
- **Bazaar Checker**: prices from new-moon-bazaars.link's own API (with its owner's agreement):
  median, the middle half of the sales, what's on sale now; a **stall map** on the game's own
  map of Shinjuku Babel, Community Area and Home III, with you on it live; **×** folds the panel
  into a price tag; search boxes keep the keyboard while you type.
- **Short buffs and debuffs** warn and blink by their own settings (Rotation bar tab: seconds
  and colours), on every overlay; long buffs keep the Buff list tab's.
- **Target frame: Show debuffs** (on): untick it to leave every debuff off the target frame.
- **Character slots**: up to 4 characters kept, 2 active at a time, chosen by you; a locked one
  gets no overlays or features. A warning when a third game client opens.
- **Durability**: what's in the Ammo slot is left out; expiring ammo is listed apart, with its
  days left.
- A loading message at startup until the overlays have what they need.
- Fixes: the Material Tank found on more setups; the Item Depository's price check listing
  nothing; gear sets' Overwrite and icons not sticking for some characters, and a name being
  typed lost on picking an icon; equipping with nothing worn; clicks on a game window that isn't
  the game's own size; overlays kept on top under Wine.

## 1.13.0

- **Hotkeys are Ctrl+ now** (Ctrl+H, Ctrl+M, Ctrl+U, Ctrl+K, Ctrl+F, Ctrl+F1–F12), and they work
  only while a game window is in front: other programs (a chat, a browser) keep every key. Keys
  still on the old Shift+ ones become the new ones; keys you set yourself stay.
- **Material Tank search**: not on the Disassembly window (same kind of window), and off while
  you disassemble; it sits above the tank, or beside it when there's no room above, never over
  its rows.
- **Price checker at the Item Depository**: box windows with a name of your own are recognized
  too (the button and the panel only knew "Item Depository").
- **Use system sounds** (renamed from Windows' sounds): where the system has none to pick from
  (Linux), the app's chimes play instead of nothing.
- **Linux (Wine)**: the app notices it runs through Wine and switches on **Wine mode**
  (Overlays, General, Linux (Wine)): the overlays always let clicks through (their ⚙ take clicks
  while unlocked), and the app never moves the focus between the game and its windows. The
  debug report names the Wine version.
- No error in the log when an update restarts the app.

## 1.12.0

- **Price checker** (Overlays, Price checker): a panel beside your **Bazaar Post** (and while you
  set up your bazaar), and beside the **Item Depository** by a price-tag button on the Item
  Depository List's title bar. **Buying**: look up any item. **Selling**: what's in your bazaar,
  each depository box (by its name) and your inventory, with a search box that tells where you
  have something. **Check** opens the item on new-moon-bazaars.link, with its price history, the
  median and what's on sale. Only items that can be traded and put in a bazaar are listed. It
  only reads; the app never clicks the bazaar or the depository.
- **Material Tank search** (Overlays, Material Tank): a search box on the Material Tank tells on
  which page an item is, and how many you have.
- **Hotkeys for the app itself** (Overlays, Hotkeys; off at first): hide / show the overlays,
  mute, unlock, the app's window, Repair kits, HP Focus and the teleport hotbar's places, each on
  a key of your choice. And **Mute all of the app's sounds** (Buffs tab, Sounds).
- The Overlays tab opens on **General**, now its first tab; Hotkeys, Material Tank and Price
  checker have tabs of their own.
- **Repair kits**: the plain *Repair Tool* and *Repair Tool (Non-Trade)* are used too, after the
  Repair Kits.
- The bazaar's, depository's and tank's contents are found once per game session (20 seconds or
  more, in the background) and remembered while the game runs, also when CLEAR-B starts again.

## 1.11.0

- **Skill cooldowns on the rotation bar**: pick your active skills (Rotation bar tab, **Add
  skills...**: your own, the ones used since you logged in first; **Also items** for items like
  Hustle Drink) and they show in a row of their own with the time until they're ready again, read
  straight from the game, so your cooldown reduction is already counted. A dark sweep shows how
  much of the cooldown is left; ready ones get a green frame.
- **A countdown sound per buff**: the ♪ by a watched buff gives it the chime or a sound file of its
  own, played once at 5 seconds left, twice at 4, ... five times at 1.
- **Windows' own sounds** instead of the app's chimes, one picked for *Running low* and one for
  *Ended* from what Windows' Sound settings have.
- **All overlays off** at once (Overlays, General, or right-click the tray icon), with **Play sounds
  even while all overlays are hidden**; and **Enable Repair All button** (Repair tab).
- Options under an unticked **Enable ...** are greyed out.
- **Teleport hotbar**: the Ariadne skill can sit on any key (=, numpad keys, F13...), but Enter,
  Escape, Tab and Shift, Ctrl, Alt alone. On PCs where Windows doesn't take the double click on a
  place, the hotbar switches to one click and **Warp**. F10 no longer leaves the game in Windows'
  menu mode.

## 1.10.0

- **The Overlays tab, reorganized.** Its own tabs: **Buffs** (watched buffs, sounds; it was a tab
  of its own), **Buff list**, **Rotation bar**, **Target frame**, **Party frames** and **General**.
  Each overlay's tab has a **live preview**: made-up buffs in every state (running, running low,
  about to end, off as a reminder and not), drawn exactly as the overlay draws them, with
  tooltips. Settings renamed to say what they do ("Enable my list of buffs", "Enable HP Focus",
  ...), and each overlay ends with **What happens to inactive buffs?**: Greyed out, Hide or
  Reminders.
- **Warning and blinking colours, your choice**: **Warning at and below** and **Blinks at and
  below** (Buff list tab), each with a colour picker; party and target effects follow them too.
- **Target frame, reworked**: three styles to pick from (Slim bar, Cast on top, Minimal). The
  cast reads *▶ Bufudyne (Ice ×150) → you* with the seconds until it lands, and is looked at about
  30 times a second, so short casts show from their start; a new target shows at once. **Show
  (de)buff names** lists effects one per line.
- **Party frames merged with the game's party list** (on by default): a strip under each member's
  row in the game's own party list, with their buffs and their demon beside them, so you click
  names there to target (with a skill queued, too). **Enable HP Focus** puts their HP in big
  numbers over the game's row. Debuffs get a row of their own.
- **Buff list**: buffs without a timer under a **TOGGLE BUFFS** heading; *Where* in Choose buffs
  can now put a buff on **both** the rotation bar and the list.
- **Repair tab**: the durability overlay is switched on and off here only (**Enable Equipment
  Durability overlay**), its warnings by maximum durability (up to 15, 16-25, 26-40, 41+), and the
  durability list has **Restore durability with Repair kits** to use your kits right away.
- **Teleport hotbar**: your own picture for any place, from a file (**Add image**) or a
  **Screenshot** (Windows' screen snip); the hotbar list shows each place's picture. **Set key**
  takes F10 too.
- Fixed: the durability overlay could stay empty for a character whose items carry a value
  right after their maximum durability.

## 1.9.2

- **Two character slots.** Only two characters may be logged in at once: three clients or
  characters at the same time is against the community guidelines and may lead to bans. The app
  registers two characters; a third gets no overlays and no other features, and a window offers
  to free a slot by deleting one of the two (the new one then takes it) or to leave it
  unregistered. With more than two characters from before, a window at start asks to delete down
  to two; until then the two played last keep their overlays and the others are locked.
- Teleport hotbar: the Ariadne skill's key is set by pressing it (**Set key**), so remapped keys
  work: a digit, a letter or F1 to F12. Your other clients no longer follow a warp.
- **Activate easter egg** is off for new users, sits above Found issues? Have suggestions?, and
  ticking it gives a hint where to find it.

## 1.9.1

- A new class, **Synther / SIer / Crafter / Other**, for characters that don't fight much: it adds
  no buffs; choose your own with Choose buffs. Switching to it from a fighting class takes that
  class's buffs away and keeps the ones you picked by hand.

## 1.9.0

- Target frame: **what it's casting**. While your target uses a skill, a bar under its HP fills
  until the skill lands, with the skill's name, its element (when the name makes it certain) and
  damage modifier from the game's own skill data. Red with "→ you" when it's aimed at you. How
  long a skill takes to land, and about how much it did to you, are learned as you play (from
  the game's clock and your HP) and kept in enemy_casts.json. A switch in the target frame's
  quick settings and the Overlays tab turns it off.
- The DPS meter is gone: the meter, its tab and settings, the fight history, the top 3 parses and
  ranks on the Dashboard, and sharing parses. The Dashboard shows the character and its watched
  buffs.
- Deleting a character also forgets what enemy skills did to it.
- The teleport hotbar's quick settings no longer offer "Choose buffs".
- README and Guide: the cast bar, the themed windows and the update check; new Dashboard pictures.

## 1.8.0

- Teleport hotbar: your Ariadne's Thread destinations as buttons over the game, with pictures of
  the places people go to most. A click opens the destination list (with an Ariadne's Thread from
  the inventory, or the Ariadne skill from Diaspora on the skill-bar key you name), scrolls to the
  place with the mouse wheel, double-clicks it and answers the game's "You are warping to ... Is
  this okay?" with Yes, only when it names that place. Places are known by their group (Home III's
  Terminal isn't Arcadia's), and each character's own list is read from the game. No Thread, an
  expired one, or a place the character hasn't unlocked: a "failed" sound and why.
- After a warp, a small window can ask whether your other clients follow; Yes warps them to the
  same place, one after another, and gives your game back the focus.
- The Teleport tab: show the hotbar, the Ariadne skill and its key, the places and their order,
  and whether to ask about following. The hotbar's gear sets the picture size and how many per row.
- The app's small windows (pickers, quick settings, Learn a recipe, the mixing bar, the update,
  feedback and debug-dump windows, the repair-kit and follow questions) follow the Dashboard theme.
- A quiet update check every hour (and at start when "Check for updates at start" is off): a newer
  version makes the Check now button pulse as "Update ready".
- Fixes: windows' update timers stop when the window closes; the warp question is found without a
  search the second time; a closed client's connection is let go at once; the hotbar keeps only
  the picture size in use.

## 1.7.3

- Auto mixing: a mix that times out once (the game was slow) is tried once more, after closing
  the mix window; never while a Split, vendor or amount window is open. Two in a row still stop.
- Running out of an ingredient is the normal end of a run, no longer logged as a warning.
- Quitting the app, or updating it, while it mixes asks first, as with Repair All.
- The bar over the game shows its last line (*Escape stops it after this mix*) in full.
- The Auto mixing tab says what it really clicks: the inventory's Item Mix, Split and Close
  buttons and the stack it splits too.
- Equipment durability: item names come from IMAGINATION's item table right away, instead of a
  search through the game's memory that could take a minute.
- README: pictures of Auto mixing, the bar over the game and Learn a recipe. Guide: the
  inventory picture, the retry, and the tabs missing from its contents.

## 1.7.2

- Hustle Drink: buying the Taurine Drinks works. Before every Buy it checks you have enough
  macca, and it counted only loose macca, not macca notes, so it pressed Cancel instead. It
  counts both now, as Repair All does.
- Taurine Drinks are bought in rounds: up to 4000 (what one Buy takes), mixed until they run
  out, then the next round, until the Orbs of Swiftness run out (or the mixes you set are done).
- A purchase or mix that stops writes why to the log.

## 1.7.1

- Auto mixing works on every client: it found the game's windows by fixed numbers, which differ
  between clients (one client's mix window is 399, another's 1253), so on some it timed out
  waiting for the menu bar with PC or the mix window. They are now found by their kind.
- It opens Item Mix with the inventory's own Item Mix button (only while that row is Material
  Tank, Valuables, Maps, Status, Item Mix as expected), and PC -> Item Mix only if that can't be
  used. After splitting a stack the inventory stays open for it.
- Learn a recipe shows your inventory as the game draws it: slots 1 and 2 with the items' own
  icons, green when right and red when not, S where a split stack goes and + the free slot the
  new item needs, with a line for each saying what's right or missing.
- A mixing step whose window the game re-creates, moves while opening, or closes a moment later
  (the PC menu, after another window closes) no longer times out: every step looks its window up
  again. A failed test mix is written to the log too.

## 1.7.0

- Auto mixing (a new tab): repeats an Item Mix recipe on the character picked on the left until
  the ingredients run out, at about a second a mix, with IMAGINATION's bot bundle. Recipes: Orb
  of Swiftness, Hustle Drink, Hyper Gemstone, and any you learn with + Learn a recipe (ONE test
  mix of inventory slots 1 and 2; Forget it removes one). For a recipe that takes the same item
  twice, one stack is enough: it is split evenly with the inventory's Split. For Hustle Drink it
  can buy the Taurine Drinks first (next to the Taurine Drink vendor), checking the item, the
  price, the amount and the total before every Buy, and what arrived after it. For Hyper
  Gemstone it says how many Precious Eggs to buy (never bought: they cost MF). While it mixes, a
  small bar over the game shows how far it is, the character's other overlays hide, and Escape
  stops it after the current mix.
- Never dropped, never sold, for mixing too: its clicks can only land in the mix window, the PC
  menu, the Split window and the Taurine Drink vendor's windows (the amount window only while it
  shows Taurine Drink), its only talk is the vendor's Buy, and in the inventory it only selects a
  stack of the recipe's item and presses Split and Close, only while the buttons there are Use,
  Collate, Split, Drop, Details, Close as expected (Drop is never pressed). It never clicks a
  stack that is already selected (that would use it). Mixing and Repair All never run at once.

## 1.6.8

- Colour-blind mode (Overlays tab, off, for all characters): every buff icon on the overlays gets
  a small letter tag from its name (Te for Tetrakarn, Mar for Makarakarn), different from the
  other icons on the same overlay, since some of the game's icons differ only in colour; and the
  colours that mean something come from a palette that stays apart for every kind of colour
  blindness: running out orange, critical yellow, debuffs purple, HP blue turning orange when
  low. Works with every theme.
- Activate easter egg (on), under your characters on the left: a falling metal pipe whenever your
  character or your demon dies.

## 1.6.7

- Switch skills that are on (Radiant Hands, Lord of Armor, bullet modes...) show in the buff list
  as a strip of their icons, after your buffs. A switch isn't a buff: the app finds them in the
  client's own skills, once per client in the background (a few seconds after logging in), then
  reads them in about a millisecond. My switch skills that are on (as icons): on; in the Overlays
  tab and the list's ⚙.
- Tooltips everywhere: hover over any buff or effect on an overlay (the buff list, the rotation
  bar, the target and party frames, the switch skills) for its name, what it does and how long
  it has left. Show what a buff does when hovering over it: Overlays tab, on, for all characters.
- The order of your buffs is yours: drag a watched buff by its ≡ in the buff list's ⚙ (My
  buffs, Partner's buffs) or the party frames' ⚙ (Party buffs, new there). The buff list, the
  rotation bar and the party frames show them in that order (buffs that are just "on" still last
  in the list). You and your partner each keep your own order.

## 1.6.6

- Overlay themes: the overlays in the game follow the Dashboard theme (Settings tab, on): their
  backgrounds, borders, headings and text, and the headings' font. Warnings keep their colours in
  every theme: running low, critical and missing, HP and MP bars, debuffs.
- Buff list: a thin line above the buffs that are just "on" (no timer), which come last. On; in
  the Overlays tab and the list's ⚙.
- Problems, suggestions, feedback (Settings tab, and "Found issues? Have suggestions?" on the
  left, which goes there):
  - Open an issue: a new GitHub issue, its layout filled in.
  - Create debug dump and send it: the debug log, now with no names in it. Characters become
    Character 1, 2..., party members Party member 1..., the same in every file, so it still reads
    as a whole; entity numbers, macca amounts and the Windows user name are taken out, and it is
    checked for any name left before it is saved. Then Report on GitHub (a new issue with the
    description filled in; drag the zip in) or send it on Discord.
  - Send suggestions or feedback: a GitHub issue, or Lacrima's profile in the Discord app (on
    discord.com without it).
- Repair tab: the warning for items with a maximum durability up to 15 is a durability now, like
  the other three, not a share of the maximum (6 for new characters). A share set before becomes
  the durability it meant for a maximum of 15 (40 % is 6).

## 1.6.5

- Delete a character on the left: hover over it and click the ✕ on its right, or right-click it.
  After asking, it forgets that character's settings, picture, fights and top 3 parses, and
  nothing of any other character. Not while it is logged in.
- Forgetting a character's fights or top parses (DPS meter tab, and the delete above) no longer
  saves over a dps_history.json or dps_records.json that couldn't be read at start-up.

## 1.6.4

- The equipment durability overlay works on every client: on some, the inventory records hold
  something other than 0 after the slot number, and every piece was skipped (the overlay never
  showed).
- The ⚙ (and the durability overlay's ▾) are drawn inside their overlay instead of being small
  windows of their own: they can no longer fall behind while an overlay is dragged, hide under
  it, or snap back into place seconds later. An overlay lets the mouse through to the game
  except while the cursor is on one of its buttons (or while it is unlocked).
- A dragged overlay moves at once, and is saved exactly where it was dropped.

## 1.6.3

- Two monitors: **Show the overlays on every client while one is in front** (Overlays tab, off;
  for all characters). Every client's overlays show while any of your game clients is in front,
  not while another program is. A client's overlays hide while it is minimized or a quarter or
  more of its game window is covered by another window (Discord, a browser, the other game).
  Turning it on warns first: with the game windows overlapping, overlays can still cover the
  other game.
- A settings.json edited by hand with a list where a class name or buff belongs no longer
  stops the app from starting; such values are dropped.
- Saving a file from two places at once (two clients' background searches, say) no longer
  fails now and then: each save has its own temporary file.
- A run named after part of two dungeons' names ("Shibuya": Shibuya Quartz and Shibuya Metro)
  no longer counts for whichever of them came last; such a name stands for neither.
- The durability warnings in settings.json are kept within what the Repair tab allows.
- Short numbers round properly at the edges: 999.6 is "1.0k" (not "1000"), 999,600 is "1.0m".
- An update whose zip holds a file on another drive is refused as unsafe, like any other path
  outside the update folder.
- A buff timer never shows below 0:00, and a durations.json with an endless duration in it is
  ignored there.

## 1.6.2

- Equipment durability overlay: one line like the game's own, *Equipment Durability (75%)*
  (all your gear's durability together). Its ▾ opens every item with a durability, worst
  first, as *name  current / maximum*, like the ⚙ opens quick settings; a click into the game
  closes it. Once a piece reaches its warning, the line blinks red: *Warning: Grid Top at
  7 / 30* (and how many more). The durability is read from the game as you play; nothing is
  clicked.
- When a piece warns is set in the Repair tab, by its maximum durability: up to 15 (rings and
  the like) at a share of it (40%), 16 to 25, 26 to 39 and 40 and more at a durability left
  (8 each).
- Repair All: **Only repair pieces at or below their warning** repairs just those, and leaves
  the rest.
- Buff names on clients where the game's table of them isn't in its usual place (every buff
  showed as *Status 101* and so on, when no other character on that PC had saved the names):
  the app now finds the table in the client's memory, in a few seconds, and saves it as before.
- The DPS meter's quick settings (its ⚙) open again; 1.6.1 broke them.

## 1.6.1

- Repair All and repair kits: moving the mouse while they work stops them with "Stopped: the
  mouse moved" under the button (nothing is ever clicked by mistake: a click only happens once
  the game shows the right button under the pointer). Before, it said only "Stopped, see
  overlay.log", and the log called it a crash. The status says "hands off" while they work,
  and the kits window asks to keep the mouse still.
- Dashboard: the top parses as a podium (your three best, each from a different dungeon or
  boss), then every dungeon and boss with its own #1 to #3, marked with the game's own gold,
  silver and bronze boxes (read from the game folder). As before, a parse that beats one of a
  dungeon's three takes its place, and one that doesn't is ignored. Each parse shows its DPS,
  biggest hit, biggest hit total, clear time (a dungeon from the first hit to the boss boxes,
  walks included) and date, in columns. Every dungeon and boss gets one row with its #1 (and
  #2 and #3 in short); a click opens it to all three. All of them are listed, sorted by best
  DPS, name or latest parse.
- The DPS meter keeps each fight's biggest hit total: the biggest attack with its "Also dealt"
  extras (Technical Attack, Pursuit) added up. It is in shared parse files too.
- A dungeon is one entry even when a run got a room's name instead of the dungeon's (when the
  game's "You have entered" message wasn't seen): "Masakado" counts as Mound of Masakado.
  Such names are built in where known and learned during runs (zone_aliases.json); runs
  already kept under the room's name join their dungeon's top 3.
- Without IMAGINATION, the start-up message explains what to do: install IMAGINATION, start it
  once, start CLEAR-B Overlay again.

## 1.6.0

- Dashboard (a new first tab) for each character: its picture, name, level and classes,
  its top 3 parses on every dungeon and boss, and its watched buffs, long buffs and rotation
  bar apart. The picture is copied from the game's Information window whenever you open it
  on the VA Costume tab; nothing is clicked for it. Refresh picture tells you what to
  open; Change classes picks the character's classes again.
- Five dashboard themes, picked in the Settings tab: Digitalize and Compendium after the
  game's own windows, Golden Ark Casino, Ruined Tokyo and Clean CLEAR-B.
- Top 3 parses on each dungeon and boss, kept for good (clearing the fight history leaves
  them) until a better one beats them. They replace "Best DPS per enemy", and are filled from
  your fight history the first time. The history marks them #1 to #3.
- Ranks like FFLogs': each parse's percentile against a table of shared parses that comes
  with the program, in FFLogs' colours. Worked out whenever shown, so a newer table ranks old
  parses anew. The first table comes with a later update. Share parse saves a fight as a
  file to send in for it, without your character's name.
- DPS is counted one way now, like ACT: over the fight clock, which stops after a few
  seconds without damage. The WoW way and its setting are gone.
- The DPS meter never measures party members' DPS, on purpose, to avoid conflict and toxic
  behaviour: it is a tool to measure yourself, and to compete with shared parses if you like.
- Every character needs at least one class: characters without one are asked at the next
  start, and the class picker can't be skipped until one is ticked.
- Settings tab with the app's own settings (start in the tray, updates, the dashboard's
  theme). The sidebar keeps the characters, the guide and the version.
- Create debug log (Settings tab) replaces the Debug logging switch and the Save debug
  report button: pick the character, start, make the problem happen, click Done logging,
  describe it in a few words, save. The zip has your description in it, to send to Lacrima on
  Discord (.lacrima). It stops by itself after 30 minutes.
- After Repair All, the "Use repair kits now?" window brings the mouse pointer with it (just
  above its buttons; nothing is clicked).
- The DPS meter tab shows only its settings, over both columns; the Overlays tab has Mouse
  and "Buffs that are off" side by side; the window starts bigger; texts in the Settings tab
  no longer wrap after a few words; a page's scrollbar no longer stays after switching to a
  shorter one.
- Dungeon names without a tag show whole on the meter ("Mound of Masakado").
- Sturdier: "Refresh picture" waits a minute at most; a picture copy that hangs is given up
  after 20 seconds; a dungeon name that couldn't be read is looked up again a minute later; a
  class picker that disappears comes back.
- The README shows every tab and overlay in pictures.

## 1.5.0

- DPS meter: a dungeon is one fight from your first hit until the boss's loot boxes appear,
  through all its areas; it ends when you leave the dungeon, and a boss rush's next room goes
  on with it. Its DPS is over the time in combat (walks between pulls don't count); the meter
  shows the run's time and the dungeon, e.g. "2:48 Shibuya (!) cleared", and the history lists
  it under the dungeon's name. It can be switched off in the DPS tab.
- The overlays also hide while you trade with another player, as they do in a conversation.
- Target frame: chips under the HP bar show what the target reflects (red) or drains (purple),
  always all of them, then its strongest one or two weaknesses with the damage they take (green
  outline) where there is room, read from the game's own demon data (variants such as
  "Nightmare ..." have their own). It can be switched off in the Overlays tab or the target
  frame's quick settings.
- Folders that earlier updates downloaded into (about 30 MB each, in Windows' temp folder)
  are removed at start; they were left behind before.
- The release page the update check opens in your browser must be one of this program's
  GitHub release pages.
- Enemy affinities are read per demon type when first targeted, instead of all 5411 kept in
  memory; a read that fails is tried again after 30 seconds, not many times a second.
- The fight history keeps at most an hour of a fight's damage per second.
- The program no longer ships an unused copy of its icon as a PNG.
- Fixed a memory leak: the overlays grew the program by about 3 MB a minute while they were
  drawing (Tk keeps part of every drawing item it deletes, and the overlays drew everything
  anew ten times a second). They now change the items they drew before instead.
- Lighter on the CPU, above all in crowds: the check whether a fight's enemies are still alive
  only looks once the hits stop, reads just their HP and stops at the first one alive; the
  target's kind is looked up once per target; text sizes are remembered; the app window isn't
  refreshed while it is minimized or in the tray. And on a slow PC the overlays follow the
  game less often during heavy moments instead of taking more than about a third of a core.

## 1.4.0

- DPS tab: click a fight in the history for its graph: the DPS over the fight (your demon's
  as its own green line when separate), the fight's average as a dashed line, and the DPS at
  any moment on hover. Fights now keep their damage per second for this; fights from before
  1.4 have no graph.
- The DPS meter shows how it counts (WoW or ACT) next to the fight time.

## 1.3.2

- DPS meter: a fight now ends once no enemy you hit in it is left alive nearby (checked every
  second, after 2 seconds without a hit). Before, a lone boss's death didn't always end the
  fight. The option is now called "End the fight once its enemies are dead".

## 1.3.1

- Fixed: on some game clients the status table (the buffs' names) can't be read, and the buff
  list and rotation bar then showed nothing at all for that character. The copy saved from
  another client or an earlier run now stands in, and the client's own is tried again every
  30 seconds instead of many times a second (which also filled the log).
- The debug report says which game build each client runs and whether its status table could
  be read.

## 1.3.0

- Save debug report (in the sidebar): a zip on your Desktop with the logs, your settings, and
  what the app sees right now in each open client: every effect on you, your partner, party
  members and the target, whether it is watched, and why it shows or not. Nothing is sent
  anywhere; your Windows user name is taken out. When the app stops with an error, it offers
  to save one.
- Debug logging (in the sidebar): the log also records what the overlays show and why,
  whenever that changes.

## 1.2.1

- DPS meter: a boss fight is no longer cut into pieces when its adds die. "End the fight when
  the target dies" now ends it only when no other enemy you hit in the fight is still alive.
- No sounds for buffs lasting a minute or less, wherever they show (before, only buffs on the
  rotation bar were silent, so with a shorter bar limit some short buffs still played sounds).
- New characters start with the target frame's "Effects that are off" on Hide.

## 1.2.0

- Repair kits after Repair All (Repair tab): a failed repair point lowers an item's maximum
  durability, and repair kits win it back. After Repair All, once the repair window is closed,
  if you hold kits, a small window asks whether to use them now; OK opens the inventory (kits only work from there) and uses
  kits on the items the kit window lists, until the list is empty (nothing more to restore; no
  kit is spent when it is empty from the start), the kits run out, or the most kits per run is
  reached. Repair Kits come first; Repair Tool (Hyper) and (Hyper, Non-Trade) only when allowed
  in the settings. Every step waits for the game to react, and the run stops if it doesn't.
- Two things the program never does, enforced in code (safety.py) and checked by the tests:
  drag an item out of the inventory (dropping it), and sell an item. The overlays get a
  read-only view of the game; Repair All may only click inside the repair window, the kit
  window and their confirm popups, and may only use (double-click) repair kits.
- Statuses the game has several times under one name (Panic, Poison, Charm, High Noon, ...)
  are one entry in Choose buffs now, counting any version. Watched ones move over by themselves.
- New characters start with "Close the repair window afterwards" and "Ask to use repair kits
  after Repair All" on.
- The overlays hide while you talk to an NPC or have a store open, like the game's own HUD
  (the Repair All button stays).
- Debuffs have a red frame on every overlay.
- Party frames: "Also every debuff on them" shows each debuff on party members and their
  demons (on for Enhancement and Support Bullet). Their icons have tooltips too.
- Every overlay has a header with its name, and its ⚙ inside it on the right, like the buff list.
- The mouse wheel over a list (fight history, ...) scrolls only that list, not the page as
  well, and no longer changes drop-downs and number boxes.

## 1.1.0

- A guide (GUIDE.md, and the Guide button in the app) explains every setting: what You,
  Partner, Party and Target mean, Where, Remind, the ways to show buffs that are off, the DPS
  meter's options and more.
- "Show greyed" is now "Show greyed out".
- The Watched buffs card no longer flickers: it lists what is watched and how it shows (bar,
  reminder, no bar yet, ticked off) and is rebuilt only when that changes; the live state is on
  the overlay in the game.
- Effects only enemies get have their own group in Choose buffs, "Enemy only". New characters
  no longer get every ailment on the target's list, and the lists 1.0 filled that way are
  cleaned once (the enemy debuffs your classes watch stay).
- Setting a buff's full duration by hand is gone: the app learns durations itself, and Choose
  buffs still shows them.
- Enemy-only effects (Arcane Burn, Damage Hex, Close-Range, Long-Range and Spell Guard Crushed,
  Lifebreak, Curse of Four Wounds, ...) show only in their own group, and only their Target and
  Remind columns can be ticked.
- Windows that can run out of room scroll: the class picker (which also opens at a size that
  fits the screen), the Buffs tab, the update notes, and the buff list's quick settings in the
  game (up to the game window's height).

## 1.0.1

- DPS meter, demon kept separate: when only your demon has done damage, the big number shows
  its DPS (in green, "demon") instead of 0, and the line under it gives both totals.
- The window's title bar shows the logo again instead of a broken picture.
- The DPS meter no longer asks you to turn on Show Damage Log: the game keeps the damage lines
  whether or not the chat shows them.

## 1.0.0

The first public release.

- The taskbar shows the CLEAR-B logo (the window icon no longer depended on the tray icon), and
  the tray icon works again (0.17.0 lost part of its setup).
- The update check also checks every redirect of a download against GitHub's own hosts, refuses
  a download that would unpack to more than 1 GB, and copies the update correctly into folders
  whose names have letters beyond English.
- The DPS meter's session total no longer keeps every fight in memory.
- Code: the shared overlay base and the target and party frames moved to overlays/, reading the
  target and party to world.py. README: what the app does and doesn't do to the game and with
  your data.

## 0.17.0

- The app is now called CLEAR-B Overlay, with its own logo as the icon of the program, the
  window, the taskbar and the tray (assets/; tools/make_icon.py makes the icon from the logo).
  Settings, durations and the DPS history move from %LOCALAPPDATA%\IMAGINE Overlay to
  %LOCALAPPDATA%\CLEAR-B Overlay on the first start.

## 0.16.0

- How DPS is counted can be switched: WoW (the default, like Details!' effective time: the whole
  fight from the first damage to the last) or ACT (the fight clock stops after a few seconds
  without damage).
- Your demon's damage can be kept separate (your DPS is yours alone; the demon has its own line
  with its own DPS, and its own green line in the graph) or included in yours (a green part of
  the bar, one line in the graph). A line in the graph only shows when it isn't 0.
- The fight history and best DPS follow both choices. The DPS meter tab scrolls when it doesn't
  fit.

## 0.15.0

- The DPS meter has its own tab (Buffs, Overlays, DPS meter, Repair) with its settings, the best
  DPS per enemy (Forget clears it), and a fight history: every finished fight of the character,
  kept across restarts (dps_history.json, up to 200 per character), with when, length, DPS,
  total, hits, biggest hit and main target; pick one for its parts and targets. Clear empties it.

## 0.14.0

- DPS meter (off until switched on, in the Overlays tab or its gear): your own damage and your
  demon's, read from the game's damage log (turn on Show Damage Log in the chat); nobody else's
  damage is ever counted. DPS, fight time, total, hits, biggest hit; one bar for your damage split
  by colour (Hits blue, Technical Attack red, Pursuit orange) with a legend, the demon on its own
  line; a DPS curve; damage per target; best DPS per enemy and the
  session's DPS. Fights start with the first damage; like ACT, the fight clock stops after a few
  seconds without damage and a new fight starts after longer. Fights also end on a zone change,
  when the target dies, or with End fight. The last fights can be shown again. Every timer and
  switch is in the settings.

## 0.13.0

- The target frame shows every effect on the target; nothing needs adding by hand. The enemy
  debuff tracker (learning debuffs, Add / Ignore) is gone, with its settings.
- Hover an effect in the target frame for a tooltip: its name, what it does (the game's own
  description) and the time left. An effect with several stacks shows their number on its icon.
- A new character watches every "Ailments and debuffs" status on its target, and Movement
  Speed Up EX (any version) and Hustle Boost on itself, as reminders.
- The buff list's quick settings have a Remind checkbox next to each buff.
- The gears of the rotation bar, target and party frames show next to them from the start
  (they could sit hidden under a new window).

## 0.12.0

- The overlays let clicks through to the game while locked, so the cursor can cross them
  without stealing the game's focus (a held key no longer gets stuck). Their gears and quick
  settings take clicks: while the cursor is on one, it becomes the active window so the game
  doesn't see the click, and the game gets the focus back when the cursor leaves. Unlocked, the
  overlays take clicks the same way, for dragging.
- Enemy debuff tracker, in the Target frame card of the Overlays tab: every effect seen on an
  enemy (the target, or any enemy nearby) is learned, and new ones are offered to add (Add,
  Ignore, Add all, Ignore all). The target's quick settings say when new ones are waiting.
- "If off" is now "Remind", with an explanation in the Overlays tab and in Choose buffs; the
  mode is called "Only reminders".
- New characters start with: buffs that are off shown only as reminders (rotation bar: hidden),
  party frames off unless the class buffs others.
- Choose buffs opens in front from a quick panel, and opening it again closes the one already
  open (changes are saved as they are made).
- Sizes in settings.json are kept to the range the quick panels offer.

## 0.11.0

- Unlock to drag works per character, closes the quick settings, and a click into the game
  locks again. Quick settings close on any click elsewhere.
- Overlays tab: show or hide the buff list, rotation bar, target frame and party frames (a
  hidden one isn't shown when unlocked either), and for each what to do with watched buffs that
  are off: show them greyed, hide them, or show only the ones ticked under "If off".
- Watch lists for the party and the target (Party and Target columns in Choose buffs).
- Presets: the rotation buffs always go on the rotation bar; Enhancement and Support Bullet
  watch their team buffs on themselves and the party (party frames on for them, off for other
  classes); the enemy-only debuffs are watched on the target. Characters that chose classes get
  the new presets once.

## 0.10.0

- Target frame: the targeted enemy's or player's name, HP bar with numbers, and the effects on
  it with seconds left; the ones you watch on others come first, outlined.
- Party frames: each party member (and their demon) with HP and MP, and the buffs you watch on
  others, lit with seconds left or greyed while missing. Read from the game's party list, so
  members show up as soon as they join; one too far away shows only HP and MP.
- "Others" column in Choose buffs; Support Bullet and Arcane Burn from the class picker go there.
- Every overlay part has its own gear: unlock to drag, switch it on or off, and set its sizes
  (width, icons, text). The buff list's width, icon and text size can be set too.

## 0.9.0

- Rotation bar: short buffs (60 seconds or less by default, once their duration is learned)
  show as big icons near the middle of the game window, in a fixed order, with seconds left
  and a draining line. The last 3 seconds glow red and blink; a buff that is off is greyed.
  The mouse goes through the bar while it is locked; unlock it to drag it.
- The buff picker's new Where column puts any buff on the bar or in the list by hand.
- Short buffs on the bar play no sounds.

## 0.8.0

- Class picker: shown once for every new character (and from Classes in the app). Each class
  adds its buffs to the watched buffs; Enhancement can add them for the demon too, Sanguine
  Contract adds the demon's buffs. Changing classes later swaps their buffs and keeps buffs
  chosen by hand.
- Buff bundles: the four -kajas as one entry, and "any version" entries for buffs the game has
  several of (Momentum per element, Ironclad, Assault, ...).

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
