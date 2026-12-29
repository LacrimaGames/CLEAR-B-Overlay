"""Plugins (the Plugins tab): the app's features in groups the player turns on or off.

Every plugin ships inside the app (nothing is downloaded). One that is off gets no tab, no page,
no windows over the game, no hotkeys, and reads nothing from the game: its pages and per-client
parts aren't made, its timers and reads don't run. Its settings stay as they are in settings.json,
untouched, for when it is turned on again. Changes apply with a restart of the app (restart_command:
a new copy that waits for this one to close).

Until the player has chosen (plugins_chosen), every plugin is on: settings from before plugins, and
anything that doesn't know about them (the tests' stand-in apps), work as they always did. The first
start after the update asks once (plugins_page.FirstStart): a returning player finds ticked what they
use (used()), a new player a few to start with (NEW_PLAYER).

A plugin turned on that the player doesn't know yet shows its short guide (GUIDES; plugins_page.
PluginTour) the next time the window shows: several at once go in one guide, a plugin at a time,
each skippable.
"""
import json
import logging
import os
import sys

from . import storage

log = logging.getLogger("plugins")

ON, CHOSEN = "plugins_on", "plugins_chosen"
SEEN, DUE = "plugin_guides_seen", "plugin_guides_due"
KNOWN = "plugins_known"                # the later plugins (LATER) the player's choice already covers
DEFAULTS = {ON: [], CHOSEN: False, SEEN: [], DUE: [], KNOWN: []}
CORE = "Dashboard · Settings · Hotkeys · item protection · languages · updates"
NEW_PLAYER = ("combat", "marker", "range", "colours", "bag", "clock", "bazaar")      # ticked at first for a new player


def adds_lines(p):
    """The card's lines: "Adds tools: Repair, Gear Swapper", "Adds overlays: ..."; a line without a
    kind is shown as it is."""
    return [f"Adds {KIND_NAMES.get(kind, kind)}: {which}" if kind else which for kind, which in p.adds]


KIND_NAMES = {"tools": "Tools", "overlays": "Overlays", "hotkeys": "Hotkeys"}   # (as the app's tabs say it)


class Plugin:
    def __init__(self, key, name, what, adds, tools=(), kinds=(), parts=(), hotkeys=(), overlay_tabs=()):
        self.key, self.name, self.what = key, name, what
        self.adds = tuple(adds)              # [(what it adds: "tools", "overlays", "hotkeys"; which)]
        self.tools = tuple(tools)            # the Tools tab's tools (App.TOOL_TABS keys)
        self.kinds = tuple(kinds)            # its overlays over the game (Floating.kind)
        self.parts = tuple(parts)            # its parts of each game client (Client attributes)
        self.hotkeys = tuple(hotkeys)        # its hotkeys (hotkeys.ACTIONS names; "teleport": all of them)
        self.overlay_tabs = tuple(overlay_tabs)    # the Overlays tab's own tabs


