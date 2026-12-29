r"""The app: its window, the open clients, and their overlays.

  Buffs       the buffs you choose, with their time left as a draining bar, warnings when
              one runs low, and "missing" when one isn't active (buffs/overlay.py)
  Repair All  a button in the repair window that repairs every item (repair/button.py)

The window lists your characters on the left; each has its own settings. Closing the window
quits the program. Settings, learned buff durations and the log are kept in
%LOCALAPPDATA%\CLEAR-B Overlay.

The overlays are not part of the game: they are small always-on-top windows of this program,
placed over the game by reading game memory, and they never take keyboard focus from it.
Nothing in the game is changed.
"""
import copy
import ctypes
import ctypes.wintypes
import json
import logging
import math
import logging.handlers
import os
import queue
import re
import subprocess
import sys
import threading
import types
import time
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk

from . import i18n as L
from . import ready as READY
from . import refresh as REFRESH
from . import APP_NAME, REPO, __version__, affinities as AF, crashes as CR, debug, safety as S, theme as T, updater, world
from .bundle import game as G, memory as M, reads as RD, input_ as I
from .buffs import presets as P, status as B, sounds
from .buffs.bar import in_list, on_bar
from .buffs.classes import ClassPicker
from . import dashboard as DB
from .dashboard import Dashboard
from .debug_wizard import DebugWizard
from .feedback import FeedbackWindow, open_link, problem_url
from . import github_mark
from .overlays import look as LOOK, marker as MARK, placing as PL, skill_range as SKR
from . import switches as SW
from . import layouts as LY
from . import portrait as PT
from . import gear as GR
from .buffs.icons import Icons
from .buffs.overlay import SIZES as OVERLAY_SIZES, BuffOverlay
from .buffs.picker import BuffPicker
from .repair import bot as RB, kits as KITS
from .repair.button import RepairButton
from . import cooldowns as CD, enemy_casts as EC, hotkeys as HK, popups, previews as PV, slots as SL
from . import tool_previews as TPV, whatsnew as WN
from . import plugins as PG
from .plugins_page import FirstStart, PluginsPage, PluginTour
from .teleport import places as TP
from .tank import TankSearch
from .picture_button import PictureButton
from .store_button import StoreButton
from .bazaar import DepositoryCheck, PostOnly, PriceCheck
from .hover_prices import HoverPrice, StallPrices
from .wishlist import Wishlist, WishlistCard
from .supplies import SuppliesCard
from . import runs as RU
from .runs import RunsPage
from .fusion import FusionPage, FusionPanel
from .item_lookup import HoverSlots, LookupPage, LookupPanel, start_loading as start_lookup
from . import problems as PROBLEMS
from .problems import Problems
from .equip_page import GearPage
from .mixer.page import MixerPage
from .teleport.page import TeleportPage
from . import zones as ZN
from .guides import data as GD, tracker as GT
from .guides.page import GuidesPage, QuestsPage
from .guides.popup import OPENS
from .ui_fixer_page import UiFixerPage
from . import item_guard as IG
from .item_guard import ItemGuard
from .callouts_page import CalloutsPage
from . import addresses as ADDR, callouts as CO
from . import death_recap as DR, rooms as ROOMS
from . import finds
from .storage import DATA_DIR, asset, atomic_write, move_old_data

ICON = asset("clear-b.ico")       # the window, the taskbar and the tray
from .tray import Tray, show_running_copy
from .winutil import (WINE, bring_to_front, game_window, stay_on_top, in_front, process_path, single_instance,
                      wine_version)


SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
PORTRAIT_WAIT = 300         # seconds Refresh picture waits for Take picture (posing takes a while)
DEMON_WAIT = 120            # seconds Record demon waits for the demon's Information window
LOG_PATH = os.path.join(DATA_DIR, "overlay.log")

# Shared by all characters: facts about the game, and the app itself.
GLOBAL_DEFAULTS = {
    "verbose_log": False,      # "Debug logging": the overlays log what they show and why
    "start_in_tray": False,    # start with the window hidden, only the tray icon showing
    "check_updates": True,     # look for a newer release on GitHub at start
    "skipped_version": "",     # a release the user chose to skip
    "dashboard_theme": "digitalize",   # the Dashboard tab's look (dashboard.THEMES)
    "dashboard_layout": "beside",      # how its banner arranges the picture and the demon (layouts.LAYOUTS)
    "overlays_themed": True,           # the overlays in the game in that look too (overlays/look.py)
    "buff_tooltips": True,             # hovering over a buff on an overlay shows what it does (overlays/tooltip.py)
    "digi_info": True,                 # hovering over a demon in the game's Digitalize window: its family, your level (digitalize.py)
    "whats_new_seen": "",              # the newest version whose "This is new:" tour was seen (whatsnew.py)
    "whats_new_again": "",             # ... and the test build that showed it once more (whatsnew.again)
    "colorblind": False,               # colour-blind mode: safer meaning colours, letter tags on icons (look.py)
    "overlays_on": True,               # every overlay over the game (General tab, and the tray icon's menu)
    "problem_popups": True,            # a feature that stops: why, and how to fix it, in a popup (problems.py)
    "item_guard_popup": True,          # the item-loss guard's red window and alarm (item_guard.py; the stop stays)
    "lookup_panel": True,              # the Item Lookup over the game, by its hotkey (item_lookup.py)
    "lookup_point": True,              # an item's slots by the item hovered over in a stall, the Analyze window
    "lookup_point_own": False,         # ... and in your own bag, boxes and Tank (item_lookup.HoverSlots)
    "refresh_speed": "normal",         # how often the overlays follow the game: slow, normal, fast (refresh.py)
    "sounds_when_hidden": True,        # buff sounds play while all overlays are hidden
    "teleport_double_click": True,     # the teleporter picks a place with a double click (else: click and Warp)
    # the Gear Swapper's double clicks reach the game on this PC: "yes", "no", "" (not seen). (1.15.2
    # kept it as "gear_double_click_ok", from a check that read an old worn-gear list: not taken)
    "gear_double_clicks": "",
    "hotkeys_on": False,               # the app's own hotkeys (Hotkeys tab; hotkeys.py)
    "tank_search": True,                # a search box on the game's Material Tank (Tools, Material Tank Lookup; tank.py)
    "tank_store_button": True,          # a Store in Tank button under the inventory (same card; store_button.py)
    "tank_items_learned": [],           # items the tank takes that tank_items.SHIPPED lacks (seen in a tank)
    "dungeon_guide": True,             # the Dungeon Guide pops up on entering a dungeon (Tools, Dungeon Guide; guides/)
    "guide_open_as": "header",         # ... how, in a dungeon with maps: "header" (folded), "small" or "large"
    "guide_hidden": [],                # dungeons (guides.data.key) whose guide was told not to show again
    "bazaar_price_check": True,        # a price check beside the Bazaar Post (Tools, Bazaar Checker; bazaar.py)
    "depository_price_check": True,    # and beside the Item Depository
    "stall_prices": True,              # the prices of the item hovered over in another player's stall (hover_prices.py)
    "hover_prices": True,              # ... and in your own bag, depository and Material Tank
    "bazaar_tab": "listing",           # the price check's tab last used: "buying" or "listing" (Selling)
    "wishlist": [],                    # Tools, Bazaar Checker, Wishlist: [{"item", "name", "at_most"}] (wishlist.py)
    "wishlist_seen": [],               # ... the listings told about already
    "wishlist_popup": True,            # ... a popup over the game for a new one
    "wishlist_sound": True,            # ... and a sound with it
    "hotkeys": HK.defaults(),          # {action: [modifiers, Windows key code, as shown]}
    "muted": False,                    # all of the app's sounds off (Sounds; the mute hotkey)
    "hotkeys_offered": list(HK.OFFERED_BEFORE),   # the actions whose first key was given (HK.offer_new)
    "callouts_on": True,               # Tools, Callouts: a sound and a banner for dangerous casts (callouts.py)
    "callout_sounds": True,            # ... their sounds (played even while the app's sounds are muted)
    "callouts": CO.default_rules(),    # ... which casts and enemies: [{"on", "when", "what", "label", ...}]
    "callouts_given": list(CO.GIVEN_BEFORE),   # ... the built-in ones given (CO.give_new)
    "callouts_placed": False,   # ... the built-in ones set to Inside Abaddon (once: CO.place_built_in)
    "wine_mode_off": False,            # Wine mode turned off (Overlays, General; only shown through Wine)
    "windows_sounds": False,           # the system's own sounds instead of the app's chimes (Buffs tab, Sounds)
    "windows_sound_low": "SystemAsterisk",      # ... which, for a buff running low (an event name)
    "windows_sound_ended": "SystemExclamation", # ... and for one that has run out
    "color_warn": "",                  # the colour of buffs running low ("": the overlays' own, orange)
    "color_blink": "",                 # ... and of those about to end, blinking ("": red)
    "color_short_warn": "",            # the same two for short buffs and debuffs (Rotation bar tab)
    "color_short_blink": "",
    "color_marker": "",                # the Target Marker's ("": overlays.marker.COLOR)
    "color_weak": "", "color_resist": "",         # Skill Colours' ("": overlays.skill_range.COLOURS)
    "color_null": "", "color_reflect": "",
    "mix_recipe": "Orb of Swiftness",  # Auto mixing (mixer/page.py): the recipe, how many mixes (0: until
    "mix_count": 0,                    # the ingredients run out), and buying the Taurine Drinks for
    "mix_buy_taurine": True,           # Hustle Drink first
    # every client's overlays show while any game client is in front (for two monitors)
    "overlays_all_clients": False,
    "active_characters": [],   # the (at most two) characters with overlays and features (slots.py)
    "active_chosen": False,    # the list was set up (from the two played last, for settings from before)
    "language": "en",                  # the app's texts: English, or a translation (i18n.py; Settings, Language)
    # the Plugins tab (plugins.py): those on, whether the player chose (until then: all of them),
    # the guides seen, and those to show next time the window shows
    **PG.DEFAULTS,
}
# Each character has its own copy of these.
CHARACTER_DEFAULTS = {
    "max_macca": 500_000, "close_after": True,
    # after Repair All: win back lost maximum durability with repair kits
    "kits_after_repair": True, "kits_use_hyper": False, "kits_most": 20,
    "buffs_you": True, "buffs_partner": True, "buff_sound": True,
    "buff_warn_minutes": 5, "buff_critical_seconds": 60,
    "buff_watch_you": [], "buff_watch_partner": [],
    "buff_hidden_you": [], "buff_hidden_partner": [],   # watched, but ticked off in the quick panel
    "buff_position": [],       # [x, y] of the buff overlay in the game window; [] = default
    "sound_low": "", "sound_ended": "",   # a .wav file chosen by the user; "" = the built-in chime
    "classes": [], "classes_demon": [],   # chosen classes (presets.CLASSES keys); those also for the demon
    "classes_asked": False,    # the class picker has been shown once (from before classes were required)
    "level": 0,                # the character's level, as last seen in game (0: not seen yet)
    "bar_enabled": True,       # short buffs go to the rotation bar
    "bar_max_seconds": 60,     # "short": a full duration up to this
    "short_warn_seconds": 10,  # short buffs and debuffs: orange at and below (seconds) ...
    "short_critical_seconds": 3,   # ... red and blinking at and below (seconds)
    "bar_position": [],        # [dx, dy] of the bar from the client's bottom centre; [] = default
    "buff_place": {},          # {"status ID": "bar" | "list" | "both"}: chosen by hand, over the rule
    "buff_watch_party": [], "buff_watch_target": [],   # watched on party members, on the target
    "list_enabled": True,      # the buff list (long buffs)
    "list_switches": True,     # my switch skills that are on, as icons below them (switches.py)
    # Watched buffs that are off: shown "all", "none", or the "chosen" ones (buff_show_off)
    "off_you": "chosen", "off_partner": "chosen", "off_bar": "none", "off_party": "chosen", "off_target": "none",
    "buff_show_off": [],
    "presets_version": 1,      # the class presets last applied (presets.PRESETS_VERSION)
    "defaults_given": False,   # a new character's starting watch lists were filled in (once)
    "target_cleaned": False,   # the target list lost the ailments 1.0 gave every character (once)
    "list_width": 260, "list_icon": 17, "list_text": 9,     # sizes, in pixels and points
    "bar_icon": 34, "bar_text": 10,
    "target_enabled": True, "target_position": [],
    "target_affinities": True,     # what the target reflects or drains, and its weaknesses
    "target_casts": True,          # what it's casting: skill, cast bar, modifier, damage (enemy_casts.py)
    "target_width": 280, "target_icon": 24, "target_text": 9,
    "party_enabled": False, "party_demons": True, "party_position": [],
    "party_debuffs": False,    # every debuff on party members too (on for the support classes)
    "party_beside": True,      # the party frames as strips with the game's own party list (party_list.py)
    "party_focus_hp": False,   # ... and each member's HP in big numbers over the game's own row
    "party_names": False,      # the party frames' buffs with their names
    "target_names": False,     # the target frame's effects with their names, one per line
    "target_debuffs": True,    # the target frame shows debuffs (off: only its other effects)
    "target_style": "slim",    # the target frame's look: "slim", "cast" (on top) or "minimal"
    "target_distance": True,   # your distance to the target, by its HP percent (the focus target's too)
    "target_range": 0,         # ... red past this distance, green within it (0: no range, grey)
    # the focus target (Ctrl+T; overlays/focus.py): in the target frame's style, sizes of its own
    "focus_enabled": True, "focus_position": [], "focus_width": 260, "focus_icon": 20, "focus_text": 9,
    # the marker on the target itself (overlays/marker.py): its look, its size in percent, an arrow at the
    # edge of the game window while the target is out of view
    "marker_enabled": True, "marker_style": "ring", "marker_size": 100, "marker_offscreen": True,
    # ... and rows of skills under it, with what Skill Range and Skill Colours say about them: yours (from
    # the game's skill bar), your demon's, or both; their size in percent
    "marker_skills": True, "marker_skills_of": "both", "marker_skills_size": 100,
    # the skills that are too far from the target (reach.py): marked on the game's skill bar (yours, and your
    # demon's in its first slots) and on the rotation bar's skill row; looking ahead while you run
    "range_hotbar": True, "range_demon": True, "range_bar": True, "range_running": True,
    # the skills in the colour of how the target reacts to them (elements.py), on the same and at the marker
    "colours_hotbar": True, "colours_demon": True, "colours_bar": True, "colours_marker": True,
    "colours_style": "frame",
    "callout_position": [], "callout_text": 16,     # the callouts' banner (overlays/callout_banner.py)
    "cooldown_enabled": True,  # the rotation bar's skill row: the tracked skills' cooldowns (cooldowns.py)
    "repair_button": True,     # the Repair All button in repair windows (Repair tab)
    "buff_sounds": {},         # {"status ID": a .wav, or "" for the chime}: counts down its last 5 seconds
    "cooldown_skills": [],     # ... the skills tracked, by number, in their order
    "party_width": 200, "party_icon": 20, "party_text": 9,
    # the equipment durability overlay, and when a piece warns (gear.warn_at): at a durability
    # left, by its maximum (up to 15, 16 to 25, 26 to 39, 40 and more)
    "gear_enabled": True, "gear_position": [], "gear_width": 300, "gear_text": 9,
    "gear_warn_small": 6, "gear_warn_medium": 8, "gear_warn_upper": 8, "gear_warn_high": 8,
    # the teleporter (teleport/): the favourite places ("Group / Place"; Ctrl+F1 to F12 warp to the first
    # 12), how the destination list opens (an Ariadne's Thread, or the Ariadne skill on a skill-bar
    # key), and this character's own destination list as last seen in the game ([[name, is a group
    # heading], ...])
    "teleport_places": [], "teleport_skill": False, "teleport_key": "",
    "teleport_key_name": "",   # how its key is shown ("=", "Num 1"), for one pressed by its key code
    "teleport_page": 0,        # the skill hotbar page (1-10) the Ariadne skill is on; 0: don't turn it
    "teleport_list": [],
    # the teleport window (teleport/window.py), open with the game's destination list: its look, its
    # place and its size in percent
    "teleport_enabled": True, "teleport_style": "groups", "teleport_window_position": [],
    "teleport_window_size": 100,
    # the clock on the game's compass (overlays/clock.py): its look, and its text size
    "clock_enabled": True, "clock_style": "card", "clock_text": 9,
    "repair_only_low": False,  # Repair All: only the pieces at or below their threshold
    "depository_boxes": [],    # the depository boxes' names, top to bottom (as last seen in the game)
    "depository_seen": [],     # what was last seen in each box (depot_memory; the Gear Swapper)
    "gear_sets": [],           # Gear sets tab: [{"name", "icon", "pieces": [[gear slot, item, instance, tarot, soul]]}]
    "gear_sets_enabled": True, "gear_sets_position": [], "gear_sets_icon": 40,   # the gear sets bar
    "guide_position": [],      # where the Dungeon Guide was dragged to (guides/popup.py)
    "guide_width": 330, "guide_text": 9,     # ... its width and text size (its ⚙); with maps: the large and the
    "guide_large_width": 900, "guide_small_width": 270,    # small one's width
    # the quest tracker over the game (quest_panel.py): on, the quests hidden from it, its place
    "quest_tracker": True, "quests_hidden": [], "quest_position": [],
    "quest_width": 300, "quest_text": 9,
    # Tools, UI Fixer: the Item Depository boxes' names and window colors, top to bottom
    # ([{"name": "", "color": [r, g, b] or None}] x 10; ui_fixer.py)
    "ui_fixer_boxes": [],
    # the death recap (death_recap.py, overlays/recap.py) and the bag space badge (overlays/bag_badge.py)
    "recap_enabled": True, "recap_position": [], "recap_width": 420, "recap_text": 9,
    "bag_enabled": True, "bag_position": [], "bag_text": 10, "bag_warn": 5, "bag_sound": True,
    "bag_size": 0,             # the bag's slots, as last seen in the inventory window (0: not seen yet)
    # the enemies left in the room you are in (rooms.py, overlays/enemies_left.py): how many, a small map of
    # the room, and an arrow to the nearest one, once this many or fewer are left
    "enemies_left_enabled": True, "enemies_left_position": [], "enemies_left_text": 9,
    "room_map_enabled": True, "room_map_position": [], "room_map_width": 250,
    "room_arrow_enabled": True, "room_arrow_from": 3,
    # a party member died (party_down.py; Overlays, Party frames; only while party_enabled)
    "down_pulse": True, "down_banner": True, "down_sound": True, "down_demons": False, "down_dungeon_only": False,
    # supplies running low (supplies.py; Overlays, Bag and supplies): [{"item", "name", "want"}]
    "supplies": [], "supplies_badge": True, "supplies_banner": True, "supplies_sound": True,
    "supplies_position": [], "supplies_text": 9,
    # the run log (runs.py; Tools, Run Log)
    "run_log": True, "run_overlay": True, "run_summary": True, "run_position": [], "run_width": 270, "run_text": 9,
    "run_gap": 120,            # seconds out of the dungeons before a run ends (and its summary shows)
    # the Item Lookup over the game (item_lookup.py): its place, width, text size and results shown
    "lookup_position": [], "lookup_width": 440, "lookup_text": 9, "lookup_rows": 6,
    "tank_store_off": [],      # Store in Tank: the item IDs unticked in its list (store_button.py)
    "last_seen": 0,            # when it was last logged in with a slot (slots.py), Unix seconds
}

# Overlay settings a new character always starts with as they are here (the "new_character"
# template in settings.json predates them).
OVERLAY_KEYS = ("list_enabled", "bar_enabled", "target_enabled", "party_enabled", "party_demons", "party_debuffs",
                "gear_enabled",
                "off_you", "off_partner", "off_bar", "off_party", "off_target")
# What every new character starts with, whatever the older "new_character" template says.
NEW_CHARACTER_KEYS = OVERLAY_KEYS + ("close_after", "kits_after_repair", "last_seen")
# The sizes the quick panels offer; settings.json can't go beyond them.
SIZE_LIMITS = {key: (lo, hi) for sizes in OVERLAY_SIZES.values() for key, _, lo, hi, _ in sizes}
# The durability warnings' highest values (as the Repair tab allows): at most the range's maximum.
GEAR_WARN_LIMITS = {"gear_warn_small": 15, "gear_warn_medium": 200, "gear_warn_upper": 200, "gear_warn_high": 200}
# Before 1.6.6 the warning for a maximum up to 15 was a share of it ("gear_warn_low", 40 %).
OLD_SMALL_WARN = "gear_warn_low"


def focus_cast(ov):
    """The focus target's cast (overlays/focus.py), as the target's: one small read."""
    focus = getattr(ov, "focus", None)
    if focus is None or getattr(focus, "eid", None) is None or focus.unit is None or not focus.enabled():
        return
    had = focus.cast is not None
    focus.update_cast()
    if focus.cast is not None or had:
        focus.show(fresh=False)


def watch_cast(app, client, look_for_target):
    """One client's target frame, for App._cast_tick."""
    ov = client.buffs
    frame = getattr(ov, "target", None)
    if frame is None or not client.name or not app.allowed(client.name):
        return
    if not ov.game_shown() or ov.talking or ov.mixing() or app.overlays_hidden():
        return
    focus_cast(ov)
    if not frame.enabled():
        return
    if look_for_target:
        try:
            eid = client.reads.target()
        except Exception:
            eid = None
        eid = eid if eid is not None and eid >= 0 else None
        if eid != (frame.unit.eid if frame.unit else None):
            frame.read()                  # a new target (or none): at once
            frame.show()
            return
    if frame.unit is None:
        return
    had = frame.cast is not None
    frame.update_cast()
    if frame.cast is not None or had:
        frame.show(fresh=False)


def small_warn_from_share(share):
    """The durability that the old share (%) meant for a maximum of 15 (40 % is 6)."""
    return max(1, min(15, round(15 * share / 100)))
# Settings picked from a list: {key: {value: what the window shows}}.
# Settings picked from a list: {key: {value: what the list says}}
CHOICES = {"target_style": {"slim": "Slim bar", "cast": "Cast on top", "minimal": "Minimal"},
           "marker_style": {"ring": "Ring and arrow", "corners": "Corners", "plate": "Nameplate"},
           "marker_skills_of": {"player": "Player skill effectiveness", "demon": "Demon skill effectiveness",
                                "both": "Both"},
           "colours_style": {"frame": "Frame with word", "sign": "Corner symbol", "icon": "Coloured icon"},
           "clock_style": {"card": "Card under the compass", "strip": "Strip under the compass",
                           "title": "In the compass title bar"},
           "teleport_style": {"groups": "Groups with large pictures", "all": "All destinations at once",
                              "favourites": "Favourites first"},
           "guide_open_as": OPENS}
OFF_MODES = {"all": "Dimmed", "none": "Hide", "chosen": "Reminders"}
GUIDE_URL = f"https://github.com/{REPO}/blob/main/GUIDE.md"
GUARDS_EVERY = 0.5                  # seconds between updates of the greyed-out buttons
KITS_NOTE_SECONDS = 10   # how long the durability line shows how a kits run started there ended
TABLE_RETRY = 30         # seconds between tries to read a client's status table that failed
POLL_MOST_MS = 500       # the slowest the overlays follow the game (on a slow PC, in a crowd)


def next_poll(took):
    """Milliseconds until the next update, given how long this one `took` (seconds): the Refresh
    speed's (refresh.py), but at least twice as long as an update takes, so a slow
    PC spends at most about a third of a CPU core on the overlays; they just follow the game less
    often then."""
    return min(POLL_MOST_MS, max(REFRESH.get("poll_ms"), int(took * 2000)))
CLICK_MS = 30            # how often the mouse buttons are looked at (clicks outside the overlays)
ENEMIES_MS = 200         # how often the enemies around you are looked at: for the callouts (callouts.py),
                         # and for your HP and what lands on you (death_recap.py), in one go (enemies.py)
MARKER_IDLE_MS = 50      # how often the Target Marker looks for a target while there is none
SCAN_MS = 2000           # how often new or closed clients are noticed
VIEW_MS = 500            # how often the window's live parts refresh
ASK_KITS_WITHIN = 600    # seconds: no kits question once the repair window stays open longer
UPDATE_CHECK_DELAY_MS = 5000   # the update check waits until the app is up
UPDATE_CHECK_EVERY_MS = 60 * 60 * 1000   # and then looks again, quietly, every hour
PULSE_MS, PULSE_STEPS = 90, 16           # the Check now button's pulse: a frame, frames per beat
log = logging.getLogger("overlay.app")


# ---------------------------------------------------------------- settings

def _whole(v):
    """Whether `v` is a whole number (or its digits, as a hand-edited file may have it)."""
    return (type(v) is int and v >= 0) or (isinstance(v, str) and v.strip().isdigit() and v.isascii())


def _clean(key, value):
    """`value` for `key` with anything malformed dropped."""
    if key in ("classes", "classes_demon"):
        return list(dict.fromkeys(v for v in value if isinstance(v, str) and v in P.BY_KEY))
    if key.startswith("off_"):
        return value if value in OFF_MODES else "all"
    if key in CHOICES:
        return value if value in CHOICES[key] else next(iter(CHOICES[key]))
    if key == "supplies":
        return [{"item": int(e["item"]), "name": str(e.get("name") or ""), "want": max(0, int(e.get("want") or 0))}
                for e in value if isinstance(e, dict) and _whole(e.get("item")) and _whole(e.get("want") or 0)]
    if key == "wishlist":
        return [{"item": int(e["item"]), "name": str(e.get("name") or ""),
                 "at_most": int(e["at_most"]) if _whole(e.get("at_most")) and int(e["at_most"]) > 0 else None}
                | ({"fresh": True} if e.get("fresh") else {})
                for e in value if isinstance(e, dict) and _whole(e.get("item"))]
    if key == "tank_store_off":
        return list(dict.fromkeys(int(v) for v in value if _whole(v)))
    if key.startswith(("buff_watch_", "buff_hidden_", "buff_show_off")) or key == "cooldown_skills":
        return list(dict.fromkeys(v for v in value if type(v) is int and v > 0))
    if key == "gear_sets":
        from .equip import clean_sets
        return clean_sets(value)
    if key.endswith("_position"):      # (a place worked out against a minimized game window: dropped)
        place = PL.sane(value) if all(type(v) is int for v in value) else None
        return list(place) if place else []
    if key == "quests_hidden":
        return list(dict.fromkeys(v for v in value if type(v) is int and 0 < v < 65536))[:700]
    if key == "guide_hidden":
        return list(dict.fromkeys(v for v in value if isinstance(v, str) and v))[:500]
    if key == "active_characters":
        return list(dict.fromkeys(str(v) for v in value if isinstance(v, str)))[:SL.SLOTS]
    if key == "depository_seen":
        from .depot_memory import clean as clean_seen
        return clean_seen(value)
    if key == "depository_boxes":
        return [v[:40] for v in value if isinstance(v, str)][:10]
    if key == "buff_place":
        return {str(k): v for k, v in value.items()
                if str(k).isdigit() and isinstance(v, str) and v in ("bar", "list", "both")}
    if key in SIZE_LIMITS:
        lo, hi = SIZE_LIMITS[key]
        return max(lo, min(hi, value))
    if key in GEAR_WARN_LIMITS:
        return min(GEAR_WARN_LIMITS[key], value)
    if key == "hotkeys":
        return HK.clean(value)
    if key == "callouts":
        return CO.clean(value)
    if key in ("hotkeys_offered", "callouts_given"):
        return list(dict.fromkeys(v for v in value if isinstance(v, str)))
    if key == "teleport_places":
        return list(dict.fromkeys(v for v in value if isinstance(v, str) and " / " in v))
    if key == "teleport_key":
        return value if S.skill_key_ok(value) else ""
    if key == "teleport_page":
        return value if value <= S.HOTBAR_PAGES else 0
    if key == "teleport_list":
        return [[str(v[0]), bool(v[1])] for v in value if isinstance(v, list) and len(v) == 2
                and isinstance(v[0], str) and isinstance(v[1], bool)]
    if key in ("buff_position", "bar_position", "target_position", "party_position", "gear_position"):
        return [int(v) for v in value] if len(value) == 2 and all(type(v) is int for v in value) else []
    return value


