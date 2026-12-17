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
DEFAULTS = {ON: [], CHOSEN: False, SEEN: [], DUE: []}
CORE = "Dashboard · Settings · Hotkeys · item protection · languages · updates"
NEW_PLAYER = ("combat", "bazaar")      # ticked at first for a new player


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
    Plugin("combat", "Combat overlays",
           "Track your buffs with the Buff List, Rotation Bar, Target, Focus, and Party frames. Also display "
           "inventory space and supplies over the game.",
           (("overlays", "Buff list, Rotation bar, Target, Focus, Party frames, Bag space, Supplies"),
            ("hotkeys", "Ctrl+T, Ctrl+F")),
           kinds=("list", "bar", "target", "focus", "party", "bag", "supplies"),
           hotkeys=("focus", "hp_focus"), overlay_tabs=("buffs", "list", "bar", "target", "party")),
    Plugin("alerts", "Combat alerts",
           "Alerts for dangerous enemy casts, a Death Recap, and notifications when a party member is down.",
           (("tools", "Callouts"), ("overlays", "Callouts, Death recap, Party member down")),
           tools=("callouts",), kinds=("callouts", "recap")),
    Plugin("bazaar", "Bazaar Checker",
           "Price checks beside the Bazaar Post and Item Depository, hover price tooltips, and a Wishlist.",
           (("tools", "Bazaar Checker"), ("overlays", "Price panels, Prices on hover, Wishlist popup")),
           tools=("prices",), parts=("prices", "depot", "stall_prices", "hover_price")),
    Plugin("gear", "Gear Maintainer",
           "Gear Swapper and its bar, Repair All and Repair Kits, the Equipment Durability overlay, and UI Fixer.",
           (("tools", "Repair, Gear Swapper, UI Fixer"),
            ("overlays", "Repair All button, Durability, Gear set bar"),
            ("hotkeys", "Ctrl+K, gear sets")), tools=("repair", "gear", "fixer"),
           kinds=("gear", "gear_sets"), hotkeys=("kits", "gearset")),
    Plugin("lookup", "Item Lookup",
           "View item slots and drop locations, SI’d items, analyzed players, and saved gear sets.",
           (("tools", "Item Lookup"), ("overlays", "Item Lookup, Slots on hover"), ("hotkeys", "Ctrl+I, Ctrl+O")),
           tools=("lookup",), kinds=("lookup",),
           parts=("lookup", "hover_slots"), hotkeys=("lookup", "lookup_open")),
    Plugin("guide", "Dungeon Guide",
           "Automatically display the dungeon guide in-game, including routes, bosses, and recommended supplies.",
           (("tools", "Dungeon Guide"), ("overlays", "Dungeon Guide")), tools=("guides",), kinds=("guide",)),
    Plugin("quests", "Quest Tracker",
           "Your quests over the game, with what's left to do.",
           (("tools", "Quest Tracker"), ("overlays", "Quest Tracker")), tools=("quests",), kinds=("quests",)),
    Plugin("runlog", "Run Log",
           ("Track Macca, item drops valued at bazaar prices, XP, and per-hour totals for dungeon runs and "
            "farming sessions."),
           (("tools", "Run Log"), ("overlays", "Run Log"), ("hotkeys", "Ctrl+R")), tools=("runs",), kinds=("run",),
           hotkeys=("run",)),
    Plugin("teleport", "Teleporter",
           "Access saved destinations from an in-game hotbar and double-click to warp.",
           (("tools", "Teleporter"), ("overlays", "Teleport hotbar"), ("hotkeys", "Ctrl+F1 to Ctrl+F12")),
           tools=("teleport",), kinds=("teleport",), hotkeys=("teleport",)),
    Plugin("mixing", "Auto Mixing",
           "Automatically performs saved Item Mix recipes and calculates the ingredients you need.",
           (("tools", "Auto Mixing"),), tools=("mixing",)),
    Plugin("tank", "Material Tank",
           "Adds a search box to the in-game Material Tank and a Store in Tank button.",
           (("tools", "Material Tank Lookup"), ("overlays", "Search box, Store in Tank button")), tools=("tank",), parts=("tank", "store")),
    Plugin("fusion", "Fusion Helper",
           "Find every demon fusion recipe and see what two demons can create.",
           (("tools", "Fusion"), ("hotkeys", "Ctrl+J")), tools=("fusion",), parts=("fusion",), hotkeys=("fusion",)),
    Plugin("digitalize", "Digitalize info",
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


def _upgrade(s):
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
    return kind not in _KIND or on(app, _KIND[kind])


def part_on(app, part):
    return part not in _PART or on(app, _PART[part])


def overlay_tab_on(app, tab):
    """The Overlays tab's own tabs: Party frames also shows for Combat alerts (When a party member dies)."""
    if tab == "party":
        return on(app, "combat") or on(app, "alerts")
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
    elif key == "alerts":
        if g("callouts_on", True) and any(r.get("on") for r in g("callouts") or () if isinstance(r, dict)):
            return "callouts are on"
        if any_on("recap_enabled") or any_on("down_banner") or any_on("down_sound"):
            return "on now"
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
    settings.update({ON: keys, CHOSEN: True, SEEN: seen, DUE: due})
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
        (("overlays", "buffs"), ("ovtab:buffs",), "Pick your buffs",
         "Use the Buffs tab to choose which buffs to track on your character and demon. The in-game list shows "
         "their remaining time, turns orange when a buff is running low, and flashes red with a chime when it is "
         "about to expire."),
        (("overlays", "list"), ("ovtab:list", "ovtab:bar", "ovtab:target", "ovtab:party"), "One tab per overlay",
         "Enable or disable the Buff List, Rotation Bar, Target frame, and Party frames individually and preview "
         "their appearance. To change an overlay’s size, use the ⚙ button beside it in the game. Unlock the "
         "overlays to drag them in-game."),
    ],
    "alerts": [
        (("callouts",), ("tool:callouts",), "Callouts",
         "Play a sound and show a banner when an enemy starts a dangerous cast or a tracked enemy appears. "
         "Configure the casts and enemies here, then select Test to preview an alert."),
        (("overlays", "general"), ("recap",), "Death recap",
         ("Review the damage you took in the 15 seconds before death, including the attacker, skill, and your HP "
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
         "SMT tends to break the item depositories' names and colors. Use the fixer to quickly restore the names "
         "and colors."),
    ],
    "lookup": [
        (("lookup",), ("lookup",), "Item Lookup",
         "Search items by name, ID, stat line, or location. View all three slots and the item’s drop source, or "
         "select an item to see which tickets contain it."),
        (("lookup",), ("lookup_game",), "Over the game",
         "Press Ctrl+I to open Item Lookup over the game (turn on Enable hotkeys for CLEAR-B in the Hotkeys tab "
         "first). Hover over an item in a bazaar stall or the Analyze window to view its slots."),
        (("lookup",), ("lookup_si",), "Your gear and others'",
         "Show My Current Gear lists every equipped item and the source of each slot. You can also save your own "
         "or other people's gear sets by analyzing them, and load them here."),
    ],
    "guide": [
        (("guides",), ("tool:guides",), "Dungeon Guide",
         "Automatically display the dungeon guide in-game, including routes, bosses, and recommended supplies."),
    ],
    "quests": [
        (("quests",), ("tool:quests",), "Quest Tracker",
         ("Track active quests over the game and see their remaining objectives. Hide quests you no longer want "
          "to follow.")),
    ],
    "runlog": [
        (("runs",), ("run_log",), "Run Log",
         ("Track Macca, item drops valued at bazaar prices, XP, and per-hour totals for dungeon runs and farming "
          "sessions.")),
    ],
    "teleport": [
        (("teleport",), ("tool:teleport",), "Teleporter",
         "Place saved destinations on an in-game hotbar. Double-click a destination to warp there using an "
         "Ariadne’s Thread or the Ariadne skill. Organize destinations into separate bars."),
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
        (("overlays", "general"), ("digi",), "Digitalize info",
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