PLUGINS = (
    Plugin("combat", "Combat Overlays",
           "Track your buffs with the Buff List, Rotation Bar, Target Frame, Focus Target, and Party Frames.",
           (("overlays", "Buff List, Rotation Bar, Target Frame, Focus Target, Party Frames"),
            ("hotkeys", "Ctrl+T, Ctrl+F")),
           kinds=("list", "bar", "target", "focus", "party"),
           hotkeys=("focus", "hp_focus"), overlay_tabs=("buffs", "list", "bar", "target", "party")),
    Plugin("marker", "Target Marker",
           "Marks your target in-game so you can see it in a crowd or behind damage numbers.",
           (("overlays", "Target Marker"),), kinds=("marker",), overlay_tabs=("marker",)),
    Plugin("range", "Skill Range",
           "Marks your skills and your demon’s skills that cannot reach your target, on the game’s skill bar "
           "and on the Rotation Bar.",
           (("overlays", "Skill Range"),), kinds=("skill_range",), overlay_tabs=("skill_range",)),
    Plugin("colours", "Skill Colours",
           "Colours your skills to show what your target is weak to, resists, nulls, absorbs, or reflects.",
           (("overlays", "Skill Colours"),), kinds=("skill_colours",), overlay_tabs=("skill_colours",)),
    Plugin("bag", "Bag and Supplies",
           "Shows your free inventory space and low supplies in small in-game badges.",
           (("overlays", "Bag Space, Supplies"),), kinds=("bag", "supplies"), overlay_tabs=("bag",)),
    Plugin("alerts", "Combat Alerts",
           "Alerts you when an enemy starts a dangerous cast or a tracked enemy appears.",
           (("tools", "Callouts"), ("overlays", "Callouts")),
           tools=("callouts",), kinds=("callouts",)),
    Plugin("recap", "Death Recap",
           "When your character dies, shows what hit you in the last 5 seconds: the damage, the healing, and "
           "your HP.",
           (("overlays", "Death Recap"),), kinds=("recap",), overlay_tabs=("recap",)),
    Plugin("enemies", "Enemy Tracker",
           "Shows how many enemies are left in your dungeon room, where they are, and what opens the door, "
           "even if the game does not show them on low graphics settings.",
           (("overlays", "Enemy Tracker, Room Map, Enemy Arrow"),),
           kinds=("enemies_left", "room_map", "room_arrow"), overlay_tabs=("enemies",)),
    Plugin("clock", "Game Clock",
           "Shows the in-game time, the moon phase, and the server time on the game’s compass.",
           (("overlays", "Game Clock"),), kinds=("clock",), overlay_tabs=("clock",)),
    Plugin("bazaar", "Bazaar Checker",
           "Price checks beside the Bazaar Post and Item Depository, hover price tooltips, and a Wishlist.",
           (("tools", "Bazaar Checker"), ("overlays", "Price Panels, Prices on Hover, Wishlist Popup")),
           tools=("prices",), parts=("prices", "depot", "stall_prices", "hover_price")),
    Plugin("gear", "Gear Maintainer",
           "Gear Swapper and its bar, Repair All and Repair Kits, the Equipment Durability overlay, and UI Fixer.",
           (("tools", "Repair, Gear Swapper, UI Fixer"),
            ("overlays", "Repair All Button, Equipment Durability, Gear Sets Bar"),
            ("hotkeys", "Ctrl+K, Gear Sets")), tools=("repair", "gear", "fixer"),
           kinds=("gear", "gear_sets"), hotkeys=("kits", "gearset")),
    Plugin("lookup", "Item Lookup",
           "View item slots and drop locations, SI’d items, analyzed players, and saved gear sets.",
           (("tools", "Item Lookup"), ("overlays", "Item Lookup, Slots on Hover"), ("hotkeys", "Ctrl+I, Ctrl+O")),
           tools=("lookup",), kinds=("lookup",),
           parts=("lookup", "hover_slots"), hotkeys=("lookup", "lookup_open")),
    Plugin("guide", "Dungeon Guide",
           "Shows a map and the steps of the dungeon you are in, with its bosses, enemies, and drops.",
           (("tools", "Dungeon Guide"), ("overlays", "Dungeon Guide")), tools=("guides",), kinds=("guide",)),
    Plugin("quests", "Quest Tracker",
           "Shows your active quests in-game and what is left to do.",
           (("tools", "Quest Tracker"), ("overlays", "Quest Tracker")), tools=("quests",), kinds=("quests",)),
    Plugin("runlog", "Run Log",
           ("Track Macca, item drops valued at bazaar prices, XP, and per-hour totals for dungeon runs and "
            "farming sessions."),
           (("tools", "Run Log"), ("overlays", "Run Log"), ("hotkeys", "Ctrl+R")), tools=("runs",), kinds=("run",),
           hotkeys=("run",)),
    Plugin("teleport", "Teleporter",
           "Shows every destination in one window when you use your Ariadne’s Thread or Ariadne skill.",
           (("tools", "Teleporter"), ("overlays", "Teleport Window"), ("hotkeys", "Ctrl+F1 to Ctrl+F12")),
           tools=("teleport",), kinds=("teleport_window",), hotkeys=("teleport",)),
    Plugin("mixing", "Auto Mixing",
           "Automatically performs saved Item Mix recipes and calculates the ingredients you need.",
           (("tools", "Auto Mixing"),), tools=("mixing",)),
    Plugin("tank", "Material Tank",
           "Adds a search box to the in-game Material Tank and a Store in Tank button.",
           (("tools", "Material Tank Lookup"), ("overlays", "Search Box, Store in Tank Button")), tools=("tank",),
           parts=("tank", "store")),
    Plugin("fusion", "Fusion Helper",
           "Find every demon fusion recipe and see what two demons can create.",
           (("tools", "Fusion Helper"), ("hotkeys", "Ctrl+J")), tools=("fusion",), parts=("fusion",),
           hotkeys=("fusion",)),
    Plugin("digitalize", "Digitalize Info",
           ("Hover over a demon in the Digitalize window to view its family, your Digitalize level, and the "
            "effect duration."),
           (("", "Displays a demon’s race and maximum Digitalize duration in an overlay when you hover over it."),)),
)
BY_KEY = {p.key: p for p in PLUGINS}
KEYS = tuple(BY_KEY)
_TOOL = {t: p.key for p in PLUGINS for t in p.tools}
_KIND = {k: p.key for p in PLUGINS for k in p.kinds}
_PART = {k: p.key for p in PLUGINS for k in p.parts}
_OVTAB = {k: p.key for p in PLUGINS for k in p.overlay_tabs}