def _checked(saved, defaults):
    """`defaults` with every well-typed value from `saved`."""
    out = copy.deepcopy(defaults)
    if not isinstance(saved, dict):
        return out
    for key, default in defaults.items():
        value = saved.get(key, default)
        if value == default and type(value) is type(default):     # e.g. a level not seen yet (0)
            out[key] = copy.deepcopy(default)
        elif type(value) is type(default) and (type(value) is not int or value > 0):
            out[key] = _clean(key, value)
        else:
            log.warning("settings.json: ignoring %s = %r", key, value)
    return out


def load_settings():
    """{shared settings..., "characters": {name: settings}, "new_character": settings}.

    The first version kept one set of settings for everyone; those become the settings every
    character starts with."""
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            saved = json.load(f)
    except FileNotFoundError:
        saved = {}
    except (OSError, ValueError) as e:
        log.warning("settings.json unreadable (%s); using defaults", e)
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    settings = _checked(saved, GLOBAL_DEFAULTS)
    settings["hotkeys"], settings["hotkeys_offered"] = HK.offer_new(settings["hotkeys"],
                                                                    settings["hotkeys_offered"])
    settings["callouts"], settings["callouts_given"] = CO.give_new(settings["callouts"], settings["callouts_given"])
    if not settings["callouts_placed"]:             # (once: one set to Anywhere after that stays so)
        settings["callouts"], settings["callouts_placed"] = CO.place_built_in(settings["callouts"]), True
    if "characters" not in saved:                   # the old, shared format
        settings["new_character"] = _checked(saved, CHARACTER_DEFAULTS)
        settings["characters"] = {}
        for name, pos in (saved.get("buff_positions") or {}).items():
            character = copy.deepcopy(settings["new_character"])
            character["buff_position"] = _clean("buff_position", pos) if isinstance(pos, list) else []
            settings["characters"][str(name)] = character
    else:
        settings["new_character"] = _checked(saved.get("new_character"), CHARACTER_DEFAULTS)
        characters = saved["characters"] if isinstance(saved["characters"], dict) else {}
        settings["characters"] = {str(n): _checked(c, CHARACTER_DEFAULTS) for n, c in characters.items()}
        olds = [(settings["new_character"], saved.get("new_character"))] + \
            [(settings["characters"][str(n)], c) for n, c in characters.items()]
        for s, c in olds:                              # 1.6.6: the old share, as a durability, once
            if isinstance(c, dict) and "gear_warn_small" not in c and type(c.get(OLD_SMALL_WARN)) is int \
                    and c[OLD_SMALL_WARN] > 0:
                s["gear_warn_small"] = small_warn_from_share(c[OLD_SMALL_WARN])
        for n, c in characters.items():               # new in 1.2: on for the support classes
            if isinstance(c, dict) and "party_debuffs" not in c:
                s = settings["characters"][str(n)]
                s["party_debuffs"] = P.supports(s["classes"])
    for s in settings["characters"].values():        # newer class presets: given once
        if s["classes_asked"] and s["presets_version"] < P.PRESETS_VERSION:
            P.apply_classes(s, s["classes"], s["classes_demon"])
    if not settings["active_chosen"]:                # (settings from before: the two played last)
        chars = settings["characters"]
        settings["active_characters"] = sorted(SL.in_slots(chars), key=lambda n: -int(chars[n].get("last_seen") or 0))
        settings["active_chosen"] = True
    settings["active_characters"] = [n for n in settings["active_characters"] if n in settings["characters"]]
    return settings


def setup_logging(verbose):
    os.makedirs(DATA_DIR, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=2_000_000, backupCount=2,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    handler.addFilter(REPEATS)
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.DEBUG)
    apply_verbose(verbose)


class Repeats(logging.Filter):
    """The log without the same debug line over and over (a read that fails a few times a second
    would push everything else out of it): once in EVERY seconds, with how often it came. Not while a
    debug log is made (`all`): then every line stays."""

    EVERY = 60.0
    MOST = 400                       # lines kept in mind

    def __init__(self):
        super().__init__()
        self.all, self.seen = False, {}      # {(logger, line): [when it was logged, how often left out since]}

    def filter(self, record):
        if self.all or record.levelno > logging.DEBUG:
            return True
        now, key = time.monotonic(), (record.name, record.getMessage())
        last = self.seen.get(key)
        if last is not None and now - last[0] < self.EVERY:
            last[1] += 1
            return False
        if last is not None and last[1]:
            record.msg, record.args = f"{key[1]} ({last[1]} more like this left out)", ()
        if len(self.seen) >= self.MOST:
            self.seen = {k: v for k, v in list(self.seen.items()) if now - v[0] < self.EVERY}
        self.seen[key] = [now, 0]
        return True


REPEATS = Repeats()


def apply_verbose(verbose):
    REPEATS.all = bool(verbose)
    for name in ("game", "game.stream", "input", "memory", "reads", "routines"):
        logging.getLogger(name).setLevel(logging.DEBUG if verbose else logging.INFO)


ZERO_OK = {"target_range", "bag_warn"}     # number settings where 0 means something ("never", "full")


def number(text, current, units=True, zero=False):
    """A positive whole number from what was typed (500,000 / 500k / 1.5m), else `current` (with
    `zero`, 0 too)."""
    text = text.replace(",", "").replace("'", "").replace(" ", "").lower()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
        text = text.replace(".", "")          # 800.000: thousands, as Spanish and Portuguese write them
    try:
        mult = 1_000_000 if units and text.endswith("m") else 1_000 if units and text.endswith("k") else 1
        value = int(float(text.rstrip("mk") if units else text) * mult)
        return value if (0 <= value if zero else 0 < value) and value < 10 ** 12 else current
    except (ValueError, OverflowError):     # not a number, "nan", "inf", ...
        return current


# ---------------------------------------------------------------- one client

class Client:
    """One open IMAGINE client, and its overlays."""

    def __init__(self, app, pid):
        self.app, self.pid = app, pid
        self.mem = M.Memory(pid)              # read-only
        self.process = CR.open_process(pid)   # (only to ask, once it ends, whether it crashed)
        self.game = self.repair = self.buffs = self.tank = self.prices = self.depot = self.store = None
        try:
            self.reads = ADDR.keep(RD.Reads(self.mem), self.mem)
            self.gui = I.Gui(self.mem)
            self.game = S.ReadOnlyGame(G.Game(pid))   # reading only: it can't act
            self.game.__enter__()
            try:
                ADDR.keep(self.game.reads, self.game.m)
            except Exception as e:                    # (it reads as before then, only slower)
                log.debug("pid %s: the game's addresses are looked up each time: %s", pid, e)
            self.hwnd = game_window(pid)
            self.name = None
            self._table = None
            self.devil_index = None       # where each demon type's record is (affinities.Table)
            self._table_retry = 0.0       # when to try reading this client's status table again
            self.table_error = None       # why it couldn't be read (for the debug report)
            self._table_search = False    # looked for it (it wasn't in the usual place)
            self._table_found = None      # (records, count) where the search found it
            self._table_kept = False      # looked in finds.json for where a search found it before
            self.switches = SW.Switches(pid, M.Memory(pid))   # its switch skills that are on (own handle:
                                                              # it is looked for in the background)
            self._demons = None
            # (a plugin that's off: its parts aren't made, plugins.py; the price check's search for your
            # depository stays, for the Gear Swapper and Item Lookup)
            on = lambda part: PG.part_on(app, part)
            self.repair = RepairButton(app, self)
            self.buffs = BuffOverlay(app, self)
            self.tank = TankSearch(app, self) if on("tank") else None
            self.prices = PriceCheck(app, self) if on("prices") else PostOnly(self)
            self.depot = DepositoryCheck(app, self, self.prices.post) if on("depot") else None
            self.store = StoreButton(app, self) if on("store") else None
            # on another player's bazaar stall, and by an item hovered over in your bag, a box, the tank (hover_prices.py)
            self.stall_prices = StallPrices(app, self) if on("stall_prices") else None
            self.hover_price = HoverPrice(app, self) if on("hover_price") else None
            self.picture = PictureButton(app, self)       # Take picture, under the Information window
            # the Fusion Helper and the Item Lookup over the game (their hotkeys), an item's slots by the
            # item hovered over (fusion.py, item_lookup.py)
            self.fusion = FusionPanel(app, self) if on("fusion") else None
            self.lookup = LookupPanel(app, self) if on("lookup") else None
            self.hover_slots = HoverSlots(app, self) if on("hover_slots") else None
            self.refresh()
        except Exception:
            self.close()   # a client still starting up is retried; don't leak its handles each time
            raise

    def label(self):
        return self.name or f"pid {self.pid}"

    def refresh(self):
        """Its window and character, which can change (a re-login, a recreated window)."""
        if not self.hwnd or not ctypes.windll.user32.IsWindow(self.hwnd):
            self.hwnd = game_window(self.pid)
        try:
            self.name = self.reads.character_name()   # None until a character is logged in
        except Exception:
            pass

    def partner(self):
        """(name, level) of the summoned partner, or None."""
        try:
            if not self.game.partner:
                return None
            data = self.game.partner_data()
            demon = self.game.demons().get(str(data["type"]), {})
            return demon.get("name", f"Demon {data['type']}"), data.get("level")
        except Exception:
            return None

    def demon_name(self, demon_type):
        """The name of demon type `demon_type` (the game's demon list, read once)."""
        if self._demons is None:
            self._demons = self.game.demons()
        return self._demons.get(str(demon_type), {}).get("name", f"Demon {demon_type}")

    def status_table(self):
        """The game's status names and descriptions. When this client's own table can't be read,
        the copy saved from another client (or an earlier run) stands in, and this client's is
        tried again every TABLE_RETRY seconds."""
        if self._table is not None:
            return self._table
        now = time.monotonic()
        if now >= self._table_retry:
            try:
                if self._table_found is None and not getattr(self, "_table_kept", False):
                    self._table_kept = True          # (where a search found it, if this game runs since then)
                    kept = finds.get(self.pid, "status table")
                    if isinstance(kept, list) and len(kept) == 2 and all(isinstance(n, int) for n in kept):
                        self._table_found = tuple(kept)
                try:
                    self._table = B.read_status_table(self.mem, self._table_found)
                except Exception:
                    if not self._table_search:
                        self._table_found = None     # (kept, but not there: its usual place, else a search)
                    raise
                self.app.remember_table(self._table)
                if self.table_error:
                    log.info("%s: status table read now", self.label())
                self.table_error = None
                return self._table
            except Exception as e:
                self._table_retry = now + TABLE_RETRY
                if not self._table_search:       # not where it usually is: look for it, once
                    self._table_search = True
                    threading.Thread(target=self._find_table, daemon=True, name="status table search").start()
                if self.table_error is None:
                    log.warning("%s: can't read the status table (%s); using the saved copy (%s statuses)",
                                self.label(), e, len(self.app.table))
                self.table_error = str(e)
        if self.app.table:
            return self.app.table
        raise RuntimeError(f"Status table unavailable: {self.table_error}")

    def _find_table(self):
        """In the background: look through the client's memory for its status table."""
        started = time.monotonic()
        try:
            found = B.find_status_table(self.pid, M.Memory(self.pid))
        except Exception as e:
            found = None
            log.debug("%s: status table search failed: %s", self.label(), e)
        log.info("%s: status table %s (%.0f s)", self.label(),
                 f"found: {found[1]} statuses" if found else "not found", time.monotonic() - started)
        if found:
            finds.put(self.pid, "status table", list(found))       # (the app started again: no search then)
            self._table_found, self._table_retry = found, 0.0      # read it at the next look

    def alive(self):
        try:
            return self.mem.alive()
        except Exception:
            return False

    def close(self):
        for part in (self.repair, self.buffs, self.tank, self.prices, self.depot, getattr(self, "store", None),
                     getattr(self, "picture", None), getattr(self, "stall_prices", None),
                     getattr(self, "hover_price", None), getattr(self, "fusion", None),
                     getattr(self, "lookup", None), getattr(self, "hover_slots", None)):
            if part is not None:
                part.close()
        teleports = getattr(self.app, "teleports", None)
        if teleports is not None:
            teleports.drop(self.pid)          # the teleporter's kept connection to this client
        tracker = getattr(self.app, "guide_tracker", None)
        if tracker is not None:
            tracker.forget(self.pid)          # (its dungeon runs: the other client's now)
        pointed = getattr(self, "shared_pointed", None)       # (its own Memory for the bag's records)
        own = getattr(pointed, "own", None)
        if own:
            try:
                own[0].close()
            except Exception:
                pass
        game = self.game
        switches = getattr(self, "switches", None)
        process, self.process = getattr(self, "process", None), None
        for close in ((lambda: game.__exit__(None, None, None)) if game else None, self.mem.close,
                      switches.m.close if switches else None, lambda: CR.close_process(process)):
            try:
                if close:
                    close()
            except Exception:
                pass


# ---------------------------------------------------------------- the app

SIDEBAR_TRANSLATED = 200    # the sidebar's width in a translation (English: as wide as its texts)


HOTKEY_LISTEN_MS = 15000        # Set waits this long for a combination, then gives up
HOTKEY_NAME_WRAP = (240, 180)    # a hotkey's name wraps at (English, translated: wider buttons) pixels
ASK_FIRST_MS = 1500
EXIT_WAIT = 5.0                 # seconds the app waits at exit for a running tool to stop          # how often the tour and guides look again while a first question is open