# A plugin split in later versions: {old key: its new keys}. Settings that have the old key on (or its
# guide seen, or due) have all of the new ones instead (_settings), so nothing a player had disappears.
SPLIT = {"dungeons": ("guide", "quests", "runlog")}

# Plugins that came after players had chosen: {new key: the plugin it goes with}. Once, it is on where
# that one is on (its "This is new:" step shows it); from then on the player's own choice counts.
LATER = {"clock": "combat", "bag": "combat", "recap": "alerts", "enemies": "guide",      # (bag, recap: parts of
         "marker": "combat", "range": "combat", "colours": "combat"}                     # those before)


def _upgrade(s):
    known = s.get(KNOWN)
    if s.get(CHOSEN) and not (isinstance(known, list) and all(k in known for k in LATER)):
        known = known if isinstance(known, list) else []
        wanted = set(s.get(ON) or ())
        wanted |= {new for new, beside in LATER.items() if new not in known and beside in wanted}
        s[ON] = [k for k in (*KEYS, *SPLIT) if k in wanted]
        s[KNOWN] = list(LATER)
    for name in (ON, SEEN, DUE):
        keys = s.get(name)
        if isinstance(keys, list) and any(k in SPLIT for k in keys):
            wanted = set(keys)
            for old, new in SPLIT.items():
                if old in wanted:
                    wanted |= set(new)
            s[name] = [k for k in KEYS if k in wanted]      # (the old key isn't in KEYS: left out)


def _settings(app):
    s = app if isinstance(app, dict) else getattr(app, "settings", None)
    if isinstance(s, dict):
        _upgrade(s)
    return s


def chosen(app):
    s = _settings(app)
    return isinstance(s, dict) and bool(s.get(CHOSEN))


def on(app, key):
    """Whether plugin `key` is on (every one is, until the player has chosen)."""
    s = _settings(app)
    if not isinstance(s, dict) or not s.get(CHOSEN):
        return True
    return key in (s.get(ON) or ())


def tool_on(app, tool):
    return tool not in _TOOL or on(app, _TOOL[tool])


def kind_on(app, kind):
    """Whether overlay `kind` may show. The callouts' banner also tells you that you entered a dungeon
    low on supplies and that a party member is down: it is there for Bag and supplies and for Combat
    overlays (the party frames) too. The window on the skill bar shows the marks of Skill Range and those
    of Skill Colours."""
    if kind == "callouts":
        return on(app, "alerts") or on(app, "bag") or on(app, "combat")
    if kind == "skill_range":
        return on(app, "range") or on(app, "colours")
    return kind not in _KIND or on(app, _KIND[kind])


def part_on(app, part):
    return part not in _PART or on(app, _PART[part])


def overlay_tab_on(app, tab):
    """Whether the Overlays tab's own tab `tab` is there."""
    return tab not in _OVTAB or on(app, _OVTAB[tab])


def place_on(app, where):
    """Whether a tab a tour opens ([top or tool tab, Overlays tab's own tab]) is there."""
    if not where:
        return True
    if not tool_on(app, where[0]):
        return False
    return len(where) < 2 or overlay_tab_on(app, where[1])


def hotkey_on(app, action):
    for p in PLUGINS:
        for h in p.hotkeys:
            if action == h or (h in ("teleport", "gearset") and action.startswith(h)):
                return on(app, p.key)
    return True


def turned_on(settings):
    """[keys] on, in the plugins' order."""
    return [k for k in KEYS if on(settings, k)]


# ------------------------------------------------------------------ who used what

def _characters(settings):
    chars = settings.get("characters") if isinstance(settings, dict) else None
    return [c for c in (chars or {}).values() if isinstance(c, dict)]


def _count_file(name, data_dir=None):
    """How many entries a list kept in a file of the app's data folder has (0: none, unreadable)."""
    try:
        with open(os.path.join(data_dir or storage.DATA_DIR, name), encoding="utf-8") as f:
            data = json.load(f)
        return len(data) if isinstance(data, (list, dict)) else 0
    except (OSError, ValueError):
        return 0


def used(key, settings, data_dir=None):
    """Why a returning player is taken to use plugin `key` ("12 saved places", "on now"), or None."""
    chars = _characters(settings)
    any_on = lambda k, default=True: any(c.get(k, default) for c in chars)
    g = settings.get
    if key == "combat":
        watched = max((len(c.get("buff_watch_you") or ()) for c in chars), default=0)
        if watched:
            return f"you watch {watched} buffs" if watched != 1 else "you watch 1 buff"
        if any(any_on(k) for k in ("list_enabled", "bar_enabled", "target_enabled", "party_enabled")):
            return "on now"
    elif key == "clock":
        if any_on("clock_enabled"):
            return "new"
    elif key == "marker":
        if any_on("marker_enabled"):
            return "new"
    elif key == "range":
        if any_on("range_hotbar") or any_on("range_demon") or any_on("range_bar"):
            return "new"
    elif key == "colours":
        if any(any_on(k) for k in ("colours_hotbar", "colours_demon", "colours_bar", "colours_marker")):
            return "new"
    elif key == "enemies":
        if any_on("enemies_left_enabled") or any_on("room_map_enabled") or any_on("room_arrow_enabled"):
            return "new"
    elif key == "bag":
        if any_on("bag_enabled") or any_on("bag_sound") or any(c.get("supplies") for c in chars):
            return "on now"
    elif key == "recap":
        if any_on("recap_enabled"):
            return "on now"
    elif key == "alerts":
        if g("callouts_on", True) and any(r.get("on") for r in g("callouts") or () if isinstance(r, dict)):
            return "callouts are on"
    elif key == "bazaar":
        wished = len(g("wishlist") or ())
        if wished:
            return f"{wished} items on your Wishlist" if wished != 1 else "1 item on your Wishlist"
        if any(g(k, True) for k in ("bazaar_price_check", "depository_price_check", "stall_prices", "hover_prices")):
            return "on now"
    elif key == "gear":
        sets = sum(len(c.get("gear_sets") or ()) for c in chars)
        if sets:
            return f"{sets} gear sets saved" if sets != 1 else "1 gear set saved"
        if any(c.get("ui_fixer_boxes") for c in chars):
            return "UI Fixer set up"
        if any_on("gear_enabled") or any_on("repair_button"):
            return "on now"
    elif key == "lookup":
        saved = _count_file("saved_players.json", data_dir)
        if saved:
            return f"{saved} saved gear sets" if saved != 1 else "1 saved gear set"
        if g("lookup_panel", True) or g("lookup_point", True):
            return "on now"
    elif key == "guide":
        if g("dungeon_guide", True):
            return "on now"
    elif key == "quests":
        if any_on("quest_tracker"):
            return "on now"
    elif key == "runlog":
        runs = _count_file("runs.json", data_dir)
        if runs:
            return f"{runs} runs in your Run Log" if runs != 1 else "1 run in your Run Log"
        if any_on("run_log"):
            return "on now"
    elif key == "teleport":
        places = max((len(c.get("teleport_places") or ()) for c in chars), default=0)
        if places:
            return f"{places} saved places" if places != 1 else "1 saved place"
    elif key == "mixing":
        if _count_file("mixer_recipes.json", data_dir):
            return "your own recipes saved"
    elif key == "tank":
        if g("tank_search", True) or g("tank_store_button", True):
            return "on now"
    elif key == "digitalize":
        if g("digi_info", True):
            return "on now"
    elif key == "fusion":
        if "fusion" in (g("hotkeys") or {}):     # (1.21 had it on for everyone, with its Ctrl+J)
            return "on now"
    return None