class App:
    def __init__(self, show=False):
        setup_logging(False)                     # first, so settings warnings are logged
        CR.start(DATA_DIR, wine_version())       # crash.log, and how the run before ended (crashes.py)
        fresh = not os.path.exists(SETTINGS_PATH)
        self.settings = load_settings()
        L.use(self.settings.get(L.SETTING, L.DEFAULT))    # (before any window: its texts are translated as shown)
        if fresh:                                 # a new install: no "This is new:" tour (all of it is new)
            self.settings[WN.SEEN] = WN.latest()
        self.tour = None
        self.wine = wine_version()                # (None on Windows; first: the window's cards ask)
        WINE["mode"] = bool(self.wine) and not self.settings.get("wine_mode_off", False)
        if self.wine:
            log.info("running through Wine %s; Wine mode %s", self.wine, "on" if WINE["mode"] else "off")
        self.save_settings()                     # with anything load_settings() brought up to date
        self.settings["verbose_log"] = False      # on only while a debug log is made (debug_wizard.py)
        apply_verbose(False)
        self.apply_overlay_look()                 # before any overlay is drawn
        REFRESH.apply(self.settings.get("refresh_speed"))      # (Overlays, General: Refresh speed)
        I.dpi_aware()   # screen pixels, the same as the game's client coordinates
        self.durations = B.Durations()
        self.affinities = AF.Table()             # enemies' affinities, from the game's demon data
        self.casts = types.SimpleNamespace(book=EC.SkillBook(), learned=EC.Learned())   # enemy casts
        self.callouts = CO.Callouts()            # Tools, Callouts: the enemies' casts and arrivals watched
        self.cooldowns = CD.Learned()            # skills' full cooldowns (the rotation bar's skill row)
        updater.clean_old_downloads()            # what earlier updates left in the temp folder
        self.portraits = PT.Watcher(self._portrait_saved)       # pictures for the dashboard
        self.demons = PT.DemonRecorder(self._demon_saved)       # ... and the demon's recording
        self.item_names = GR.Names()             # gear names, for the durability overlay
        self.zone_names = ZN.Names()             # rooms' names, for the Dungeon Guide (zones.py)
        self.dungeon_rooms = ZN.Rooms()          # ... and their dungeons' difficulty, as the game said it
        self.guide_tracker = GT.Tracker()        # when the Dungeon Guide shows (guides/tracker.py)
        self.show_now = show                      # restarted (plugins, language): the window shows, on that tab
        self.portrait_at = 0.0
        self.portrait_asked = None               # the character whose Refresh picture is waiting
        self.portrait_asked_at = 0.0
        self.portrait_missed = None              # ... whose wait ran out without a picture
        self.demon_asked = None                  # the character whose Record demon is waiting
        self.demon_asked_at = 0.0
        self.demon_missed = None                 # ... whose wait ran out without a recording
        self.table = B.load_table_cache()       # for the buff picker before a client is read
        self.clients = {}            # pid -> Client
        self.busy = None             # the Client whose Repair All is running
        self.storing = None          # the Client whose Store in Tank is running (store_button.py)
        self.events = queue.Queue()  # from the repair thread
        self.update_events = queue.Queue()   # from the update check and download threads
        self.dialog = None                   # the update dialog that is downloading, if any
        self.class_picker = None             # the open class picker, if any
        self.slots_window = None             # the open character slots window, if any
        self.slots_asked = set()             # characters told this run that they have no slot
        self.mouse_down = False      # a mouse button was down at the last look
        self.picker = None           # the open buff picker, if any
        self.arranger = None         # the open Arrange overlays window, if any (arrange.py)
        self.closing = False         # set by quit(): the update loops stop rescheduling
        self.current = None          # the character whose settings the window shows
        self.tab = "home"

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        width = min(1180, self.root.winfo_screenwidth() - 80)
        height = min(840, self.root.winfo_screenheight() - 100)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(900, 640)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        try:        # the logo on the window, its taskbar button and every other window (the .ico
            self.root.iconbitmap(default=ICON)      # has its own small sizes; a big photo looks broken)
        except tk.TclError as e:
            log.warning("no window icon: %s", e)
        T.setup(self.root)
        if not self.settings.get(PG.CHOSEN):     # once: which plugins (plugins_page.FirstStart)
            self._choose_plugins(returning=not fresh)
        if PG.on(self, "guide"):
            self.reload_guides()
        else:
            self.guide_files, self.guides = {}, {}
        self.icons = Icons(self.root)   # loaded from the game folder once a client is found
        self.wishlist = Wishlist(self)  # items looked for on the bazaars (wishlist.py; its card is built next)
        self.runs = RU.Log()            # the runs kept (Tools, Run Log; runs.py)
        self._build()
        T.dark_title_bar(self.root)
        self.hotkeys = HK.Hotkeys()
        self.hotkey_listening = None             # (action, binding) while Set waits for a combination
        self.hotkeys_live = None                  # whether they're registered now (a game window in front)
        self.hotkeys_refused = []                 # the combinations Windows refused, the last time
        sounds.MUTED["on"] = bool(self.settings.get("muted", False))
        self.item_guard = ItemGuard(self)        # the game asking to throw an item away stops everything (item_guard.py)
        self.problems = Problems(self)       # a stopped feature: what went wrong, how to fix it
        self.tray = None
        try:
            self.tray = Tray(APP_NAME)
            self.tray.overlays_on = bool(self.settings.get("overlays_on", True))
            # Minimizing sends the window to the tray (the icon there brings it back) - only while
            # the icon is there: without it (no system tray) it stays on the taskbar
            self.root.bind("<Unmap>", lambda e: e.widget is self.root and self.root.state() == "iconic"
                           and self.tray is not None and self.tray.shown
                           and self.root.after(0, self.root.withdraw))
        except Exception:
            log.exception("no tray icon; minimizing goes to the taskbar")
        # pythonw has no console: errors in window callbacks go to the log, not nowhere
        self.root.report_callback_exception = lambda *exc: log.error("window callback failed",
                                                                      exc_info=exc)

    # ------------------------------------------------------------ settings

    def char_settings(self, name):
        """The settings of character `name`, created from the starting settings the first time,
        while a place is free (slots.py: four), active if one of the two active slots is free.
        Without a place: the defaults, not kept."""
        if not name:
            return copy.deepcopy(CHARACTER_DEFAULTS)
        characters = self.settings["characters"]
        if name not in characters:
            if len(characters) >= SL.MOST:
                return copy.deepcopy(CHARACTER_DEFAULTS)
            characters[name] = copy.deepcopy(self.settings["new_character"])
            characters[name].update({k: copy.deepcopy(CHARACTER_DEFAULTS[k]) for k in NEW_CHARACTER_KEYS})
            active = self.active_list()
            if len(active) < SL.SLOTS:
                active.append(name)
            self.save_settings()
        return characters[name]

    def active_list(self):
        """The settings' list of the active characters (changed in place by slots.make_active, lock)."""
        if "active_characters" not in self.settings or not isinstance(self.settings["active_characters"], list):
            self.settings["active_characters"] = sorted(SL.in_slots(self.settings["characters"]))
        return self.settings["active_characters"]

    def is_locked(self, name):
        """Whether registered character `name` is locked (not one of the two active ones)."""
        return bool(name) and name in self.settings["characters"] and not self.allowed(name)

    def set_active(self, name, instead=None):
        """Make `name` active (in place of `instead` when both slots are taken): its overlays and
        features start, `instead`'s stop at once (logged in or not)."""
        if SL.make_active(self.active_list(), name, instead):
            log.info("a character made active%s", " in place of another" if instead else "")
            self.save_settings()
        self._refresh_view()
        self._layout()

    def lock_character(self, name):
        """Lock `name`: no overlays or features (they stop at once if it's logged in), its settings
        can't be changed, until it is made active again."""
        if SL.lock(self.active_list(), name):
            log.info("a character locked")
            self.save_settings()
        self._refresh_view()
        self._layout()

    def live_names(self):
        return {c.name for c in self.clients.values() if c.name}

    def allowed(self, name):
        """Whether `name` has a character slot (or can take a free one): overlays and features."""
        return SL.allowed(self.settings["characters"], name, self.live_names(), self.active_list())

    def save_settings(self):
        try:
            atomic_write(SETTINGS_PATH, json.dumps(self.settings, indent=2, ensure_ascii=False))
        except OSError as e:
            log.error("can't save settings: %s", e)

    # ------------------------------------------------------------ the window

    def _build(self):
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)

        translated = L.current() != L.DEFAULT
        side = tk.Frame(self.root, bg=T.SIDEBAR, width=SIDEBAR_TRANSLATED)
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        if translated:
            # (as wide as in English: its longer texts wrap instead of pushing the pages off the window)
            side.pack_propagate(False)
            ttk.Style(self.root).configure("Side.Discord.TButton", wraplength=SIDEBAR_TRANSLATED - 40)
            ttk.Style(self.root).configure("Side.Small.TButton", wraplength=SIDEBAR_TRANSLATED - 40)
        brand = tk.Frame(side, bg=T.SIDEBAR)
        brand.pack(fill="x", padx=14, pady=(14, 18))
        T.label(brand, "◆", bg=T.SIDEBAR, fg=T.ACCENT_HI, font=("Segoe UI", 15)).pack(side="left")
        T.label(brand, APP_NAME, bg=T.SIDEBAR, font=T.FONT_HEAD).pack(side="left", padx=8)
        T.label(side, "CHARACTERS", bg=T.SIDEBAR, fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", padx=16)
        self.char_list = tk.Frame(side, bg=T.SIDEBAR)
        self.char_list.pack(fill="x", pady=(6, 0))
        self.char_rows = {}
        bottom = tk.Frame(side, bg=T.SIDEBAR)
        bottom.pack(side="bottom", fill="x", padx=14, pady=12)
        ttk.Button(bottom, text="Found a bug?\nHave a suggestion?",
                   style="Side.Discord.TButton" if translated else "Discord.TButton",
                   command=self._show_feedback_section).pack(fill="x", pady=(0, 8))
        ttk.Button(bottom, text="Guide to all settings", style="Side.Small.TButton" if translated else "Small.TButton",
                   command=self._open_guide).pack(fill="x", pady=(0, 8))
        version = tk.Frame(bottom, bg=T.SIDEBAR)
        version.pack(fill="x", pady=(0, 8))
        T.label(version, f"Version {__version__}", bg=T.SIDEBAR, fg=T.MUTED, font=T.FONT_SMALL).pack(
            side="top" if translated else "left", anchor="w")
        self.check_button = ttk.Button(version, text="Check for Updates", style="Small.TButton",
                                       command=lambda: self.check_updates(manual=True))
        if translated:
            self.check_button.pack(side="top", fill="x", pady=(4, 0))    # (its longer text: a row of its own)
        else:
            self.check_button.pack(side="right")
        self.pulse_at = None             # while a newer version is out: the pulse's frame

        main = tk.Frame(self.root, bg=T.BG, padx=22, pady=18)
        main.grid(row=0, column=1, sticky="nsew")
        self._build_header(main)
        tabs = tk.Frame(main, bg=T.BG)
        tabs.pack(fill="x", pady=(14, 10))
        self.tab_buttons = {}
        for key, text in self.TOP_TABS:
            if key == "tools" and not any(PG.tool_on(self, k) for k in self.TOOLS):
                continue                          # (no plugin with a tool on: no Tools tab)
            b = tk.Label(tabs, text=text, bg=T.BG, fg=T.MUTED, font=T.FONT_BOLD, padx=14, pady=5, cursor="hand2")
            b.pack(side="left", padx=(0, 6))
            b.bind("<Button-1>", lambda e, k=key: self._show_tab(k))
            self.tab_buttons[key] = b
        # the Tools tab: a row of its own tools, each one's page under it
        self.tools_bar = tk.Frame(main, bg=T.BG)
        self.tool_buttons = {}
        for key, text in self.TOOL_TABS:
            if not PG.tool_on(self, key):
                continue                          # (its plugin is off: plugins.py)
            b = tk.Label(self.tools_bar, text=text, bg=T.BG, fg=T.MUTED, font=T.FONT_BOLD, padx=12, pady=4,
                         cursor="hand2")
            b.bind("<Button-1>", lambda e, k=key: self._show_tab(k))
            self.tool_buttons[key] = b
        self.tools_bar.bind("<Configure>", lambda e: self._flow(self.tools_bar, self.tool_buttons, e.width))
        self._flow(self.tools_bar, self.tool_buttons, 10_000)
        # (the tool the Tools tab opens on: the last one shown)
        self.tool = next((k for k in self.TOOLS if PG.tool_on(self, k)), None)
        self.ov_vars = {}                 # settings shown on the Overlays tab
        self.enable_groups = {}           # {"Enable ..." settings key: the widgets it greys out}
        self.dashboard = Dashboard(self, main)
        # (the Repair tab's settings are always made: the overlays' durability, the header use them)
        self.pages = {"home": self.dashboard.frame, "overlays": self._build_overlays_page(main),
                      "repair": self._build_repair_page(main), "settings": self._build_settings_page(main)}
        # The tools' pages: only those of plugins that are on (plugins.py); the others stay None
        self.mixer = self.teleports = self.gear = self.guides_page = self.quests_page = None
        self.ui_fixer = self.callouts_page = self.runs_page = self.fusion_page = self.lookup_page = None
        for tool, attr, make in (("mixing", "mixer", MixerPage), ("teleport", "teleports", TeleportPage),
                                 ("gear", "gear", GearPage), ("guides", "guides_page", GuidesPage),
                                 ("quests", "quests_page", QuestsPage),            # Tools, Quest Tracker
                                 ("fixer", "ui_fixer", UiFixerPage), ("callouts", "callouts_page", CalloutsPage),
                                 ("runs", "runs_page", RunsPage),                  # Tools, Run Log (runs.py)
                                 ("fusion", "fusion_page", FusionPage),            # Tools, Fusion (fusion.py)
                                 ("lookup", "lookup_page", LookupPage)):           # Tools, Item Lookup
            if PG.tool_on(self, tool):
                setattr(self, attr, make(self, main))
                self.pages[tool] = getattr(self, attr).frame
        self.pages.update(self.own_pages)                  # (Hotkeys, Material Tank, Price checker)
        self.plugins_page = PluginsPage(self, main)        # the Plugins tab (plugins_page.py)
        self.pages["plugins"] = self.plugins_page.frame
        self.empty = T.label(main, "Launch the game and log in. Your characters will appear on the left.",
                             bg=T.BG, fg=T.MUTED)
        self._show_tab("home")

    def _build_header(self, parent):
        head = T.card(parent, fill="x")
        inner = tk.Frame(head, bg=T.CARD, padx=16, pady=12)
        inner.pack(fill="x")
        left = tk.Frame(inner, bg=T.CARD)
        left.pack(side="left", fill="x", expand=True)
        self.h_name = T.label(left, "", font=T.FONT_TITLE)
        self.h_name.pack(anchor="w")
        status = tk.Frame(left, bg=T.CARD)
        status.pack(anchor="w", pady=(2, 0))
        self.h_dot = T.label(status, "●", font=("Segoe UI", 8))
        self.h_dot.pack(side="left")
        self.h_status = T.label(status, "", fg=T.MUTED)
        self.h_status.pack(side="left", padx=(4, 0))
        right = tk.Frame(inner, bg=T.CARD)
        right.pack(side="right")
        self.h_partner = T.label(right, "", fg=T.TEXT, font=T.FONT_BOLD)
        self.h_partner.pack(side="left")
        self.h_pill = T.pill(right, "Summoned", color=T.PINK)
        self.h_pill.pack(side="left", padx=(8, 0))

    def _section(self, parent, title, subtitle=None):
        c = T.card(parent, fill="x", pady=(0, 10))
        body = tk.Frame(c, bg=T.CARD, padx=16, pady=12)
        body.pack(fill="x")
        T.label(body, title, font=T.FONT_HEAD).grid(row=0, column=0, columnspan=4, sticky="w")
        if subtitle:
            T.paragraph(body, subtitle).grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, 6))
        return body

    def _entry(self, parent, var, width, row, column):
        e = ttk.Entry(parent, textvariable=var, width=width, justify="right")
        e.grid(row=row, column=column, sticky="e", pady=3)
        e.bind("<FocusOut>", lambda _: self._save_form())
        e.bind("<Return>", lambda _: self._save_form())
        return e

    def _build_buffs_page(self, content):
        """The Overlays tab's Buffs tab: the watched buffs, sounds, and what "inactive" means.
        Its left column, for more cards."""
        cols = tk.Frame(content, bg=T.BG)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=1, uniform="c")
        cols.columnconfigure(1, weight=1, uniform="c")
        left = tk.Frame(cols, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right = tk.Frame(cols, bg=T.BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        self.v_sound = tk.BooleanVar()
        body = self._section(left, "Sounds")
        self.v_muted = tk.BooleanVar(value=self.settings.get("muted", False))
        ttk.Checkbutton(body, text="Mute all of the app's sounds (for all characters)", style="Card.TCheckbutton",
                        variable=self.v_muted, command=lambda: self._set_muted(self.v_muted.get())).grid(
            row=8, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.v_windows_sounds = tk.BooleanVar(value=self.settings.get("windows_sounds", False))
        sounds.WINDOWS["on"] = bool(self.settings.get("windows_sounds", False))
        ttk.Checkbutton(body, text="Use system sounds instead of the app's chimes",
                        style="Card.TCheckbutton", variable=self.v_windows_sounds,
                        command=lambda: self._toggle_app_option("windows_sounds", self.v_windows_sounds)).grid(
            row=9, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.win_sound_rows = tk.Frame(body, bg=T.CARD)
        self.win_sound_rows.grid(row=10, column=0, columnspan=4, sticky="ew", pady=(4, 0))
        listed = sounds.windows_sounds()
        names = {event: name for name, event in listed}
        self.v_win_sounds = {}
        for i, (kind, title) in enumerate((("low", "Running low"), ("ended", "Ended"))):
            T.label(self.win_sound_rows, title).grid(row=i, column=0, sticky="w", pady=2)
            event = self.settings.get(f"windows_sound_{kind}") or sounds.WINDOWS[kind]
            sounds.WINDOWS[kind] = event
            var = tk.StringVar(value=names.get(event, event))
            box = ttk.Combobox(self.win_sound_rows, textvariable=var, state="readonly", width=18,
                               values=[name for name, _ in listed])
            box.grid(row=i, column=1, sticky="ew", padx=(10, 0), pady=2)
            self.win_sound_rows.columnconfigure(1, weight=1)
            box.bind("<<ComboboxSelected>>", lambda e, k=kind: self._pick_windows_sound(k))
            ttk.Button(self.win_sound_rows, text="▶", style="Small.TButton",
                       command=lambda k=kind: sounds.play_windows(sounds.WINDOWS[k])).grid(
                row=i, column=2, sticky="w", padx=(6, 0))
            self.v_win_sounds[kind] = var
        T.paragraph(body, ("Your selected sound file takes priority over the app’s chimes. Applies to all "
                           "characters.") +
                    ("" if sounds.system_sounds_available() else
                     " No system sounds are available on this machine (Linux/Wine), so the app’s chimes will be "
                     "used instead."),
                    fg=T.FAINT, font=T.FONT_SMALL).grid(row=11, column=0, columnspan=4, sticky="ew", pady=(2, 0))
        T.set_enabled([self.win_sound_rows], bool(self.settings.get("windows_sounds", False)))
        ttk.Checkbutton(body, text="Play sounds for tracked buffs", style="Card.TCheckbutton",
                        variable=self.v_sound, command=self._save_form).grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(4, 2))
        self.sound_when = T.paragraph(body)
        self.sound_when.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(0, 4))
        self.sound_names = {}
        for row, kind, title in ((3, "low", "Running low"), (4, "ended", "Ended")):
            names = tk.Frame(body, bg=T.CARD)
            names.grid(row=row, column=0, sticky="w", pady=3)
            T.label(names, title, font=T.FONT_BOLD).pack(anchor="w")
            self.sound_names[kind] = T.label(names, "", fg=T.MUTED, font=T.FONT_SMALL, anchor="w")
            self.sound_names[kind].pack(anchor="w")
            buttons = tk.Frame(body, bg=T.CARD)
            buttons.grid(row=row, column=1, sticky="e")
            for text, command in (("▶", lambda k=kind: self._play(k)), ("Choose...", lambda k=kind: self._choose_sound(k)),
                                  ("Default", lambda k=kind: self._default_sound(k))):
                ttk.Button(buttons, text=text, style="Small.TButton", command=command).pack(side="left", padx=(4, 0))
        body.columnconfigure(0, weight=1)

        c = T.card(right, fill="both", expand=True)
        body = tk.Frame(c, bg=T.CARD, padx=16, pady=12)
        body.pack(fill="both", expand=True)
        top = tk.Frame(body, bg=T.CARD)
        top.pack(fill="x")
        T.label(top, "Tracked buffs", font=T.FONT_HEAD).pack(side="left")
        ttk.Button(top, text="Choose Buffs", style="Accent.TButton", command=self._open_picker).pack(side="right")
        T.paragraph(body, "About buff timers: the game reports how much time is left, but not a buff’s full "
                          "duration. CLEAR-B learns the duration the first time a buff is applied or refreshed "
                          "while the app is running, then remembers it for all characters. Until a duration has "
                          "been recorded, the bar displays “No timer yet.”", fg=T.FAINT, font=T.FONT_SMALL).pack(
            side="bottom", fill="x", pady=(10, 0))
        self.watch_box = tk.Frame(body, bg=T.CARD)
        self.watch_key = None            # what the watched-buffs list was built from
        self.watch_box.pack(fill="both", expand=True, pady=(10, 0))
        return left

    def _build_repair_page(self, parent):
        page, content = T.scrolled(parent)
        body = self._section(content, "Repair All",
                             "Adds a Repair All button beside Repair in every repair window. Repairs each listed "
                             "item in sequence and verifies every payment.")
        self.v_max, self.v_close = tk.StringVar(), tk.BooleanVar()
        self.v_repair_on = tk.BooleanVar()
        ttk.Checkbutton(body, text="Enable the Repair All button", style="Card.TCheckbutton",
                        variable=self.v_repair_on, command=self._save_form).grid(row=2, column=0, columnspan=2,
                                                                                 sticky="w", pady=3)
        T.label(body, "Spending limit per run").grid(row=3, column=0, sticky="w", pady=(6, 3))
        spent = tk.Frame(body, bg=T.CARD)
        spent.grid(row=3, column=1, sticky="e", pady=(6, 3))
        e = ttk.Entry(spent, textvariable=self.v_max, width=14, justify="right")
        e.pack(side="left")
        e.bind("<FocusOut>", lambda _: self._save_form())
        e.bind("<Return>", lambda _: self._save_form())
        T.label(spent, "Macca", fg=T.MUTED).pack(side="left", padx=(6, 0))
        ttk.Checkbutton(body, text="Close the repair window when finished", style="Card.TCheckbutton",
                        variable=self.v_close, command=self._save_form).grid(row=4, column=0, columnspan=2,
                                                                             sticky="w", pady=3)
        self.v_only_low = tk.BooleanVar()
        ttk.Checkbutton(body, text=("Repair only items that have reached their durability warning threshold (see "
                                    "Equipment Durability)."),
                        style="Card.TCheckbutton", variable=self.v_only_low, command=self._save_form).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=3)
        body.columnconfigure(0, weight=1)
        self.enable_groups["repair_button"] = self._below(body, 2)
        body = self._section(content, "Equipment Durability",
                             "The Equipment Durability overlay lists every item with a durability value. An item "
                             "flashes red when its durability reaches or falls below its warning threshold, "
                             "which is based on its maximum durability. Select Restore durability with Repair "
                             "kits in the list to use your kits immediately.")
        self.v_gear_on = tk.BooleanVar()

        ttk.Checkbutton(body, text="Enable the Equipment Durability overlay", style="Card.TCheckbutton",
                        variable=self.v_gear_on, command=self._save_form).grid(row=2, column=0, columnspan=2,
                                                                               sticky="w", pady=(6, 0))
        T.label(body, "Durability warnings", font=T.FONT_BOLD).grid(row=3, column=0, columnspan=2, sticky="w",
                                                                    pady=(6, 2))
        self.v_gear = {}
        for row, (key, text) in enumerate((("gear_warn_small", "for a maximum durability of 1–15"),
                                           ("gear_warn_medium", "for a maximum durability of 16–25"),
                                           ("gear_warn_upper", "for a maximum durability of 26–40"),
                                           ("gear_warn_high", "for a maximum durability of 41 or more")), start=4):
            self.v_gear[key] = tk.StringVar()
            line = tk.Frame(body, bg=T.CARD)
            line.grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
            e = ttk.Entry(line, textvariable=self.v_gear[key], width=5, justify="right")
            e.pack(side="left")
            e.bind("<FocusOut>", lambda _: self._save_form())
            e.bind("<Return>", lambda _: self._save_form())
            T.label(line, text, fg=T.MUTED).pack(side="left", padx=(8, 0))
        body.columnconfigure(0, weight=1)
        self.enable_groups["gear_enabled"] = self._below(body, 2)
        body = self._section(content, "Repair Kits",
                             "A repair can fail on individual durability points. Each failed point permanently "
                             "reduces the item’s maximum durability; Repair Kits restore that lost durability. "
                             "The kit list includes only items that have lost maximum durability. If the list is "
                             "empty, there is nothing to restore and no kit will be used.")
        self.v_kits, self.v_hyper, self.v_kits_most = tk.BooleanVar(), tk.BooleanVar(), tk.StringVar()
        ttk.Checkbutton(body, text="Ask to use Repair Kits after Repair All", style="Card.TCheckbutton",
                        variable=self.v_kits, command=self._save_form).grid(row=2, column=0, columnspan=2,
                                                                            sticky="w", pady=3)
        ttk.Checkbutton(body, text="Use Hyper Repair Tools when all other kits have run out",
                        style="Card.TCheckbutton", variable=self.v_hyper, command=self._save_form).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=3)
        T.label(body, "Maximum Repair Kits per run").grid(row=4, column=0, sticky="w", pady=3)
        self._entry(body, self.v_kits_most, 6, 4, 1)
        T.paragraph(body, "After Repair All finishes and the repair window closes, CLEAR-B asks whether you want "
                          "to use your Repair Kits, if you have any. Select OK to open your inventory and start "
                          "using them (kits can only be used from the inventory). Repair Kits are used first, "
                          "followed by Repair Tools (Non-Trade first), then Hyper Repair Tools. Kits are applied "
                          "to the first item in the list until the list is empty, you run out of kits, or the "
                          "per-run limit is reached.", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=5, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        body.columnconfigure(0, weight=1)
        body = self._section(content, "Last Repair All")
        self.r_last = T.label(body, "", fg=T.MUTED)
        self.r_last.grid(row=1, column=0, sticky="w")
        return page

    def _build_settings_page(self, parent):
        """The app's own settings (not a character's): start, updates, the dashboard's look, and
        help with problems."""
        page, content = T.scrolled(parent)
        body = self._section(content, "Language", "Sets the language of the app’s windows and overlays. Item, "
                                                  "demon, skill, and location names stay as they appear in the "
                                                  "game. Text that has not been translated yet is shown in "
                                                  "English.")
        row = tk.Frame(body, bg=T.CARD)
        row.grid(row=2, column=0, sticky="w", pady=3)
        T.label(row, "Language").pack(side="left")
        self.v_language = tk.StringVar(value=L.NAMES[L.normal(self.settings.get(L.SETTING, L.DEFAULT))])
        self.language_box = ttk.Combobox(row, textvariable=self.v_language, state="readonly", width=18,
                                         values=[name for _, name in L.LANGS])
        self.language_box.pack(side="left", padx=(12, 0))
        self.language_box.bind("<<ComboboxSelected>>", lambda e: self._pick_language())
        self.language_note = T.label(body, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.language_note.grid(row=3, column=0, sticky="w", pady=(2, 0))
        body.columnconfigure(0, weight=1)
        body = self._section(content, "Startup", f"Minimize the window to send {APP_NAME} to the system tray. "
                                                  "Close the window to exit the app.")
        self.v_tray = tk.BooleanVar(value=self.settings["start_in_tray"])
        ttk.Checkbutton(body, text="Start minimized to the system tray", style="Card.TCheckbutton",
                        variable=self.v_tray,
                        command=self._save_app_options).grid(row=2, column=0, sticky="w", pady=2)
        self.v_updates = tk.BooleanVar(value=self.settings["check_updates"])
        ttk.Checkbutton(body, text="Check for updates at startup", style="Card.TCheckbutton",
                        variable=self.v_updates, command=self._save_app_options).grid(row=3, column=0, sticky="w",
                                                                                      pady=2)
        ttk.Button(body, text="Show What’s New", style="Small.TButton",
                   command=lambda: WN.start(self, WN.newest_steps(), remember=False)).grid(
            row=4, column=0, sticky="w", pady=(8, 0))
        body.columnconfigure(0, weight=1)
        body = self._section(content, PROBLEMS.SETTING_SECTION, "Show a notification when Gear Swapper, Repair "
                                                                "All, Auto Mixing, a warp, Store in Tank, or UI "
                                                                "Fixer stops before finishing. The notification "
                                                                "explains the reason and appears in the relevant "
                                                                "part of the app.")
        self.v_problem_popups = tk.BooleanVar(value=self.settings.get("problem_popups", True))
        self.problem_tick = ttk.Checkbutton(body, text=PROBLEMS.SETTING_TEXT, style="Card.TCheckbutton",
                                            variable=self.v_problem_popups,
                                            command=lambda: self._toggle_app_option("problem_popups",
                                                                                    self.v_problem_popups))
        self.problem_tick.grid(row=2, column=0, sticky="w", pady=2)
        body.columnconfigure(0, weight=1)
        body = self._section(content, "Item protection", S.GUARD_WHEN)
        self.v_guard_popup = tk.BooleanVar(value=self.settings.get(IG.POPUP_SETTING, True))
        self.guard_tick = ttk.Checkbutton(body, text=S.GUARD_TICK,
                                          style="Card.TCheckbutton", variable=self.v_guard_popup,
                                          command=lambda: self._toggle_app_option(IG.POPUP_SETTING,
                                                                                  self.v_guard_popup))
        self.guard_tick.grid(row=2, column=0, sticky="w", pady=2)
        T.label(body, IG.WARNING, fg=T.RED, font=T.FONT_BOLD, wraplength=480, justify="left").grid(
            row=3, column=0, sticky="w", pady=(6, 2))
        T.label(body, S.GUARD_OFF_NOTE,
                fg=T.FAINT, font=T.FONT_SMALL, wraplength=480, justify="left").grid(row=4, column=0, sticky="w",
                                                                                   pady=(6, 0))
        body.columnconfigure(0, weight=1)
        body = self._section(content, "Dashboard", "Choose the appearance of the Dashboard and, optionally, the "
                                                   "in-game overlays.")
        row = tk.Frame(body, bg=T.CARD)
        row.grid(row=2, column=0, sticky="w", pady=3)
        T.label(row, "Theme").pack(side="left")
        self.v_theme = tk.StringVar(value=DB.THEMES.get(self.settings["dashboard_theme"],
                                                        DB.THEMES[DB.DEFAULT_THEME]).name)
        theme_box = ttk.Combobox(row, textvariable=self.v_theme, state="readonly", values=DB.theme_names(),
                                 width=22)
        theme_box.pack(side="left", padx=(12, 0))
        theme_box.bind("<<ComboboxSelected>>", lambda e: self._pick_theme())
        T.label(row, "Demon layout").pack(side="left", padx=(24, 0))
        self.v_layout = tk.StringVar(value=LY.of(self.settings.get("dashboard_layout")).name)
        layout_box = ttk.Combobox(row, textvariable=self.v_layout, state="readonly", values=LY.names(), width=18)
        layout_box.pack(side="left", padx=(12, 0))
        layout_box.bind("<<ComboboxSelected>>", lambda e: self._pick_layout())
        self.v_overlays_themed = tk.BooleanVar(value=self.settings["overlays_themed"])
        ttk.Checkbutton(body, text="Apply this theme to the in-game overlays", style="Card.TCheckbutton",
                        variable=self.v_overlays_themed, command=self._toggle_overlays_themed).grid(
            row=3, column=0, sticky="w", pady=(6, 0))
        T.paragraph(body, "Overlay backgrounds, borders, headings, and text use the selected theme’s colours and "
                          "fonts. Status colours remain consistent across themes: low, critical, and missing "
                          "warnings; HP and MP bars; and debuffs.", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=4, column=0, sticky="ew", pady=(2, 0))
        body.columnconfigure(0, weight=1)
        self.settings_page = page
        body = self._section(content, "Help and feedback",
                             "Report a bug: opens a pre-filled GitHub issue (a GitHub account is required; "
                             "issues are public). Create a debug report: records what the app sees and does "
                             "while you reproduce the problem, then saves a ZIP file to your Desktop with your "
                             "description and identifying names removed. Attach it to a GitHub issue or send it "
                             "to Lacrima on Discord (.lacrima). Send a suggestion or feedback on GitHub or to "
                             "Lacrima on Discord. The app never sends anything automatically.")
        buttons = tk.Frame(body, bg=T.CARD)
        buttons.grid(row=2, column=0, sticky="w", pady=(4, 0))
        try:
            self.github_icon = github_mark.image(self.root, 16, "#ffffff", T.ACCENT)
        except Exception:
            log.exception("can't draw the GitHub mark")
            self.github_icon = None
        ttk.Button(buttons, text="Report a Bug ", image=self.github_icon or "", compound="right",
                   style="Accent.TButton", command=lambda: open_link(problem_url())).pack(side="left")
        ttk.Button(buttons, text="Create Debug Report", style="Ghost.TButton",
                   command=self._debug_wizard).pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Send Feedback", style="Ghost.TButton",
                   command=self._feedback).pack(side="left", padx=(8, 0))
        body.columnconfigure(0, weight=1)
        self.feedback_card = body.master
        return page

    def _show_feedback_section(self):
        """"Found issues? Have suggestions?": the Settings tab, scrolled to its problems section."""
        self._show_tab("settings")
        self.root.update_idletasks()
        card = self.feedback_card
        canvas = next((w for w in self.settings_page.winfo_children() if isinstance(w, tk.Canvas)), None)
        inner = card.master
        if canvas is not None and inner.winfo_reqheight() > canvas.winfo_height() > 1:
            top = card.winfo_y() / inner.winfo_reqheight()
            canvas.yview_moveto(max(0.0, top - 0.02))

    def _feedback(self):
        if getattr(self, "feedback_window", None) is not None and self.feedback_window.top.winfo_exists():
            bring_to_front(self.feedback_window.top)
            return
        self.feedback_window = FeedbackWindow(self)

    def _debug_wizard(self):
        if getattr(self, "debug_window", None) is not None and self.debug_window.top.winfo_exists():
            bring_to_front(self.debug_window.top)
            return
        self.debug_window = DebugWizard(self)

    # ------------------------------------------------------------ showing a character

    # the tabs along the top; Tools: a row of tools, each its own page
    TOP_TABS = (("home", "Dashboard"), ("overlays", "Overlays"), ("tools", "Tools"), ("hotkeys", "Hotkeys"),
                ("settings", "Settings"), ("plugins", "Plugins"))
    TOOL_TABS = (("repair", "Repair"), ("mixing", "Auto Mixing"), ("teleport", "Teleporter"),
                 ("gear", "Gear Swapper"), ("prices", "Bazaar Checker"), ("tank", "Material Tank Lookup"),
                 ("guides", "Dungeon Guide"), ("quests", "Quest Tracker"), ("callouts", "Callouts"), ("fixer", "UI Fixer"),
                 ("runs", "Run Log"), ("fusion", "Fusion Helper"), ("lookup", "Item Lookup"))
    TOOLS = tuple(k for k, _ in TOOL_TABS)

    def reload_guides(self):
        """The dungeon guides from their files again (the app's, and yours over them)."""
        try:
            self.guide_files = GD.load_all()
        except Exception as e:
            log.warning("dungeon guides not read: %s", e)
            self.guide_files = {}
        self.guides = {k: g for k, (g, _) in self.guide_files.items()}
        log.info("dungeon guides: %d", len(self.guides))

    def _show_tab(self, key):
        """Show a page: a top tab's, or a tool's ("tools": the tool shown last)."""
        if key == "tools":
            key = self.tool
        if key is None or key not in self.pages or (key in self.TOOLS and not PG.tool_on(self, key)):
            return                                # (a tool whose plugin is off: plugins.py)
        if key in self.TOOLS:
            self.tool = key
        if key != "hotkeys":
            self._cancel_hotkey_listening()       # (Set waits only while its tab shows)
        self.tab = key
        top = "tools" if key in self.TOOLS else key
        for k, b in self.tab_buttons.items():
            b.configure(bg=T.ACCENT_SOFT if k == top else T.BG, fg=T.TEXT if k == top else T.MUTED)
        for k, b in self.tool_buttons.items():
            b.configure(bg=T.ACCENT_SOFT if k == key else T.BG, fg=T.TEXT if k == key else T.MUTED)
        self._layout()

    def _show_locked(self, name):
        """A locked character's page: why, and buttons to make it active (in place of one of the
        active two)."""
        frame = getattr(self, "locked_page", None)
        if frame is None:
            frame = self.locked_page = tk.Frame(self.empty.master, bg=T.BG)
        for w in frame.winfo_children():
            w.destroy()
        frame.pack(fill="both", expand=True, pady=20)
        T.label(frame, f"{name} is locked", bg=T.BG, font=T.FONT_HEAD).pack(anchor="w")
        T.label(frame, f"CLEAR-B Overlay can store up to {SL.MOST} characters and keep {SL.SLOTS} active at a "
                       f"time. Only two characters can be logged in simultaneously. While {name} is locked, its "
                       "overlays and other features are disabled, and its settings cannot be changed.",
                bg=T.BG, fg=T.MUTED, wraplength=520, justify="left").pack(anchor="w", pady=(8, 12))
        active = [n for n in self.active_list() if n in self.settings["characters"]]
        if len(active) < SL.SLOTS:
            ttk.Button(frame, text=f"Activate {name}", style="Accent.TButton",
                       command=lambda: self.set_active(name)).pack(anchor="w")
        else:
            for other in active:
                ttk.Button(frame, text=f"Activate {name} and lock {other}", style="Ghost.TButton",
                           command=lambda o=other: self.set_active(name, o)).pack(anchor="w", pady=2)

    @staticmethod
    def _flow(bar, buttons, width):
        """A row of tabs (the Tools tab's, the Overlays tab's own) in `bar`, on a second line where
        the window is too narrow. `buttons`: {key: its label}."""
        rows, row, used = [], [], 0
        for b in buttons.values():
            w = b.winfo_reqwidth() + 4
            if row and used + w > width:
                rows.append(row)
                row, used = [], 0
            row.append(b)
            used += w
        rows.append(row)
        flow = [len(r) for r in rows]
        if flow == getattr(bar, "flow", None):
            return
        bar.flow = flow
        for b in buttons.values():
            b.pack_forget()
        for line in getattr(bar, "lines", ()):
            line.destroy()
        bar.lines = []
        for shown in rows:              # (a frame a line, inside the bar: the buttons are packed into it)
            line = tk.Frame(bar, bg=T.BG)
            line.pack(fill="x", pady=(0, 2))
            bar.lines.append(line)
            for b in shown:
                b.pack(in_=line, side="left", padx=(0, 4))
                b.lift(line)

    def _layout(self):
        for page in self.pages.values():
            page.pack_forget()
        self.tools_bar.pack_forget()
        self.empty.pack_forget()
        if getattr(self, "locked_page", None) is not None:
            self.locked_page.pack_forget()
        if self.current and self.tab != "settings" and self.is_locked(self.current):
            self._show_locked(self.current)          # (no settings to change while locked)
        elif self.current or self.tab in ("settings", "plugins"):   # the app's settings need no character
            if self.tab in self.TOOLS:
                self.tools_bar.pack(fill="x", pady=(0, 10))
            self.pages[self.tab].pack(fill="both", expand=True)
            if self.tab == "home":
                self.root.after_idle(self.dashboard.refresh)
        else:
            self.empty.pack(anchor="w", pady=20)

    def _select(self, name):
        self.current = name
        s = self.char_settings(name)
        self.v_sound.set(s["buff_sound"])
        self._load_overlay_form(s)
        for page in ("supplies_card", "runs_page", "fusion_page", "lookup_page"):      # (the shown character's)
            if getattr(self, page, None) is not None:
                getattr(self, page).refresh()
        self.v_max.set(f"{s['max_macca']:,}")
        self.v_close.set(s["close_after"])
        self.v_only_low.set(s["repair_only_low"])
        self.v_gear_on.set(s["gear_enabled"])
        self.v_repair_on.set(s.get("repair_button", True))
        for key, var in self.v_gear.items():
            var.set(str(s[key]))
        self.v_kits.set(s["kits_after_repair"])
        self.v_hyper.set(s["kits_use_hyper"])
        self.v_kits_most.set(str(s["kits_most"]))
        self._show_sounds()
        for page in ("teleports", "gear", "guides_page", "quests_page"):
            if getattr(self, page, None) is not None:
                getattr(self, page).load()
        ui_fixer = getattr(self, "ui_fixer", None)
        if ui_fixer is not None:
            ui_fixer.load()
        self._refresh_view()
        self._layout()

    def _names(self):
        """The registered characters (logged-in first), and those logged in. One that logged in
        without a slot isn't shown (slots.py)."""
        live = self.live_names()
        names = set(self.settings["characters"])
        return sorted(names, key=lambda n: (n not in live, n.lower())), live

    def _client_of(self, name, locked_too=False):
        """The client `name` is logged in on; None for a character without a slot, unless `locked_too`."""
        client = next((c for c in self.clients.values() if c.name == name), None)
        if client is not None and not locked_too and not self.allowed(name):
            return None
        return client

    def _refresh_sidebar(self):
        names, live = self._names()
        if list(self.char_rows) != names:
            for row in self.char_rows.values():
                row["frame"].destroy()
            self.char_rows = {}
            for name in names:
                f = tk.Frame(self.char_list, bg=T.SIDEBAR, cursor="hand2")
                f.pack(fill="x", padx=8, pady=1)
                bar = tk.Frame(f, bg=T.SIDEBAR, width=3)
                bar.pack(side="left", fill="y")
                dot = T.label(f, "●", bg=T.SIDEBAR, font=("Segoe UI", 8))
                dot.pack(side="left", padx=(10, 6), pady=7)
                text = tk.Frame(f, bg=T.SIDEBAR)
                text.pack(side="left")
                n = T.label(text, name, bg=T.SIDEBAR, font=T.FONT_BOLD)
                n.pack(anchor="w")
                sub = T.label(text, "", bg=T.SIDEBAR, fg=T.FAINT, font=T.FONT_SMALL)
                sub.pack(anchor="w")
                # delete: a ✕ at the right while the cursor is on the row, and on a right click
                bin_ = T.label(f, "", bg=T.SIDEBAR, fg=T.FAINT, font=("Segoe UI Symbol", 10), cursor="hand2")
                bin_.pack(side="right", padx=(0, 8))
                bin_.bind("<Button-1>", lambda e, nm=name: self._delete_character(nm))
                bin_.bind("<Enter>", lambda e, b=bin_: b.configure(fg=T.RED))
                bin_.bind("<Leave>", lambda e, b=bin_: b.configure(fg=T.FAINT))
                for w in (f, bar, dot, text, n, sub):
                    w.bind("<Button-1>", lambda e, nm=name: self._select(nm))
                for w in (f, bar, dot, text, n, sub, bin_):
                    w.bind("<Button-3>", lambda e, nm=name: self._character_menu(e, nm))
                f.bind("<Enter>", lambda e, b=bin_: b.configure(text="✕"))
                f.bind("<Leave>", lambda e, b=bin_, row=f: self._leave_row(row, b))
                self.char_rows[name] = {"frame": f, "bar": bar, "dot": dot, "parts": (f, dot, text, n, sub, bin_),
                                        "sub": sub}
        if self.current not in names:
            self.current = None
            if names:
                self._select(names[0])
            else:
                self._layout()
        have = SL.active_of(self.settings["characters"], self.active_list(), live)
        for name, row in self.char_rows.items():
            selected, online, locked = name == self.current, name in live, name not in have
            bg = T.ACCENT_SOFT if selected else T.SIDEBAR
            for w in row["parts"]:
                w.configure(bg=bg)
            row["bar"].configure(bg=T.ACCENT_HI if selected else T.SIDEBAR)
            row["dot"].configure(fg=T.FAINT if locked else T.GREEN if online else T.FAINT)
            row["sub"].configure(text=(L.tr("locked") + (" · " + L.tr("in game") if online else "") if locked else
                                       "in game" if online else "offline"))

    def _leave_row(self, row, bin_):
        """The ✕ hides once the cursor is off the row (not just onto one of its parts)."""
        x, y = row.winfo_pointerxy()
        under = row.winfo_containing(x, y)
        while under is not None and under is not row:
            under = under.master
        if under is None:
            bin_.configure(text="")

    def _character_menu(self, e, name):
        menu = tk.Menu(self.root, tearoff=0)
        active = [n for n in self.active_list() if n in self.settings["characters"]]
        if name in active:
            menu.add_command(label=f"Lock {name}", command=lambda: self.lock_character(name))
        elif len(active) < SL.SLOTS:
            menu.add_command(label=f"Activate {name}", command=lambda: self.set_active(name))
        else:
            for other in active:
                menu.add_command(label=f"Activate {name} and lock {other}",
                                 command=lambda o=other: self.set_active(name, o))
        menu.add_separator()
        menu.add_command(label=f"Delete {name}...", command=lambda: self._delete_character(name))
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _delete_character(self, name, parent=None):
        """Forget a character: its settings, its picture, and what enemy skills did to it. Not
        while it is logged in (its overlays would make its settings again at once). True if deleted."""
        parent = parent or self.root
        if self._client_of(name, locked_too=True):
            messagebox.showinfo(APP_NAME, (f"{name} is currently logged in. Log out of {name} before deleting this "
                                           "character."),
                                parent=parent)
            return False
        if not messagebox.askyesno(
                APP_NAME, f"Delete {name}?\n\nThis permanently removes all data CLEAR-B Overlay stores for {name}"
                          ", including settings (watched buffs, overlay positions and sizes, repair options, and "
                          "classes), its picture, and its enemy-skill history.\n\nThis action cannot be undone. "
                          "If you log in with this character again, it will be added with default settings.",
                icon="warning", default="no", parent=parent):
            return False
        self.settings["characters"].pop(name, None)
        if isinstance(self.settings.get("active_characters"), list):
            SL.lock(self.settings["active_characters"], name)
        self.save_settings()
        casts = getattr(self, "casts", None)
        if casts is not None:
            casts.learned.forget(name)
        picture = PT.path_of(name)
        # Picture files are named after the letters and digits of a name only, so another
        # character can share the file ("ミロ" and "テスト" both make "_.png"): kept for it then.
        others = set(self.settings["characters"]) | {c.name for c in self.clients.values() if c.name}
        if not any(PT.path_of(n) == picture for n in others if n != name):
            try:
                os.remove(picture)
            except FileNotFoundError:
                pass
            except OSError as e:
                log.warning("can't delete a deleted character's picture: %s", e)
        log.info("character deleted")
        if self.current == name:
            self.current = None
        self._refresh_view()
        self._layout()
        return True

    def _refresh_view(self):
        self._refresh_sidebar()
        name = self.current
        if not name:
            return
        client = self._client_of(name)
        self.h_name.configure(text=name)
        if client:
            self.h_dot.configure(fg=T.GREEN)
            self.h_status.configure(text=f"In game  ·  {client.repair.state}")
            partner = client.partner()
        else:
            self.h_dot.configure(fg=T.FAINT)
            self.h_status.configure(text="Not in game" if self.allowed(name) else
                                    "Locked: this character is not one of your two active characters")
            partner = None
        if partner:
            pname, plevel = partner
            self.h_partner.configure(text=f"{pname}  ·  Lv {plevel}" if plevel else pname)
            self.h_pill.pack(side="left", padx=(8, 0))
        else:
            self.h_partner.configure(text="No partner summoned" if client else "")
            self.h_pill.pack_forget()
        self.r_last.configure(text=(client.repair.last_result if client else "") or "No repairs yet")
        self._refresh_watched(client)
        self.dashboard.refresh()

    def _refresh_watched(self, client):
        """The watched buffs, as a list: what is watched and how it shows, not its live state
        (the overlay in the game has that). Rebuilt only when something in it changes."""
        s = self.char_settings(self.current)
        table = self.status_table()
        lists = [("you", "YOU", s["buffs_you"]), ("partner", "PARTNER", s["buffs_partner"])]
        watched = [sid for who, _, _ in lists for sid in s[f"buff_watch_{who}"]]
        key = (self.current, len(table), bool(self.icons.game_dir),
               tuple((who, enabled, tuple(s[f"buff_watch_{who}"]), tuple(s[f"buff_hidden_{who}"]))
                     for who, _, enabled in lists),
               tuple(s["buff_show_off"]), tuple(sorted(s["buff_place"].items())), s["bar_enabled"],
               s["bar_max_seconds"], s["party_enabled"], tuple(s["buff_watch_party"]),
               tuple(sid for sid in watched if self.durations.full(sid)), tuple(sorted(s.get("buff_sounds", {}).items())))
        if key == self.watch_key:
            return
        self.watch_key = key
        for w in self.watch_box.winfo_children():
            w.destroy()
        for who, title, enabled in lists:
            if who == "partner" and not enabled:      # partner buffs switched off: no section
                continue
            watch = s[f"buff_watch_{who}"]
            head = T.label(self.watch_box, title + ("" if enabled else "  ·  hidden"), fg=T.FAINT, font=T.FONT_LABEL)
            head.pack(anchor="w", pady=(6, 2))
            if not watch:
                T.label(self.watch_box, "No buffs selected", fg=T.MUTED).pack(anchor="w")
                continue
            hidden = s[f"buff_hidden_{who}"]
            for sid in watch:
                line = tk.Frame(self.watch_box, bg=T.CARD)
                line.pack(fill="x", pady=1)
                status = table.get(sid)
                T.label(line, "  " + (status.name if status else f"Status {sid}"), image=self.icon_for(sid),
                        compound="left", fg=T.FAINT if sid in hidden else T.TEXT).pack(side="left")
                full = self.durations.full(sid)
                if sid in hidden:
                    tags = [("hidden", T.FAINT)]
                else:
                    row = B.Row(sid, "", None, full, "ok")
                    tags = [("bar + list" if in_list(row, s) else "bar", T.ACCENT_HI)] if on_bar(row, s) else []
                    if sid in s["buff_show_off"]:
                        tags.append(("reminder", T.MUTED))
                    if not full:
                        tags.append(("duration not learned yet", T.FAINT))
                own = s.get("buff_sounds", {}).get(str(sid))
                note = T.label(line, "♪", fg=T.ACCENT_HI if own is not None else T.FAINT,
                               font=("Segoe UI Symbol", 10), cursor="hand2")
                note.pack(side="right", padx=(8, 0))
                note.bind("<Button-1>", lambda e, k=sid: self._buff_sound_menu(e, k))
                for text, color in reversed(tags):
                    T.label(line, text, fg=color, font=T.FONT_SMALL).pack(side="right", padx=(8, 0))
        if s["party_enabled"] and s["buff_watch_party"]:
            T.label(self.watch_box, "PARTY", fg=T.FAINT, font=T.FONT_LABEL).pack(anchor="w", pady=(6, 2))
            names = [(table[sid].name if sid in table else f"Status {sid}") for sid in s["buff_watch_party"]]
            T.paragraph(self.watch_box, ", ".join(names), fg=T.MUTED, font=T.FONT_SMALL).pack(fill="x")

    def _buff_sound_menu(self, e, sid):
        """The ♪ by a watched buff: a sound of its own that counts down its last 5 seconds."""
        s = self.char_settings(self.current)
        chosen = s.setdefault("buff_sounds", {})
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Count Down the Last 5 Seconds with the Chime",
                         command=lambda: self._set_buff_sound(sid, ""))
        menu.add_command(label="Count Down with a Sound File…", command=lambda: self._choose_buff_sound(sid))
        if str(sid) in chosen:
            menu.add_command(label="Play Sound", command=lambda: sounds.play("low", chosen.get(str(sid), "")))
            menu.add_separator()
            menu.add_command(label="Turn Off Countdown", command=lambda: self._set_buff_sound(sid, None))
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def _choose_buff_sound(self, sid):
        path = filedialog.askopenfilename(parent=self.root, title="A sound for this buff's countdown",
                                          filetypes=[("WAV sound", "*.wav")])
        if not path:
            return
        problem = sounds.check(path)
        if problem:
            PROBLEMS.bad_sound(self, problem)
            return
        self._set_buff_sound(sid, path)

    def _set_buff_sound(self, sid, path):
        chosen = self.char_settings(self.current).setdefault("buff_sounds", {})
        if path is None:
            chosen.pop(str(sid), None)
        else:
            chosen[str(sid)] = path
            sounds.play("low", path)
        self.save_settings()
        self._refresh_view()

    # ------------------------------------------------------------ saving the form

    def _save_form(self):
        if not self.current:
            return
        s = self.char_settings(self.current)
        s["buff_sound"] = bool(self.v_sound.get())
        s["max_macca"] = number(self.v_max.get(), s["max_macca"])
        s["close_after"] = bool(self.v_close.get())
        s["repair_only_low"] = bool(self.v_only_low.get())
        s["gear_enabled"] = bool(self.v_gear_on.get())
        s["repair_button"] = bool(self.v_repair_on.get())
        for key, var in self.v_gear.items():
            s[key] = max(1, min(GEAR_WARN_LIMITS[key], number(var.get(), s[key], units=False)))
            var.set(str(s[key]))
        s["kits_after_repair"] = bool(self.v_kits.get())
        s["kits_use_hyper"] = bool(self.v_hyper.get())
        s["kits_most"] = number(self.v_kits_most.get(), s["kits_most"], units=False)
        self.v_kits_most.set(str(s["kits_most"]))
        self.v_max.set(f"{s['max_macca']:,}")
        self.save_settings()
        self._show_sounds()          # the "when" text follows the red threshold
        self._apply_enabled()

    def _toggle_unlock(self):
        """Unlock (or lock) the shown character's overlays for dragging."""
        client = self._client_of(self.current)
        if client and client.buffs:
            client.buffs.set_unlocked(bool(self.v_unlocked.get()))
        else:
            self.v_unlocked.set(False)

    def _why_not_arrange(self):
        client = self._client_of(self.current) if self.current else None
        if client is None or client.buffs is None:
            return "Log in with this character first. Its overlays are positioned relative to its game window."
        return None

    def open_arranger(self):
        """Arrange overlays (arrange.py) for the shown character: one such window at a time."""
        if self._why_not_arrange():
            return
        from . import arrange as AR
        client = self._client_of(self.current)
        if self.arranger is not None:
            self.arranger.close()
        if client.buffs.unlocked:
            client.buffs.set_unlocked(False)   # (not dragged over the game meanwhile)
        self.arranger = AR.Arranger(self, client.buffs)

    def unlock_changed(self, overlay):
        if overlay.client.name == self.current:
            self.v_unlocked.set(overlay.unlocked)

    def settings_changed(self):
        """A quick panel changed the settings: show them in this window too."""
        # (the Dungeon Guide's and quest tracker's switches, the teleport window's style and favourites)
        for page in ("guides_page", "quests_page", "teleports"):
            if getattr(self, page, None) is not None:
                getattr(self, page).load()
        if getattr(self, "lookup_page", None) is not None:
            self.lookup_page.refresh()                  # (the Item Lookup's two switches)
        if self.current:
            s = self.char_settings(self.current)
            self._load_overlay_form(s)
            self._refresh_view()

    # ------------------------------------------------------------ the Overlays tab

    INACTIVE = "Inactive buffs"
    OVERLAY_CARDS = [
        ("Buff List", "Your longer buffs and your partner’s buffs, displayed along the edge of the game window.",
         [("list_enabled", "check", "Show my buffs"),
          ("buffs_partner", "check", "Show my partner’s buffs"),
          ("list_switches", "check", "Show toggle buffs"),
          ("buff_warn_minutes", "threshold", ("warn", "Show a warning at or below", "minutes")),
          ("buff_critical_seconds", "threshold", ("blink", "Blink at or below", "seconds")),
          ("", "header", INACTIVE),
          ("off_you", "mode", "My inactive buffs"),
          ("off_partner", "mode", "Partner’s inactive buffs")]),
        ("Rotation Bar", ("Rotation buffs and short-duration buffs displayed as large icons near the center of "
                          "the screen."),
         [("bar_enabled", "check", "Enable the Rotation Bar"),
          ("bar_max_seconds", "number", "Treat buffs lasting up to this many seconds as rotation buffs"),
          ("", "header", "Short buffs and debuffs (all overlays)"),
          ("short_warn_seconds", "threshold", ("short_warn", "Show a warning at or below", "seconds")),
          ("short_critical_seconds", "threshold", ("short_blink", "Blink at or below", "seconds")),
          ("", "header", INACTIVE),
          ("off_bar", "mode", "My inactive buffs")]),
        ("Skill Range", "Marks skills that cannot reach your target. A marked skill has a dark red cover that "
                        "shows how much closer you need to be, in the same units as the distance on the Target "
                        "Frame. Skills that hit the area around you, such as Desperado, are not marked. "
                        "Neither is Rolling Guard, because it dashes to your target. This feature only reads "
                        "the game and never uses a skill.",
         [("range_hotbar", "check", "Mark my skills on the game’s skill bar"),
          ("range_demon", "check", "Mark my demon’s skills on the game’s skill bar"),
          ("", "note", "Your demon’s skills are the first eight slots of the skill bar. Their range is "
                       "measured from your demon. Healing and passive skills have no range and are not marked."),
          ("range_bar", "check", "Mark tracked skills on the Rotation Bar"),
          ("", "header", "While you run"),
          ("range_running", "check", "Take my running speed into account"),
          ("", "note", "A skill fires about half a second after you press its key. While you run, the mark "
                       "shows whether the skill will reach your target at that moment. While you stand still, "
                       "nothing changes.")]),
        ("Skill Colours", "Colours your skills by how your target reacts to them. Skills without a colour do "
                          "normal damage. For weapon skills, the app checks your bullet skill or imbuement "
                          "first, then your ammunition, then your weapon. Temporary effects on the target, "
                          "such as Tetrakarn, are not included. This feature only reads the game and never "
                          "uses a skill.",
         [("colours_hotbar", "check", "Colour my skills on the game’s skill bar"),
          ("colours_demon", "check", "Colour my demon’s skills on the game’s skill bar"),
          ("colours_bar", "check", "Colour tracked skills on the Rotation Bar"),
          ("colours_marker", "check", "Colour the skills under your target"),
          ("colours_style", "choice", "Style"),
          ("", "header", "Colours (all characters)"),
          ("weak", "color", "Weak"),
          ("resist", "color", "Resist"),
          ("null", "color", "Null or absorb"),
          ("reflect", "color", "Reflect")]),
        ("Target Frame", ("Displays your target’s name, HP, and active effects. Hover over an effect to see its "
                          "details."),
         [("target_enabled", "check", "Enable the Target Overlay"), ("target_style", "choice", "Style"),
          ("target_names", "check", "Show buff and debuff names"),
          ("target_debuffs", "check", "Show debuffs"),
          ("target_affinities", "check", "Show Reflect, Drain, and Weakness effects"),
          ("target_casts", "check", "Show enemy cast bars"),
          ("target_distance", "check", "Show your distance to the target"),
          ("target_range", "number", "Show distance in red beyond this value (0 = never)"),
          ("", "header", INACTIVE),
          ("off_target", "mode", "Inactive buffs and debuffs on enemies"),
          ("", "header", "Focus Target"),
          ("focus_enabled", "check", "Enable Focus Target (Ctrl+T displays your target in a separate frame)")]),
        ("Target Marker", "Marks your target in-game so you can see it in a crowd or behind damage numbers. "
                          "The marker appears on enemies only and does not block your clicks.",
         [("marker_enabled", "check", "Enable the Target Marker"), ("marker_style", "choice", "Style"),
          ("marker", "color", "Marker colour (all characters)"),
          ("marker_size", "number", "Size in percent (60 to 200)"),
          ("marker_offscreen", "check", "Show an arrow when your target is out of view"),
          ("skills", "header", "Skills under your target"),
          ("marker_skills", "check", "Show skills under your target"),
          ("marker_skills_of", "choice", "Skills to show"),
          ("skills", "note", "Shows skills from the game’s skill bar. Skill Colours adds their colours, and "
                             "Skill Range marks the ones that cannot reach your target. At least one of these "
                             "two features must be turned on."),
          ("marker_skills_size", "number", "Skill size in percent (60 to 200)")]),
        ("Party Frames", "Displays your party members’ HP and the buffs you maintain on them.",
         [("party_enabled", "check", "Enable the Party Overlay"),
          ("party_demons", "check", "Show party members’ demons"),
          ("party_debuffs", "check", "Highlight debuffs on party members in red"),
          ("party_beside", "check", "Merge the SMT party window into the overlay"),
          ("party_focus_hp", "check", "Enable HP Focus"),
          ("", "header", INACTIVE),
          ("off_party", "mode", "Inactive party buffs"),
          ("", "header", "When a party member dies"),
          ("down_pulse", "check", "Flash their party frame red until they are revived"),
          ("down_banner", "check", "Display an in-game banner announcing that a party member is down"),
          ("down_sound", "check", "Play a sound once per death"),
          ("down_demons", "check", "Also trigger for their demons"),
          ("down_dungeon_only", "check", "Only in dungeons")]),
        ("Enemy Tracker", "Shows how many enemies are still alive in your dungeon room and where they are, "
                          "even if the game does not show them on low graphics settings. For 85 dungeons, room "
                          "names, waves, and doors come from BABEL by Rubito. In other dungeons, the app "
                          "learns the waves from your runs. The Room Map is hidden while the small Dungeon "
                          "Guide is open because both show the same map.",
         [("enemies_left_enabled", "check", "Show how many enemies are left"),
          ("enemies_left_text", "number", "Text size (7 to 20)"),
          ("", "header", "Room Map"),
          ("room_map_enabled", "check", "Show a small map of the room with the remaining enemies"),
          ("room_map_width", "number", "Width (160 to 500)"),
          ("", "header", "Arrow"),
          ("room_arrow_enabled", "check", "Show an arrow to the nearest enemy when it is out of view"),
          ("room_arrow_from", "number", "Show at this many enemies or fewer")]),
        ("Game Clock", "Shows the in-game time, the moon phase, and the server time (GMT+9) on the game’s "
                       "compass window. The clock moves and hides with the compass, and it does not block your "
                       "clicks.",
         [("clock_enabled", "check", "Enable the clock on the compass"), ("clock_style", "choice", "Style"),
          ("clock_text", "number", "Text size (7 to 20)")]),
        ("Bag Space", "Shows how full your inventory is in a small in-game badge.",
         [("bag_enabled", "check", "Show available inventory space"),
          ("bag_warn", "number", "Turn orange at this many free slots or fewer"),
          ("bag_sound", "check", "Play a chime when inventory space is low"),
          ("bag_text", "number", "Text size (7 to 20)")]),
        ("Death Recap", "When your character dies, shows what hit you in the last 5 seconds: the damage, the "
                        "healing, and your HP after each hit. It stays open until you are revived or select ×.",
         [("recap_enabled", "check", "Show the Death Recap when your character dies"),
          ("recap_width", "number", "Width (300 to 700)"),
          ("recap_text", "number", "Text size (7 to 16)")]),
    ]
    def _why_not_add_skills(self):
        if not self.current:
            return "Select a character first"
        if self.is_locked(self.current):
            return None
        if not self.char_settings(self.current).get("cooldown_enabled", True):
            return "Enable Skill Cooldowns on the Rotation Bar first."
        return READY.logged_in(self._client_of(self.current))

    def _why_not_hp_focus(self):
        if not self.current or self.is_locked(self.current):
            return None
        s = self.char_settings(self.current)
        if not s.get("party_enabled"):
            return "Enable the Party Overlay first."
        if not s.get("party_beside"):
            return "HP Focus reads the in-game party list. Tick Merge the SMT party window into the overlay first."
        return None

    # Options that need other plugins too: only there while (one of) them is on
    ALSO_NEEDS = {"skills": ("range", "colours"), "marker_skills": ("range", "colours"),
                  "marker_skills_of": ("range", "colours"), "marker_skills_size": ("range", "colours"),
                  "colours_marker": ("marker",)}

    @staticmethod
    def _wide(values, least=22):
        """The width of a list box, in digits as Tk counts it, that shows the longest of `values` in full."""
        font = T.Font(font=T.FONT)
        return max(least, -(-max(font.measure(L.tr(text)) for text in values.values()) // font.measure("0")))

    def _option_card(self, parent, title, text, options):
        """A card of settings: ticks, "what to do with buffs that are off", numbers, headings, notes, and
        a limit with its colour (a swatch that opens a colour picker)."""
        body = self._section(parent, title, text)
        options = [o for o in options if o[0] not in self.ALSO_NEEDS or any(PG.on(self, p) for p in self.ALSO_NEEDS[o[0]])]
        for row, (key, kind, label) in enumerate(options, start=2):
            if kind == "check":
                var = tk.BooleanVar()
                tick = ttk.Checkbutton(body, text=label, style="Card.TCheckbutton", variable=var,
                                       command=lambda k=key: self._save_overlay(k))
                tick.grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
                self.__dict__.setdefault("ov_ticks", {})[key] = tick
            elif kind == "header":
                T.label(body, label, font=T.FONT_BOLD).grid(row=row, column=0, columnspan=2, sticky="w",
                                                            pady=(10, 2))
                continue
            elif kind == "note":
                T.paragraph(body, label, fg=T.FAINT, font=T.FONT_SMALL).grid(
                    row=row, column=0, columnspan=2, sticky="ew", padx=(22, 0), pady=(0, 4))
                continue
            elif kind == "threshold":
                color_key, text, unit = label
                var = tk.StringVar()
                line = tk.Frame(body, bg=T.CARD)
                line.grid(row=row, column=0, columnspan=2, sticky="ew", pady=3)
                swatch = tk.Label(line, text="", width=2, bd=1, relief="solid", cursor="hand2")
                swatch.bind("<Button-1>", lambda e, k=color_key: self._pick_color(k))
                self.color_swatches[color_key] = swatch
                parts = [swatch, T.label(line, text)]
                e = ttk.Entry(line, textvariable=var, width=5, justify="right")
                e.bind("<FocusOut>", lambda _, k=key: self._save_overlay(k))
                e.bind("<Return>", lambda _, k=key: self._save_overlay(k))
                parts += [e, T.label(line, unit, fg=T.MUTED)]
                if color_key in ("blink", "short_blink"):
                    link = T.label(line, "Reset Colours", fg=T.FAINT, font=T.FONT_SMALL, cursor="hand2")
                    link.bind("<Button-1>", lambda e, k=color_key: self._default_colors(k))
                    parts.append(link)
                T.flow(line, parts, gap=8)
                self.ov_vars[key] = ("number", var)
                continue
            elif kind == "color":            # (`key`: the swatch's, _pick_color)
                T.label(body, label).grid(row=row, column=0, sticky="w", pady=3)
                line = tk.Frame(body, bg=T.CARD)
                line.grid(row=row, column=1, sticky="e", pady=3)
                link = T.label(line, "Reset Colour", fg=T.FAINT, font=T.FONT_SMALL, cursor="hand2")
                link.pack(side="left", padx=(0, 10))
                link.bind("<Button-1>", lambda e, k=key: self._default_colors(k))
                swatch = tk.Label(line, text="", width=4, bd=1, relief="solid", cursor="hand2")
                swatch.pack(side="left")
                swatch.bind("<Button-1>", lambda e, k=key: self._pick_color(k))
                self.color_swatches[key] = swatch
                continue
            elif kind in ("mode", "choice"):
                var = tk.StringVar()
                T.label(body, label).grid(row=row, column=0, sticky="w", pady=2)
                values = OFF_MODES if kind == "mode" else CHOICES[key]
                box = ttk.Combobox(body, textvariable=var, values=list(values.values()),
                                   state="readonly", width=self._wide(values) if kind == "choice" else 17)
                box.grid(row=row, column=1, sticky="e", pady=2)
                box.bind("<<ComboboxSelected>>", lambda e, k=key: self._save_overlay(k))
            else:
                var = tk.StringVar()
                T.label(body, label, wraplength=220, justify="left").grid(row=row, column=0, sticky="w", pady=2)
                e = self._entry(body, var, 6, row, 1)
                e.bind("<FocusOut>", lambda _, k=key: self._save_overlay(k))
                e.bind("<Return>", lambda _, k=key: self._save_overlay(k))
            self.ov_vars[key] = (kind, var)
        body.columnconfigure(0, weight=1)
        first, kind = options[0][0], options[0][1]
        # "Enable ...": the rest depends on it (but the bag's chime, which works with its badge hidden too,
        # and the map and the arrow, which are switched on by themselves)
        if kind == "check" and first.endswith("_enabled") and first not in ("bag_enabled",
                                                                                         "enemies_left_enabled"):
            self.enable_groups[first] = self._below(body, 2)
        return body

    def _below(self, body, row):
        """The widgets in a card under grid row `row` (what its "Enable ..." tick greys out)."""
        return [w for w in body.grid_slaves() if int(w.grid_info()["row"]) > row]

    def _apply_enabled(self):
        """Grey out the options under each "Enable ..." that is unticked."""
        if not self.current:
            return
        s = self.char_settings(self.current)
        for key, widgets in self.enable_groups.items():
            T.set_enabled(widgets, bool(s.get(key, True)))

    # its own tabs: one per overlay (its settings, and a preview of it), and General
    OVERLAY_TABS = (("general", "General"), ("buffs", "Buffs"), ("list", "Buff List"), ("bar", "Rotation Bar"),
                    ("skill_range", "Skill Range"), ("skill_colours", "Skill Colours"), ("target", "Target Frame"),
                    ("marker", "Target Marker"), ("party", "Party Frames"),
                    ("enemies", "Enemy Tracker"), ("clock", "Game Clock"),
                    ("bag", "Bag and Supplies"), ("recap", "Death Recap"))
    PREVIEW_TABS = ("list", "bar", "skill_range", "skill_colours", "target", "marker", "party", "enemies", "clock",
                    "bag", "recap")                          # (OVERLAY_CARDS' order)
    PREVIEW_TEXTS = {"clock": "Preview of the selected style with the current in-game time.",
                     "marker": "Preview of the selected style on a sample target.",
                     "skill_range": "In-game preview with sample skills while the target moves away.",
                     "skill_colours": "In-game preview of the selected style with sample skills.",
                     "enemies": "In-game preview of the number of enemies left, the Room Map, and the arrow, "
                                "using a sample room.",
                     "bag": "In-game preview of the inventory space and supplies badges. Your own supplies are "
                            "shown once you add some.",
                     "recap": "In-game preview of the Death Recap with sample data. It is scaled down here if "
                              "it does not fit."}

    def _build_overlays_page(self, parent):
        page, content = T.scrolled(parent)           # taller than the window: it scrolls
        bar = tk.Frame(content, bg=T.BG)
        bar.pack(fill="x", pady=(0, 10))
        holder = tk.Frame(content, bg=T.BG)
        holder.pack(fill="both", expand=True)
        self._mode_keys = {v: k for k, v in OFF_MODES.items()}
        self.previews = PV.Previews(self)
        self.preview_canvases, self.ov_pages, self.ov_tab_buttons, self.color_swatches = {}, {}, {}, {}
        buffs = tk.Frame(holder, bg=T.BG)
        self.ov_pages["buffs"] = buffs
        buffs_left = self._build_buffs_page(buffs)
        for key, (title, text, options) in zip(self.PREVIEW_TABS, self.OVERLAY_CARDS):
            sub = tk.Frame(holder, bg=T.BG)
            sub.columnconfigure(0, weight=1, uniform="c")
            sub.columnconfigure(1, weight=1, uniform="c")
            left, right = tk.Frame(sub, bg=T.BG), tk.Frame(sub, bg=T.BG)
            left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
            right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
            self._option_card(left, title, text, options)
            if key == "party":            # (HP Focus works on the merged party window only)
                T.guard(self.ov_ticks["party_focus_hp"], self._why_not_hp_focus)
            if key == "bar":
                self._build_cooldowns_card(left)
            if key == "bag":              # (supplies.py: a card of its own under the bag's)
                self.supplies_card = SuppliesCard(self, left) if PG.on(self, "bag") else None
            body = self._section(right, "Preview", self.PREVIEW_TEXTS.get(
                key, "In-game preview of these settings, using sample buffs."))
            pad = 7 if key == "recap" else 16            # (it is wide: as large as in the game, if it fits)
            scene = tk.Frame(body, bg=PV.SCENE, padx=pad, pady=pad)
            scene.grid(row=2, column=0, columnspan=4, sticky="w", pady=(4, 0))
            canvas = T.ReusingCanvas(scene, bd=0, highlightthickness=0, bg=PV.SCENE, width=10, height=10)
            canvas.pack()
            canvas.room = lambda card=body, p=pad: card.winfo_width() - 2 * (16 + p) - 2     # (the card's padding: 16)
            canvas.bind("<Motion>", lambda e, k=key: self.previews.hover(k, e.x, e.y))
            canvas.bind("<Leave>", lambda e: self.previews.unhover())
            body.columnconfigure(0, weight=1)
            self.preview_canvases[key] = canvas
            self.ov_pages[key] = sub
        general = tk.Frame(holder, bg=T.BG)
        self.ov_pages["general"] = general
        # Hotkeys (a tab of its own), Material Tank and Price checker (tools): a page each, a card
        # in its left half (built here, with the rest of the Overlays tab's settings)
        columns, self.own_pages = {}, {}
        for key in ("hotkeys", "tank", "prices"):
            own, inner = T.scrolled(parent)               # (not "page": that's the page this returns)
            inner.columnconfigure(0, weight=2 if key == "hotkeys" else 1, uniform="c")   # (no preview beside it)
            inner.columnconfigure(1, weight=1, uniform="c")
            columns[key] = tk.Frame(inner, bg=T.BG)
            columns[key].grid(row=0, column=0, sticky="nsew", padx=(0, 6))
            self.own_pages[key] = own
        for key, name in self.OVERLAY_TABS:
            if not PG.overlay_tab_on(self, key):
                continue                          # (its plugin is off: plugins.py)
            b = tk.Label(bar, text=name, bg=T.BG, fg=T.MUTED, font=T.FONT_BOLD, padx=12, pady=4, cursor="hand2")
            b.bind("<Button-1>", lambda e, k=key: self._show_overlay_tab(k))
            self.ov_tab_buttons[key] = b
        bar.bind("<Configure>", lambda e: self._flow(bar, self.ov_tab_buttons, e.width))
        self._flow(bar, self.ov_tab_buttons, 10_000)
        self.ov_tab = None
        row = tk.Frame(general, bg=T.BG)
        row.pack(fill="x")
        row.columnconfigure(0, weight=1, uniform="c")
        row.columnconfigure(1, weight=1, uniform="c")
        mouse, off = tk.Frame(row, bg=T.BG), tk.Frame(row, bg=T.BG)
        mouse.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        off.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        body = self._section(mouse, "Move overlays", "The overlays are click-through, so your clicks reach the game. "
                                             "Only the ⚙ buttons and quick settings capture input; those clicks "
                                             "are not passed to the game. The overlays only take keyboard focus "
                                             "away from the game when you click into a search bar.")
        self.v_unlocked = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text="Unlock this character's overlays to drag them", style="Card.TCheckbutton",
                        variable=self.v_unlocked, command=self._toggle_unlock).grid(
            row=3, column=0, sticky="w", pady=(6, 0))
        T.paragraph(body, "When unlocked, overlays capture clicks so you can drag them. Clicking the game locks "
                          "them again. Use the ⚙ button beside an overlay to access the same toggles and size "
                          "settings.", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=4, column=0, sticky="ew", pady=(4, 0))
        arrange = ttk.Button(body, text="Arrange Overlays…", style="Small.TButton", command=self.open_arranger)
        arrange.grid(row=5, column=0, sticky="w", pady=(8, 0))
        T.guard(arrange, self._why_not_arrange)
        T.paragraph(body, "You can also position overlays here in a separate app window that mirrors the game "
                          "window. This avoids sending clicks to the game and is useful on Linux, where clicking "
                          "an overlay can minimize a fullscreen game.", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=6, column=0, sticky="ew", pady=(4, 0))
        body.columnconfigure(0, weight=1)
        body = self._section(mouse, "Colour-blind mode", None)
        self.v_colorblind = tk.BooleanVar(value=self.settings["colorblind"])
        ttk.Checkbutton(body, text="Enable colour-blind mode", style="Card.TCheckbutton", variable=self.v_colorblind,
                        command=self._toggle_colorblind).grid(row=2, column=0, sticky="w")
        T.paragraph(body, "Each buff icon gets a short text label derived from its name (for example, Te for "
                          "Tetrakarn and Ma for Makarakarn), since some in-game icons differ only by colour. "
                          "Status colours are also updated for better colour-blind accessibility: orange for "
                          "expiring buffs, yellow for critical warnings, purple for debuffs, and blue HP bars "
                          "that turn orange when HP is low. Works with every theme and all characters.", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=3, column=0, sticky="ew", pady=(4, 0))
        body.columnconfigure(0, weight=1)
        body = self._section(off, "Tooltips", None)
        self.v_tooltips = tk.BooleanVar(value=self.settings["buff_tooltips"])
        ttk.Checkbutton(body, text="Show buff descriptions when hovering over a buff", style="Card.TCheckbutton",
                        variable=self.v_tooltips, command=self._toggle_tooltips).grid(row=2, column=0, sticky="w")
        T.paragraph(body, "Hover over any buff or effect in an overlay (Buff List, Rotation Bar, Target or Party "
                          "frames, or Switch Skills) to see its name, description, and remaining duration. "
                          "Applies to all characters.", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=3, column=0, sticky="ew", pady=(4, 0))
        self.v_digi_info = tk.BooleanVar(value=self.settings["digi_info"])
        digi_from = len(body.grid_slaves())          # (its widgets: left out with the plugin off, below)
        self.digi_tick = ttk.Checkbutton(body, text="Show Digitalize info when hovering over a demon",
                                         style="Card.TCheckbutton", variable=self.v_digi_info,
                                         command=lambda: self._toggle_app_option("digi_info", self.v_digi_info))
        self.digi_tick.grid(row=4, column=0, sticky="w", pady=(8, 0))
        T.paragraph(body, "Hover over a demon in the game’s DIGITALIZE SYSTEM window to open a panel below it, "
                          "replacing the game tooltip. The panel shows the demon, your Digitalize level for its "
                          "family, whether Digitalize is available or which requirements are missing, your Beef "
                          "Bowl, and its remaining duration. Requirements are sourced from MegaTen Player Tools "
                          "(BABEL) by Rubito. Applies to all characters.", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=5, column=0, sticky="ew", pady=(4, 0))
        if not PG.on(self, "digitalize"):
            for w in body.grid_slaves()[:len(body.grid_slaves()) - digi_from]:     # (the newest first)
                w.grid_remove()
        body.columnconfigure(0, weight=1)
        body = self._section(mouse, "In-game overlays", "Show or hide all in-game overlays for every character. The "
                                                    "app’s system-tray icon has the same toggle.")
        self.v_overlays_on = tk.BooleanVar(value=self.settings.get("overlays_on", True))
        ttk.Checkbutton(body, text="Show in-game overlays", style="Card.TCheckbutton", variable=self.v_overlays_on,
                        command=lambda: self._set_overlays(self.v_overlays_on.get())).grid(
            row=2, column=0, sticky="w", pady=(4, 0))
        self.v_hidden_sounds = tk.BooleanVar(value=self.settings.get("sounds_when_hidden", True))
        ttk.Checkbutton(body, text="Play sounds even while all overlays are hidden", style="Card.TCheckbutton",
                        variable=self.v_hidden_sounds,
                        command=lambda: self._toggle_app_option("sounds_when_hidden", self.v_hidden_sounds)).grid(
            row=3, column=0, sticky="w", pady=(4, 0))
        self._build_refresh_speed(body, row=4)
        body.columnconfigure(0, weight=1)
        self._build_hotkeys_card(columns["hotkeys"])
        if self.wine:
            self._build_wine_card(off)
        self._build_tank_card(columns["tank"])
        self._build_prices_card(columns["prices"])
        self.wishlist_card = WishlistCard(self, columns["prices"])
        self.tool_previews = {}
        for key, kind in (("prices", TPV.BazaarPreview), ("tank", TPV.TankPreview)):     # (their right half)
            right = tk.Frame(columns[key].master, bg=T.BG)
            right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
            self.tool_previews[key] = kind(self, right)
        body = self._section(off, "Multiple monitors", "By default, a client’s overlays are visible only while its "
                                                  "game window is in the foreground.")
        self.v_all_clients = tk.BooleanVar(value=self.settings["overlays_all_clients"])
        ttk.Checkbutton(body, text="Show overlays for all clients whenever any game window is in the foreground",
                        style="Card.TCheckbutton", variable=self.v_all_clients,
                        command=self._toggle_all_clients).grid(row=2, column=0, sticky="w", pady=(6, 0))
        T.paragraph(body, "Designed for a two-monitor setup with one game client on each display. A client’s "
                          "overlays are hidden when its game window is minimized or mostly obscured by another "
                          "window (such as Discord or the other game). If the game windows overlap, one client’s "
                          "overlays may still appear over the other game. Applies to all characters.", fg="#e39b2d",
                    font=T.FONT_SMALL).grid(row=3, column=0, sticky="ew", pady=(4, 0))
        body.columnconfigure(0, weight=1)
        body = self._section(buffs_left, "Inactive buffs", None)
        T.paragraph(body, "Inactive buffs can remain visible on an overlay in a dimmed state, making it easy to "
                          "spot missing buffs. Configure this separately for each overlay:").grid(row=1, column=0, sticky="ew")
        T.paragraph(body, "Dimmed: show all inactive buffs. Hide: show none.\nReminders: show only buffs marked "
                          "under Remind in Choose Buffs, such as the Kajas you need to maintain.",
                    fg=T.TEXT).grid(row=2, column=0, sticky="ew", pady=(4, 0))
        body.columnconfigure(0, weight=1)
        self._show_overlay_tab("general")
        self._show_colors()
        self.root.after(PV.EVERY_MS, self._preview_tick)
        return page

    def _build_refresh_speed(self, body, row):
        """Refresh speed: a slider with three stops (Slow / Stable, Normal, Fast; refresh.py)."""
        box = tk.Frame(body, bg=T.CARD)
        box.grid(row=row, column=0, sticky="ew", pady=(10, 0))
        T.label(box, "Refresh speed", font=T.FONT_BOLD).grid(row=0, column=0, columnspan=3, sticky="w")
        names = REFRESH.NAMES
        now = REFRESH.apply(self.settings.get("refresh_speed"))
        self.v_refresh = tk.DoubleVar(value=names.index(now))
        scale = ttk.Scale(box, from_=0, to=len(names) - 1, orient="horizontal", variable=self.v_refresh,
                          command=lambda _: self._set_refresh_speed(snap=False))
        scale.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        scale.bind("<ButtonRelease-1>", lambda e: self._set_refresh_speed(snap=True))
        for i, name in enumerate(names):
            T.label(box, REFRESH.LABELS[name], fg=T.MUTED, font=T.FONT_SMALL).grid(
                row=2, column=i, sticky=("w", "", "e")[i])
            box.columnconfigure(i, weight=1)
        self.refresh_note = T.label(box, REFRESH.NOTES[now], fg=T.FAINT, font=T.FONT_SMALL, wraplength=320,
                                    justify="left")
        self.refresh_note.grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 0))

    def _set_refresh_speed(self, snap):
        """The slider moved (snap: let go, so it sits on its stop): the speed from now on, kept."""
        names = REFRESH.NAMES
        name = names[max(0, min(len(names) - 1, round(self.v_refresh.get())))]
        if snap:
            self.v_refresh.set(names.index(name))
        if name == self.settings.get("refresh_speed") and REFRESH.CURRENT["name"] == name:
            return
        self.settings["refresh_speed"] = REFRESH.apply(name)
        self.save_settings()
        self.refresh_note.configure(text=REFRESH.NOTES[name])
        log.info("refresh speed: %s", name)

    def _show_colors(self):
        warn, blink = LOOK.default_colors(self.settings.get("colorblind", False))
        for key, default in (("warn", warn), ("blink", blink), ("short_warn", warn), ("short_blink", blink),
                             ("marker", MARK.COLOR), *SKR.COLOURS.items()):
            swatch = self.color_swatches.get(key)
            if swatch is not None:
                swatch.configure(bg=self.settings.get(f"color_{key}") or default)

    def _pick_color(self, key):
        """The colour picker for buffs running low ("warn") or about to end ("blink"); for all
        characters."""
        from tkinter import colorchooser
        if getattr(self.color_swatches[key], "greyed", False):
            return
        current = self.color_swatches[key].cget("bg")
        title = {"warn": "Colour of buffs running low", "blink": "Colour of buffs about to end (blinking)",
                 "short_warn": "Colour of short buffs and debuffs running low",
                 "short_blink": "Colour of short buffs and debuffs about to end (blinking)",
                 "marker": "Colour of the Target Marker", "weak": "Colour of skills your target is weak to",
                 "resist": "Colour of skills your target resists",
                 "null": "Colour of skills your target nulls or absorbs",
                 "reflect": "Colour of skills your target reflects"}[key]
        picked = colorchooser.askcolor(color=current, title=title, parent=self.root)[1]
        if not picked:
            return
        self.settings[f"color_{key}"] = picked
        self.save_settings()
        self.apply_overlay_look()
        self._show_colors()
        self._draw_preview()

    def _default_colors(self, which="blink"):
        """The default colours back: the long buffs' (Buff list tab), or with "short_blink" the
        short buffs' and debuffs' (Rotation bar tab); or one of its own (the Target Marker's, Skill
        Colours')."""
        if getattr(self.color_swatches.get(which), "greyed", False):
            return
        prefix = "short_" if which.startswith("short") else ""
        for key in (which,) if which == "marker" or which in SKR.COLOURS else (f"{prefix}warn", f"{prefix}blink"):
            self.settings[f"color_{key}"] = ""
        self.save_settings()
        self.apply_overlay_look()
        self._show_colors()
        self._draw_preview()

    # ------------------------------------------------------------ the rotation bar's skill cooldowns

    def _build_cooldowns_card(self, parent):
        body = self._section(parent, "Skill cooldowns",
                             "Tracked skills appear in their own row on the Rotation Bar, with a countdown to "
                             "when each skill is ready again. The timer uses the game’s cooldown value, "
                             "including your cooldown reduction.")
        var = tk.BooleanVar()
        ttk.Checkbutton(body, text="Enable skill cooldowns on the rotation bar", style="Card.TCheckbutton",
                        variable=var, command=lambda: self._save_overlay("cooldown_enabled")).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=2)
        self.ov_vars["cooldown_enabled"] = ("check", var)
        style = ttk.Style(self.root)
        style.configure("Cooldowns.Treeview", rowheight=24)
        self.cd_list = ttk.Treeview(body, show="tree", height=5, selectmode="browse", style="Cooldowns.Treeview")
        self.cd_list.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        self.cd_list.bind("<Double-1>", lambda e: self._remove_cooldown())
        side = tk.Frame(body, bg=T.CARD)
        side.grid(row=3, column=1, sticky="n", padx=(8, 0), pady=(6, 0))
        from . import skill_picker
        for text, command in (("Add Skills…", lambda: skill_picker.open_picker(self)),
                              ("Remove", self._remove_cooldown), ("Up", lambda: self._move_cooldown(-1)),
                              ("Down", lambda: self._move_cooldown(1))):
            b = ttk.Button(side, text=text, style="Small.TButton", command=command, width=11)
            b.pack(pady=2)
            if text == "Add Skills…":   # (the skills are read from the logged-in character)
                T.guard(b, self._why_not_add_skills)
        T.paragraph(body, "A skill’s full cooldown is learned the first time you use it while the app is "
                          "running. Until then, the icon shows no cooldown sweep. Log in with this character "
                          "to add skills.",
                    fg=T.FAINT, font=T.FONT_SMALL).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        body.columnconfigure(0, weight=1)
        self.enable_groups["cooldown_enabled"] = self._below(body, 2)
        self.cd_images = []

    def _fill_cooldowns(self):
        lst = getattr(self, "cd_list", None)
        if lst is None:
            return
        lst.delete(*lst.get_children())
        self.cd_images = []
        if not self.current:
            return
        client = self._client_of(self.current)
        for n in self.char_settings(self.current).get("cooldown_skills") or []:
            known = self.cooldowns.names.get(n)
            if client is not None and getattr(client, "switches", None) is not None and CD.addresses(client.switches):
                name, icon = CD.name_of(self, client, n), CD.icon_of(client, n)
            else:
                name, icon = known if known else (f"Skill {n}", 0)
            image = self.skill_icon(icon, 20)
            self.cd_images.append(image)
            full = self.cooldowns.full.get(n)
            lst.insert("", "end", iid=f"cd{n}", text=f"  {name}" + (f"   ({full:.0f} s)" if full else ""),
                       image=image)

    def cooldowns_changed(self):
        self._fill_cooldowns()
        self._draw_preview()

    def _remove_cooldown(self):
        pick = self.cd_list.selection()
        if not pick or not self.current:
            return
        skills = self.char_settings(self.current).get("cooldown_skills") or []
        n = int(pick[0][2:])
        if n in skills:
            skills.remove(n)
            self.save_settings()
            self.cooldowns_changed()

    def _move_cooldown(self, step):
        pick = self.cd_list.selection()
        if not pick or not self.current:
            return
        skills = self.char_settings(self.current).get("cooldown_skills") or []
        n = int(pick[0][2:])
        i = skills.index(n) if n in skills else -1
        if 0 <= i and 0 <= i + step < len(skills):
            skills[i], skills[i + step] = skills[i + step], skills[i]
            self.save_settings()
            self.cooldowns_changed()
            self.cd_list.selection_set(f"cd{n}")

    def _show_overlay_tab(self, key):
        if not PG.overlay_tab_on(self, key):
            key = "general"                       # (its plugin is off: plugins.py)
        self.ov_tab = key
        for k, b in self.ov_tab_buttons.items():
            b.configure(bg=T.ACCENT_SOFT if k == key else T.BG, fg=T.TEXT if k == key else T.MUTED)
        for k, page in self.ov_pages.items():
            if k == key:
                page.pack(fill="both", expand=True)
            else:
                page.pack_forget()
        self._draw_preview()

    def _draw_preview(self):
        """The shown overlay tab's preview, drawn again (after a change, and while it shows)."""
        canvas = self.preview_canvases.get(self.ov_tab)
        if canvas is None:
            return
        try:
            self.previews.draw(self.ov_tab, canvas)
        except Exception:
            log.exception("the %s preview can't be drawn", self.ov_tab)

    def _preview_tick(self):
        if self.closing:
            return
        try:
            if self.tab == "overlays" and self.root.state() not in ("withdrawn", "iconic"):
                self._draw_preview()
        finally:
            self.root.after(PV.EVERY_MS, self._preview_tick)

    def _load_overlay_form(self, s):
        for key, (kind, var) in self.ov_vars.items():
            if kind == "mode":
                var.set(OFF_MODES[s[key]])
            elif kind == "choice":
                var.set(CHOICES[key][s[key]])
            else:
                var.set(s[key] if kind == "check" else str(s[key]))
        client = self._client_of(self.current)
        self.v_unlocked.set(bool(client and client.buffs and client.buffs.unlocked))
        self._fill_cooldowns()
        self._apply_enabled()

    def _save_overlay(self, key):
        if not self.current:
            return
        s = self.char_settings(self.current)
        kind, var = self.ov_vars[key]
        if kind == "check":
            s[key] = bool(var.get())
        elif kind == "mode":
            s[key] = self._mode_keys.get(var.get(), "all")
        elif kind == "choice":
            s[key] = next((k for k, v in CHOICES[key].items() if v == var.get()), s[key])
        else:
            s[key] = _clean(key, number(var.get(), s[key], units=False, zero=key in ZERO_OK))
            var.set(str(s[key]))
        self.save_settings()
        self._refresh_view()
        if key in self.enable_groups:
            self._apply_enabled()
        if key in ("buff_warn_minutes", "buff_critical_seconds"):
            self._show_sounds()          # the "when" text follows the red threshold
        self._draw_preview()

    # ------------------------------------------------------------ clicks outside the overlays

    def _cast_tick(self):
        """About 30 times a second (the Refresh speed's: refresh.py), for each target frame that
        shows: its cast (one small read), so a short cast shows from its start; and every second
        time a new target (a read of its own), not at the next read of the game (up to half a
        second later)."""
        if self.closing:
            return
        self._target_turn = look_for_target = not getattr(self, "_target_turn", False)
        try:
            for client in (list(self.clients.values()) if PG.on(self, "combat") else ()):
                try:            # one client's failing must not stop the others'
                    watch_cast(self, client, look_for_target)
                except Exception:
                    log.exception("%s: watching the target's cast failed", client.label())
        finally:
            if not self.closing:
                self.root.after(REFRESH.get("cast_ms"), self._cast_tick)

    def _marker_tick(self):
        """The Target Marker of each client, to where its target is now (overlays/marker.py): with every
        picture of the game while there is one to follow, else a few times a second."""
        if self.closing:
            return
        wait = MARKER_IDLE_MS
        try:
            if self._follow_targets():
                wait = REFRESH.get("marker_ms")
        finally:
            if not self.closing:
                self.root.after(wait, self._marker_tick)

    def _follow_targets(self):
        """Move each client's Target Marker, and its arrow to the last enemies; whether there is one to follow."""
        following = False
        try:
            for client in list(self.clients.values()):
                for plugin, name in (("marker", "marker"), ("enemies", "room_arrow")):
                    marker = getattr(client.buffs, name, None) if PG.on(self, plugin) else None
                    if marker is not None and marker.follow():
                        following = True
        except Exception:
            log.exception("the Target Marker failed")
        self.followed = (time.monotonic(), following)
        return following

    def marker_turn(self):
        """Between two parts of an update (poll, BuffOverlay._show_all): the Target Marker's turn, if it
        is following a target and due. Without it, it would stand still until the whole update is done."""
        at, following = getattr(self, "followed", (0.0, False))
        if following and not self.closing and time.monotonic() - at >= REFRESH.get("marker_ms") / 1000:
            self._follow_targets()

    def _enemies_tick(self):
        """Every ENEMIES_MS: the callouts, the death recap and the enemies left in the room, one after the
        other, so that one reading of the enemies serves all (enemies.py)."""
        if self.closing:
            return
        now = time.monotonic()
        try:
            self._callouts_look(now)
            self._recap_look(now)
            self._rooms_look(now)
        finally:
            if not self.closing:
                self.root.after(ENEMIES_MS, self._enemies_tick)

    def _seen_lately_open(self):
        """Whether the Callouts page is being looked at: its Seen lately lists every cast around."""
        page = self.__dict__.get("callouts_page")
        try:
            return page is not None and bool(page.frame.winfo_viewable())
        except tk.TclError:
            return False

    def _callouts_look(self, now):
        """The enemies around each active client, for the callouts (callouts.py; reading only), where
        one is for that place. A new one: its sound, and its banner over the game."""
        try:
            rules = self.settings.get("callouts") or []
            # (all overlays hidden and the callouts' sounds off: nothing could come out, so no reads)
            heard = not self.overlays_hidden() or self.settings.get("callout_sounds", True)
            if PG.on(self, "alerts") and self.settings.get("callouts_on", True) and heard and \
                    any(r["on"] for r in rules):
                clients = [c for c in list(self.clients.values())
                           if c.name and self.allowed(c.name) and c.buffs is not None and c.game is not None]
                if clients:
                    for alert in self.callouts.look(clients, rules, self.casts.book, self.casts.learned, now,
                                                    names=self.__dict__.get("zone_names"),
                                                    all_casts=self._seen_lately_open()):
                        log.info("callout: %s (%s)", alert.title, alert.line)
                        self.fire_callout(alert)
                    if self.callouts.cost > 0.05:
                        log.debug("callouts: a look took %.0f ms", self.callouts.cost * 1000)
        except Exception:
            log.exception("callouts failed")

    def _recap_look(self, now):
        """Each logged-in client's HP and what landed on it (death_recap.py; reading only). A death:
        its recap over the game."""
        try:
            # (all overlays hidden: the recap couldn't show, so nothing is read)
            off = self.overlays_hidden() or not PG.on(self, "recap")     # (plugins.py)
            for client in ([] if off else list(self.clients.values())):
                ov = client.buffs
                if not client.name or not self.allowed(client.name) or ov is None or \
                        not self.char_settings(client.name).get("recap_enabled", True):
                    continue
                if not self.callouts.names_ready(client):
                    continue                  # (the demon list is being read in the background)
                recorder = getattr(client, "death_recorder", None)
                if recorder is None:
                    recorder = client.death_recorder = DR.Recorder()
                had = recorder.recap is not None
                self.casts.book.load(getattr(self.icons, "game_dir", None))
                try:
                    looked = recorder.look(client, self.casts.book, now)
                except M.ReadFailed as e:     # (the client closing, a read the game moved under: next time)
                    log.debug("%s: death recap not read: %s", client.label(), e)
                    continue
                except Exception:             # (one game's odd read: the others still tick; logged once)
                    if not getattr(recorder, "failed_once", False):
                        recorder.failed_once = True
                        log.exception("%s: the death recap failed", client.label())
                    continue
                if looked is not None or (had and recorder.recap is None):
                    ov.recap.show()
        except Exception:
            log.exception("the death recap failed")

    def _rooms_look(self, now):
        """In a dungeon: the enemies left in each client's room and where it is in the dungeon's guide
        (rooms.py; reading only), for the Enemy Tracker overlays and the Dungeon Guide."""
        try:
            guide = PG.on(self, "guide") and self.settings.get("dungeon_guide", True)
            for client in ([] if self.overlays_hidden() else list(self.clients.values())):
                if not client.name or not self.allowed(client.name) or client.buffs is None or client.game is None:
                    continue
                s = self.char_settings(client.name)
                counts = PG.on(self, "enemies") and any(
                    s.get(k, True) for k in ("enemies_left_enabled", "room_map_enabled", "room_arrow_enabled"))
                if not (guide or counts) or not self.callouts.names_ready(client):
                    continue
                here = ROOMS.here(self, client)
                try:
                    here.look(now)
                except Exception as e:        # (a loading screen, a read the game moved under: next time)
                    key = f"{type(e).__name__}: {e}"
                    if key != getattr(here, "failed", None):
                        here.failed = key
                        log.debug("%s: the room was not read: %s", client.label(), key)
        except Exception:
            log.exception("the enemies left failed")

    def fire_callout(self, alert):
        """A callout: its sound, and its banner on each active client's overlays (shown where the
        game is in front and the overlays show). Whether a banner shows now."""
        rule = alert.rule
        if (rule.get("sound") or rule.get("file")) and self.settings.get("callout_sounds", True):
            sounds.play(rule.get("sound") or "alarm", rule.get("file") or "", even_muted=True)
        shown = False
        for client in list(self.clients.values()):
            ov = client.buffs
            banner = getattr(ov, "callouts", None)
            if banner is None or not client.name or not self.allowed(client.name):
                continue
            if alert.kind == "near" and alert.client is not None and alert.client is not client:
                continue                         # (you're close to it there, not here)
            banner.add(alert)
            try:
                if ov.game_shown() and not ov.talking and not self.overlays_hidden():
                    banner.show()
                    shown = shown or banner.visible
            except Exception as e:
                log.debug("callout banner: %s", e)
        return shown

    def watch_clicks(self):
        """A click anywhere outside an overlay's gear or quick settings closes the quick settings,
        and a click into the game locks its unlocked overlays (the mouse buttons are looked at;
        nothing is intercepted)."""
        try:
            user32 = ctypes.windll.user32
            down = any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02))   # left, right
            x, y = self.root.winfo_pointerxy()
            if not down:          # (not mid-click or mid-drag: what takes the click stays put)
                for client in list(self.clients.values()):
                    if client.buffs:      # an overlay takes clicks while the cursor is on its buttons
                        client.buffs.follow_pointer(x, y)
            if down and not self.mouse_down:
                under = user32.GetAncestor(user32.WindowFromPoint(ctypes.wintypes.POINT(x, y)), 2)  # GA_ROOT
                for client in list(self.clients.values()):
                    if client.buffs:
                        client.buffs.outside_click(x, y, under)
            self.mouse_down = down
        except Exception:
            log.exception("watching clicks failed")
        finally:
            if not self.closing:
                self.root.after(CLICK_MS, self.watch_clicks)

    # ------------------------------------------------------------ sounds

    def _play(self, kind):
        sounds.play(kind, self.char_settings(self.current)[f"sound_{kind}"])

    def _choose_sound(self, kind):
        path = filedialog.askopenfilename(
            parent=self.root, title=f"Sound for '{'running low' if kind == 'low' else 'ended'}'",
            filetypes=[("WAV sound", "*.wav")])
        if not path:
            return
        problem = sounds.check(path)
        if problem:
            PROBLEMS.bad_sound(self, problem)
            return
        self.char_settings(self.current)[f"sound_{kind}"] = path
        self.save_settings()
        self._show_sounds()
        self._play(kind)

    def _default_sound(self, kind):
        self.char_settings(self.current)[f"sound_{kind}"] = ""
        self.save_settings()
        self._show_sounds()

    def _show_sounds(self):
        s = self.char_settings(self.current)
        for kind in ("low", "ended"):
            path = s[f"sound_{kind}"]
            if not path:
                name = "Default chime"
            elif os.path.isfile(path):
                name = os.path.basename(path)
            else:
                name = "File not found. Using the default chime."
            self.sound_names[kind].configure(text=name)
        self.sound_when.configure(text=(
            f"“Running low” plays once when a tracked buff drops below {s['buff_critical_seconds']} seconds and "
            "turns red. “Ended” plays once when a tracked buff runs out. Buffs that are not active when the "
            "app starts do not play a sound."))

    def _open_picker(self):
        if self.current:
            self.open_picker(self.current)

    def open_picker(self, name):
        """The buff picker for `name`, in front; one that is open already (its changes are saved
        as they are made) closes first."""
        if self.picker is not None:
            try:
                self.picker.top.destroy()
            except tk.TclError:
                pass
        self.picker = BuffPicker(self, name, on_change=self._refresh_view)
        bring_to_front(self.picker.top)

    def open_classes(self, name):
        """The class picker for `name`; one at a time."""
        if self.class_picker is not None:
            self.class_picker.top.lift()
            return
        if name != self.current:
            self._select(name)
        if self.tour is not None:
            self.tour.end(seen=False)          # (the class comes first: the tour shows again after it)
        self.class_picker = ClassPicker(self, name, on_done=self._classes_done)

    def _classes_done(self):
        self.class_picker = None
        self._refresh_view()
        self._onboard()            # another new character may be waiting
        if self.class_picker is None and self.tour is None and (
                WN.due(self.settings) or self.settings.get(PG.DUE)):
            self.root.after(800, self._whats_new)

    def _onboard(self):
        """A character that is new here: watch the starting buffs on itself, as reminders, and
        ask it for its classes, once. (Version 1.0 also put every ailment on the target's list;
        that is taken off again, once the client's status table can be read.)"""
        if self.closing:
            return
        if P.merge_settings(self.settings["new_character"]):
            self.save_settings()
        for client in list(self.clients.values()):
            if not client.name:
                continue
            if not self.allowed(client.name):
                self._no_slot(client.name)
                continue
            s = self.char_settings(client.name)
            if SL.seen(s):
                self.save_settings()
            if P.merge_settings(s):            # same-name buffs are one entry now
                self.save_settings()
            if not s["defaults_given"]:
                for sid in P.STARTING_BUFFS:
                    for key in ("buff_watch_you", "buff_show_off"):
                        if sid not in s[key]:
                            s[key].append(sid)
                s["defaults_given"] = True
                self.save_settings()
            if not s["target_cleaned"]:
                try:
                    found = set(B.ailments(client.status_table()))
                except Exception:
                    found = set()    # still loading: next scan
                if found:
                    keep = set(P.preset_watch(s["classes"], s["classes_demon"])["target"])
                    before = len(s["buff_watch_target"])
                    s["buff_watch_target"] = [sid for sid in s["buff_watch_target"] if sid not in found or sid in keep]
                    s["target_cleaned"] = True
                    self.save_settings()
                    log.info("%s: %s ailments taken off the target's list", client.name,
                             before - len(s["buff_watch_target"]))
        if self.class_picker is not None or not PG.on(self, "combat"):
            return                                # (classes are for the buffs: Combat overlays)
        for client in self.clients.values():
            if client.name and self.allowed(client.name) and not self.char_settings(client.name)["classes"]:
                self.open_classes(client.name)    # a class is required
                return

    def _no_slot(self, name):
        """`name` logged in without overlays: a locked character is only shown as locked in the
        app (its page says how to make it active); a new one with all four places taken gets the
        window that offers to free one, once a run (slots.py)."""
        if name not in self.settings["characters"] and len(self.settings["characters"]) < SL.MOST:
            self.char_settings(name)             # a free place: registered, locked (both active slots taken)
            log.info("a new character registered, locked")
            self._refresh_view()
            return
        if name in self.slots_asked or self.slots_window is not None:
            return
        self.slots_asked.add(name)
        if name in self.settings["characters"]:
            log.info("a locked character logged in")
            self._refresh_view()
            return
        log.info("a new character logged in with all places taken")
        self.slots_window = SL.SlotsWindow(self, name)

    def _ask_about_last_run(self):
        """The run before didn't end normally (crashes.py): offer a debug report with its log."""
        before = CR.previous()
        if self.closing or not before:
            return
        CR.forget_previous()
        text = (f"{APP_NAME} did not close normally last time ({before['about'] or 'the run before'}). It may "
                "have crashed or stopped responding, or the PC may have shut down.\n\nSave a debug report to "
                "your Desktop so you can send it to the developer? It contains the log of that session.")
        error = f"The run before didn't end normally: {before['about']}\n\n{before['crash_log'].strip()}"
        self._offer_crash_report(text, error)

    def _game_crashed(self, label, how):
        """A game client ended by a crash: said once a run, with a debug report offered."""
        if self.closing or getattr(self, "game_crash_asked", False):
            return
        self.game_crash_asked = True
        text = (f"The game client {label} {how}.\n\nThe details were saved to the log. Save a debug report to "
                "your Desktop so you can send it to the developer? It shows what the app was doing at the "
                "time.")
        self._offer_crash_report(text, f"Game client {label} {how}")

    def _offer_crash_report(self, text, error):
        if not messagebox.askyesno(APP_NAME, text, icon="warning", parent=self.root):
            return
        try:
            debug.show_in_folder(debug.save_report(self, error=error))
        except debug.NameLeft:
            PROBLEMS.error(self, "The report could not be saved", "A character name could not be removed from the "
                                                            "report. Reports never include character names.",
                           "Use Create Debug Report under Settings instead.")
        except Exception:
            log.exception("debug report failed")
            PROBLEMS.error(self, "The report could not be saved", "An error occurred while the file was being written.",
                           "Try Create Debug Report under Settings instead.")

    def _ask_slots_at_start(self):
        """Settings from before with more characters than places: ask to delete down to four."""
        if self.closing or self.slots_window is not None:
            return
        if len(self.settings["characters"]) > SL.MOST:
            self.slots_asked |= set(self.settings["characters"])
            self.slots_window = SL.SlotsWindow(self)

    # ------------------------------------------------------------ status names

    def remember_table(self, table):
        if len(table) != len(self.table) or table.keys() != self.table.keys():
            B.save_table_cache(table)
        self.table = table

    def icon_for(self, sid, size=17, grey=False):
        """The game's icon for status `sid` (blank if unknown), `size` pixels square."""
        image = self.icons.for_status(self.status_table().get(sid))
        if size == image.width() and not grey:
            return image
        return self.icons.sized(image, size, grey)

    def item_icon(self, number, size=17):
        """The game's icon for an item, `size` pixels square (None if it has none)."""
        return self.icons.item(number, size)

    def game_picture(self, name, size=17):
        """The game's picture named `name` ("icon_D3_08_007a"), `size` pixels square, or None."""
        return self.icons.named(name, size)

    def skill_icon(self, number, size=17):
        """The game's icon for a skill (a switch skill's), `size` pixels square (blank if unknown)."""
        return self.icons.skill(number, size)

    def status_table(self):
        for client in self.clients.values():
            try:
                return client.status_table()
            except Exception as e:
                log.debug("%s: can't read the status table: %s", client.label(), e)
        return self.table

    def is_debuff(self, sid):
        """Whether status `sid` is a debuff (drawn with a red frame)."""
        return B.is_debuff(self.status_table().get(sid))

    def active_effects(self):
        """Status IDs active on any open client's character or partner."""
        active = set()
        for client in self.clients.values():
            try:
                active |= {P.canonical(sid) for sid in client.game.character_effects().get("effects", {})}
                if client.game.partner:
                    active |= {P.canonical(sid) for sid in client.game.partner_data().get("effects", {})}
            except Exception:
                pass
        return active

    # ------------------------------------------------------------ clients

    def scan(self):
        """Notice clients that opened or closed."""
        try:
            pids = set(M.client_pids())
        except Exception as e:
            log.debug("client scan failed: %s", e)
            pids = set(self.clients)
        if len(pids) > SL.SLOTS and not getattr(self, "third_warned", False):
            self.third_warned = True             # (once a run)
            log.info("%s game clients are open", len(pids))
            self.root.after_idle(lambda: PROBLEMS.error(
                self, "Three game clients are open", SL.THIRD_CLIENT.split(". ", 1)[-1],
                "Close one of them. The app works with two characters at a time."))
        for pid in pids - set(self.clients):
            try:
                self.clients[pid] = Client(self, pid)
                exe = process_path(pid)
                if exe and not self.icons.game_dir:
                    self.icons.load(os.path.dirname(exe))
                log.info("watching client pid %s", pid)
            except Exception as e:      # e.g. a client still starting up
                log.debug("can't attach to pid %s yet: %s", pid, e)
        for pid in list(self.clients):
            client = self.clients[pid]
            alive = pid in pids and client.alive()
            if alive and self.busy is not client:
                client.refresh()
            if not alive and self.busy is not client:   # a running repair ends with an error
                crashed, how = CR.how_it_ended(CR.exit_code(getattr(client, "process", None)))
                label = client.label()
                client.close()
                del self.clients[pid]
                if crashed:
                    log.warning("client pid %s (%s) %s", pid, label, how)
                    CR.note(f"game client {label} {how}")
                    self.root.after_idle(lambda: self._game_crashed(label, how))
                else:
                    log.info("client pid %s %s", pid, how)
        try:
            self._onboard()
        except Exception:
            log.exception("can't show the class picker")
        if not self.closing:
            self.root.after(SCAN_MS, self.scan)

    def poll(self):
        started = time.perf_counter()
        CR.still_alive()                   # (stuck for a minute: crash.log says where)
        closing = self.closing
        if time.monotonic() - getattr(self, "guards_at", 0.0) >= GUARDS_EVERY:
            self.guards_at = time.monotonic()
            try:
                T.update_guards()          # (greyed-out buttons: ready.py's reasons, now)
            except Exception:
                log.debug("guards failed", exc_info=True)
        try:
            self.item_guard.tick()           # (first: the item-loss guard)
        except Exception:
            log.exception("the item-loss guard's window failed")
        try:
            while not self.update_events.empty():
                self._update_event(*self.update_events.get())
            if self.closing and not closing:     # (an update just restarted the app: its windows are gone)
                return
            hotkeys = getattr(self, "hotkeys", None)
            if getattr(self, "hotkey_listening", None) is not None and self.game_in_front():
                self._cancel_hotkey_listening()  # (back in the game: Set gives up, the hotkeys work again)
            if hotkeys is not None and self.settings.get("hotkeys_on") and \
                    getattr(self, "hotkey_listening", None) is None and \
                    self.game_in_front() != getattr(self, "hotkeys_live", None):
                self._apply_hotkeys()            # (registered only while a game window is in front)
            while hotkeys is not None and not hotkeys.events.empty():     # the app's own hotkeys
                self._hotkey(hotkeys.events.get())
            try:
                from .winutil import toplevel_hwnd
                if in_front(toplevel_hwnd(self.root)):
                    self.front_at = time.monotonic()      # (toggle_window: was it in front?)
            except Exception:
                pass
            while self.tray and not self.tray.events.empty():     # clicks on the tray icon
                action = self.tray.events.get()
                {"open": self.show_window, "toggle": self.toggle_window, "quit": self.quit,
                 "overlays": lambda: self._set_overlays(not self.settings["overlays_on"])}[action]()
                if self.closing:                # quit from the tray: everything is gone already
                    return
            while not self.events.empty():
                self.handle(*self.events.get())
            for client in list(self.clients.values()):
                if client.name and not self.allowed(client.name):
                    client.repair.hide()        # no character slot: no overlays (slots.py)
                    client.buffs._hide()
                    for part in (getattr(client, "tank", None), getattr(client, "prices", None),
                                 getattr(client, "depot", None), getattr(client, "store", None),
                                 getattr(client, "picture", None), getattr(client, "stall_prices", None),
                                 getattr(client, "hover_price", None), getattr(client, "fusion", None),
                                 getattr(client, "lookup", None), getattr(client, "hover_slots", None)):
                        if part:
                            part.hide()
                    continue
                repair = client.repair.follow
                no_button = bool(client.name) and not self.char_settings(client.name).get("repair_button", True)
                no_button = no_button or not PG.on(self, "gear")       # (the Gear plugin off: plugins.py)
                if (self.overlays_hidden() or no_button) and self.busy is not client:
                    repair = client.repair.hide          # (all overlays off; Repair tab: no Repair All button)
                extras = tuple(part.tick for part in (getattr(client, "tank", None), getattr(client, "prices", None),
                                                      getattr(client, "depot", None), getattr(client, "store", None),
                                                      getattr(client, "picture", None),
                                                      getattr(client, "stall_prices", None),
                                                      getattr(client, "hover_price", None),
                                                      getattr(client, "fusion", None),
                                                      getattr(client, "lookup", None),
                                                      getattr(client, "hover_slots", None))
                               if part)
                for update in (repair, client.buffs.tick) + extras:
                    try:            # one overlay failing must not stop the others
                        update()
                    except Exception:
                        log.exception("%s: overlay update failed", client.label())
                    self.marker_turn()
            if time.monotonic() - self.portrait_at >= 1.0:
                self.portrait_at = time.monotonic()
                self._look_at_characters()
                try:
                    if PG.on(self, "bazaar"):
                        self.wishlist.tick()     # (new listings of wished-for items; wishlist.py)
                except Exception:
                    log.exception("the wishlist failed")
                if self.tab == "runs" and getattr(self, "runs_page", None) is not None:
                    try:
                        self.runs_page.refresh()     # (a run going: its clock)
                    except Exception:
                        log.debug("the run log page failed", exc_info=True)
        finally:
            if not self.closing:
                self.root.after(next_poll(time.perf_counter() - started), self.poll)

    def _look_at_characters(self):
        """Once a second: each character's level, and its picture when the game's Information
        window shows it (reading only)."""
        for client in list(self.clients.values()):
            if not client.name or not self.allowed(client.name):
                continue
            try:
                lv = world.level(client)
                s = self.char_settings(client.name)
                if lv and s.get("level") != lv:
                    s["level"] = lv
                    self.save_settings()
                    if client.name == self.current:
                        self.dashboard.refresh()
                self.portraits.look(client)
                self.demons.look(client, about=lambda c=client: self._summoned(c))
            except Exception:
                log.exception("%s: looking at the character failed", client.label())
        if self.class_picker is not None and not self.class_picker.top.winfo_exists():
            self.class_picker = None             # gone without Apply (it can't be closed): ask again
        if self.class_picker is None and PG.on(self, "combat"):
            for client in self.clients.values():
                if client.name and self.allowed(client.name) and not self.char_settings(client.name)["classes"]:
                    self.open_classes(client.name)
                    break

    def _pick_theme(self):
        self.settings["dashboard_theme"] = DB.theme_key(self.v_theme.get())
        self.save_settings()
        self.dashboard.refresh(force=True)
        self.apply_overlay_look()

    def _pick_layout(self):
        self.settings["dashboard_layout"] = LY.key_of(self.v_layout.get())
        self.save_settings()
        self.dashboard.refresh(force=True)

    # ------------------------------------------------------------ all overlays; notifications

    def overlays_hidden(self):
        """Whether all overlays are switched off (General tab, the tray icon's menu)."""
        return not self.settings.get("overlays_on", True)

    def _set_overlays(self, on):
        self.settings["overlays_on"] = bool(on)
        self.save_settings()
        if hasattr(self, "v_overlays_on"):
            self.v_overlays_on.set(bool(on))
        if self.tray:
            self.tray.overlays_on = bool(on)

    # ------------------------------------------------------------ the app's hotkeys (hotkeys.py)

    def _build_hotkeys_card(self, parent):
        body = self._section(parent, "Hotkeys", "These hotkeys work only while a game window is in front, and "
                                                "the game itself does not receive them. They apply to all "
                                                "characters. Hotkeys for overlays, Repair Kits, HP Focus, and "
                                                "teleports act on the character whose game window is in front.")
        self.v_hotkeys_on = tk.BooleanVar(value=self.settings.get("hotkeys_on", False))
        ttk.Checkbutton(body, text="Enable hotkeys for CLEAR-B", style="Card.TCheckbutton",
                        variable=self.v_hotkeys_on, command=self._toggle_hotkeys).grid(
            row=2, column=0, columnspan=4, sticky="w", pady=(4, 2))
        self.hotkey_labels = {}
        shown = [a for a in HK.ACTIONS if PG.hotkey_on(self, a[0])]      # (not those of plugins that are off)
        for row, (action, name, _) in enumerate(shown, start=3):
            T.label(body, name, justify="left",
                    wraplength=HOTKEY_NAME_WRAP[L.current() != L.DEFAULT]).grid(row=row, column=0, sticky="w", pady=1)
            shown = T.label(body, "", font=T.FONT_BOLD, width=12, anchor="w")
            shown.grid(row=row, column=1, sticky="w", padx=(8, 0))
            self.hotkey_labels[action] = shown
            ttk.Button(body, text="Set", style="Small.TButton",
                       command=lambda a=action: self._listen_hotkey(a)).grid(row=row, column=2, padx=(6, 0), pady=1)
            ttk.Button(body, text="Clear", style="Small.TButton",
                       command=lambda a=action: self._set_hotkey(a, None)).grid(row=row, column=3, padx=(4, 0), pady=1)
        self.hotkey_status = T.paragraph(body, "", fg=T.FAINT, font=T.FONT_SMALL)
        self.hotkey_status.grid(row=3 + len(HK.ACTIONS), column=0, columnspan=4, sticky="ew", pady=(6, 0))
        body.columnconfigure(0, weight=1)
        self.hotkey_rows = self._below(body, 2)
        self._show_hotkeys()

    def _build_wine_card(self, parent):
        """Only shown through Wine (Linux): Wine mode, on by itself."""
        body = self._section(parent, "Linux (Wine)", f"The app is running through Wine {self.wine}. Linux "
                                                     "desktops handle overlays differently from Windows.")
        self.v_wine_mode = tk.BooleanVar(value=not self.settings.get("wine_mode_off", False))
        ttk.Checkbutton(body, text="Enable Wine mode", style="Card.TCheckbutton", variable=self.v_wine_mode,
                        command=self._toggle_wine_mode).grid(row=2, column=0, sticky="w", pady=(4, 0))
        T.paragraph(body, "Overlays never block your clicks in the game. Their ⚙ buttons work only while the "
                          "overlays are unlocked. The app never switches focus between the game and its "
                          "windows: select a panel to type in it, then select the game to continue playing. If "
                          "dragging an overlay minimizes the game, which can happen in fullscreen on some "
                          "desktops, use Arrange Overlays instead. Turn Wine mode off if the overlays work as "
                          "they do on Windows.", fg=T.FAINT, font=T.FONT_SMALL).grid(
            row=3, column=0, sticky="ew", pady=(4, 0))
        body.columnconfigure(0, weight=1)

    def _toggle_wine_mode(self):
        self.settings["wine_mode_off"] = not self.v_wine_mode.get()
        self.save_settings()
        WINE["mode"] = bool(self.wine) and not self.settings["wine_mode_off"]
        log.info("Wine mode %s", "on" if WINE["mode"] else "off")

    def _build_tank_card(self, parent):
        body = self._section(parent, "Material Tank Lookup", "Adds a search box to the game’s Material Tank "
                                                             "window. Enter part of a name to see which page "
                                                             "the item is on and how many you have. This "
                                                             "feature only reads game data.")
        self.v_tank_search = tk.BooleanVar(value=self.settings.get("tank_search", True))
        ttk.Checkbutton(body, text="Enable the Material Tank search box", style="Card.TCheckbutton",
                        variable=self.v_tank_search,
                        command=lambda: self._toggle_app_option("tank_search", self.v_tank_search)).grid(
            row=2, column=0, sticky="w", pady=(4, 0))
        self.v_tank_store = tk.BooleanVar(value=self.settings.get("tank_store_button", True))
        ttk.Checkbutton(body, text="Enable the Store in Tank button", style="Card.TCheckbutton",
                        variable=self.v_tank_store,
                        command=lambda: self._toggle_app_option("tank_store_button", self.v_tank_store)).grid(
            row=3, column=0, sticky="w", pady=(4, 0))
        T.paragraph(body, "Adds a Store in Tank button below your open inventory. It lists the stacks in your "
                          "inventory that the Material Tank accepts. Select the stacks to store, and the app "
                          "double-clicks each one. Only whole stacks are stored. Do not move the mouse while it "
                          "runs. Press Escape to stop.").grid(row=4, column=0, sticky="ew", padx=(26, 0))
        body.columnconfigure(0, weight=1)

    def _build_prices_card(self, parent):
        body = self._section(parent, "Bazaar Checker",
                             "Adds a price panel beside your Bazaar Post (Comm → Bazaar Post) and beside the "
                             "Item Depository, where you open it with the price tag button on the title bar. "
                             "Buying: look up any item. Selling: search the items in your bazaar, depository "
                             "boxes, and inventory. Select Check to see an item’s price history and current "
                             "listings from new-moon-bazaars.link. This feature only reads game and bazaar "
                             "data.")
        self.v_price_check = tk.BooleanVar(value=self.settings.get("bazaar_price_check", True))
        ttk.Checkbutton(body, text="Show a price check beside the Bazaar Post", style="Card.TCheckbutton",
                        variable=self.v_price_check,
                        command=lambda: self._toggle_app_option("bazaar_price_check", self.v_price_check)).grid(
            row=2, column=0, sticky="w", pady=(4, 0))
        self.v_depot_check = tk.BooleanVar(value=self.settings.get("depository_price_check", True))
        ttk.Checkbutton(body, text="Show a price check beside the Item Depository", style="Card.TCheckbutton",
                        variable=self.v_depot_check,
                        command=lambda: self._toggle_app_option("depository_price_check", self.v_depot_check)).grid(
            row=3, column=0, sticky="w", pady=(2, 0))
        for row, (key, text) in enumerate((
                ("stall_prices", "Show prices when hovering over items in other players’ stalls"),
                ("hover_prices", "Show prices when hovering over items in your inventory, depository, and "
                                 "Material Tank")),
                start=4):
            var = tk.BooleanVar(value=self.settings.get(key, True))
            setattr(self, f"v_{key}", var)
            tick = ttk.Checkbutton(body, text=text, style="Card.TCheckbutton", variable=var,
                                   command=lambda k=key, v=var: self._toggle_app_option(k, v))
            tick.grid(row=row, column=0, sticky="w", pady=(2, 0))
            self.__dict__.setdefault("price_ticks", {})[key] = tick     # (the "This is new:" tour frames them)
        body.columnconfigure(0, weight=1)

    def _show_hotkeys(self, note=""):
        keys = self.settings.get("hotkeys") or {}
        for action, label in self.hotkey_labels.items():
            key = keys.get(action)
            label.configure(text=key[2] if key else "Not set")
        T.set_enabled(self.hotkey_rows, bool(self.settings.get("hotkeys_on")))
        self.hotkey_status.configure(text=note)

    def _apply_hotkeys(self):
        """Register the hotkeys with Windows - only while they're on and a game window is in front
        (other programs keep every key) - or none; say which it refused."""
        on = bool(self.settings.get("hotkeys_on")) and self.hotkey_listening is None
        live = on and self.game_in_front()
        self.hotkeys_live = live
        keys = {a: k for a, k in (self.settings.get("hotkeys") or {}).items() if PG.hotkey_on(self, a)}
        failed = self.hotkeys.apply(keys if live else {})
        if live or not on:
            self.hotkeys_refused = failed
        # (only those that still have a key: one set to None or changed since isn't refused)
        all_keys = self.settings.get("hotkeys") or {}
        self.hotkeys_refused = [a for a in self.hotkeys_refused if a in all_keys]
        teleports = getattr(self, "teleports", None)
        if teleports is not None and hasattr(teleports, "hotkeys_changed"):
            teleports.hotkeys_changed()           # (the favourites show their hotkeys, and which are refused)
        if hasattr(self, "hotkey_status"):
            failed = self.hotkeys_refused
            self._show_hotkeys(", ".join(self.settings["hotkeys"][a][2] for a in failed) +
                               " could not be set because another program is using them. Choose different keys."
                               if failed else "")

    def favourite_hotkey(self, i):
        """The hotkey that warps to favourite `i` (0: the first): (as shown, whether another program
        has it), or None without one (or with the hotkeys off)."""
        action = f"teleport{i + 1}"
        key = (self.settings.get("hotkeys") or {}).get(action)
        if not key or not self.settings.get("hotkeys_on") or not PG.hotkey_on(self, action):
            return None
        return key[2], action in (getattr(self, "hotkeys_refused", None) or ())

    def _toggle_hotkeys(self):
        self.settings["hotkeys_on"] = bool(self.v_hotkeys_on.get())
        self.save_settings()
        self._apply_hotkeys()

    def _listen_hotkey(self, action):
        """Wait for the next key combination pressed in the app: `action`'s hotkey."""
        self._stop_hotkey_listening()
        teleports = getattr(self, "teleports", None)
        if teleports is not None and getattr(teleports, "listening", None) is not None:
            teleports.stop_listening()            # (both listen through the same binding: one at a time)
        self.hotkeys.apply({})                    # (or Windows would take the combination being set)
        self.hotkey_labels[action].configure(text="Press a key…")
        self.hotkey_status.configure(text="Press Shift, Ctrl, or Alt together with another key, or press an F "
                                          "key. Press Escape to cancel.", fg=T.TEXT)
        binding = self.root.bind_all("<KeyPress>", lambda e: self._hotkey_pressed(action, e), add="+")
        self.hotkey_listening = (action, binding)
        self.hotkey_timeout = self.root.after(HOTKEY_LISTEN_MS, lambda: self._cancel_hotkey_listening(fired=True))

    def _stop_hotkey_listening(self):
        if getattr(self, "hotkey_timeout", None) is not None:
            try:
                self.root.after_cancel(self.hotkey_timeout)
            except Exception:
                pass
            self.hotkey_timeout = None
        if self.hotkey_listening is not None:
            self.root.unbind_all("<KeyPress>")
            self.hotkey_listening = None

    def _cancel_hotkey_listening(self, fired=False):
        """Set gave up (no key in time, another tab, the game in front): the old keys as they were."""
        if fired:
            self.hotkey_timeout = None            # (its own timer: nothing left to cancel)
        if getattr(self, "hotkey_listening", None) is None:
            return
        self._stop_hotkey_listening()
        if hasattr(self, "hotkey_status"):
            self._show_hotkeys()
        self._apply_hotkeys()

    def _hotkey_pressed(self, action, e):
        from .teleport.page import MODIFIERS, key_label
        if e.keysym in MODIFIERS:
            return "break"
        self._stop_hotkey_listening()
        if e.keysym == "Escape":
            self._show_hotkeys()
            self._apply_hotkeys()
            return "break"
        key = HK.combination(e.state, getattr(e, "keycode", 0) or 0, key_label(e.keysym))
        if key is None:
            self._show_hotkeys(f"{key_label(e.keysym)} cannot be used on its own because the game needs it. "
                               "Combine it with Shift, Ctrl, or Alt.")
            self.hotkey_status.configure(fg=T.RED)
            self._apply_hotkeys()
            return "break"
        self._set_hotkey(action, key)
        return "break"

    def _set_hotkey(self, action, key):
        keys = self.settings.setdefault("hotkeys", {})
        if key is None:
            keys.pop(action, None)
        else:
            # one combination, one action - but a hidden one's (its plugin off) isn't taken from it
            # unasked: its key stays for when the plugin is on again
            hidden = [o for o, k in keys.items() if o != action and k[:2] == key[:2] and not PG.hotkey_on(self, o)]
            if hidden:
                what = next((text for a, text, _ in HK.ACTIONS if a == hidden[0]), hidden[0])
                self._show_hotkeys(f"{key[2]} is already used by “{what}” (its plugin is off). Pick another "
                                   "combination, or turn that plugin on and change it there.")
                self.hotkey_status.configure(fg=T.RED)
                self._apply_hotkeys_quietly()
                return
            for other, k in list(keys.items()):       # one combination, one action
                if other != action and k[:2] == key[:2]:
                    keys.pop(other)
            keys[action] = key
        self.hotkeys_refused = [a for a in self.hotkeys_refused if a != action]   # (asked again below)
        self.save_settings()
        self._show_hotkeys()
        self._apply_hotkeys()

    def _apply_hotkeys_quietly(self):
        """The hotkeys registered again, keeping the note shown (_apply_hotkeys would replace it)."""
        note, fg = self.hotkey_status.cget("text"), self.hotkey_status.cget("fg")
        self._apply_hotkeys()
        self.hotkey_status.configure(text=note, fg=fg)

    def _client_in_front(self):
        return next((c for c in list(self.clients.values())
                     if c.name and getattr(c, "hwnd", None) and in_front(c.hwnd) and self.allowed(c.name)), None)

    def _set_muted(self, on):
        self.settings["muted"] = sounds.MUTED["on"] = bool(on)
        self.save_settings()
        if hasattr(self, "v_muted"):
            self.v_muted.set(bool(on))
        if not on:
            sounds.play("low")                 # (heard: the sounds are back)

    def _hotkey(self, action):
        """A hotkey was pressed: do what it's for."""
        log.info("hotkey: %s", action)
        if not PG.hotkey_on(self, action):
            return                              # (its plugin is off: plugins.py)
        client = self._client_in_front()
        if action == "overlays":
            self._set_overlays(not self.settings.get("overlays_on", True))
        elif action == "mute":
            self._set_muted(not self.settings.get("muted", False))
        elif action == "window":
            self.toggle_window()
        elif client is None:
            return                              # (the rest act on the character in front)
        elif S.items_at_risk() and (action == "kits" or action.startswith(("gearset", "teleport"))):
            log.warning("hotkey %s refused: %s", action, S.LOSS_MESSAGE)
            sounds.play("failed")
        elif action == "unlock" and client.buffs:
            client.buffs.set_unlocked(not client.buffs.unlocked)
        elif action == "kits":
            self.start_kits(client, from_list=True)
        elif action == "focus" and client.buffs:
            name = client.buffs.focus.toggle()
            log.info("%s: focus target %s", client.label(), name or "cleared")
        elif action == "run" and client.buffs:
            run = client.buffs.run
            if run.run is not None:
                run.finish()
            else:
                run.start()
            if getattr(self, "runs_page", None) is not None:
                self.runs_page.refresh()
        elif action == "fusion" and getattr(client, "fusion", None) is not None:
            client.fusion.toggle()
        elif action == "lookup" and getattr(client, "lookup", None) is not None:
            client.lookup.toggle()
        elif action == "lookup_open" and getattr(client, "hover_slots", None) is not None:
            what = client.hover_slots.pointed_target()
            if what is not None and what[0] == "ticket":
                self.open_ticket(what[1])
            elif what is not None and what[0] == "analyzed":
                self.open_analyzed(client, what[1])
            elif what is not None:
                self.open_fused(client, what[1])
        elif action == "hp_focus":
            s = self.char_settings(client.name)
            s["party_focus_hp"] = not s.get("party_focus_hp", False)
            self.save_settings()
            if client.name == self.current:
                self._load_overlay_form(s)
        elif action.startswith("gearset"):
            n = int(action[len("gearset"):])
            sets = self.gear.sets_of(client.name)
            if n > len(sets) or not client.buffs:
                sounds.play("failed")
            else:
                client.buffs.gear_sets.equip(n - 1)
        elif action.startswith("teleport"):
            places = self.char_settings(client.name).get("teleport_places") or []
            n = int(action[len("teleport"):])
            place = TP.from_key(places[n - 1]) if n <= len(places) else None
            if place is None:
                sounds.play("failed")
            else:
                self.teleports.go(client, place)

    def _toggle_app_option(self, key, var):
        self.settings[key] = bool(var.get())
        self.save_settings()
        sounds.WINDOWS["on"] = bool(self.settings.get("windows_sounds"))
        if key == "windows_sounds":
            T.set_enabled([self.win_sound_rows], sounds.WINDOWS["on"])

    def _pick_windows_sound(self, kind):
        """One of Windows' sounds for buffs running low or ended: kept, and played to hear it."""
        name = self.v_win_sounds[kind].get()
        event = next((e for n, e in sounds.windows_sounds() if n == name), None)
        if event:
            self.settings[f"windows_sound_{kind}"] = sounds.WINDOWS[kind] = event
            self.save_settings()
            sounds.play_windows(event)

    def _toggle_colorblind(self):
        self.settings["colorblind"] = bool(self.v_colorblind.get())
        self.save_settings()
        self.apply_overlay_look()
        self._show_colors()                  # the default colours follow colour-blind mode

    def _toggle_tooltips(self):
        self.settings["buff_tooltips"] = bool(self.v_tooltips.get())
        self.save_settings()

    def _toggle_overlays_themed(self):
        self.settings["overlays_themed"] = bool(self.v_overlays_themed.get())
        self.save_settings()
        self.apply_overlay_look()

    def apply_overlay_look(self):
        """The overlays in the game: the Dashboard theme's look, or their own (overlays/look.py)."""
        theme = DB.THEMES.get(self.settings["dashboard_theme"]) if self.settings["overlays_themed"] else None
        LOOK.apply(theme, colorblind=self.settings.get("colorblind", False),
                   warn=self.settings.get("color_warn") or None, blink=self.settings.get("color_blink") or None,
                   short_warn=self.settings.get("color_short_warn") or None,
                   short_blink=self.settings.get("color_short_blink") or None)

    def _portrait_saved(self, name):
        if self.portrait_asked == name:
            self.portrait_asked = None
        if self.portrait_missed == name:
            self.portrait_missed = None
        if name == self.current:
            self.dashboard.refresh(force=True)

    def _summoned(self, client):
        """{"name", "level", "family"} of `client`'s summoned demon, for its recording ({} without one)."""
        partner = client.partner()
        if not partner:
            return {}
        about = {"name": partner[0], "level": partner[1]}
        try:
            from . import digitalize as DG
            demon = DG.Demons.of(client.reads, client.game.partner_data()["type"])
            if demon:
                about["family"] = DG.family_name(DG.load(), demon["family"])
        except Exception:
            pass
        return about

    def _demon_saved(self, name):
        if self.demon_asked == name:
            self.demon_asked = None
        if self.demon_missed == name:
            self.demon_missed = None
        if name == self.current:
            self.dashboard.refresh(force=True)

    def ask_demon(self):
        """The dashboard's Record demon: tells the player what to open; the recording is taken
        once the demon's Information window shows its Status tab (portrait.py). Nothing is
        clicked in the game."""
        name = self.current
        client = self._client_of(name) if name else None
        if client is None:
            messagebox.showinfo("Record Demon", f"{name} is not logged in. Log in with {name}, then try again.",
                                parent=self.root)
            return
        self.demons.want(client)
        self.demon_asked = name
        self.demon_missed = None
        self.dashboard.refresh(force=True)
        asked_at = time.monotonic()
        self.demon_asked_at = asked_at

        def give_up():
            if self.demon_asked == name and self.demon_asked_at == asked_at:     # still none taken
                self.demon_asked = None
                self.demon_missed = name
                self.demons.drop(client.pid)
                self.dashboard.refresh(force=True)
        self.root.after(int(DEMON_WAIT * 1000), give_up)
        messagebox.showinfo("Record Demon", f"On {name}, in the game:\n\n1. Summon the demon. The app reads its "
                                            "name, level, and family from the summoned demon.\n2. In the Demon "
                                            "List, right-click the demon and select View Information. Open the "
                                            "Status tab.\n\nThe app records the demon for 8 seconds and shows "
                                            "the smoothest loop here. Keep the Information window open until "
                                            "the recording appears.",
                            parent=self.root)

    def ask_portrait(self):
        """The dashboard's Refresh picture: tells the player what to open; a Take picture button
        then shows under the game's Information window, and the picture is taken when it is
        pressed (portrait.py, picture_button.py). Nothing is clicked in the game."""
        name = self.current
        client = self._client_of(name) if name else None
        if client is None:
            messagebox.showinfo("Refresh Picture", f"{name} is not logged in. Log in with {name}, then try again.",
                                parent=self.root)
            return
        self.portraits.wanted(client)
        self.portrait_asked = name
        self.portrait_missed = None
        self.dashboard.refresh(force=True)
        asked_at = time.monotonic()
        self.portrait_asked_at = asked_at

        def give_up():
            if self.portrait_asked == name and self.portrait_asked_at == asked_at:   # still none taken
                self.portrait_asked = None
                self.portrait_missed = name
                self.portraits.unwanted(client)
                self.dashboard.refresh(force=True)
        self.root.after(int(PORTRAIT_WAIT * 1000), give_up)
        messagebox.showinfo("Refresh Picture", f"In the game, on {name}:\n\n"
                            "1. Open Status (the Information window).\n"
                            "2. Click the VA Costume tab.\n"
                            "3. Turn your character in it with the mouse, as you'd like to be shown.\n"
                            "4. Press Take picture, the button under the window.\n\n"
                            "The picture shows here a moment later.",
                            parent=self.root)

    def view(self):
        if self.closing:
            return
        try:
            if self.root.state() not in ("withdrawn", "iconic"):    # nobody sees it in the tray
                self._refresh_view()
        except Exception:
            log.exception("window refresh failed")
        self.root.after(VIEW_MS, self.view)

    # ------------------------------------------------------------ Repair All

    def start_repair(self, client):
        if not self.allowed(client.name):
            return
        if S.items_at_risk():
            client.repair.say(S.LOSS_STOPPED, result=True)
            return
        if self.busy is not None:
            client.repair.say(f"Busy: repairing on {self.busy.label()}", result=True)
            return
        why = READY.busy(self, "repair")         # (every other tool that uses the mouse in a game)
        if why:
            client.repair.say(why, result=True)
            return
        self.busy = client
        client.repair.say("Repairing, hands off...")
        for c in self.clients.values():
            c.repair.draw()
        settings = dict(self.char_settings(client.name))
        only = None
        if settings["repair_only_low"]:          # just the pieces at or below their warning (read here, not in the run)
            tracker = getattr(client, "gear_tracker", None)
            gear = tracker.read(client) if tracker else []
            only = {g.slot for g in GR.low(gear, settings)}
            log.info("%s: Repair All, only the pieces below their warning: slots %s", client.label(), sorted(only))
        threading.Thread(target=self.work, args=(client, settings, only), daemon=True).start()

    def work(self, client, settings, only=None):
        """Runs in its own thread, with its own Game, so the overlays' reads stay independent."""
        send = lambda *event: self.events.put((client, *event))
        try:
            with S.SafeGame(G.Game(client.pid)) as g:
                g.begin_command()
                gui = I.Gui(g.m)
                inp = RB.make_input(g, notify=lambda text: send("say", text))
                spent, repaired = RB.repair_all_open(
                    g, inp, gui, settings["max_macca"],
                    progress=lambda done, total: send("say", f"Repairing {done + 1}/{total}, hands off"),
                    only=only)
                if settings["close_after"]:
                    RB.close_repair_window(g, inp, gui)
                held = KITS.kits_held(g, settings["kits_use_hyper"]) if settings["kits_after_repair"] else 0
            send("done", spent, repaired, held)
        except RB.Stop as e:
            log.error("%s: Repair All stopped: %s", client.label(), e)
            send("fail", str(e))
        except Exception as e:
            why = RB.why_stopped(e)
            if why:                              # a click given up on: the mouse moved, ...
                log.error("%s: Repair All stopped: %s (%s: %s)", client.label(), why[1], type(e).__name__, e)
                send("fail", why[1], why[0])
            else:
                log.exception("%s: Repair All crashed", client.label())
                send("fail", f"{type(e).__name__}: {e}")

    def start_kits(self, client, settings=None, from_list=False):
        """Use repair kits now: after Repair All (its question's OK), or from the durability
        list's Restore durability with Repair kits (`from_list`: its line in the game says how
        it goes). The same run either way (repair/kits.py), in its own thread."""
        if not self.allowed(client.name):
            return
        client.kits_from_list = from_list
        why = READY.kits(self, client, self.char_settings(client.name),
                      getattr(getattr(getattr(client, "buffs", None), "durability", None), "items", None))
        if why:                           # (Ctrl+K too: what the greyed-out button would say)
            self._kits_said(client, why, result=True)
            return
        settings = settings or dict(self.char_settings(client.name))
        self.busy = client
        self._kits_said(client, "Using kits, hands off...")
        for c in self.clients.values():
            c.repair.draw()
        threading.Thread(target=self.work_kits, args=(client, settings), daemon=True).start()

    def _kits_said(self, client, text, result=False):
        client.repair.say(text, result=result)
        if getattr(client, "kits_from_list", False):
            client.kits_note = (text, time.monotonic() + (KITS_NOTE_SECONDS if result else 3600))
            if result:
                client.kits_from_list = False

    def work_kits(self, client, settings):
        """Use repair kits (in its own thread, like work)."""
        send = lambda *event: self.events.put((client, *event))
        try:
            with S.SafeGame(G.Game(client.pid)) as g:
                g.begin_command()
                gui = I.Gui(g.m)
                inp = RB.make_input(g, notify=lambda text: send("say", text))
                used, why = KITS.use_kits(
                    g, inp, gui, settings["kits_most"], settings["kits_use_hyper"],
                    progress=lambda n: send("say", f"Kits: {n} used, hands off"))
            log.info("%s: repair kits: %s used, %s", client.label(), used, why)
            send("kits_done", used, why)
        except RB.Stop as e:
            log.error("%s: repair kits stopped: %s", client.label(), e)
            send("kits_fail", str(e))
        except Exception as e:
            why = RB.why_stopped(e)
            if why:
                log.error("%s: repair kits stopped: %s (%s: %s)", client.label(), why[1], type(e).__name__, e)
                send("kits_fail", why[1], why[0])
            else:
                log.exception("%s: repair kits crashed", client.label())
                send("kits_fail", f"{type(e).__name__}: {e}")

    def _ask_kits_when_closed(self, client, held, since):
        """Ask about the kits once the repair window is closed (by the run or by the user)."""
        if self.closing or self.clients.get(client.pid) is not client:
            return
        if client.repair.window_open():
            if time.monotonic() - since < ASK_KITS_WITHIN:
                self.root.after(300, lambda: self._ask_kits_when_closed(client, held, since))
            return
        self.ask_kits(client, held, dict(self.char_settings(client.name)))

    def ask_kits(self, client, held, settings):
        """The small "use repair kits now?" window: OK starts them, Cancel doesn't."""
        win = tk.Toplevel(self.root)
        win.title("Repair Kits")
        win.configure(bg=T.CARD)
        win.resizable(False, False)
        win.attributes("-topmost", True)
        T.dark_title_bar(win)
        T.label(win, "Use Repair Kits now?", font=T.FONT_HEAD).pack(anchor="w", padx=16, pady=(14, 4))
        T.label(win, fg=T.MUTED, text=(f"{client.label()} has {held} kits. Select OK to open your inventory "
                                       "and use kits until all lost durability is restored, up to the per-run "
                                       f"limit of {settings['kits_most']}. Do not move the mouse while the "
                                       "process is running." if held != 1 else
                                       f"{client.label()} has {held} kit. Select OK to open your inventory and "
                                       "use kits until all lost durability is restored, up to the per-run "
                                       f"limit of {settings['kits_most']}. Do not move the mouse while the "
                                       "process is running."), wraplength=300, justify="left").pack(
            anchor="w", padx=16)
        buttons = tk.Frame(win, bg=T.CARD)
        buttons.pack(fill="x", padx=16, pady=(12, 14))

        def answer(ok):
            win.destroy()
            if not ok:
                client.repair.say("Repair Kits not used", result=True)
                return
            self.start_kits(client, settings)

        ttk.Button(buttons, text="Cancel", style="Ghost.TButton", command=lambda: answer(False)).pack(
            side="right")
        ttk.Button(buttons, text="OK", style="Accent.TButton", command=lambda: answer(True)).pack(
            side="right", padx=(0, 6))
        win.protocol("WM_DELETE_WINDOW", lambda: answer(False))
        win.bind("<Return>", lambda e: answer(True))
        win.bind("<Escape>", lambda e: answer(False))
        win.update_idletasks()
        x, y = win.winfo_screenwidth() // 2, win.winfo_screenheight() // 2
        rect = ctypes.wintypes.RECT()
        if client.hwnd and ctypes.windll.user32.GetWindowRect(client.hwnd, ctypes.byref(rect)):
            x, y = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
        win.geometry(f"+{x - win.winfo_reqwidth() // 2}+{y - win.winfo_reqheight() // 2}")
        popups.dress(win, self)
        stay_on_top(win)
        win.update_idletasks()
        # The mouse goes to the popup, just above its buttons (not on one), so answering it
        # doesn't mean hunting for it. This moves the cursor only; nothing is clicked.
        try:
            ctypes.windll.user32.SetCursorPos(buttons.winfo_rootx() + buttons.winfo_width() // 2,
                                              buttons.winfo_rooty() - 14)
        except Exception:
            pass

    def handle(self, client, kind, *data):
        if kind == "say":
            if getattr(client, "kits_from_list", False):
                self._kits_said(client, data[0])
            else:
                client.repair.say(data[0])
            return
        self.busy = None
        if kind == "done":
            spent, repaired, held = data
            client.repair.say(f"Repaired for {RB.short_macca(spent)}" if repaired else "Nothing to repair",
                              result=True)
            log.info("%s: Repair All: %s items for %s macca", client.label(), repaired, spent)
            if held > 0:
                self._ask_kits_when_closed(client, held, time.monotonic())
        elif kind == "kits_done":
            used, why = data
            self._kits_said(client, (f"{used} kits used: {why}" if used != 1 else
                                     f"{used} kit used: {why}") if used
                            else why[:1].upper() + why[1:], result=True)
        elif getattr(client, "kits_from_list", False):
            self._kits_said(client, data[1] if len(data) > 1 else "Stopped, see overlay.log", result=True)
        else:                                    # "fail": (full reason[, short one for the button])
            client.repair.say(data[1] if len(data) > 1 else "Stopped, see overlay.log", result=True)
        if kind in ("fail", "kits_fail"):        # (and what to do about it, over the game)
            self.problems.show("kits" if kind == "kits_fail" else "repair", client, [data[0]])
        for c in self.clients.values():
            c.repair.draw()

    # ------------------------------------------------------------ run / quit

    def run(self):
        if self.settings["start_in_tray"] and self.tray and self.tray.shown and not self.show_now:
            self.root.withdraw()
        if self.show_now:
            # (restarted for the plugins or the language: back where it was)
            self._show_tab(self.show_now if isinstance(self.show_now, str) else "plugins")
        self.scan()
        self.item_guard.start()
        self.root.after(1500, self._ask_slots_at_start)
        self.root.after(2500, self._ask_about_last_run)
        if PG.on(self, "lookup"):
            self.root.after(2000, start_lookup)       # the Item Lookup's data, read on a thread (item_lookup.py)
        self.root.after(4000, self._whats_new)        # after an update: "This is new:" (whatsnew.py)
        self.root.after(REFRESH.get("poll_ms"), self.poll)
        self.root.after(VIEW_MS, self.view)
        self.root.after(CLICK_MS, self.watch_clicks)
        self.root.after(REFRESH.get("cast_ms"), self._cast_tick)
        self.root.after(ENEMIES_MS, self._enemies_tick)
        self.root.after(MARKER_IDLE_MS, self._marker_tick)
        self._apply_hotkeys()
        # At start: the update window if "Check for updates at start" is on, else only the
        # Check now button's pulse; then quietly every hour.
        self.root.after(UPDATE_CHECK_DELAY_MS,
                        lambda: self.check_updates(quiet=not self.settings["check_updates"]))
        self.root.after(UPDATE_CHECK_EVERY_MS, self._hourly_check)
        self.root.mainloop()

    def show_window(self, tour=True):
        """The window shown, in front. The first time this run (from the tray), the "This is new:"
        tour and the plugins' guides that are due; never again this run (Skip: next start), and
        never when it opens for something else (`tour` False: Ctrl+O's ticket)."""
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        if tour and not self.__dict__.get("tour_tried") and self.tour is None and \
                (WN.due(self.settings) or self.settings.get(PG.DUE)):
            self.root.after(800, self._whats_new)

    def _asking_first(self):
        """Whether a first question is open or due (a character's classes, the character places):
        the "This is new:" tour and the plugins' guides wait for it."""
        if self.class_picker is not None or self.slots_window is not None:
            return True
        if not PG.on(self, "combat"):
            return False                        # (no class is asked for then: _onboard)
        characters = self.settings["characters"]
        return any(c.name and self.allowed(c.name) and not (characters.get(c.name) or {}).get("classes")
                   for c in list(self.clients.values()))

    def _whats_new(self):
        """After an update: the "This is new:" tour, once the window shows (whatsnew.py)."""
        if self.closing:
            return
        if self._asking_first():
            self.root.after(ASK_FIRST_MS, self._whats_new)
            return
        try:
            if self.root.state() in ("withdrawn", "iconic") or not self.root.winfo_viewable():
                return                         # (in the tray: when it's opened)
            self.tour_tried = True             # (once a run: show_window)
            WN.start(self)
        except Exception:
            log.exception("the what's new tour failed")
        self.root.after(500, self._plugin_guides)       # then the guides of plugins turned on (plugins.py)

    # ------------------------------------------------------------ plugins (plugins.py)

    def _choose_plugins(self, returning):
        """Once, before the window is built: which plugins (plugins_page.FirstStart). A returning
        player finds ticked what they use; a new one a few to start with."""
        try:
            keys, known = FirstStart(self, returning).wait()
        except Exception:
            log.exception("the plugins window failed: every plugin stays on")
            return
        PG.choose(self.settings, keys, known)
        self.save_settings()

    def _plugin_guides(self, keys=None, remember=True, queued=False):
        """The guides of the plugins turned on that the player doesn't know yet (or `keys`, from a
        plugin's Show its guide), once the window shows and the "This is new:" tour is done."""
        if self.closing:
            return
        asked = keys is not None                   # (Show its guide: one waiting at a time, the last asked)
        if asked and not queued and self.__dict__.get("guide_waiting") is not None:
            self.guide_waiting = (keys, remember)
            return
        if self.tour is not None or self._asking_first():
            if asked:
                self.guide_waiting = (keys, remember)
                self.root.after(ASK_FIRST_MS, lambda: self._plugin_guides(*self.guide_waiting, queued=True))
            else:
                self.root.after(ASK_FIRST_MS, lambda: self._plugin_guides(keys, remember))
            return
        if asked:
            self.guide_waiting = None
        try:
            if self.root.state() in ("withdrawn", "iconic") or not self.root.winfo_viewable():
                return                             # (in the tray: when it's opened)
            due = keys if keys is not None else (self.settings.get(PG.DUE) or [])
            due = [k for k in PG.KEYS if k in due and PG.on(self, k) and k in PG.GUIDES]
            if due:
                tour = PluginTour(self, due, remember=remember)
                self.tour = None if tour.over else tour     # (none of its steps could be shown)
        except Exception:
            log.exception("the plugins' guide failed")

    def _stop_runs_for_exit(self, most=EXIT_WAIT):
        """Every running tool told to stop, and waited for (at most `most` seconds): a drag under
        way lets go over a game window, not wherever the pointer is when the app closes."""
        try:
            self.item_guard._stop_runs()
            if self.mixer is not None and self.mixer.busy():
                self.mixer.request_stop()
        except Exception:
            log.exception("stopping the tools before exit failed")
        end = time.monotonic() + most
        while self.why_not_restart() and time.monotonic() < end:
            try:
                self.root.update()
            except tk.TclError:
                break
            time.sleep(0.05)
        if self.why_not_restart():
            log.warning("exit: still running after %s s: %s", most, self.why_not_restart())

    def open_work(self):
        """Work in the app that a restart or exit would lose or cut off (a Guide Editor open, a
        debug recording, an update downloading), or None."""
        maker = getattr(getattr(self, "guides_page", None), "maker", None)
        try:
            if maker is not None and maker.win.winfo_exists():
                return "The Guide Editor is open"
        except tk.TclError:
            pass
        wizard = getattr(self, "debug_window", None)
        if wizard is not None and getattr(wizard, "started", None) is not None:
            return "A debug recording is running"
        if getattr(self, "dialog", None) is not None:
            return "An update is downloading"
        return None

    def why_not_restart(self):
        """Why the app can't restart now (something is under way in a game), or None."""
        if self.busy is not None:
            return f"A Repair All is running on {self.busy.label()}"
        if self.storing is not None:
            return "Store in Tank is running"
        for page, what in ((self.mixer, "Auto Mixing is running"), (self.teleports, "A warp is under way")):
            if page is not None and page.busy():
                return what
        for page, what in ((self.gear, "The Gear Swapper is changing gear"), (self.ui_fixer, "The UI Fixer is at work")):
            if page is not None and getattr(page, "running", None) is not None:
                return what
        return None

    def _pick_language(self):
        """Settings, Language: kept, and the app restarts in it (now, or at its next start)."""
        code = next((c for c, name in L.LANGS if name == self.v_language.get()), L.DEFAULT)
        if code == L.normal(self.settings.get(L.SETTING, L.DEFAULT)):
            return
        self.settings[L.SETTING] = code
        self.save_settings()
        log.info("language chosen: %s", code)
        if code == L.current():                   # (back to the language the app is in: no restart)
            self.language_note.configure(text="")
            return
        why = self.why_not_restart() or self.open_work()
        if why:
            self.language_note.configure(text=L.tr(why) + ". " + L.tr("The new language applies the next time the "
                                                                       "app starts."))
            return
        if messagebox.askyesno(APP_NAME, f"Restart the app now to use {L.NAMES[code]}?\n\nIf you select No, the "
                                         "new language is applied the next time the app starts.", parent=self.root):
            self.restart(tab="settings", what="Your language")
        else:
            self.language_note.configure(text="The new language applies the next time the app starts.")

    def apply_plugins(self, keys):
        """The Plugins tab's Apply: `keys` on, the rest off, and the app starts again. Why not, if
        it can't now."""
        why = self.why_not_restart()
        if why:
            return L.tr(why) + L.tr(": wait for it to finish.")
        work = self.open_work()
        if work:
            return L.tr(work) + L.tr(": finish it first (the app restarts to apply plugins).")
        PG.choose(self.settings, keys)
        self.save_settings()
        self.restart()
        return None

    def restart(self, tab="plugins", what="Your plugin selection"):
        """Start a new copy (it waits for this one to close, plugins.restart_command; its window shows on
        `tab`), and close."""
        command = PG.restart_command(tab=tab)
        log.info("restarting: %s", command)
        try:
            subprocess.Popen(command, close_fds=True, cwd=os.path.dirname(command[1]) if len(command) > 1 and
                             command[1].endswith(".pyw") else None,
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        except Exception as e:
            log.exception("can't start the app again")
            text = ("Your plugin selection has been saved, but the app could not restart automatically ({e}). "
                    "Close and relaunch the app." if what == "Your plugin selection" else
                    "Your language has been saved, but the app could not restart automatically ({e}). Close and "
                    "relaunch the app.")
            messagebox.showinfo(APP_NAME, L.tr(text).replace("{e}", str(e)), parent=self.root)
            return
        self.quit()

    def open_ticket(self, number):
        """(the label on hover, Ctrl+O) The app in front on Tools, Item Lookup, showing the
        ticket with every piece and its stats."""
        if self.lookup_page is None:
            return                              # (Item Lookup off: plugins.py)
        log.info("item lookup: ticket %s opened from the game", number)
        self.show_window(tour=False)
        bring_to_front(self.root)
        self._show_tab("lookup")
        self.lookup_page.open_ticket(number)

    def open_fused(self, client, pointed=None):
        """(the label on hover, Ctrl+O, on an SI'd piece) The app in front on Tools, Item
        Lookup, listing every SI'd piece of that character, the one hovered over first."""
        if self.lookup_page is None:
            return                              # (Item Lookup off: plugins.py)
        log.info("item lookup: SI'd items of %s opened from the game", client.label())
        self.show_window(tour=False)
        bring_to_front(self.root)
        self._show_tab("lookup")
        self.lookup_page.show_fused(client, pointed)

    def open_analyzed(self, client, number=None):
        """(the label on the game's Analyze window, Ctrl+O there) The app in front on Tools, Item
        Lookup, listing every piece of the player analysed, the one hovered over (item `number`) first."""
        if self.lookup_page is None:
            return                              # (Item Lookup off: plugins.py)
        log.info("item lookup: an analysed player's gear opened from the game (%s)", client.label())
        self.show_window(tour=False)
        bring_to_front(self.root)
        self._show_tab("lookup")
        self.lookup_page.show_analyzed(client, number)

    def toggle_window(self):
        """The hotkey's and the tray's show / hide: hidden or covered (by the game, say), it comes
        to the front; only in front already does it hide."""
        from .winutil import toplevel_hwnd
        # (a click on the tray icon makes the taskbar the active window first: in front a moment
        # before counts too, as the poll last saw it)
        front = in_front(toplevel_hwnd(self.root)) or time.monotonic() - self.__dict__.get("front_at", -1e9) < 0.6
        covered = self.root.state() not in ("withdrawn", "iconic") and not front
        if self.root.state() in ("withdrawn", "iconic") or covered:
            self.show_window()
            bring_to_front(self.root)
        else:
            self.root.withdraw()

    def _open_guide(self):
        import webbrowser
        webbrowser.open(GUIDE_URL)

    def _toggle_all_clients(self):
        on = bool(self.v_all_clients.get())
        if on and not messagebox.askyesno(
                APP_NAME, "Show every client’s overlays whenever any game client is in the foreground?\n\nThis "
                          "option is intended for a two-monitor setup with one client on each display. Overlays "
                          "are drawn above all windows, so if the game windows overlap, one client’s overlays "
                          "may cover the other game.", icon="warning"):
            self.v_all_clients.set(False)
            return
        self.settings["overlays_all_clients"] = on
        self.save_settings()

    def game_in_front(self):
        """Whether one of the open game clients is the window in front."""
        return any(in_front(c.hwnd) for c in list(self.clients.values()) if getattr(c, "hwnd", None))

    def _save_app_options(self):
        self.settings["start_in_tray"] = bool(self.v_tray.get())
        self.settings["check_updates"] = bool(self.v_updates.get())
        self.save_settings()

    def debug_logging(self, on, about=None):
        """Detailed logging on or off (only while a debug log is being made; never saved on)."""
        if on != self.settings["verbose_log"]:
            log.info("debug logging %s%s", "on" if on else "off", f" (for {about})" if about else "")
        self.settings["verbose_log"] = on
        apply_verbose(on)

    # ------------------------------------------------------------ updates

    def check_updates(self, manual=False, quiet=False):
        """Ask GitHub for the latest release, in a thread; the answer comes back through
        update_events. `manual`: the user asked, so also say when there's nothing new.
        `quiet`: no window at all; a newer version only makes the Check now button pulse."""
        def work():
            try:
                self.update_events.put(("checked", updater.latest(), manual, quiet))
            except updater.UpdateError as e:
                log.info("update check failed: %s", e)
                if manual:
                    self.update_events.put(("error", str(e)))
        threading.Thread(target=work, name="update-check", daemon=True).start()

    def _hourly_check(self):
        if self.closing:
            return
        if self.dialog is None:          # not while an update is downloading
            self.check_updates(quiet=True)
        self.root.after(UPDATE_CHECK_EVERY_MS, self._hourly_check)

    # ------------------------------------------------------------ the Check now button's pulse

    def update_waiting(self, on):
        """Pulse the Check now button (a newer version is out), or stop."""
        if on and self.pulse_at is None:
            self.pulse_at = 0
            self.check_button.configure(text="Update Ready", style="Pulse.Small.TButton")
            self.root.after(PULSE_MS, self._pulse)
        elif not on and self.pulse_at is not None:
            self.pulse_at = None
            self.check_button.configure(text="Check for Updates", style="Small.TButton")

    def _pulse(self):
        if self.pulse_at is None or self.closing:
            return
        self.pulse_at = (self.pulse_at + 1) % PULSE_STEPS
        share = (1 - math.cos(2 * math.pi * self.pulse_at / PULSE_STEPS)) / 2     # 0 -> 1 -> 0
        fill = T.mix(T.CARD, T.ACCENT, share)
        ttk.Style().configure("Pulse.Small.TButton", background=fill, bordercolor=T.mix(T.BORDER, T.ACCENT_HI, share),
                              lightcolor=fill, darkcolor=fill)
        self.root.after(PULSE_MS, self._pulse)

    def _update_event(self, kind, *data):
        if kind == "checked":
            release, manual, quiet = data
            if not updater.is_newer(release):
                self.update_waiting(False)
                if manual:
                    messagebox.showinfo(APP_NAME, "No release has been published yet." if release is None
                                        else f"You have the latest version ({__version__}).", parent=self.root)
                return
            if release.version == self.settings["skipped_version"] and not manual:
                self.update_waiting(False)       # skipped: no pulse for it
                return
            self.update_waiting(True)
            if quiet:
                return
            UpdateDialog(self, release)
        elif kind == "error":
            PROBLEMS.error(self, "Could not check for updates", "The update server could not be reached.",
                           "Check your internet connection, then select Check Now again in Settings.")
        elif self.dialog is not None:        # download progress for the open update dialog
            self.dialog.event(kind, *data)

    def quit(self):
        why = self.why_not_restart()              # (any tool using the mouse in a game)
        if why and not messagebox.askyesno(
                APP_NAME, f"{why}. Exit anyway?\n\nThe app stops it first. A game window it was using may stay "
                          "open.", parent=self.root):
            return
        work = None if why or self.__dict__.get("restarting") else self.open_work()
        if work and not messagebox.askyesno(APP_NAME, f"{work}. Exit anyway?\n\nIt will be lost.",
                                            parent=self.root):
            return
        self.closing = True
        if why:
            self._stop_runs_for_exit()
        log.info("quitting")
        if self.tour is not None:
            try:
                self.tour.end(seen=False)
            except Exception:
                pass
        self.hotkeys.stop()
        for client in list(self.clients.values()):
            client.close()
        self.durations.flush(force=True)
        self.casts.learned.save(force=True)
        if self.tray:
            self.tray.remove()
        self.root.destroy()


def fill_notes(box, notes):
    """Release notes into the Text `box`, formatted (updater.note_runs: bold, italic, code,
    bullets, headings)."""
    family, size = T.FONT
    box.tag_configure("bold", font=T.FONT_BOLD)
    box.tag_configure("italic", font=(family, size, "italic"))
    box.tag_configure("code", font=("Consolas", size), foreground=T.MUTED)
    box.tag_configure("heading", font=T.FONT_HEAD, spacing3=2)
    box.tag_configure("bullet", lmargin1=2, lmargin2=16, spacing1=2)
    for text, tags in updater.note_runs(notes) or [("No release notes are available for this version.", ())]:
        box.insert("end", text, tags)


class UpdateDialog:
    """A newer release is out: what's new, and Update now / Later / Skip this version."""

    def __init__(self, app, release):
        self.app, self.release = app, release
        self.top = tk.Toplevel(app.root, bg=T.BG)
        self.top.title(f"{APP_NAME} {release.version}")
        self.top.geometry("520x420")
        self.top.minsize(420, 320)
        T.dark_title_bar(self.top)
        body = tk.Frame(self.top, bg=T.BG, padx=18, pady=14)
        body.pack(fill="both", expand=True)
        T.label(body, f"Version {release.version} is available", bg=T.BG, font=T.FONT_TITLE).pack(anchor="w")
        T.label(body, f"Your current version is {__version__}.", bg=T.BG, fg=T.MUTED).pack(anchor="w", pady=(0, 10))
        box = tk.Frame(body, bg=T.BG)
        box.pack(fill="both", expand=True)
        notes = tk.Text(box, bg=T.CARD, fg=T.TEXT, relief="flat", wrap="word", font=T.FONT, height=10,
                        highlightthickness=1, highlightbackground=T.BORDER, padx=10, pady=8)
        bar = ttk.Scrollbar(box, orient="vertical", command=notes.yview)
        notes.configure(yscrollcommand=bar.set)
        fill_notes(notes, release.notes)
        notes.configure(state="disabled")
        bar.pack(side="right", fill="y")
        notes.pack(side="left", fill="both", expand=True)
        self.status = T.label(body, "", bg=T.BG, fg=T.MUTED)
        self.status.pack(anchor="w", pady=(8, 0))
        buttons = tk.Frame(body, bg=T.BG)
        buttons.pack(fill="x", pady=(8, 0))
        can_install = updater.frozen() and release.asset_url
        self.go = ttk.Button(buttons, text="Update Now" if can_install else "Open Download Page",
                             style="Accent.TButton", command=self._update if can_install else self._open_page)
        self.go.pack(side="right")
        ttk.Button(buttons, text="Later", style="Ghost.TButton", command=self.top.destroy).pack(side="right", padx=6)
        ttk.Button(buttons, text="Skip This Version", style="Ghost.TButton", command=self._skip).pack(side="left")
        popups.dress(self.top, app)
        self.top.lift()
        self.top.focus_force()

    def _open_page(self):
        import webbrowser
        webbrowser.open(self.release.page)
        self.top.destroy()

    def _skip(self):
        self.app.settings["skipped_version"] = self.release.version
        self.app.save_settings()
        self.app.update_waiting(False)
        self.top.destroy()

    def _update(self):
        self.go.configure(state="disabled")
        self.status.configure(text="Downloading...")
        events = self.app.update_events

        def progress(done, total):
            events.put(("say", f"Downloading… {done * 100 // total}%" if total else "Downloading..."))

        def work():
            try:
                zip_path = updater.download(self.release, progress)
                events.put(("say", "Installing..."))
                updater.install(zip_path)
                events.put(("installed",))
            except (updater.UpdateError, OSError) as e:
                log.error("update failed: %s", e)
                events.put(("failed", str(e)))
        self.app.dialog = self
        threading.Thread(target=work, name="update-download", daemon=True).start()

    def _shown(self):
        try:
            return bool(self.top.winfo_exists())
        except tk.TclError:
            return False

    def event(self, kind, *data):
        """The download's progress. Its window may have been closed meanwhile (Later, ×): the
        update still installs and the app restarts; a failure lets the hourly check try again."""
        shown = self._shown()
        if kind == "say":
            if shown:
                self.status.configure(text=data[0])
        elif kind == "installed":
            self.app.dialog = None
            if shown:
                self.status.configure(text="Restarting...")
            self.app.quit()
        elif kind == "failed":
            self.app.dialog = None
            if shown:
                self.status.configure(text=f"Update failed: {data[0]}", fg=T.RED)
                self.go.configure(state="normal")


SWITCH_INTERVAL = 0.0005   # seconds a thread runs before another may (Python's default: 0.005)


def main():
    # Threads hand over every 0.5 ms, not 5: a background thread busy in Python (a memory search,
    # cutting the demon's recording) otherwise held up every Tk call of the overlays for up to 5 ms
    # each, so they froze while it ran. The thread itself takes a little longer.
    sys.setswitchinterval(SWITCH_INTERVAL)
    move_old_data()                      # settings from when the app was called IMAGINE Overlay
    # Its own taskbar button and icon, also when started from source (pythonw)
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LacrimaGames.CLEARBOverlay")
    except Exception:
        pass
    after, show = PG.waited_for(sys.argv[1:])   # (restarted for the plugins: the old copy closes first)
    if after:
        PG.wait_for_exit(after)
    instance = single_instance(r"Local\CLEAR-B-Overlay")   # held until this process ends
    if instance is None:                 # already running: show that copy instead of a second one
        show_running_copy()
        return 0
    try:
        App(show=show).run()
        CR.finish()                      # (an update's restart ends here too)
    except Exception as e:
        log.exception("crashed")
        CR.note(f"crashed: {type(e).__name__}: {e}\n{traceback.format_exc().rstrip()}")
        CR.finish()                      # (the report is offered now: not again at the next start)
        text = f"{APP_NAME} stopped because of an unexpected error:\n\n{type(e).__name__}: {e}"
        # MB_YESNO | MB_ICONERROR; IDYES = 6
        if ctypes.windll.user32.MessageBoxW(None, text + "\n\nSave a debug report to your Desktop so you can "
                                            "send it to the developer?", APP_NAME, 0x4 | 0x10) == 6:
            try:
                debug.show_in_folder(debug.save_report(error=traceback.format_exc()))
            except Exception:
                log.exception("debug report failed")
        sys.exit(1)
    return 0