def first_choice(settings, returning, data_dir=None):
    """[(plugin, ticked, why)] for the first-start window."""
    out = []
    for p in PLUGINS:
        if returning:
            why = used(p.key, settings, data_dir)
            out.append((p, why is not None, why or "not used yet"))
        else:
            out.append((p, p.key in NEW_PLAYER, "suggested" if p.key in NEW_PLAYER else ""))
    return out


def choose(settings, keys, known=()):
    """Turn exactly `keys` on (the first start, or Apply on the Plugins tab). The guides of those
    newly on that the player doesn't know yet (not in `known`, nor seen) are due; [newly on]."""
    before = set(turned_on(settings)) if settings.get(CHOSEN) else set()
    keys = [k for k in KEYS if k in set(keys)]
    seen = [k for k in KEYS if k in set(settings.get(SEEN) or ()) | set(known)]
    new = [k for k in keys if k not in before]
    due = [k for k in KEYS if k in set(settings.get(DUE) or ()) | set(new) and k in keys and k not in seen]
    settings.update({ON: keys, CHOSEN: True, SEEN: seen, DUE: due, KNOWN: list(LATER)})
    log.info("plugins on: %s (guides due: %s)", ", ".join(keys) or "none", ", ".join(due) or "none")
    return new


def guide_done(settings, keys):
    """The guides of `keys` were shown (or skipped): not due any more."""
    settings[SEEN] = [k for k in KEYS if k in set(settings.get(SEEN) or ()) | set(keys)]
    settings[DUE] = [k for k in (settings.get(DUE) or ()) if k not in set(keys)]


# ------------------------------------------------------------------ the guides

# {plugin: [(where, spots, title, text)]}: where opens the place (as whatsnew's steps); spots are
# whatsnew.SPOTS names, or "tool:<tool>", "ovtab:<tab>", "tab:<top tab>"
GUIDES = {
    "combat": [
        (("overlays", "buffs"), ("ovtab:buffs",), "Choose your buffs",
         "Use the Buffs tab to choose which buffs to track on your character and demon. The in-game list shows "
         "their remaining time, turns orange when a buff is running low, and flashes red with a chime when it is "
         "about to expire."),
        (("overlays", "list"), ("ovtab:list", "ovtab:bar", "ovtab:target", "ovtab:party"), "One tab per overlay",
         "Enable or disable the Buff List, Rotation Bar, Target Frame, and Party Frames individually and "
         "preview their appearance. To change an overlay’s size, use the ⚙ button beside it in the game. "
         "Unlock the overlays to drag them in-game."),
    ],
    "marker": [
        (("overlays", "marker"), ("marker",), "Target Marker",
         "Marks your target in-game so you can see it in a crowd or behind damage numbers. Choose a style, a "
         "colour, and a size here. With Skill Range or Skill Colours, skills can also appear under your "
         "target."),
    ],
    "range": [
        (("overlays", "skill_range"), ("skill_range",), "Skill Range",
         "Marks skills that cannot reach your target with a dark red cover that shows how much closer you need "
         "to be. It works on the game’s skill bar and on the Rotation Bar. Your demon’s skills are measured "
         "from your demon. Turn each part on or off here."),
    ],
    "colours": [
        (("overlays", "skill_colours"), ("skill_colours",), "Skill Colours",
         "Colours your skills by how your target reacts to them: green for weak, yellow for resist, blue for "
         "null or absorb, and red for reflect. Skills without a colour do normal damage. Choose a style and "
         "your own colours here."),
    ],
    "bag": [
        (("overlays", "bag"), ("bag",), "Bag Space",
         "Displays a badge showing your remaining inventory slots. It turns orange and plays a chime at 5 free slots "
         "or fewer, then flashes red when your inventory is full."),
        (("overlays", "bag"), ("supplies",), "Supplies",
         "Track essential supplies and set a minimum quantity for each. An in-game badge lists items below their "
         "target quantity, a chime plays when supplies run low, and a warning appears if you enter a dungeon without "
         "enough."),
    ],
    "enemies": [
        (("overlays", "enemies"), ("enemies",), "Enemy Tracker",
         "Shows how many enemies are left in your dungeon room, which wave it is, and what opens the door, "
         "even if the game does not show them on low graphics settings. The Room Map shows where they are, and "
         "an arrow points to the nearest one. Turn each part on or off here."),
    ],
    "clock": [
        (("overlays", "clock"), ("clock",), "Game Clock",
         "Shows the in-game time, the moon phase, and the server time on the game’s compass. Choose one of "
         "three styles here."),
    ],
    "alerts": [
        (("callouts",), ("tool:callouts",), "Callouts",
         "Play a sound and show a banner when an enemy starts a dangerous cast or a tracked enemy appears. "
         "Configure the casts and enemies here, then select Test to preview an alert."),
    ],
    "recap": [
        (("overlays", "recap"), ("recap_tab",), "Death Recap",
         ("Review the damage you took in the 5 seconds before death, including the attacker, skill, and your HP "
          "after each hit.")),
    ],
    "bazaar": [
        (("prices",), ("tool:prices",), "Bazaar Checker",
         "Adds a price panel beside your Bazaar Post and Item Depository while they are open. Check any item or "
         "view your bazaar listings at current bazaar prices."),
        (("prices",), ("point_prices",), "Prices on hover",
         "Hover over a listing in another player’s stall, or an item in your inventory, depository, or Material "
         "Tank, to see its price alongside it."),
        (("prices",), ("wishlist",), "Wishlist",
         ("Add wanted items and your maximum price. An in-game notification appears when an item is listed at or "
          "below your limit.")),
    ],
    "gear": [
        (("repair",), ("tool:repair",), "Repair All",
         "Adds a Repair All button to the in-game repair window and can use Repair Kits afterward. The Equipment "
         "Durability overlay warns you before an item breaks."),
        (("gear",), ("tool:gear",), "Gear Swapper",
         "Save your equipped gear as a set and re-equip it with one click from the in-game Gear Sets bar. Items "
         "can be taken from your inventory and depository boxes."),
        (("fixer",), ("tool:fixer",), "UI Fixer",
         "A game client crash can reset the names and colours of your depository boxes. Use the UI Fixer to "
         "restore them."),
    ],
    "lookup": [
        (("lookup",), ("lookup",), "Item Lookup",
         "Search items by name, ID, stat line, or location. View all three slots and the item’s drop source, or "
         "select an item to see which tickets contain it."),
        (("lookup",), ("lookup_game",), "In-game panel",
         "Press Ctrl+I to open Item Lookup in-game (turn on Enable hotkeys for CLEAR-B in the Hotkeys tab "
         "first). Hover over an item in a bazaar stall or the Analyze window to view its slots."),
        (("lookup",), ("lookup_si",), "Your gear and other players’ gear",
         "Show My Current Gear lists every equipped item and the source of each slot. You can also save your own "
         "or other people's gear sets by analyzing them, and load them here."),
    ],
    "guide": [
        (("guides",), ("tool:guides",), "Dungeon Guide",
         "Opens in-game when you enter a dungeon and shows a map with the enemies that are still alive. In 85 "
         "dungeons, a list of steps follows you automatically. In the header, select the four arrows for the "
         "large guide, the small screen for the small guide, or – for the header only."),
        (("guides",), ("guide_opens",), "How the guide opens",
         "By default, only the header opens when you enter a dungeon. Here you can choose the small guide or "
         "the large guide instead, or turn the guide off."),
    ],
    "quests": [
        (("quests",), ("tool:quests",), "Quest Tracker",
         ("Track active quests in-game and see their remaining objectives. Hide quests you no longer want to "
          "follow.")),
    ],
    "runlog": [
        (("runs",), ("run_log",), "Run Log",
         ("Track Macca, item drops valued at bazaar prices, XP, and per-hour totals for dungeon runs and farming "
          "sessions.")),
    ],
    "teleport": [
        (("teleport",), ("teleport_window",), "Teleporter",
         "Use your Ariadne’s Thread or Ariadne skill in the game to open every destination in one large "
         "window. Select a destination to warp there. Choose one of three styles here, and select ★ on a "
         "destination to add it to your favourites."),
    ],
    "mixing": [
        (("mixing",), ("tool:mixing",), "Auto Mixing",
         ("Select a recipe and the number of mixes, then stand beside the mixing NPC. Auto Mixing performs the "
          "recipe for you. Press Escape to stop.")),
    ],
    "tank": [
        (("tank",), ("tool:tank",), "Material Tank",
         "Adds a search box to the in-game Material Tank to find which page contains an item. Store in Tank "
         "moves eligible stacks from your inventory into the tank."),
    ],
    "fusion": [
        (("fusion",), ("fusion",), "Fusion Helper",
         "Search for a demon to see every pair that can fuse into it, or check what the demons in your COMP can "
         "create. Press Ctrl+J to open the Fusion Helper over the game (turn on Enable hotkeys for CLEAR-B in "
         "the Hotkeys tab first)."),
    ],
    "digitalize": [
        (("overlays", "general"), ("digi",), "Digitalize Info",
         "Hover over a demon in the game’s Digitalize window to see its family, your Digitalize level, and the "
         "expected duration."),
    ],
}


def spot(app, name):
    """The widget(s) a guide's spot names."""
    from . import whatsnew as WN
    if name.startswith("tool:"):
        return app.tool_buttons[name[5:]]
    if name.startswith("ovtab:"):
        return app.ov_tab_buttons[name[6:]]
    if name.startswith("tab:"):
        return app.tab_buttons[name[4:]]
    if name == "digi":
        return app.digi_tick
    return WN.SPOTS[name](app)


# ------------------------------------------------------------------ the restart

AFTER = "--after"            # the new copy waits for this process to end first
SHOW = "--show"              # ... and shows its window (not the tray), on the Plugins tab
TAB = "--tab"                # ... or on this tab (the language: Settings)


def restart_command(pid=None, tab=None):
    """The command that starts the app again (the built program, or run.pyw from source); its window
    shows on `tab` (else the Plugins tab)."""
    pid = os.getpid() if pid is None else pid
    extra = [TAB, tab] if tab and tab != "plugins" else []
    if getattr(sys, "frozen", False):
        return [sys.executable, AFTER, str(pid), SHOW] + extra
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exe = sys.executable
    if exe.lower().endswith("python.exe") and os.path.exists(exe[:-10] + "pythonw.exe"):
        exe = exe[:-10] + "pythonw.exe"       # (no console window)
    return [exe, os.path.join(root, "run.pyw"), AFTER, str(pid), SHOW] + extra


def waited_for(argv):
    """The process `argv` says to wait for (AFTER), or None; and whether to show the window (True: on
    the Plugins tab; a tab's name: on that one)."""
    pid = None
    if AFTER in argv:
        i = argv.index(AFTER)
        try:
            pid = int(argv[i + 1])
        except (IndexError, ValueError):
            pid = None
    show = SHOW in argv
    if show and TAB in argv and argv.index(TAB) + 1 < len(argv):
        show = argv[argv.index(TAB) + 1]
    return pid, show


def wait_for_exit(pid, seconds=20):
    """Wait (up to `seconds`) for process `pid` to end: the copy restarting holds the app's lock."""
    import ctypes
    SYNCHRONIZE = 0x00100000
    k32 = ctypes.windll.kernel32
    handle = k32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not handle:
        return                                # (gone already)
    try:
        k32.WaitForSingleObject(handle, int(seconds * 1000))
    finally:
        k32.CloseHandle(handle)
